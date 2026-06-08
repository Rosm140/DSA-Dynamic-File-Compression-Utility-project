"""
dict_train.py — zstd Dictionary Training Module
=================================================
Trains a zstd compression dictionary from a corpus of sample files.

What is a zstd Dictionary?
  A compression dictionary is a pre-built table of common byte patterns
  extracted from representative samples of the data you plan to compress.
  When used during compression, the codec can reference patterns in the
  dictionary instead of encoding them from scratch — significantly improving
  the compression ratio on small, repetitive, or similar files.

When to use dictionaries:
  - Log files (each line has similar structure)
  - JSON API responses (similar keys every time)
  - Database exports (CSV rows with repeating column names)
  - Config files (similar YAML/TOML/INI patterns)

Example improvement:
  Without dictionary: 1 KB JSON file → 400 bytes (60% reduction)
  With dictionary:    1 KB JSON file → 150 bytes (85% reduction)

Requirements:
  - At least 10 sample files in the training corpus
  - zstandard package installed: pip install zstandard
  - Samples should be representative of the data you plan to compress

Output:
  A .dict file (binary) that is passed to compress_file() as dict_data.
"""

from pathlib import Path

from src.utils import human_readable_size, setup_logger

logger = setup_logger(__name__)

# Minimum number of sample files required for meaningful dictionary training
MIN_SAMPLES = 10

# Default dictionary size: 112 KB (zstd recommended default)
DEFAULT_DICT_SIZE = 112 * 1024


# ---------------------------------------------------------------------------
# Optional zstd import
# ---------------------------------------------------------------------------

try:
    import zstandard as zstd
    ZSTD_AVAILABLE = True
except ImportError:
    ZSTD_AVAILABLE = False


# ---------------------------------------------------------------------------
# Sample Collection
# ---------------------------------------------------------------------------

def collect_samples(
    samples_dir: Path,
    max_files: int = 200,
    max_file_size: int = 1024 * 1024,  # 1 MB per sample
) -> list[bytes]:
    """Collect raw bytes from all files in a directory for dictionary training.

    Reads files in sorted order for reproducibility.
    Skips files larger than max_file_size (too large for training sample).
    Stops after max_files samples.

    Args:
        samples_dir:   Directory containing sample files.
        max_files:     Maximum number of files to include (default 200).
        max_file_size: Maximum size of a single sample file (default 1 MB).

    Returns:
        List of bytes objects, one per file.

    Raises:
        FileNotFoundError: If samples_dir does not exist.
        NotADirectoryError: If samples_dir is not a directory.
    """
    samples_dir = Path(samples_dir).resolve()

    if not samples_dir.exists():
        raise FileNotFoundError(f"Samples directory not found: {samples_dir}")
    if not samples_dir.is_dir():
        raise NotADirectoryError(f"'{samples_dir}' is not a directory.")

    sample_files = sorted(
        f for f in samples_dir.iterdir()
        if f.is_file() and f.stat().st_size <= max_file_size
    )[:max_files]

    if not sample_files:
        raise ValueError(
            f"No suitable sample files found in '{samples_dir}'. "
            f"Files must be ≤ {human_readable_size(max_file_size)} each."
        )

    samples: list[bytes] = []
    total_bytes = 0
    for path in sample_files:
        try:
            data = path.read_bytes()
            samples.append(data)
            total_bytes += len(data)
            logger.debug("  Sample: %s (%s)", path.name, human_readable_size(len(data)))
        except OSError as exc:
            logger.warning("Could not read sample %s: %s", path.name, exc)

    logger.info(
        "Collected %d samples, total %s",
        len(samples),
        human_readable_size(total_bytes),
    )
    return samples


# ---------------------------------------------------------------------------
# Dictionary Training
# ---------------------------------------------------------------------------

