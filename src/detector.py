"""
detector.py — File Content Detection Module
============================================
Analyses an input file to determine its content characteristics:
  - MIME type (via mimetypes + magic bytes)
  - Magic byte signature (first 16 bytes)
  - Shannon entropy (compressibility indicator)
  - Text character ratio (text vs binary indicator)

The output is a FileProfile dataclass consumed by strategy.py to
select the optimal compression codec and level.

Shannon Entropy Formula:
    H = -Σ p(x) * log2(p(x))   for each unique byte value x
    Range: 0.0 (all same bytes) → 8.0 (perfectly random bytes)
    High entropy (>7.5) → already compressed / encrypted / random data
    Low entropy (<4.0)  → highly compressible structured data
"""

import math
import mimetypes
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from src.utils import setup_logger

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# Known Magic Byte Signatures
# ---------------------------------------------------------------------------

# Maps a descriptive file type label to its magic byte prefix (bytes).
# Used to cross-validate or override MIME guesses.
MAGIC_SIGNATURES: dict[str, bytes] = {
    # Archive / compressed formats (already compressed → skip compression)
    "zip":   b"PK\x03\x04",
    "gzip":  b"\x1f\x8b",
    "bz2":   b"BZh",
    "xz":    b"\xfd7zXZ\x00",
    "zstd":  b"\x28\xb5\x2f\xfd",
    "brotli_hdr": b"\xce\xb2\xcf\x81",   # unofficial, not always present
    "lz4":   b"\x04\x22\x4d\x18",
    "rar":   b"Rar!",
    "7z":    b"7z\xbc\xaf\x27\x1c",

    # Document formats
    "pdf":   b"%PDF",
    "docx":  b"PK\x03\x04",   # same as zip (Office Open XML)
    "png":   b"\x89PNG\r\n\x1a\n",
    "jpeg":  b"\xff\xd8\xff",
    "gif87": b"GIF87a",
    "gif89": b"GIF89a",
    "bmp":   b"BM",
    "webp":  b"RIFF",
    "tiff_le": b"II*\x00",
    "tiff_be": b"MM\x00*",

    # Executable / binary formats
    "elf":   b"\x7fELF",
    "exe":   b"MZ",
    "macho": b"\xfe\xed\xfa\xce",

    # Media formats (already compressed)
    "mp3":   b"ID3",
    "mp4":   b"\x00\x00\x00\x18ftyp",
    "flac":  b"fLaC",
    "ogg":   b"OggS",
    "wav":   b"RIFF",

    # Misc
    "sqlite": b"SQLite format 3\x00",
}

# File types that are already compressed — compression will yield no benefit
ALREADY_COMPRESSED_MIMES: frozenset[str] = frozenset({
    "application/zip",
    "application/x-gzip",
    "application/gzip",
    "application/x-bzip2",
    "application/x-xz",
    "application/x-7z-compressed",
    "application/x-rar-compressed",
    "application/vnd.rar",
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "audio/mpeg",
    "audio/ogg",
    "audio/flac",
    "video/mp4",
    "video/x-matroska",
    "video/webm",
    "application/x-lz4",
    "application/zstd",
})

ALREADY_COMPRESSED_MAGIC_TYPES: frozenset[str] = frozenset({
    "zip", "gzip", "bz2", "xz", "zstd", "lz4", "rar", "7z",
    "jpeg", "png", "gif87", "gif89", "webp",
    "mp3", "mp4", "flac", "ogg",
})


# ---------------------------------------------------------------------------
# FileProfile Dataclass
# ---------------------------------------------------------------------------

