"""
strategy.py — Compression Strategy Selection Module
=====================================================
Consumes a FileProfile from detector.py and determines the optimal
compression codec, level, and processing mode.

Decision Logic:
  1. Already compressed → skip (codec='none')
  2. Pure text / high text ratio → brotli (best for HTTP/web) or lzma (best ratio)
  3. JSON / CSV / structured text → zstd level 3 (speed + ratio balance)
  4. Low entropy binary (<5.0) → zstd level 6 (structured binary)
  5. Medium entropy binary → gzip level 6 (universal, fast)
  6. High entropy → gzip level 1 (minimal CPU waste, marginal gain)

Processing Mode:
  - file_size > 50 MB       → streaming
  - multiple files provided → parallel
  - default                  → chunked

Codec Availability:
  - gzip, bz2, lzma are Python stdlib — always available
  - zstd requires 'zstandard' package
  - brotli requires 'brotli' package
  Both optional packages are handled with graceful fallbacks.
"""

from dataclasses import dataclass
from pathlib import Path

from src.detector import FileProfile
from src.utils import LARGE_FILE_THRESHOLD, setup_logger

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# Availability Checks for Optional Codecs
# ---------------------------------------------------------------------------

def _is_zstd_available() -> bool:
    """Check whether the zstandard package is importable."""
    try:
        import zstandard  # noqa: F401
        return True
    except ImportError:
        return False


def _is_brotli_available() -> bool:
    """Check whether the brotli package is importable."""
    try:
        import brotli  # noqa: F401
        return True
    except ImportError:
        return False


ZSTD_AVAILABLE: bool = _is_zstd_available()
BROTLI_AVAILABLE: bool = _is_brotli_available()


# ---------------------------------------------------------------------------
# CompressionStrategy Dataclass
# ---------------------------------------------------------------------------

@dataclass
class CompressionStrategy:
    """Full compression recommendation for a file.

    Attributes:
        codec:   Codec name: 'gzip' | 'bz2' | 'lzma' | 'zstd' | 'brotli' | 'none'
        level:   Compression level (1–9, codec-specific). 0 means no compression.
        mode:    Processing mode: 'streaming' | 'chunked' | 'parallel'
        reason:  Human-readable explanation of why this strategy was chosen.
        skip:    True if compression should be skipped entirely.
    """
    codec: str
    level: int
    mode: str
    reason: str
    skip: bool = False

    def __str__(self) -> str:
        if self.skip:
            return f"CompressionStrategy(SKIP — {self.reason})"
        return (
            f"CompressionStrategy(\n"
            f"  codec={self.codec}\n"
            f"  level={self.level}\n"
            f"  mode={self.mode}\n"
            f"  reason={self.reason}\n"
            f")"
        )


# ---------------------------------------------------------------------------
# Codec Selection Decision Tree
# ---------------------------------------------------------------------------

def select_codec(profile: FileProfile) -> tuple[str, int, str]:
    """Select the best codec and level for a file based on its FileProfile.

    Returns:
        Tuple of (codec_name, compression_level, reason_string).
    """

    # ----------------------------------------------------------------
    # Rule 1: Already compressed → skip
    # ----------------------------------------------------------------
    if profile.is_already_compressed:
        return (
            "none", 0,
            f"File appears already compressed "
            f"(entropy={profile.entropy:.2f}, mime={profile.mime_type}). "
            f"Skipping compression."
        )

    # ----------------------------------------------------------------
    # Rule 2: Very low entropy → maximise compression ratio
    # Entropy < 3.0: highly repetitive data (e.g. run-length patterns)
    # ----------------------------------------------------------------
    if profile.entropy < 3.0:
        if ZSTD_AVAILABLE:
            return (
                "zstd", 9,
                f"Very low entropy ({profile.entropy:.2f}). "
                f"zstd level 9 for maximum ratio on repetitive data."
            )
        return (
            "lzma", 9,
            f"Very low entropy ({profile.entropy:.2f}). "
            f"lzma level 9 (zstd unavailable). Maximum ratio."
        )

    # ----------------------------------------------------------------
    # Rule 3: Pure text files (text_ratio > 0.85)
    # ----------------------------------------------------------------
    if profile.text_ratio > 0.85:
        # Sub-rule 3a: Web content (HTML, CSS, JS) → brotli
        if profile.mime_type in (
            "text/html", "text/css", "application/javascript",
            "application/json", "text/xml", "application/xml",
        ):
            if BROTLI_AVAILABLE:
                return (
                    "brotli", 6,
                    f"Web content type ({profile.mime_type}) with high text ratio "
                    f"({profile.text_ratio:.2f}). brotli level 6 for best web ratio."
                )
        # Sub-rule 3b: General text → lzma for best ratio
        return (
            "lzma", 6,
            f"High text ratio ({profile.text_ratio:.2f}). "
            f"lzma level 6 for strong text compression ratio."
        )

    # ----------------------------------------------------------------
    # Rule 4: Structured text (JSON, CSV, XML, logs) → zstd
    # Identified by MIME or extension
    # ----------------------------------------------------------------
    structured_mimes = {
        "text/csv", "text/plain", "application/json",
        "text/xml", "application/xml", "text/x-log",
    }
    if profile.mime_type in structured_mimes or profile.text_ratio > 0.60:
        if ZSTD_AVAILABLE:
            return (
                "zstd", 3,
                f"Structured/semi-text content (mime={profile.mime_type}, "
                f"text_ratio={profile.text_ratio:.2f}). "
                f"zstd level 3 for speed + ratio balance."
            )
        return (
            "gzip", 6,
            f"Structured text content. gzip level 6 (zstd unavailable)."
        )

    # ----------------------------------------------------------------
    # Rule 5: Compressible binary (entropy 3.0 – 5.0)
    # e.g. database files, uncompressed executables, BMP images
    # ----------------------------------------------------------------
    if profile.entropy < 5.0:
        if ZSTD_AVAILABLE:
            return (
                "zstd", 6,
                f"Compressible binary (entropy={profile.entropy:.2f}). "
                f"zstd level 6 for good binary compression."
            )
        return (
            "bz2", 6,
            f"Compressible binary (entropy={profile.entropy:.2f}). "
            f"bz2 level 6 (zstd unavailable)."
        )

    # ----------------------------------------------------------------
    # Rule 6: Medium entropy binary (5.0 – 7.0)
    # Still worth trying, but gains will be modest
    # ----------------------------------------------------------------
    if profile.entropy < 7.0:
        return (
            "gzip", 6,
            f"Medium entropy binary (entropy={profile.entropy:.2f}). "
            f"gzip level 6 as universal fallback."
        )

    # ----------------------------------------------------------------
    # Rule 7: High entropy binary (>= 7.0) → minimal compression attempt
    # gzip level 1 is fast; if size increases, caller should detect and skip
    # ----------------------------------------------------------------
    return (
        "gzip", 1,
        f"High entropy (entropy={profile.entropy:.2f}). "
        f"gzip level 1 — minimal effort, compression gain unlikely."
    )


