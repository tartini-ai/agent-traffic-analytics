"""Deleting a visit in the process that owns the data folder: agentcake/delete.py.

    python3 -I -m unittest discover -s tests -p test_delete.py -v      (from the AgentCake folder)

After the first of two planted visits (tests/delete_fixtures.py) is deleted, its id and its canary are nowhere: not in
any table, not in the database file's raw bytes, not in any replay chunk once decompressed, not in the backup, not in
the log. The other visit reads back exactly as before, and the space follows the storage's reclaim (a file with nothing live
is deleted, a mostly dead one compacted). A chunk row that points at another visit's chunk stops everything, even when
that chunk's start is part zeros; a delete cut short after wiping is finished by running it again, also when a crash
left a chunk's start part zeros and part as it was. On Windows a replay file another program holds stops the
deletion, which a run again finishes; so does a folder of replay files that cannot be listed, on any system. Another
process that owns the data folder (owner.lock) is waited for, up to a limit, and then nothing is deleted.
"""
import os
import shutil
import sys
import threading
import unittest
from contextlib import closing
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from delete_fixtures import HOUR, NOW, SETTINGS, Planted, chunk_texts, every_cell, raw_bytes, read_text  # noqa: E402
from agentcake import chunk_erase, delete, delete_log, delete_rows, files, locks, paths, replay_chunks, store, \
    streams  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from test_owner_lock import owned_elsewhere, waits_in_no_time  # noqa: E402
from test_recompress import listable  # noqa: E402
from windows_fixtures import in_use  # noqa: E402

