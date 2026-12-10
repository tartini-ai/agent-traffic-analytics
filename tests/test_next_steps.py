"""What stop and delete say to do next where they stop short (agentcake/daemon.py, delete_command.py, processes.py):
what happened and what to do, in at most 5 sentences and 54 words as printed (tests/test_doctor_line_length.py's rule
for doctor's lines), so that doing it, then running the command again, gets past it.

A connection to the local page refused with a blocked error (doctor.connect's BLOCKED: EPERM, EACCES, ENETUNREACH)
comes from an AI tool's sandbox, a firewall (Linux's OUTPUT DROP gives EPERM) or no route to 127.0.0.1: stop and delete
name the remedy: the person's own terminal, and only where it is refused there too, 127.0.0.1 in the firewall; delete
says so in place of delete_unsure_running, whose look for another program or port does not apply there. The running
cake's answer to a deletion that is a server error (5xx: api/deletion.py answers 500 for an error after the rows'
commit too), or one lost or cut short on the way back, may follow a deletion done in part: delete says so, and that a
second run finishes it; a refusal (4xx) or a request that never went out whole deleted nothing, as delete says. A pid
file this account cannot read is to be made readable; one that holds no process ID is to be deleted when status finds
no cake, else to hold the id status shows. A pid file written on Windows with a byte order mark is read: Windows
PowerShell 5.1's > writes UTF-16 with one, Notepad can write UTF-8 with one. An AgentCake from before 0.6.5 that
cake.pid does not name is found on its port with lsof (macOS and Linux only: stop takes no answer on Windows for one of
those, as none ran there). On Windows a refusal of the server's own (not 409: one still starting, a server error) says
to stop again, and names taskkill should it refuse again: the server was asked, and answered as that id; a request
with no answer says to stop again, and names no taskkill, as the server may never have had it. On macOS and Linux a
process stop cannot tell is the server's after the wait is for the person to look at with ps: kill -9 for what it
shows to be AgentCake, else the pid file to delete (a second stop finds the page gone).

From Claude's review of job W1: a process that does not answer as AgentCake, but that the person's own look shows to
be AgentCake (still starting, busy, hung), is waited for, or found on its port, or ended (kill; taskkill on Windows),
and then the command runs again: deleting cake.pid had been the only step, and it left that server running with no
stop to find it. Another success or a redirect from the stop route is another program's answer, as a 409 is. Windows'
words for a blocked connection (WSAEACCES, 16 words) keep stop_blocked and delete_blocked within 54. A refusal names
taskkill as administrator too; the running cake's error says to fix what it names or to wait, and its refusal to run
the command again where another process refused (one that took the port since), else that it refuses again until what
it names is fixed (its own refusal holds: replay data that does not match its table, a check of that review). A server
another account started (root's, through sudo -E) is ended with sudo kill and the id stop has just checked: sudo with
the launcher read root's own data folder (sudo's defaults reset HOME and drop CAKE_HOME), said it was not running and
ended with 0 (a check of that review). A user name of two words, in both paths of a Windows launcher, adds two words to
each entry that names it: stop_blocked had 55 (the same check).

    python3 -I -m unittest discover -s tests -p test_next_steps.py -v      (from the AgentCake folder)
"""
import codecs
import contextlib
import errno
import http.server
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cake_server import POLL_S, free_port  # noqa: E402
from delete_fixtures import Planted, every_cell, run  # noqa: E402
from agentcake import daemon, delete_command, paths, processes  # noqa: E402
from agentcake.api import answers  # noqa: E402
from agentcake.config import base_url, load_cfg  # noqa: E402
from agentcake.wording import product, text  # noqa: E402

MAX_SENTENCES, MAX_WORDS = 5, 54  # tests/test_doctor_line_length.py's rule, as printed
BLOCKED = (PermissionError(errno.EPERM, os.strerror(errno.EPERM)),  # a sandbox, or a Linux firewall's OUTPUT DROP
           OSError(errno.ENETUNREACH, os.strerror(errno.ENETUNREACH)))  # no route: a namespace without loopback
NOT_A_PROCESS_ID = ("not a pid", "", "0", "-1", "4194304999999")
# Long values each entry is printed with: a .pyz's launcher, two words on macOS and Linux, five on Windows
# (PowerShell's call operator, and a user name of two words in both paths: a Python installed for this user only),
# and an error of the server's own words, a file's path among them
LAUNCHERS = {False: "/usr/local/bin/python3 /Users/someone/agentcake-0.6.5.pyz",
             True: "& 'C:\\Users\\Some One\\AppData\\Local\\Programs\\Python\\Python311\\python.exe' "
                   "'C:\\Users\\Some One\\Downloads\\agentcake-0.6.5.pyz'"}
