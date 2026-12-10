"""Replay chunk files and their compression: agentcake/replay_chunks.py and agentcake/codecs.py.

    python3 -I -m unittest tests.test_replay_chunks -v      (from the cake folder)

A chunk survives compression byte for byte with lzma and with zlib, read in blocks; its header names the codec and
level it was written with. New chunks are lzma, or zlib on a Python built without lzma; AgentCake writes no zstd any
more and reads the zstd chunks an AgentCake before 0.6.5 wrote on Python 3.14, and a Python without compression.zstd
says clearly that it cannot read one; every test module loads on a Python built without lzma. Chunks are appended to
replays/<UTC date>/<UTC hour>.bin and found again by (file, offset, length).
"""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from agentcake import codecs, replay_chunks  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402
from zstd_frames import needs_lzma, without_zstd, writing_zstd  # noqa: E402

# 2026-11-12 21:05:00 UTC, in epoch milliseconds
LOAD_S = 120  # how long loading every test module may take
LOAD_WITHOUT_LZMA = """
import sys, unittest
sys.modules["_lzma"] = None  # import lzma raises ImportError, as on a Python built without liblzma
failed = []
def walk(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            walk(test)
        elif type(test).__name__ == "_FailedTest":
            failed.append(test._testMethodName)
walk(unittest.defaultTestLoader.discover(sys.argv[1]))
print(" ".join(sorted(failed)))
"""  # the test modules that fail to load, as discovery names them

WRITE_MS = 1794517500000


def fresh_home(add_cleanup):
    """A scratch CAKE_HOME until add_cleanup's cleanups run (cake_home.scratch)."""
    return cake_home.scratch(add_cleanup)


def sample_lines(n=300):
    """rrweb-like lines: a snapshot with CSS and non-ASCII text, then many small mouse events."""
    snap = {"type": 2, "data": {"node": {"type": 0, "childNodes": [{"type": 2, "tagName": "style", "attributes": {
        "_cssText": "body{font-family:system-ui}" * 40}, "childNodes": [{"type": 3, "textContent": "Café ☕  "}]}]}},
        "timestamp": WRITE_MS}
    lines = [replay_chunks.encode_line(WRITE_MS, json.dumps(snap))]
    for i in range(1, n):
        ev = {"type": 3, "data": {"source": 1, "positions": [{"x": i, "y": 2 * i, "id": 7, "timeOffset": -i}]},
              "timestamp": WRITE_MS + i}
        lines.append(replay_chunks.encode_line(WRITE_MS + i, json.dumps(ev, separators=(",", ":"))))
    return lines


def meta(n):
    return {"session": "s1", "stream": "rrweb", "t0": WRITE_MS, "t1": WRITE_MS + n - 1, "n": n}


class Lines(unittest.TestCase):
    def test_a_line_gives_back_its_time_text_and_style_references_exactly(self):
        text = '{"type": 3, "data": {"text": "\\u00e9\\n\\"q\\""}, "timestamp": 5}'
        self.assertEqual(replay_chunks.decode_line(replay_chunks.encode_line(5, text)), (5, text, [], None))
        refs = [[12, "ab" * 16], [40, "cd" * 16]]
        self.assertEqual(replay_chunks.decode_line(replay_chunks.encode_line(-7, text, refs)), (-7, text, refs, None))

    def test_a_line_keeps_the_page_view_its_event_was_recorded_on(self):
        text = '{"t":5.5,"ty":"click"}'
        line = replay_chunks.decode_line(replay_chunks.encode_line(5, text, [[2, "ab"]], "c2a8f0"))
        self.assertEqual((line.t, line.text, line.css, line.page), (5, text, [[2, "ab"]], "c2a8f0"))

    def test_every_line_is_json(self):
        line = replay_chunks.encode_line(9, '{"a": [1, 2]}', [[3, "ff"]])
        self.assertEqual(json.loads(line), {"t": 9, "css": [[3, "ff"]], "e": {"a": [1, 2]}})
        with_page = replay_chunks.encode_line(9, '{"a": 1}', page="pv7")
        self.assertEqual(json.loads(with_page), {"t": 9, "p": "pv7", "e": {"a": 1}})


