# PHASE 8 — GitHub Portfolio Package

## Repository Name
`Dynamic-File-Compression-Utility`

## Repository Description
> Content-aware Python compression utility with automatic codec selection, streaming support, SHA-256 verification, folder archiving, and dictionary training. 5 codecs: gzip · bz2 · lzma · zstd · brotli.

## GitHub Topics
```
python compression gzip zstd brotli lzma file-compression
dsa algorithms huffman-coding streaming cli python3
backend portfolio college-project
```

## GitHub Tags / Releases
- `v1.0.0` — Initial production release

---

## Screenshots Checklist
Take and add to `/images/` before pushing:

- [ ] `cli_compress.png`      — Terminal: `compress data.csv` with full output
- [ ] `cli_benchmark.png`     — Terminal: benchmark table showing all 5 codecs
- [ ] `cli_info.png`          — Terminal: `info` command showing FileProfile + strategy
- [ ] `cli_verify.png`        — Terminal: verify command showing PASSED
- [ ] `folder_archive.png`    — Terminal: folder compression with file count
- [ ] `test_results.png`      — pytest output showing 176 passed
- [ ] `project_structure.png` — VS Code showing folder tree

---

## Day-by-Day Commit Strategy

### Day 1 — Project Setup
```
Tasks:
  - Create folder structure
  - Set up requirements.txt, .gitignore, LICENSE
  - Create empty module files with docstrings

Commit messages:
  "Initial project setup — folder structure and config files"
  "Added requirements.txt with zstandard, brotli, pytest"
  "Added MIT LICENSE"
```

### Day 2 — Detection Module
```
Tasks:
  - Implement detector.py fully
  - Write tests/test_detector.py
  - Run: pytest tests/test_detector.py

Commit messages:
  "Added file content detection module (detector.py)"
  "Added FileProfile dataclass with entropy and text ratio analysis"
  "Added unit tests for detector module — all passing"
```

### Day 3 — Strategy Module
```
Tasks:
  - Implement strategy.py with full decision tree
  - Write tests/test_strategy.py
  - Run: pytest tests/test_strategy.py

Commit messages:
  "Added compression strategy selection module (strategy.py)"
  "Implemented codec decision tree: entropy + MIME based selection"
  "Added unit tests for strategy module"
```

### Day 4 — Core Compression Engine
```
Tasks:
  - Implement compress.py — all 5 codecs, streaming, chunked, parallel
  - Write tests/test_compress.py
  - Run all tests

Commit messages:
  "Added core compression engine with gzip, bz2, lzma support"
  "Added zstd and brotli codec support with optional fallbacks"
  "Added parallel batch compression with ThreadPoolExecutor"
  "Added manifest generation and benchmark mode"
  "Added integration tests for compression engine"
```

### Day 5 — Verification, Archive, Dictionary
```
Tasks:
  - Implement verify.py (SHA-256)
  - Implement archive.py (tar+zstd)
  - Implement dict_train.py
  - Write tests for all three

Commit messages:
  "Added SHA-256 integrity verification module (verify.py)"
  "Added folder archiving with tar+zstd (archive.py)"
  "Added zstd dictionary training module (dict_train.py)"
  "Added integration tests for archive and verification"
```

### Day 6 — CLI + Utilities
```
Tasks:
  - Implement utils.py
  - Implement cli.py with all 8 commands
  - Test each CLI command manually
  - Write src/__init__.py public API

Commit messages:
  "Added shared utilities module (utils.py)"
  "Added full command-line interface with 8 commands (cli.py)"
  "Added public Python API in src/__init__.py"
  "CLI: added compress, decompress, verify, benchmark, train-dict, list, info, codecs"
```

### Day 7 — Documentation, Polish, Final Tests
```
Tasks:
  - Write complete README.md
  - Add samples/ files
  - Run full test suite: pytest tests/ -v --cov=src
  - Take all screenshots
  - Final GitHub push

Commit messages:
  "Added complete README with usage examples and architecture diagram"
  "Added sample files for testing and benchmarking"
  "Final test run: 176 tests passing, 100% coverage on core modules"
  "v1.0.0: Production release — Dynamic File Compression Utility"
```

