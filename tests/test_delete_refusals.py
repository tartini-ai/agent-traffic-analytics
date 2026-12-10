"""`agentcake delete` when a file it reads, or the database file it rewrites, is in another program's hands.

    python3 -I -m unittest discover -s tests -p test_delete_refusals.py -v      (from the AgentCake folder)

The settings come first: config.json that another program holds (on Windows a virus scan or a sync tool may, and
files.read_text tries again, then raises; open() there refuses such a file as any refusal, EACCES, so the error's own
words say it, naming the file) stops the command before anything is deleted, with a sentence, not a traceback. So does
a dry run that meets a file it cannot read: the settings, the database (busy: in use), cake.log; a backup it cannot
read is said to be unchecked, and an answer that cannot be printed is not said to be a check that failed. A database
file or a backup that VACUUM could not rewrite says why, and what to do: it was in use, the disk had no room for
VACUUM's copy, or the error's own words; only a full disk asks for disk space, and no sentence claims another program
(another deletion in the same server holds the file the same way). VACUUM failing on a damaged file (a DatabaseError,
not an OperationalError), and the write-ahead log's checkpoint failing after it, keep what VACUUM said; a checkpoint
that fails on its own is said in its own words, unless a reader kept the log (busy, locked). An answer that cannot be
printed after the deletion is no file the deletion stopped at.
backups/ or cake.log behind a link into a folder this user may not go through cannot be looked at: the deletion says
it could not clean it and keeps what it needs to finish, instead of taking it for none; a cake.log that is a folder
holds no lines, on Windows too, whose open() refuses a folder as it refuses a file in use. config.json that an editor is
halfway through saving (not JSON) stops the command and its dry run with the sentences every command prints for it.
"""
import contextlib
import errno
import io
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from delete_fixtures import Planted, every_cell, run  # noqa: E402
from agentcake import delete, delete_backups, delete_command, delete_rows, paths, wording  # noqa: E402
from agentcake.storage_config import SETTINGS  # noqa: E402

BUSY_TEXT = "database is locked"  # SQLite's words for SQLITE_BUSY
FULL = "delete_not_rewritten"  # what is said when the disk had no room for VACUUM's copy
OUT_OF_REACH = "no folder is out of reach on Windows (no POSIX modes), nor to root"


def refused(path):
    """open()'s refusal of path: on Windows also of a file another program holds (the C runtime's EACCES)."""
    return PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)


def sqlite_error(kind, words, code):
    """An sqlite3 error as the module raises it: its words, and SQLite's result code."""
    error = kind(words)
    error.sqlite_errorcode = code
    return error


class StoppedBeforeDeleting(Planted):
    def test_settings_another_program_holds_stop_the_deletion_before_it_starts(self):
        refusal = refused(paths.config_file())
        with mock.patch.object(delete_command, "load_cfg", side_effect=refusal):
            code, out = run("--session", self.gone)
        self.assertEqual((code, out.strip()), (1, wording.text("delete_not_started_error", error=refusal)))
        self.assertIn(repr(paths.config_file()), out)
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        self.assert_gone_everywhere()

    def test_a_dry_run_whose_settings_another_program_holds_says_so(self):
        refusal = refused(paths.config_file())
        with mock.patch.object(delete_command, "load_cfg", side_effect=refusal):
            code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual((code, out.strip()), (1, wording.text("delete_preview_error", error=refusal)))

    def test_settings_an_editor_is_halfway_through_saving_stop_it_with_a_sentence(self):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            f.write('{"port": 7979,')  # cut short after a comma
        for dry_run in ((), ("--dry-run",)):
            with self.subTest(dry_run=dry_run):
                said = run("--session", self.gone, *dry_run)
                self.assertEqual(said, (1, wording.text(
                    "settings_not_json", file=paths.tilde(paths.config_file()), line=1, column=15,
                    error="Expecting property name enclosed in double quotes") + "\n"))  # json's words for it
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")

    def test_a_dry_run_that_finds_the_database_busy_says_it_is_in_use(self):
        busy = sqlite_error(sqlite3.OperationalError, BUSY_TEXT, sqlite3.SQLITE_BUSY)
        with mock.patch.object(delete, "preview", side_effect=busy):
            code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual((code, out.strip()),
                         (1, wording.text("delete_preview_in_use", file=paths.tilde(paths.db_file()))))

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, OUT_OF_REACH)
    def test_a_dry_run_that_cannot_read_cake_log_names_it(self):
        os.chmod(paths.log_file(), 0)
        self.addCleanup(os.chmod, paths.log_file(), 0o600)
        code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual((code, out.strip()),
                         (1, wording.text("delete_preview_error", error=refused(paths.log_file()))))

    def test_a_dry_run_says_a_backup_it_cannot_read_is_unchecked(self):
        refusal = refused(self.backup)
        with mock.patch.object(delete_backups, "_is_database", side_effect=refusal):
            code, out = run("--session", self.gone, "--dry-run")
        name = os.path.relpath(self.backup, self.home).replace(os.sep, "/")
        self.assertEqual(code, 1, out)
        self.assertEqual(out.strip().splitlines()[-1], wording.text("delete_preview_backup_failed", file=name,
                                                                    error=refusal))

    def test_a_dry_run_whose_answer_cannot_be_printed_is_not_said_to_have_failed(self):
        with mock.patch.object(delete_command, "report", side_effect=OSError(errno.EPIPE, "Broken pipe")), \
                contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(OSError):
            delete_command.run([self.gone], dry_run=True)
        self.assertEqual(out.getvalue(), "")

    def test_a_dry_run_that_meets_another_error_says_it_in_its_own_words(self):
        error = sqlite3.OperationalError("disk I/O error")
        with mock.patch.object(delete, "preview", side_effect=error):
            code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual((code, out.strip()), (1, wording.text(
            "delete_preview_error", error=f"{paths.tilde(paths.db_file())}: disk I/O error")))


