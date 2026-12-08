"""stop against an AgentCake from before 0.6.5, whose /api/health names no process id (agentcake/daemon.py), and
processes.command_line, which reads a process's command line: from /proc where the system has it (Linux), else with ps
(macOS). On macOS and Linux stop sends SIGTERM to the process cake.pid names only once its command line is that of
AgentCake's server, as every release since 0.5 started it (data/processes.json); one with another command line (its id
may be another program's by now) or one that cannot be read is left alone, its pid file kept, and stop says how to see
what the process is. A server that names its id is checked by its health as before, never by its command line. Windows
has no such servers: before 0.6.5 AgentCake's server did not start there.

    python3 -I -m unittest discover -s tests -p test_stop_older.py -v      (from the AgentCake folder)
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import daemon, datafiles, paths, processes  # noqa: E402
from agentcake.config import load_cfg  # noqa: E402
from agentcake.wording import text  # noqa: E402
from cake_server import free_port  # noqa: E402
from test_daemon import LAUNCHER, NO_SUCH_PID, SLOW_TO_EXIT, alive  # noqa: E402

OLDER = "before 0.6.5 AgentCake's server did not start on Windows: no older server answers there"
OLDER_VERSION = "0.6.4"
# Starts a stand-in as AgentCake 0.6.4's start started its server, python -I <folder>/agentcake/__main__.py _serve, from
# a process that then exits, as test_daemon.LAUNCHER does; prints its pid.
AS_THE_SERVER = """\
import subprocess, sys
stand_in = subprocess.Popen([sys.executable, "-I", sys.argv[1], "_serve"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
stand_in.stdout.readline()
print(stand_in.pid)
"""
SLEEPS = "import time; print('ready', flush=True); time.sleep(60)"  # says so once its code runs
LATE = "import time; time.sleep(3); print('a command line, too late')"  # a ps that answers only after its time limit


def no_signal():
    """os.kill that fails the test on any signal but 0, which only asks whether a process exists."""
    really_kill = os.kill

    def kill(pid, signum):
        if signum != 0:
            raise AssertionError(f"signal {signum} sent to process {pid}")
        return really_kill(pid, signum)
    return mock.patch("os.kill", side_effect=kill)


def reading(**changes):
    """data/processes.json with these values changed, for processes.command_line."""
    how = dict(datafiles.load("data/processes.json"), **changes)
    return mock.patch.object(processes, "load", side_effect=lambda name: how)


@unittest.skipIf(os.name == "nt", OLDER)
class CommandLine(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="agentcake-command-line-")
        self.addCleanup(shutil.rmtree, self.folder, True)

    def started(self, *arguments):
        """A process of this computer that runs until the test ends, with these arguments after its code; its pid once
        its code runs. Popen can return while the exec is still loading the program (Python 3.14 on Linux, through
        posix_spawn): until the exec has set the program up, /proc shows no arguments, and a read then gets None."""
        process = subprocess.Popen([sys.executable, "-I", "-c", SLEEPS, *arguments], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, encoding="utf-8")
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.assertEqual(process.stdout.readline(), "ready\n", "the process ended before its code ran")
        return process.pid

    def test_the_arguments_of_a_process_joined_by_spaces(self):
        said = processes.command_line(self.started("one argument", "_serve"))
        self.assertTrue(said.endswith(f"-I -c {SLEEPS} one argument _serve"), said)

    def test_with_ps_where_the_system_has_no_proc(self):
        pid = self.started("_serve")
        with reading(proc_cmdline=os.path.join(self.folder, "no-proc", "{pid}", "cmdline")):
            said = processes.command_line(pid)
        self.assertTrue(said.endswith(f"-I -c {SLEEPS} _serve"), said)

    def test_from_proc_the_arguments_as_given(self):
        for pid in ("self", "4242"):
            os.makedirs(os.path.join(self.folder, pid))
        with open(os.path.join(self.folder, "4242", "cmdline"), "wb") as f:
            f.write(b"/usr/bin/python3\0-I\0/home/a b/agentcake/__main__.py\0_serve\0")
        with open(os.path.join(self.folder, "self", "cmdline"), "wb") as f:
            f.write(b"python3\0")
        with reading(proc_cmdline=os.path.join(self.folder, "{pid}", "cmdline")):
            self.assertEqual(processes.command_line(4242), "/usr/bin/python3 -I /home/a b/agentcake/__main__.py _serve")

    def test_none_when_no_process_has_the_id(self):
        self.assertIsNone(processes.command_line(NO_SUCH_PID))

    def test_none_without_ps_or_when_ps_takes_too_long(self):
        pid = self.started()
        no_proc = os.path.join(self.folder, "no-proc", "{pid}", "cmdline")
        slow = [sys.executable, "-I", "-c", LATE]
        for ps, wait_s in ((["agentcake-no-such-program-{pid}"], 5), (slow, 0.2)):
            with self.subTest(ps=ps[0]), reading(proc_cmdline=no_proc, ps=ps, ps_timeout_s=wait_s):
                self.assertIsNone(processes.command_line(pid))

    def test_none_for_an_id_that_is_not_one_process(self):
        for pid in (0, -1):
            with self.subTest(pid=pid), mock.patch("subprocess.run") as run:
                self.assertIsNone(processes.command_line(pid))
                run.assert_not_called()


@unittest.skipIf(os.name == "nt", OLDER)
class StopOlder(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-stop-older-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)

    def launched(self, *command):
        pid = int(subprocess.run([sys.executable, "-I", "-c", *command], capture_output=True, encoding="utf-8",
                                 check=True).stdout)
        self.addCleanup(self.kill, pid)
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(pid))
        return pid

    def as_the_server(self):
        """A stand-in started as 0.6.4 started its server, its pid in cake.pid."""
        main_file = os.path.join(self.home, "pyz", f"{OLDER_VERSION}-0123abcd", "agentcake", "__main__.py")
        os.makedirs(os.path.dirname(main_file))
        with open(main_file, "w", encoding="utf-8") as f:
            f.write(SLOW_TO_EXIT)
        return self.launched(AS_THE_SERVER, main_file)

    def another_program(self):
        """A stand-in with another command line: a program that has the id now."""
        return self.launched(LAUNCHER, SLOW_TO_EXIT)

    @staticmethod
    def kill(pid):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, 9)

    def older_answering(self):
        """The health answer of an AgentCake of this folder from before 0.6.5: no pid."""
        return mock.patch.object(daemon, "running", return_value={"ok": True, "version": OLDER_VERSION,
                                                                  "home": self.home})

    def stop(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = daemon.stop()
        return code, out.getvalue().strip()

    def left_alone(self, pid):
        return text("stop_older_running", version=OLDER_VERSION, port=load_cfg()["port"], pid=pid)

    def test_its_server_is_stopped_once_its_command_line_is_agentcakes(self):
        pid = self.as_the_server()
        with self.older_answering():
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(alive(pid), "stop said stopped while the process still ran")
        self.assertFalse(os.path.exists(paths.pid_file()))

    def test_a_process_with_another_command_line_is_left_alone(self):
        """After a restart the id in cake.pid may be another program's, while 0.6.4 runs again with no pid file."""
        pid = self.another_program()
        with self.older_answering(), no_signal():
            code, said = self.stop()
        self.assertEqual((code, said), (1, self.left_alone(pid)))
        self.assertIn(f"ps -p {pid} -o command=", said)
        self.assertIn(f"kill {pid}", said)
        self.assertNotIn("kill -9", said)
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_command_line_that_cannot_be_read_stops_nothing(self):
        pid = self.as_the_server()
        with self.older_answering(), no_signal(), mock.patch.object(processes, "command_line", return_value=None):
            self.assertEqual(self.stop(), (1, self.left_alone(pid)))
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_server_that_names_its_id_is_checked_by_its_health_alone(self):
        pid = self.another_program()  # a command line that is no server's: its health decides
        never = AssertionError("a server that names its id was looked up by its command line")
        with mock.patch.object(daemon, "running", return_value={"ok": True, "home": self.home, "pid": pid}), \
                mock.patch.object(processes, "command_line", side_effect=never):
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(alive(pid))


if __name__ == "__main__":
    unittest.main()
