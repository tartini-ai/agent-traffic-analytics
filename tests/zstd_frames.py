"""Replay data as an AgentCake before 0.6.5 wrote it on Python 3.14: zstd, which AgentCake now only reads.

frame(data) is one zstd frame that holds data in raw blocks (RFC 8878: a block stored as it is). Any zstd decoder
reads it, and any Python can write it, so the tests of old data also run where compression.zstd is missing (Python
3.11-3.13), as they must. writing_zstd() is a context in which AgentCake's writers (streams.py, styles.py,
recompress.py) write such frames at the levels that AgentCake gave zstd, as it did. without_zstd() is a Python without
compression.zstd; on such a Python it changes nothing. needs_lzma skips a test of what AgentCake writes or reads with
lzma on a Python built without the lzma module, where it writes zlib.
"""
import contextlib
import unittest
from unittest import mock

from agentcake import codecs
from agentcake.storage_config import SETTINGS

MAGIC = (0xFD2FB528).to_bytes(4, "little")  # protocol: RFC 8878, a frame's Magic_Number
DESCRIPTOR = 0xE0  # protocol: RFC 8878 Frame_Header_Descriptor: Frame_Content_Size_Flag 3 (8 bytes), Single_Segment
SIZE_BYTES = 8  # protocol: the Frame_Content_Size that flag 3 gives
BLOCK = 128 * 1024  # protocol: RFC 8878 Block_Maximum_Size
TYPE_SHIFT = 3  # protocol: Block_Header: Last_Block is bit 0, Block_Type bits 1-2 (0, Raw_Block), Block_Size above
HEADER_BYTES = 3  # protocol: a Block_Header's size
LEVELS = {"live": 3, "archive": 19}  # storage.json's zstd levels before 0.6.5, which a chunk's header records
needs_lzma = unittest.skipIf(codecs.LZMA is None, "this Python was built without the lzma module: AgentCake writes zlib")


def frame(data):
    """One zstd frame holding data in raw blocks."""
    pieces = [data[at:at + BLOCK] for at in range(0, len(data), BLOCK)] or [b""]
    out = [MAGIC, bytes([DESCRIPTOR]), len(data).to_bytes(SIZE_BYTES, "little")]
    for index, piece in enumerate(pieces):
        last = index == len(pieces) - 1
        out += [((len(piece) << TYPE_SHIFT) | int(last)).to_bytes(HEADER_BYTES, "little"), piece]
    return b"".join(out)


class _Frames:
    """codecs.compressor()'s interface: what it is given, as one frame at flush()."""

    def __init__(self):
        self.data = []

    def compress(self, data):
        self.data.append(data)
        return b""

    def flush(self):
        return frame(b"".join(self.data))


@contextlib.contextmanager
def writing_zstd():
    """AgentCake's writers write zstd frames, as they did on Python 3.14 before 0.6.5."""
    compressor, level_for = codecs.compressor, codecs.level_for

    def zstd_compressor(codec, level):
        return _Frames() if codec == "zstd" else compressor(codec, level)

    def zstd_level_for(codec, purpose, cfg=SETTINGS):
        return LEVELS[purpose] if codec == "zstd" else level_for(codec, purpose, cfg)

    with mock.patch.multiple(codecs, writer_codec=lambda cfg=SETTINGS: "zstd", compressor=zstd_compressor,
                             level_for=zstd_level_for):
        yield


@contextlib.contextmanager
def without_zstd():
    """A Python without compression.zstd (3.11-3.13)."""
    with mock.patch.object(codecs, "ZSTD", None):
        yield
