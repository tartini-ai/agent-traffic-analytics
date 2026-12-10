"""Starting AgentCake's own processes: agentcake/processes.py's start_detached (the background server) and
child_options (the monthly update's own process). Watching them is in test_processes.py.

    python3 -I -m unittest discover -s tests -p test_processes_start.py -v      (from the AgentCake folder)

On macOS and Linux a real start. The Windows branch runs on every system: paths.windows() stood in True and the starts
by a stand-in Popen. On Windows itself (Windows CI) it also starts real processes (OnWindows).
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from test_processes import POSIX_ONLY, ROOT, WAIT_S, on_windows  # noqa: E402
from winapi_stand_in import Winapi, windows_error  # noqa: E402
from agentcake import paths, processes  # noqa: E402

SHARING_VIOLATION = 32  # ERROR_SHARING_VIOLATION: a PermissionError in Python, as ERROR_ACCESS_DENIED is


class FakePopen:
    """Records each start; refuses the first ones as given (an exception to raise, or None to start)."""

    def __init__(self, *refusals):
        self.refusals, self.starts = list(refusals), []

    def __call__(self, command, **options):
        self.starts.append((command, options))
        refusal = self.refusals.pop(0) if self.refusals else None
        if refusal:
            raise refusal
        return mock.Mock(pid=4242)


@unittest.skipIf(os.name == "nt", POSIX_ONLY)
class StartDetachedHere(unittest.TestCase):
    def setUp(self):
        self.log = tempfile.TemporaryFile()
        self.addCleanup(self.log.close)

    def test_it_runs_in_a_session_of_its_own_with_its_output_in_the_log(self):
        """A session of its own: closing the terminal, or a Ctrl+C there, does not reach it."""
        code = "import os, sys; print(os.getsid(0), sys.stdin.read() == '', flush=True); print('err', file=sys.stderr)"
        process, in_job = processes.start_detached(processes.own_python("-c", code), self.log, dict(os.environ))
        self.assertEqual(process.wait(WAIT_S), 0)
        self.assertFalse(in_job)
        self.log.seek(0)
        session, read_nothing, err = self.log.read().decode("utf-8").split()
        self.assertEqual((int(session), read_nothing, err), (process.pid, "True", "err"))
        self.assertNotEqual(int(session), os.getsid(0))

    def test_a_venv_changes_nothing_here(self):
        """A venv's python is a link to its base Python elsewhere: the process started is the server."""
        popen = FakePopen()
        with mock.patch.object(sys, "_base_executable", "/base/python3", create=True), \
                mock.patch("subprocess.Popen", popen):
            processes.start_detached(processes.own_python("main.py"), self.log, {"CAKE_HOME": "home"})
        (command, options), = popen.starts
        self.assertEqual((command[0], options["env"]), (sys.executable, {"CAKE_HOME": "home"}))


