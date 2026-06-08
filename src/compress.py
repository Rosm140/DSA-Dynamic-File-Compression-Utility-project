"""
compress.py — Core Compression Engine
=======================================
Implements the actual compression pipeline:
  - Streaming compression  (large files, memory-safe)
  - Chunked compression    (small/medium files, in-memory)
  - Parallel compression   (batch processing of multiple files)
  - Manifest generation    (JSON metadata for every compressed output)
  - Decompression          (for all supported codecs)

Supported Codecs:
  gzip   — stdlib gzip module
  bz2    — stdlib bz2 module
  lzma   — stdlib lzma module (.xz format)
  zstd   — zstandard package (optional, falls back to lzma)
  brotli — brotli package (optional, falls back to gzip)

Manifest Schema (manifest.json):
  {
    "original_path":    "/absolute/path/to/file.txt",
    "original_name":    "file.txt",
    "compressed_path":  "/absolute/path/to/file.txt.zst",
    "original_size":    102400,
    "compressed_size":  40960,
    "compression_ratio": 60.0,
    "codec":            "zstd",
    "level":            3,
    "sha256":           "<hex digest of compressed file>",
    "timestamp":        "2024-01-15T10:30:00.123456",
    "mode":             "chunked"
  }
"""

import bz2
import gzip
import json
import lzma
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from src.detector import analyse_file
from src.strategy import CompressionStrategy, build_strategy
from src.utils import (
    CHUNK_SIZE,
    build_output_path,
    compression_ratio,
    ensure_output_dir,
    get_file_size,
    human_readable_size,
    manifest_path_for,
    setup_logger,
)
from src.verify import hash_file

logger = setup_logger(__name__)


# ---------------------------------------------------------------------------
# Optional codec imports with graceful fallbacks
# ---------------------------------------------------------------------------

try:
    import zstandard as zstd
    ZSTD_AVAILABLE = True
except ImportError:
    ZSTD_AVAILABLE = False
    logger.warning("zstandard not installed. zstd codec unavailable.")

try:
    import brotli
    BROTLI_AVAILABLE = True
except ImportError:
    BROTLI_AVAILABLE = False
    logger.warning("brotli not installed. brotli codec unavailable.")


# ---------------------------------------------------------------------------
# CompressResult Dataclass
# ---------------------------------------------------------------------------

@dataclass
class CompressResult:
    """Result of a single file compression operation.

    Attributes:
        input_path:        Original file path.
        output_path:       Compressed output file path.
        manifest_path:     Path to saved manifest JSON.
        original_size:     Size of the original file in bytes.
        compressed_size:   Size of the compressed output in bytes.
        ratio:             Size reduction percentage (0–100).
        codec:             Codec used.
        level:             Compression level used.
        sha256:            SHA-256 hex digest of the compressed output.
        elapsed_seconds:   Time taken to compress.
        mode:              Processing mode used.
        skipped:           True if compression was skipped.
    """
    input_path: Path
    output_path: Path
    manifest_path: Path
    original_size: int
    compressed_size: int
    ratio: float
    codec: str
    level: int
    sha256: str
    elapsed_seconds: float
    mode: str
    skipped: bool = False

    def summary(self) -> str:
        """Return a human-readable one-line summary."""
        if self.skipped:
            return f"SKIPPED  {self.input_path.name}"
        return (
            f"{self.input_path.name}"
            f"  {human_readable_size(self.original_size)}"
            f" → {human_readable_size(self.compressed_size)}"
            f"  ({self.ratio:.1f}% smaller)"
            f"  [{self.codec} L{self.level}]"
            f"  {self.elapsed_seconds:.2f}s"
        )

    def to_manifest_dict(self) -> dict:
        """Convert to a JSON-serialisable manifest dict."""
        return {
            "original_path":     str(self.input_path),
            "original_name":     self.input_path.name,
            "compressed_path":   str(self.output_path),
            "original_size":     self.original_size,
            "compressed_size":   self.compressed_size,
            "compression_ratio": self.ratio,
            "codec":             self.codec,
            "level":             self.level,
            "sha256":            self.sha256,
            "timestamp":         datetime.now().isoformat(),
            "mode":              self.mode,
            "skipped":           self.skipped,
        }


