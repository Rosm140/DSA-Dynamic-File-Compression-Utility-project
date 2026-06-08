"""
tests/test_detector.py — Unit Tests for detector.py
=====================================================
Tests all detection functions:
  - MIME type detection
  - Magic byte reading and identification
  - Shannon entropy calculation
  - Text ratio calculation
  - FileProfile assembly
  - Already-compressed detection
"""

import math
import tempfile
from pathlib import Path

import pytest

from src.detector import (
    FileProfile,
    analyse_file,
    calculate_entropy,
    calculate_text_ratio,
    detect_mime,
    identify_magic_label,
    read_magic_bytes,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_text_file(tmp_path: Path) -> Path:
    """Create a plain text file for testing."""
    f = tmp_path / "sample.txt"
    f.write_text("Hello, World!\n" * 100, encoding="utf-8")
    return f


@pytest.fixture
def tmp_json_file(tmp_path: Path) -> Path:
    """Create a JSON file for testing."""
    f = tmp_path / "data.json"
    f.write_text('{"key": "value", "count": 42}\n' * 50, encoding="utf-8")
    return f


@pytest.fixture
def tmp_binary_file(tmp_path: Path) -> Path:
    """Create a binary file with varied byte values."""
    f = tmp_path / "sample.bin"
    f.write_bytes(bytes(range(256)) * 100)
    return f


@pytest.fixture
def tmp_gzip_file(tmp_path: Path) -> Path:
    """Create a file with gzip magic bytes."""
    import gzip
    f = tmp_path / "archive.gz"
    with gzip.open(f, "wb") as gz:
        gz.write(b"compressed content here" * 10)
    return f


@pytest.fixture
def tmp_random_file(tmp_path: Path) -> Path:
    """Create a file with high-entropy random-like data."""
    import os
    f = tmp_path / "random.bin"
    # Pseudo-random bytes by cycling through varied patterns
    data = bytes([(i * 31 + 17) % 256 for i in range(4096)])
    f.write_bytes(data * 4)
    return f


@pytest.fixture
def tmp_repeating_file(tmp_path: Path) -> Path:
    """Create a file with very low entropy (repeated bytes)."""
    f = tmp_path / "zeros.bin"
    f.write_bytes(b"\x00" * 8192)
    return f


# ---------------------------------------------------------------------------
# Tests: detect_mime
# ---------------------------------------------------------------------------

class TestDetectMime:
    def test_txt_file(self, tmp_text_file: Path) -> None:
        mime = detect_mime(tmp_text_file)
        assert mime == "text/plain"

    def test_json_file(self, tmp_json_file: Path) -> None:
        mime = detect_mime(tmp_json_file)
        assert mime == "application/json"

    def test_unknown_extension(self, tmp_path: Path) -> None:
        f = tmp_path / "file.unknownxyz"
        f.write_bytes(b"data")
        mime = detect_mime(f)
        assert mime == "application/octet-stream"

    def test_html_file(self, tmp_path: Path) -> None:
        f = tmp_path / "page.html"
        f.write_text("<html></html>")
        mime = detect_mime(f)
        assert "html" in mime


# ---------------------------------------------------------------------------
# Tests: read_magic_bytes
# ---------------------------------------------------------------------------

class TestReadMagicBytes:
    def test_reads_correct_bytes(self, tmp_text_file: Path) -> None:
        magic = read_magic_bytes(tmp_text_file)
        assert magic[:5] == b"Hello"

    def test_reads_gzip_signature(self, tmp_gzip_file: Path) -> None:
        magic = read_magic_bytes(tmp_gzip_file)
        assert magic[:2] == b"\x1f\x8b"

    def test_small_file(self, tmp_path: Path) -> None:
        f = tmp_path / "tiny.bin"
        f.write_bytes(b"AB")
        magic = read_magic_bytes(f, num_bytes=16)
        assert magic == b"AB"

    def test_nonexistent_returns_empty(self) -> None:
        magic = read_magic_bytes(Path("/nonexistent/file.bin"))
        assert magic == b""


# ---------------------------------------------------------------------------
# Tests: identify_magic_label
# ---------------------------------------------------------------------------

class TestIdentifyMagicLabel:
    def test_gzip_signature(self) -> None:
        assert identify_magic_label(b"\x1f\x8b\x08\x00") == "gzip"

    def test_png_signature(self) -> None:
        assert identify_magic_label(b"\x89PNG\r\n\x1a\nXXXX") == "png"

    def test_pdf_signature(self) -> None:
        assert identify_magic_label(b"%PDF-1.4\n") == "pdf"

    def test_zip_signature(self) -> None:
        assert identify_magic_label(b"PK\x03\x04XXXX") == "zip"

    def test_unknown_returns_unknown(self) -> None:
        assert identify_magic_label(b"\x00\x01\x02\x03") == "unknown"

    def test_elf_signature(self) -> None:
        assert identify_magic_label(b"\x7fELF\x02\x01\x01") == "elf"


# ---------------------------------------------------------------------------
# Tests: calculate_entropy
# ---------------------------------------------------------------------------

class TestCalculateEntropy:
    def test_zero_entropy_all_same_bytes(self, tmp_repeating_file: Path) -> None:
        entropy = calculate_entropy(tmp_repeating_file)
        assert entropy == pytest.approx(0.0, abs=0.01)

    def test_max_entropy_all_byte_values(self, tmp_binary_file: Path) -> None:
        # bytes(range(256)) * N → entropy close to 8.0
        entropy = calculate_entropy(tmp_binary_file)
        assert entropy > 7.9

    def test_text_entropy_is_moderate(self, tmp_text_file: Path) -> None:
        entropy = calculate_entropy(tmp_text_file)
        # "Hello, World!\n" has moderate entropy
        assert 2.0 < entropy < 7.0

    def test_empty_file_returns_zero(self, tmp_path: Path) -> None:
        f = tmp_path / "empty.bin"
        f.write_bytes(b"")
        assert calculate_entropy(f) == 0.0

    def test_nonexistent_returns_zero(self) -> None:
        assert calculate_entropy(Path("/nonexistent/file.bin")) == 0.0

    def test_entropy_range(self, tmp_json_file: Path) -> None:
        entropy = calculate_entropy(tmp_json_file)
        assert 0.0 <= entropy <= 8.0


# ---------------------------------------------------------------------------
# Tests: calculate_text_ratio
# ---------------------------------------------------------------------------

class TestCalculateTextRatio:
    def test_pure_text_ratio_near_one(self, tmp_text_file: Path) -> None:
        ratio = calculate_text_ratio(tmp_text_file)
        assert ratio > 0.95

    def test_binary_ratio_low(self, tmp_binary_file: Path) -> None:
        ratio = calculate_text_ratio(tmp_binary_file)
        assert ratio < 0.50

    def test_json_ratio_high(self, tmp_json_file: Path) -> None:
        ratio = calculate_text_ratio(tmp_json_file)
        assert ratio > 0.90

    def test_empty_file_returns_zero(self, tmp_path: Path) -> None:
        f = tmp_path / "empty.txt"
        f.write_bytes(b"")
        assert calculate_text_ratio(f) == 0.0

    def test_ratio_between_zero_and_one(self, tmp_text_file: Path) -> None:
        ratio = calculate_text_ratio(tmp_text_file)
        assert 0.0 <= ratio <= 1.0


# ---------------------------------------------------------------------------
# Tests: analyse_file (integration of all detection)
# ---------------------------------------------------------------------------

class TestAnalyseFile:
    def test_returns_file_profile(self, tmp_text_file: Path) -> None:
        profile = analyse_file(tmp_text_file)
        assert isinstance(profile, FileProfile)

    def test_profile_fields_populated(self, tmp_text_file: Path) -> None:
        profile = analyse_file(tmp_text_file)
        assert profile.path == tmp_text_file
        assert profile.file_size > 0
        assert profile.mime_type != ""
        assert isinstance(profile.entropy, float)
        assert isinstance(profile.text_ratio, float)
        assert isinstance(profile.is_binary, bool)
        assert isinstance(profile.is_already_compressed, bool)

    def test_text_file_not_binary(self, tmp_text_file: Path) -> None:
        profile = analyse_file(tmp_text_file)
        assert profile.is_binary is False

    def test_binary_file_is_binary(self, tmp_binary_file: Path) -> None:
        profile = analyse_file(tmp_binary_file)
        assert profile.is_binary is True

    def test_gzip_file_already_compressed(self, tmp_gzip_file: Path) -> None:
        profile = analyse_file(tmp_gzip_file)
        assert profile.is_already_compressed is True

    def test_text_file_not_already_compressed(self, tmp_text_file: Path) -> None:
        profile = analyse_file(tmp_text_file)
        assert profile.is_already_compressed is False

    def test_nonexistent_raises_file_not_found(self) -> None:
        with pytest.raises(FileNotFoundError):
            analyse_file(Path("/no/such/file.txt"))

    def test_directory_raises_value_error(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            analyse_file(tmp_path)

    def test_file_size_correct(self, tmp_text_file: Path) -> None:
        profile = analyse_file(tmp_text_file)
        assert profile.file_size == tmp_text_file.stat().st_size

    def test_profile_str_representation(self, tmp_text_file: Path) -> None:
        profile = analyse_file(tmp_text_file)
        s = str(profile)
        assert "FileProfile" in s
        assert tmp_text_file.name in s