class RoundTrip(unittest.TestCase):
    def setUp(self):
        fresh_home(self.addCleanup)

    def roundtrip(self, codec):
        lines = sample_lines()
        level = codecs.level_for(codec, "live")
        ref = replay_chunks.write_chunk(meta(len(lines)), lines, codec, level, WRITE_MS)
        header, got = replay_chunks.read_chunk(ref.file, ref.offset, ref.length)
        self.assertEqual(list(got), lines)
        self.assertEqual(header["codec"], codec)
        self.assertEqual(header["level"], level)
        self.assertEqual(header["raw"], len(("\n".join(lines) + "\n").encode("utf-8")))
        self.assertEqual(ref.raw_bytes, header["raw"])
        self.assertLess(ref.length, header["raw"], "compressed")
        return ref

    @needs_lzma
    def test_lzma_chunk_decompresses_byte_for_byte(self):
        self.roundtrip("lzma")

    def test_zlib_chunk_decompresses_byte_for_byte(self):
        self.roundtrip("zlib")

    @needs_lzma
    def test_decompression_is_streamed_in_blocks_and_lines_survive_block_edges(self):
        lines = sample_lines(2000)
        small = dict(SETTINGS, read_block_bytes=97)  # far smaller than one line: every line crosses block edges
        for codec in ("lzma", "zlib"):
            ref = replay_chunks.write_chunk(meta(len(lines)), lines, codec, codecs.level_for(codec, "live"), WRITE_MS)
            _, got = replay_chunks.read_chunk(ref.file, ref.offset, ref.length, cfg=small)
            self.assertEqual(list(got), lines, codec)
            payload = self.payload(ref)
            pieces = list(codecs.iter_decompress(codec, payload, small["read_block_bytes"]))
            self.assertTrue(all(len(piece) <= small["read_block_bytes"] for piece in pieces), codec)
            self.assertEqual(b"".join(pieces).decode("utf-8"), "\n".join(lines) + "\n", codec)

    def payload(self, ref):
        """The compressed payload of the chunk at ref, after its header."""
        with open(os.path.join(replay_chunks.replay_dir(), ref.file), "rb") as f:
            f.seek(ref.offset)
            blob = f.read(ref.length)
        size, = replay_chunks.HEADER_LENGTH.unpack(blob[len(replay_chunks.MAGIC):replay_chunks.PREFIX])
        return blob[replay_chunks.PREFIX + size:]

    def test_chunks_of_one_hour_share_a_file_at_growing_offsets(self):
        a = self.roundtrip("zlib")
        b = replay_chunks.write_chunk(meta(1), ["x"], "zlib", codecs.level_for("zlib", "live"), WRITE_MS + 60_000)
        self.assertEqual(a.file, "2026-11-12/21.bin")
        self.assertEqual(b.file, a.file)
        self.assertEqual(b.offset, a.offset + a.length)
        self.assertTrue(os.path.isfile(os.path.join(replay_chunks.replay_dir(), "2026-11-12", "21.bin")))
        c = replay_chunks.write_chunk(meta(1), ["x"], "zlib", codecs.level_for("zlib", "live"), WRITE_MS + 3600_000)
        self.assertEqual(c.file, "2026-11-12/22.bin", "the next hour starts a new file")

    @needs_lzma
    def test_a_damaged_chunk_is_refused(self):
        for codec in ("lzma", "zlib"):
            ref = self.roundtrip(codec)
            payload = self.payload(ref)
            for damaged in (payload[:-1], payload + b"\x00"):  # cut short; bytes after the end of the stream
                with self.assertRaises(codecs.CorruptPayload, msg=codec):
                    list(codecs.iter_decompress(codec, damaged, SETTINGS["read_block_bytes"]))
            path = os.path.join(replay_chunks.replay_dir(), ref.file)
            with open(path, "r+b") as f:
                f.seek(ref.offset + ref.length - 3)
                f.write(b"\x00\x00\x00")
            with self.assertRaises(replay_chunks.ChunkError, msg=codec):
                list(replay_chunks.read_chunk(ref.file, ref.offset, ref.length)[1])
            with self.assertRaises(replay_chunks.ChunkError, msg=codec):
                replay_chunks.read_chunk(ref.file, ref.offset + 1, ref.length - 1)


