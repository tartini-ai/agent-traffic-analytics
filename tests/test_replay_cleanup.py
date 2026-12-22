"""The stored replays rewritten without what an AgentCake before 0.6.9 should not have recorded, once each:
agentcake/replay_cleanup.py (what is masked in an event: test_replay_mask.py).

    python3 -I -m unittest discover -s tests -p test_replay_cleanup.py -v      (from the AgentCake folder)

The visits hold what 0.6.8's cake.js recorded (tests/fixtures/replay_0_6_8), or events made by hand. A replay that was
cleaned plays the same events, at the same times, in the same order, and its visit is judged the same. Whatever stops
the cleanup (the power, a full disk, a damaged file, the visit going on) leaves each replay as it was or cleaned,
never in part, and the next round goes on from there.
"""
import contextlib
import errno
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TESTS)
sys.path[:0] = [ROOT, TESTS]
import cake_home  # noqa: E402
import synthetic_sessions  # noqa: E402
from agentcake import (codecs, config, doctor, judging, maintenance, recompress, replay_chunks,  # noqa: E402
                       replay_cleanup, replay_mask, store, streams, styles)
from agentcake.storage_config import SETTINGS, ms_from_days  # noqa: E402
from test_judging import SID, JudgingCase, visit_batch  # noqa: E402
from test_maintenance import Probes  # noqa: E402
from test_replay_mask import (BOX, PRIVATE, PUBLIC, add, element, masked, mutation, recorded,  # noqa: E402
                              snapshot, word)
from zstd_frames import needs_lzma  # noqa: E402

T0 = synthetic_sessions.T0
DAY = ms_from_days(1)
NOW = T0 + DAY  # every visit here went quiet long before
LOOK_AGAIN = SETTINGS["mask_look_again_ms"]
WINDOW = SETTINGS["chunk_ms"]
TOKEN = "token-of-a-hidden-field"
POWER_CUT = 9  # the exit status of CUT at its moment
CUT = """
import os, sys
sys.path.insert(0, sys.argv[1])
from agentcake import replay_chunks, replay_cleanup
moment, write, save = sys.argv[2], replay_chunks.append_chunk, replay_cleanup._save
def append(blob, *args):
    out = write(blob[:len(blob) // 2] if moment == "half written" else blob, *args)
    if moment != "pointed to":
        os._exit(9)
    return out
def saved(con, state, *rest):
    if state["masked"]:
        os._exit(9)
    return save(con, state, *rest)
replay_chunks.append_chunk, replay_cleanup._save = append, saved
replay_cleanup.Cleanup().step(int(sys.argv[3]))
"""


def page(at):
    """0.6.8's recording of the page of private words, moved to begin at `at`."""
    events = recorded()["page"]
    return [dict(event, timestamp=event["timestamp"] - events[0]["timestamp"] + at) for event in events]


def form(at, value=TOKEN, *more):
    """A snapshot of a page with a hidden field."""
    return dict(snapshot(element(2, "input", {"type": "hidden", "value": value}), *more), timestamp=at)


