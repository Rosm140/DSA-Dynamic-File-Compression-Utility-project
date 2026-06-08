"""
tests/test_strategy.py — Unit Tests for strategy.py
=====================================================
Tests codec selection decision tree, level selection,
mode selection, and strategy building with various FileProfile inputs.
"""

from pathlib import Path
from unittest.mock import patch

import pytest

from src.detector import FileProfile
from src.strategy import (
    CompressionStrategy,
    ZSTD_AVAILABLE,
    BROTLI_AVAILABLE,
    available_codecs,
    build_strategy,
    select_codec,
    select_mode,
)
from src.utils import LARGE_FILE_THRESHOLD


# ---------------------------------------------------------------------------
# Helper: build a synthetic FileProfile
# ---------------------------------------------------------------------------

def make_profile(
    path: str = "test.txt",
    file_size: int = 1024,
    mime_type: str = "text/plain",
    magic_label: str = "unknown",
    magic_bytes: bytes = b"\x00" * 16,
    entropy: float = 4.0,
    text_ratio: float = 0.95,
    is_binary: bool = False,
    is_already_compressed: bool = False,
    encoding: str = "utf-8",
) -> FileProfile:
    return FileProfile(
        path=Path(path),
        file_size=file_size,
        mime_type=mime_type,
        magic_label=magic_label,
        magic_bytes=magic_bytes,
        entropy=entropy,
        text_ratio=text_ratio,
        is_binary=is_binary,
        is_already_compressed=is_already_compressed,
        encoding=encoding,
    )


# ---------------------------------------------------------------------------
# Tests: select_codec
# ---------------------------------------------------------------------------

class TestSelectCodec:
    def test_already_compressed_returns_none(self) -> None:
        profile = make_profile(is_already_compressed=True)
        codec, level, reason = select_codec(profile)
        assert codec == "none"
        assert level == 0
        assert "already compressed" in reason.lower()

    def test_very_low_entropy_uses_zstd_or_lzma(self) -> None:
        profile = make_profile(entropy=1.5)
        codec, level, reason = select_codec(profile)
        assert codec in ("zstd", "lzma")
        assert level == 9

    def test_high_text_ratio_web_content_uses_brotli_or_lzma(self) -> None:
        profile = make_profile(
            text_ratio=0.98,
            mime_type="text/html",
            entropy=4.5,
        )
        codec, level, reason = select_codec(profile)
        assert codec in ("brotli", "lzma")

    def test_high_text_ratio_general_uses_lzma(self) -> None:
        profile = make_profile(
            text_ratio=0.97,
            mime_type="text/plain",
            entropy=4.5,
        )
        codec, level, reason = select_codec(profile)
        # lzma if brotli unavailable or non-web mime
        assert codec in ("lzma", "brotli")

    def test_json_mime_uses_zstd_or_gzip(self) -> None:
        profile = make_profile(
            text_ratio=0.92,
            mime_type="application/json",
            entropy=5.0,
        )
        codec, level, reason = select_codec(profile)
        assert codec in ("zstd", "gzip", "lzma", "brotli")

    def test_compressible_binary_uses_zstd_or_bz2(self) -> None:
        profile = make_profile(
            text_ratio=0.20,
            mime_type="application/octet-stream",
            entropy=4.5,
            is_binary=True,
        )
        codec, level, reason = select_codec(profile)
        assert codec in ("zstd", "bz2")

    def test_medium_entropy_binary_uses_gzip(self) -> None:
        profile = make_profile(
            text_ratio=0.10,
            mime_type="application/octet-stream",
            entropy=6.0,
            is_binary=True,
        )
        codec, level, reason = select_codec(profile)
        assert codec == "gzip"

    def test_high_entropy_uses_gzip_level_1(self) -> None:
        profile = make_profile(
            text_ratio=0.05,
            mime_type="application/octet-stream",
            entropy=7.5,
            is_binary=True,
        )
        codec, level, reason = select_codec(profile)
        assert codec == "gzip"
        assert level == 1

    def test_returns_tuple_of_three(self) -> None:
        profile = make_profile()
        result = select_codec(profile)
        assert len(result) == 3
        codec, level, reason = result
        assert isinstance(codec, str)
        assert isinstance(level, int)
        assert isinstance(reason, str)


# ---------------------------------------------------------------------------
# Tests: select_mode
# ---------------------------------------------------------------------------