# ---------------------------------------------------------------------------
# Low-Level Codec Writers
# ---------------------------------------------------------------------------

def _write_gzip(input_path: Path, output_path: Path, level: int) -> None:
    """Write gzip-compressed output via streaming."""
    with input_path.open("rb") as src, \
         gzip.open(output_path, "wb", compresslevel=level) as dst:
        while chunk := src.read(CHUNK_SIZE):
            dst.write(chunk)


def _write_bz2(input_path: Path, output_path: Path, level: int) -> None:
    """Write bz2-compressed output via streaming.
    bz2 stdlib compresses internally; we stream the read side only."""
    with input_path.open("rb") as src, \
         bz2.open(output_path, "wb", compresslevel=level) as dst:
        while chunk := src.read(CHUNK_SIZE):
            dst.write(chunk)


def _write_lzma(input_path: Path, output_path: Path, level: int) -> None:
    """Write lzma/xz-compressed output via streaming."""
    lzma_filters = [{"id": lzma.FILTER_LZMA2, "preset": level}]
    with input_path.open("rb") as src, \
         lzma.open(output_path, "wb", format=lzma.FORMAT_XZ,
                   filters=lzma_filters) as dst:
        while chunk := src.read(CHUNK_SIZE):
            dst.write(chunk)


def _write_zstd(input_path: Path, output_path: Path, level: int,
                dict_data: bytes | None = None) -> None:
    """Write zstd-compressed output via streaming.

    Args:
        input_path:  Source file.
        output_path: Destination .zst file.
        level:       Compression level (1–22 for zstd).
        dict_data:   Optional pre-trained zstd dictionary bytes.
    """
    if not ZSTD_AVAILABLE:
        raise RuntimeError(
            "zstd codec requested but 'zstandard' package is not installed. "
            "Install with: pip install zstandard"
        )

    zstd_dict = None
    if dict_data:
        zstd_dict = zstd.ZstdCompressionDict(dict_data)

    cctx = zstd.ZstdCompressor(level=level, dict_data=zstd_dict)
    with input_path.open("rb") as src, output_path.open("wb") as dst:
        cctx.copy_stream(src, dst, read_size=CHUNK_SIZE, write_size=CHUNK_SIZE)


def _write_brotli(input_path: Path, output_path: Path, level: int) -> None:
    """Write brotli-compressed output.

    Note: The brotli Python library does not expose a streaming API,
    so we read the entire file into memory. Use for files ≤50 MB.
    For larger files, strategy.py falls back to lzma.
    """
    if not BROTLI_AVAILABLE:
        raise RuntimeError(
            "brotli codec requested but 'brotli' package is not installed. "
            "Install with: pip install brotli"
        )
    data = input_path.read_bytes()
    compressed = brotli.compress(data, quality=level)
    output_path.write_bytes(compressed)


# ---------------------------------------------------------------------------
# Codec Dispatcher
# ---------------------------------------------------------------------------

_CODEC_WRITERS: dict[str, Callable] = {
    "gzip":   _write_gzip,
    "bz2":    _write_bz2,
    "lzma":   _write_lzma,
    "zstd":   _write_zstd,
    "brotli": _write_brotli,
}


def _dispatch_compress(
    input_path: Path,
    output_path: Path,
    codec: str,
    level: int,
    dict_data: bytes | None = None,
) -> None:
    """Route compression to the correct codec writer.

    Args:
        input_path:  Source file.
        output_path: Destination compressed file.
        codec:       Codec name string.
        level:       Compression level.
        dict_data:   Optional zstd dictionary bytes.

    Raises:
        ValueError: If codec is not recognised.
    """
    writer = _CODEC_WRITERS.get(codec)
    if writer is None:
        raise ValueError(
            f"Unknown codec '{codec}'. "
            f"Valid: {', '.join(_CODEC_WRITERS.keys())}"
        )
    if codec == "zstd":
        writer(input_path, output_path, level, dict_data)
    else:
        writer(input_path, output_path, level)