def train_dictionary(
    samples: list[bytes],
    dict_size: int = DEFAULT_DICT_SIZE,
) -> bytes:
    """Train a zstd compression dictionary from sample data.

    Uses zstandard's train_dictionary() which implements the DiCE algorithm
    (Dictionary Construction Engine), an optimised approach to selecting
    common subsequences from the training corpus.

    Args:
        samples:   List of bytes objects (one per sample file).
        dict_size: Target size of the trained dictionary in bytes
                   (default 112 KB — zstd recommended default).

    Returns:
        Raw dictionary bytes. Save with save_dictionary().

    Raises:
        ImportError:  If zstandard package is not installed.
        ValueError:   If fewer than MIN_SAMPLES are provided.
        RuntimeError: If dictionary training fails (e.g. insufficient data).
    """
    if not ZSTD_AVAILABLE:
        raise ImportError(
            "Dictionary training requires the 'zstandard' package.\n"
            "Install with: pip install zstandard"
        )

    if len(samples) < MIN_SAMPLES:
        raise ValueError(
            f"Dictionary training requires at least {MIN_SAMPLES} samples. "
            f"Got {len(samples)}. "
            f"Add more files to your samples directory."
        )

    total_bytes = sum(len(s) for s in samples)
    logger.info(
        "Training dictionary from %d samples (%s), target size %s",
        len(samples),
        human_readable_size(total_bytes),
        human_readable_size(dict_size),
    )

    try:
        dict_obj = zstd.ZstdCompressionDict.train_from_samples(
            samples,
            dict_size=dict_size,
        )
        dict_bytes = dict_obj.as_bytes()
        logger.info(
            "Dictionary trained successfully: %s",
            human_readable_size(len(dict_bytes))
        )
        return dict_bytes

    except Exception as exc:
        raise RuntimeError(
            f"Dictionary training failed: {exc}\n"
            f"Ensure samples are representative and varied enough."
        ) from exc


# ---------------------------------------------------------------------------
# Save / Load Dictionary
# ---------------------------------------------------------------------------

def save_dictionary(dict_data: bytes, output_path: Path) -> Path:
    """Save trained dictionary bytes to a .dict file.

    Args:
        dict_data:    Raw dictionary bytes from train_dictionary().
        output_path:  Path to write the .dict file.
                      Will be created (with parent dirs) if needed.

    Returns:
        The output_path, confirmed written.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if not str(output_path).endswith(".dict"):
        output_path = output_path.with_suffix(".dict")

    output_path.write_bytes(dict_data)
    logger.info(
        "Dictionary saved: %s (%s)",
        output_path,
        human_readable_size(len(dict_data))
    )
    return output_path


def load_dictionary(dict_path: Path) -> bytes:
    """Load a .dict file from disk.

    Args:
        dict_path: Path to the .dict file.

    Returns:
        Raw dictionary bytes ready to pass to compress_file() as dict_data.

    Raises:
        FileNotFoundError: If the .dict file does not exist.
    """
    dict_path = Path(dict_path)
    if not dict_path.exists():
        raise FileNotFoundError(f"Dictionary file not found: {dict_path}")

    data = dict_path.read_bytes()
    logger.info(
        "Loaded dictionary: %s (%s)",
        dict_path.name,
        human_readable_size(len(data))
    )
    return data


# ---------------------------------------------------------------------------
# High-Level Convenience: train and save in one call
# ---------------------------------------------------------------------------

def train_and_save(
    samples_dir: Path,
    output_path: Path,
    dict_size: int = DEFAULT_DICT_SIZE,
    max_files: int = 200,
) -> Path:
    """Collect samples, train a dictionary, and save it to disk.

    This is the main entry point for the CLI's 'train-dict' command.

    Args:
        samples_dir: Directory containing representative sample files.
        output_path: Path to write the output .dict file.
        dict_size:   Target dictionary size in bytes.
        max_files:   Maximum number of sample files to use.

    Returns:
        Path to the saved .dict file.

    Raises:
        ImportError:  If zstandard is not installed.
        ValueError:   If not enough samples found.
        RuntimeError: If training fails.
    """
    samples = collect_samples(samples_dir, max_files=max_files)
    dict_data = train_dictionary(samples, dict_size=dict_size)
    return save_dictionary(dict_data, output_path)