VALUES = {"pid": 4194304, "port": 65535, "file": "~/.cake/cake.pid", "pid_file": "~/.cake/cake.pid",
          "base": "http://127.0.0.1:65535", "version": "0.6.4", "seconds": 10, "log": "~/.cake/cake.log",
          "folder": "~/.cake", "other": "/Volumes/Backup Disk/.cake", "db": "~/.cake/cake.db"}
NOT_SERVING = answers.words()["errors"]["stop_not_serving"].format(name=product()["name"])  # api/stop.py's 503
REFUSED_ON_WINDOWS = "No connection could be made because the target machine actively refused it"  # WSAECONNREFUSED
BLOCKED_ON_WINDOWS = "An attempt was made to access a socket in a way forbidden by its access permissions"  # WSAEACCES
FULL_ON_WINDOWS = "There is not enough space on the disk"  # ERROR_DISK_FULL
WIPE_REFUSED = ("The replay data at replays/2026-12/0001.chunk@4194304 doesn't match the chunks table for session "
                "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6. Nothing was deleted.")  # delete.WipeRefused's words
IN_USE_ON_WINDOWS = ("[WinError 32] The process cannot access the file because it is being used by another process: "
                     "'C:\\Users\\someone\\.cake\\replays\\2026-12\\0001.chunk'")
ERRORS = {"stop_blocked": os.strerror(errno.ENETUNREACH), "delete_blocked": os.strerror(errno.ENETUNREACH),
          "stop_pid_unreadable": os.strerror(errno.EACCES), "stop_not_allowed": os.strerror(errno.EPERM),
          "delete_unfinished_remote": "[Errno 28] No space left on device: '~/.cake/replays/2026-12/0001.chunk'",
          "stop_refused": NOT_SERVING, "stop_unanswered": REFUSED_ON_WINDOWS, "delete_refused_remote": WIPE_REFUSED,
          "start_pid_unwritten": os.strerror(errno.ENOSPC), "start_pid_not_handed_over": os.strerror(errno.ENOSPC),
          "delete_failed_remote": f"<urlopen error [Errno {errno.ECONNREFUSED}] {os.strerror(errno.ECONNREFUSED)}>",
          "delete_db_damaged": 'malformed database schema (x) - near "y": syntax error',  # a damaged schema's
          "delete_preview_error": f"[Errno {errno.EACCES}] {os.strerror(errno.EACCES)}: '~/.cake/cake.db'"}
ERRORS_ON_WINDOWS = {"stop_blocked": BLOCKED_ON_WINDOWS, "delete_blocked": BLOCKED_ON_WINDOWS,
                     "delete_unfinished_remote": IN_USE_ON_WINDOWS, "start_pid_unwritten": FULL_ON_WINDOWS,
                     "start_pid_not_handed_over": FULL_ON_WINDOWS,
                     "delete_failed_remote": f"<urlopen error [WinError 10061] {REFUSED_ON_WINDOWS}>"}
ENTRIES = ("stop_blocked", "delete_blocked", "stop_pid_unreadable", "stop_pid_invalid", "stop_older_running",
           "delete_unfinished_remote", "stop_unsure_running", "delete_unsure_running", "stop_refused",
           "stop_unanswered", "stop_exit_unknown", "stop_not_allowed", "stop_unconfirmed", "start_pid_unwritten",
           "start_pid_not_handed_over", "delete_failed_remote", "delete_unchecked", "delete_dry_run_older",
           "stop_other_folder", "delete_other_folder", "stop_unsure_denied", "delete_unsure_denied",
           "delete_db_damaged", "delete_preview_error", "delete_refused_remote", "stop_other_folder_held",
           "delete_preview_in_use")


def printed(call):
    """(exit code, what was printed) of a command's function."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = call()
    return code, out.getvalue().strip()


def sentences(said):
    return len(re.findall(r"\.(?:\s|$)", said))


def matches(said, entry):
    """Whether said is the copy entry as printed with any error words."""
    head, tail = text(entry, error="\0").split("\0")
    return said.startswith(head) and said.endswith(tail)


def no_signal():
    """os.kill that fails the test on any signal but 0, which only asks whether a process exists."""
    really_kill = os.kill

    def kill(pid, signum):
        if signum != 0:
            raise AssertionError(f"signal {signum} sent to process {pid}")
        return really_kill(pid, signum)
    return mock.patch("os.kill", side_effect=kill)


class Folder(unittest.TestCase):
    """A scratch CAKE_HOME, and CAKE_PORT where nothing listens."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-next-steps-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)

    def write_pid_file(self, content):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(content)