class NotRewritten(Planted):
    """What the command says of a file VACUUM could not rewrite: the deletion is done, its traces may stay in the
    file's free space until the command runs again."""

    def said_when(self, error, code):
        """The lines `agentcake delete` prints when VACUUM fails with SQLite's error and code, in the database and in
        its backup."""
        failed = {"vacuumed": False, "log_cleared": True, "error": error, "error_code": code}
        with mock.patch.object(delete_rows, "rewrite", return_value=failed):
            exit_code, out = run("--session", self.gone)
        self.assertEqual(exit_code, 1, out)
        return out.strip().splitlines()

    def assert_said(self, entry, error, code):
        said = self.said_when(error, code)
        for name in (paths.tilde(paths.db_file()), os.path.relpath(self.backup, self.home).replace(os.sep, "/")):
            if entry != FULL:
                self.assertNotIn(wording.text(FULL, file=name, error=error), said, "only a full disk asks for space")
            self.assertIn(wording.text(entry, file=name, error=error), said)
        if entry != FULL:
            self.assertFalse([line for line in said if "disk space" in line], said)
        return said

    def test_a_file_in_use_is_said_and_no_disk_space_asked_for(self):
        said = self.assert_said("delete_not_rewritten_in_use", BUSY_TEXT, sqlite3.SQLITE_BUSY)
        self.assertFalse([line for line in said if "another program" in line], "another deletion holds it the same way")

    def test_a_full_disk_asks_for_disk_space(self):
        self.assert_said(FULL, "database or disk is full", sqlite3.SQLITE_FULL)

    def test_any_other_error_is_said_in_its_own_words(self):
        self.assert_said("delete_not_rewritten_error", "attempt to write a readonly database", sqlite3.SQLITE_READONLY)

    def test_rewrite_gives_sqlites_code_of_a_vacuum_another_writer_kept_out(self):
        writer = sqlite3.connect(paths.db_file(), timeout=0)  # a database browser with changes not saved yet
        self.addCleanup(writer.close)
        con = sqlite3.connect(paths.db_file(), timeout=0)
        self.addCleanup(con.close)
        writer.execute("BEGIN IMMEDIATE")
        outcome = delete_rows.rewrite(con)
        self.assertEqual((outcome["vacuumed"], outcome["error"]), (False, BUSY_TEXT))
        self.assertEqual(outcome["error_code"] & delete_command.SQLITE_PRIMARY, sqlite3.SQLITE_BUSY)
        writer.rollback()
        self.assertEqual(delete_rows.rewrite(con), {"vacuumed": True, "log_cleared": True, "error": None,
                                                    "error_code": None, "wal_error": None, "wal_error_code": None})


class Failing:
    """A connection whose statements named in failures raise their error; the others run on con."""

    def __init__(self, con, failures):
        self.con, self.failures = con, failures

    def execute(self, sql, *args):
        if sql in self.failures:
            raise self.failures[sql]
        return self.con.execute(sql, *args)


class Rewrite(unittest.TestCase):
    VACUUM, CHECKPOINT = "VACUUM", "PRAGMA wal_checkpoint(TRUNCATE)"  # what delete_rows.rewrite runs

    def rewrite(self, **failures):
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        return delete_rows.rewrite(Failing(con, {getattr(self, name): error for name, error in failures.items()}))

    def test_vacuum_failing_on_a_damaged_file_says_why(self):
        damaged = sqlite_error(sqlite3.DatabaseError, "database disk image is malformed", sqlite3.SQLITE_CORRUPT)
        self.assertEqual(self.rewrite(VACUUM=damaged), {
            "vacuumed": False, "log_cleared": True, "error": str(damaged), "error_code": sqlite3.SQLITE_CORRUPT,
            "wal_error": None, "wal_error_code": None})

    def test_a_checkpoint_failing_after_vacuum_keeps_what_vacuum_said(self):
        busy = sqlite_error(sqlite3.OperationalError, BUSY_TEXT, sqlite3.SQLITE_BUSY)
        locked = sqlite_error(sqlite3.OperationalError, "database table is locked", sqlite3.SQLITE_LOCKED)
        self.assertEqual(self.rewrite(VACUUM=busy, CHECKPOINT=locked), {
            "vacuumed": False, "log_cleared": False, "error": BUSY_TEXT, "error_code": sqlite3.SQLITE_BUSY,
            "wal_error": str(locked), "wal_error_code": sqlite3.SQLITE_LOCKED})

    def test_a_checkpoint_failing_on_its_own_keeps_its_own_words(self):
        failed = sqlite_error(sqlite3.OperationalError, "disk I/O error", sqlite3.SQLITE_IOERR)
        self.assertEqual(self.rewrite(CHECKPOINT=failed), {
            "vacuumed": True, "log_cleared": False, "error": None, "error_code": None, "wal_error": str(failed),
            "wal_error_code": sqlite3.SQLITE_IOERR})


