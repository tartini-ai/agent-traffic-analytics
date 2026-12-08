"""A deleted visit's rows in the backups (agentcake/delete_backups.py, step 5 of agentcake/delete.py), and finishing
a deletion that a backup stopped.

    python3 -I -m unittest discover -s tests -p test_delete_backups.py -v

Each backup loses the deleted tab sessions and visits. One that cannot be cleaned is reported with its error, and the
other backups and cake.log are cleaned all the same: the answer is 200 with that error, since the visit is gone from
the database. The database keeps which tab sessions and visits a deletion took until every backup and the log have
lost them, so running the deletion again finishes it, also in a backup where they can't be found by visit any more:
the backup the 0.6.2 upgrade made before it placed tab sessions in visits knows no visits.
"""
import json
import os
import sqlite3
import sys
import unittest
from contextlib import closing
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api_client import Client  # noqa: E402
from test_visit_delete import REFUSE, DeleteCase  # noqa: E402
from test_visit_join import BS, tab  # noqa: E402
from agentcake import delete, delete_rows as rows, paths, store  # noqa: E402


def column(path, sql="SELECT id FROM sessions ORDER BY id"):
    with closing(sqlite3.connect(path)) as con:
        return [row[0] for row in con.execute(sql)]


def change(path, *statements):
    with closing(sqlite3.connect(path)) as con:
        for statement, *args in statements:
            con.execute(statement, args)
        con.commit()