@dataclass
class FileProfile:
    """Aggregated content profile for an input file.

    Attributes:
        path:                 Absolute path to the file.
        file_size:            Size in bytes.
        mime_type:            Detected MIME type string.
        magic_label:          Label of matching magic signature, or 'unknown'.
        magic_bytes:          First 16 raw bytes of the file.
        entropy:              Shannon entropy (0.0 – 8.0).
        text_ratio:           Fraction of printable ASCII bytes (0.0 – 1.0).
        is_binary:            True if text_ratio < 0.85.
        is_already_compressed: True if content appears already compressed.
        encoding:             Detected character encoding hint (utf-8 / binary).
    """
    path: Path
    file_size: int
    mime_type: str
    magic_label: str
    magic_bytes: bytes
    entropy: float
    text_ratio: float
    is_binary: bool
    is_already_compressed: bool
    encoding: str
    detected_types: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return (
            f"FileProfile(\n"
            f"  path={self.path.name}\n"
            f"  size={self.file_size:,} bytes\n"
            f"  mime={self.mime_type}\n"
            f"  magic={self.magic_label}\n"
            f"  entropy={self.entropy:.3f}\n"
            f"  text_ratio={self.text_ratio:.3f}\n"
            f"  is_binary={self.is_binary}\n"
            f"  already_compressed={self.is_already_compressed}\n"
            f")"
        )


# ---------------------------------------------------------------------------
# Core Detection Functions
# ---------------------------------------------------------------------------

def detect_mime(path: Path) -> str:
    """Guess MIME type from file extension using the mimetypes module.

    Falls back to 'application/octet-stream' for unknown extensions.

    Args:
        path: Path to the file.

    Returns:
        MIME type string, e.g. 'text/plain', 'application/json'.
    """
    mime, _ = mimetypes.guess_type(str(path))
    if mime is None:
        return "application/octet-stream"
    return mime


def read_magic_bytes(path: Path, num_bytes: int = 16) -> bytes:
    """Read the first N bytes of a file (magic bytes / file signature).

    Args:
        path:      Path to the file.
        num_bytes: Number of bytes to read (default 16).

    Returns:
        Bytes object, possibly shorter than num_bytes if file is small.
    """
    path = Path(path)
    try:
        with path.open("rb") as fh:
            return fh.read(num_bytes)
    except OSError as exc:
        logger.warning("Could not read magic bytes from %s: %s", path, exc)
        return b""


def identify_magic_label(magic: bytes) -> str:
    """Match magic bytes against the known signature table.

    Iterates through MAGIC_SIGNATURES and returns the label of the
    first match whose bytes are a prefix of the provided magic bytes.

    Args:
        magic: First 16 bytes of the file.

    Returns:
        Label string (e.g. 'gzip', 'png') or 'unknown'.
    """
    for label, signature in MAGIC_SIGNATURES.items():
        if magic.startswith(signature):
            return label
    return "unknown"


def calculate_entropy(path: Path, sample_size: int = 1024 * 1024) -> float:
    """Calculate Shannon entropy of file content.

    Reads up to sample_size bytes, counts byte frequency, then computes:
        H = -Σ (count/total) * log2(count/total)

    Entropy interpretation:
        0.0 – 3.0  → Very compressible (repeated patterns)
        3.0 – 5.0  → Moderately compressible (structured data)
        5.0 – 7.5  → Low compressibility (mixed content)
        7.5 – 8.0  → Already compressed / random / encrypted

    Args:
        path:        Path to the file.
        sample_size: Maximum bytes to sample (default 1 MB).

    Returns:
        Float entropy value in range [0.0, 8.0].
    """
    path = Path(path)
    try:
        with path.open("rb") as fh:
            data = fh.read(sample_size)
    except OSError as exc:
        logger.warning("Could not read file for entropy calculation: %s", exc)
        return 0.0

    if not data:
        return 0.0

    total = len(data)
    counts = Counter(data)
    entropy = 0.0
    for count in counts.values():
        probability = count / total
        entropy -= probability * math.log2(probability)

    return round(entropy, 4)


