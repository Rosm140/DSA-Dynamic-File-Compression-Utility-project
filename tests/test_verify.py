"""
tests/test_verify.py — Unit Tests for verify.py
================================================
Tests hash_file(), verify_file(), and verify_many()
including pass, fail, and edge cases.
"""

import gzip
import json
from pathlib import Path

import pytest

from src.verify import (
    IntegrityError,
    VerificationResult,
    hash_file,
    load_manifest,
    verify_file,
    verify_many,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_file(tmp_path: Path) -> Path:
    f = tmp_path / "data.txt"
    f.write_bytes(b"Hello, World! This is test data.\n" * 100)
    return f


@pytest.fixture
def compressed_file_and_manifest(tmp_path: Path) -> tuple[Path, dict]:
    """Create a gzip file and a valid matching manifest."""
    src = tmp_path / "source.txt"
    src.write_bytes(b"test data" * 500)

    compressed = tmp_path / "source.txt.gz"
    with gzip.open(compressed, "wb") as gz:
        gz.write(src.read_bytes())

    # Build a correct manifest
    from src.verify import hash_file as hf
    sha = hf(compressed)
    manifest = {
        "original_path": str(src),
        "original_name": src.name,
        "compressed_path": str(compressed),
        "original_size": src.stat().st_size,
        "compressed_size": compressed.stat().st_size,
        "compression_ratio": 10.0,
        "codec": "gzip",
        "level": 6,
        "sha256": sha,
        "timestamp": "2024-01-01T00:00:00",
        "mode": "chunked",
    }
    return compressed, manifest


# ---------------------------------------------------------------------------
# Tests: hash_file
# ---------------------------------------------------------------------------

class TestHashFile:
    def test_returns_64_char_hex_string(self, sample_file: Path) -> None:
        digest = hash_file(sample_file)
        assert len(digest) == 64
        assert all(c in "0123456789abcdef" for c in digest)

    def test_same_file_same_hash(self, sample_file: Path) -> None:
        h1 = hash_file(sample_file)
        h2 = hash_file(sample_file)
        assert h1 == h2

    def test_different_content_different_hash(self, tmp_path: Path) -> None:
        f1 = tmp_path / "a.bin"
        f2 = tmp_path / "b.bin"
        f1.write_bytes(b"aaa" * 100)
        f2.write_bytes(b"bbb" * 100)
        assert hash_file(f1) != hash_file(f2)

    def test_single_byte_change_changes_hash(self, tmp_path: Path) -> None:
        f1 = tmp_path / "original.bin"
        f2 = tmp_path / "modified.bin"
        data = b"The quick brown fox" * 50
        f1.write_bytes(data)
        # Flip one byte
        modified = bytearray(data)
        modified[0] ^= 0xFF
        f2.write_bytes(bytes(modified))
        assert hash_file(f1) != hash_file(f2)

    def test_known_sha256_value(self, tmp_path: Path) -> None:
        """Validate against a known SHA-256 of 'abc'."""
        import hashlib
        f = tmp_path / "abc.txt"
        f.write_bytes(b"abc")
        expected = hashlib.sha256(b"abc").hexdigest()
        assert hash_file(f) == expected

    def test_empty_file_has_known_hash(self, tmp_path: Path) -> None:
        import hashlib
        f = tmp_path / "empty.bin"
        f.write_bytes(b"")
        expected = hashlib.sha256(b"").hexdigest()
        assert hash_file(f) == expected

    def test_nonexistent_file_raises(self) -> None:
        with pytest.raises(FileNotFoundError):
            hash_file(Path("/no/such/file.bin"))


# ---------------------------------------------------------------------------
# Tests: load_manifest
# ---------------------------------------------------------------------------

class TestLoadManifest:
    def test_load_from_dict(self) -> None:
        m = {"sha256": "abc123", "codec": "gzip"}
        loaded = load_manifest(m)
        assert loaded["sha256"] == "abc123"

    def test_load_from_json_file(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "manifest.json"
        data = {"sha256": "deadbeef" * 8, "codec": "zstd"}
        manifest_file.write_text(json.dumps(data))
        loaded = load_manifest(manifest_file)
        assert loaded["sha256"] == data["sha256"]

    def test_missing_sha256_raises_value_error(self, tmp_path: Path) -> None:
        manifest_file = tmp_path / "manifest.json"
        manifest_file.write_text(json.dumps({"codec": "gzip"}))
        with pytest.raises(ValueError, match="sha256"):
            load_manifest(manifest_file)

    def test_missing_file_raises_not_found(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            load_manifest(tmp_path / "ghost.json")

    def test_invalid_json_raises(self, tmp_path: Path) -> None:
        f = tmp_path / "bad.json"
        f.write_text("not valid json {{")
        with pytest.raises(json.JSONDecodeError):
            load_manifest(f)


# ---------------------------------------------------------------------------
# Tests: verify_file
# ---------------------------------------------------------------------------

class TestVerifyFile:
    def test_correct_manifest_passes(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        result = verify_file(compressed, manifest, raise_on_failure=False)
        assert result.passed is True

    def test_returns_verification_result(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        result = verify_file(compressed, manifest)
        assert isinstance(result, VerificationResult)

    def test_tampered_file_fails(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        # Corrupt the file
        data = bytearray(compressed.read_bytes())
        data[-1] ^= 0xFF
        compressed.write_bytes(bytes(data))
        result = verify_file(compressed, manifest, raise_on_failure=False)
        assert result.passed is False

    def test_tampered_file_raises_integrity_error(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        data = bytearray(compressed.read_bytes())
        data[-1] ^= 0xFF
        compressed.write_bytes(bytes(data))
        with pytest.raises(IntegrityError):
            verify_file(compressed, manifest, raise_on_failure=True)

    def test_wrong_hash_in_manifest_fails(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        manifest["sha256"] = "0" * 64  # Wrong hash
        result = verify_file(compressed, manifest, raise_on_failure=False)
        assert result.passed is False

    def test_result_contains_both_hashes(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        result = verify_file(compressed, manifest)
        assert len(result.expected_hash) == 64
        assert len(result.actual_hash) == 64

    def test_verify_from_json_file(
        self, compressed_file_and_manifest: tuple[Path, dict], tmp_path: Path
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        manifest_file = tmp_path / "manifest.json"
        manifest_file.write_text(json.dumps(manifest))
        result = verify_file(compressed, manifest_file)
        assert result.passed is True

    def test_nonexistent_compressed_file(
        self, compressed_file_and_manifest: tuple[Path, dict], tmp_path: Path
    ) -> None:
        _, manifest = compressed_file_and_manifest
        result = verify_file(
            tmp_path / "ghost.gz", manifest, raise_on_failure=False
        )
        assert result.passed is False

    def test_str_representation_passed(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        result = verify_file(compressed, manifest)
        assert "PASSED" in str(result)

    def test_str_representation_failed(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        manifest["sha256"] = "0" * 64
        result = verify_file(compressed, manifest, raise_on_failure=False)
        assert "FAILED" in str(result)


# ---------------------------------------------------------------------------
# Tests: verify_many
# ---------------------------------------------------------------------------

class TestVerifyMany:
    def test_verifies_multiple_files(
        self, compressed_file_and_manifest: tuple[Path, dict], tmp_path: Path
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        # Create a second file
        f2 = tmp_path / "data2.gz"
        with gzip.open(f2, "wb") as gz:
            gz.write(b"second file content" * 50)
        h2 = hash_file(f2)
        manifest2 = {**manifest, "compressed_path": str(f2), "sha256": h2}

        results = verify_many([(compressed, manifest), (f2, manifest2)])
        assert len(results) == 2
        assert all(r.passed for r in results)

    def test_returns_list_of_verification_results(
        self, compressed_file_and_manifest: tuple[Path, dict]
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        results = verify_many([(compressed, manifest)])
        assert isinstance(results, list)
        assert isinstance(results[0], VerificationResult)

    def test_one_failure_does_not_stop_others(
        self, compressed_file_and_manifest: tuple[Path, dict], tmp_path: Path
    ) -> None:
        compressed, manifest = compressed_file_and_manifest
        bad_manifest = {**manifest, "sha256": "0" * 64}
        results = verify_many(
            [(compressed, bad_manifest), (compressed, manifest)],
            raise_on_first_failure=False,
        )
        assert len(results) == 2
        assert results[0].passed is False
        assert results[1].passed is True
