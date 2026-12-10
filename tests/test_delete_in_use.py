"""`agentcake delete` in its own process, stopped at a file it cannot change: agentcake/delete_command.py.

    python3 -I -m unittest discover -s tests -p test_delete_in_use.py -v      (from the AgentCake folder)

With no cake running, the command deletes in its own process. A file another program is using (Windows' sharing
violation, SQLite's busy database) is named, with what to do, and a second run finishes the deletion; one that finds
nothing left under the id but finishes what an earlier run left says so, with exit code 0. On Windows a file whose
opening was refused without Windows' own code (the C runtime's EACCES) is named as in use or read-only; any other
refusal is said in the error's own words. Moved from test_delete_command.py, which had passed 400 lines. A database
file damaged on the disk is named with SQLite's words, as any other database error is (Claude's review of job W1: only
an OperationalError was caught, and a damaged one went out as a traceback). A dry run stopped by the same file says so
in the error's own words, with nothing to finish, where it went out as a traceback (Claude's check of that review).
One that SQLite itself finds damaged, or no database at all (SQLITE_CORRUPT, SQLITE_NOTADB), says how to go on, in a
run and in a dry run: a copy from a backup in its place, else the data folder deleted, with all its data. "When that
is fixed" named no way to fix it (the same check). A copy put in its place beside the database's write-ahead log had
SQLite write that log into the copy at its next opening: the stop command, then the log and its index deleted, come
first (Claude's check of job W1, round 8). The running cake's own error with SQLite's words for such a file says the
same (the same check): it had said to fix the problem it names. A dry run stopped by a file another program is using
names it and what to do, where "when that is fixed" said neither (the same check).
"""
import errno
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from delete_fixtures import Planted, every_cell, run  # noqa: E402
from test_processes_start import SHARING_VIOLATION  # noqa: E402
from test_next_steps import POLL_S, Answers, ThisFoldersCake, matches  # noqa: E402
from agentcake import delete_command, paths, wording  # noqa: E402
from agentcake import replay_chunks, space  # noqa: E402