# ---------------------------------------------------------------------------
# Decompression
# ---------------------------------------------------------------------------

def decompress_file(
    compressed_path: Path,
    output_dir: Path | None = None,
) -> Path:
    """Decompress a file based on its extension.

    Supports: .gz, .bz2, .xz, .zst, .br

    Args:
        compressed_path: Path to the compressed file.
        output_dir:      Directory to write output to. Defaults to same dir.

    Returns:
        Path to the decompressed output file.

    Raises:
        ValueError: If the file extension is not a recognised compressed format.
        RuntimeError: If a required optional codec is not installed.
    """
    compressed_path = Path(compressed_path)
    stem = compressed_path.stem          # removes last extension

    if output_dir:
        ensure_output_dir(output_dir)
        out_path = Path(output_dir) / stem
    else:
        out_path = compressed_path.parent / stem

    suffix = compressed_path.suffix.lower()

    logger.info("Decompressing %s → %s", compressed_path.name, out_path.name)

    if suffix == ".gz":
        with gzip.open(compressed_path, "rb") as src, out_path.open("wb") as dst:
            while chunk := src.read(CHUNK_SIZE):
                dst.write(chunk)

    elif suffix == ".bz2":
        with bz2.open(compressed_path, "rb") as src, out_path.open("wb") as dst:
            while chunk := src.read(CHUNK_SIZE):
                dst.write(chunk)

    elif suffix == ".xz":
        with lzma.open(compressed_path, "rb") as src, out_path.open("wb") as dst:
            while chunk := src.read(CHUNK_SIZE):
                dst.write(chunk)

    elif suffix == ".zst":
        if not ZSTD_AVAILABLE:
            raise RuntimeError("zstandard package required for .zst decompression.")
        dctx = zstd.ZstdDecompressor()
        with compressed_path.open("rb") as src, out_path.open("wb") as dst:
            dctx.copy_stream(src, dst, read_size=CHUNK_SIZE, write_size=CHUNK_SIZE)

    elif suffix == ".br":
        if not BROTLI_AVAILABLE:
            raise RuntimeError("brotli package required for .br decompression.")
        data = compressed_path.read_bytes()
        out_path.write_bytes(brotli.decompress(data))

    else:
        raise ValueError(
            f"Unrecognised compressed file extension: '{suffix}'. "
            f"Supported: .gz, .bz2, .xz, .zst, .br"
        )

    logger.info("Decompressed to: %s", out_path)
    return out_path


# ---------------------------------------------------------------------------
# Manifest Generator
# ---------------------------------------------------------------------------

def generate_manifest(result: CompressResult) -> Path:
    """Save a CompressResult as a JSON manifest file.

    The manifest file is written to: <compressed_file>.manifest.json

    Args:
        result: CompressResult from compress_file().

    Returns:
        Path to the written manifest JSON file.
    """
    manifest_data = result.to_manifest_dict()
    mpath = manifest_path_for(result.output_path)
    with mpath.open("w", encoding="utf-8") as fh:
        json.dump(manifest_data, fh, indent=2)
    logger.info("Manifest written: %s", mpath.name)
    return mpath


# ---------------------------------------------------------------------------
# Main Compression Function
# ---------------------------------------------------------------------------

