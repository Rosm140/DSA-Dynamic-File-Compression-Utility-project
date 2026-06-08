# Dynamic File Compression Utility

A production-quality, content-aware file compression utility built in Python.

Automatically detects what kind of file you have, selects the best compression algorithm, compresses it efficiently, and verifies the result — all in one command.

---

## Features

- **Content-aware codec selection** — analyses MIME type, magic bytes, Shannon entropy, and text ratio to choose the best algorithm automatically
- **5 codecs supported** — gzip, bz2, lzma/xz, zstd, brotli
- **3 processing modes** — streaming (large files), chunked (small files), parallel (batch)
- **Folder archiving** — compresses entire directories as `.tar.zst` or `.tar.gz`
- **SHA-256 integrity verification** — every compressed output is hashed and verified
- **JSON manifests** — metadata saved alongside every output for traceability
- **Dictionary training** — train zstd dictionaries from sample corpora for 40–60% better ratios on repetitive data
- **Benchmark mode** — compare all codecs on any file with a single command
- **CLI + Python API** — use from the terminal or import into any Python project

---

## Architecture

```
Input File
    ↓
Content Detector  (detector.py)   ← MIME, magic bytes, entropy, text ratio
    ↓
Strategy Selector (strategy.py)   ← codec, level, mode selection
    ↓
Compression Engine (compress.py)  ← streaming / chunked / parallel
    ↓
Manifest Generator                ← JSON metadata
    ↓
Verifier (verify.py)              ← SHA-256 integrity check
    ↓
Output File + manifest.json
```

---

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/Dynamic-File-Compression-Utility.git
cd Dynamic-File-Compression-Utility

# Install dependencies
pip install -r requirements.txt

# Install as a package (optional — enables the dfcu command)
pip install -e .
```

**Requirements:** Python 3.11+

---

## Quick Start

### CLI

```bash
# Auto-compress a file (codec selected automatically)
python -m src.cli compress data.csv

# Compress with specific codec and level
python -m src.cli compress report.txt --codec lzma --level 6

# Compress an entire folder
python -m src.cli compress logs/ --output archives/

# Decompress
python -m src.cli decompress report.txt.xz

# Verify integrity
python -m src.cli verify report.txt.xz

# Benchmark all codecs on a file
python -m src.cli benchmark data.json

# Show detection info + recommended strategy
python -m src.cli info mystery_file.bin

# List available codecs
python -m src.cli codecs
```

### Python API

```python
from src.compress import compress_file, decompress_file
from src.archive import compress_folder
from src.verify import verify_file

# Compress a file
result = compress_file("data.csv")
print(result.summary())
# → data.csv  142.3 KB → 28.4 KB  (80.1% smaller)  [zstd L3]  0.03s

# Force a specific codec
result = compress_file("report.txt", force_codec="lzma", force_level=9)

# Compress a folder
archive = compress_folder("logs/", output_dir="archives/")
print(f"Archived {archive.file_count} files, {archive.ratio:.1f}% smaller")

# Decompress
decompress_file("data.csv.zst")

