"""The night's work on the data an AgentCake before 0.6.5 kept with zstd: agentcake/recompress.py and styles.py.

    python3 -I -m unittest discover -s tests -p test_recompress_zstd.py -v      (from the cake folder)

On a Python without compression.zstd the night passes over a session in zstd and recompresses the rest; on one with it,
it rewrites every session with a zstd chunk, archived or not, and every zstd stylesheet, with lzma. The stylesheets are
rewritten one at a time: one that cannot be read is left as it was and the night goes on, one that cannot be written
undoes none and stops nothing, and one whose text lost its hash is left for a visit that sends it again. A judgement
that failed on data the night rewrote is tried again: that of a session whose own chunks, whose stylesheets or whose
tab's earlier session were zstd, and that of the sessions that use a zstd stylesheet a visit sent again: looked for
among the sessions whose judgement failed alone (an index of theirs), each once, and not one whose own chunks this
Python cannot read, which would only fail again. Old zstd data is made by zstd_frames.py; the night's other work is in
test_recompress.py.
"""
import contextlib
import hashlib
import io
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from agentcake import codecs, judging, recompress, styles  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402
from test_recompress import BASE, CSS, DAY, OLD, everything, fresh_db, record  # noqa: E402
from zstd_frames import frame, needs_lzma, without_zstd, writing_zstd  # noqa: E402


def css_hash(css):
    return hashlib.sha256(css.encode()).hexdigest()[:SETTINGS["css_hash_chars"]]


def kept_zstd(con, css, body=None):
    """A stylesheet as an AgentCake before 0.6.5 kept it, with zstd (body: other bytes in its place); its hash."""
    digest = css_hash(css)
    con.execute("INSERT INTO styles(hash, body, codec, raw_bytes, created_ms) VALUES(?, ?, 'zstd', ?, ?)",
                (digest, frame(css.encode()) if body is None else body, len(css), OLD))
    return digest


def failed(con, sid, end_ms):
    """A session this version's judge failed on, on this Python (judging.py)."""
    con.execute("INSERT INTO sessions(id, start_ms, end_ms, model_version) VALUES(?, ?, ?, ?)",
                (sid, end_ms - 60_000, end_ms, f"{judging.FAILED}{end_ms}:{judging.judge_here()}"))


def judge_named(con, sid):
    """The judge a session's failed judgement names, and the codecs it read ("" when any judge may try it again)."""
    return con.execute("SELECT model_version FROM sessions WHERE id=?", (sid,)).fetchone()[0].rsplit(":", 1)[1]