def calculate_text_ratio(path: Path, sample_size: int = 8192) -> float:
    """Calculate the fraction of bytes that are printable ASCII characters.

    Printable ASCII: bytes in the range 0x09–0x0D (tab, newline, CR) plus
    0x20–0x7E (space through ~).

    Args:
        path:        Path to the file.
        sample_size: Bytes to sample (default 8 KB).

    Returns:
        Float in range [0.0, 1.0]. Values above 0.85 indicate text files.
    """
    path = Path(path)
    try:
        with path.open("rb") as fh:
            sample = fh.read(sample_size)
    except OSError as exc:
        logger.warning("Could not read file for text ratio: %s", exc)
        return 0.0

    if not sample:
        return 0.0

    printable_count = sum(
        1 for byte in sample
        if (0x09 <= byte <= 0x0D) or (0x20 <= byte <= 0x7E)
    )
    return round(printable_count / len(sample), 4)


def _detect_encoding(text_ratio: float, magic_bytes: bytes) -> str:
    """Infer a basic encoding hint from text ratio and magic bytes.

    Args:
        text_ratio:  Computed text ratio.
        magic_bytes: First bytes of the file.

    Returns:
        'utf-8', 'utf-16', or 'binary'.
    """
    # UTF-16 BOM
    if magic_bytes[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    # UTF-8 BOM
    if magic_bytes[:3] == b"\xef\xbb\xbf":
        return "utf-8"
    if text_ratio >= 0.85:
        return "utf-8"
    return "binary"


def _is_already_compressed(mime_type: str, magic_label: str, entropy: float) -> bool:
    """Determine whether a file is already in a compressed format.

    Three signals used:
      1. MIME type matches known compressed formats
      2. Magic bytes match a compressed format signature
      3. Shannon entropy is very high (>= 7.8) — characteristic of
         compressed/encrypted/random data

    Args:
        mime_type:   Detected MIME type.
        magic_label: Label from magic byte matching.
        entropy:     Shannon entropy.

    Returns:
        True if the file is almost certainly already compressed.
    """
    if mime_type in ALREADY_COMPRESSED_MIMES:
        return True
    if magic_label in ALREADY_COMPRESSED_MAGIC_TYPES:
        return True
    if entropy >= 7.8:
        return True
    return False


# ---------------------------------------------------------------------------
# Public API: analyse_file
# ---------------------------------------------------------------------------

def analyse_file(path: Path) -> FileProfile:
    """Build a complete FileProfile for the given file.

    This is the main entry point for the detector module.
    Runs all detection steps and assembles the result.

    Args:
        path: Path to the input file.

    Returns:
        FileProfile dataclass with all detection results populated.

    Raises:
        FileNotFoundError: If the path does not exist.
        ValueError:        If the path points to a directory.
    """
    path = Path(path).resolve()

    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    if path.is_dir():
        raise ValueError(
            f"'{path}' is a directory. "
            "Use archive.compress_folder() for directory compression."
        )

    logger.info("Analysing file: %s", path.name)

    file_size = path.stat().st_size
    mime_type = detect_mime(path)
    magic_bytes = read_magic_bytes(path)
    magic_label = identify_magic_label(magic_bytes)
    entropy = calculate_entropy(path)
    text_ratio = calculate_text_ratio(path)
    is_binary = text_ratio < 0.85
    encoding = _detect_encoding(text_ratio, magic_bytes)
    already_compressed = _is_already_compressed(mime_type, magic_label, entropy)

    detected_types: list[str] = []
    if mime_type != "application/octet-stream":
        detected_types.append(f"mime:{mime_type}")
    if magic_label != "unknown":
        detected_types.append(f"magic:{magic_label}")

    profile = FileProfile(
        path=path,
        file_size=file_size,
        mime_type=mime_type,
        magic_label=magic_label,
        magic_bytes=magic_bytes,
        entropy=entropy,
        text_ratio=text_ratio,
        is_binary=is_binary,
        is_already_compressed=already_compressed,
        encoding=encoding,
        detected_types=detected_types,
    )

    logger.debug("FileProfile: entropy=%.3f, text_ratio=%.3f, already_compressed=%s",
                 entropy, text_ratio, already_compressed)
    return profile
