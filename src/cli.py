"""
cli.py — Command-Line Interface
=================================
Provides a full CLI for the Dynamic File Compression Utility.

Commands:
  compress    Compress a file or folder
  decompress  Decompress a file
  verify      Verify a compressed file against its manifest
  benchmark   Compare all codecs on a file
  train-dict  Train a zstd dictionary from sample files
  list        List contents of an archive
  info        Show detection info for a file (FileProfile + Strategy)
  codecs      List available codecs and their status

Usage examples:
  python -m src.cli compress file.txt
  python -m src.cli compress file.txt --codec zstd --level 3 --output outputs/
  python -m src.cli compress folder/ --output outputs/
  python -m src.cli decompress file.txt.zst
  python -m src.cli verify file.txt.zst --manifest file.txt.zst.manifest.json
  python -m src.cli benchmark large_file.csv
  python -m src.cli train-dict samples/ --output my.dict
  python -m src.cli list archive.tar.zst
  python -m src.cli info file.txt
  python -m src.cli codecs
"""

import argparse
import json
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _print_separator(char: str = "─", width: int = 60) -> None:
    print(char * width)


def _print_header(title: str) -> None:
    _print_separator("═")
    print(f"  {title}")
    _print_separator("═")


def _print_table(headers: list[str], rows: list[list[str]]) -> None:
    """Print a simple left-aligned ASCII table."""
    col_widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            col_widths[i] = max(col_widths[i], len(str(cell)))

    fmt = "  " + "  ".join(f"{{:<{w}}}" for w in col_widths)
    _print_separator()
    print(fmt.format(*headers))
    _print_separator()
    for row in rows:
        print(fmt.format(*[str(c) for c in row]))
    _print_separator()


# ---------------------------------------------------------------------------
# Command Handlers
# ---------------------------------------------------------------------------

def cmd_compress(args: argparse.Namespace) -> int:
    """Handle the 'compress' command."""
    from src.compress import compress_file, compress_many
    from src.archive import compress_folder

    input_path = Path(args.input)
    output_dir = Path(args.output) if args.output else None
    dict_data: bytes | None = None

    # Load dictionary if provided
    if args.dict:
        from src.dict_train import load_dictionary
        try:
            dict_data = load_dictionary(Path(args.dict))
            print(f"Using dictionary: {args.dict}")
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    # Folder compression
    if input_path.is_dir():
        _print_header(f"Compressing folder: {input_path.name}/")
        try:
            result = compress_folder(
                folder=input_path,
                output_dir=output_dir,
                level=args.level or 3,
                skip_verification=args.no_verify,
            )
            print(f"\n  Archive:    {result.output_path}")
            print(f"  Files:      {result.file_count}")
            print(f"  Original:   {result.original_size:,} bytes")
            print(f"  Compressed: {result.compressed_size:,} bytes")
            print(f"  Reduction:  {result.ratio:.1f}%")
            print(f"  Codec:      {result.codec}")
            print(f"  Time:       {result.elapsed_seconds:.2f}s")
            print(f"  SHA-256:    {result.sha256[:32]}...")
            print(f"  Manifest:   {result.manifest_path}")
            _print_separator()
            print("  ✓ Folder compressed successfully")
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        return 0

    # Multiple files (parallel)
    if args.parallel and input_path.is_file():
        print("Note: --parallel requires multiple input files. Compressing single file.")

    # Single file compression
    if not input_path.exists():
        print(f"Error: Input not found: {input_path}", file=sys.stderr)
        return 1

    _print_header(f"Compressing: {input_path.name}")

    try:
        result = compress_file(
            input_path=input_path,
            output_dir=output_dir,
            force_codec=args.codec,
            force_level=args.level,
            dict_data=dict_data,
            skip_verification=args.no_verify,
        )

        if result.skipped:
            print(f"\n  ⚠ Skipped: file appears already compressed.")
            print(f"  ({result.input_path.name})")
        else:
            print(f"\n  Output:     {result.output_path}")
            print(f"  Original:   {result.original_size:,} bytes")
            print(f"  Compressed: {result.compressed_size:,} bytes")
            print(f"  Reduction:  {result.ratio:.1f}%")
            print(f"  Codec:      {result.codec} (level {result.level})")
            print(f"  Mode:       {result.mode}")
            print(f"  Time:       {result.elapsed_seconds:.2f}s")
            print(f"  SHA-256:    {result.sha256[:32]}...")
            print(f"  Manifest:   {result.manifest_path}")
            _print_separator()
            print("  ✓ Compression complete")

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


