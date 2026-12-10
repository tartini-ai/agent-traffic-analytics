"""What stop and delete say of a live process that cake.pid names and that they cannot check, where the steps for any
other do not fit: agentcake/daemon.py, delete_command.py (a check of Claude's review of job W1).

    python3 -I -m unittest discover -s tests -p test_unsure_steps.py -v      (from the AgentCake folder)

The cake answering on the port has the id cake.pid names, but keeps its data in another folder (a data folder copied
with its cake.pid): both say so, and name that folder and the pid file to delete, as no cake of this folder runs as that
process; stop names the command that stops that cake from its own folder (test_daemon.py and test_daemon_windows.py
have stop's). They had said that it did not answer, and named a look and a wait that change nothing, and an end. On
Windows, a process this account may not open (another account's, one run as administrator, or after a restart a
service's that took the id) shows this account's look no command line, and taskkill is refused: both name the look and
the end for a terminal run as administrator, where an empty look had read as another program's, and cake.pid in full:
that terminal's ~ may be another account's (Claude's check of job W1, round 8). So do they for a
process run as administrator from a terminal that is not: Windows may open that one for a wait, which the check of
what this account may do had asked for, but never for its end (taskkill's right). The folder an answer names is
printed with a question mark for each character no terminal shows as written: any program on the port may write it.
While another process holds this folder's owner.lock, the cake that answers may be this folder's own by another name (on
Windows its 8.3 name, a SUBST drive, a junction: local_answers.here looks at no other path there), which would lose its
pid file: stop then names only the command that stops it from the folder it names, and delete names the process that
holds this folder (Claude's check of job W1, round 8).
On Windows itself (Windows CI), the processes of this account are ones it may end: never said to be refused.
"""
import contextlib
import io
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from delete_fixtures import Planted, every_cell, run  # noqa: E402
from test_next_steps import MAX_WORDS  # noqa: E402
from test_owner_lock import owned_elsewhere  # noqa: E402
from winapi_stand_in import RUNNING, Winapi  # noqa: E402
from agentcake import cli, daemon, paths, processes  # noqa: E402
from agentcake.config import load_cfg  # noqa: E402
from agentcake.wording import text  # noqa: E402

PID = 4242  # a process of the stand-in's own (Winapi(states))
ADMINISTRATOR = "In a terminal run as administrator, check it with"
WAIT_S = 30  # far longer than a child of the test takes to start or to exit


class OtherFolder(Planted):
    def test_delete_names_the_folder_of_the_cake_that_has_the_id_and_the_pid_file_to_delete(self):
        elsewhere = os.path.join(self.home, "copied from")  # a path only: the answer names it
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        answer = {"ok": True, "home": elsewhere, "pid": os.getpid(), "version": "0.6.5"}
        said = text("delete_other_folder", pid=os.getpid(), pid_file=paths.tilde(paths.pid_file()),
                    other=paths.tilde(elsewhere), folder=paths.tilde(self.home))
        for dry_run in ((), ("--dry-run",)):
            with self.subTest(dry_run=dry_run), mock.patch.object(daemon, "running", return_value=answer):
                self.assertEqual(run("--session", self.gone, *dry_run), (1, said + "\n"))
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")

    def test_a_folder_named_with_characters_no_terminal_prints_has_question_marks_in_their_place(self):
        """A terminal's escape, a bell, a lone surrogate (which no output encodes: a traceback where it was printed). A
        no-break space and Persian's zero-width non-joiner are a folder's own letters: they stay, as CAKE_HOME takes
        the folder as printed."""
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        named = "copied\u00a0data \u0645\u06cc\u200c\u0631\u0648\u062f \x1b[2J\x07\ud800"
        answer = {"ok": True, "home": os.path.join(self.home, named), "pid": os.getpid()}
        shown = paths.tilde(os.path.join(self.home, "copied\u00a0data \u0645\u06cc\u200c\u0631\u0648\u062f ?[2J??"))
        for command, entry in ((["stop"], "stop_other_folder"),
                               (["delete", "--session", self.gone], "delete_other_folder")):
            out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True)  # a terminal's: strict
            with self.subTest(entry=entry), mock.patch.object(daemon, "running", return_value=answer), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(cli.main(command), 1)
            said = out.buffer.getvalue().decode("utf-8").strip()
            self.assertEqual(said, text(entry, pid=os.getpid(), pid_file=paths.tilde(paths.pid_file()), other=shown,
                                        folder=paths.tilde(self.home), launcher=paths.launcher()))

    def test_with_this_folder_held_by_another_process_neither_says_to_delete_the_pid_file(self):
        elsewhere = os.path.join(self.home, "copied from")  # this folder by another name, or another folder
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        answer, stopped = {"ok": True, "home": elsewhere, "pid": os.getpid(), "version": "0.6.5"}, io.StringIO()
        with owned_elsewhere() as holder, mock.patch.object(daemon, "running", return_value=answer):
            with contextlib.redirect_stdout(stopped):
                self.assertEqual(daemon.stop(), 1)
            deleted = [run("--session", self.gone, *dry_run) for dry_run in ((), ("--dry-run",))]
        self.assertEqual(stopped.getvalue().strip(), text(
            "stop_other_folder_held", pid=os.getpid(), pid_file=paths.tilde(paths.pid_file()),
            other=paths.tilde(elsewhere), launcher=paths.launcher()))
        in_use = text("data_folder_in_use", pid=holder.pid, folder=paths.tilde(self.home), launcher=paths.launcher())
        self.assertEqual(deleted, [(1, in_use + "\n")] * 2)
        self.assertTrue(os.path.exists(paths.pid_file()))
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")

    def test_an_answer_with_the_id_that_names_no_folder_is_said_as_any_other(self):
        """No AgentCake answers so: there is no folder to name, and the look stays the step."""
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        with mock.patch.object(daemon, "running", return_value={"ok": True, "pid": os.getpid(), "version": "0.6.5"}):
            code, said = run("--session", self.gone)
        unsure = text("delete_unsure_running", pid=os.getpid(), pid_file=paths.tilde(paths.pid_file()),
                      port=load_cfg()["port"])
        self.assertEqual((code, said.strip()), (1, unsure))


