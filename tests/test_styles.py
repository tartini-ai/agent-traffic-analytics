"""Each stylesheet stored once: agentcake/styles.py, through agentcake/streams.py.

    python3 -I -m unittest discover -s tests -p test_styles.py -v      (from the cake folder)

rrweb copies a page's CSS into every full snapshot; cake keeps each such text once, by hash, and gives the events
back byte for byte. Small styles, other streams and a switched-off setting leave the text where it is. A stylesheet is
kept compressed with lzma; one an AgentCake before 0.6.5 kept with zstd is put back too, on a Python that reads zstd.
A new visit that sends such a stylesheet keeps it again with lzma, on any Python: its own replay never needs zstd.
"""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from agentcake import codecs, replay_chunks, store, streams, styles  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402
from zstd_frames import needs_lzma, without_zstd, writing_zstd  # noqa: E402

BASE = 1794517500000
LATER = BASE + 120_000
CSS = ".nav{color:#123}\n.btn::after{content:\"\\u2192 → \\\\\"}\t/* é */ " * 30  # quotes, escapes, non-ASCII
STYLE_TEXT = "h1{margin:0 auto;font:600 2rem/1.2 serif}" * 20
DEPTH = 1_500  # levels: deeper than Python's recursion goes (1,000), not deeper than json reads from 3.12 on


def fresh_db(add_cleanup):
    """A new database in a scratch CAKE_HOME, until add_cleanup's cleanups run (cake_home.scratch)."""
    cake_home.scratch(add_cleanup)
    return store.db()


def snapshot(ts, css=CSS, ascii_only=True):
    node = {"type": 0, "childNodes": [
        {"type": 2, "tagName": "link", "attributes": {"rel": "stylesheet", "_cssText": css}, "childNodes": []},
        {"type": 2, "tagName": "style", "attributes": {}, "childNodes": [
            {"type": 3, "textContent": STYLE_TEXT, "isStyle": True, "id": 9}]},
        {"type": 2, "tagName": "p", "attributes": {"title": "small"}, "childNodes": [
            {"type": 3, "textContent": "Hello", "id": 10}]}]}
    return json.dumps({"type": 2, "data": {"node": node, "initialOffset": {"top": 0, "left": 0}}, "timestamp": ts},
                      ensure_ascii=ascii_only)


def stored_lines(con, sid):
    return [line for line in streams.stored_lines(con, sid, "rrweb")]


