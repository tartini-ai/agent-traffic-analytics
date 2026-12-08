"""`agentcake delete` and POST /api/delete: agentcake/delete_command.py, api/deletion.py, routes.py.

    python3 -I -m unittest discover -s tests -p test_delete_command.py -v      (from the AgentCake folder)

The command deletes in its own process when no cake runs on the data folder, and asks the running cake otherwise (a
real `agentcake serve` here, whose output goes to cake.log as `agentcake start` sets it up); --session and --visitor
name the same rows; --dry-run changes nothing; ids cake never makes, and a pid file of a live process that does not
answer, stop it (on Windows too, where the process is opened, not signalled). The endpoint deletes only for this
computer's own pages, and only the local listener has it. A file another program is using (Windows' sharing
violation, SQLite's busy database) is named, with what to do, and a second run finishes the deletion.
"""
import errno
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from http import HTTPStatus
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_server import START_TIMEOUT_S, free_port  # noqa: E402
from delete_fixtures import ROOT, Planted, chunk_texts, every_cell, http_status, read_text, run, wait_for  # noqa: E402
from test_owner_lock import owned_elsewhere, waits_in_no_time  # noqa: E402
from test_processes_start import SHARING_VIOLATION  # noqa: E402
from winapi_stand_in import RUNNING, Winapi  # noqa: E402
from agentcake import cli, config, delete_command, paths, processes, routes, store, streams, wording  # noqa: E402
from agentcake import replay_chunks  # noqa: E402
from agentcake.api import answers, deletion  # noqa: E402
from agentcake.responses import Request  # noqa: E402