class Store(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        config.save_user(disk_min_free_mb=0)
        self.con = store.db()
        self.addCleanup(self.con.close)

    def visit(self, sid, events, view="pv", sealed=True):
        """Events of one page view, uploaded at their end; sealed then, or still in a window."""
        end = events[-1]["timestamp"]
        streams.append(self.con, sid, "rrweb", [(event["timestamp"], event, view) for event in events], end)
        if sealed:
            streams.seal(self.con, end, force=True)
        self.con.execute("INSERT INTO sessions(id, start_ms, end_ms) VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET "
                         "end_ms=excluded.end_ms", (sid, events[0]["timestamp"], end))
        self.con.commit()

    def played(self, sid):
        return [(ts, view, json.loads(text))
                for ts, _, text, view in streams.read_events(self.con, sid, ["rrweb"], with_page=True)]

    def chunks(self, sid):
        return self.con.execute("SELECT id, t_start, t_end, n_events, created_ms, archived, file, byte_offset, "
                                "byte_length FROM chunks WHERE session_id=? ORDER BY id", (sid,)).fetchall()

    def state(self):
        failed = self.con.execute("SELECT session_id FROM replays_read WHERE failed").fetchall()
        return {**store.setting(self.con, replay_cleanup.KEY), "failed": [sid for (sid,) in failed]}

    def assert_cleaned(self, *sids, word=TOKEN):
        for sid in sids:
            self.assertNotIn(word, json.dumps(self.played(sid)), sid)

    def assert_untouched(self, sid, word=TOKEN):
        self.assertIn(word, json.dumps(self.played(sid)), sid)


class Cleaned(Store):
    def test_the_events_stay_and_the_private_words_go(self):
        self.visit("private", page(T0))
        self.visit("public", masked(recorded()["public frame"])[0])
        before, rows = {sid: self.played(sid) for sid in ("private", "public")}, self.chunks("private")
        others = self.chunks("public")
        state = replay_cleanup.Cleanup().step(T0 + 200 * DAY)
        self.assertEqual((2, 1, []), (state["sessions"], state["masked"], state["failed"]))
        self.assertGreater(state["places"], len(PRIVATE))
        after = json.dumps(self.played("private"))
        self.assertEqual([], [each for each in PRIVATE if each in after])
        self.assertEqual([], [each for each in PUBLIC if each not in after])
        self.assertEqual([(ts, view, event["type"], event["timestamp"]) for ts, view, event in before["private"]],
                         [(ts, view, event["type"], event["timestamp"]) for ts, view, event in self.played("private")])
        self.assertEqual([row[:6] for row in rows], [row[:6] for row in self.chunks("private")])
        self.assertEqual((before["public"], others), (self.played("public"), self.chunks("public")), "nothing to mask")

    def test_a_maintenance_round_does_it_and_the_next_zeroes_the_old_bytes(self):
        self.visit("public", [dict(snapshot(word(2, os.urandom(50_000).hex())), timestamp=T0)])  # it keeps the file
        self.visit("s", [form(T0)])
        (file, offset, length), = [row[6:] for row in self.chunks("s")]
        upkeep = maintenance.Upkeep(probes=Probes(ac=False))
        with mock.patch("agentcake.judging.tick"):
            upkeep.tick(NOW)
            self.assert_cleaned("s")
            upkeep.tick(NOW + SETTINGS["maintenance_tick_ms"])
        with open(os.path.join(replay_chunks.replay_dir(), file), "rb") as f:
            f.seek(offset)
            self.assertEqual(bytes(length), f.read(length))

    def test_a_stylesheet_taken_out_of_the_event_stays(self):
        css = "main{color:#123}" * 60
        self.visit("s", [form(T0, TOKEN, element(3, "style", {"_cssText": css}))])
        before = self.played("s")[0][2]["data"]["node"]["childNodes"][1]
        replay_cleanup.Cleanup().step(NOW)
        self.assert_cleaned("s")
        self.assertEqual(0, styles.gc_styles(self.con))
        self.assertEqual(before, self.played("s")[0][2]["data"]["node"]["childNodes"][1])
        self.assertEqual(css, before["attributes"]["_cssText"])

    def test_a_visit_the_collector_cut_is_read_with_what_came_before_it(self):
        """The page took no new snapshot: which element is private, only the tab's earlier session says."""
        self.visit("first", [dict(snapshot(element(2, "my-card", dict(BOX)), element(3, "p")), timestamp=T0)])
        texts = [add(2, element(5, "p", {}, [word(6, "private text")], isShadow=True)), add(3, word(4, "public text"))]
        self.visit("second", [dict(mutation(adds=texts), timestamp=T0 + WINDOW)])
        for n, sid in enumerate(("first", "second")):
            self.con.execute("INSERT INTO session_web(session_id, tab_id, active_from) VALUES(?, 'tab', ?)", (sid, n))
            self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, n_rrweb, n_raw, n_env) "
                             "VALUES(?, 'pv', ?, ?, 1, 0, 0)", (sid, n, T0))
        self.con.commit()
        replay_cleanup.Cleanup().step(NOW)
        self.assert_cleaned("second", word="private text")
        self.assert_untouched("second", word="public text")

    def test_chunks_that_overlap_keep_their_events_apart_and_few_are_built_at_a_time(self):
        for n in range(30):
            self.visit("s", [form(T0 + n * WINDOW + ms, f"{TOKEN}-{ms}") for ms in (0, 5, 5, 9)])
        self.visit("s", [form(T0 + 3 * WINDOW + ms, f"{TOKEN}-late") for ms in (4, 5, 6)])  # a late batch of its tab
        before, built, most = self.played("s"), [0], [0]

        class Counted(replay_chunks.Builder):
            def __init__(self, *args):
                super().__init__(*args)
                built[0] += 1
                most[0] = max(most[0], built[0])

            def finish(self, meta):
                built[0] -= 1
                return super().finish(meta)

        with mock.patch.object(replay_chunks, "Builder", Counted):
            replay_cleanup.Cleanup().step(NOW)
        self.assertEqual((0, 2), (built[0], most[0]), "the two chunks that overlap, and one at a time else")
        self.assert_cleaned("s")

        def lengths(events):
            return [(ts, view, len(event["data"]["node"]["childNodes"][0]["attributes"]["value"]))
                    for ts, view, event in events]

        self.assertEqual(lengths(before), lengths(self.played("s")))

    def test_cake_0_3_4s_rows_are_left_alone(self):
        """session_replay.py tells by its text which of their events a chunk holds too."""
        self.visit("s", [form(T0)])
        self.con.execute("INSERT INTO events(session_id, ts, body) VALUES('s', ?, ?)", (T0, json.dumps(form(T0))))
        self.con.commit()
        state = replay_cleanup.Cleanup().step(NOW)
        self.assert_untouched("s")
        self.assertEqual((1, 0, []), (state["sessions"], state["masked"], state["failed"]))