class OlderZstd(unittest.TestCase):
    """Sessions an AgentCake before 0.6.5 stored with zstd (tests/zstd_frames.py)."""

    def setUp(self):
        self.con = fresh_db(self.addCleanup)
        self.addCleanup(self.con.close)

    def chunks(self, sid):
        return set(self.con.execute("SELECT codec, archived FROM chunks WHERE session_id=?", (sid,)))

    @needs_lzma
    def test_without_zstd_the_night_passes_over_them_and_recompresses_the_rest(self):
        with writing_zstd():
            record(self.con, "zstd", OLD - DAY)  # the oldest: first in the night's order
        record(self.con, "lzma", OLD)
        with without_zstd():
            self.assertEqual(recompress.due_sessions(self.con, BASE), ["lzma"])
            self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(self.chunks("zstd"), {("zstd", 0)}, "left as it was")
        self.assertEqual(self.chunks("lzma"), {("lzma", 1)})

    @needs_lzma
    def test_with_zstd_the_night_rewrites_them_and_their_stylesheets_with_lzma_archived_or_not(self):
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        with writing_zstd():
            record(self.con, "archived", OLD)
            self.assertEqual(recompress.run(BASE), 1)  # the older AgentCake's archive: zstd
            record(self.con, "recent", BASE - DAY)  # not old enough to be archived
        self.assertEqual(self.chunks("archived"), {("zstd", 1)})
        before = {sid: everything(self.con, sid) for sid in ("archived", "recent")}
        self.assertEqual(recompress.run(BASE), 2)
        rows = set(self.con.execute("SELECT session_id, stream, codec, level, archived FROM chunks"))
        self.assertEqual(rows, {(sid, stream, "lzma", 6, 1) for sid in before for stream in ("raw", "rrweb")})
        self.assertEqual(self.con.execute("SELECT DISTINCT codec FROM styles").fetchall(), [("lzma",)])
        for sid, events in before.items():
            self.assertEqual(everything(self.con, sid), events, sid)
        self.assertEqual(recompress.run(BASE), 0, "nothing left in zstd")

    def test_a_judgement_that_failed_is_tried_again_once_its_session_is_rewritten(self):
        """A judge on a Python without compression.zstd failed on these sessions (judging.py), and the night on a
        Python with it rewrote one: any judge may try that one again; the other's data is as it was."""
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        with writing_zstd():
            record(self.con, "zstd", OLD)
        record(self.con, "lzma", OLD)
        for sid in ("zstd", "lzma"):
            self.con.execute("INSERT INTO sessions(id, start_ms, end_ms, model_version) VALUES(?, ?, ?, ?)",
                             (sid, OLD, OLD + 60_000, f"{judging.FAILED}{OLD + 60_000}:{judging.judge_here()}"))
        self.con.commit()
        self.assertEqual(recompress.run(BASE), 2)
        failed_here = {sid: here for sid, here in self.con.execute(
            f"SELECT id, model_version IS {judging.FAILED_HERE} FROM sessions", (judging.judge_here(),))}
        self.assertEqual(failed_here, {"zstd": 0, "lzma": 1})
        self.assertEqual(self.con.execute("SELECT model_version FROM sessions WHERE id='zstd'").fetchone(),
                         (f"{judging.FAILED}{OLD + 60_000}:",), "still not freed for space before it is judged")

    @needs_lzma
    def test_with_zstd_a_stylesheet_that_cannot_be_read_is_left_as_it_was_and_the_night_goes_on(self):
        """The stylesheets are rewritten first, every round: one cut short must not stop the night there."""
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        with writing_zstd():
            record(self.con, "zstd", OLD)
        self.con.execute("INSERT INTO styles(hash, body, codec, raw_bytes, created_ms) VALUES('cut', ?, 'zstd', ?, ?)",
                         (frame(CSS.encode())[:-1], len(CSS), OLD))
        self.con.commit()
        with contextlib.redirect_stderr(io.StringIO()) as log:
            self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(set(self.con.execute("SELECT hash = 'cut', codec FROM styles")), {(1, "zstd"), (0, "lzma")})
        self.assertEqual(self.chunks("zstd"), {("lzma", 1)})
        self.assertIn("CorruptPayload", log.getvalue(), "in cake.log")


    @needs_lzma
    def test_with_zstd_a_stylesheet_that_cannot_be_written_undoes_none_and_stops_nothing(self):
        """The stylesheets are rewritten one at a time, each in a transaction of its own under store.LOCK, so that a
        visit's upload waits for one at most and they are not all in memory at once: the second failing to be written
        (the disk full, say) keeps the first one's rewrite, and the third and the sessions are still done."""
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        with writing_zstd():
            record(self.con, "zstd", OLD)
        for n in range(2):
            kept_zstd(self.con, f".banner{n}{{color:#{n}{n}{n}}}" * 40)
        self.con.commit()
        real, calls = styles._compressed, []

        def full_the_second_time(data, cfg):
            calls.append(len(data))
            if len(calls) == 2:
                raise OSError("No space left on device")
            return real(data, cfg)

        with mock.patch.object(styles, "_compressed", full_the_second_time), \
                contextlib.redirect_stderr(io.StringIO()) as log:
            self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(sorted(codec for (codec,) in self.con.execute("SELECT codec FROM styles")),
                         ["lzma", "lzma", "zstd"])
        self.assertEqual(self.chunks("zstd"), {("lzma", 1)})
        self.assertIn("No space left on device", log.getvalue(), "in cake.log")

    @needs_lzma
    def test_with_zstd_a_stylesheet_whose_text_lost_its_hash_is_left_for_a_visit_to_send_again(self):
        """A zstd frame an AgentCake before 0.6.5 wrote keeps no checksum: with a byte changed it may still
        decompress. Rewritten, the wrong text would stay under the stylesheet's hash for good, as lzma, which a visit
        sending the stylesheet again leaves as it is. It stays in zstd (its error in cake.log), and the next visit
        that sends it puts the right text back."""
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        changed = bytearray(frame(CSS.encode()))
        changed[-1] ^= 1  # the last byte of the stylesheet, stored as it is in the frame's raw block
        digest = kept_zstd(self.con, CSS, bytes(changed))
        self.con.commit()
        with contextlib.redirect_stderr(io.StringIO()) as log:
            recompress.run(BASE)
        self.assertEqual(self.con.execute("SELECT codec FROM styles WHERE hash=?", (digest,)).fetchone(), ("zstd",))
        self.assertIn(digest, log.getvalue(), "in cake.log")
        record(self.con, "again", BASE - DAY)  # a visit that sends the stylesheet again
        body, codec = self.con.execute("SELECT body, codec FROM styles WHERE hash=?", (digest,)).fetchone()
        self.assertEqual((b"".join(codecs.iter_decompress(codec, body, SETTINGS["read_block_bytes"])).decode(), codec),
                         (CSS, "lzma"))

    @needs_lzma
    def test_a_judgement_that_failed_on_a_zstd_stylesheet_is_tried_again_once_it_is_rewritten(self):
        """An AgentCake before 0.6.5 on Python 3.11-3.13 kept chunks that refer to a stylesheet one on Python 3.14 had
        kept with zstd. A judge without compression.zstd failed on such a session, whose own chunks were never zstd:
        once the night has rewritten the stylesheet, any judge may try it again."""
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        record(self.con, "own", BASE - DAY)  # not due for the archive
        self.con.execute("UPDATE styles SET body=?, codec='zstd'", (frame(CSS.encode()),))  # as the older one kept it
        failed(self.con, "own", BASE - DAY + 60_000)
        self.con.commit()
        self.assertEqual(recompress.run(BASE), 0)
        self.assertEqual(self.con.execute("SELECT codec FROM styles").fetchall(), [("lzma",)])
        self.assertEqual(judge_named(self.con, "own"), "")

    def test_without_zstd_a_visit_that_sends_a_zstd_stylesheet_again_lets_the_sessions_that_use_it_be_judged_again(
            self):
        """On Python 3.11-3.13 a visit that sends such a stylesheet again keeps it again, with lzma (styles._keep): the
        sessions that refer to it can be read now, and any judge may try again those it failed on."""
        record(self.con, "own", BASE - DAY)
        self.con.execute("UPDATE styles SET body=?, codec='zstd'", (frame(CSS.encode()),))
        failed(self.con, "own", BASE - DAY + 60_000)
        self.con.commit()
        with without_zstd():
            record(self.con, "again", BASE)
        self.assertEqual(self.con.execute("SELECT codec FROM styles").fetchall(), [(codecs.writer_codec(),)])
        self.assertEqual(judge_named(self.con, "own"), "")

    def test_a_tab_that_went_on_in_a_new_session_is_judged_again_once_the_earlier_one_is_rewritten(self):
        """The judge of a tab's later session reads the signals of its earlier session (visit_batches.py): on a Python
        without compression.zstd it failed while the earlier one was zstd, and may try again once that is rewritten."""
        if codecs.ZSTD is None:
            self.skipTest("this Python has no compression.zstd")
        with writing_zstd():
            record(self.con, "earlier", OLD)
        record(self.con, "later", BASE - DAY)
        self.con.executemany("INSERT INTO batches(session_id, pv, seq, recv_ms, n_rrweb, n_raw, n_env) "
                             "VALUES(?, 'pv1', ?, ?, 0, 0, 0)", [("earlier", 0, OLD), ("later", 1, BASE - DAY)])
        failed(self.con, "later", BASE - DAY + 60_000)
        self.con.commit()
        self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(judge_named(self.con, "later"), "")


