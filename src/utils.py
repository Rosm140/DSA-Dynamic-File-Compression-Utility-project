"""
utils.py — Shared Utilities for Dynamic File Compression Utility
=================================================================
Provides helper functions used across all modules:
- Human-readable file size formatting
- File size retrieval
- Output directory management
- Logger factory
- Codec-to-extension mapping
"""

import logging
import os
from pathlib import Path


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CODEC_EXTENSIONS: dict[str, str] = {
    "gzip": ".gz",
    "bz2": ".bz2",
    "lzma": ".xz",
    "zstd": ".zst",
    "brotli": ".br",
    "none": "",          # already compressed, no output extension added
}

CHUNK_SIZE: int = 65536  # 64 KB — default read/write chunk size

LARGE_FILE_THRESHOLD: int = 50 * 1024 * 1024  # 50 MB — switch to streaming


# ---------------------------------------------------------------------------
# File Size Helpers
# ---------------------------------------------------------------------------

def get_file_size(path: Path) -> int:
    """Return the size of a file in bytes.

    Args:
        path: Path to the file.

    Returns:
        File size in bytes.

    Raises:
        FileNotFoundError: If the path does not exist.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")
    return path.stat().st_size


def human_readable_size(num_bytes: int) -> str:
    """Convert a byte count into a human-readable string.

    Examples:
        1023        → "1023 B"
        1024        → "1.00 KB"
        1048576     → "1.00 MB"
        1073741824  → "1.00 GB"

    Args:
        num_bytes: Integer byte count.

    Returns:
        Human-readable string with unit suffix.
    """
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(num_bytes) < 1024.0:
            if unit == "B":
                return f"{num_bytes} B"
            return f"{num_bytes:.2f} {unit}"
        num_bytes /= 1024.0
    return f"{num_bytes:.2f} PB"


# ---------------------------------------------------------------------------
# Path / Directory Helpers
# ---------------------------------------------------------------------------

def ensure_output_dir(path: Path) -> Path:
    """Create a directory (and all parents) if it does not already exist.

    Args:
        path: Directory path to create.

    Returns:
        The same path, guaranteed to exist as a directory.
    """
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_extension_for_codec(codec: str) -> str:
    """Return the file extension for a given codec name.

    Args:
        codec: One of 'gzip', 'bz2', 'lzma', 'zstd', 'brotli', 'none'.

    Returns:
        Extension string including the leading dot (e.g. '.gz'), or '' if none.

    Raises:
        ValueError: If the codec name is not recognised.
    """
    codec = codec.lower()
    if codec not in CODEC_EXTENSIONS:
        raise ValueError(
            f"Unknown codec '{codec}'. "
            f"Valid options: {', '.join(CODEC_EXTENSIONS.keys())}"
        )
    return CODEC_EXTENSIONS[codec]


def build_output_path(input_path: Path, codec: str, output_dir: Path | None = None) -> Path:
    """Construct the output file path for a compressed file.

    The output filename is: <original_name><codec_extension>
    placed in output_dir (if supplied) or the same directory as input_path.

    Args:
        input_path: Path to the original (uncompressed) file.
        codec: Compression codec name.
        output_dir: Optional directory to write output into.

    Returns:
        Full output Path object.
    """
    ext = get_extension_for_codec(codec)
    out_name = input_path.name + ext
    if output_dir:
        ensure_output_dir(output_dir)
        return Path(output_dir) / out_name
    return input_path.parent / out_name


# ---------------------------------------------------------------------------
# Compression Ratio Helper
# ---------------------------------------------------------------------------

def compression_ratio(original_size: int, compressed_size: int) -> float:
    """Calculate compression ratio as a percentage size reduction.

    A ratio of 60.0 means the compressed file is 60% smaller than the original.

    Args:
        original_size: Size of the original file in bytes.
        compressed_size: Size of the compressed file in bytes.

    Returns:
        Percentage reduction (0.0 – 100.0). Returns 0.0 if original_size is 0.
    """
    if original_size == 0:
        return 0.0
    return round((1.0 - compressed_size / original_size) * 100, 2)


# ---------------------------------------------------------------------------
# Logger Factory
# ---------------------------------------------------------------------------

def setup_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """Create and configure a logger with a consistent format.

    All loggers write to stdout with format:
        [LEVEL] module_name: message

    Args:
        name: Logger name, typically __name__ of the calling module.
        level: Logging level (default: INFO).

    Returns:
        Configured Logger instance.
    """
    logger = logging.getLogger(name)

    # Avoid adding duplicate handlers if called multiple times
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    logger.setLevel(level)
    return logger


# ---------------------------------------------------------------------------
# Manifest Path Helper
# ---------------------------------------------------------------------------

def manifest_path_for(compressed_path: Path) -> Path:
    """Return the canonical path for the manifest JSON of a compressed file.

    Convention: <compressed_file>.manifest.json

    Args:
        compressed_path: Path to the compressed output file.

    Returns:
        Path for the associated manifest JSON file.
    """
    return Path(str(compressed_path) + ".manifest.json")