class Dedup(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db(self.addCleanup)
        self.addCleanup(self.con.close)

    def put(self, sid, items, stream="rrweb", cfg=SETTINGS):
        streams.append(self.con, sid, stream, items, BASE, cfg=cfg)
        streams.seal(self.con, LATER, force=True, cfg=cfg)
        self.con.commit()

    def read(self, sid, stream="rrweb"):
        return [t for _, _, t in streams.read_events(self.con, sid, [stream])]

    def test_stylesheets_are_taken_out_and_put_back_byte_for_byte(self):
        for ascii_only in (True, False):
            sid = f"s-{ascii_only}"
            events = [(BASE, snapshot(BASE, ascii_only=ascii_only)), (BASE + 5, '{"type":3,"data":{"source":1}}')]
            self.put(sid, events)
            self.assertEqual(self.read(sid), [t for _, t in events])
            (ts, text, refs), _ = stored_lines(self.con, sid)
            self.assertEqual(len(refs), 2, "the <link> CSS and the <style> text")
            self.assertNotIn("serif", text)
            self.assertIn('"title": "small"', text, "everything else stays in the line")

    def test_a_stylesheet_is_stored_once_for_every_visit_that_sends_it(self):
        for n in range(4):
            self.put(f"visit{n}", [(BASE + n, snapshot(BASE + n))])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM styles").fetchone()[0], 2)
        for n in range(4):
            (_, text, refs), = stored_lines(self.con, f"visit{n}")
            self.assertEqual(len(refs), 2, "every visit's chunk holds only references")
            self.assertNotIn(".nav{", text)
            self.assertEqual(self.read(f"visit{n}"), [snapshot(BASE + n)])

    @needs_lzma
    def test_a_stylesheet_is_kept_compressed_with_lzma(self):
        self.put("visit", [(BASE, snapshot(BASE))])
        self.assertEqual(self.con.execute("SELECT DISTINCT codec FROM styles").fetchall(), [("lzma",)])
        self.assertEqual(self.read("visit"), [snapshot(BASE)])

    def test_a_stylesheet_an_older_agentcake_kept_with_zstd_is_put_back(self):
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        with writing_zstd():
            self.put("visit", [(BASE, snapshot(BASE))])
        self.assertEqual(self.con.execute("SELECT DISTINCT codec FROM styles").fetchall(), [("zstd",)])
        self.assertEqual(self.read("visit"), [snapshot(BASE)])

    @needs_lzma
    def test_without_zstd_a_new_visit_keeps_a_stylesheet_again_that_an_older_agentcake_kept_with_zstd(self):
        """A data folder an AgentCake before 0.6.5 wrote on Python 3.14, moved to a Python without compression.zstd:
        a new visit that sends the same stylesheet must not refer to a row that cannot be read."""
        with writing_zstd():
            self.put("old", [(BASE, snapshot(BASE))])
        with without_zstd():
            self.put("new", [(BASE + 1, snapshot(BASE + 1))])
            self.assertEqual(self.read("new"), [snapshot(BASE + 1)])
        self.assertEqual(self.con.execute("SELECT DISTINCT codec FROM styles").fetchall(), [("lzma",)])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM styles").fetchone()[0], 2, "still once each")

    @needs_lzma
    def test_with_zstd_too_a_new_visit_keeps_it_again_with_lzma(self):
        """On Python 3.14, between the upgrade and the night that rewrites the older stylesheets (recompress.py): the
        new visit's replay must not need zstd, or a move to Python 3.11-3.13 before that night loses it."""
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        with writing_zstd():
            self.put("old", [(BASE, snapshot(BASE))])
        self.put("new", [(BASE + 1, snapshot(BASE + 1))])
        self.assertEqual(self.con.execute("SELECT DISTINCT codec FROM styles").fetchall(), [("lzma",)])
        self.assertEqual([self.read(sid) for sid in ("old", "new")], [[snapshot(BASE)], [snapshot(BASE + 1)]])

    def test_whether_a_replay_can_be_read_is_told_by_its_stylesheets_codecs_not_their_text(self):
        """The replay's chunk answer asks it for each 10-second window the player loads (api/replay.py): the
        stylesheets' codecs tell, without their text, which may be most of a replay's bytes."""
        self.put("visit", [(BASE, snapshot(BASE))])
        statements = []
        self.con.set_trace_callback(statements.append)
        try:
            self.assertFalse(streams.unreadable(self.con, "visit", "rrweb"))
        finally:
            self.con.set_trace_callback(None)
        self.assertTrue([sql for sql in statements if "styles" in sql], "it looked at the stylesheets")
        self.assertEqual([sql for sql in statements if "body" in sql], [])

    def test_small_styles_other_streams_and_the_off_switch_keep_text_inline(self):
        small = snapshot(BASE, css="a{b:c}")
        self.put("small", [(BASE, small)])
        self.assertEqual(len(stored_lines(self.con, "small")[0][2]), 1, "only the long <style> text is taken out")
        self.put("raw", [(BASE, snapshot(BASE))], stream="raw")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM chunks c WHERE c.stream='raw' AND styles IS NOT NULL").fetchone()[0], 0)
        self.put("off", [(BASE, snapshot(BASE))], cfg=dict(SETTINGS, css_dedup=False))
        self.assertEqual(stored_lines(self.con, "off")[0][2], [])
        self.assertEqual(self.read("off"), [snapshot(BASE)])

    def test_an_event_nested_deeper_than_python_recursion_is_walked_to_its_end(self):
        """An upload holds any JSON: an event nested 1,500 levels deep (deeper than Python's recursion goes), with a
        stylesheet at the bottom and one after it, is sealed with both taken out, and read back byte for byte. Its text
        is written here as it is sent: json.dumps on Python 3.11 writes no more levels than its recursion goes, and
        json.loads there reads no more either (the next test is that case)."""
        bottom = json.dumps({"type": 3, "textContent": STYLE_TEXT, "isStyle": True, "id": 9})
        deep = ('{"type": 2, "data": {"node": ' + "[" * DEPTH + bottom + "]" * DEPTH
                + ', "_cssText": ' + json.dumps(CSS) + '}, "timestamp": ' + str(BASE) + "}")
        try:
            json.loads(deep)
        except RecursionError:
            self.skipTest("this Python's json reads fewer levels than 1,500 (3.11): the next test is that case")
        text, refs = styles.cut_styles(self.con, deep, BASE)
        self.assertEqual((len(refs), "serif" in text, CSS in text), (2, False, False))
        self.put("deep", [(BASE, deep), (BASE + 5, '{"type":3,"data":{"source":1}}')])
        self.assertEqual(self.read("deep"), [deep, '{"type":3,"data":{"source":1}}'])
        self.assertEqual(len(stored_lines(self.con, "deep")[0][2]), 2)

    def test_an_event_json_cannot_read_here_is_sealed_as_it_is(self):
        """An event a Python that reads more levels of JSON stored (a database moved to Python 3.11, whose json reads
        about 1,000) is sealed whole, its stylesheets left in the line, and read back byte for byte."""
        event = snapshot(BASE)
        loads = json.loads

        def shallow(text, *args, **kwargs):
            if text == event:
                raise RecursionError("maximum recursion depth exceeded while decoding a JSON array")
            return loads(text, *args, **kwargs)

        with mock.patch.object(json, "loads", side_effect=shallow):
            self.assertEqual(styles.cut_styles(self.con, event, BASE), (event, []))
            self.put("shallow", [(BASE, event)])
        self.assertEqual(stored_lines(self.con, "shallow")[0][2], [])
        self.assertEqual(self.read("shallow"), [event])

    def test_text_that_only_looks_like_a_stylesheet_is_left_alone(self):
        tricky = json.dumps({"type": 3, "data": {"note": "_cssText isStyle", "adds": []}, "timestamp": BASE})
        self.put("tricky", [(BASE, tricky)])
        self.assertEqual(self.read("tricky"), [tricky])
        self.assertEqual(stored_lines(self.con, "tricky")[0][2], [])

    def test_styles_no_chunk_uses_any_more_are_deleted(self):
        self.put("a", [(BASE, snapshot(BASE))])
        self.put("b", [(BASE, snapshot(BASE, css=CSS + "/* b */"))])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM styles").fetchone()[0], 3)
        streams.drop_replay(self.con, "b")
        self.assertEqual(styles.gc_styles(self.con), 1, "b's own stylesheet; the shared <style> text stays")
        self.con.commit()
        self.assertEqual(self.read("a"), [snapshot(BASE)])

    def test_the_chunk_file_does_not_hold_the_stylesheet(self):
        self.put("one", [(BASE, snapshot(BASE))])
        f, off, n = self.con.execute("SELECT file, byte_offset, byte_length FROM chunks").fetchone()
        _, lines = replay_chunks.read_chunk(f, off, n)
        self.assertNotIn("serif", "".join(lines))


if __name__ == "__main__":
    unittest.main()