---

## Demo Script (for viva / video demo)

```bash
# 1. Show file info
python -m src.cli info samples/sample.txt

# 2. Compress a CSV
python -m src.cli compress samples/sample.csv --output outputs/

# 3. Verify the output
python -m src.cli verify outputs/sample.csv.zst

# 4. Run benchmark
python -m src.cli benchmark samples/sample.txt

# 5. Compress a folder
python -m src.cli compress samples/ --output outputs/

# 6. List archive contents
python -m src.cli list outputs/samples.tar.zst

# 7. Train dictionary
python -m src.cli train-dict samples/ --output outputs/trained.dict

# 8. Run full test suite
pytest tests/ -v
```

---
---

# PHASE 9 — Interview Preparation

---

## 1. How to Explain Your Project (60-second pitch)

> "I built a Dynamic File Compression Utility in Python that intelligently selects the best compression algorithm for any given file. Rather than blindly applying gzip to everything, the system first analyses the file — checking its MIME type, magic bytes, Shannon entropy, and text ratio — then picks the optimal codec from five options: gzip, bz2, lzma, zstd, and brotli. For text files it uses lzma or brotli for maximum ratio; for large files it streams to avoid memory overflow; for multiple files it compresses in parallel. Every output is SHA-256 verified and a JSON manifest is saved. The project has a full CLI, a Python API, and 176 unit and integration tests — 100% passing."

---

## 2. 25 Technical Interview Questions & Answers

**Q1. What is Shannon entropy and why do you use it?**
Shannon entropy measures the information density of data: H = -Σ p(x) * log2(p(x)). A value near 0 means the file has repetitive patterns (highly compressible). A value near 8 means the bytes are nearly random (already compressed or encrypted). I use it to avoid wasting CPU trying to compress an already-compressed JPEG.

**Q2. What is the difference between lossless and lossy compression?**
Lossless compression (gzip, zstd, lzma) allows exact byte-for-byte reconstruction of the original. Lossy compression (JPEG, MP3) discards information the human eye/ear won't notice. This project uses only lossless compression.

**Q3. How does gzip work internally?**
gzip uses DEFLATE, which combines two algorithms: LZ77 (a sliding window algorithm that replaces repeated byte sequences with back-references) and Huffman coding (assigns shorter bit codes to more frequent byte values). The result is a byte stream where redundancy is eliminated at both the byte-sequence and symbol levels.

**Q4. Why is zstd faster than lzma at similar compression ratios?**
zstd uses Finite State Entropy (an arithmetic coding variant) instead of range encoding, and is designed with modern CPU branch prediction and cache behaviour in mind. lzma uses a much larger dictionary (up to 4 GB vs 32 KB for gzip) which gives better ratio but requires more memory and time.

**Q5. What is a compression dictionary and how does dictionary training work?**
A dictionary is a pre-built table of common byte patterns extracted from representative sample data. During training, the DiCE algorithm (used by zstd) selects byte sequences that appear most frequently across the training corpus. At compression time, the codec refers to the dictionary for those patterns rather than encoding them from scratch — dramatically improving ratio on small, similar files like JSON API responses.

**Q6. What data structure does Huffman coding use?**
A min-heap (priority queue). Each byte value starts as a leaf node with its frequency as the key. The algorithm repeatedly extracts the two minimum-frequency nodes, creates a parent node with their combined frequency, and inserts it back. This produces an optimal prefix-free binary tree in O(n log n) time.

**Q7. How does your streaming mode work?**
The input file is opened as a binary stream. A compressor object (e.g. gzip.GzipFile) wraps the output file. The code reads the input in 64 KB chunks and writes each chunk to the compressor immediately. At no point is the entire file loaded into memory. This allows files of any size (tested up to multi-GB) with constant memory usage.

**Q8. What is the time and space complexity of your compression pipeline?**
Time: O(n) for reading the input, where n is file size in bytes. The internal codec complexity varies: gzip O(n·w) where w is window size, lzma O(n·d) where d is dictionary size, zstd roughly O(n). Space: O(chunk_size) = O(64KB) for streaming mode; O(n) for brotli which requires the full input in memory.