class Judged(JudgingCase):
    def test_a_visit_is_judged_the_same(self):
        rrweb = sorted(synthetic_sessions.agent_rrweb(T0) + page(T0 + 10), key=lambda event: event["timestamp"])
        for seq, records in enumerate((synthetic_sessions.agent_raw(T0), [])):
            self.post(dict(visit_batch(seq, T0, records), e=rrweb if seq else []), T0 + 60_000)
        streams.seal(self.con, T0 + DAY)
        self.con.commit()
        rows = []
        for cleaned in (False, True):
            if cleaned:
                self.assertEqual(1, replay_cleanup.Cleanup().step(NOW)["masked"])
            judging.rejudge(self.con, SID, NOW)
            self.con.commit()
            cursor = self.con.execute("SELECT * FROM sessions WHERE id=?", (SID,))
            rows.append(dict(zip([column[0] for column in cursor.description], cursor.fetchone())))
        self.assertEqual("agent", rows[0]["verdict_class"])
        self.assertEqual(*rows)


class WhenEachIsRead(Store):
    def test_once_and_again_only_when_it_got_more(self):
        self.visit("s", [form(T0)])
        cleanup = replay_cleanup.Cleanup()
        cleanup.step(NOW)
        with mock.patch.object(replay_mask, "Masker", side_effect=AssertionError("read again")):
            cleanup.step(NOW + LOOK_AGAIN)
            replay_cleanup.Cleanup().step(NOW + LOOK_AGAIN)
        self.visit("s", [form(NOW)])  # a page that still runs the old cake.js
        self.assertEqual(1, cleanup.step(NOW + 2 * LOOK_AGAIN)["places"], "it is still going on")
        self.assertEqual(2, cleanup.step(NOW + SETTINGS["mask_quiet_ms"] + 2 * LOOK_AGAIN)["places"])
        self.assert_cleaned("s")

    def test_the_one_that_ended_first_first_until_the_rounds_time_is_up(self):
        self.visit("later", [form(T0 + 5)])
        self.visit("first", [form(T0)])
        cleanup = replay_cleanup.Cleanup()
        self.assertEqual(1, cleanup.step(NOW, deadline=0)["masked"])
        self.assert_cleaned("first")
        self.assert_untouched("later")
        self.assertEqual(2, cleanup.step(NOW, deadline=0)["masked"])
        self.assert_cleaned("later")

    def test_never_where_no_older_version_recorded(self):
        self.assertEqual(NOW, replay_cleanup.Cleanup().step(NOW)["ended_ms"])
        self.visit("s", [form(T0)])
        with mock.patch.object(replay_mask, "Masker", side_effect=AssertionError("read")):
            replay_cleanup.Cleanup().step(NOW + LOOK_AGAIN)
        self.assertIsNone(replay_cleanup.words())

    def test_until_no_page_is_left_that_was_open_before_the_upgrade(self):
        self.visit("s", [form(T0)])
        cleanup, last = replay_cleanup.Cleanup(), NOW + ms_from_days(SETTINGS["mask_days"])
        self.assertIsNone(cleanup.step(NOW)["ended_ms"])
        self.assertEqual(last, cleanup.step(last)["ended_ms"])
        self.visit("s", [form(last)])
        self.assertEqual(1, cleanup.step(last + DAY)["places"])

    def test_not_before_its_last_window_is_in_a_file(self):
        """Sealing goes on with the next window when it fails on one (streams.seal); the first here has nothing to
        mask, so that nothing but the open one tells that the replay isn't done."""
        self.visit("s", [dict(snapshot(word(2, "public")), timestamp=T0)])
        self.visit("s", [form(T0 + WINDOW)], sealed=False)
        cleanup = replay_cleanup.Cleanup()
        self.assertEqual((0, ["s"]), (cleanup.step(NOW)["masked"], self.state()["failed"]))
        streams.seal(self.con, NOW)
        self.con.commit()
        self.assertEqual((1, []), (cleanup.step(NOW + LOOK_AGAIN)["masked"], self.state()["failed"]))
        self.assert_cleaned("s")

    @needs_lzma
    def test_a_python_that_lacks_the_codec_leaves_it_to_one_that_has_it(self):
        self.visit("s", [form(T0)])
        with mock.patch.object(codecs, "LZMA", None):
            self.visit("zlib", [form(T0 + 1)])  # later: the cleanup is past the other one then
            state = replay_cleanup.Cleanup().step(NOW)
            self.assertEqual((1, 1, []), (state["sessions"], state["masked"], state["failed"]))
        self.assert_untouched("s")
        self.assert_cleaned("zlib")
        replay_cleanup.Cleanup().step(NOW)
        self.assert_cleaned("s")


