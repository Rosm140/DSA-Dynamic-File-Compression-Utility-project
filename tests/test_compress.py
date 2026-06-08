"""
tests/test_compress.py — Integration Tests for compress.py
===========================================================
Tests compression and decompression for all supported codecs,
streaming/chunked modes, parallel batch, manifest generation,
and post-compression verification.
"""

import gzip
import json
import time
from pathlib import Path

import pytest

from src.compress import (
    CompressResult,
    benchmark_file,
    compress_file,
    compress_many,
    decompress_file,
    generate_manifest,
)
from src.utils import manifest_path_for


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def text_file(tmp_path: Path) -> Path:
    f = tmp_path / "sample.txt"
    f.write_text("The quick brown fox jumps over the lazy dog.\n" * 500)
    return f


@pytest.fixture
def json_file(tmp_path: Path) -> Path:
    f = tmp_path / "data.json"
    content = json.dumps(
        [{"id": i, "name": f"item_{i}", "value": i * 1.5} for i in range(200)],
        indent=2,
    )
    f.write_text(content)
    return f


@pytest.fixture
def binary_file(tmp_path: Path) -> Path:
    f = tmp_path / "data.bin"
    f.write_bytes(bytes(range(256)) * 200)
    return f


@pytest.fixture
def csv_file(tmp_path: Path) -> Path:
    f = tmp_path / "data.csv"
    lines = ["id,name,score,category\n"]
    for i in range(300):
        lines.append(f"{i},User_{i},{i * 0.7:.2f},Category_{i % 5}\n")
    f.write_text("".join(lines))
    return f


@pytest.fixture
def already_compressed_file(tmp_path: Path) -> Path:
    """A gzip-compressed file that should be skipped."""
    f = tmp_path / "archive.gz"
    with gzip.open(f, "wb") as gz:
        gz.write(b"some content" * 100)
    return f


# ---------------------------------------------------------------------------
# Tests: compress_file — basic functionality
# ---------------------------------------------------------------------------

