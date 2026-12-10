"""Watching AgentCake's own processes by id, and their command line: agentcake/processes.py (its starts are in
test_processes_start.py).

    python3 -I -m unittest discover -s tests -p test_processes.py -v      (from the AgentCake folder)

On macOS and Linux against this computer's real processes. The Windows branch runs on every system: paths.windows()
stood in True and Windows' process calls by tests/winapi_stand_in.py. On Windows itself (Windows CI) the Windows
branch also runs against real processes (OnWindows).
"""
import contextlib
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
from winapi_stand_in import ENDED, KILL, RUNNING, SEEN_GONE, Winapi, exists, windows_error  # noqa: E402
from agentcake import datafiles  # noqa: E402
from agentcake import paths, processes  # noqa: E402
from agentcake.units import MS_PER_S  # noqa: E402

NO_SUCH_PID = processes.PID_MAX  # above every system's pid limit, so no process has it
OTHER_ERROR = 8  # ERROR_NOT_ENOUGH_MEMORY: a Windows error that says nothing about whether the process exists
WAIT_S = 30  # far longer than a stand-in takes to start or to exit
POLL_S = 0.01  # how often a wait looks
POSIX_ONLY = "signals and sessions are macOS's and Linux's; OnWindows runs the Windows branch for real"
# Starts a stand-in the way `agentcake start` leaves the server, by a process that then exits, so that the stand-in is
# not this test's child (an exited child stays visible to os.kill until its parent collects it); prints its pid once
# the stand-in has printed "ready". The stand-in keeps none of the launcher's pipes open; it gets the launcher's
# arguments after its code.
LAUNCHER = """\
import subprocess, sys
stand_in = subprocess.Popen([sys.executable, "-I", "-c", *sys.argv[1:]], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
stand_in.stdout.readline()
print(stand_in.pid)
"""
STAYS = "import time\nprint('ready', flush=True)\ntime.sleep(600)\n"
LEAVES_SOON = "import time\nprint('ready', flush=True)\ntime.sleep(0.2)\n"
# exits once the file its argument names exists, so that a test can let it go when the wait on it has begun
LEAVES_WHEN_LET_GO = "import os, sys, time\nprint('ready', flush=True)\nwhile not os.path.exists(sys.argv[1]):\n" \
                     "    time.sleep(0.01)\n"


def launched(test, code, *arguments):
    """The pid of a stand-in running code, not a child of this test; killed after the test while its id still runs
    the command line ps reads now (kill: none read, none killed)."""
    out = subprocess.run([sys.executable, "-I", "-c", LAUNCHER, code, *arguments], capture_output=True,
                         encoding="utf-8", check=True, timeout=WAIT_S)
    pid = int(out.stdout)
    SEEN_GONE.discard(pid)  # an id seen gone before is this stand-in's now
    test.addCleanup(kill, pid, command_of(pid))
    return pid


def kill(pid, command):
    """A process's end after its test, by the id this test recorded (with this computer's own os.kill, which a test
    may have stood in), only while it runs command, its command line when it started (command_of), and never once it
    has been seen gone: by then its id may be another program's. Without command (ps could not read it) it is not
    killed: by its id alone it could be another program's. What this cannot tell: another stand-in with the very same
    command line (another test's), and an id that passes on between the last look and the kill."""
    if command is None or pid in SEEN_GONE or command_of(pid) != command:
        return
    with contextlib.suppress(ProcessLookupError):
        KILL(pid, signal.SIGKILL)


def command_of(pid):
    """Process pid's command line as ps prints it (macOS and Linux), or None: no process has the id, or no ps."""
    how = datafiles.load("data/processes.json")
    try:
        done = subprocess.run([part.format(pid=pid) for part in how["ps"]], capture_output=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, timeout=WAIT_S)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout or None if done.returncode == 0 else None