class DeleteCommand(Planted):
    def test_session_and_visitor_name_the_same_rows(self):
        code, out = run("--visitor", self.gone)
        self.assertEqual(code, 0, out)
        self.assert_gone_everywhere()
        self.assert_kept_as_before()
        code, out = run("--session", self.gone)
        self.assertEqual(code, 1, "nothing is left under that id")
        self.assertIn(self.gone, out)

    def test_a_dry_run_changes_nothing(self):
        before = (every_cell(paths.db_file()), chunk_texts(self.home), read_text(paths.log_file()))
        code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("would delete", out)
        self.assertEqual((every_cell(paths.db_file()), chunk_texts(self.home), read_text(paths.log_file())), before)

    def test_ids_cake_never_makes_are_refused(self):
        for bad in ("../x", "a b", "x" * 41, ""):
            code, out = run("--session", bad)
            self.assertEqual(code, cli.EXIT_USAGE, bad)
        self.assertEqual(run()[0], cli.EXIT_USAGE, "an id is needed")
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")

    def test_a_running_cake_is_asked_to_delete(self):
        answer = {"sessions": [{"id": self.gone, "found": True, "rows": {"sessions": 1}, "chunks": 3, "chunk_bytes": 99}],
                  "reclaim": None, "database": {"vacuumed": True, "log_cleared": True}, "backups": [], "log_lines": 0}
        with mock.patch("agentcake.daemon.running", return_value={"home": self.home}), \
                mock.patch("agentcake.delete_command.ask_running_cake", return_value=answer) as ask:
            code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        ask.assert_called_once()
        self.assertIn(self.gone, every_cell(paths.db_file()), "the running cake deletes, not this process")

    def test_the_cake_asked_is_the_one_checked(self):
        """The settings are read once: a port changed meanwhile would send the request to another folder's cake."""
        checked = []

        def running(c=None):
            checked.append(c)
            return {"home": self.home}
        deleted = {"id": self.gone, "found": True, "rows": {"sessions": 1}, "chunks": 3, "chunk_bytes": 99}
        answer = {"sessions": [deleted], "reclaim": None, "database": {"vacuumed": True, "log_cleared": True},
                  "backups": [], "log_lines": 0}
        with mock.patch("agentcake.daemon.running", side_effect=running), \
                mock.patch("agentcake.delete_command.ask_running_cake", return_value=answer) as ask:
            run("--session", self.gone)
        self.assertEqual(len(checked), 1)
        self.assertIsNotNone(checked[0], "the health check read the settings again")
        self.assertEqual(ask.call_args.args[0], config.base_url(checked[0]))

    def test_a_pid_file_of_a_live_process_that_does_not_answer_stops_the_command(self):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        code, out = run("--session", self.gone)
        self.assertEqual(code, 1)
        self.assertIn(str(os.getpid()), out)
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")
        look = "Get-CimInstance Win32_Process" if os.name == "nt" else f"ps -p {os.getpid()} -o command="
        self.assertIn(look, out, "how to see what the process is: it may be another program by now")

    def test_a_process_that_owns_the_data_folder_stops_the_command_and_is_named(self):
        with owned_elsewhere() as holder, waits_in_no_time():
            code, out = run("--session", self.gone)
        self.assertEqual(code, 1)
        self.assertIn(f"process {holder.pid} is using the data folder {paths.tilde(self.home)}", out)
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")

    def test_a_dry_run_reads_at_once_while_another_process_owns_the_data_folder(self):
        """The running cake owns the folder and has set the database up: a dry run only reads it."""
        with owned_elsewhere(), mock.patch("agentcake.locks.sleep", side_effect=AssertionError("waited")):
            code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual(code, 0, out)
        self.assertIn("would delete", out)

    def test_a_dry_run_that_must_set_up_an_older_database_waits_for_the_owner_then_names_it(self):
        """Setting up a database an older cake made writes it: while another process owns the folder, the dry run
        waits for it, then stops and names it, the database as it was."""
        con = sqlite3.connect(paths.db_file())
        try:
            con.execute("PRAGMA user_version = 0")  # as a cake before this schema leaves it
        finally:
            con.close()
        before = every_cell(paths.db_file())
        with owned_elsewhere() as holder, waits_in_no_time():
            code, out = run("--session", self.gone, "--dry-run")
        self.assertEqual(code, 1, out)
        self.assertIn(f"process {holder.pid} is using the data folder {paths.tilde(self.home)}", out)
        con = sqlite3.connect(paths.db_file())
        try:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 0, "not set up")
        finally:
            con.close()
        self.assertEqual(every_cell(paths.db_file()), before)

    def test_on_windows_that_message_says_how_to_see_the_process_there(self):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write("4242")
        with mock.patch.object(paths, "windows", return_value=True), \
                mock.patch.object(processes, "_windows_calls", return_value=Winapi({4242: RUNNING})):
            code, out = run("--session", self.gone)
        self.assertEqual(code, 1)
        self.assertIn('(Get-CimInstance Win32_Process -Filter "ProcessId=4242").CommandLine', out)
        self.assertNotIn("ps -p", out)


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
        refused = PermissionError(errno.EACCES, os.strerror(errno.EACCES), "hour.bin")  # its permissions, not a program
        self.assertEqual(delete_command.could_not_change(refused), wording.text("delete_file_error", error=refused))
        nameless = self.in_use(OSError)  # an error that names no file names none
        self.assertEqual(delete_command.could_not_change(nameless), wording.text("delete_file_error", error=nameless))

    def test_a_database_error_that_is_not_another_writer_names_the_database_with_its_words(self):
        error = sqlite3.OperationalError("attempt to write a readonly database")
        self.assertEqual(delete_command.could_not_change(error), wording.text(
            "delete_file_error", error=f"{paths.tilde(paths.db_file())}: attempt to write a readonly database"))


class DeleteWhileRunning(Planted):
    """A real `agentcake serve` on a free port, its output appended to cake.log as `agentcake start` sets it up: the
    command asks it, and it deletes while it runs (the settings page's way too)."""

    def test_the_running_cake_deletes_and_keeps_running(self):
        port = str(free_port())
        os.environ["CAKE_PORT"] = port  # restored by Planted's patch of os.environ
        config.save_user(lists_auto_update=False)  # a test never goes online (agentcake/updates.py)
        command = [sys.executable, "-I", os.path.join(ROOT, "agentcake", "__main__.py"), "serve"]
        with open(paths.log_file(), "a", encoding="utf-8") as log:
            server = subprocess.Popen(command, env=dict(os.environ), stdout=log, stderr=log)
        self.addCleanup(server.wait, START_TIMEOUT_S)
        self.addCleanup(server.terminate)
        base = f"http://127.0.0.1:{port}"
        wait_for(lambda: http_status(base + "/api/health") == HTTPStatus.OK)
        inode = os.stat(paths.log_file()).st_ino
        code, out = run("--session", self.gone)
        self.assertEqual(code, 0, out)
        self.assertEqual(http_status(base + "/api/health"), HTTPStatus.OK, "still running")
        for tag in (self.gone, self.gone_canary):
            self.assertNotIn(tag, every_cell(paths.db_file()))
            self.assertNotIn(tag, chunk_texts(self.home))
            self.assertNotIn(tag, every_cell(self.backup))
        log = read_text(paths.log_file())
        self.assertNotIn(self.gone, log)
        self.assertIn(f"note {self.kept}", log)
        self.assertIn("serving", log.split("end\n", 1)[1], "the server's own line, written after the planted ones")
        self.assertEqual(os.stat(paths.log_file()).st_ino, inode, "the server still writes to the same file")
        con = store.db()
        try:
            self.assertEqual(list(streams.read_events(con, self.kept)), self.kept_events)
        finally:
            con.close()