class LogNotEmptied(Planted):
    """What the command says of a write-ahead log that the checkpoint after VACUUM could not empty."""

    def said_when(self, error, code):
        outcome = {"vacuumed": True, "log_cleared": False, "error": None, "error_code": None, "wal_error": error,
                   "wal_error_code": code}
        with mock.patch.object(delete_rows, "rewrite", return_value=outcome):
            exit_code, out = run("--session", self.gone)
        self.assertEqual(exit_code, 1, out)
        return out.strip().splitlines()

    def test_a_checkpoint_error_is_said_in_its_own_words_not_as_a_reader(self):
        said, name = self.said_when("disk I/O error", sqlite3.SQLITE_IOERR), paths.tilde(paths.db_file())
        self.assertIn(wording.text("delete_wal_failed", file=name, error="disk I/O error"), said)
        self.assertNotIn(wording.text("delete_wal_busy", file=name), said)

    def test_a_log_a_reader_kept_is_said_so(self):
        for words, code in ((BUSY_TEXT, sqlite3.SQLITE_BUSY), ("database table is locked", sqlite3.SQLITE_LOCKED)):
            with self.subTest(code=code):
                self.assertIn(wording.text("delete_wal_busy", file=paths.tilde(paths.db_file())),
                              self.said_when(words, code))


class AnswerNotPrinted(Planted):
    def test_a_deletion_whose_answer_cannot_be_printed_is_not_said_to_have_stopped(self):
        with mock.patch.object(delete_command, "report", side_effect=OSError(errno.EPIPE, "Broken pipe")), \
                contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(OSError):
            delete_command.run([self.gone], dry_run=False)
        self.assertEqual(out.getvalue(), "")
        self.assert_gone_everywhere()


class LogFolder(Planted):
    """A cake.log that is a folder. open() refuses a folder with IsADirectoryError on Linux and macOS, and with
    PermissionError on Windows, as it refuses a file another program holds: here it refuses it as Windows does."""

    def setUp(self):
        super().setUp()
        os.remove(paths.log_file())
        os.mkdir(paths.log_file())
        builtin_open = open

        def open_as_on_windows(path, *args, **kwargs):
            if os.path.isdir(path):
                raise refused(path)
            return builtin_open(path, *args, **kwargs)
        windows = mock.patch.object(delete, "open", open_as_on_windows, create=True)
        windows.start()
        self.addCleanup(windows.stop)

    def test_the_deletion_finishes_and_keeps_nothing_to_finish_later(self):
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        con = sqlite3.connect(paths.db_file())
        self.addCleanup(con.close)
        self.assertEqual(delete_rows.kept_ids(con), [])

    def test_the_dry_run_counts_no_lines(self):
        self.assertEqual(delete.preview([self.gone])["log_lines"], 0)


@unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, OUT_OF_REACH)
class OutOfReach(Planted):
    def out_of_reach(self, name):
        """Moves home's name into a folder of its own that no one may go through, linking name to it there; returns
        that folder."""
        outside = tempfile.mkdtemp(prefix="cake-out-of-reach-")
        self.addCleanup(shutil.rmtree, outside, True)
        locked = os.path.join(outside, "locked")
        os.mkdir(locked)
        os.replace(os.path.join(self.home, name), os.path.join(locked, name))
        os.symlink(os.path.join(locked, name), os.path.join(self.home, name))
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o700)  # cleanups run last added first: before the folder is removed
        return locked

    def test_backups_out_of_reach_are_said_and_cleaned_by_the_next_run(self):
        locked = self.out_of_reach(SETTINGS["backup_dir"])
        code, out = run("--session", self.gone)
        self.assertEqual(code, 1, out)
        refusal = refused(os.path.join(self.home, SETTINGS["backup_dir"]))
        self.assertIn(wording.text("delete_backup_failed", file=SETTINGS["backup_dir"], error=refusal), out)
        os.chmod(locked, 0o700)
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        self.assert_gone_everywhere()

    def test_cake_log_out_of_reach_is_said_and_cleaned_by_the_next_run(self):
        locked = self.out_of_reach(os.path.basename(paths.log_file()))
        code, out = run("--session", self.gone)
        self.assertEqual(code, 1, out)
        self.assertIn(wording.text("delete_log_failed", log=paths.tilde(paths.log_file()),
                                   error=refused(paths.log_file())), out)
        os.chmod(locked, 0o700)
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        self.assert_gone_everywhere()


if __name__ == "__main__":
    unittest.main()