def let_go_file(test):
    """A path for LEAVES_WHEN_LET_GO, and let_go(), which makes it."""
    folder = tempfile.mkdtemp(prefix="agentcake-processes-")
    test.addCleanup(shutil.rmtree, folder, True)
    path = os.path.join(folder, "go")

    def let_go(*_):
        with open(path, "w", encoding="utf-8"):
            pass
    return path, let_go


def on_windows(test, calls):
    """Runs the rest of the test as on Windows, with calls in place of _winapi."""
    for stand_in in (mock.patch.object(paths, "windows", return_value=True),
                     mock.patch.object(processes, "_windows_calls", return_value=calls)):
        stand_in.start()
        test.addCleanup(stand_in.stop)
    return calls


class OwnPython(unittest.TestCase):
    def test_it_is_this_python_isolated_and_in_utf8_mode(self):
        command = processes.own_python("-c", "import sys; print(sys.flags.isolated, sys.flags.utf8_mode)")
        self.assertEqual(command[0], sys.executable)
        out = subprocess.run(command, capture_output=True, encoding="utf-8", check=True, timeout=WAIT_S)
        self.assertEqual(out.stdout.split(), ["1", "1"])

    def test_a_word_in_another_script_reaches_the_file_its_output_goes_to_as_utf8(self):
        """Windows writes a program's output to a file in the locale's code page (cp1252 has no 数), so a server that
        printed a path or an address in another script stopped with UnicodeEncodeError."""
        word = "数据-ü"
        with tempfile.TemporaryFile() as log:
            subprocess.run(processes.own_python("-c", "import sys; print(sys.argv[1])", word), stdout=log,
                           check=True, timeout=WAIT_S)
            log.seek(0)
            self.assertEqual(log.read().decode("utf-8").strip(), word)