class StopBlocked(Folder):
    def test_a_sandboxs_remedy_and_a_firewalls_are_named_and_nothing_is_stopped(self):
        self.write_pid_file(str(os.getpid()))  # a live process: this test's own
        for refusal in BLOCKED:
            with self.subTest(refusal=refusal), no_signal(), \
                    mock.patch.object(daemon, "ask", side_effect=AssertionError("stop asked a page it cannot check")), \
                    mock.patch("socket.create_connection", side_effect=refusal):
                code, said = printed(daemon.stop)
                self.assertEqual((code, said), (1, text("stop_blocked", pid=os.getpid(), base=base_url(load_cfg()),
                                                        error=refusal.strerror, launcher=paths.launcher())))
                self.assertIn(f"{paths.launcher()} stop  in your own terminal", said)
                self.assertIn("If it says the same, allow 127.0.0.1 in your firewall or security software", said)
                self.assertTrue(os.path.exists(paths.pid_file()))


class DeleteBlocked(Planted):
    def test_a_sandboxs_remedy_and_a_firewalls_are_named_and_nothing_is_deleted(self):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))  # a live process: this test's own
        for refusal in BLOCKED:
            with self.subTest(refusal=refusal), mock.patch("socket.create_connection", side_effect=refusal):
                code, out = run("--session", self.gone)
                self.assertEqual((code, out.strip()), (1, text("delete_blocked", pid=os.getpid(),
                                                                base=base_url(load_cfg()), error=refusal.strerror)))
                self.assertIn("If it says the same, allow 127.0.0.1 in your firewall or security software", out)
                self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")


class ThisFoldersCake(http.server.ThreadingHTTPServer):
    """This folder's cake as its health tells it (ok, its id, this folder), whose answer to POST /api/delete the test
    sets: (status, its error's words), or (None, None) for none at all, the connection closed."""
    daemon_threads = True
    deletion = (None, None)


class Answers(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.answer(200, {"ok": True, "version": "0.6.5", "pid": os.getpid(), "home": paths.home()})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        status, said = self.server.deletion
        if status is not None:
            self.answer(status, {"error": said})

    def answer(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class DeleteUnfinished(Planted):
    """The running cake asked to delete: an error of its own (5xx), or an answer lost, may follow a deletion done in
    part; a refusal (4xx) follows none."""

    def setUp(self):
        super().setUp()
        self.cake = ThisFoldersCake(("127.0.0.1", 0), Answers)
        os.environ["CAKE_PORT"] = str(self.cake.server_address[1])  # restored by Planted's patch of os.environ
        threading.Thread(target=self.cake.serve_forever, kwargs={"poll_interval": POLL_S}, daemon=True).start()
        self.addCleanup(self.cake.server_close)
        self.addCleanup(self.cake.shutdown)

    def deleting(self, status, said):
        self.cake.deletion = (status, said)
        code, out = run("--session", self.gone)
        return code, out.strip()

    def test_a_server_error_or_a_lost_answer_says_part_may_be_done_and_a_second_run_finishes_it(self):
        for status, said in ((500, "database or disk is full"), (None, None)):
            with self.subTest(status=status):
                code, out = self.deleting(status, said)
                self.assertEqual(code, 1, out)
                self.assertTrue(matches(out, "delete_unfinished_remote"), out)
                self.assertIn(said or "", out)
                self.assertTrue(out.endswith("then run this command again to finish."), out)
        self.assertIn(self.gone, every_cell(paths.db_file()), "this process deleted nothing: the cake was asked")

    def test_a_refusal_by_another_process_since_says_that_nothing_was_deleted_and_to_run_it_again(self):
        checked, since = ({"ok": True, "version": "0.6.5", "pid": pid, "home": paths.home()}
                          for pid in (os.getpid(), os.getpid() + 1))
        with mock.patch.object(daemon, "running", side_effect=[checked, since]):
            code, said = self.deleting(409, "another process")
        self.assertEqual((code, said), (1, text("delete_failed_remote", error="another process")))
        self.assertTrue(said.startswith("Nothing was deleted") and said.endswith("Run this command again."), said)

    def test_a_refusal_of_the_cakes_own_says_that_it_refuses_again(self):
        """The cake asked still answers: a second run met the same refusal."""
        code, said = self.deleting(409, WIPE_REFUSED)
        self.assertEqual((code, said), (1, text("delete_refused_remote", error=WIPE_REFUSED)))
        self.assertNotIn("Run this command again", said)


class AskRunningCake(unittest.TestCase):
    def asked(self, failure):
        with mock.patch.object(daemon, "ask", side_effect=failure):
            delete_command.ask_running_cake("http://127.0.0.1:9", ["abc"], 1, 4242)

    def test_an_error_of_the_cakes_own_or_an_answer_lost_or_cut_short_may_follow_a_deletion(self):
        for failure in (daemon.ErrorAnswer(500, "database or disk is full"), daemon.ErrorAnswer(503, "HTTP 503"),
                        TimeoutError("timed out"), ConnectionResetError(errno.ECONNRESET, "reset"),
                        ConnectionError("IncompleteRead: IncompleteRead(3 bytes read, 9 more expected)")):
            with self.subTest(failure=failure), self.assertRaises(delete_command.DeleteUnfinished):
                self.asked(failure)

    def test_a_refusal_or_a_request_never_sent_whole_deleted_nothing(self):
        for failure in (daemon.ErrorAnswer(400, "bad"), daemon.ErrorAnswer(409, "another process"),
                        daemon.ErrorAnswer(202, "HTTP 202"),
                        urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, "refused")),
                        urllib.error.URLError(TimeoutError("timed out"))):
            with self.subTest(failure=failure), self.assertRaises(delete_command.DeleteFailed):
                self.asked(failure)