class Backups(DeleteCase):
    def pending(self):
        """The deletions the database still keeps: (tab sessions, visits) of each."""
        return [(json.loads(tabs), json.loads(visits)) for tabs, visits in self.rows("SELECT tabs, visits FROM deletions")]

    def test_the_backups_lose_the_visits_rows_too(self):
        backup = self.backup_copy()
        # The backup has a tab the live collector has since moved to another visit.
        change(backup, ("UPDATE session_web SET visit_id=? WHERE session_id=?", BS, tab(5)))
        result = self.deleted([BS])
        self.assertGreater(result["backups"][0]["rows"], 0)
        self.assertEqual(column(backup, f"SELECT COUNT(*) FROM visits WHERE id='{BS}'"), [0])
        self.assertEqual(column(backup), [tab(1), tab(2), tab(5)])
        self.assertEqual(column(backup, "SELECT COUNT(*) FROM visits"), [2], "the others stay")
        self.assertEqual(self.pending(), [], "nothing left anywhere: the deletion is not kept")

    def test_a_backup_that_cannot_be_cleaned_is_reported_and_the_rest_is_cleaned_all_the_same(self):
        stuck, other = self.backup_copy("cake-1.db"), self.backup_copy("cake-2.db")
        change(stuck, (REFUSE,))
        with open(paths.log_file(), "w", encoding="utf-8") as log:
            log.write(f"visit {BS}\nanother line\n")
        answer = Client().post("/api/delete", {"visit": BS})
        self.assertEqual(answer.status, 200, answer.body)
        refused, cleaned = answer.body["backups"]
        self.assertEqual((refused["file"], refused["rows"]), ("backups/cake-1.db", 0))
        self.assertIn("backup deletion failed", refused["error"])
        self.assertIsNone(cleaned["error"])
        self.assertGreater(cleaned["rows"], 0)
        self.assertEqual(answer.body["log_lines"], 1)
        self.assertEqual(self.left(), [tab(1), tab(2), tab(5)])
        self.assertEqual(column(stuck), [tab(1), tab(2), tab(3), tab(4), tab(5)], "left for the next run")
        self.assertEqual(column(other), [tab(1), tab(2), tab(5)])
        self.assertEqual(self.pending(), [([tab(3), tab(4)], [BS])])

    def test_running_it_again_finishes_what_a_backup_stopped(self):
        backup = self.backup_copy()
        change(backup, (REFUSE,))
        with open(paths.log_file(), "w", encoding="utf-8") as log:
            log.write(f"visit {BS}\nfirst tab {tab(3)}\nsecond tab {tab(4)}\nother tab {tab(5)}\n")
        api = Client()
        first = api.post("/api/delete", {"visit": BS})
        self.assertEqual(first.status, 200, first.body)
        self.assertIn("backup deletion failed", first.body["backups"][0]["error"])
        self.assertEqual(first.body["log_lines"], 3, "the log is cleaned even when a backup is not")
        self.assertEqual(api.get(f"/api/session/{BS}").status, 404)
        change(backup, ("DROP TRIGGER refuse_delete",))
        preview = delete.preview([BS])
        self.assertGreater(preview["backups"][0]["rows"], 1, "the dry run counts what the next run deletes")
        second = api.post("/api/delete", {"visit": BS})
        self.assertEqual(second.status, 200, second.body)
        self.assertEqual(second.body["backups"][0]["rows"], preview["backups"][0]["rows"])
        self.assertIsNone(second.body["backups"][0]["error"])
        with closing(sqlite3.connect(backup)) as copy:
            for (table,) in copy.execute(store.SESSION_TABLES).fetchall():
                self.assertEqual(copy.execute(f"SELECT session_id FROM {table} WHERE session_id IN (?, ?)",
                                              (tab(3), tab(4))).fetchall(), [], table)
        self.assertEqual(column(backup), [tab(1), tab(2), tab(5)])
        self.assertEqual(column(backup, "SELECT id FROM visits ORDER BY id"), [tab(1), tab(5)])
        with open(paths.log_file(), encoding="utf-8") as log:
            self.assertEqual(log.read(), f"other tab {tab(5)}\n")
        self.assertEqual(self.pending(), [], "finished: the database forgets the deletion")

    def interrupted_then_retried(self, visit):
        """The backup as the 0.6.2 upgrade makes it (tab sessions, no visit membership yet), refusing the first run."""
        backup = self.backup_copy()
        change(backup, ("UPDATE session_web SET visit_id=NULL",), ("DELETE FROM visits",), (REFUSE,))
        api = Client()
        self.assertIn("backup deletion failed", api.post("/api/delete", {"visit": visit}).body["backups"][0]["error"])
        change(backup, ("DROP TRIGGER refuse_delete",))
        second = api.post("/api/delete", {"visit": visit})
        self.assertEqual(second.status, 200, second.body)
        return second.body, column(backup)

    def test_a_retry_removes_every_tab_of_an_upgraded_visit_from_its_backup(self):
        self.assertEqual(self.visit_of(tab(2)), tab(1), "a visit the collector joined is named by its first tab")
        answer, left = self.interrupted_then_retried(tab(1))
        self.assertEqual(left, [tab(3), tab(4), tab(5)], answer)

    def test_a_retry_of_a_browser_session_visit_cleans_a_backup_that_knows_no_visits(self):
        answer, left = self.interrupted_then_retried(BS)
        self.assertEqual(left, [tab(1), tab(2), tab(5)], answer)
        self.assertGreater(answer["backups"][0]["rows"], 0, "the page must not say the session is already gone")

    def test_a_retry_keeps_a_tab_that_now_belongs_to_another_live_visit(self):
        backup = self.backup_copy()
        change(backup, ("UPDATE session_web SET visit_id=? WHERE session_id=?", BS, tab(5)), (REFUSE,))
        api = Client()
        api.post("/api/delete", {"visit": BS})
        change(backup, ("DROP TRIGGER refuse_delete",))
        api.post("/api/delete", {"visit": BS})
        self.assertIn(tab(5), self.left())
        self.assertEqual(column(backup), [tab(1), tab(2), tab(5)], "tab 5 is live in another visit: its copy stays")

    def test_a_backup_made_while_a_deletion_was_unfinished_loses_its_record_too(self):
        stuck = self.backup_copy("cake-1.db")
        change(stuck, (REFUSE,))
        api = Client()
        api.post("/api/delete", {"visit": BS})
        later = self.backup_copy("cake-2.db")  # made while the deletion is kept: it holds the record
        self.assertEqual(len(column(later, "SELECT id FROM deletions")), 1)
        change(stuck, ("DROP TRIGGER refuse_delete",))
        api.post("/api/delete", {"visit": BS})
        self.assertEqual(column(later, "SELECT id FROM deletions"), [])
        self.assertEqual(self.pending(), [])

    def test_an_older_backup_without_visit_columns_still_deletes_a_matching_id(self):
        self.deleted([BS])
        backup = self.backup_path()
        change(backup, ("CREATE TABLE sessions (id TEXT PRIMARY KEY)",),
               ("CREATE TABLE session_web (session_id TEXT PRIMARY KEY)",),
               ("INSERT INTO sessions VALUES (?)", BS), ("INSERT INTO sessions VALUES (?)", tab(5)),
               ("INSERT INTO session_web VALUES (?)", BS), ("INSERT INTO session_web VALUES (?)", tab(5)))
        self.assertEqual(delete.preview([BS])["backups"][0]["rows"], 2)
        self.assertEqual(self.deleted([BS])["backups"][0]["rows"], 2)
        self.assertEqual(column(backup), [tab(5)])
        self.assertEqual(column(backup, "SELECT session_id FROM session_web"), [tab(5)])

    def test_delete_all_data_run_again_finishes_a_backup_it_could_not_clean(self):
        """The settings page's Delete all data, run again once the backup can be written: the database holds no
        session any more, and the deletion it keeps is finished all the same."""
        stuck = self.backup_copy("cake-1.db")
        change(stuck, (REFUSE,))
        first = Client().post("/api/delete", {"all": True})
        self.assertEqual(first.status, 200, first.body)
        self.assertFalse(first.body["backups"][0]["cleaned"])
        self.assertEqual(self.left(), [])
        change(stuck, ("DROP TRIGGER refuse_delete",))
        again = Client().post("/api/delete", {"all": True})
        self.assertEqual(again.status, 200, again.body)
        self.assertTrue(again.body["backups"][0]["cleaned"], again.body)
        self.assertEqual(column(stuck), [])
        self.assertEqual(self.pending(), [], "done everywhere: the deletion is not kept")

    def test_a_file_in_backups_that_cannot_be_read_is_reported_and_the_rest_is_cleaned(self):
        """A file AgentCake can't open in backups/ (another user's, say) may be a backup: it is reported as one that
        could not be cleaned, while the other backups and cake.log are cleaned and the answer is 200."""
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root reads a file whatever its mode")
        unreadable = self.backup_path("cake-0.db")
        with open(unreadable, "wb") as f:
            f.write(b"SQLite format 3\x00")
        os.chmod(unreadable, 0)
        self.addCleanup(os.chmod, unreadable, 0o600)
        other = self.backup_copy("cake-2.db")
        answer = Client().post("/api/delete", {"visit": BS})
        self.assertEqual(answer.status, 200, answer.body)
        refused, cleaned = answer.body["backups"]
        self.assertEqual((refused["file"], refused["cleaned"]), ("backups/cake-0.db", False))
        self.assertTrue(refused["error"])
        self.assertTrue(cleaned["cleaned"])
        self.assertEqual(column(other), [tab(1), tab(2), tab(5)])
        self.assertEqual(self.pending(), [([tab(3), tab(4)], [BS])], "kept until that file can be cleaned too")

    def rewrite_failing_once(self, path):
        """delete_rows.rewrite as when the disk has no room for VACUUM's copy, for the file at path, the first time."""
        real, failed = rows.rewrite, []

        def rewrite(con):
            target = os.path.realpath(con.execute("PRAGMA database_list").fetchone()[2])
            if target == os.path.realpath(path) and not failed:
                failed.append(target)
                return {"vacuumed": False, "log_cleared": True, "error": "database or disk is full"}
            return real(con)
        return mock.patch.object(rows, "rewrite", rewrite)

    def test_delete_all_data_run_again_rewrites_a_backup_it_could_not_rewrite(self):
        """A backup whose rows went but whose file could not be rewritten (VACUUM had no room): the page warns, the
        database keeps the deletion, and Delete all data run again rewrites that backup, then forgets it."""
        backup = self.backup_copy("cake-1.db")
        with self.rewrite_failing_once(backup):
            first = Client().post("/api/delete", {"all": True})
        self.assertEqual(first.status, 200, first.body)
        self.assertEqual((first.body["backups"][0]["cleaned"], first.body["backups"][0]["error"]),
                         (True, "database or disk is full"))
        self.assertNotEqual(self.pending(), [], "kept until that backup is rewritten too")
        again = Client().post("/api/delete", {"all": True})
        self.assertEqual(again.status, 200, again.body)
        self.assertEqual((again.body["backups"][0]["vacuumed"], again.body["backups"][0]["error"]), (True, None))
        self.assertEqual(self.pending(), [], "done everywhere: the deletion is not kept")

    def test_delete_all_data_run_again_rewrites_the_database_it_could_not_rewrite(self):
        with self.rewrite_failing_once(paths.db_file()):
            first = Client().post("/api/delete", {"all": True})
        self.assertEqual(first.status, 200, first.body)
        self.assertEqual(first.body["database"]["error"], "database or disk is full")
        self.assertNotEqual(self.pending(), [], "kept until the database is rewritten too")
        again = Client().post("/api/delete", {"all": True})
        self.assertEqual(again.status, 200, again.body)
        self.assertEqual((again.body["database"]["vacuumed"], again.body["database"]["error"]), (True, None))
        self.assertEqual(self.pending(), [], "done everywhere: the deletion is not kept")

    def unreadable_backups_folder(self, mode):
        if os.name == "nt":
            self.skipTest("Windows keeps no mode bits for a folder: os.chmod sets only the read-only flag, which stops "
                          "neither listing the folder nor entering it")
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            self.skipTest("root reads a folder whatever its mode")
        backup = self.backup_copy("cake-1.db")
        folder = os.path.dirname(backup)
        os.chmod(folder, mode)
        self.addCleanup(os.chmod, folder, 0o755)
        return backup

    def test_a_backups_folder_whose_files_cannot_be_reached_is_reported_and_the_deletion_kept(self):
        """backups/ can be listed but not entered (no search permission): its files can be neither looked at nor
        opened, and each may still hold the rows."""
        self.unreadable_backups_folder(0o444)
        answer = Client().post("/api/delete", {"visit": BS})
        self.assertEqual(answer.status, 200, answer.body)
        (report,) = answer.body["backups"]
        self.assertEqual((report["file"], report["cleaned"]), ("backups/cake-1.db", False))
        self.assertTrue(report["error"])
        self.assertEqual(self.pending(), [([tab(3), tab(4)], [BS])])

    def test_a_backups_folder_that_cannot_be_listed_is_reported_and_the_deletion_kept(self):
        self.unreadable_backups_folder(0)
        answer = Client().post("/api/delete", {"visit": BS})
        self.assertEqual(answer.status, 200, answer.body)
        (report,) = answer.body["backups"]
        self.assertEqual((report["file"], report["cleaned"]), ("backups", False))
        self.assertTrue(report["error"])
        self.assertEqual(self.pending(), [([tab(3), tab(4)], [BS])])


if __name__ == "__main__":
    unittest.main()