class NotOpened(Planted):
    """Windows, stood in: process PID runs, and this account may not open it."""
    access = {"denied": {PID}}  # the stand-in's refusals

    def setUp(self):
        super().setUp()
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(PID))
        for stand_in in (mock.patch.object(paths, "windows", return_value=True),
                         mock.patch.object(processes, "_windows_calls", return_value=Winapi({PID: RUNNING},
                                                                                             **self.access)),
                         mock.patch("os.kill", side_effect=AssertionError("a signal on Windows")),
                         mock.patch.dict(os.environ, {"USERPROFILE": os.path.dirname(self.home)})):  # tilde()'s ~
            stand_in.start()
            self.addCleanup(stand_in.stop)

    def assert_for_an_administrator(self, said):
        """The look, then the end, both in a terminal run as administrator; the pid file kept."""
        look, end = f'(Get-CimInstance Win32_Process -Filter "ProcessId={PID}").CommandLine', f"taskkill /PID {PID} /F"
        self.assertLess(said.index(ADMINISTRATOR), said.index(look))
        self.assertLess(said.index(look), said.index(end))
        self.assertTrue(os.path.exists(paths.pid_file()))
        self.assertNotEqual(paths.tilde(paths.pid_file()), paths.pid_file(), "a pid file ~ shortens")
        self.assertIn(f"delete {paths.pid_file()}.", said)

    def test_stop_names_the_look_and_the_end_for_an_administrator(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = daemon.stop()
        said = out.getvalue().strip()
        self.assertEqual((code, said), (1, text("stop_unsure_denied", pid=PID, pid_file=paths.pid_file(),
                                                port=load_cfg()["port"])))
        self.assert_for_an_administrator(said)

    def test_delete_names_them_too_and_deletes_nothing(self):
        code, said = run("--session", self.gone)
        self.assertEqual((code, said.strip()), (1, text("delete_unsure_denied", pid=PID, port=load_cfg()["port"],
                                                        pid_file=paths.pid_file())))
        self.assert_for_an_administrator(said)
        self.assertIn(self.gone, every_cell(paths.db_file()), "nothing was deleted")


    def test_the_pid_file_in_full_keeps_both_within_54_words(self):
        for entry in ("stop_unsure_denied", "delete_unsure_denied"):
            said = text(entry, pid=4194304, port=65535, pid_file="C:\\Users\\Some One\\.cake\\cake.pid")
            self.assertLessEqual(len(said.split()), MAX_WORDS, said)


class RunAsAdministrator(NotOpened):
    """Windows, stood in: process PID runs as administrator, this terminal does not: a wait on it opens, its end
    does not."""
    access = {"elevated": {PID}}


@unittest.skipUnless(os.name == "nt", "Windows' own process calls")
class OnWindows(unittest.TestCase):
    """denied() against Windows itself: Windows opens this account's processes for their end (PROCESS_TERMINATE)."""

    def test_a_process_of_this_account_is_one_it_may_end(self):
        child = subprocess.Popen(processes.own_python("-c", "import sys; sys.stdin.read()"), stdin=subprocess.PIPE)
        self.addCleanup(child.wait, WAIT_S)
        self.addCleanup(child.stdin.close)  # it ends once its stdin is closed
        self.assertFalse(processes.denied(child.pid))
        self.assertFalse(processes.denied(os.getpid()))


if __name__ == "__main__":
    unittest.main()