class PidFile(Folder):
    def test_one_this_account_cannot_read_is_to_be_made_readable(self):
        denied = PermissionError(errno.EACCES, os.strerror(errno.EACCES), paths.pid_file())
        with mock.patch.object(processes, "read_pid", side_effect=denied):
            code, said = printed(daemon.stop)
        self.assertEqual((code, said), (1, text("stop_pid_unreadable", file=paths.tilde(paths.pid_file()),
                                                error=os.strerror(errno.EACCES))))
        self.assertTrue(said.endswith("run this command again."), said)

    def test_one_that_holds_no_process_id_says_to_ask_status_and_signals_nothing(self):
        for content in NOT_A_PROCESS_ID:
            with self.subTest(content=content), no_signal():
                self.write_pid_file(content)
                code, said = printed(daemon.stop)
                self.assertEqual((code, said), (1, text("stop_pid_invalid", file=paths.tilde(paths.pid_file()),
                                                        launcher=paths.launcher())))
                self.assertIn(f"{paths.launcher()} status", said)
                self.assertTrue(os.path.exists(paths.pid_file()))

    def test_one_written_with_a_byte_order_mark_is_read(self):
        """Windows PowerShell 5.1's > and Out-File write UTF-16 with its byte order mark, and Notepad can write UTF-8
        with one: a pid written as stop_pid_invalid asks is read, a line end after it too."""
        for written in (codecs.BOM_UTF16_LE + "4242\r\n".encode("utf-16-le"),
                        codecs.BOM_UTF16_BE + "4242\r\n".encode("utf-16-be"), codecs.BOM_UTF8 + b"4242\r\n"):
            with self.subTest(written=written):
                with open(paths.pid_file(), "wb") as f:
                    f.write(written)
                self.assertEqual(processes.read_pid(paths.pid_file()), 4242)


class OlderOnWindows(Folder):
    def test_an_answer_without_an_id_is_no_older_servers_there(self):
        """No AgentCake before 0.6.5 ran on Windows: stop_older_running, with its ps, lsof and kill, is never printed
        there (test_wording.py leaves it out of its check of what Windows prints)."""
        self.write_pid_file("4242")
        older = {"ok": True, "version": "0.6.4", "home": paths.home()}
        with mock.patch.object(paths, "windows", return_value=True), \
                mock.patch.object(processes, "held", return_value=contextlib.nullcontext()), \
                mock.patch.object(processes, "alive", return_value=True), \
                mock.patch.object(processes, "denied", return_value=False), \
                mock.patch.object(daemon, "running", return_value=older), \
                mock.patch.object(daemon, "_stop_older", side_effect=AssertionError("an older server on Windows")):
            code, said = printed(daemon.stop)
            unsure = text("stop_unsure_running", pid=4242, pid_file=paths.tilde(paths.pid_file()),
                          port=load_cfg()["port"])
        self.assertEqual((code, said), (1, unsure))
        self.assertNotIn("lsof", said)
        self.assertIn("if it never answers, run  taskkill /PID 4242 /F . Then run this again.", said)