def compress_file(
    input_path: Path,
    output_dir: Path | None = None,
    force_codec: str | None = None,
    force_level: int | None = None,
    dict_data: bytes | None = None,
    skip_verification: bool = False,
) -> CompressResult:
    """Compress a single file using automatically selected or forced settings.

    Pipeline:
        1. detect content type (detector.analyse_file)
        2. select strategy (strategy.build_strategy)
        3. compress (codec writer)
        4. hash output (verify.hash_file)
        5. save manifest (generate_manifest)
        6. optional verify (verify.verify_file)

    Args:
        input_path:         Path to the file to compress.
        output_dir:         Directory for compressed output (optional).
        force_codec:        Override codec selection.
        force_level:        Override compression level (1–9).
        dict_data:          Pre-trained zstd dictionary bytes (optional).
        skip_verification:  If True, skips the post-compression hash check.

    Returns:
        CompressResult with all metadata populated.

    Raises:
        FileNotFoundError: If input_path does not exist.
        RuntimeError:      If compression fails.
    """
    input_path = Path(input_path).resolve()
    start_time = time.monotonic()

    # ---- Step 1: Detect ----
    profile = analyse_file(input_path)
    original_size = profile.file_size

    # ---- Step 2: Strategy ----
    strategy = build_strategy(
        profile,
        force_codec=force_codec,
        force_level=force_level,
    )

    # ---- Handle skip case (already compressed) ----
    if strategy.skip:
        logger.info("Skipping compression for %s: %s", input_path.name, strategy.reason)
        elapsed = time.monotonic() - start_time
        result = CompressResult(
            input_path=input_path,
            output_path=input_path,
            manifest_path=Path(""),
            original_size=original_size,
            compressed_size=original_size,
            ratio=0.0,
            codec="none",
            level=0,
            sha256=hash_file(input_path),
            elapsed_seconds=elapsed,
            mode="none",
            skipped=True,
        )
        return result

    # ---- Step 3: Build output path ----
    output_path = build_output_path(input_path, strategy.codec, output_dir)

    logger.info(
        "Compressing: %s (%s) → %s [%s L%d, %s]",
        input_path.name,
        human_readable_size(original_size),
        output_path.name,
        strategy.codec,
        strategy.level,
        strategy.mode,
    )

    # ---- Step 4: Compress ----
    try:
        _dispatch_compress(
            input_path=input_path,
            output_path=output_path,
            codec=strategy.codec,
            level=strategy.level,
            dict_data=dict_data,
        )
    except Exception as exc:
        logger.error("Compression failed for %s: %s", input_path.name, exc)
        # Clean up partial output
        if output_path.exists():
            output_path.unlink()
        raise RuntimeError(f"Compression failed: {exc}") from exc

    elapsed = time.monotonic() - start_time
    compressed_size = get_file_size(output_path)
    ratio = compression_ratio(original_size, compressed_size)

    # ---- Step 5: Hash output ----
    sha256 = hash_file(output_path)

    # ---- Step 6: Build result & write manifest ----
    result = CompressResult(
        input_path=input_path,
        output_path=output_path,
        manifest_path=Path(""),       # filled in after manifest written
        original_size=original_size,
        compressed_size=compressed_size,
        ratio=ratio,
        codec=strategy.codec,
        level=strategy.level,
        sha256=sha256,
        elapsed_seconds=elapsed,
        mode=strategy.mode,
    )
    manifest_path = generate_manifest(result)
    result.manifest_path = manifest_path

    # ---- Step 7: Optional post-compression verify ----
    if not skip_verification:
        from src.verify import verify_file
        verify_file(output_path, result.to_manifest_dict(), raise_on_failure=True)

    logger.info(result.summary())
    return result


# ---------------------------------------------------------------------------
# Parallel Batch Compression
# ---------------------------------------------------------------------------