# ---------------------------------------------------------------------------
# Mode Selection
# ---------------------------------------------------------------------------

def select_mode(file_size: int, is_parallel_batch: bool = False) -> str:
    """Determine the processing mode based on file size and batch context.

    Args:
        file_size:         File size in bytes.
        is_parallel_batch: True if called as part of a multi-file batch.

    Returns:
        Mode string: 'streaming' | 'parallel' | 'chunked'.
    """
    if is_parallel_batch:
        return "parallel"
    if file_size > LARGE_FILE_THRESHOLD:
        return "streaming"
    return "chunked"


# ---------------------------------------------------------------------------
# Public API: build_strategy
# ---------------------------------------------------------------------------

def build_strategy(
    profile: FileProfile,
    force_codec: str | None = None,
    force_level: int | None = None,
    is_parallel_batch: bool = False,
) -> CompressionStrategy:
    """Build a CompressionStrategy for a file from its FileProfile.

    This is the main entry point for the strategy module.

    Args:
        profile:           FileProfile from detector.analyse_file().
        force_codec:       Override automatic codec selection.
        force_level:       Override automatic level selection (1–9).
        is_parallel_batch: True if this file is one of many in a batch.

    Returns:
        CompressionStrategy with codec, level, mode, reason, and skip flag.
    """
    # Override path: user specified codec explicitly
    if force_codec:
        force_codec = force_codec.lower()
        valid_codecs = {"gzip", "bz2", "lzma", "zstd", "brotli", "none"}
        if force_codec not in valid_codecs:
            raise ValueError(
                f"Unknown codec '{force_codec}'. "
                f"Valid options: {', '.join(sorted(valid_codecs))}"
            )
        level = force_level if force_level is not None else 6
        mode = select_mode(profile.file_size, is_parallel_batch)
        reason = f"User-specified codec={force_codec}, level={level}."
        skip = force_codec == "none"
        logger.info(
            "Strategy (forced): codec=%s level=%d mode=%s",
            force_codec, level, mode
        )
        return CompressionStrategy(
            codec=force_codec,
            level=level,
            mode=mode,
            reason=reason,
            skip=skip,
        )

    # Auto-select codec and level
    codec, level, reason = select_codec(profile)

    # Allow override of just the level
    if force_level is not None:
        level = force_level
        reason += f" Level overridden to {level} by user."

    mode = select_mode(profile.file_size, is_parallel_batch)
    skip = codec == "none"

    logger.info(
        "Strategy (auto): codec=%s level=%d mode=%s skip=%s",
        codec, level, mode, skip
    )

    return CompressionStrategy(
        codec=codec,
        level=level,
        mode=mode,
        reason=reason,
        skip=skip,
    )


# ---------------------------------------------------------------------------
# Utility: List available codecs
# ---------------------------------------------------------------------------

def available_codecs() -> list[dict]:
    """Return a list of codecs and their availability status.

    Returns:
        List of dicts with keys: codec, available, source, notes.
    """
    return [
        {
            "codec": "gzip",
            "available": True,
            "source": "stdlib",
            "notes": "Universal fallback. Good speed, moderate ratio.",
        },
        {
            "codec": "bz2",
            "available": True,
            "source": "stdlib",
            "notes": "Good ratio. Slower than gzip and zstd.",
        },
        {
            "codec": "lzma",
            "available": True,
            "source": "stdlib",
            "notes": "Best ratio for text. Slowest compression.",
        },
        {
            "codec": "zstd",
            "available": ZSTD_AVAILABLE,
            "source": "pip: zstandard",
            "notes": "Best speed/ratio balance. Recommended for most use cases.",
        },
        {
            "codec": "brotli",
            "available": BROTLI_AVAILABLE,
            "source": "pip: brotli",
            "notes": "Best ratio for web content (HTML, JS, JSON).",
        },
    ]