class DeleteEndpoint(Planted):
    def post(self, body, **headers):
        port = os.environ["CAKE_PORT"]
        sent = {"Host": f"127.0.0.1:{port}", "Content-Type": "application/json", **headers}
        return deletion.view(Request("/api/delete", {}, sent, json.dumps(body).encode()))

    def test_this_computers_page_deletes(self):
        port = os.environ["CAKE_PORT"]
        answer = self.post({"sessions": [self.gone]}, Origin=f"http://localhost:{port}")
        self.assertEqual(answer.status, HTTPStatus.OK, answer.body)
        self.assertEqual(json.loads(answer.body)["sessions"][0]["found"], True)
        self.assert_gone_everywhere()

    def test_the_replay_page_deletes_the_visit_it_shows(self):
        port = os.environ["CAKE_PORT"]
        answer = self.post({"visit": self.gone}, Origin=f"http://127.0.0.1:{port}")
        self.assertEqual(answer.status, HTTPStatus.OK, answer.body)
        self.assertEqual([(s["id"], s["found"]) for s in json.loads(answer.body)["sessions"]], [(self.gone, True)])
        self.assert_gone_everywhere()

    def test_the_settings_page_deletes_everything_at_once(self):
        # the settings page's "Delete all data", after its Dialog: every session in the database, each as thoroughly as one
        port = os.environ["CAKE_PORT"]
        answer = self.post({"all": True}, Origin=f"http://127.0.0.1:{port}")
        self.assertEqual(answer.status, HTTPStatus.OK, answer.body)
        self.assertEqual(sorted(s["id"] for s in json.loads(answer.body)["sessions"]), sorted([self.gone, self.kept]))
        self.assert_gone_everywhere()
        for tag in (self.kept, self.kept_canary):
            self.assertNotIn(tag, every_cell(paths.db_file()))
        self.assertEqual(json.loads(self.post({"all": True}).body)["sessions"], [], "nothing left: nothing to do")

    def test_anything_else_is_refused_and_nothing_is_deleted(self):
        port = os.environ["CAKE_PORT"]
        refused = [(self.post({"sessions": [self.gone]}, Origin="https://evil.example"), HTTPStatus.FORBIDDEN),
                   (self.post({"sessions": [self.gone]}, Host=f"evil.example:{port}"), HTTPStatus.FORBIDDEN),
                   (self.post({"sessions": [self.gone]}, **{"Content-Type": "text/plain"}), HTTPStatus.UNSUPPORTED_MEDIA_TYPE),
                   (self.post({"sessions": ["../x"]}), HTTPStatus.BAD_REQUEST),
                   (self.post({"sessions": []}), HTTPStatus.BAD_REQUEST),
                   (self.post(["not", "an", "object"]), HTTPStatus.BAD_REQUEST),
                   (self.post({"all": "yes"}), HTTPStatus.BAD_REQUEST),
                   (self.post({"all": True, "sessions": [self.gone]}), HTTPStatus.BAD_REQUEST),
                   (self.post({"visit": [self.gone]}), HTTPStatus.BAD_REQUEST),
                   (self.post({"visit": "../x"}), HTTPStatus.BAD_REQUEST),
                   (self.post({"visit": self.gone, "sessions": [self.gone]}), HTTPStatus.BAD_REQUEST)]
        for answer, status in refused:
            self.assertEqual(answer.status, status, answer.body)
            self.assertIn("error", json.loads(answer.body))
        self.assertIn(self.gone, every_cell(paths.db_file()))

    def test_only_the_local_listener_has_it(self):
        self.assertIs(routes.resolve(routes.LOCAL, "POST", "/api/delete"), deletion.view)
        self.assertIsNone(routes.resolve(routes.PUBLIC, "POST", "/api/delete"))
        self.assertIs(routes.resolve(routes.LOCAL, "GET", "/api/delete"), answers.no_route)  # a JSON 404