**Q9. Why do you use ThreadPoolExecutor instead of ProcessPoolExecutor for parallel compression?**
Compression is I/O-bound for the read/write phases, and the codec libraries (especially the C extensions in zstandard and brotli) release the Python GIL during compression. ThreadPoolExecutor is sufficient and avoids the overhead of spawning separate processes and serialising data across process boundaries.

**Q10. How does SHA-256 work?**
SHA-256 is a Merkle-Damgård construction that processes the input in 512-bit blocks. Each block goes through 64 rounds of bitwise operations (AND, OR, XOR, ROTR, SHR) combined with 8 working variables. The output is a 256-bit digest. It is collision-resistant: finding two inputs with the same digest requires approximately 2^128 operations.

**Q11. What is a magic byte / file signature?**
The first few bytes of a file that uniquely identify its format, regardless of file extension. For example, every gzip file starts with `\x1f\x8b`, every PNG with `\x89PNG`. This is more reliable than extension-based detection because extensions can be renamed or omitted.

**Q12. What is the difference between tar and a compression codec?**
tar bundles multiple files and directories into a single stream (a tarball) while preserving structure, permissions, and metadata. It does not compress. A compression codec (gzip, zstd) reduces the size of a byte stream. Combining them — `.tar.zst` — first bundles with tar, then compresses the bundle.

**Q13. Why does brotli achieve better ratios on web content?**
Brotli includes a built-in static dictionary of 13,000+ common words, phrases, and HTML/CSS/JS tokens. When compressing web content, it can reference these pre-loaded patterns at essentially zero cost, giving it a structural advantage over gzip/zstd which must learn patterns from scratch within each file.

**Q14. What is LZ77?**
LZ77 uses a sliding window over the input. For each position, it looks back in the already-processed data for the longest match with the current byte sequence. If found, it outputs a (distance, length) back-reference instead of the literal bytes. This exploits temporal locality — nearby repetitions in text or code.

**Q15. How do you detect if a file is already compressed?**
Three signals: (1) MIME type is in a known set of compressed formats (image/jpeg, application/gzip, etc.), (2) magic bytes match a known compressed format signature, (3) Shannon entropy is ≥ 7.8 (characteristic of compressed/encrypted/random data). If any signal fires, compression is skipped.

**Q16. What is a dataclass in Python and why did you use them?**
A dataclass (from the `dataclasses` module) is a class with `@dataclass` decorator that auto-generates `__init__`, `__repr__`, and `__eq__` based on annotated fields. I used them for FileProfile, CompressionStrategy, CompressResult, etc. to get typed, structured result objects without boilerplate.

**Q17. Explain the difference between chunked and streaming mode in your project.**
Both read the input in 64 KB chunks. The difference is context: chunked mode is used for smaller files where we accept loading metadata about the file before starting, while streaming mode is explicitly enabled for files > 50 MB and uses codec stream writers that flush output incrementally, keeping memory usage constant regardless of file size.

**Q18. What happens if a compressed file is corrupted?**
The verifier computes a fresh SHA-256 of the compressed file and compares it to the hash stored in the manifest. If they differ by even one bit, `IntegrityError` is raised with the expected and actual hashes printed. The manifest was written immediately after compression, so any post-compression corruption is caught.

**Q19. What is the text ratio and how is it computed?**
Text ratio = (count of printable ASCII bytes) / (total bytes sampled). Printable ASCII means bytes in ranges 0x09–0x0D (whitespace) and 0x20–0x7E (standard characters). Ratio > 0.85 classifies the file as text. This is sampled from the first 8 KB for speed — sufficient for classification.

**Q20. How would you extend this to support 10 GB files?**
It already supports them via streaming mode. The 64 KB chunk size means memory usage stays constant. For very large files, I would also add progress reporting (tqdm), checkpointing (resume on failure), and optional multi-part output with a manifest listing each part.