class TestCompressFileBasic:
    def test_returns_compress_result(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        assert isinstance(result, CompressResult)

    def test_output_file_created(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        assert result.output_path.exists()

    def test_manifest_file_created(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        assert result.manifest_path.exists()

    def test_compressed_smaller_than_original(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        if not result.skipped:
            assert result.compressed_size < result.original_size

    def test_original_size_correct(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        assert result.original_size == text_file.stat().st_size

    def test_sha256_populated(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        if not result.skipped:
            assert len(result.sha256) == 64
            assert all(c in "0123456789abcdef" for c in result.sha256)

    def test_elapsed_seconds_positive(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        assert result.elapsed_seconds >= 0.0

    def test_ratio_between_0_and_100(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path / "out")
        if not result.skipped:
            assert 0.0 <= result.ratio <= 100.0

    def test_nonexistent_file_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            compress_file(tmp_path / "ghost.txt", output_dir=tmp_path)


# ---------------------------------------------------------------------------
# Tests: compress_file — forced codec
# ---------------------------------------------------------------------------

class TestCompressFileCodecs:
    def test_force_gzip(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="gzip")
        assert result.codec == "gzip"
        assert result.output_path.suffix == ".gz"

    def test_force_bz2(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="bz2")
        assert result.codec == "bz2"
        assert result.output_path.suffix == ".bz2"

    def test_force_lzma(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="lzma")
        assert result.codec == "lzma"
        assert result.output_path.suffix == ".xz"

    def test_force_zstd(self, text_file: Path, tmp_path: Path) -> None:
        pytest.importorskip("zstandard")
        result = compress_file(text_file, output_dir=tmp_path, force_codec="zstd")
        assert result.codec == "zstd"
        assert result.output_path.suffix == ".zst"

    def test_force_brotli(self, text_file: Path, tmp_path: Path) -> None:
        pytest.importorskip("brotli")
        result = compress_file(text_file, output_dir=tmp_path, force_codec="brotli")
        assert result.codec == "brotli"
        assert result.output_path.suffix == ".br"

    def test_force_level(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(
            text_file, output_dir=tmp_path, force_codec="gzip", force_level=9
        )
        assert result.level == 9

    def test_already_compressed_skipped(
        self, already_compressed_file: Path, tmp_path: Path
    ) -> None:
        result = compress_file(already_compressed_file, output_dir=tmp_path)
        assert result.skipped is True


# ---------------------------------------------------------------------------
# Tests: compress_file — manifest content
# ---------------------------------------------------------------------------

class TestManifestContent:
    def test_manifest_has_required_fields(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="gzip")
        with result.manifest_path.open() as f:
            manifest = json.load(f)

        required_keys = {
            "original_path", "original_name", "compressed_path",
            "original_size", "compressed_size", "compression_ratio",
            "codec", "level", "sha256", "timestamp", "mode",
        }
        assert required_keys.issubset(manifest.keys())

    def test_manifest_sha256_matches_result(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="gzip")
        with result.manifest_path.open() as f:
            manifest = json.load(f)
        assert manifest["sha256"] == result.sha256

    def test_manifest_codec_matches(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="lzma")
        with result.manifest_path.open() as f:
            manifest = json.load(f)
        assert manifest["codec"] == "lzma"


# ---------------------------------------------------------------------------
# Tests: decompress_file
# ---------------------------------------------------------------------------

class TestDecompressFile:
    def test_decompress_gzip_roundtrip(self, text_file: Path, tmp_path: Path) -> None:
        original_content = text_file.read_bytes()
        result = compress_file(text_file, output_dir=tmp_path, force_codec="gzip")
        out = decompress_file(result.output_path, output_dir=tmp_path / "dec")
        assert out.read_bytes() == original_content

    def test_decompress_bz2_roundtrip(self, text_file: Path, tmp_path: Path) -> None:
        original_content = text_file.read_bytes()
        result = compress_file(text_file, output_dir=tmp_path, force_codec="bz2")
        out = decompress_file(result.output_path, output_dir=tmp_path / "dec")
        assert out.read_bytes() == original_content

    def test_decompress_lzma_roundtrip(self, text_file: Path, tmp_path: Path) -> None:
        original_content = text_file.read_bytes()
        result = compress_file(text_file, output_dir=tmp_path, force_codec="lzma")
        out = decompress_file(result.output_path, output_dir=tmp_path / "dec")
        assert out.read_bytes() == original_content

    def test_decompress_zstd_roundtrip(self, text_file: Path, tmp_path: Path) -> None:
        pytest.importorskip("zstandard")
        original_content = text_file.read_bytes()
        result = compress_file(text_file, output_dir=tmp_path, force_codec="zstd")
        out = decompress_file(result.output_path, output_dir=tmp_path / "dec")
        assert out.read_bytes() == original_content

    def test_decompress_brotli_roundtrip(self, text_file: Path, tmp_path: Path) -> None:
        pytest.importorskip("brotli")
        original_content = text_file.read_bytes()
        result = compress_file(text_file, output_dir=tmp_path, force_codec="brotli")
        out = decompress_file(result.output_path, output_dir=tmp_path / "dec")
        assert out.read_bytes() == original_content

    def test_decompress_unknown_extension_raises(self, tmp_path: Path) -> None:
        f = tmp_path / "file.unknownxyz"
        f.write_bytes(b"data")
        with pytest.raises(ValueError, match="Unrecognised"):
            decompress_file(f)

    def test_decompress_nonexistent_file_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            decompress_file(tmp_path / "ghost.gz")


# ---------------------------------------------------------------------------
# Tests: binary file compression
# ---------------------------------------------------------------------------

class TestBinaryCompression:
    def test_binary_file_compresses(self, binary_file: Path, tmp_path: Path) -> None:
        result = compress_file(binary_file, output_dir=tmp_path, force_codec="gzip")
        assert result.output_path.exists()
        assert result.original_size == binary_file.stat().st_size

    def test_binary_roundtrip_gzip(self, binary_file: Path, tmp_path: Path) -> None:
        original = binary_file.read_bytes()
        result = compress_file(binary_file, output_dir=tmp_path, force_codec="gzip")
        dec = decompress_file(result.output_path, tmp_path / "dec")
        assert dec.read_bytes() == original


# ---------------------------------------------------------------------------
# Tests: compress_many (parallel)
# ---------------------------------------------------------------------------

class TestCompressMany:
    def test_compresses_multiple_files(
        self, text_file: Path, json_file: Path, csv_file: Path, tmp_path: Path
    ) -> None:
        results = compress_many(
            [text_file, json_file, csv_file],
            output_dir=tmp_path / "out",
            force_codec="gzip",
            max_workers=2,
        )
        assert len(results) == 3

    def test_all_outputs_exist(
        self, text_file: Path, json_file: Path, tmp_path: Path
    ) -> None:
        results = compress_many(
            [text_file, json_file],
            output_dir=tmp_path / "out",
            force_codec="lzma",
        )
        for r in results:
            if not r.skipped and r.codec != "error":
                assert r.output_path.exists()

    def test_results_count_matches_input(
        self, text_file: Path, json_file: Path, tmp_path: Path
    ) -> None:
        results = compress_many(
            [text_file, json_file],
            output_dir=tmp_path,
            force_codec="gzip",
        )
        assert len(results) == 2


# ---------------------------------------------------------------------------
# Tests: benchmark_file
# ---------------------------------------------------------------------------

class TestBenchmarkFile:
    def test_returns_list(self, text_file: Path) -> None:
        results = benchmark_file(text_file)
        assert isinstance(results, list)
        assert len(results) >= 3  # gzip, bz2, lzma always present

    def test_each_result_has_required_keys(self, text_file: Path) -> None:
        results = benchmark_file(text_file)
        for r in results:
            assert "codec" in r
            assert "ratio" in r
            assert "elapsed_seconds" in r
            assert "original_size" in r
            assert "compressed_size" in r

    def test_sorted_by_ratio_descending(self, text_file: Path) -> None:
        results = benchmark_file(text_file)
        # Filter out error entries
        valid = [r for r in results if "error" not in r]
        ratios = [r["ratio"] for r in valid]
        assert ratios == sorted(ratios, reverse=True)

    def test_nonexistent_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            benchmark_file(tmp_path / "ghost.txt")


# ---------------------------------------------------------------------------
# Tests: CompressResult
# ---------------------------------------------------------------------------

class TestCompressResult:
    def test_summary_not_empty(self, text_file: Path, tmp_path: Path) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="gzip")
        assert len(result.summary()) > 0

    def test_to_manifest_dict_serialisable(
        self, text_file: Path, tmp_path: Path
    ) -> None:
        result = compress_file(text_file, output_dir=tmp_path, force_codec="gzip")
        d = result.to_manifest_dict()
        # Should be JSON-serialisable (no Path objects left)
        json_str = json.dumps(d)
        assert len(json_str) > 0

    def test_skipped_summary_contains_skipped(
        self, already_compressed_file: Path, tmp_path: Path
    ) -> None:
        result = compress_file(already_compressed_file, output_dir=tmp_path)
        if result.skipped:
            assert "SKIPPED" in result.summary()