class FileInUse(Planted):
    """With no cake running, the command deletes in its own process, and a file it must change may be in another
    program's hands: a chunk file a virus scan, a backup or sync tool holds open on Windows, or the database a
    database browser is writing to. It says which file and what to do, and a second run finishes what is left."""

    def test_a_chunk_file_another_program_has_open_on_windows_is_named(self):
        refused, real_open = [], open

        def opening(file, mode="r", *args, **kwargs):  # Windows' answer while another program holds the file
            if "+" in mode and os.path.commonpath([file, replay_chunks.replay_dir()]) == replay_chunks.replay_dir():
                refused.append(file)
                error = PermissionError(errno.EACCES, "The process cannot access the file because it is being used "
                                        "by another process", file)
                error.winerror = SHARING_VIOLATION
                raise error
            return real_open(file, mode, *args, **kwargs)
        with mock.patch("agentcake.delete.open", side_effect=opening, create=True):
            code, out = run("--session", self.gone)
        self.assertEqual((code, out.strip()), (1, wording.text("delete_file_in_use", file=paths.tilde(refused[0]))))
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted yet")
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_a_database_another_program_is_writing_to_is_named(self):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"db_timeout_s": 0}, f)  # its wait for the other writer, at once
        writer = sqlite3.connect(paths.db_file(), timeout=0)
        self.addCleanup(writer.close)
        writer.execute("BEGIN IMMEDIATE")  # a database browser with changes not saved yet
        code, out = run("--session", self.gone)
        named = wording.text("delete_file_in_use", file=paths.tilde(paths.db_file()))
        self.assertEqual((code, out.strip()), (1, named))
        writer.rollback()
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        self.assert_gone_everywhere()
        self.assert_kept_as_before()

    def test_a_run_that_finishes_what_an_earlier_one_left_says_so(self):
        """The rows go first: a file another program has open can stop the deletion after them (here as the replay
        space is given back). The next run finds no rows under the id, finishes the rest, and says that it finished."""
        held = PermissionError(errno.EACCES, "The process cannot access the file because it is being used by another "
                               "process", os.path.join(replay_chunks.replay_dir(), "held.bin"))
        held.winerror = SHARING_VIOLATION
        refusals, really_reclaim = [held], space.reclaim_if_due

        def reclaim(*args, **kwargs):
            if refusals:
                raise refusals.pop()
            return really_reclaim(*args, **kwargs)
        with mock.patch.object(space, "reclaim_if_due", side_effect=reclaim):
            first, second = run("--session", self.gone), run("--session", self.gone)
        self.assertEqual((first[0], first[1].strip()), (1, wording.text("delete_file_in_use",
                                                                         file=paths.tilde(held.filename))))
        self.assertEqual(second[0], 0, second[1])
        self.assertIn(wording.text("delete_finished", id=self.gone), second[1].splitlines())
        self.assertNotIn(wording.text("delete_nothing", id=self.gone), second[1].splitlines())
        self.assert_gone_everywhere()
        self.assert_kept_as_before()


    def test_a_dry_run_stopped_by_a_file_says_so_in_its_words(self):
        """A dry run reads the same files: a damaged database or a file it may not open is said, never a traceback,
        and as a look that changed nothing, not as a deletion left to finish."""
        denied = PermissionError(errno.EACCES, "Permission denied", paths.db_file())
        io_error = sqlite3.DatabaseError("disk I/O error")
        for error, said in ((io_error, f"{paths.tilde(paths.db_file())}: disk I/O error"), (denied, str(denied))):
            with self.subTest(error=error), mock.patch.object(delete_command.delete, "preview", side_effect=error):
                code, out = run("--session", self.gone, "--dry-run")
                self.assertEqual((code, out.strip()), (1, wording.text("delete_preview_error", error=said)))

    def test_a_database_error_without_sqlites_own_code_is_named_with_its_words(self):
        error = sqlite3.DatabaseError("disk I/O error")  # one Python's sqlite3 made, not SQLite: it has no code
        with mock.patch.object(delete_command.delete, "delete_sessions", side_effect=error):
            code, out = run("--session", self.gone)
        self.assertEqual((code, out.strip()), (1, wording.text(
            "delete_file_error", error=f"{paths.tilde(paths.db_file())}: disk I/O error")))

    def test_a_database_sqlite_finds_damaged_says_how_to_go_on(self):
        """cake.db's first page overwritten: SQLite's own SQLITE_NOTADB, in the run and in the dry run."""
        with open(paths.db_file(), "r+b") as f:
            f.write(b"no database any more " * 8)
        said = wording.text("delete_db_damaged", db=paths.tilde(paths.db_file()), error="file is not a database",
                            folder=paths.tilde(self.home), launcher=paths.launcher())
        for dry_run in ((), ("--dry-run",)):
            with self.subTest(dry_run=dry_run):
                self.assertEqual(run("--session", self.gone, *dry_run), (1, said + "\n"))


class DamagedUnderTheCake(Planted):
    """The running cake, asked to delete, finds its database damaged: its 500 gives SQLite's own words."""

    def setUp(self):
        super().setUp()
        self.cake = ThisFoldersCake(("127.0.0.1", 0), Answers)
        os.environ["CAKE_PORT"] = str(self.cake.server_address[1])  # restored by Planted's patch of os.environ
        threading.Thread(target=self.cake.serve_forever, kwargs={"poll_interval": POLL_S}, daemon=True).start()
        self.addCleanup(self.cake.server_close)
        self.addCleanup(self.cake.shutdown)

    def test_sqlites_words_for_a_damaged_file_say_how_to_go_on(self):
        for said in ("database disk image is malformed", "file is not a database",
                     'malformed database schema (x) - near "y": syntax error'):
            self.cake.deletion = (500, said)
            with self.subTest(said=said):
                self.assertEqual(run("--session", self.gone), (1, wording.text(
                    "delete_db_damaged", db=paths.tilde(paths.db_file()), error=said, folder=paths.tilde(self.home),
                    launcher=paths.launcher()) + "\n"))

    def test_words_that_only_hold_them_are_any_other_error_of_its_own(self):
        self.cake.deletion = (500, "cake.log: file is not a database")
        code, said = run("--session", self.gone)
        self.assertEqual(code, 1)
        self.assertTrue(matches(said.strip(), "delete_unfinished_remote"), said)


