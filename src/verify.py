"""
verify.py — SHA-256 File Integrity Verification Module
=======================================================
Computes the SHA-256 hash of any file and verifies it against a stored
manifest. This module is called after every compression operation to
guarantee that the output file is not corrupted.

Why SHA-256?
  - Produces a 256-bit (32-byte) hex digest
  - Collision-resistant: two different files will not share a hash
  - Detects single-byte corruption anywhere in the file
  - Industry-standard for file integrity in backup and storage systems

Architecture Note:
  - hash_file() reads in 64 KB chunks to support files of any size
    without loading the entire file into memory
  - verify_file() accepts either a manifest dict or a Path to manifest JSON
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from src.utils import CHUNK_SIZE, setup_logger

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# Custom Exception
# ---------------------------------------------------------------------------

class IntegrityError(Exception):
    """Raised when a file's SHA-256 hash does not match the expected value."""
    pass


# ---------------------------------------------------------------------------
# VerificationResult Dataclass
# ---------------------------------------------------------------------------

@dataclass
class VerificationResult:
    """Result of a SHA-256 integrity check.

    Attributes:
        path:          Path to the file that was checked.
        expected_hash: SHA-256 hex string from the manifest.
        actual_hash:   SHA-256 hex string computed from the file.
        passed:        True if both hashes match exactly.
        error:         Optional error message if verification could not run.
    """
    path: Path
    expected_hash: str
    actual_hash: str
    passed: bool
    error: str | None = None

    def __str__(self) -> str:
        status = "PASSED ✓" if self.passed else "FAILED ✗"
        return (
            f"VerificationResult(\n"
            f"  file={self.path.name}\n"
            f"  status={status}\n"
            f"  expected={self.expected_hash[:16]}...\n"
            f"  actual  ={self.actual_hash[:16]}...\n"
            f")"
        )


# ---------------------------------------------------------------------------
# Core Functions
# ---------------------------------------------------------------------------

def hash_file(path: Path) -> str:
    """Compute the SHA-256 hex digest of a file.

    Reads the file in 64 KB chunks to avoid loading it fully into memory.
    This makes it safe for files of any size (tested up to multi-GB).

    Args:
        path: Path to the file to hash.

    Returns:
        Lowercase hexadecimal SHA-256 digest string (64 characters).

    Raises:
        FileNotFoundError: If the file does not exist.
        OSError:           If the file cannot be read.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Cannot hash non-existent file: {path}")

    sha256 = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(CHUNK_SIZE)
                if not chunk:
                    break
                sha256.update(chunk)
    except OSError as exc:
        logger.error("Failed to read file for hashing: %s — %s", path, exc)
        raise

    digest = sha256.hexdigest()
    logger.debug("SHA-256 of %s: %s", path.name, digest[:16] + "...")
    return digest


def load_manifest(manifest_source: dict | Path) -> dict:
    """Load a manifest from either a dict or a JSON file path.

    Args:
        manifest_source: Either a manifest dict (already parsed) or
                         a Path to a .manifest.json file.

    Returns:
        Manifest dict.

    Raises:
        FileNotFoundError: If the manifest file path does not exist.
        ValueError:        If the manifest is missing the 'sha256' key.
        json.JSONDecodeError: If the manifest file is not valid JSON.
    """
    if isinstance(manifest_source, dict):
        manifest = manifest_source
    else:
        manifest_path = Path(manifest_source)
        if not manifest_path.exists():
            raise FileNotFoundError(f"Manifest file not found: {manifest_path}")
        with manifest_path.open("r", encoding="utf-8") as fh:
            manifest = json.load(fh)

    if "sha256" not in manifest:
        raise ValueError(
            "Manifest does not contain a 'sha256' field. "
            "Cannot verify file integrity."
        )
    return manifest


def verify_file(
    compressed_path: Path,
    manifest_source: dict | Path,
    raise_on_failure: bool = True,
) -> VerificationResult:
    """Verify the integrity of a compressed file against its manifest.

    Computes the SHA-256 of compressed_path and compares it to the
    'sha256' value stored in manifest_source.

    Args:
        compressed_path:  Path to the compressed file to verify.
        manifest_source:  Manifest dict or Path to manifest JSON file.
        raise_on_failure: If True, raises IntegrityError on hash mismatch.
                          If False, returns VerificationResult with passed=False.

    Returns:
        VerificationResult with passed=True if hashes match.

    Raises:
        IntegrityError:    If hashes differ and raise_on_failure=True.
        FileNotFoundError: If the compressed file or manifest file is missing.
    """
    compressed_path = Path(compressed_path)

    # Load expected hash from manifest
    try:
        manifest = load_manifest(manifest_source)
        expected_hash = manifest["sha256"]
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        logger.error("Failed to load manifest: %s", exc)
        return VerificationResult(
            path=compressed_path,
            expected_hash="",
            actual_hash="",
            passed=False,
            error=str(exc),
        )

    # Compute actual hash
    try:
        actual_hash = hash_file(compressed_path)
    except (FileNotFoundError, OSError) as exc:
        logger.error("Failed to hash compressed file: %s", exc)
        return VerificationResult(
            path=compressed_path,
            expected_hash=expected_hash,
            actual_hash="",
            passed=False,
            error=str(exc),
        )

    passed = actual_hash == expected_hash
    result = VerificationResult(
        path=compressed_path,
        expected_hash=expected_hash,
        actual_hash=actual_hash,
        passed=passed,
    )

    if passed:
        logger.info("Integrity check PASSED for: %s", compressed_path.name)
    else:
        logger.error(
            "Integrity check FAILED for: %s\n"
            "  Expected: %s\n"
            "  Got:      %s",
            compressed_path.name,
            expected_hash,
            actual_hash,
        )
        if raise_on_failure:
            raise IntegrityError(
                f"SHA-256 mismatch for '{compressed_path.name}'.\n"
                f"Expected: {expected_hash}\n"
                f"Got:      {actual_hash}\n"
                f"The file may be corrupted or tampered with."
            )

    return result


def verify_many(
    file_manifest_pairs: list[tuple[Path, dict | Path]],
    raise_on_first_failure: bool = False,
) -> list[VerificationResult]:
    """Verify the integrity of multiple compressed files.

    Args:
        file_manifest_pairs:       List of (compressed_path, manifest_source) tuples.
        raise_on_first_failure:    If True, raises IntegrityError at first mismatch.

    Returns:
        List of VerificationResult objects, one per input pair.
    """
    results: list[VerificationResult] = []
    for compressed_path, manifest_source in file_manifest_pairs:
        result = verify_file(
            compressed_path,
            manifest_source,
            raise_on_failure=raise_on_first_failure,
        )
        results.append(result)

    passed_count = sum(1 for r in results if r.passed)
    logger.info(
        "Batch verification: %d/%d files passed.", passed_count, len(results)
    )
    return results
