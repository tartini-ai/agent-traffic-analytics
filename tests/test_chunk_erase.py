"""Zeros over the dead bytes of the chunk files (agentcake/chunk_erase.py, run by space.reclaim).

    CAKE_HOME="$(mktemp -d)" python3 -I -X warn_default_encoding -W default -W error::EncodingWarning \\
        -m unittest discover -s tests -p test_chunk_erase.py -v

A replay dropped to free space and the chunks the night's recompression replaced keep their bytes in a file that is
mostly live, which reclaim neither deletes nor compacts, and their headers name their session. Each test leaves such
bytes of the session "gone" next to the live chunks of "keep" in one hour's file, and checks that nothing of "gone" can
be read in the files afterwards while "keep" reads back the same: once the session is deleted (a deletion zeroes every
noted file, and stops when it cannot), and after maintenance rounds (whole files, none started once a round has read
erase_bytes_per_round, the rest the next round). The dead bytes an older AgentCake left are noted once, when the
database is set up.

A write rolled back (an error in its transaction), or that cake stopped in the middle of, leaves a chunk no row ever
pointed to: no trigger notes its file, so the files written are noted too. The tests leave such a chunk in a file next
to live ones, and check that it is gone after a deletion in the same hour, after the first round once cake starts again
(the same hour, or hours later with uploads before that round) and after the first round of the next hour. A folder of
chunk files a round cannot list keeps its files for a later round that can; a deletion that cannot list one stops with
the error and is kept, even with nothing of the visit left in the database. An upload that waited for store.LOCK while
the first round of the next hour ran writes to the next hour's file, which is still to be noted. A read that began
before its chunks were replaced reads to its end: their old bytes are zeroed once no read holds them, and a deletion
that must zero them waits for the read, then stops and is kept. So does a read of a file whose chunks the night's
compaction moved out while Windows keeps the file, open for that read.
"""
import errno
import http.client
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from delete_fixtures import chunk_texts  # noqa: E402
from test_maintenance import Probes  # noqa: E402
from test_collect import KEY, SID, T0, batch  # noqa: E402
from test_recompress import BASE, DAY, OLD, everything, listable, record  # noqa: E402
from windows_fixtures import in_use  # noqa: E402
from agentcake import chunk_erase, collect, config, delete, delete_rows, files, maintenance, recompress, \
    replay_chunks, space, store, streams  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from agentcake.responses import Request  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402

HOUR = DAY // 24