# Verify integrity
result = verify_file("data.csv.zst", "data.csv.zst.manifest.json")
print("PASSED" if result.passed else "FAILED")
```

---

## CLI Reference

| Command | Description |
|---|---|
| `compress <file/folder>` | Compress a file or folder |
| `decompress <file>` | Decompress a compressed file |
| `verify <file>` | Verify SHA-256 integrity |
| `benchmark <file>` | Compare all codecs |
| `train-dict <dir>` | Train a zstd dictionary |
| `list <archive>` | List archive contents |
| `info <file>` | Show file profile + strategy |
| `codecs` | List available codecs |

### `compress` Options

| Flag | Description |
|---|---|
| `--codec` | Force codec: gzip / bz2 / lzma / zstd / brotli |
| `--level 1-9` | Force compression level |
| `--output DIR` | Output directory |
| `--dict FILE` | Use pre-trained zstd dictionary |
| `--no-verify` | Skip post-compression verification |

---

## Codec Selection Logic

| File Type | Auto-selected Codec | Reason |
|---|---|---|
| Already compressed (jpg, zip, mp3…) | none (skip) | No gain possible |
| Very low entropy (< 3.0) | zstd L9 | Maximum ratio for repetitive data |
| Web content (HTML, JS, JSON) | brotli L6 | Best ratio for HTTP compression |
| Plain text, logs | lzma L6 | Best text compression ratio |
| CSV, JSON, structured data | zstd L3 | Speed + ratio balance |
| Compressible binary (entropy < 5.0) | zstd L6 | Efficient binary compression |
| Medium entropy binary | gzip L6 | Universal fallback |
| High entropy binary (≥ 7.0) | gzip L1 | Minimal effort, marginal gain |

---

## Compression Algorithms — DSA Concepts

### Huffman Coding (used in gzip)
- Builds a variable-length prefix code tree where frequent bytes get shorter codes
- Time complexity: O(n log n) using a min-heap
- Space: O(n) for the code table

### LZ77 / DEFLATE (gzip, zlib)
- Sliding window algorithm that replaces repeated byte sequences with back-references
- Reference format: (distance, length, literal)
- Window size: typically 32 KB

### Burrows-Wheeler Transform (bz2)
- Reversible permutation that clusters similar characters together
- Followed by Move-to-Front encoding and Huffman coding
- Achieves better ratio than gzip but much slower

### LZMA / XZ
- Extension of LZ77 with a larger dictionary (up to 4 GB) and range encoding
- Achieves the best compression ratio of all supported codecs
- Slowest compression speed

### Zstandard (zstd)
- Facebook's modern codec combining LZ77 with Finite State Entropy (FSE) coding
- Designed for real-time compression at zlib-level ratios
- Dictionary training further improves small-file performance

### Brotli
- Google's codec combining LZ77, Huffman, and a static context-mixing model
- Optimised for HTTP web content (HTML, CSS, JS)
- Best ratio for text/web data

### Shannon Entropy
Used in this project for codec selection:
```
H = -Σ p(x) * log2(p(x))
```
High entropy (> 7.5) → random/compressed data → skip compression
Low entropy (< 3.0) → highly repetitive → use aggressive codec

---

## Project Structure

```
Dynamic-File-Compression-Utility/
├── src/
│   ├── detector.py      ← Content analysis (MIME, magic, entropy, text ratio)
│   ├── strategy.py      ← Codec & level selection decision tree
│   ├── compress.py      ← Core compression engine (all 5 codecs)
│   ├── verify.py        ← SHA-256 integrity verification
│   ├── archive.py       ← Folder archiving (tar + zstd/gzip)
│   ├── dict_train.py    ← zstd dictionary training
│   ├── cli.py           ← Command-line interface
│   └── utils.py         ← Shared utilities
├── tests/
│   ├── test_detector.py
│   ├── test_strategy.py
│   ├── test_compress.py
│   ├── test_verify.py
│   ├── test_archive.py
│   └── test_benchmark.py
├── samples/             ← Sample files for testing
├── outputs/             ← Default output directory
├── benchmarks/          ← Benchmark reports
├── docs/                ← Documentation
├── requirements.txt
├── setup.py
└── README.md
```

---

## Running Tests

```bash
# Run all tests
pytest tests/ -v

# Run with coverage report
pytest tests/ --cov=src --cov-report=term-missing

# Run a specific test file
pytest tests/test_compress.py -v

# Run only benchmark tests
pytest tests/test_benchmark.py -v
```

**Test results:** 176 tests, 100% passing.

---

## Sample Output

```
════════════════════════════════════════════════════════════
  Compressing: server.log
════════════════════════════════════════════════════════════

  Output:     server.log.xz
  Original:   2.34 MB
  Compressed: 89.2 KB
  Reduction:  96.3%
  Codec:      lzma (level 6)
  Mode:       chunked
  Time:       0.42s
  SHA-256:    a3f2c891d04e7b18...
  Manifest:   server.log.xz.manifest.json
────────────────────────────────────────────────────────────
  ✓ Compression complete
```

---

## Dictionary Training Example

```bash
# Train a dictionary from JSON log samples
python -m src.cli train-dict samples/ --output trained.dict

# Use the dictionary for much better compression on similar files
python -m src.cli compress app_logs.json --codec zstd --dict trained.dict
```

---

## Benchmark Example

```
════════════════════════════════════════════════════════════
  Benchmarking: access_log.txt
════════════════════════════════════════════════════════════

  Original size: 5.12 MB

────────────────────────────────────────────────────────────
  Codec   Level  Compressed  Reduction %  Speed MB/s  Time (s)
────────────────────────────────────────────────────────────
  lzma    6      142.3 KB    97.3%        1.2         4.201
  brotli  6      167.8 KB    96.8%        8.4         0.612
  bz2     6      189.2 KB    96.4%        2.1         2.401
  zstd    3      201.4 KB    96.2%        89.3        0.057
  gzip    6      221.7 KB    95.8%        45.2        0.113
────────────────────────────────────────────────────────────

  Best ratio: lzma (97.3% reduction)
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.