def cmd_decompress(args: argparse.Namespace) -> int:
    """Handle the 'decompress' command."""
    compressed_path = Path(args.input)
    output_dir = Path(args.output) if args.output else None

    if not compressed_path.exists():
        print(f"Error: File not found: {compressed_path}", file=sys.stderr)
        return 1

    _print_header(f"Decompressing: {compressed_path.name}")

    # Detect archive vs single file
    name_lower = compressed_path.name.lower()
    is_archive = name_lower.endswith(".tar.zst") or name_lower.endswith(".tar.gz")

    try:
        if is_archive:
            from src.archive import decompress_archive
            out = decompress_archive(compressed_path, output_dir)
            print(f"\n  Extracted to: {out}")
        else:
            from src.compress import decompress_file
            out = decompress_file(compressed_path, output_dir)
            print(f"\n  Output: {out}")

        _print_separator()
        print("  ✓ Decompression complete")

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """Handle the 'verify' command."""
    from src.verify import verify_file, IntegrityError

    compressed_path = Path(args.input)

    # Determine manifest path
    if args.manifest:
        manifest_source: dict | Path = Path(args.manifest)
    else:
        # Auto-discover manifest next to the compressed file
        from src.utils import manifest_path_for
        manifest_source = manifest_path_for(compressed_path)

    _print_header(f"Verifying: {compressed_path.name}")

    try:
        result = verify_file(
            compressed_path=compressed_path,
            manifest_source=manifest_source,
            raise_on_failure=False,
        )

        print(f"\n  File:     {result.path.name}")
        print(f"  Expected: {result.expected_hash}")
        print(f"  Actual:   {result.actual_hash}")
        _print_separator()

        if result.passed:
            print("  ✓ Integrity check PASSED")
        else:
            print("  ✗ Integrity check FAILED — file may be corrupted!")
            return 1

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


def cmd_benchmark(args: argparse.Namespace) -> int:
    """Handle the 'benchmark' command."""
    from src.compress import benchmark_file
    from src.utils import human_readable_size

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: File not found: {input_path}", file=sys.stderr)
        return 1

    _print_header(f"Benchmarking: {input_path.name}")
    print(f"\n  Running all available codecs. This may take a moment...")
    print()

    try:
        results = benchmark_file(input_path)

        original_size = results[0]["original_size"] if results else 0
        print(f"  Original size: {human_readable_size(original_size)}\n")

        headers = ["Codec", "Level", "Compressed", "Reduction %", "Speed MB/s", "Time (s)"]
        rows = []
        for r in results:
            err = r.get("error", "")
            if err:
                rows.append([r["codec"], r["level"], "ERROR", err[:20], "—", "—"])
            else:
                rows.append([
                    r["codec"],
                    r["level"],
                    human_readable_size(r["compressed_size"]),
                    f"{r['ratio']:.1f}%",
                    f"{r['speed_mb_s']:.1f}",
                    f"{r['elapsed_seconds']:.3f}",
                ])

        _print_table(headers, rows)

        best = next((r for r in results if not r.get("error")), None)
        if best:
            print(f"\n  Best ratio:  {best['codec']} ({best['ratio']:.1f}% reduction)")

        # Save JSON report if requested
        if args.output:
            out_path = Path(args.output)
            with out_path.open("w") as fh:
                json.dump(results, fh, indent=2)
            print(f"  Report saved: {out_path}")

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