class StartDetachedOnWindows(unittest.TestCase):
    """Windows ignores start_new_session; three creation flags detach the server there instead."""
    DETACHED = processes.CREATE_NEW_PROCESS_GROUP | processes.CREATE_NO_WINDOW
    COMMAND = ["python", "server.py"]  # Popen is stood in: nothing runs

    def setUp(self):
        on_windows(self, Winapi({}))
        self.log, self.env = mock.Mock(name="log"), {"CAKE_HOME": "home"}

    def start(self, popen):
        with mock.patch("subprocess.Popen", popen):
            return processes.start_detached(self.COMMAND, self.log, self.env)

    def test_it_leaves_the_terminals_process_group_window_and_job(self):
        popen = FakePopen()
        process, in_job = self.start(popen)
        self.assertEqual((process.pid, in_job), (4242, False))
        (command, options), = popen.starts
        self.assertEqual(command, self.COMMAND)
        self.assertEqual(options, {"creationflags": self.DETACHED | processes.CREATE_BREAKAWAY_FROM_JOB,
                                   "stdin": subprocess.DEVNULL, "stdout": self.log, "stderr": self.log,
                                   "env": self.env})

    def test_a_job_that_may_not_be_left_starts_it_in_the_job_and_says_so(self):
        """An AI tool's sandbox may run commands in a job that ends its processes with the command (Codex on
        Windows); Windows refuses CREATE_BREAKAWAY_FROM_JOB there with ERROR_ACCESS_DENIED."""
        popen = FakePopen(windows_error(PermissionError, 0, processes.ERROR_ACCESS_DENIED))
        process, in_job = self.start(popen)
        self.assertEqual((process.pid, in_job), (4242, True))
        self.assertEqual([options["creationflags"] for _, options in popen.starts],
                         [self.DETACHED | processes.CREATE_BREAKAWAY_FROM_JOB, self.DETACHED])

    def test_another_refusal_of_access_is_raised_and_not_tried_again(self):
        """ERROR_SHARING_VIOLATION (32) is a PermissionError too, and says nothing about a job."""
        popen = FakePopen(windows_error(PermissionError, 0, SHARING_VIOLATION))
        with self.assertRaises(PermissionError):
            self.start(popen)
        self.assertEqual(len(popen.starts), 1)

    def test_from_a_venv_python_itself_is_started_not_the_venvs_launcher(self):
        """A venv's python.exe starts the base Python as its own child and waits for it: the id in cake.pid would be
        the launcher's, and the server's own would not match it."""
        popen = FakePopen()
        venv, base = "C:\\site\\venv\\Scripts\\python.exe", "C:\\Python313\\python.exe"
        with mock.patch.object(sys, "executable", venv), \
                mock.patch.object(sys, "_base_executable", base, create=True), mock.patch("subprocess.Popen", popen):
            processes.start_detached(processes.own_python("main.py", "_serve"), self.log, self.env)
        (command, options), = popen.starts
        self.assertEqual(command, [base, "-I", "-X", "utf8", "main.py", "_serve"])
        self.assertEqual(options["env"], dict(self.env, __PYVENV_LAUNCHER__=venv))
        self.assertEqual(self.env, {"CAKE_HOME": "home"}, "the caller's environment is left as it was")

    def test_outside_a_venv_the_command_and_its_environment_are_left_as_they_are(self):
        popen = FakePopen()
        with mock.patch.object(sys, "_base_executable", sys.executable, create=True), \
                mock.patch("subprocess.Popen", popen):
            processes.start_detached(processes.own_python("main.py"), self.log, self.env)
        (command, options), = popen.starts
        self.assertEqual((command[0], options["env"]), (sys.executable, self.env))

    def test_another_failure_is_raised_and_not_tried_again(self):
        popen = FakePopen(FileNotFoundError(2, "python"))
        with self.assertRaises(FileNotFoundError):
            self.start(popen)
        self.assertEqual(len(popen.starts), 1)

    def test_a_start_refused_in_the_job_too_is_raised(self):
        refused = windows_error(PermissionError, 0, processes.ERROR_ACCESS_DENIED)
        popen = FakePopen(refused, windows_error(PermissionError, 0, processes.ERROR_ACCESS_DENIED))
        with self.assertRaises(PermissionError):
            self.start(popen)
        self.assertEqual(len(popen.starts), 2)


class ChildOptions(unittest.TestCase):
    def test_elsewhere_a_process_group_of_its_own(self):
        with mock.patch.object(paths, "windows", return_value=False):
            self.assertEqual(processes.child_options(), {"process_group": 0})

    def test_on_windows_the_lowest_priority_class_a_group_of_its_own_no_window_and_serves_output(self):
        """No nice value to lower once it runs: Windows sets the priority class at the start. stdin=DEVNULL has
        subprocess hand it serve's own stdout and stderr, which a process with a console of its own would not get."""
        with mock.patch.object(paths, "windows", return_value=True):
            options = processes.child_options()
        self.assertEqual(options, {"creationflags": processes.IDLE_PRIORITY_CLASS
                                   | processes.CREATE_NEW_PROCESS_GROUP | processes.CREATE_NO_WINDOW,
                                   "stdin": subprocess.DEVNULL})


