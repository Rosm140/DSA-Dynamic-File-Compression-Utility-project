"""
Dynamic File Compression Utility
=================================
Public API exports.
"""

from src.compress import compress_file, decompress_file, compress_many, benchmark_file
from src.archive import compress_folder, decompress_archive, list_archive
from src.verify import verify_file, hash_file, VerificationResult, IntegrityError
from src.detector import analyse_file, FileProfile
from src.strategy import build_strategy, CompressionStrategy, available_codecs
from src.dict_train import train_and_save, load_dictionary

__version__ = "1.0.0"