class Stopped(Store):
    def setUp(self):
        super().setUp()
        for n, sid in enumerate(("a", "b")):
            self.visit(sid, [form(T0 + n), dict(mutation(), timestamp=T0 + n + 1)])

    def assert_as_before(self, before, sid="a"):
        self.assertEqual(before, (self.chunks(sid), self.played(sid)))

    def test_by_the_power_at_any_moment(self):
        for moment in ("half written", "written", "pointed to"):
            with self.subTest(moment=moment):
                before = self.chunks("a"), self.played("a")
                cut = subprocess.run([sys.executable, "-I", "-c", CUT, ROOT, moment, str(NOW)], check=False,
                                     capture_output=True, text=True, encoding="utf-8", timeout=120)
                self.assertEqual(POWER_CUT, cut.returncode, cut.stderr)
                self.assert_as_before(before)
                self.assertEqual(0, self.state()["masked"])
        self.assertEqual((2, []), (replay_cleanup.Cleanup().step(NOW)["masked"], self.state()["failed"]))
        self.assert_cleaned("a", "b")

    def test_by_a_full_disk(self):
        before, cleanup = (self.chunks("a"), self.played("a")), replay_cleanup.Cleanup()
        full = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch("agentcake.replay_chunks.os.fsync", side_effect=full), self.assertRaises(OSError):
            cleanup.step(NOW)
        self.assert_as_before(before)
        self.assertEqual((0, []), (self.state()["masked"], self.state()["failed"]))
        self.assertEqual(2, cleanup.step(NOW)["masked"])
        self.assert_cleaned("a", "b")

    def test_by_a_disk_that_holds_other_bytes_than_were_written(self):
        before, write = (self.chunks("a"), self.played("a")), replay_chunks.append_chunk
        with mock.patch.object(replay_chunks, "append_chunk", lambda blob, *args: write(bytes(len(blob)), *args)), \
                self.assertRaises(replay_chunks.ChunkError):
            replay_cleanup.Cleanup().step(NOW)
        self.assert_as_before(before)

    def test_before_the_disk_is_full(self):
        config.save_user(disk_min_free_mb=10**9)
        self.assertEqual(0, replay_cleanup.Cleanup().step(NOW)["sessions"])
        self.assert_untouched("a")

    def test_the_rest_of_the_maintenance_round_goes_on(self):
        log = io.StringIO()
        with mock.patch.object(replay_cleanup.Cleanup, "step", side_effect=OSError("a read-only folder")), \
                mock.patch("agentcake.judging.tick") as judged, contextlib.redirect_stderr(log):
            maintenance.Upkeep(probes=Probes(ac=False)).tick(NOW)
        judged.assert_called_once_with(NOW)
        self.assertIn("a read-only folder", log.getvalue())

    def test_by_a_damaged_chunk_of_one_replay_which_stays_and_is_tried_again_at_the_next_start(self):
        (file, offset, length), = [row[6:] for row in self.chunks("a")]
        path = os.path.join(replay_chunks.replay_dir(), file)
        with open(path, "r+b") as f:
            f.seek(offset + length // 2)
            sound = f.read(8)
            f.seek(offset + length // 2)
            f.write(bytes(8))
        log, rows = io.StringIO(), self.chunks("a")
        with contextlib.redirect_stderr(log):
            for start in range(2):
                state = replay_cleanup.Cleanup().step(NOW + start * LOOK_AGAIN)
                self.assertEqual((2, 1, ["a"]), (state["sessions"], state["masked"], state["failed"]))
        self.assertEqual(1, log.getvalue().count("session a"), log.getvalue())
        self.assertEqual(rows, self.chunks("a"))
        self.assert_cleaned("b")
        with open(path, "r+b") as f:
            f.seek(offset + length // 2)
            f.write(sound)
        self.assertEqual((2, []), (replay_cleanup.Cleanup().step(NOW)["masked"], self.state()["failed"]))
        self.assert_cleaned("a")

    def test_a_chunk_whose_file_is_gone_holds_back_none_of_the_others(self):
        self.visit("a", [form(T0 + DAY)])  # in the file of another hour
        os.remove(os.path.join(replay_chunks.replay_dir(), self.chunks("a")[0][6]))
        state = replay_cleanup.Cleanup().step(NOW + DAY)
        self.assertEqual([], state["failed"])
        self.assertNotIn(TOKEN, "".join(text for *_, text in streams.read_events(self.con, "a", skip_missing=True)))

    def test_by_a_night_that_rewrites_the_replay_meanwhile(self):
        in_turn, cleanup = store.in_turn, replay_cleanup.Cleanup()

        def night_first(work):
            recompress.recompress_session(self.con, "a", NOW)
            return in_turn(work)

        with mock.patch.object(store, "in_turn", night_first):
            state = cleanup.step(NOW, deadline=0)
        self.assertEqual((0, ["a"]), (state["masked"], state["failed"]))
        self.assert_untouched("a")
        self.assertEqual((2, []), (cleanup.step(NOW)["masked"], self.state()["failed"]))
        self.assert_cleaned("a", "b")
        kept = self.con.execute("SELECT codec, level, archived FROM chunks WHERE session_id='a'").fetchall()
        codec = codecs.writer_codec()
        self.assertEqual([(codec, SETTINGS["levels"][codec]["masked"], 1)], kept, "archived as before")


class Doctor(Store):
    def test_says_how_far_it_got(self):
        self.assertEqual("", doctor.masked_words())
        for n, sid in enumerate(("a", "b", "c")):
            self.visit(sid, [form(T0 + n)])
        self.con.execute("UPDATE chunks SET byte_length=byte_length-1 WHERE session_id='a'")
        self.con.commit()
        cleanup = replay_cleanup.Cleanup()
        with contextlib.redirect_stderr(io.StringIO()):
            cleanup.step(NOW, deadline=0)
            cleanup.step(NOW, deadline=0)
        self.assertEqual(". Replays checked for text that earlier versions should not have recorded: 2. Changed: 1 "
                         "(private text masked and page source removed, in 1 places). Still to check: 1. "
                         "Couldn't be read, so not masked: 1.", doctor.masked_words())
        self.assertIn(doctor.masked_words(), doctor.replay_storage()[2])
        cleanup.step(NOW)
        self.assertNotIn("Still to check", doctor.masked_words())


if __name__ == "__main__":
    unittest.main()