def compress_many(
    input_paths: list[Path],
    output_dir: Path | None = None,
    force_codec: str | None = None,
    force_level: int | None = None,
    max_workers: int = 4,
    skip_verification: bool = False,
) -> list[CompressResult]:
    """Compress multiple files in parallel using a thread pool.

    Uses ThreadPoolExecutor. Each file is compressed independently.
    Results are returned in the same order as input_paths.

    Args:
        input_paths:        List of file paths to compress.
        output_dir:         Directory for all compressed outputs.
        force_codec:        Override codec for all files.
        force_level:        Override level for all files.
        max_workers:        Number of parallel worker threads.
        skip_verification:  If True, skip post-compression hash check.

    Returns:
        List of CompressResult objects, in input order.
        Failed files produce a CompressResult with ratio=0 and a note in mode.
    """
    input_paths = [Path(p) for p in input_paths]
    results: list[CompressResult | None] = [None] * len(input_paths)
    index_map: dict[int, int] = {}   # future_id → list index

    logger.info(
        "Starting parallel compression: %d files, %d workers",
        len(input_paths),
        max_workers,
    )

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(
                compress_file,
                path,
                output_dir,
                force_codec,
                force_level,
                None,               # dict_data — not supported in batch
                skip_verification,
            ): i
            for i, path in enumerate(input_paths)
        }

        for future in as_completed(futures):
            idx = futures[future]
            try:
                results[idx] = future.result()
                logger.info(
                    "  [%d/%d] done: %s",
                    sum(r is not None for r in results),
                    len(input_paths),
                    input_paths[idx].name,
                )
            except Exception as exc:
                logger.error(
                    "  [%d/%d] FAILED: %s — %s",
                    idx + 1,
                    len(input_paths),
                    input_paths[idx].name,
                    exc,
                )
                # Create a failure placeholder
                results[idx] = CompressResult(
                    input_path=input_paths[idx],
                    output_path=input_paths[idx],
                    manifest_path=Path(""),
                    original_size=0,
                    compressed_size=0,
                    ratio=0.0,
                    codec="error",
                    level=0,
                    sha256="",
                    elapsed_seconds=0.0,
                    mode=f"error: {exc}",
                    skipped=True,
                )

    # Filter out any None entries (should not happen, but safe)
    return [r for r in results if r is not None]


# ---------------------------------------------------------------------------
# Benchmark: compare all codecs on one file
# ---------------------------------------------------------------------------

def benchmark_file(
    input_path: Path,
    output_dir: Path | None = None,
) -> list[dict]:
    """Run all available codecs against one file and return timing + ratio data.

    This is used by the CLI's 'benchmark' command to help users choose
    the best codec for their specific data.

    Args:
        input_path: File to benchmark.
        output_dir: Where to write temporary compressed outputs.

    Returns:
        List of result dicts with keys:
            codec, level, original_size, compressed_size, ratio, elapsed_seconds
        Sorted by compression ratio (best first).
    """
    import tempfile

    input_path = Path(input_path).resolve()
    codecs_to_test = [
        ("gzip",   6),
        ("bz2",    6),
        ("lzma",   6),
    ]
    if ZSTD_AVAILABLE:
        codecs_to_test.append(("zstd", 3))
    if BROTLI_AVAILABLE:
        codecs_to_test.append(("brotli", 6))

    benchmark_results = []
    original_size = get_file_size(input_path)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        for codec, level in codecs_to_test:
            try:
                out_path = build_output_path(input_path, codec, tmp_path)
                t_start = time.monotonic()
                _dispatch_compress(input_path, out_path, codec, level)
                elapsed = time.monotonic() - t_start
                compressed_size = get_file_size(out_path)
                ratio = compression_ratio(original_size, compressed_size)
                benchmark_results.append({
                    "codec":           codec,
                    "level":           level,
                    "original_size":   original_size,
                    "compressed_size": compressed_size,
                    "ratio":           ratio,
                    "elapsed_seconds": round(elapsed, 3),
                    "speed_mb_s":      round(
                        (original_size / 1024 / 1024) / max(elapsed, 0.001), 2
                    ),
                })
            except Exception as exc:
                logger.warning("Benchmark failed for codec=%s: %s", codec, exc)
                benchmark_results.append({
                    "codec":           codec,
                    "level":           level,
                    "original_size":   original_size,
                    "compressed_size": original_size,
                    "ratio":           0.0,
                    "elapsed_seconds": 0.0,
                    "speed_mb_s":      0.0,
                    "error":           str(exc),
                })

    # Sort by best compression ratio
    benchmark_results.sort(key=lambda x: x["ratio"], reverse=True)
    return benchmark_results
