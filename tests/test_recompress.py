"""Night work on replay chunks: agentcake/recompress.py.

    python3 -I -m unittest discover -s tests -p test_recompress.py -v      (from the cake folder)

A session whose chunks are older than recompress_after_days becomes one chunk per stream at the archive level and reads
back exactly as before; younger and still-open sessions are left alone. A session the night cannot read or rewrite is
left as it was, and the night goes on with the others: it passes over that one until the next night, so that sessions
it fails on never keep the others waiting. A session that gets a window open while it is planned waits for the next
night. reclaim() deletes files nothing points into, moves the live chunks out of mostly-dead files (a chunk its file
does not hold whole stays, with its file), and drops stylesheets no chunk uses. On Windows a file another process has
open is left for the next round. The data an AgentCake before 0.6.5 kept with zstd: test_recompress_zstd.py; a full
disk, where cake.log cannot take a line either: test_recompress_full_disk.py.
"""
import contextlib
import io
import json
import os
import sys
import unittest
from datetime import datetime
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
import agentcake.files  # noqa: E402  (by its full name: Reclaim has a files() of its own)
from agentcake import codecs, delete, maintenance, recompress, replay_chunks, store, streams  # noqa: E402
from agentcake.storage_config import EPOCH, ONE_MS, SETTINGS, ms_from_days  # noqa: E402
from windows_fixtures import in_use  # noqa: E402
from zstd_frames import needs_lzma  # noqa: E402

BASE = 1794517500000  # 2026-11-12 21:05 UTC
DAY = ms_from_days(1)
OLD = BASE - 15 * DAY
CSS = ".hero{background:linear-gradient(#fff,#eee)}" * 40


def fresh_db(add_cleanup):
    """A new database in a scratch CAKE_HOME, until add_cleanup's cleanups run (cake_home.scratch)."""
    cake_home.scratch(add_cleanup)
    return store.db()


def snapshot(ts, n):
    node = {"type": 0, "childNodes": [{"type": 2, "tagName": "style", "attributes": {"_cssText": CSS},
                                       "childNodes": []}, {"type": 3, "textContent": f"page {n}", "id": 3}]}
    return json.dumps({"type": 2, "data": {"node": node}, "timestamp": ts})


def record(con, sid, at, seconds=60):
    """A visit of `seconds` recorded at `at`: a snapshot every 20 s, mouse moves, raw input; sealed at the end."""
    rr = [(at + ms, snapshot(at + ms, ms) if ms % 20_000 == 0 else json.dumps(
        {"type": 3, "data": {"source": 1, "positions": [{"x": ms % 977, "y": ms % 613}]}, "timestamp": at + ms}))
        for ms in range(0, seconds * 1000, 100)]
    raw = [(at + ms, {"t": at + ms + 0.5, "ty": "mousemove", "x": ms % 977, "y": ms % 613, "tr": True})
           for ms in range(0, seconds * 1000, 50)]
    streams.append(con, sid, "rrweb", rr, at)
    streams.append(con, sid, "raw", raw, at)
    streams.seal(con, at + seconds * 1000, force=True)
    con.commit()


def everything(con, sid):
    return list(streams.read_events(con, sid))


def listable(folder):
    """A folder's mode back to one that lists it, if reclaim has not deleted it since."""
    if os.path.isdir(folder):
        os.chmod(folder, 0o755)


def night_ms():
    """Epoch ms of 2026-11-12 at half past the night's first hour, local time (maintenance.is_night)."""
    return (datetime(2026, 11, 12, SETTINGS["recompress_night_hours"][0], 30).astimezone() - EPOCH) // ONE_MS


class Idle:
    """maintenance.Upkeep's probes: on mains power, and nothing else running."""

    def on_ac_power(self):
        return True

    def load_per_cpu(self):
        return 0.0