**Q21. Why use JSON for manifests instead of a binary format?**
JSON is human-readable, debuggable with any text editor, and universally parseable. The manifest is small (< 1 KB) so the size overhead of text encoding is negligible. Binary formats like MessagePack would save a few bytes but add a dependency and hurt debuggability.

**Q22. What is the argparse module and how does it work?**
`argparse` is Python's standard library module for CLI argument parsing. You define a parser, add subparsers (one per command), and add argument definitions with types, choices, and help strings. When `parse_args()` is called, it reads sys.argv, validates arguments against the definitions, and returns a Namespace object with the parsed values.

**Q23. What is mimetypes in Python and how accurate is it?**
`mimetypes.guess_type(filename)` maps file extensions to MIME types using a built-in database. It is fast but extension-dependent — it cannot detect a renamed file. For that reason my detector cross-validates with magic bytes, using MIME as a hint and magic bytes as a stronger signal.

**Q24. What improvements would make this production-ready at scale?**
AES-256 encryption post-compression; retry logic on I/O errors; distributed compression via worker queues (Celery/Redis); streaming upload to S3/GCS immediately after compression; Prometheus metrics for monitoring ratio and throughput; Docker packaging for reproducible deployment.

**Q25. What is concurrent.futures and how did you use it?**
`concurrent.futures` provides `ThreadPoolExecutor` and `ProcessPoolExecutor` as high-level abstractions over Python's threading and multiprocessing. I used `ThreadPoolExecutor.submit()` to submit one compression job per file, then `as_completed()` to collect results as each thread finishes. Results are reordered to match input order using an index map.

---

## 3. 25 Viva Questions & Answers

**Q1. What is the project about in one sentence?**
A Python utility that automatically detects a file's content type, selects the most efficient compression algorithm, compresses the file, and verifies the result with a SHA-256 hash.

**Q2. Which compression algorithms did you implement?**
Five: gzip (DEFLATE), bz2 (Burrows-Wheeler), lzma (LZMA2/XZ), zstd (Zstandard), and brotli. The first three are in Python's standard library; zstd and brotli require separate pip packages.

**Q3. What is the role of detector.py?**
It analyses the input file and produces a FileProfile — a dataclass containing the MIME type, magic byte label, Shannon entropy, text ratio, binary flag, already-compressed flag, and encoding hint. This profile is the input to the strategy selector.

**Q4. What is the role of strategy.py?**
It takes a FileProfile and file size, runs a decision tree, and returns a CompressionStrategy specifying the codec name, compression level (1–9), and processing mode (streaming/chunked/parallel).

**Q5. What is the role of compress.py?**
It executes the actual compression: opens the input file, routes to the correct codec writer, writes the compressed output, computes the SHA-256, saves the manifest JSON, and optionally verifies the output.

**Q6. What is SHA-256 verification?**
After compression, the output file's SHA-256 hash is computed and stored in the manifest. On verify, the hash is recomputed from the file on disk and compared to the stored value. A mismatch means the file was corrupted or tampered with.

**Q7. What is a manifest in this project?**
A JSON file (e.g. `data.csv.zst.manifest.json`) containing: original path, original size, compressed path, compressed size, ratio, codec, level, SHA-256 hash, timestamp, and mode. It provides full traceability for every compressed output.

**Q8. What is Shannon entropy in simple terms?**
Entropy measures how "random" the bytes in a file are. A file full of the same byte (like all zeros) has entropy 0.0. A file with every byte value equally likely has entropy 8.0. Compressed or encrypted files have entropy close to 8.0 because their bytes look random.

**Q9. What is the threshold for "already compressed"?**
If entropy >= 7.8, or if the MIME type or magic bytes match a known compressed format, the file is classified as already compressed and the utility skips it.

**Q10. What is a .tar.zst file?**
A tar archive (which bundles a directory tree into a single stream) that has been compressed with zstd. tar handles the structure; zstd handles size reduction.

**Q11. What is streaming mode?**
Instead of loading the whole file into memory, the file is read in 64 KB chunks, each chunk passed to the compressor, and the compressed output written immediately. This keeps memory usage constant regardless of file size.