class CouldNotChange(unittest.TestCase):
    """delete_command.could_not_change(): which file another program is using, or the error's own words."""

    def setUp(self):
        home = tempfile.mkdtemp(prefix="cake-delete-words-")  # the paths named are a scratch folder's, never ~/.cake
        self.addCleanup(shutil.rmtree, home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": home})
        patch.start()
        self.addCleanup(patch.stop)

    def in_use(self, kind, *names):
        error = kind(errno.EACCES, "The process cannot access the file because it is being used by another process",
                     *names[:1])
        error.winerror = SHARING_VIOLATION
        if names[1:]:
            error.filename2 = names[1]
        return error

    def test_the_file_a_replace_could_not_replace_is_the_one_named(self):
        """os.replace(src, dst) names src first; the file another program has open is dst."""
        error = self.in_use(PermissionError, "chunks.tmp", os.path.join(paths.home(), "hour.bin"))
        self.assertEqual(delete_command.could_not_change(error),
                         wording.text("delete_file_in_use", file=paths.tilde(os.path.join(paths.home(), "hour.bin"))))

    def test_any_other_refusal_is_said_in_its_own_words(self):
        """On macOS and Linux EACCES is the file's permissions, not a program (on Windows, the test below)."""
        refused = PermissionError(errno.EACCES, os.strerror(errno.EACCES), "hour.bin")
        with mock.patch.object(paths, "windows", return_value=False):
            self.assertEqual(delete_command.could_not_change(refused), wording.text("delete_file_error", error=refused))
        nameless = self.in_use(OSError)  # an error that names no file names none
        self.assertEqual(delete_command.could_not_change(nameless), wording.text("delete_file_error", error=nameless))

    def test_on_windows_a_file_refused_without_windows_own_code_is_named_as_in_use_or_read_only(self):
        """Python's open() goes through the C runtime on Windows, which gives a file another program has open errno
        EACCES and drops Windows' own code (ERROR_SHARING_VIOLATION): in use, or read-only, it cannot tell which."""
        hour = os.path.join(paths.home(), "hour.bin")
        refused = PermissionError(errno.EACCES, os.strerror(errno.EACCES), hour)
        with mock.patch.object(paths, "windows", return_value=True):
            self.assertEqual(delete_command.could_not_change(refused),
                             wording.text("delete_file_denied", file=paths.tilde(hour)))

    def test_sqlites_code_for_a_damaged_page_says_how_to_go_on_too(self):
        damaged = sqlite3.DatabaseError("database disk image is malformed")
        damaged.sqlite_errorcode = sqlite3.SQLITE_CORRUPT
        said = delete_command.could_not_change(damaged)
        self.assertEqual(said, wording.text("delete_db_damaged", db=paths.tilde(paths.db_file()), error=damaged,
                                            folder=paths.tilde(paths.home()), launcher=paths.launcher()))
        stop, db = said.index(f" {paths.launcher()} stop "), paths.tilde(paths.db_file())
        self.assertLess(stop, said.index(f"{db}-wal"))  # the log SQLite would write into the copy, and its index
        self.assertLess(said.index(f"{db}-wal"), said.index(f"{db}-shm"))
        self.assertLess(said.index(f"{db}-shm"), said.index("in its place"))

    def test_a_dry_run_names_the_file_another_program_is_using_too(self):
        busy = sqlite3.OperationalError("database is locked")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
        hour = os.path.join(paths.home(), "hour.bin")
        for error, file in ((busy, paths.db_file()), (self.in_use(PermissionError, hour), hour)):
            with self.subTest(error=error):
                self.assertEqual(delete_command.could_not_change(error, *delete_command.PREVIEW),
                                 wording.text("delete_preview_in_use", file=paths.tilde(file)))

    def test_a_database_error_that_is_not_another_writer_names_the_database_with_its_words(self):
        error = sqlite3.OperationalError("attempt to write a readonly database")
        self.assertEqual(delete_command.could_not_change(error), wording.text(
            "delete_file_error", error=f"{paths.tilde(paths.db_file())}: attempt to write a readonly database"))


if __name__ == "__main__":
    unittest.main()
