"""Night work on replay chunks: agentcake/recompress.py.

    python3 -I -m unittest discover -s tests -p test_recompress.py -v      (from the cake folder)

A session whose chunks are older than recompress_after_days becomes one chunk per stream at the archive level and
reads back exactly as before; younger and still-open sessions are left alone; reclaim() deletes files nothing points
into, moves the live chunks out of mostly-dead files, and drops stylesheets no chunk uses. On Windows a file another
process has open is left for the next round.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import agentcake.files  # noqa: E402  (by its full name: Reclaim has a files() of its own)
from agentcake import codecs, delete, recompress, replay_chunks, store, streams  # noqa: E402
from agentcake.storage_config import SETTINGS, ms_from_days  # noqa: E402
from windows_fixtures import in_use  # noqa: E402

BASE = 1794517500000  # 2026-11-12 21:05 UTC
DAY = ms_from_days(1)
OLD = BASE - 15 * DAY
CSS = ".hero{background:linear-gradient(#fff,#eee)}" * 40


def fresh_db():
    os.environ["CAKE_HOME"] = tempfile.mkdtemp(prefix="cake-test-")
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


class Recompress(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db()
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

    def test_without_zstd_the_archive_is_zlib_at_its_archive_level(self):
        with mock.patch.object(codecs, "ZSTD", None):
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


class Reclaim(unittest.TestCase):
    def setUp(self):
        self.con = fresh_db()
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


if __name__ == "__main__":
    unittest.main()