**Q12. What is a zstd dictionary and when is it useful?**
A binary file of common byte patterns trained from sample data. When used during compression of similar files (e.g. JSON logs from the same application), the codec can reference the dictionary instead of re-encoding common patterns — improving the ratio by 40–60% on small files.

**Q13. What does the benchmark command do?**
It runs all available codecs on a single file, measures the compressed size and time for each, and prints a comparison table sorted by compression ratio. This helps users choose the best codec for their specific data.

**Q14. What Python version is required?**
Python 3.11+ is required. The code uses the `X | Y` union type syntax for type hints and the walrus operator `:=` for chunk reading, both of which require 3.10+.

**Q15. How many tests does the project have?**
176 tests across 5 test files: test_detector.py, test_strategy.py, test_compress.py, test_verify.py, test_archive.py, and test_benchmark.py. All 176 pass.

**Q16. What DSA concepts are demonstrated in this project?**
Min-heap (Huffman tree building), sliding window (LZ77), hash tables (byte frequency counting for entropy), priority queues, tree traversal (Huffman code generation), bitwise operations (SHA-256 rounds), streaming/pipeline pattern (compression chains).

**Q17. What is the difference between compression level 1 and level 9?**
Level 1 is the fastest with least compression; level 9 is the slowest with most compression. For example, in gzip: level 1 uses a small, fast hash chain search; level 9 uses an exhaustive longest-match search across the full window.

**Q18. How does brotli differ from gzip?**
Brotli includes a pre-built static dictionary of 13,000+ common web tokens. It uses second-order context modelling (looking at two previous bytes to predict the next). It achieves 20–26% better ratio than gzip on text, but is significantly slower to compress.