class ReadPid(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="agentcake-processes-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.path = os.path.join(folder, "cake.pid")

    def holding(self, content):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(content)
        return self.path

    def test_a_pid_file_holds_one_process_id(self):
        self.assertEqual(processes.read_pid(self.holding("4242\n")), 4242)

    def test_anything_but_the_id_of_one_process_is_refused(self):
        """0 and negative numbers name process groups to os.kill (-1: every process this user may signal)."""
        for content in ("", "four", "0", "-1", "-4242", "42 42", str(processes.PID_MAX + 1)):
            with self.subTest(content=content), self.assertRaises(ValueError):
                processes.read_pid(self.holding(content))

    def test_no_pid_file(self):
        with self.assertRaises(FileNotFoundError):
            processes.read_pid(self.path)


@unittest.skipIf(os.name == "nt", POSIX_ONLY)
class AliveHere(unittest.TestCase):
    def test_this_process_is_alive_and_an_id_no_process_has_is_not(self):
        self.assertTrue(processes.alive(os.getpid()))
        self.assertFalse(processes.alive(NO_SUCH_PID))

    def test_zero_and_negative_ids_name_no_process_and_are_never_signalled(self):
        with mock.patch("os.kill", side_effect=AssertionError("os.kill reads this id as a process group")):
            for pid in (0, -1, -os.getpid()):
                with self.subTest(pid=pid):
                    self.assertFalse(processes.alive(pid))

    def test_another_users_process_is_alive(self):
        with mock.patch("os.kill", side_effect=PermissionError):
            self.assertTrue(processes.alive(os.getpid()))


class AliveOnWindows(unittest.TestCase):
    """os.kill(pid, 0) sends a Ctrl+C on Windows, so there alive() opens the process and asks without waiting."""

    def setUp(self):
        self.calls = on_windows(self, Winapi({11: RUNNING, 12: ENDED, 13: RUNNING}, denied={13}))

    def test_what_windows_says_about_each_id(self):
        cases = {11: True, 12: False, 13: True, 14: False}  # running; ended; another user's; no process has it
        with mock.patch("os.kill", side_effect=AssertionError("a signal on Windows")):
            for pid, expected in cases.items():
                with self.subTest(pid=pid):
                    self.assertIs(processes.alive(pid), expected)
        self.assertTrue(self.calls.all_closed())
        self.assertEqual({access for access, _, _ in self.calls.opened}, {processes.SYNCHRONIZE})
        self.assertEqual({inherit for _, inherit, _ in self.calls.opened}, {False})
        self.assertEqual(self.calls.waits, [(11, 0), (12, 0)], "a look, not a wait")

    def test_another_windows_error_is_raised_not_read_as_an_answer(self):
        failing = mock.Mock(side_effect=windows_error(OSError, 0, OTHER_ERROR))
        with mock.patch.object(self.calls, "OpenProcess", failing), self.assertRaises(OSError):
            processes.alive(11)

    def test_ids_that_are_not_one_process_are_not_asked_about(self):
        for pid in (0, -1, processes.PID_MAX + 1):
            self.assertFalse(processes.alive(pid))
        self.assertEqual(self.calls.opened, [])


@unittest.skipIf(os.name == "nt", POSIX_ONLY)
class WaitExitHere(unittest.TestCase):
    def test_a_process_that_exits_in_time(self):
        pid = launched(self, LEAVES_SOON)
        self.assertTrue(processes.wait_exit(pid, WAIT_S, POLL_S))
        self.assertFalse(processes.alive(pid))

    def test_a_process_that_does_not_exit_in_time(self):
        pid = launched(self, STAYS)
        self.assertFalse(processes.wait_exit(pid, 0.2, POLL_S))
        self.assertTrue(processes.alive(pid))

    def test_the_wait_never_sleeps_past_its_end(self):
        pid = launched(self, STAYS)
        started = time.monotonic()
        self.assertFalse(processes.wait_exit(pid, 0.2, poll_s=WAIT_S))
        self.assertLess(time.monotonic() - started, WAIT_S / 2)

    def test_a_wait_longer_than_a_deadline_can_hold_is_no_error(self):
        """stop_wait_s is a setting the user may raise: past what a float holds, the deadline was an OverflowError."""
        self.assertTrue(processes.wait_exit(NO_SUCH_PID, 10 ** 400, POLL_S))

    def test_a_stand_in_seen_gone_is_not_killed_after_its_test(self):
        """Its id may be another program's by then (Linux may have a small pid_max)."""
        pid = launched(self, LEAVES_SOON)
        self.assertTrue(processes.wait_exit(pid, WAIT_S, POLL_S))
        self.assertFalse(exists(pid))
        with mock.patch("winapi_stand_in.KILL") as killed, mock.patch(__name__ + ".KILL", killed), \
                mock.patch(__name__ + ".command_of", return_value="the stand-in's command line"):
            kill(pid, "the stand-in's command line")  # even one its id runs again
        killed.assert_not_called()

    def test_an_id_that_runs_another_command_line_is_not_killed_after_its_test(self):
        """The stand-in ended unseen, and its id passed to another program."""
        pid = launched(self, STAYS)
        command = command_of(pid)
        self.assertIsNotNone(command, "ps could not read the stand-in's command line")
        with mock.patch("winapi_stand_in.KILL") as killed, mock.patch(__name__ + ".KILL", killed):
            kill(pid, command + " and another program")
        killed.assert_not_called()
        kill(pid, command)
        self.assertTrue(processes.wait_exit(pid, WAIT_S, POLL_S), "the stand-in itself is killed")

    def test_an_id_whose_command_line_was_not_read_is_not_killed_after_its_test(self):
        """ps could not read it when the stand-in started: by its id alone it could be another program by then."""
        pid = launched(self, STAYS)
        with mock.patch("winapi_stand_in.KILL") as killed, mock.patch(__name__ + ".KILL", killed):
            kill(pid, None)
        killed.assert_not_called()
        kill(pid, command_of(pid))
        self.assertTrue(processes.wait_exit(pid, WAIT_S, POLL_S), "the stand-in itself is killed")


class WaitExitOnWindows(unittest.TestCase):
    """On Windows the wait is one wait on a handle of the process, held meanwhile, so its id cannot pass on."""

    def test_what_windows_says_about_each_id(self):
        calls = on_windows(self, Winapi({11: RUNNING, 12: ENDED}))
        self.assertFalse(processes.wait_exit(11, 2.5, 0.05))
        self.assertTrue(processes.wait_exit(12, 2.5, 0.05))
        self.assertTrue(processes.wait_exit(14, 2.5, 0.05), "no process has the id: it has ended")
        self.assertEqual(calls.waits, [(11, 2.5 * MS_PER_S), (12, 2.5 * MS_PER_S)])
        self.assertTrue(calls.all_closed())

    def test_a_process_this_user_may_not_open_is_looked_at_until_the_wait_ends(self):
        """Another user's, or an elevated one: there is no handle to wait on, so its id is looked for every poll_s."""
        calls = on_windows(self, Winapi({11: RUNNING}, denied={11}))
        started = time.monotonic()
        self.assertFalse(processes.wait_exit(11, 0.2, poll_s=WAIT_S))
        self.assertLess(time.monotonic() - started, WAIT_S / 2, "no sleep past the end of the wait")
        self.assertGreaterEqual(len(calls.opened), 2)
        self.assertEqual(calls.waits, [])

    @unittest.skipIf(os.name == "nt", POSIX_ONLY)
    def test_a_real_process_this_user_may_not_open_that_exits_while_it_is_looked_at(self):
        path, let_go = let_go_file(self)
        pid = launched(self, LEAVES_WHEN_LET_GO, path)
        calls = on_windows(self, Winapi(denied={pid}))
        really_open = calls.OpenProcess

        def open_and_let_go(*asked):
            if calls.opened:  # the first open has been refused: it goes while its id is looked at
                let_go()
            return really_open(*asked)

        with mock.patch.object(calls, "OpenProcess", side_effect=open_and_let_go):
            self.assertTrue(processes.wait_exit(pid, WAIT_S, 0.05))
        self.assertFalse(exists(pid))
        self.assertGreaterEqual(len(calls.opened), 2)
        self.assertEqual(calls.waits, [], "no handle was given out")

    def test_a_wait_longer_than_windows_takes_waits_its_longest(self):
        calls = on_windows(self, Winapi({11: RUNNING}))
        for wait_s in (10 ** 12, 10 ** 400):  # the second is past what a float holds too
            processes.wait_exit(11, wait_s, 0.05)
        self.assertEqual(calls.waits, [(11, processes.WAIT_MAX_MS)] * 2)

    @unittest.skipIf(os.name == "nt", POSIX_ONLY)
    def test_a_real_process_that_exits_during_the_wait(self):
        path, let_go = let_go_file(self)
        pid = launched(self, LEAVES_WHEN_LET_GO, path)
        calls = on_windows(self, Winapi())
        really_wait = calls.WaitForSingleObject

        def let_go_and_wait(handle, milliseconds):  # it ends once the wait has begun, not before
            let_go()
            return really_wait(handle, milliseconds)

        with mock.patch.object(calls, "WaitForSingleObject", side_effect=let_go_and_wait):
            self.assertTrue(processes.wait_exit(pid, WAIT_S, 0.05))
        self.assertEqual(calls.waits, [(pid, WAIT_S * MS_PER_S)])
        self.assertFalse(exists(pid))
        self.assertTrue(calls.all_closed())


class HeldOnWindows(unittest.TestCase):
    """An ended process keeps its id while a handle to it is open; once none is, Windows may give the id to the next
    program it starts. held(pid) keeps one open while daemon.stop asks the server to end and waits for it."""

    def setUp(self):
        self.calls = on_windows(self, Winapi({11: RUNNING, 13: RUNNING}, denied={13}))

    def test_a_held_process_that_ends_keeps_its_id_and_is_seen_to_end(self):
        with processes.held(11):
            self.calls.end(11)
            self.assertFalse(processes.alive(11))
            self.assertTrue(processes.wait_exit(11, WAIT_S, POLL_S))
        self.assertEqual(self.calls.opened[0], (processes.SYNCHRONIZE, False, 11))
        self.assertTrue(self.calls.all_closed())

    def test_its_handle_is_closed_when_what_it_holds_for_fails(self):
        with self.assertRaises(ZeroDivisionError), processes.held(11):
            1 / 0
        self.assertTrue(self.calls.all_closed())

    def test_nothing_is_held_for_an_id_no_process_has_one_this_user_may_not_open_or_a_process_group(self):
        for pid in (14, 13, 0, -1):
            with processes.held(pid):
                pass
        self.assertEqual([pid for _, _, pid in self.calls.opened], [14, 13])
        self.assertTrue(self.calls.all_closed())

    def test_elsewhere_nothing_is_opened(self):
        with mock.patch.object(paths, "windows", return_value=False), processes.held(11):
            pass
        self.assertEqual(self.calls.opened, [])

    def test_it_says_whether_it_holds_the_process(self):
        """Only a process held is still the one asked to end: the id of one this user may not open may pass on."""
        for pid, holding in ((11, True), (13, False), (14, False), (0, False)):
            with self.subTest(pid=pid), processes.held(pid) as held:
                self.assertIs(held, holding)
        with mock.patch.object(paths, "windows", return_value=False), processes.held(11) as held:
            self.assertIs(held, False)

    def test_another_windows_error_is_raised_not_read_as_a_process_not_held(self):
        failing = mock.Mock(side_effect=windows_error(OSError, 0, OTHER_ERROR))
        with mock.patch.object(self.calls, "OpenProcess", failing), self.assertRaises(OSError):
            with processes.held(11):
                self.fail("it went on without the process held")


@unittest.skipUnless(os.name == "nt", "Windows' own process calls")
class OnWindows(unittest.TestCase):
    """The Windows branch against Windows itself (Windows CI)."""

    def test_windows_own_numbers(self):
        import _winapi

        flags = ("CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW", "CREATE_BREAKAWAY_FROM_JOB", "IDLE_PRIORITY_CLASS")
        for name in flags:
            self.assertEqual(getattr(processes, name), getattr(subprocess, name), name)
        for name in ("SYNCHRONIZE", "WAIT_OBJECT_0", "WAIT_TIMEOUT"):
            self.assertEqual(getattr(processes, name), getattr(_winapi, name), name)
        with self.assertRaises(OSError) as raised:
            _winapi.OpenProcess(processes.SYNCHRONIZE, False, 0)  # the idle process: no handle is given out for it
        self.assertEqual(raised.exception.winerror, processes.ERROR_INVALID_PARAMETER)

    def waiting_child(self):
        """A child that runs until its stdin is closed, which the cleanup does too, before it waits for it."""
        child = subprocess.Popen(processes.own_python("-c", "import sys; sys.stdin.read()"), stdin=subprocess.PIPE)
        self.addCleanup(child.wait, WAIT_S)
        self.addCleanup(child.stdin.close)
        return child

    def test_a_process_is_alive_until_it_ends_even_while_a_handle_to_it_is_held(self):
        child = self.waiting_child()
        self.assertTrue(processes.alive(child.pid))
        self.assertFalse(processes.wait_exit(child.pid, 0.2, 0.05))
        child.stdin.close()
        self.assertTrue(processes.wait_exit(child.pid, WAIT_S, 0.05))
        self.assertFalse(processes.alive(child.pid), "Popen still holds its handle: ended, not gone")
        self.assertTrue(processes.alive(os.getpid()))

    def test_a_process_held_is_seen_alive_then_ended(self):
        child = self.waiting_child()
        with processes.held(child.pid):
            self.assertTrue(processes.alive(child.pid))
            child.stdin.close()
            self.assertTrue(processes.wait_exit(child.pid, WAIT_S, 0.05))
            self.assertFalse(processes.alive(child.pid))


if __name__ == "__main__":
    unittest.main()
