"""
archive.py — Folder Archiving Module
======================================
Compresses and decompresses entire directory trees.

Strategy:
  - tar is used to bundle the folder structure (preserves paths,
    permissions, and symlinks)
  - zstd provides the compression layer for speed + ratio
  - Output: <folder_name>.tar.zst

Why tar + zstd?
  - tar is the Unix standard for directory bundling
  - zstd is significantly faster than gzip/bz2 at equivalent ratios
  - .tar.zst is widely supported and extractable with standard tools

Architecture:
  compress_folder():
    folder → tarfile (streaming) → zstd compressor → .tar.zst file

  decompress_archive():
    .tar.zst file → zstd decompressor → tarfile (streaming) → extracted folder

Fallback:
  If zstandard is not installed, falls back to tar.gz (gzip).
"""

import gzip
import io
import json
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

from src.utils import (
    compression_ratio,
    ensure_output_dir,
    human_readable_size,
    manifest_path_for,
    setup_logger,
)
from src.verify import hash_file

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# Optional zstd import
# ---------------------------------------------------------------------------

try:
    import zstandard as zstd
    ZSTD_AVAILABLE = True
except ImportError:
    ZSTD_AVAILABLE = False
    logger.warning(
        "zstandard not installed. Archive compression falls back to gzip."
    )


# ---------------------------------------------------------------------------
# ArchiveResult Dataclass
# ---------------------------------------------------------------------------

@dataclass
class ArchiveResult:
    """Result of a folder compression or decompression operation.

    Attributes:
        input_folder:    Original folder path.
        output_path:     Compressed archive path (.tar.zst or .tar.gz).
        manifest_path:   Path to the saved manifest JSON.
        original_size:   Total size of all files in the folder (bytes).
        compressed_size: Size of the compressed archive (bytes).
        ratio:           Size reduction percentage.
        codec:           Codec used ('zstd' or 'gzip').
        file_count:      Number of files included in the archive.
        file_list:       List of relative paths of archived files.
        sha256:          SHA-256 digest of the archive file.
        elapsed_seconds: Compression time.
    """
    input_folder: Path
    output_path: Path
    manifest_path: Path
    original_size: int
    compressed_size: int
    ratio: float
    codec: str
    file_count: int
    file_list: list[str]
    sha256: str
    elapsed_seconds: float

    def summary(self) -> str:
        """Return a human-readable summary line."""
        return (
            f"{self.input_folder.name}/"
            f"  {self.file_count} files"
            f"  {human_readable_size(self.original_size)}"
            f" → {human_readable_size(self.compressed_size)}"
            f"  ({self.ratio:.1f}% smaller)"
            f"  [{self.codec}]"
            f"  {self.elapsed_seconds:.2f}s"
        )

    def to_manifest_dict(self) -> dict:
        """Return a JSON-serialisable manifest dict."""
        from datetime import datetime
        return {
            "input_folder":    str(self.input_folder),
            "output_path":     str(self.output_path),
            "original_size":   self.original_size,
            "compressed_size": self.compressed_size,
            "ratio":           self.ratio,
            "codec":           self.codec,
            "file_count":      self.file_count,
            "file_list":       self.file_list,
            "sha256":          self.sha256,
            "elapsed_seconds": self.elapsed_seconds,
            "timestamp":       datetime.now().isoformat(),
        }


# ---------------------------------------------------------------------------
# Helper: Calculate folder size
# ---------------------------------------------------------------------------

def _folder_size(folder: Path) -> tuple[int, list[str]]:
    """Recursively calculate total size and file list for a folder.

    Args:
        folder: Path to the directory.

    Returns:
        Tuple of (total_bytes, list_of_relative_paths).
    """
    total = 0
    file_list: list[str] = []
    for item in sorted(folder.rglob("*")):
        if item.is_file():
            total += item.stat().st_size
            file_list.append(str(item.relative_to(folder)))
    return total, file_list


# ---------------------------------------------------------------------------
# Compression: tar + zstd
# ---------------------------------------------------------------------------