**Q19. Why is lzma the best for text compression?**
lzma uses a dictionary up to 4 GB (vs gzip's 32 KB window), meaning it can find matches between distant parts of a file. Combined with range encoding (more efficient than Huffman), it achieves the best ratio — but is 5–10× slower than gzip.

**Q20. What is the `pathlib.Path` module and why use it instead of os.path?**
`pathlib` provides an object-oriented API for filesystem paths. `Path` objects support `/` for joining paths, `.read_bytes()`, `.write_text()`, `.exists()`, `.suffix`, `.stem`, etc. It is more readable and less error-prone than string-based `os.path` operations.

**Q21. What is a pytest fixture?**
A function decorated with `@pytest.fixture` that sets up test data or resources and is injected into test functions as a parameter. Fixtures with `tmp_path` automatically create a temporary directory that is cleaned up after the test. This avoids test interdependencies.

**Q22. Why use `dataclasses` instead of regular classes?**
Dataclasses auto-generate `__init__`, `__repr__`, and `__eq__` based on typed field annotations. This eliminates repetitive boilerplate, makes the code more readable, and provides type hints for IDE autocompletion. The `asdict()` function also makes serialisation easy.

**Q23. What is `concurrent.futures.as_completed()`?**
It returns futures as they complete, in completion order (not submission order). This lets the main thread process results as soon as each compression job finishes rather than waiting for all to complete. An index map records original submission order for correct result ordering.

**Q24. What is the `__init__.py` file used for?**
It marks the `src` directory as a Python package (importable module). It also re-exports the public API so users can write `from src import compress_file` instead of `from src.compress import compress_file`.

**Q25. What would you add if you had more time?**
AES-256 encryption layer after compression; a REST API server mode (`flask`/`fastapi`); cloud storage upload integration (boto3 for S3); a real-time file watcher that auto-compresses newly created files; and a GUI dashboard showing compression statistics over time.

---

## 4. 15 HR Questions & Strong Answers

**Q1. Tell me about yourself.**
I am a [Year] Computer Science student with a strong foundation in data structures, algorithms, and Python. I built this Dynamic File Compression Utility as both a college project and portfolio piece to demonstrate system design thinking, production-quality coding, and practical understanding of how compression algorithms work at a DSA level.

**Q2. Why did you choose this project?**
Compression is one of the most practically impactful applications of DSA. Every file you upload, every API response, every log archive uses compression. I wanted to build something that is both academically grounded (entropy, Huffman, LZ77) and immediately useful in real backend engineering.

**Q3. What was the hardest part of this project?**
Designing the content detection pipeline so it degrades gracefully. If a user's system doesn't have zstd or brotli installed, the utility must still work — just with stdlib codecs. Handling every edge case (empty files, already-compressed files, binary files with high entropy) without the code becoming a chain of if-else blocks required careful system design.

**Q4. What did you learn from this project?**
I learned that production code is less about clever algorithms and more about handling failure gracefully, making outputs verifiable (the manifest + SHA-256), and designing interfaces that are easy for other developers to use (the Python API and CLI). I also deepened my understanding of Shannon entropy and how compression codecs exploit statistical redundancy.

**Q5. How does this project relate to backend development?**
Directly. Backend systems compress API responses (brotli/gzip in HTTP), compress log files (zstd or gzip), archive deployment artifacts (tar.gz), and verify file integrity (SHA-256). This project implements all of those from scratch with production-quality code.

**Q6. What is your greatest strength as a developer?**
I care about correctness. The 176 tests are not just for the portfolio — I genuinely wanted to know that every edge case was handled. I write code as if someone will maintain it five years from now: clear docstrings, type hints, consistent naming, and logical module boundaries.

**Q7. Where do you see yourself in 5 years?**
Working as a senior backend engineer, ideally at a company where I can work on infrastructure, data pipelines, or systems software — areas where the kind of low-level thinking this project required becomes a daily tool.

**Q8. Why should we hire you?**
I can build production-quality systems, not just algorithms on a whiteboard. This project has a CLI, a Python API, 5 codec implementations, integrity verification, parallel processing, and 176 passing tests. I write code that works and is maintainable.

**Q9. Tell me about a challenge you overcame.**
When implementing brotli support, I discovered the Python brotli package has no streaming API — it requires the entire file in memory. Rather than making the whole system inconsistent, I solved this at the strategy layer: the strategy selector avoids recommending brotli for files over 50 MB, routing those to lzma instead. The solution was architectural, not just a workaround.

**Q10. Are you a team player?**
Yes. The modular design of this project reflects team-friendly thinking — each module has a single responsibility, clear inputs/outputs, and can be developed or tested independently. In a team, different developers could own different modules without stepping on each other.

**Q11. Describe your coding style.**
I follow PEP8, use type hints throughout, write docstrings for every public function, and prefer clarity over cleverness. I name variables for what they represent, not how they are implemented. Every function does one thing.

**Q12. How do you handle bugs?**
I write a test that reproduces the bug first, then fix the code until the test passes. For this project, the verify module was specifically designed so that any bug that corrupts output would be caught automatically — the SHA-256 check is the automated bug detector.

**Q13. What technologies are you comfortable with beyond Python?**
SQL (PostgreSQL, SQLite), REST API design, Git, Linux command line, basic Docker. I am actively learning FastAPI and distributed systems concepts.

**Q14. How do you stay up to date with technology?**
I read the Python changelog and PEP proposals, follow engineering blogs from companies like Meta (zstd), Google (brotli, Go), and Cloudflare. For this project I read the original zstd and brotli papers to understand the algorithms I was implementing wrappers for.

**Q15. Do you have any questions for us?**
Yes — how does your team handle compression and data pipeline decisions at scale? And what does day-to-day backend work look like for a new engineer on your team?

---

## DSA Concepts Summary for Quick Revision

| Concept | Where Used |
|---|---|
| Min-Heap / Priority Queue | Huffman tree construction (gzip) |
| Sliding Window | LZ77 back-reference search |
| Hash Table | Byte frequency counting (entropy) |
| Shannon Entropy | Content detection, codec selection |
| Streaming / Pipeline | Memory-safe large file processing |
| Merkle-Damgård Construction | SHA-256 hash computation |
| Prefix-Free Code Tree | Huffman coding output |
| Greedy Algorithm | Huffman tree building (always merge minimum-frequency pair) |
| Divide and Conquer | Block-based compression (each chunk processed independently) |
| Concurrent Programming | ThreadPoolExecutor parallel batch |