class LivePid(unittest.TestCase):
    """Whether cake.pid names a live process: then `delete` asks the cake, or stops, instead of writing itself."""

    def setUp(self):
        home = tempfile.mkdtemp(prefix="agentcake-delete-pid-")
        self.addCleanup(shutil.rmtree, home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": home})
        patch.start()
        self.addCleanup(patch.stop)

    def naming(self, content):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(content)

    def test_on_windows_the_process_is_opened_never_signalled(self):
        """os.kill(pid, 0) sends a Ctrl+C on Windows."""
        calls = Winapi({4242: RUNNING})
        with mock.patch.object(paths, "windows", return_value=True), \
                mock.patch.object(processes, "_windows_calls", return_value=calls), \
                mock.patch("os.kill", side_effect=AssertionError("a signal on Windows")):
            self.naming("4242")
            self.assertEqual(delete_command._live_pid(), 4242)
            self.naming("4243")
            self.assertIsNone(delete_command._live_pid())
        self.assertTrue(calls.all_closed())

    def test_a_pid_file_that_names_a_process_group_names_no_live_process(self):
        with mock.patch("os.kill", side_effect=AssertionError("a process group was signalled")):
            for content in ("0", "-1"):
                self.naming(content)
                self.assertIsNone(delete_command._live_pid(), content)


class Report(unittest.TestCase):
    def printed(self, result):
        with mock.patch("builtins.print") as said:
            code = delete_command.report(result)
        return code, [call.args[0] for call in said.call_args_list]

    def test_a_backup_that_could_not_be_cleaned_and_a_log_that_could_not_be_rewritten_say_so(self):
        result = {"sessions": [{"id": "a1", "found": True, "rows": {"sessions": 1}, "chunks": 0, "chunk_bytes": 0}],
                  "reclaim": None, "database": {"vacuumed": True, "log_cleared": True, "error": None},
                  "backups": [{"file": "backups/cake-1.db", "rows": 0, "cleaned": False, "vacuumed": False,
                               "log_cleared": False, "error": "database is locked"},
                              {"file": "backups/cake-2.db", "rows": 4, "cleaned": True, "vacuumed": True,
                               "log_cleared": True, "error": None}],
                  "log_lines": 0, "log_error": "Permission denied"}
        code, lines = self.printed(result)
        self.assertEqual(code, 1)
        self.assertIn(wording.text("delete_backup_failed", file="backups/cake-1.db", error="database is locked"), lines)
        self.assertIn(wording.text("delete_log_failed", log=paths.tilde(paths.log_file()), error="Permission denied"), lines)
        self.assertFalse(any("cake-2.db" in line for line in lines[2:]), "a cleaned backup prints no warning")

    def test_a_run_that_finds_nothing_here_still_says_what_it_could_not_clean(self):
        """Running a deletion again once its sessions are gone from the database: it finds nothing there (and ends
        with 1), and still names the backup and the log it could not clean."""
        result = {"sessions": [{"id": "a1", "found": False, "rows": {}, "chunks": 0, "chunk_bytes": 0}],
                  "reclaim": None, "database": {"vacuumed": True, "log_cleared": True, "error": None},
                  "backups": [{"file": "backups/cake-1.db", "rows": 0, "cleaned": False, "vacuumed": False,
                               "log_cleared": False, "error": "database is locked"}],
                  "log_lines": 0, "log_error": "Permission denied"}
        code, lines = self.printed(result)
        self.assertEqual(code, 1)
        self.assertIn(wording.text("delete_backup_failed", file="backups/cake-1.db", error="database is locked"), lines)
        self.assertIn(wording.text("delete_log_failed", log=paths.tilde(paths.log_file()), error="Permission denied"), lines)


if __name__ == "__main__":
    unittest.main()