def cmd_train_dict(args: argparse.Namespace) -> int:
    """Handle the 'train-dict' command."""
    from src.dict_train import train_and_save

    samples_dir = Path(args.samples_dir)
    output_path = Path(args.output) if args.output else Path("outputs/trained.dict")

    _print_header("Training zstd Dictionary")
    print(f"\n  Samples dir: {samples_dir}")
    print(f"  Output:      {output_path}")
    print(f"  Dict size:   {args.size / 1024:.0f} KB")
    print()

    try:
        result_path = train_and_save(
            samples_dir=samples_dir,
            output_path=output_path,
            dict_size=args.size,
            max_files=args.max_files,
        )
        _print_separator()
        print(f"  ✓ Dictionary trained and saved: {result_path}")
        print(
            f"  Use with: compress <file> --dict {result_path}"
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """Handle the 'list' command."""
    from src.archive import list_archive

    archive_path = Path(args.input)

    _print_header(f"Contents: {archive_path.name}")

    try:
        members = list_archive(archive_path)
        print(f"\n  {len(members)} entries:\n")
        for member in members:
            print(f"    {member}")
        _print_separator()
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


def cmd_info(args: argparse.Namespace) -> int:
    """Handle the 'info' command — show FileProfile and strategy."""
    from src.detector import analyse_file
    from src.strategy import build_strategy
    from src.utils import human_readable_size

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: File not found: {input_path}", file=sys.stderr)
        return 1

    _print_header(f"File Analysis: {input_path.name}")

    try:
        profile = analyse_file(input_path)
        strategy = build_strategy(profile)

        print(f"\n  ── Detection ──")
        print(f"  Path:        {profile.path}")
        print(f"  Size:        {human_readable_size(profile.file_size)}")
        print(f"  MIME type:   {profile.mime_type}")
        print(f"  Magic bytes: {profile.magic_label}")
        print(f"  Entropy:     {profile.entropy:.4f}  (0=simple, 8=random)")
        print(f"  Text ratio:  {profile.text_ratio:.4f}  (>0.85 = text file)")
        print(f"  Binary:      {profile.is_binary}")
        print(f"  Encoding:    {profile.encoding}")
        print(f"  Already compressed: {profile.is_already_compressed}")

        print(f"\n  ── Strategy ──")
        print(f"  Codec:  {strategy.codec}")
        print(f"  Level:  {strategy.level}")
        print(f"  Mode:   {strategy.mode}")
        print(f"  Skip:   {strategy.skip}")
        print(f"  Reason: {strategy.reason}")
        _print_separator()

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


def cmd_codecs(args: argparse.Namespace) -> int:
    """Handle the 'codecs' command — show available codec status."""
    from src.strategy import available_codecs

    _print_header("Available Codecs")
    print()

    codec_list = available_codecs()
    headers = ["Codec", "Available", "Source", "Notes"]
    rows = [
        [
            c["codec"],
            "✓ YES" if c["available"] else "✗ NO",
            c["source"],
            c["notes"],
        ]
        for c in codec_list
    ]
    _print_table(headers, rows)
    return 0


# ---------------------------------------------------------------------------
# Argument Parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    """Build and return the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog="dfcu",
        description=(
            "Dynamic File Compression Utility — "
            "Content-aware, multi-codec file compression."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  dfcu compress report.txt\n"
            "  dfcu compress data.csv --codec zstd --level 3 --output outputs/\n"
            "  dfcu compress logs/     --output archives/\n"
            "  dfcu decompress report.txt.zst\n"
            "  dfcu verify report.txt.zst\n"
            "  dfcu benchmark data.json --output benchmarks/report.json\n"
            "  dfcu train-dict samples/ --output trained.dict\n"
            "  dfcu list archive.tar.zst\n"
            "  dfcu info file.csv\n"
            "  dfcu codecs\n"
        ),
    )
    parser.add_argument(
        "--version", action="version", version="dfcu 1.0.0"
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    subparsers.required = True

    # ── compress ──────────────────────────────────────────────────────────
    p_compress = subparsers.add_parser(
        "compress",
        help="Compress a file or folder",
        description="Compress a file or folder using automatic or specified codec.",
    )
    p_compress.add_argument("input", help="File or folder to compress")
    p_compress.add_argument(
        "--codec", choices=["gzip", "bz2", "lzma", "zstd", "brotli"],
        help="Force a specific codec (default: auto-detect)",
    )
    p_compress.add_argument(
        "--level", type=int, choices=range(1, 10), metavar="1-9",
        help="Compression level 1-9 (default: auto-select)",
    )
    p_compress.add_argument(
        "--output", "-o", metavar="DIR",
        help="Output directory (default: same as input)",
    )
    p_compress.add_argument(
        "--parallel", action="store_true",
        help="Enable parallel processing (for batch use)",
    )
    p_compress.add_argument(
        "--dict", metavar="DICT_FILE",
        help="Path to a pre-trained zstd dictionary file",
    )
    p_compress.add_argument(
        "--no-verify", action="store_true",
        help="Skip post-compression integrity verification",
    )
    p_compress.set_defaults(func=cmd_compress)

    # ── decompress ────────────────────────────────────────────────────────
    p_decompress = subparsers.add_parser(
        "decompress",
        help="Decompress a compressed file or archive",
    )
    p_decompress.add_argument("input", help="Compressed file to decompress")
    p_decompress.add_argument(
        "--output", "-o", metavar="DIR",
        help="Output directory (default: same as input)",
    )
    p_decompress.set_defaults(func=cmd_decompress)

    # ── verify ────────────────────────────────────────────────────────────
    p_verify = subparsers.add_parser(
        "verify",
        help="Verify SHA-256 integrity of a compressed file",
    )
    p_verify.add_argument("input", help="Compressed file to verify")
    p_verify.add_argument(
        "--manifest", "-m", metavar="JSON_FILE",
        help="Path to manifest JSON (default: auto-discover <input>.manifest.json)",
    )
    p_verify.set_defaults(func=cmd_verify)

    # ── benchmark ─────────────────────────────────────────────────────────
    p_bench = subparsers.add_parser(
        "benchmark",
        help="Benchmark all codecs on a file",
    )
    p_bench.add_argument("input", help="File to benchmark")
    p_bench.add_argument(
        "--output", "-o", metavar="JSON_FILE",
        help="Save benchmark report as JSON",
    )
    p_bench.set_defaults(func=cmd_benchmark)

    # ── train-dict ────────────────────────────────────────────────────────
    p_train = subparsers.add_parser(
        "train-dict",
        help="Train a zstd compression dictionary from sample files",
    )
    p_train.add_argument("samples_dir", help="Directory of sample files")
    p_train.add_argument(
        "--output", "-o", metavar="DICT_FILE",
        default="outputs/trained.dict",
        help="Output .dict file path (default: outputs/trained.dict)",
    )
    p_train.add_argument(
        "--size", type=int, default=112 * 1024, metavar="BYTES",
        help="Dictionary size in bytes (default: 114688 = 112 KB)",
    )
    p_train.add_argument(
        "--max-files", type=int, default=200, metavar="N",
        help="Maximum number of sample files to use (default: 200)",
    )
    p_train.set_defaults(func=cmd_train_dict)

    # ── list ──────────────────────────────────────────────────────────────
    p_list = subparsers.add_parser(
        "list",
        help="List contents of a .tar.zst or .tar.gz archive",
    )
    p_list.add_argument("input", help="Archive file to list")
    p_list.set_defaults(func=cmd_list)

    # ── info ──────────────────────────────────────────────────────────────
    p_info = subparsers.add_parser(
        "info",
        help="Show detection profile and recommended strategy for a file",
    )
    p_info.add_argument("input", help="File to analyse")
    p_info.set_defaults(func=cmd_info)

    # ── codecs ────────────────────────────────────────────────────────────
    p_codecs = subparsers.add_parser(
        "codecs",
        help="List all codecs and their availability status",
    )
    p_codecs.set_defaults(func=cmd_codecs)

    return parser


# ---------------------------------------------------------------------------
# Entry Point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """Parse arguments and dispatch to the appropriate command handler.

    Args:
        argv: Argument list (defaults to sys.argv[1:]).

    Returns:
        Exit code: 0 on success, 1 on error.
    """
    parser = build_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "func"):
        parser.print_help()
        return 1

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
