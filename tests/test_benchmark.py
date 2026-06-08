"""
tests/test_benchmark.py — Benchmark & Performance Tests
=========================================================
Measures compression ratio and speed across codecs.
These tests serve as regression guards — they fail if
performance degrades significantly from expected baselines.

Note: These are not strict unit tests. Timing assertions
use generous tolerances to avoid CI flakiness.
"""

import time
from pathlib import Path

import pytest

from src.compress import benchmark_file, compress_file
from src.utils import human_readable_size


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def text_100kb(tmp_path: Path) -> Path:
    """Generate a ~100 KB repetitive text file (highly compressible)."""
    f = tmp_path / "text_100kb.txt"
    line = "The quick brown fox jumps over the lazy dog. " * 10 + "\n"
    content = line * 200
    f.write_text(content)
    return f


@pytest.fixture
def json_50kb(tmp_path: Path) -> Path:
    """Generate a ~50 KB JSON file."""
    import json
    f = tmp_path / "data_50kb.json"
    records = [
        {"id": i, "name": f"user_{i}", "email": f"user_{i}@example.com",
         "score": round(i * 1.23, 2), "active": i % 2 == 0}
        for i in range(500)
    ]
    f.write_text(json.dumps(records, indent=2))
    return f


@pytest.fixture
def binary_50kb(tmp_path: Path) -> Path:
    """Generate a ~50 KB binary file (varied bytes, less compressible)."""
    f = tmp_path / "binary_50kb.bin"
    f.write_bytes(bytes(range(256)) * 200)
    return f


# ---------------------------------------------------------------------------
# Tests: benchmark_file output
# ---------------------------------------------------------------------------

class TestBenchmarkOutput:
    def test_benchmark_runs_without_error(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        assert len(results) >= 3

    def test_benchmark_gzip_present(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        codecs = {r["codec"] for r in results}
        assert "gzip" in codecs

    def test_benchmark_bz2_present(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        codecs = {r["codec"] for r in results}
        assert "bz2" in codecs

    def test_benchmark_lzma_present(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        codecs = {r["codec"] for r in results}
        assert "lzma" in codecs

    def test_all_ratios_non_negative(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        for r in results:
            if "error" not in r:
                assert r["ratio"] >= 0.0

    def test_all_elapsed_non_negative(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        for r in results:
            if "error" not in r:
                assert r["elapsed_seconds"] >= 0.0

    def test_original_size_consistent(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        sizes = {r["original_size"] for r in results}
        assert len(sizes) == 1  # all should report same original size

    def test_compressed_sizes_positive(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        for r in results:
            if "error" not in r:
                assert r["compressed_size"] > 0


# ---------------------------------------------------------------------------
# Tests: Compression Ratio Baselines
# ---------------------------------------------------------------------------

class TestCompressionRatioBaselines:
    """
    Verify that repetitive text achieves meaningful compression.
    These are conservative lower bounds — real ratios will be higher.
    """

    def test_gzip_achieves_minimum_ratio_on_text(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        result = compress_file(text_100kb, output_dir=tmp_path, force_codec="gzip")
        assert result.ratio >= 50.0, (
            f"gzip ratio {result.ratio:.1f}% is below expected 50% "
            f"for repetitive text"
        )

    def test_bz2_achieves_minimum_ratio_on_text(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        result = compress_file(text_100kb, output_dir=tmp_path, force_codec="bz2")
        assert result.ratio >= 50.0

    def test_lzma_achieves_minimum_ratio_on_text(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        result = compress_file(text_100kb, output_dir=tmp_path, force_codec="lzma")
        assert result.ratio >= 60.0, (
            f"lzma ratio {result.ratio:.1f}% is below expected 60%"
        )

    def test_zstd_achieves_minimum_ratio_on_text(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        pytest.importorskip("zstandard")
        result = compress_file(text_100kb, output_dir=tmp_path, force_codec="zstd")
        assert result.ratio >= 50.0

    def test_json_compresses_well_with_gzip(
        self, json_50kb: Path, tmp_path: Path
    ) -> None:
        result = compress_file(json_50kb, output_dir=tmp_path, force_codec="gzip")
        assert result.ratio >= 40.0

    def test_binary_compresses_some_with_gzip(
        self, binary_50kb: Path, tmp_path: Path
    ) -> None:
        result = compress_file(binary_50kb, output_dir=tmp_path, force_codec="gzip")
        # bytes(range(256)) is maximally uniform → low but non-zero ratio
        assert result.ratio >= 0.0


# ---------------------------------------------------------------------------
# Tests: Compression Speed Baselines
# ---------------------------------------------------------------------------

class TestCompressionSpeedBaselines:
    """
    Verify compression completes within generous time bounds.
    Designed for slow CI environments.
    """

    def test_gzip_100kb_under_5_seconds(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        start = time.monotonic()
        compress_file(text_100kb, output_dir=tmp_path, force_codec="gzip")
        elapsed = time.monotonic() - start
        assert elapsed < 5.0, f"gzip took {elapsed:.2f}s — too slow"

    def test_lzma_100kb_under_30_seconds(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        start = time.monotonic()
        compress_file(text_100kb, output_dir=tmp_path, force_codec="lzma")
        elapsed = time.monotonic() - start
        assert elapsed < 30.0, f"lzma took {elapsed:.2f}s — too slow"

    def test_zstd_100kb_under_5_seconds(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        pytest.importorskip("zstandard")
        start = time.monotonic()
        compress_file(text_100kb, output_dir=tmp_path, force_codec="zstd")
        elapsed = time.monotonic() - start
        assert elapsed < 5.0, f"zstd took {elapsed:.2f}s — too slow"


# ---------------------------------------------------------------------------
# Tests: Codec Comparison
# ---------------------------------------------------------------------------

class TestCodecComparison:
    """
    Compare codecs against each other to ensure expected ordering holds.
    """

    def test_lzma_ratio_gte_gzip_on_text(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        r_gzip = compress_file(
            text_100kb, output_dir=tmp_path / "gz", force_codec="gzip"
        )
        r_lzma = compress_file(
            text_100kb, output_dir=tmp_path / "xz", force_codec="lzma"
        )
        # lzma should achieve equal or better ratio than gzip on repetitive text
        assert r_lzma.ratio >= r_gzip.ratio - 5.0  # 5% tolerance

    def test_gzip_faster_than_lzma_on_text(
        self, text_100kb: Path, tmp_path: Path
    ) -> None:
        r_gzip = compress_file(
            text_100kb, output_dir=tmp_path / "gz", force_codec="gzip"
        )
        r_lzma = compress_file(
            text_100kb, output_dir=tmp_path / "xz", force_codec="lzma"
        )
        # gzip should be faster than lzma
        assert r_gzip.elapsed_seconds <= r_lzma.elapsed_seconds + 1.0  # 1s tolerance

    def test_benchmark_result_has_speed_field(self, text_100kb: Path) -> None:
        results = benchmark_file(text_100kb)
        for r in results:
            if "error" not in r:
                assert "speed_mb_s" in r
                assert r["speed_mb_s"] >= 0.0