@unittest.skipUnless(os.name == "nt", "Windows' own process calls")
class OnWindows(unittest.TestCase):
    """The starts against Windows itself (Windows CI)."""

    def test_the_server_starts_detached_with_its_output_in_the_log(self):
        with tempfile.TemporaryFile() as log:
            process, _ = processes.start_detached(processes.own_python("-c", "print('数据')"), log, dict(os.environ))
            self.assertEqual(process.wait(WAIT_S), 0)
            log.seek(0)
            self.assertEqual(log.read().decode("utf-8").strip(), "数据")

    def test_the_updates_process_writes_where_serve_writes(self):
        """updates.check names no stdout or stderr: the child, with a console of its own, writes to serve's, which is
        cake.log. Here a helper with its output in a file stands in for serve."""
        child = "import sys; print('out 数据'); print('err', file=sys.stderr)"
        helper = (f"import subprocess, sys; sys.path.insert(0, {ROOT!r}); from agentcake import processes; "
                  f"sys.exit(subprocess.run(processes.own_python('-c', {child!r}), "
                  "**processes.child_options()).returncode)")
        with tempfile.TemporaryFile() as log:
            done = subprocess.run(processes.own_python("-c", helper), stdout=log, stderr=log, timeout=WAIT_S)
            log.seek(0)
            written = log.read().decode("utf-8")
        self.assertEqual(done.returncode, 0, written)
        self.assertEqual(sorted(written.split()), ["err", "out", "数据"])

    def test_the_updates_process_runs_at_the_lowest_priority_class(self):
        """Windows has no nice value to lower once it runs: the class is set as it starts (GetPriorityClass)."""
        child = ("import ctypes; from ctypes import wintypes; k = ctypes.WinDLL('kernel32'); "
                 "k.GetCurrentProcess.restype = wintypes.HANDLE; k.GetPriorityClass.argtypes = [wintypes.HANDLE]; "
                 "k.GetPriorityClass.restype = wintypes.DWORD; print(k.GetPriorityClass(k.GetCurrentProcess()))")
        done = subprocess.run(processes.own_python("-c", child), stdout=subprocess.PIPE, encoding="utf-8",
                              timeout=WAIT_S, check=True, **processes.child_options())
        self.assertEqual(int(done.stdout), processes.IDLE_PRIORITY_CLASS)

    def test_from_a_venv_the_process_started_is_the_server_itself(self):
        """A venv's python.exe is a launcher with a process of its own: the id start_detached gives must be the
        server's, as /api/stop and cake.pid need, and the server must still run in the venv."""
        folder = tempfile.mkdtemp(prefix="agentcake-venv-")
        self.addCleanup(shutil.rmtree, folder, True)
        venv, log = os.path.join(folder, "venv"), os.path.join(folder, "server.log")
        subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", venv], check=True, timeout=4 * WAIT_S)
        server = "import os, sys; print(os.getpid(), sys.prefix)"
        starter = (f"import os, sys; sys.path.insert(0, {ROOT!r}); from agentcake import processes\n"
                   f"command = processes.own_python('-c', {server!r})\n"
                   f"with open({log!r}, 'ab') as log:\n"
                   "    p, _ = processes.start_detached(command, log, dict(os.environ))\n"
                   "p.wait()\nprint(p.pid)")
        done = subprocess.run([os.path.join(venv, "Scripts", "python.exe"), "-I", "-c", starter], capture_output=True,
                              encoding="utf-8", check=True, timeout=WAIT_S)
        with open(log, encoding="utf-8") as f:
            own_pid, prefix = f.read().split(maxsplit=1)
        self.assertEqual(int(done.stdout), int(own_pid))
        self.assertTrue(os.path.samefile(prefix.strip(), venv), prefix)


if __name__ == "__main__":
    unittest.main()