class Recompress(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db(self.addCleanup)
        self.addCleanup(self.con.close)

    def test_old_sessions_become_one_archive_chunk_per_stream_and_read_the_same(self):
        record(self.con, "old", OLD)
        record(self.con, "young", BASE - DAY)
        before = {sid: everything(self.con, sid) for sid in ("old", "young")}
        young_chunks = self.con.execute("SELECT id FROM chunks WHERE session_id='young' ORDER BY id").fetchall()
        old_bytes = streams.replay_bytes(self.con, "old")
        self.assertEqual(recompress.run(BASE), 1)
        rows = self.con.execute("SELECT stream, level, archived, n_events FROM chunks WHERE session_id='old' ORDER BY stream").fetchall()
        codec = codecs.writer_codec()
        archive = SETTINGS["levels"][codec]["archive"]
        self.assertEqual(rows, [("raw", archive, 1, 1200), ("rrweb", archive, 1, 600)])
        self.assertLess(streams.replay_bytes(self.con, "old"), old_bytes)
        self.assertEqual(self.con.execute("SELECT id FROM chunks WHERE session_id='young' ORDER BY id").fetchall(), young_chunks)
        for sid, events in before.items():
            self.assertEqual(everything(self.con, sid), events, sid)
        self.assertEqual(recompress.run(BASE), 0, "nothing left to do")

    def test_page_views_survive_the_archive(self):
        events = [(OLD + ms, json.dumps({"type": 3, "timestamp": OLD + ms}), f"pv{ms // 20_000}")
                  for ms in range(0, 60_000, 500)]
        streams.append(self.con, "old", "rrweb", events, OLD)
        streams.seal(self.con, OLD + 60_000, force=True)
        self.con.commit()
        self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(list(streams.read_events(self.con, "old", with_page=True)),
                         [(ts, "rrweb", text, page) for ts, text, page in events])

    def test_a_session_still_being_recorded_waits(self):
        record(self.con, "old", OLD)
        streams.append(self.con, "old", "raw", [(BASE, {"t": BASE, "ty": "click"})], BASE)
        self.con.commit()
        self.assertEqual(recompress.run(BASE), 0)

    @needs_lzma
    def test_the_archive_is_lzma_at_its_archive_level(self):
        record(self.con, "old", OLD)
        before = everything(self.con, "old")
        recompress.run(BASE)
        levels = {r for r in self.con.execute("SELECT codec, level FROM chunks WHERE session_id='old'")}
        self.assertEqual(levels, {("lzma", 6)})
        self.assertEqual(everything(self.con, "old"), before)

    def test_without_lzma_the_archive_is_zlib_at_its_archive_level(self):
        with mock.patch.object(codecs, "LZMA", None):
            record(self.con, "old", OLD)
            before = everything(self.con, "old")
            recompress.run(BASE)
            levels = {r for r in self.con.execute("SELECT codec, level FROM chunks WHERE session_id='old'")}
            self.assertEqual(levels, {("zlib", SETTINGS["levels"]["zlib"]["archive"])})
            self.assertEqual(everything(self.con, "old"), before)

    def test_a_session_deleted_and_recorded_again_while_it_is_planned_keeps_only_the_new_events(self):
        """The archive is built without the lock. When the visit is deleted meanwhile and its tab uploads again,
        SQLite can give the new chunks the ids the deleted ones had (it reuses the highest rowid): what was planned
        must not be taken for the new rows, or the deleted events come back and the new ones are lost."""
        record(self.con, "s", OLD)
        real_plan, planned, after = recompress._plan, [], []

        def deleted_and_recorded_again(con, session_id, stream, *args):
            plan = real_plan(con, session_id, stream, *args)
            planned.append(stream)
            if len(planned) == 2:  # both streams planned, the lock not taken yet
                delete.delete_sessions([session_id], now_ms=BASE)
                record(self.con, session_id, OLD + SETTINGS["chunk_ms"])  # one window later: as many chunks, same ids
                after.extend(everything(self.con, session_id))
            return plan

        with mock.patch.object(recompress, "_plan", deleted_and_recorded_again):
            done = recompress.recompress_session(self.con, "s", BASE)
        self.assertEqual(done, 0, "the session changed meanwhile: it is left for the next night")
        self.assertEqual(everything(self.con, "s"), after, "only what was recorded after the deletion")

    def test_a_session_whose_chunk_cannot_be_read_is_left_as_it_was_and_the_others_go_on(self):
        """The oldest session, first in the night's order, has a chunk cut short: the night must not stop there, every
        round of every night, before the sessions after it."""
        record(self.con, "cut", OLD - DAY)
        record(self.con, "old", OLD)
        self.con.execute("UPDATE chunks SET byte_length=byte_length-1 WHERE id=(SELECT MIN(id) FROM chunks "
                         "WHERE session_id='cut')")
        self.con.commit()
        rows = set(self.con.execute("SELECT * FROM chunks WHERE session_id='cut'"))
        with contextlib.redirect_stderr(io.StringIO()) as log:
            self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(set(self.con.execute("SELECT * FROM chunks WHERE session_id='cut'")), rows, "as it was")
        self.assertEqual(set(self.con.execute("SELECT archived FROM chunks WHERE session_id='old'")), {(1,)})
        self.assertIn("ChunkError", log.getvalue(), "in cake.log")

    def test_a_session_that_fails_while_its_rows_are_swapped_keeps_them_though_the_next_one_is_committed(self):
        """The first session fails after its first stream's rows were deleted (the disk is full, say): the night goes
        on and commits the next session, and nothing of the first one's swap may be committed with it."""
        record(self.con, "first", OLD - DAY)
        record(self.con, "second", OLD)
        rows = set(self.con.execute("SELECT * FROM chunks WHERE session_id='first'"))
        before = everything(self.con, "first")
        real, recorded = streams.record_chunk, []

        def fails_the_first_time(con, meta, *args):
            recorded.append(meta["session"])
            if len(recorded) == 1:
                raise OSError("No space left on device")
            return real(con, meta, *args)

        with mock.patch.object(streams, "record_chunk", fails_the_first_time), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(recompress.run(BASE), 1)
        self.assertEqual(recorded, ["first", "second", "second"])
        self.assertEqual(set(self.con.execute("SELECT * FROM chunks WHERE session_id='first'")), rows)
        self.assertEqual(everything(self.con, "first"), before)


    def test_a_session_that_gets_a_window_open_while_it_is_planned_waits_for_the_next_night(self):
        """A late batch of its tab opens a window while the archive is built without the lock. Swapped then, its sealed
        events would be read in another order next to the window's events of the same millisecond: the session is
        left for the next night, when the window is sealed and archived with the rest."""
        record(self.con, "s", OLD)
        rows = set(self.con.execute("SELECT * FROM chunks WHERE session_id='s'"))
        real_plan = recompress._plan

        def window_opened(con, session_id, stream, *args):
            plan = real_plan(con, session_id, stream, *args)
            if stream == "rrweb":  # the last stream planned
                late = OLD + 60_000
                streams.append(self.con, session_id, "rrweb", [(late, json.dumps({"type": 3, "timestamp": late}))],
                               BASE)
                self.con.commit()
            return plan

        with mock.patch.object(recompress, "_plan", window_opened):
            self.assertEqual(recompress.recompress_session(self.con, "s", BASE), 0)
        self.assertEqual(set(self.con.execute("SELECT * FROM chunks WHERE session_id='s'")), rows)

    def test_sessions_the_night_fails_on_are_passed_over_until_the_next_night(self):
        """More sessions fail than one run takes (their chunks cut short, say). Tried first in every run, they would
        keep the night from the sessions after them for good: the night passes over each until the next night."""
        night, cfg = night_ms(), dict(SETTINGS, recompress_sessions_per_run=2)
        for days, sid in ((22, "cut1"), (21, "cut2"), (20, "old")):  # the night's order: oldest first
            record(self.con, sid, night - days * DAY)
        self.con.executemany("UPDATE chunks SET byte_length=byte_length-1 WHERE id=(SELECT MIN(id) FROM chunks "
                             "WHERE session_id=?)", [("cut1",), ("cut2",)])
        self.con.commit()
        upkeep = maintenance.Upkeep(cfg, Idle())
        with contextlib.redirect_stderr(io.StringIO()) as log:
            upkeep.tick(night)
            self.assertEqual(log.getvalue().count("ChunkError:"), 2, "both tried, both in cake.log")
            upkeep.tick(night + cfg["maintenance_recompress_every_ms"])
        self.assertEqual(set(self.con.execute("SELECT archived FROM chunks WHERE session_id='old'")), {(1,)})
        self.assertEqual(log.getvalue().count("ChunkError:"), 2, "passed over in the night's next run")
        with contextlib.redirect_stderr(io.StringIO()) as log:
            upkeep.tick(night + DAY)
        self.assertEqual(log.getvalue().count("ChunkError:"), 2, "tried again the next night")



class Reclaim(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db(self.addCleanup)
        self.addCleanup(self.con.close)
        self.root = replay_chunks.replay_dir()

    def files(self):
        """The chunk files, as replay_chunks.file_for() names them (with / on any system)."""
        return sorted(os.path.relpath(os.path.join(d, f), self.root).replace(os.sep, "/")
                      for d, _, fs in os.walk(self.root) for f in fs)

    def test_files_left_dead_by_recompression_are_deleted(self):
        record(self.con, "old", OLD)
        old_file = replay_chunks.file_for(OLD)
        recompress.run(BASE)
        result = recompress.reclaim(self.con, BASE)
        self.assertEqual(result["deleted"], 1)
        self.assertNotIn(old_file, self.files())
        self.assertEqual(self.files(), [replay_chunks.file_for(BASE)])
        self.assertEqual(len(everything(self.con, "old")), 1800)

    def test_a_mostly_dead_file_is_rewritten_with_only_its_live_chunks(self):
        record(self.con, "keep", OLD, seconds=20)
        record(self.con, "drop", OLD, seconds=120)
        keep = everything(self.con, "keep")
        size = os.path.getsize(os.path.join(self.root, replay_chunks.file_for(OLD)))
        streams.drop_replay(self.con, "drop", SETTINGS["streams"])  # every stream of it: most of the file is dead
        self.con.commit()
        result = recompress.reclaim(self.con, BASE)
        self.assertEqual(result["compacted"], 1)
        self.assertEqual(self.files(), [replay_chunks.file_for(BASE)])
        self.assertLess(os.path.getsize(os.path.join(self.root, replay_chunks.file_for(BASE))), size / 2)
        self.assertEqual(everything(self.con, "keep"), keep)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM styles").fetchone()[0], 1, "keep still uses it")
        streams.drop_replay(self.con, "keep")
        self.con.commit()
        recompress.reclaim(self.con, BASE)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM styles").fetchone()[0], 0)

    def test_the_file_of_the_current_hour_is_left_for_later(self):
        record(self.con, "now", BASE)
        streams.drop_replay(self.con, "now", SETTINGS["streams"])  # every stream of it: the whole file is dead
        self.con.commit()
        self.assertEqual(recompress.reclaim(self.con, BASE)["deleted"], 0)
        self.assertEqual(recompress.reclaim(self.con, BASE + DAY)["deleted"], 1)

    def test_on_windows_a_file_another_process_has_open_is_left_for_the_next_round(self):
        """The replay page reading a chunk file holds it open, and Windows refuses to delete it, or its folder, then.
        reclaim() holds store.LOCK and does not wait: it leaves them, and the next round deletes them."""
        record(self.con, "old", OLD)
        old_file = replay_chunks.file_for(OLD)
        recompress.run(BASE)
        with mock.patch.object(agentcake.files, "WINDOWS", True), mock.patch("os.remove", side_effect=in_use()), \
                mock.patch("os.rmdir", side_effect=in_use()):
            result = recompress.reclaim(self.con, BASE)
        self.assertEqual((result["deleted"], result["freed_bytes"], result["left"]), (0, 0, 1))
        self.assertIn(old_file, self.files())
        result = recompress.reclaim(self.con, BASE)
        self.assertEqual((result["deleted"], result["left"]), (1, 0))
        self.assertEqual(self.files(), [replay_chunks.file_for(BASE)])
        self.assertFalse(os.path.exists(os.path.dirname(os.path.join(self.root, old_file))), "its folder went too")

    def test_a_folder_that_cannot_be_listed_is_left_for_the_next_round(self):
        """A folder reclaim cannot list may hold files with dead bytes: it counts as left (a reclaim stays due) rather
        than as empty, and a deletion's reclaim hands its error over (unlisted), to raise once it has done the rest."""
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self.skipTest("Windows, and root, list a folder whatever its mode")
        record(self.con, "old", OLD)
        folder = os.path.dirname(os.path.join(self.root, replay_chunks.file_for(OLD)))
        recompress.run(BASE)
        os.chmod(folder, 0o300)  # it can be entered and written, not listed
        self.addCleanup(listable, folder)
        self.assertEqual(recompress.reclaim(self.con, BASE)["left"], 1)
        unlisted = []
        self.assertEqual(recompress.reclaim(self.con, BASE, wait=True, unlisted=unlisted)["left"], 1)
        self.assertEqual([type(error) for error in unlisted], [PermissionError])
        listable(folder)
        self.assertEqual(recompress.reclaim(self.con, BASE)["deleted"], 1)

    def test_on_windows_a_compaction_counts_once_the_old_file_is_gone(self):
        record(self.con, "keep", OLD, seconds=20)
        record(self.con, "drop", OLD, seconds=120)
        streams.drop_replay(self.con, "drop", SETTINGS["streams"])
        self.con.commit()
        with mock.patch.object(agentcake.files, "WINDOWS", True), mock.patch("os.remove", side_effect=in_use()):
            result = recompress.reclaim(self.con, BASE)
        self.assertEqual((result["compacted"], result["deleted"], result["freed_bytes"], result["left"]), (0, 0, 0, 1),
                         "the live chunks moved, and both copies are still on the disk")
        size = os.path.getsize(os.path.join(self.root, replay_chunks.file_for(OLD)))
        result = recompress.reclaim(self.con, BASE)
        self.assertEqual((result["compacted"], result["deleted"], result["left"]), (0, 1, 0), "nothing live in it now")
        self.assertEqual(result["freed_bytes"], size, "this round frees the whole file; the round before moved its "
                                                      "live chunks")
        self.assertEqual(self.files(), [replay_chunks.file_for(BASE)])

    @unittest.skipIf(agentcake.files.WINDOWS, "on Windows a refused delete waits for the next round")
    def test_elsewhere_a_refused_delete_is_raised(self):
        record(self.con, "old", OLD)
        recompress.run(BASE)
        with mock.patch("os.remove", side_effect=in_use()):
            with self.assertRaises(PermissionError):
                recompress.reclaim(self.con, BASE)

    def test_uncommitted_drops_are_refused(self):
        record(self.con, "a", OLD)
        streams.drop_replay(self.con, "a")
        with self.assertRaises(RuntimeError):
            recompress.reclaim(self.con, BASE)

    def test_a_chunk_its_file_does_not_hold_whole_stays_with_its_file_and_the_others_are_moved(self):
        """The power failed before the file had all of a chunk cake.db had noted. Once the file is mostly dead, its
        other live chunks are moved and that one stays, the file kept for it: the round must not fail on it every time,
        copying the others again each time, before judging and the night's work (maintenance.py)."""
        record(self.con, "keep", OLD, seconds=20)
        record(self.con, "drop", OLD, seconds=120)
        record(self.con, "cut", OLD, seconds=20)
        rel = replay_chunks.file_for(OLD)
        cut, end = self.con.execute("SELECT id, byte_offset + byte_length FROM chunks WHERE file=? "
                                    "ORDER BY byte_offset DESC LIMIT 1", (rel,)).fetchone()
        os.truncate(os.path.join(self.root, rel), end - 1)  # the file ends one byte inside its last chunk
        keep = everything(self.con, "keep")
        streams.drop_replay(self.con, "drop", SETTINGS["streams"])
        self.con.commit()
        with contextlib.redirect_stderr(io.StringIO()) as log:
            result = recompress.reclaim(self.con, BASE)
        self.assertEqual((result["compacted"], result["left"]), (0, 0), "kept for that chunk, and no reclaim due")
        self.assertEqual(self.con.execute("SELECT file FROM chunks WHERE id=?", (cut,)).fetchone(), (rel,))
        self.assertEqual(set(self.con.execute("SELECT file FROM chunks WHERE id != ?", (cut,))),
                         {(replay_chunks.file_for(BASE),)})
        self.assertEqual(everything(self.con, "keep"), keep)
        self.assertIn(rel, self.files())
        self.assertIn("ends inside", log.getvalue(), "in cake.log")
        moved = os.path.getsize(os.path.join(self.root, replay_chunks.file_for(BASE)))
        with contextlib.redirect_stderr(io.StringIO()):
            recompress.reclaim(self.con, BASE)
        self.assertEqual(os.path.getsize(os.path.join(self.root, replay_chunks.file_for(BASE))), moved,
                         "nothing copied again")




if __name__ == "__main__":
    unittest.main()