def _compress_tar_zstd(folder: Path, output_path: Path, level: int = 3) -> None:
    """Bundle a folder into a tar archive, then compress with zstd.

    Uses zstd's stream_writer for memory-efficient pipeline:
        files → tarfile streaming → zstd compressor → output file

    Args:
        folder:      Source directory.
        output_path: Destination .tar.zst file.
        level:       zstd compression level (1–22, default 3).
    """
    cctx = zstd.ZstdCompressor(level=level)
    with output_path.open("wb") as raw_out:
        with cctx.stream_writer(raw_out, closefd=False) as zst_out:
            # tarfile writes to the zstd stream
            with tarfile.open(fileobj=zst_out, mode="w|") as tar:
                tar.add(folder, arcname=folder.name)
    logger.debug("tar+zstd archive written: %s", output_path)


def _compress_tar_gzip(folder: Path, output_path: Path, level: int = 6) -> None:
    """Bundle a folder into a tar.gz archive (fallback when zstd unavailable).

    Args:
        folder:      Source directory.
        output_path: Destination .tar.gz file.
        level:       gzip compression level (1–9, default 6).
    """
    with tarfile.open(output_path, mode="w:gz", compresslevel=level) as tar:
        tar.add(folder, arcname=folder.name)
    logger.debug("tar+gzip archive written: %s", output_path)


# ---------------------------------------------------------------------------
# Decompression
# ---------------------------------------------------------------------------

def _decompress_tar_zstd(archive_path: Path, output_dir: Path) -> None:
    """Decompress a .tar.zst archive into output_dir.

    Args:
        archive_path: Path to the .tar.zst file.
        output_dir:   Directory to extract into.
    """
    dctx = zstd.ZstdDecompressor()
    with archive_path.open("rb") as raw_in:
        with dctx.stream_reader(raw_in) as zst_in:
            with tarfile.open(fileobj=zst_in, mode="r|") as tar:
                tar.extractall(path=output_dir)


def _decompress_tar_gzip(archive_path: Path, output_dir: Path) -> None:
    """Decompress a .tar.gz archive into output_dir.

    Args:
        archive_path: Path to the .tar.gz file.
        output_dir:   Directory to extract into.
    """
    with tarfile.open(archive_path, mode="r:gz") as tar:
        tar.extractall(path=output_dir)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compress_folder(
    folder: Path,
    output_dir: Path | None = None,
    level: int = 3,
    skip_verification: bool = False,
) -> ArchiveResult:
    """Compress an entire folder into a single archive.

    Uses tar + zstd if zstandard is available, otherwise tar + gzip.

    Args:
        folder:             Path to the source directory.
        output_dir:         Where to write the archive (default: parent of folder).
        level:              Compression level (default 3).
        skip_verification:  If True, skip post-compression hash check.

    Returns:
        ArchiveResult with all metadata populated.

    Raises:
        FileNotFoundError: If folder does not exist.
        NotADirectoryError: If folder is not a directory.
    """
    folder = Path(folder).resolve()

    if not folder.exists():
        raise FileNotFoundError(f"Folder not found: {folder}")
    if not folder.is_dir():
        raise NotADirectoryError(
            f"'{folder}' is not a directory. "
            "Use compress_file() for single files."
        )

    # Determine output path
    if output_dir:
        ensure_output_dir(output_dir)
        out_dir = Path(output_dir)
    else:
        out_dir = folder.parent

    codec = "zstd" if ZSTD_AVAILABLE else "gzip"
    ext = ".tar.zst" if ZSTD_AVAILABLE else ".tar.gz"
    output_path = out_dir / (folder.name + ext)

    logger.info(
        "Archiving folder: %s → %s [%s L%d]",
        folder.name, output_path.name, codec, level
    )

    # Calculate original size and file list
    original_size, file_list = _folder_size(folder)
    file_count = len(file_list)

    logger.info(
        "  %d files, total %s",
        file_count,
        human_readable_size(original_size)
    )

    # Compress
    start_time = time.monotonic()
    if ZSTD_AVAILABLE:
        _compress_tar_zstd(folder, output_path, level)
    else:
        _compress_tar_gzip(folder, output_path, level)
    elapsed = time.monotonic() - start_time

    compressed_size = output_path.stat().st_size
    ratio = compression_ratio(original_size, compressed_size)
    sha256 = hash_file(output_path)

    result = ArchiveResult(
        input_folder=folder,
        output_path=output_path,
        manifest_path=Path(""),
        original_size=original_size,
        compressed_size=compressed_size,
        ratio=ratio,
        codec=codec,
        file_count=file_count,
        file_list=file_list,
        sha256=sha256,
        elapsed_seconds=round(elapsed, 3),
    )

    # Write manifest
    manifest_data = result.to_manifest_dict()
    manifest_path = manifest_path_for(output_path)
    with manifest_path.open("w", encoding="utf-8") as fh:
        json.dump(manifest_data, fh, indent=2)
    result.manifest_path = manifest_path
    logger.info("Manifest written: %s", manifest_path.name)

    # Optional verification
    if not skip_verification:
        from src.verify import verify_file
        verify_file(output_path, manifest_data, raise_on_failure=True)

    logger.info(result.summary())
    return result