class StopOnWindows(Folder):
    """stop on Windows, where it asks the server that answers as cake.pid's id to stop (POST /api/stop)."""

    def stop(self, answer):
        """(exit code, what stop printed) where the request to stop meets answer: an exception ask() raises."""
        self.write_pid_file("4242")
        health = {"ok": True, "pid": 4242, "home": paths.home(), "version": "0.6.5"}
        with mock.patch.object(paths, "windows", return_value=True), \
                mock.patch.object(processes, "held", return_value=contextlib.nullcontext(True)), \
                mock.patch.object(processes, "alive", return_value=True), \
                mock.patch.object(processes, "denied", return_value=False), \
                mock.patch.object(processes, "wait_exit", return_value=False), \
                mock.patch("os.kill", side_effect=AssertionError("a signal on Windows")), \
                mock.patch.object(daemon, "running", return_value=health), \
                mock.patch.object(daemon, "ask", side_effect=answer):
            return printed(daemon.stop)

    def test_a_refusal_of_the_servers_own_says_to_stop_again_then_how_to_end_it(self):
        log = paths.tilde(paths.log_file())
        for refusal in (daemon.ErrorAnswer(503, NOT_SERVING), daemon.ErrorAnswer(500, "HTTP 500")):
            with self.subTest(status=refusal.status):
                code, said = self.stop(refusal)
                self.assertEqual((code, said), (1, text("stop_refused", pid=4242, error=refusal, log=log)))
                self.assertIn(f"Run this command again. If it refuses again, see {log}", said)
                self.assertTrue(said.endswith("run  taskkill /PID 4242 /F . If that says Access is denied, run it as "
                                              "administrator."), said)
                self.assertTrue(os.path.exists(paths.pid_file()))

    def test_another_success_or_a_redirect_is_another_programs_answer(self):
        """api/stop answers only {"pid": <id>} with 200: one of these is no refusal of the server's own."""
        for status in (202, 204, 302):
            with self.subTest(status=status):
                code, said = self.stop(daemon.ErrorAnswer(status, f"HTTP {status}"))
                with mock.patch.object(paths, "windows", return_value=True):
                    unsure = text("stop_unsure_running", pid=4242, pid_file=paths.tilde(paths.pid_file()),
                                  port=load_cfg()["port"])
                self.assertEqual((code, said), (1, unsure))

    def test_a_request_with_no_answer_says_to_stop_again_and_names_no_taskkill(self):
        refused = ConnectionRefusedError(errno.ECONNREFUSED, REFUSED_ON_WINDOWS)
        for lost in (urllib.error.URLError(refused), ConnectionResetError(errno.ECONNRESET, "reset")):
            with self.subTest(lost=lost):
                code, said = self.stop(lost)
                error = getattr(lost, "reason", lost).strerror
                self.assertEqual((code, said), (1, text("stop_unanswered", pid=4242, error=error)))
                self.assertTrue(said.endswith("Run this command again."), said)
                self.assertNotIn("taskkill", said)
                self.assertTrue(os.path.exists(paths.pid_file()))


class Steps(unittest.TestCase):
    def test_agentcake_that_does_not_answer_is_waited_for_or_ended_after_the_persons_look(self):
        for windows, look, end in ((False, "ps -p 4242 -o command=", " kill 4242"),
                                   (True, "(Get-CimInstance", " taskkill /PID 4242 /F")):
            for entry in ("stop_unsure_running", "delete_unsure_running"):
                with self.subTest(entry=entry, windows=windows), \
                        mock.patch.object(paths, "windows", return_value=windows):
                    said = text(entry, pid=4242, pid_file="~/.cake/cake.pid", port=7878)
                    self.assertIn("If it is, wait a moment or set CAKE_PORT to its port", said)
                    self.assertIn(f"if it never answers, run {end} . Then run this again.", said)
                    self.assertLess(said.index(look), said.index(end))

    def test_a_server_another_account_started_is_ended_by_its_id_with_sudo(self):
        said = text("stop_not_allowed", pid=4242, error=os.strerror(errno.EPERM), launcher="agentcake")
        self.assertIn("If another account started it, such as root, run  sudo kill 4242 .", said)
        self.assertNotIn("as that account", said, "sudo agentcake stop reads that account's own data folder")


class Words(unittest.TestCase):
    def test_each_says_what_to_do_in_at_most_5_sentences_and_54_words_as_printed(self):
        for windows, launcher in LAUNCHERS.items():
            for entry in ENTRIES:
                with self.subTest(entry=entry, windows=windows), \
                        mock.patch.object(paths, "windows", return_value=windows):
                    error = (ERRORS_ON_WINDOWS if windows else ERRORS).get(entry, ERRORS.get(entry, ""))
                    said = text(entry, error=error, launcher=launcher, **VALUES)
                    self.assertLessEqual(sentences(said), MAX_SENTENCES, said)
                    self.assertLessEqual(len(said.split()), MAX_WORDS, said)


if __name__ == "__main__":
    unittest.main()
