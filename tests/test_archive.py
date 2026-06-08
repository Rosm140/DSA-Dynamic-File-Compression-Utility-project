"""
tests/test_archive.py — Integration Tests for archive.py
=========================================================
Tests folder compression, decompression, archive listing,
and integrity verification of .tar.zst / .tar.gz outputs.
"""

import json
from pathlib import Path

import pytest

from src.archive import (
    ArchiveResult,
    compress_folder,
    decompress_archive,
    list_archive,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_folder(tmp_path: Path) -> Path:
    """Create a temp folder with multiple files and subdirectories."""
    folder = tmp_path / "test_folder"
    folder.mkdir()

    (folder / "readme.txt").write_text("Project readme\n" * 50)
    (folder / "data.csv").write_text(
        "id,name,score\n" + "\n".join(f"{i},user_{i},{i*1.1:.2f}" for i in range(100))
    )
    (folder / "config.json").write_text(
        '{"version": "1.0", "debug": false, "timeout": 30}\n' * 20
    )

    # Subdirectory
    sub = folder / "logs"
    sub.mkdir()
    (sub / "app.log").write_text("[INFO] Server started\n" * 200)
    (sub / "error.log").write_text("[ERROR] Something failed\n" * 50)

    return folder


@pytest.fixture
def single_file_folder(tmp_path: Path) -> Path:
    """Create a folder with a single file."""
    folder = tmp_path / "single"
    folder.mkdir()
    (folder / "only.txt").write_text("Just one file\n" * 100)
    return folder


@pytest.fixture
def empty_folder(tmp_path: Path) -> Path:
    """Create an empty folder."""
    folder = tmp_path / "empty_folder"
    folder.mkdir()
    return folder


# ---------------------------------------------------------------------------
# Tests: compress_folder
# ---------------------------------------------------------------------------

class TestCompressFolder:
    def test_returns_archive_result(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        assert isinstance(result, ArchiveResult)

    def test_archive_file_created(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        assert result.output_path.exists()

    def test_archive_extension_is_tar_zst_or_tar_gz(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        name = result.output_path.name
        assert name.endswith(".tar.zst") or name.endswith(".tar.gz")

    def test_manifest_file_created(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        assert result.manifest_path.exists()

    def test_file_count_correct(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        # 5 files total: readme.txt, data.csv, config.json, app.log, error.log
        assert result.file_count == 5

    def test_original_size_positive(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        assert result.original_size > 0

    def test_compressed_smaller_than_original(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        assert result.compressed_size < result.original_size

    def test_sha256_is_64_chars(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        assert len(result.sha256) == 64

    def test_file_list_populated(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        assert len(result.file_list) == 5

    def test_nonexistent_folder_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            compress_folder(tmp_path / "ghost_folder", output_dir=tmp_path)

    def test_file_path_raises_not_a_directory(self, tmp_path: Path) -> None:
        f = tmp_path / "not_a_folder.txt"
        f.write_text("I am a file")
        with pytest.raises(NotADirectoryError):
            compress_folder(f, output_dir=tmp_path)

    def test_manifest_has_correct_file_count(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        with result.manifest_path.open() as f:
            manifest = json.load(f)
        assert manifest["file_count"] == result.file_count

    def test_manifest_codec_field_present(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "out")
        with result.manifest_path.open() as f:
            manifest = json.load(f)
        assert manifest["codec"] in ("zstd", "gzip")

    def test_single_file_folder(self, single_file_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(single_file_folder, output_dir=tmp_path)
        assert result.file_count == 1
        assert result.output_path.exists()

    def test_summary_string_not_empty(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path)
        summary = result.summary()
        assert len(summary) > 0
        assert "test_folder" in summary


# ---------------------------------------------------------------------------
# Tests: decompress_archive
# ---------------------------------------------------------------------------

class TestDecompressArchive:
    def test_extraction_creates_files(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "archives")
        out_dir = tmp_path / "extracted"
        decompress_archive(result.output_path, output_dir=out_dir)
        assert out_dir.exists()
        # At least some files should be in the extraction directory
        all_files = list(out_dir.rglob("*"))
        assert len(all_files) > 0

    def test_roundtrip_preserves_file_count(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "archives")
        out_dir = tmp_path / "extracted"
        decompress_archive(result.output_path, output_dir=out_dir)
        extracted_files = [f for f in out_dir.rglob("*") if f.is_file()]
        assert len(extracted_files) == 5

    def test_roundtrip_preserves_file_content(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        original_readme = (sample_folder / "readme.txt").read_bytes()
        result = compress_folder(sample_folder, output_dir=tmp_path / "archives")
        out_dir = tmp_path / "extracted"
        decompress_archive(result.output_path, output_dir=out_dir)
        extracted_readme = list(out_dir.rglob("readme.txt"))[0]
        assert extracted_readme.read_bytes() == original_readme

    def test_returns_output_directory_path(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path / "archives")
        out_dir = tmp_path / "extracted"
        returned = decompress_archive(result.output_path, out_dir)
        assert returned == out_dir

    def test_nonexistent_archive_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            decompress_archive(tmp_path / "ghost.tar.zst")

    def test_unsupported_extension_raises(self, tmp_path: Path) -> None:
        f = tmp_path / "archive.tar.bz2"
        f.write_bytes(b"fake data")
        with pytest.raises(ValueError, match="Unsupported"):
            decompress_archive(f)


# ---------------------------------------------------------------------------
# Tests: list_archive
# ---------------------------------------------------------------------------

class TestListArchive:
    def test_returns_list_of_strings(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path)
        members = list_archive(result.output_path)
        assert isinstance(members, list)
        assert all(isinstance(m, str) for m in members)

    def test_file_count_in_listing(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path)
        members = list_archive(result.output_path)
        # Include directories in count; at minimum 5 file entries
        assert len(members) >= 5

    def test_listing_contains_known_files(
        self, sample_folder: Path, tmp_path: Path
    ) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path)
        members = list_archive(result.output_path)
        members_str = " ".join(members)
        assert "readme.txt" in members_str
        assert "data.csv" in members_str

    def test_nonexistent_archive_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            list_archive(tmp_path / "ghost.tar.zst")

    def test_listing_is_sorted(self, sample_folder: Path, tmp_path: Path) -> None:
        result = compress_folder(sample_folder, output_dir=tmp_path)
        members = list_archive(result.output_path)
        assert members == sorted(members)