class DeadBytes(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-erase-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": "9"})  # port 9: nothing answers
        env.start()
        self.addCleanup(env.stop)
        self.con = store.db()
        self.addCleanup(lambda: self.con.close())
        record(self.con, "keep", OLD, seconds=120)
        record(self.con, "gone", OLD, seconds=20)  # in the same hour's file: a small part of it
        self.keep = everything(self.con, "keep")
        self.file = os.path.join(replay_chunks.replay_dir(), replay_chunks.file_for(OLD))

    def named(self, sid):
        """Whether a chunk header in a replay file names the session, live or dead, whole (read back) or not (raw)."""
        texts = chunk_texts(self.home)
        return f'"session": "{sid}"' in texts or f'"session":"{sid}"' in texts

    def assert_keep_as_before(self):
        self.assertEqual(everything(self.con, "keep"), self.keep)

    def old_copies(self, sid):
        """Whether a chunk header in the old hour's file names the session."""
        with open(self.file, "rb") as f:
            return f'"session":"{sid}"'.encode() in f.read()

    def cut_short(self, sid, at):
        """A write never committed: the chunk's bytes are at the end of the hour's file, its rows are rolled back."""
        events = [(at + ms, json.dumps({"type": 3, "data": {"source": 1, "positions": [{"x": ms, "y": ms}]},
                                        "timestamp": at + ms})) for ms in range(0, 20_000, 100)]
        streams.append(self.con, sid, "rrweb", events, at)
        streams.seal(self.con, at + 20_000, force=True)
        self.con.rollback()
        self.assertTrue(self.named(sid), "its bytes are in the file")

    def cannot_list(self, at):
        """The folder of the hour's file at `at` can be entered and written, not listed, until listable(folder)."""
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self.skipTest("Windows, and root, list a folder whatever its mode")
        folder = os.path.dirname(os.path.join(replay_chunks.replay_dir(), replay_chunks.file_for(at)))
        os.chmod(folder, 0o300)
        self.addCleanup(listable, folder)
        return folder

    def a_round(self, at):
        """The first maintenance round since cake started (Upkeep); returns the Upkeep for its next rounds."""
        upkeep = maintenance.Upkeep(probes=Probes(ac=False))
        upkeep.tick(at)
        return upkeep

    def test_a_replay_freed_for_room_leaves_nothing_once_the_session_is_deleted(self):
        """Freeing space drops the replay and keeps the raw input (space.py); the file, mostly keep's, stays."""
        streams.drop_replay(self.con, "gone")
        store.mark_reclaim_due(self.con, BASE)
        self.con.commit()
        delete.delete_sessions(["gone"], now_ms=BASE)
        self.assertFalse(self.named("gone"), "a dropped chunk of it is still in a file")
        self.assertTrue(os.path.exists(self.file), "mostly live: neither deleted nor compacted")
        self.assert_keep_as_before()

    def test_a_session_recompressed_at_night_leaves_nothing_once_it_is_deleted(self):
        """Its 10-second chunks become one archive chunk per stream in this hour's file; the old hour's file, mostly
        keep's, is not compacted."""
        self.assertEqual(recompress.recompress_session(self.con, "gone", BASE), 1)
        space.reclaim(self.con, BASE)
        delete.delete_sessions(["gone"], now_ms=BASE)
        self.assertFalse(self.named("gone"), "a replaced chunk of it is still in a file")
        self.assert_keep_as_before()

    def test_a_round_zeroes_the_dead_bytes_in_place_and_leaves_the_live_ones(self):
        size = os.path.getsize(self.file)
        streams.drop_replay(self.con, "gone", SETTINGS["streams"])  # every stream: all of its chunks are dead
        store.mark_reclaim_due(self.con, BASE)
        self.con.commit()
        result = space.reclaim_if_due(self.con, BASE)
        self.assertFalse(self.named("gone"), "a dropped chunk of it is still in a file")
        self.assertEqual((result["deleted"], result["compacted"]), (0, 0), "mostly live: the file stays")
        self.assertEqual(os.path.getsize(self.file), size, "zeros in place")
        self.assertGreater(result["erased"]["zeroed_bytes"], 0)
        self.assertIsNone(self.con.execute("SELECT 1 FROM dead_bytes").fetchone(), "no file is left noted")
        self.assert_keep_as_before()

    def test_a_round_reads_up_to_its_share_and_the_next_round_goes_on(self):
        record(self.con, "keep2", OLD + DAY, seconds=120)
        record(self.con, "gone2", OLD + DAY, seconds=20)
        for sid in ("gone", "gone2"):
            streams.drop_replay(self.con, sid, SETTINGS["streams"])
        store.mark_reclaim_due(self.con, BASE)
        self.con.commit()
        cfg = {**SETTINGS, "erase_bytes_per_round": 1}  # the first file read reaches it: one file a round
        first = space.reclaim_if_due(self.con, BASE, cfg)
        self.assertEqual((first["erased"]["files"], first["erased"]["left"]), (1, 1))
        self.assertIsNotNone(store.setting(self.con, store.RECLAIM_DUE), "the other file waits for the next round")
        second = space.reclaim_if_due(self.con, BASE, cfg)
        self.assertEqual((second["erased"]["files"], second["erased"]["left"]), (1, 0))
        self.assertIsNone(store.setting(self.con, store.RECLAIM_DUE))
        self.assertFalse(self.named("gone") or self.named("gone2"))
        self.assert_keep_as_before()

    def test_a_file_whose_zeros_may_not_have_reached_the_disk_is_synced_before_its_note_goes(self):
        """The sync after the zeros fails: the file stays noted. The next round reads zeros (the system's cache has
        them) and writes nothing, but syncs the file before it forgets it: the disk may still hold the old bytes."""
        streams.drop_replay(self.con, "gone", SETTINGS["streams"])
        store.mark_reclaim_due(self.con, BASE)
        self.con.commit()
        with mock.patch("os.fsync", side_effect=OSError(errno.EIO, "Input/output error")):
            space.reclaim_if_due(self.con, BASE)
        self.assertIsNotNone(self.con.execute("SELECT 1 FROM dead_bytes").fetchone(), "the file stays noted")
        real, synced = os.fsync, []
        with mock.patch("os.fsync", side_effect=lambda fd: synced.append(fd) or real(fd)):
            result = space.reclaim_if_due(self.con, BASE)
        self.assertEqual(result["erased"]["zeroed_bytes"], 0, "the zeros are there already")
        self.assertTrue(synced, "forgotten without a sync that worked")
        self.assertIsNone(self.con.execute("SELECT 1 FROM dead_bytes").fetchone())

    def test_dead_bytes_an_older_agentcake_left_are_noted_once_and_zeroed(self):
        """An AgentCake without the triggers dropped the replay and reclaimed; setting the database up for this version
        notes every file a chunk is in, and the next round zeroes their dead bytes."""
        for trigger in ("chunk_dropped", "chunk_moved"):
            self.con.execute(f"DROP TRIGGER {trigger}")
        streams.drop_replay(self.con, "gone", SETTINGS["streams"])  # no trigger: nothing is noted
        self.con.execute("DELETE FROM dead_bytes")
        self.con.execute("PRAGMA user_version = 0")  # set up by an older version
        self.con.commit()
        self.con.close()
        self.con = store.db()
        self.assertEqual([f for (f,) in self.con.execute("SELECT file FROM dead_bytes")], [replay_chunks.file_for(OLD)])
        space.reclaim_if_due(self.con, BASE)
        self.assertFalse(self.named("gone"), "a chunk an older version dropped is still in a file")
        self.assert_keep_as_before()

    def test_a_deletion_that_cannot_zero_a_file_stops_and_is_kept_for_a_run_again(self):
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root writes a file whatever its mode")
        streams.drop_replay(self.con, "gone", SETTINGS["streams"])  # all of its chunks in the old hour's file are dead
        record(self.con, "gone", BASE - DAY, seconds=20)  # and a later part of it lives in a file of its own
        os.chmod(self.file, 0o444)  # the old hour's file can be read, not written
        self.addCleanup(os.chmod, self.file, 0o644)
        with self.assertRaises(PermissionError):
            delete.delete_sessions(["gone"], now_ms=BASE)
        with closing(store.db()) as con:
            self.assertIn("gone", delete_rows.kept_ids(con), "the deletion is kept for a run again")
        os.chmod(self.file, 0o644)
        delete.delete_sessions(["gone"], now_ms=BASE)
        self.assertFalse(self.named("gone"))
        self.assert_keep_as_before()

    def test_a_write_rolled_back_this_hour_leaves_nothing_once_the_session_is_deleted(self):
        self.a_round(BASE)  # the files before this hour are noted
        self.cut_short("gone", BASE)
        delete.delete_sessions(["gone"], now_ms=BASE + 30_000)
        self.assertFalse(self.named("gone"), "the rolled-back chunk is still in this hour's file")
        self.assert_keep_as_before()

    def test_a_write_cake_stopped_in_the_middle_of_is_zeroed_at_the_first_round_after_it_starts_again(self):
        """Hours later, and an upload came before that round: the newest file is not the one the write was cut short
        in."""
        self.a_round(BASE)
        record(self.con, "keep2", BASE, seconds=120)
        self.cut_short("lost", BASE)  # cake stopped before the commit
        record(self.con, "keep3", BASE + 2 * HOUR)  # started again: an upload before its first round
        before = [everything(self.con, sid) for sid in ("keep2", "keep3")]
        self.a_round(BASE + 2 * HOUR + 30_000)
        self.assertFalse(self.named("lost"), "the chunk cut short is still in its file")
        self.assertEqual([everything(self.con, sid) for sid in ("keep2", "keep3")], before)
        self.assert_keep_as_before()

    def test_a_write_cut_short_in_the_hour_cake_starts_again_is_zeroed_at_its_first_round(self):
        self.a_round(BASE)
        record(self.con, "keep2", BASE, seconds=120)
        keep2 = everything(self.con, "keep2")
        self.cut_short("lost", BASE)
        self.a_round(BASE + 5 * 60_000)  # this hour's file, which uploads go on being written to
        self.assertFalse(self.named("lost"), "the chunk cut short is still in this hour's file")
        self.assertEqual(everything(self.con, "keep2"), keep2)

    def test_the_first_round_of_an_hour_zeroes_what_a_rolled_back_write_left_in_the_last_one(self):
        upkeep = self.a_round(BASE)
        record(self.con, "keep2", BASE, seconds=120)
        keep2 = everything(self.con, "keep2")
        self.cut_short("lost", BASE)  # this hour's file, mostly keep2's
        upkeep.tick(BASE + 10 * 60_000)
        self.assertTrue(self.named("lost"), "a later round of the hour leaves the file being written alone")
        upkeep.tick(BASE + HOUR)
        self.assertFalse(self.named("lost"), "the rolled-back chunk is still in the last hour's file")
        self.assertEqual(everything(self.con, "keep2"), keep2)


    def test_a_file_in_a_folder_a_round_could_not_list_is_noted_by_the_next_round_that_can(self):
        """The first round of the hour cannot list the folder of the last hour's file, which holds a rolled-back write:
        a later round of the same hour, once it can, notes the file and zeroes the chunk."""
        upkeep = self.a_round(BASE)
        record(self.con, "keep2", BASE, seconds=120)
        keep2 = everything(self.con, "keep2")
        self.cut_short("lost", BASE)  # this hour's file, mostly keep2's
        folder = self.cannot_list(BASE)
        upkeep.tick(BASE + HOUR)
        listable(folder)
        upkeep.tick(BASE + HOUR + 30_000)
        self.assertFalse(self.named("lost"), "the rolled-back chunk is still in the last hour's file")
        self.assertEqual(everything(self.con, "keep2"), keep2)

    def test_a_deletion_stops_while_a_folder_cannot_be_listed_with_nothing_of_the_visit_in_the_database(self):
        """A write rolled back is all there is of the visit: nothing was dropped and no reclaim is due. The deletion
        still looks at every folder: while one cannot be listed it stops with the error and is kept, and a run again
        once the folder can be listed zeroes the chunk and finishes."""
        self.a_round(BASE)
        self.cut_short("lost", BASE)
        folder = self.cannot_list(BASE)
        with self.assertRaises(PermissionError):
            delete.delete_sessions(["lost"], now_ms=BASE + 30_000)
        with closing(store.db()) as con:
            self.assertIn("lost", delete_rows.kept_ids(con), "the deletion is kept for a run again")
        listable(folder)
        delete.delete_sessions(["lost"], now_ms=BASE + 60_000)
        self.assertFalse(self.named("lost"), "the rolled-back chunk is still in this hour's file")
        with closing(store.db()) as con:
            self.assertNotIn("lost", delete_rows.kept_ids(con), "finished: the deletion is forgotten")
        self.assert_keep_as_before()


    def test_an_upload_that_waited_for_the_lock_across_the_hour_leaves_nothing_once_its_session_is_deleted(self):
        """An upload waits for store.LOCK while the first round of the next hour notes the last hour's file, mostly
        another visit's, as finished. It seals a window of its session, then its transaction is rolled back: the chunk
        it wrote is in the file of the time it took the lock, which a deletion of the session still notes."""
        turn = BASE + 55 * 60_000  # 22:00 UTC: the files of the next hour begin
        config.save_user(site_key=KEY, disk_min_free_mb=0)
        upkeep = self.a_round(turn - 30 * 60_000)
        record(self.con, "keep2", turn - 10 * 60_000, seconds=120)  # the last hour's file
        keep2 = everything(self.con, "keep2")
        clock, real = [turn - 20_000], store.LOCK

        class RoundFirst:  # the next hour's first round holds the lock while the upload waits for it
            def __enter__(self):
                clock[0] = turn + 5_000
                with mock.patch.object(store, "LOCK", real):
                    upkeep.tick(clock[0])
                return real.__enter__()

            def __exit__(self, *exc):
                return real.__exit__(*exc)

            def __getattr__(self, name):  # serving(), which collect enters first, and the rest: the real lock's
                return getattr(real, name)

        def post(body):
            return collect.from_local(Request("/collect", {}, http.client.HTTPMessage(), json.dumps(body).encode()))

        with mock.patch.object(collect, "clock_ms", lambda: clock[0]):
            post(batch(start=turn - 60_000 - T0))  # its windows open; the round leaves them, not idle long enough
            with mock.patch.object(store, "LOCK", RoundFirst()), \
                    mock.patch.object(store, "prune", side_effect=sqlite3.OperationalError("disk I/O error")):
                with self.assertRaises(sqlite3.OperationalError):
                    post(batch(seq=1, start=turn - 20_000 - T0))  # seals the first windows, then is rolled back
        delete.delete_sessions([SID], now_ms=turn + 60_000)
        self.assertFalse(self.named(SID), "the rolled-back chunk is still in the last hour's file")
        self.assertEqual(everything(self.con, "keep2"), keep2)


    def test_a_read_begun_before_its_chunks_were_replaced_reads_to_its_end(self):
        """A replay page reads gone while the night's recompression replaces its chunks with an archive in this hour's
        file. Their old bytes, in a file mostly keep's, are zeroed once no read holds them: at the next round."""
        before = everything(self.con, "gone")
        reading = streams.read_events(self.con, "gone")
        first = next(reading)  # its snapshot is taken and its files are open
        self.assertEqual(recompress.recompress_session(self.con, "gone", BASE), 1)
        space.reclaim_if_due(self.con, BASE)
        self.assertEqual([first, *reading], before, "the read goes on to its end")
        self.assertTrue(self.old_copies("gone"), "a read held them: they wait for the next round")
        space.reclaim_if_due(self.con, BASE)
        self.assertFalse(self.old_copies("gone"), "the replaced chunks are still in the old hour's file")
        self.assertEqual(everything(self.con, "gone"), before)
        self.assert_keep_as_before()

    def test_a_read_of_a_file_the_night_compacts_reads_to_its_end_while_windows_keeps_the_file(self):
        """A replay page reads keep while the night's reclaim compacts its file: keep's chunks move to this hour's
        file, and Windows keeps the old one, which the read has open. Every byte of it is dead now: the erase that
        follows leaves those the read holds, and the round after the read deletes the file."""
        streams.drop_replay(self.con, "gone", SETTINGS["streams"])
        self.con.commit()
        cfg = {**SETTINGS, "compact_min_dead_share": 0}  # gone's few dead bytes are enough to compact the file
        reading = streams.read_events(self.con, "keep")
        first = next(reading)  # its snapshot is taken and its files are open
        with mock.patch.object(files, "WINDOWS", True), mock.patch("os.remove", side_effect=in_use()):
            result = space.reclaim(self.con, BASE, cfg)
        self.assertEqual((result["compacted"], result["left"], result["erased"]["left"]), (0, 1, 1),
                         "keep's chunks moved; the old file is kept, and the read holds bytes of it")
        self.assertFalse(self.old_copies("gone"), "the bytes no read holds are zeroed")
        self.assertEqual([first, *reading], self.keep, "the read goes on to its end")
        self.assertEqual(space.reclaim(self.con, BASE, cfg)["deleted"], 1, "nothing live in it now")
        self.assertFalse(os.path.exists(self.file))
        self.assert_keep_as_before()

    def test_a_deletion_that_must_zero_bytes_a_read_holds_waits_then_stops_and_is_kept(self):
        """The same read, and another visit in that file deleted meanwhile: the deletion zeroes every dead byte of
        the file, and the read holds some of them. It waits as for a file in use, then stops with the error and is
        kept; once the read has ended, a run again finishes."""
        record(self.con, "other", OLD, seconds=20)
        before = everything(self.con, "gone")
        reading = streams.read_events(self.con, "gone")
        first = next(reading)
        self.assertEqual(recompress.recompress_session(self.con, "gone", BASE), 1)
        waited = []
        with mock.patch.multiple(chunk_erase, create=True, monotonic=lambda: sum(waited), sleep=waited.append):
            with self.assertRaises(OSError):
                delete.delete_sessions(["other"], now_ms=BASE)
        self.assertEqual(sum(waited), load("data/files.json")["busy_retry_s"]["for"], "it waited, then stopped")
        with closing(store.db()) as con:
            self.assertIn("other", delete_rows.kept_ids(con), "the deletion is kept for a run again")
        self.assertEqual([first, *reading], before, "the read goes on to its end")
        delete.delete_sessions(["other"], now_ms=BASE)
        self.assertFalse(self.named("other") or self.old_copies("gone"))
        self.assertEqual(everything(self.con, "gone"), before)
        self.assert_keep_as_before()


if __name__ == "__main__":
    unittest.main()