def decompress_archive(
    archive_path: Path,
    output_dir: Path | None = None,
) -> Path:
    """Decompress a .tar.zst or .tar.gz archive.

    Args:
        archive_path: Path to the archive file.
        output_dir:   Directory to extract into (default: same dir as archive).

    Returns:
        Path to the output directory containing extracted files.

    Raises:
        FileNotFoundError: If archive does not exist.
        ValueError: If the archive extension is not supported.
    """
    archive_path = Path(archive_path).resolve()

    if not archive_path.exists():
        raise FileNotFoundError(f"Archive not found: {archive_path}")

    if output_dir:
        out_dir = Path(output_dir)
    else:
        out_dir = archive_path.parent

    ensure_output_dir(out_dir)

    name = archive_path.name.lower()
    logger.info("Extracting: %s → %s", archive_path.name, out_dir)

    if name.endswith(".tar.zst"):
        if not ZSTD_AVAILABLE:
            raise RuntimeError(
                "zstandard package required to decompress .tar.zst. "
                "Install with: pip install zstandard"
            )
        _decompress_tar_zstd(archive_path, out_dir)

    elif name.endswith(".tar.gz") or name.endswith(".tgz"):
        _decompress_tar_gzip(archive_path, out_dir)

    else:
        raise ValueError(
            f"Unsupported archive format: '{archive_path.suffix}'. "
            "Supported: .tar.zst, .tar.gz, .tgz"
        )

    logger.info("Extraction complete: %s", out_dir)
    return out_dir


def list_archive(archive_path: Path) -> list[str]:
    """List the contents of a .tar.zst or .tar.gz archive without extracting.

    Args:
        archive_path: Path to the archive.

    Returns:
        Sorted list of member names inside the archive.

    Raises:
        FileNotFoundError: If archive does not exist.
        ValueError: If the archive extension is not supported.
    """
    archive_path = Path(archive_path).resolve()

    if not archive_path.exists():
        raise FileNotFoundError(f"Archive not found: {archive_path}")

    name = archive_path.name.lower()
    members: list[str] = []

    if name.endswith(".tar.zst"):
        if not ZSTD_AVAILABLE:
            raise RuntimeError("zstandard required to read .tar.zst contents.")
        dctx = zstd.ZstdDecompressor()
        with archive_path.open("rb") as raw_in:
            with dctx.stream_reader(raw_in) as zst_in:
                with tarfile.open(fileobj=zst_in, mode="r|") as tar:
                    for member in tar:
                        members.append(member.name)

    elif name.endswith(".tar.gz") or name.endswith(".tgz"):
        with tarfile.open(archive_path, mode="r:gz") as tar:
            members = tar.getnames()

    else:
        raise ValueError(
            f"Unsupported format: '{archive_path.suffix}'. "
            "Supported: .tar.zst, .tar.gz"
        )

    return sorted(members)