class TestSelectMode:
    def test_small_file_chunked(self) -> None:
        assert select_mode(1024) == "chunked"

    def test_large_file_streaming(self) -> None:
        assert select_mode(LARGE_FILE_THRESHOLD + 1) == "streaming"

    def test_exactly_threshold_chunked(self) -> None:
        assert select_mode(LARGE_FILE_THRESHOLD) == "chunked"

    def test_parallel_batch_overrides(self) -> None:
        assert select_mode(1024, is_parallel_batch=True) == "parallel"

    def test_parallel_overrides_large_file(self) -> None:
        # Parallel flag takes precedence over file size
        assert select_mode(LARGE_FILE_THRESHOLD * 10, is_parallel_batch=True) == "parallel"


# ---------------------------------------------------------------------------
# Tests: build_strategy
# ---------------------------------------------------------------------------

class TestBuildStrategy:
    def test_returns_compression_strategy(self) -> None:
        profile = make_profile()
        strategy = build_strategy(profile)
        assert isinstance(strategy, CompressionStrategy)

    def test_strategy_fields_populated(self) -> None:
        profile = make_profile()
        strategy = build_strategy(profile)
        assert strategy.codec in ("gzip", "bz2", "lzma", "zstd", "brotli", "none")
        assert isinstance(strategy.level, int)
        assert strategy.mode in ("streaming", "chunked", "parallel")
        assert isinstance(strategy.reason, str)
        assert isinstance(strategy.skip, bool)

    def test_force_codec_overrides_auto(self) -> None:
        profile = make_profile()
        strategy = build_strategy(profile, force_codec="gzip")
        assert strategy.codec == "gzip"

    def test_force_level_overrides_auto(self) -> None:
        profile = make_profile()
        strategy = build_strategy(profile, force_level=9)
        assert strategy.level == 9

    def test_force_codec_none_sets_skip(self) -> None:
        profile = make_profile()
        strategy = build_strategy(profile, force_codec="none")
        assert strategy.skip is True

    def test_already_compressed_profile_sets_skip(self) -> None:
        profile = make_profile(is_already_compressed=True)
        strategy = build_strategy(profile)
        assert strategy.skip is True
        assert strategy.codec == "none"

    def test_invalid_force_codec_raises_value_error(self) -> None:
        profile = make_profile()
        with pytest.raises(ValueError, match="Unknown codec"):
            build_strategy(profile, force_codec="fakealgo")

    def test_large_file_gets_streaming_mode(self) -> None:
        profile = make_profile(file_size=LARGE_FILE_THRESHOLD * 2)
        strategy = build_strategy(profile)
        assert strategy.mode == "streaming"

    def test_small_file_gets_chunked_mode(self) -> None:
        profile = make_profile(file_size=1024)
        strategy = build_strategy(profile)
        assert strategy.mode == "chunked"

    def test_parallel_batch_mode(self) -> None:
        profile = make_profile()
        strategy = build_strategy(profile, is_parallel_batch=True)
        assert strategy.mode == "parallel"

    def test_str_representation_normal(self) -> None:
        profile = make_profile()
        strategy = build_strategy(profile)
        s = str(strategy)
        assert "CompressionStrategy" in s

    def test_str_representation_skip(self) -> None:
        profile = make_profile(is_already_compressed=True)
        strategy = build_strategy(profile)
        assert "SKIP" in str(strategy)


# ---------------------------------------------------------------------------
# Tests: available_codecs
# ---------------------------------------------------------------------------

class TestAvailableCodecs:
    def test_returns_list(self) -> None:
        codecs = available_codecs()
        assert isinstance(codecs, list)
        assert len(codecs) >= 3  # gzip, bz2, lzma always available

    def test_stdlib_codecs_always_available(self) -> None:
        codecs = available_codecs()
        codec_names = {c["codec"] for c in codecs}
        assert "gzip" in codec_names
        assert "bz2" in codec_names
        assert "lzma" in codec_names

    def test_all_entries_have_required_keys(self) -> None:
        for codec in available_codecs():
            assert "codec" in codec
            assert "available" in codec
            assert "source" in codec
            assert "notes" in codec

    def test_stdlib_codecs_marked_available(self) -> None:
        codecs = {c["codec"]: c for c in available_codecs()}
        assert codecs["gzip"]["available"] is True
        assert codecs["bz2"]["available"] is True
        assert codecs["lzma"]["available"] is True

    def test_zstd_availability_matches_import(self) -> None:
        codecs = {c["codec"]: c for c in available_codecs()}
        assert codecs["zstd"]["available"] == ZSTD_AVAILABLE

    def test_brotli_availability_matches_import(self) -> None:
        codecs = {c["codec"]: c for c in available_codecs()}
        assert codecs["brotli"]["available"] == BROTLI_AVAILABLE