class JudgeAgain(unittest.TestCase):
    """judging.judge_again() and judge_again_styles(): the night calls them for every session it converts and every
    stylesheet it rewrites, and a visit's upload for every stylesheet it keeps again, while store.LOCK is held."""

    def setUp(self):
        self.con = fresh_db(self.addCleanup)
        self.addCleanup(self.con.close)

    def test_they_look_through_the_sessions_whose_judgement_failed_alone(self):
        """Not every session's row: the sessions table grows for good by default (retention keeps everything)."""
        statements = []
        self.con.set_trace_callback(statements.append)
        try:
            judging.judge_again(self.con, "s1")
            judging.judge_again_styles(self.con, [css_hash(CSS)])
        finally:
            self.con.set_trace_callback(None)
        updates = [statement for statement in statements if statement.startswith("UPDATE sessions")]
        self.assertEqual(len(updates), 2, statements)
        for statement in updates:
            plan = " ".join(row[-1] for row in self.con.execute("EXPLAIN QUERY PLAN " + statement))
            self.assertIn("USING INDEX sessions_failed", plan, statement)

    def test_a_session_let_go_already_is_not_written_again(self):
        failed(self.con, "s1", OLD + 60_000)
        judging.judge_again(self.con, "s1")
        self.con.commit()
        self.assertEqual(judge_named(self.con, "s1"), "")
        written = self.con.total_changes
        judging.judge_again(self.con, "s1")
        self.assertEqual(self.con.total_changes, written)

    def test_a_session_whose_own_chunks_this_python_cannot_read_is_left_as_it_failed(self):
        """On a Python without compression.zstd a visit sends a stylesheet again: of the sessions that use it, one whose
        own chunks are zstd would only fail again, its traceback in cake.log, taking a turn from those that can be
        judged."""
        with writing_zstd():
            record(self.con, "zstd", BASE - DAY)
        record(self.con, "readable", BASE - DAY)
        for sid in ("zstd", "readable"):
            failed(self.con, sid, BASE - DAY + 60_000)
        self.con.commit()
        with without_zstd():
            judging.judge_again_styles(self.con, [css_hash(CSS)])
        self.assertEqual({sid: judge_named(self.con, sid) for sid in ("zstd", "readable")},
                         {"zstd": judging.judge_here(), "readable": ""})


if __name__ == "__main__":
    unittest.main()