class DeleteInProcess(Planted):
    def test_every_trace_is_gone_and_the_other_visit_is_as_before(self):
        before = os.stat(paths.log_file()).st_ino
        result = delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertEqual([s["found"] for s in result["sessions"]], [True])
        self.assert_gone_everywhere()
        self.assert_kept_as_before()
        self.assertEqual(os.stat(paths.log_file()).st_ino, before, "the log is rewritten in place: a running cake "
                                                                   "keeps writing to the same file")
        self.assertEqual((result["log_lines"], result["backups"][0]["rows"] > 0), (2, True))

    def test_the_deletion_takes_its_time_once_it_holds_the_lock(self):
        """The time names the hour's file a compaction appends to: taken before the lock, a deletion that waited while
        the first round of the next hour noted the last hour's file as finished would append behind that round, and a
        copy cut short there would never be zeroed (chunk_erase.py)."""
        held = []

        def clock():
            held.append(store.LOCK.locked())
            return NOW

        with mock.patch.object(delete, "clock_ms", clock):
            delete.delete_sessions([self.gone])
        self.assertEqual(held, [True])
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_a_number_in_the_settings_that_reads_as_the_deleted_id_stays_a_number(self):
        """An id is letters and digits, so it can be all digits, as a time the settings keep can be: the time stays a
        number, and only migrate's entry naming the id goes (test_delete_settings.py: no other setting is touched)."""
        number = str(NOW)
        with closing(store.db()) as con:
            store.set_setting(con, chunk_erase.NOTED, NOW, NOW)
            store.set_setting(con, store.MIGRATION, {"at_ms": NOW, "failed": [f"{number}: could not be read"]},
                              NOW)
            con.commit()
        delete.delete_sessions([number], now_ms=NOW)
        with closing(store.db()) as con:
            self.assertEqual(store.setting(con, chunk_erase.NOTED), NOW)
            self.assertEqual(store.setting(con, store.MIGRATION),
                             {"at_ms": NOW, "failed": [delete_rows.DELETED_MARK]})

    def test_freed_space_comes_back_the_s22_way(self):
        root = os.path.join(self.home, SETTINGS["replay_dir"])
        result = delete.delete_sessions([self.gone], now_ms=NOW)
        old, mixed, current = (os.path.join(root, f) for f in self.files.values())
        self.assertFalse(os.path.exists(old), "a file with no live chunk is deleted")
        self.assertFalse(os.path.exists(mixed), "a file mostly dead is compacted: its live chunks move to this hour's")
        self.assertTrue(os.path.exists(current), "this hour's file is never touched by reclaim; its dead bytes are zeros")
        self.assertEqual((result["reclaim"]["deleted"], result["reclaim"]["compacted"]), (1, 1))
        con = store.db()
        try:
            self.assertEqual({f for (f,) in con.execute("SELECT DISTINCT file FROM chunks")}, {self.files[NOW]})
            self.assertEqual(con.execute("SELECT COUNT(*) FROM styles").fetchone()[0], 2,
                             "the other visit's own stylesheet and the shared one; the deleted visit's own is gone")
        finally:
            con.close()

    def test_two_ids_at_once(self):
        result = delete.delete_sessions([self.gone, self.kept], now_ms=NOW)
        self.assertEqual([s["found"] for s in result["sessions"]], [True, True])
        con = store.db()
        try:
            for (table,) in con.execute(store.SESSION_TABLES).fetchall():
                self.assertEqual(con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)
        finally:
            con.close()

    def test_a_chunk_row_pointing_at_another_visits_chunk_stops_everything(self):
        con = store.db()
        con.execute("UPDATE chunks SET file=(SELECT file FROM chunks WHERE session_id=? LIMIT 1), "
                    "byte_offset=(SELECT byte_offset FROM chunks WHERE session_id=? LIMIT 1) WHERE id=(SELECT MIN(id) "
                    "FROM chunks WHERE session_id=?)", (self.kept, self.kept, self.gone))
        con.commit()
        con.close()
        with self.assertRaises(delete.WipeRefused):
            delete.delete_sessions([self.gone], now_ms=NOW)
        con = store.db()
        try:
            self.assertEqual(list(streams.read_events(con, self.kept)), self.kept_events, "nothing of the other visit")
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions WHERE id=?", (self.gone,)).fetchone()[0], 1,
                             "and nothing deleted")
        finally:
            con.close()

    def test_a_process_that_owns_the_data_folder_is_waited_for_then_nothing_is_deleted(self):
        """Another process owns the data folder (a cake whose port nobody asked, a deletion in another terminal): the
        deletion waits up to owner_wait_s for it, then stops before it changes anything."""
        before = (every_cell(paths.db_file()), chunk_texts(self.home), read_text(paths.log_file()))
        with owned_elsewhere() as holder, waits_in_no_time() as waits:
            with self.assertRaises(locks.Owned) as raised:
                delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertEqual(raised.exception.pid, holder.pid)
        self.assertAlmostEqual(sum(waits), load("data/files.json")["owner_wait_s"])
        self.assertEqual((every_cell(paths.db_file()), chunk_texts(self.home), read_text(paths.log_file())), before)

    def test_a_chunk_row_pointing_at_another_visits_chunk_part_zeros_still_stops_everything(self):
        """The other visit's chunk has its first three bytes zeroed (a crash cut its own deletion's wipe short):
        where it is not zeros it names the other visit, so nothing is deleted."""
        con = store.db()
        file, offset = con.execute("SELECT file, byte_offset FROM chunks WHERE session_id=? ORDER BY file LIMIT 1",
                                   (self.kept,)).fetchone()
        con.execute("UPDATE chunks SET file=?, byte_offset=? WHERE id=(SELECT MIN(id) FROM chunks WHERE session_id=?)",
                    (file, offset, self.gone))
        con.commit()
        con.close()
        self.zero(file, offset, 0, len(b"CKC"))
        with self.assertRaises(delete.WipeRefused):
            delete.delete_sessions([self.gone], now_ms=NOW)
        with closing(store.db()) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions WHERE id=?", (self.gone,)).fetchone()[0], 1,
                             "nothing deleted")

    def test_a_chunk_row_pointing_at_a_header_that_names_no_session_stops_everything(self):
        """A chunk start whose header reads as JSON but names no session (a list, or an object without "session") is
        no chunk of the visit's: nothing is deleted, as for a header that is not JSON. It was taken for a file cut short
        before its header, and the bytes there were zeroed (review-065)."""
        with closing(store.db()) as con:
            file, offset, _ = con.execute("SELECT file, byte_offset, byte_length FROM chunks WHERE session_id=? "
                                          "ORDER BY file LIMIT 1", (self.gone,)).fetchone()
        for header in (b"[]", b'{"stream":"dom"}'):
            with self.subTest(header=header):
                with open(os.path.join(self.home, SETTINGS["replay_dir"], file), "r+b") as f:
                    f.seek(offset)
                    f.write(replay_chunks.MAGIC + replay_chunks.HEADER_LENGTH.pack(len(header)) + header)
                before = chunk_texts(self.home)
                with self.assertRaises(delete.WipeRefused):
                    delete.delete_sessions([self.gone], now_ms=NOW)
                self.assertEqual(chunk_texts(self.home), before, "nothing wiped")
                with closing(store.db()) as con:
                    self.assertEqual(con.execute("SELECT COUNT(*) FROM sessions WHERE id=?", (self.gone,)).fetchone()[0],
                                     1, "nothing deleted")

    def test_a_wipe_a_crash_cut_inside_a_chunks_start_is_finished_by_running_it_again(self):
        """A crash while the wipe was written can leave a chunk's start part zeros, part as it was (the disk wrote one
        page of it and not the next): zeros over three bytes of the magic (as Codex reproduced), from inside the
        session's id in the header to the chunk's end, or from its start to inside that id. Each of the visit's three
        chunks is left one of these ways, and a run again knows them as the visit's and finishes."""
        into_id = replay_chunks.PREFIX + len(b'{"session":"') + 4
        with closing(store.db()) as con:
            chunks = con.execute("SELECT file, byte_offset, byte_length FROM chunks WHERE session_id=? ORDER BY file",
                                 (self.gone,)).fetchall()
        cuts = [(0, len(b"CKC")), (into_id, None), (0, into_id)]
        self.assertEqual(len(chunks), len(cuts))
        for (file, offset, length), (start, end) in zip(chunks, cuts):
            self.zero(file, offset, start, length if end is None else end)
        delete.delete_sessions([self.gone], now_ms=NOW)
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_the_checks_find_a_chunk_whose_magic_alone_is_zeros(self):
        """assert_gone_everywhere looks for the visit in every chunk on disk, not only where a magic starts one: with
        the magic of each of its chunks zeroed and nothing else, its id and its canary are still found."""
        with closing(store.db()) as con:
            chunks = con.execute("SELECT file, byte_offset FROM chunks WHERE session_id=?", (self.gone,)).fetchall()
        for file, offset in chunks:
            self.zero(file, offset, 0, len(replay_chunks.MAGIC))
        texts = chunk_texts(self.home)
        self.assertIn(self.gone, texts)
        self.assertIn(self.gone_canary, texts)

    def zero(self, file, offset, start, end):
        """Zeros over bytes start to end of the chunk at offset in file."""
        with open(os.path.join(self.home, SETTINGS["replay_dir"], file), "r+b") as f:
            f.seek(offset + start)
            f.write(bytes(end - start))

    def test_a_delete_cut_short_after_wiping_is_finished_by_running_it_again(self):
        con = store.db()
        for file, offset, length in con.execute("SELECT file, byte_offset, byte_length FROM chunks WHERE session_id=?",
                                                (self.gone,)).fetchall():
            with open(os.path.join(self.home, SETTINGS["replay_dir"], file), "r+b") as f:
                f.seek(offset)
                f.write(bytes(length))
        con.close()
        delete.delete_sessions([self.gone], now_ms=NOW)
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_on_windows_a_replay_file_another_program_holds_stops_the_deletion_until_it_runs_again(self):
        """A file an earlier round could not delete (Windows: another program had it open) still holds a copy of the
        visit's chunks, as the old file of a compaction does. While a program still holds it, the deletion waits a
        moment, then stops with the error rather than reporting success, and keeps the deletion: a run again deletes
        the file and finishes."""
        root = os.path.join(self.home, SETTINGS["replay_dir"])
        left = os.path.join(root, replay_chunks.file_for(NOW - 3 * HOUR))
        shutil.copyfile(os.path.join(root, self.files[NOW - 2 * HOUR]), left)
        waited = []
        with mock.patch.multiple(files, WINDOWS=True, monotonic=lambda: sum(waited), sleep=waited.append), \
                mock.patch("os.remove", side_effect=in_use()):
            with self.assertRaises(PermissionError):
                delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertEqual(sum(waited), load("data/files.json")["busy_retry_s"]["for"], "it waited, then stopped")
        self.assertIn(self.gone_canary, chunk_texts(self.home), "the file still holds the visit's chunks")
        con = store.db()
        try:
            self.assertIn(self.gone, delete_rows.kept_ids(con), "the deletion is kept for a run again")
        finally:
            con.close()
        delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertFalse(os.path.exists(left))
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_a_replay_folder_that_cannot_be_listed_stops_the_deletion_until_it_runs_again(self):
        """A folder of chunk files that cannot be listed may hold a copy of the visit's chunks (here a file an earlier
        round left): the deletion does everything else first (the database rewritten, the backup and the log
        cleaned), then stops with the error rather than reporting success, and keeps the deletion; once the folder can
        be listed, a run again deletes the file and finishes."""
        if os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self.skipTest("Windows, and root, list a folder whatever its mode")
        root = os.path.join(self.home, SETTINGS["replay_dir"])
        left = os.path.join(root, replay_chunks.file_for(NOW - 48 * HOUR))  # a folder of its own: another day's
        os.makedirs(os.path.dirname(left))
        shutil.copyfile(os.path.join(root, self.files[NOW - 2 * HOUR]), left)
        os.chmod(os.path.dirname(left), 0o300)  # it can be entered and written, not listed
        self.addCleanup(listable, os.path.dirname(left))
        with self.assertRaises(PermissionError):
            delete.delete_sessions([self.gone], now_ms=NOW)
        for tag in (self.gone, self.gone_canary):
            self.assertNotIn(tag, every_cell(self.backup), "the backup still holds it")
            self.assertNotIn(tag, read_text(paths.log_file()), "cake.log still names it")
        self.assertNotIn(self.gone_canary.encode(), raw_bytes(paths.db_file()), "the database was not rewritten")
        listable(os.path.dirname(left))
        self.assertIn(self.gone_canary, chunk_texts(self.home), "the file still holds the visit's chunks")
        con = store.db()
        try:
            self.assertIn(self.gone, delete_rows.kept_ids(con), "the deletion is kept for a run again")
        finally:
            con.close()
        delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertFalse(os.path.exists(left))
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_on_windows_a_compacted_file_another_program_holds_stops_the_deletion_with_the_other_visit_whole(self):
        """The hour before's file is mostly the deleted visit's: its live chunks, the other visit's, move into this
        hour's file and are committed before Windows refuses to delete it. The deletion stops with that error and is
        kept, the other visit plays whole from its new copies, and a run again deletes the file."""
        mixed = os.path.join(self.home, SETTINGS["replay_dir"], self.files[NOW - HOUR])
        real_remove, waited = os.remove, []

        def remove(path, *args, **kwargs):
            if os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(mixed)):
                raise in_use(path)
            real_remove(path, *args, **kwargs)

        with mock.patch.multiple(files, WINDOWS=True, monotonic=lambda: sum(waited), sleep=waited.append), \
                mock.patch("os.remove", remove):
            with self.assertRaises(PermissionError):
                delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertEqual(sum(waited), load("data/files.json")["busy_retry_s"]["for"], "it waited, then stopped")
        con = store.db()
        try:
            self.assertEqual(list(streams.read_events(con, self.kept)), self.kept_events, "the other visit plays whole")
            self.assertNotIn(self.files[NOW - HOUR], {f for (f,) in con.execute("SELECT DISTINCT file FROM chunks")})
            self.assertIn(self.gone, delete_rows.kept_ids(con), "the deletion is kept for a run again")
        finally:
            con.close()
        self.assertTrue(os.path.exists(mixed))
        delete.delete_sessions([self.gone], now_ms=NOW)
        self.assertFalse(os.path.exists(mixed))
        self.assert_gone_everywhere()
        self.assert_kept_as_before()


    def test_two_deletions_cleaning_the_log_at_once_each_remove_their_lines(self):
        """The log is cleaned after store.LOCK is let go. One deletion has read the log when another removes its own
        lines: the first must not write back the other's lines with its copy."""
        first_read, go_on, real = threading.Event(), threading.Event(), delete_log._without

        def first_waits(data, pattern):
            kept = real(data, pattern)
            if threading.current_thread().name == "first" and not first_read.is_set():
                first_read.set()
                go_on.wait(10)
            return kept

        with mock.patch.object(delete_log, "_without", first_waits):
            first = threading.Thread(target=delete.scrub_log, args=(paths.log_file(), [self.gone]), name="first")
            first.start()
            self.assertTrue(first_read.wait(10))
            other = threading.Thread(target=delete.scrub_log, args=(paths.log_file(), [self.kept]))
            other.start()
            other.join(1)  # it waits for the first, or has already rewritten the log
            go_on.set()
            first.join(10)
            other.join(10)
        self.assertEqual(read_text(paths.log_file()), "serving\nend\n")


if __name__ == "__main__":
    unittest.main()
