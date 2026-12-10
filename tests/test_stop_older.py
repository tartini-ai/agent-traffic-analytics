"""stop against an AgentCake from before 0.6.5, whose /api/health names no process id (agentcake/daemon.py), and
processes.serves, which tells by a process's command line whether it runs AgentCake's server as every release since 0.5
started it (data/processes.json): from /proc where the system has it (Linux), which keeps the arguments apart, so that
one argument holding the server's last two is no server's, else from ps's one line (macOS). On macOS and Linux stop
sends SIGTERM to the process cake.pid names only once it serves so; one with another command line (its id may be
another program's by now) or one that cannot be read is left alone, its pid file kept, and stop says how to see what
the process is. Only a health answer from a version before 0.6.5 is taken for an older server's: one without the id
that names a later version, or none, is left alone as any cake that does not answer as the process. A server that
names its id is checked by its health as before, never by its command line. Windows has no such servers: before 0.6.5
AgentCake's server did not start there.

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
from test_processes import command_of, kill  # noqa: E402

OLDER = "before 0.6.5 AgentCake's server did not start on Windows: no older server answers there"
OLDER_VERSION = "0.6.4"
# 0.6.4 written as no release number is, though int() reads each part: spaces round a part, a sign, an underscore,
# another script's digits (Arabic-Indic). None of them names an older server's version.
NOT_RELEASES = (" 0.6.4", "0.6.4\n", "0.+6.4", "0.6.0_4", "\u0660.\u0666.\u0664")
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
SERVER_SCRIPT = "/home/a b/agentcake/__main__.py"  # the script argument of a server's command line, as 0.6.4 started it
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
    """data/processes.json with these values changed, for processes.serves."""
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

    def test_a_process_started_as_the_server_serves_and_another_does_not(self):
        self.assertIs(processes.serves(self.started(SERVER_SCRIPT, "_serve")), True)
        self.assertIs(processes.serves(self.started("one argument", "_serve")), False)

    def test_with_ps_where_the_system_has_no_proc(self):
        pid = self.started(SERVER_SCRIPT, "_serve")
        with reading(proc_cmdline=os.path.join(self.folder, "no-proc", "{pid}", "cmdline")):
            self.assertIs(processes.serves(pid), True)

    def test_from_proc_the_last_two_arguments_as_given(self):
        """/proc keeps the arguments apart: a path with a space is one argument, and one argument that holds the
        server's last two (a shell given the whole command, or any program given those words) is no server's, nor is
        `agentcake serve` in a terminal, which start never starts."""
        for pid in ("self", "4242"):
            os.makedirs(os.path.join(self.folder, pid))
        with open(os.path.join(self.folder, "self", "cmdline"), "wb") as f:
            f.write(b"python3\0")
        for arguments, serves in ((b"/usr/bin/python3\0-I\0/home/a b/agentcake/__main__.py\0_serve\0", True),
                                  (b"/bin/sh\0-c\0python3 -I /home/a/agentcake/__main__.py _serve\0", False),
                                  (b"python3 -I /home/a/agentcake/__main__.py _serve\0", False),
                                  (b"python3\0-I\0/home/a/agentcake/__main__.py\0serve\0", False)):
            with open(os.path.join(self.folder, "4242", "cmdline"), "wb") as f:
                f.write(arguments)
            with self.subTest(arguments=arguments), reading(proc_cmdline=os.path.join(self.folder, "{pid}", "cmdline")):
                self.assertIs(processes.serves(4242), serves)

    def test_none_when_no_process_has_the_id(self):
        self.assertIsNone(processes.serves(NO_SUCH_PID))

    def test_none_without_ps_or_when_ps_takes_too_long(self):
        pid = self.started()
        no_proc = os.path.join(self.folder, "no-proc", "{pid}", "cmdline")
        slow = [sys.executable, "-I", "-c", LATE]
        for ps, wait_s in ((["agentcake-no-such-program-{pid}"], 5), (slow, 0.2)):
            with self.subTest(ps=ps[0]), reading(proc_cmdline=no_proc, ps=ps, ps_timeout_s=wait_s):
                self.assertIsNone(processes.serves(pid))

    def test_none_for_an_id_that_is_not_one_process(self):
        for pid in (0, -1):
            with self.subTest(pid=pid), mock.patch("subprocess.run") as run:
                self.assertIsNone(processes.serves(pid))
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
        self.addCleanup(kill, pid, command_of(pid))  # killed only while it is still the stand-in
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
        return text("stop_older_running", version=OLDER_VERSION, port=load_cfg()["port"], pid=pid,
                    pid_file=paths.tilde(paths.pid_file()))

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
        # else the AgentCake that answers is another process: how to find it on the port, and the stale pid file
        self.assertIn(f"lsof -ti tcp:{load_cfg()['port']} -sTCP:LISTEN", said)
        self.assertIn(paths.tilde(paths.pid_file()), said)
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_command_line_that_cannot_be_read_stops_nothing(self):
        pid = self.as_the_server()
        with self.older_answering(), no_signal(), mock.patch.object(processes, "serves", return_value=None):
            self.assertEqual(self.stop(), (1, self.left_alone(pid)))
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_server_that_names_its_id_is_checked_by_its_health_alone(self):
        pid = self.another_program()  # a command line that is no server's: its health decides
        never = AssertionError("a server that names its id was looked up by its command line before its signal")
        with mock.patch.object(daemon, "running", return_value={"ok": True, "home": self.home, "pid": pid}), \
                mock.patch.object(daemon, "_stop_older", side_effect=never):
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(alive(pid))

    def test_an_answer_without_the_id_from_a_later_version_or_none_is_no_older_server(self):
        """0.6.5 and later name their id: an answer that leaves it out and names such a version (by number: 0.6.10 is
        later than 0.6.5), or no version, or one that is no release number (however int() would read it), or that is
        not ok, comes from no AgentCake stop knows, and its command line decides nothing."""
        pid = self.as_the_server()
        never = AssertionError("an answer from no older server had its command line read")
        for changes in ({"version": "0.6.5"}, {"version": "0.6.10"}, {"version": "1.0.0"}, {"version": "an older one"},
                        {"version": 0.6}, {}, {"version": OLDER_VERSION, "ok": False},
                        *({"version": version} for version in NOT_RELEASES)):
            answer = dict({"ok": True, "home": self.home}, **changes)
            with self.subTest(answer=answer), no_signal(), mock.patch.object(daemon, "running", return_value=answer), \
                    mock.patch.object(processes, "serves", side_effect=never):
                code, said = self.stop()
            self.assertEqual((code, said), (1, text("stop_unsure_running", pid=pid, port=load_cfg()["port"],
                                                    pid_file=paths.tilde(paths.pid_file()))))
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_an_answer_that_names_an_id_is_no_older_servers_whatever_its_version(self):
        """Builds made between 0.6.4 and 0.6.5 name their id and the version 0.6.4: the id decides, never the command
        line, and another process's id stops nothing."""
        pid = self.as_the_server()
        answer = {"ok": True, "version": OLDER_VERSION, "home": self.home, "pid": NO_SUCH_PID}
        with no_signal(), mock.patch.object(daemon, "running", return_value=answer):
            self.assertEqual(self.stop(), (1, text("stop_unsure_running", pid=pid, port=load_cfg()["port"],
                                                   pid_file=paths.tilde(paths.pid_file()))))
        self.assertTrue(alive(pid))


if __name__ == "__main__":
    unittest.main()