class Writers(unittest.TestCase):
    """New chunks are lzma at the live level, or zlib on a Python built without lzma; AgentCake writes no zstd."""

    def setUp(self):
        fresh_home(self.addCleanup)

    @needs_lzma
    def test_new_chunks_are_lzma_and_say_so_in_their_header(self):
        self.assertEqual((codecs.writer_codec(), codecs.level_for("lzma", "live"), codecs.level_for("lzma", "archive")),
                         ("lzma", 0, 6))
        self.assert_written_and_read("lzma")

    def test_without_lzma_new_chunks_are_zlib(self):
        with mock.patch.object(codecs, "LZMA", None):
            self.assertEqual(codecs.writer_codec(), "zlib")
            self.assert_written_and_read("zlib")

    @needs_lzma
    def test_the_preferred_codec_comes_from_the_settings(self):
        self.assertEqual(codecs.writer_codec(dict(SETTINGS, codec="zlib")), "zlib")
        self.assertEqual(codecs.writer_codec(), "lzma")

    def test_zstd_is_not_written(self):
        with self.assertRaises(ValueError):
            codecs.compressor("zstd", 3)
        self.assertNotIn("zstd", SETTINGS["levels"])

    def test_every_test_module_loads_on_a_python_built_without_lzma(self):
        """AgentCake runs on such a Python (a pyenv build without liblzma has no _lzma), writing zlib: its tests must
        load there too, and none may fail in discovery for importing lzma."""
        tests = os.path.dirname(os.path.abspath(__file__))
        loaded = subprocess.run([sys.executable, "-I", "-B", "-c", LOAD_WITHOUT_LZMA, tests], capture_output=True,
                                encoding="utf-8", timeout=LOAD_S, check=True)
        self.assertEqual(loaded.stdout.strip(), "", "modules that failed to load")

    def assert_written_and_read(self, codec):
        lines = sample_lines()
        written = codecs.writer_codec()
        ref = replay_chunks.write_chunk(meta(len(lines)), lines, written, codecs.level_for(written, "live"), WRITE_MS)
        header, got = replay_chunks.read_chunk(ref.file, ref.offset, ref.length)
        self.assertEqual((header["codec"], list(got)), (codec, lines))


class OlderZstd(unittest.TestCase):
    """zstd chunks, which an AgentCake before 0.6.5 wrote on Python 3.14."""

    def setUp(self):
        fresh_home(self.addCleanup)
        self.lines = sample_lines(10)
        with writing_zstd():
            self.ref = replay_chunks.write_chunk(meta(len(self.lines)), self.lines, "zstd", 3, WRITE_MS)

    def test_a_python_with_compression_zstd_reads_them_byte_for_byte(self):
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        header, got = replay_chunks.read_chunk(self.ref.file, self.ref.offset, self.ref.length)
        self.assertEqual((header["codec"], list(got)), ("zstd", self.lines))

    def test_a_python_without_it_says_it_needs_compression_zstd(self):
        with without_zstd():
            with self.assertRaises(codecs.CodecUnavailable) as caught:
                list(replay_chunks.read_chunk(self.ref.file, self.ref.offset, self.ref.length)[1])
        self.assertIn("compression.zstd", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
