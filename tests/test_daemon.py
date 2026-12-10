"""Running cake in the background: agentcake/daemon.py. start, stop and status run end to end in test_cli.py; here,
running_here(), the one answer to "is a cake running on this data folder?" that `migrate` and `delete` act on (each used
to have its own copy), and stop() against stand-ins for the background server: stop returns once the process has exited,
says so when it has not within stop_wait_s (naming kill -9) and keeps its pid file, and says why when it may not stop it
or cannot read the pid file; a pid file whose process has ended is removed. A live process that the cake answering on
the port does not name as its own (no cake answers, another folder's does, or one with another id: after a restart the
id may be another program's) is sent no signal; stop says so, keeps the pid file, and says how to see what the process
is, or, where a sandbox (an AI tool's) blocks the local page, to run stop outside it. start runs the server as this
Python in UTF-8 mode, its output appended to cake.log, and says it started only when the cake answering is the one it
started. ask() and running(), the requests stop (on Windows) and delete send, are in test_daemon_ask.py. The Windows
branch is in test_daemon_windows.py; on Windows itself the tests of stop's signal (SIGTERM) are skipped, since stop asks
the server there, as test_cli.py's start and stop do.

    python3 -I -m unittest discover -s tests -p test_daemon.py -v      (from the AgentCake folder)
"""
import contextlib
import errno
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import daemon, paths, processes, start_command  # noqa: E402
from agentcake.config import base_url, load_cfg  # noqa: E402
from agentcake.wording import text  # noqa: E402
from cake_server import AGENTCAKE, free_port, stop_cake  # noqa: E402
from test_processes import command_of, kill  # noqa: E402

NO_SUCH_PID = 2 ** 31 - 1  # the largest pid_t: above every system's pid limit, so no process has it
SIGNALS = "macOS and Linux stop the server with SIGTERM; Windows asks it (test_daemon_windows.py, test_cli.py)"
EXIT_DELAY_S = 0.5  # how long the slow stand-in takes to exit, about the real server's (serve_forever's poll interval)
# Stand-ins for the background server. Each prints "ready" once its SIGTERM handling is in place.
SLOW_TO_EXIT = f"""\
import os, signal, time
def exit_slowly(signum, frame):
    time.sleep({EXIT_DELAY_S})
    os._exit(0)
signal.signal(signal.SIGTERM, exit_slowly)
print("ready", flush=True)
while True:
    signal.pause()
"""
IGNORES_SIGTERM = """\
import signal
signal.signal(signal.SIGTERM, signal.SIG_IGN)
print("ready", flush=True)
while True:
    signal.pause()
"""
# Starts a stand-in the way `agentcake start` starts the server, by a process that then exits, so that the stand-in is
# not this test's child (an ended child stays visible to os.kill until its parent collects it); prints its pid. The
# stand-in keeps none of the launcher's output pipes open, or reading the launcher's output would never end.
LAUNCHER = """\
import subprocess, sys
stand_in = subprocess.Popen([sys.executable, "-I", "-c", sys.argv[1]], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
stand_in.stdout.readline()
print(stand_in.pid)
"""


class RunningHere(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-daemon-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)

    def answering(self, health):
        return mock.patch.object(daemon, "running", return_value=health)

    def test_nothing_answers_on_the_port(self):
        self.assertFalse(daemon.running_here())

    def test_a_cake_on_this_data_folder(self):
        with self.answering({"ok": True, "home": self.home}):
            self.assertTrue(daemon.running_here())

    def test_this_data_folder_by_another_path(self):
        """A link to it is this folder, except on Windows: there only this folder's own names are looked at, as a look
        at another path may go to a share another program names (local_answers.here)."""
        link = os.path.join(tempfile.mkdtemp(prefix="agentcake-daemon-link-"), "home")
        self.addCleanup(shutil.rmtree, os.path.dirname(link), True)
        os.symlink(self.home, link)
        with self.answering({"ok": True, "home": link}):
            self.assertIs(daemon.running_here(), not paths.windows())

    def test_this_data_folder_spelled_in_another_case_where_its_disk_ignores_case(self):
        spelled = self.home.swapcase()
        if not (os.path.exists(spelled) and os.path.samefile(spelled, self.home)):
            self.skipTest("this disk tells names apart by case")
        with self.answering({"ok": True, "home": spelled}):
            self.assertTrue(daemon.running_here())

    def test_a_folder_name_no_path_can_have_is_not_this_one(self):
        """Whatever listens on the port may answer with anything: a NUL in a path is a ValueError for os.stat."""
        with self.answering({"ok": True, "home": self.home + "\0"}):
            self.assertFalse(daemon.running_here())

    def test_a_cake_on_another_data_folder_is_not_this_one(self):
        other = tempfile.mkdtemp(prefix="agentcake-daemon-other-")
        self.addCleanup(shutil.rmtree, other, True)
        with self.answering({"ok": True, "home": other}):
            self.assertFalse(daemon.running_here())

    def test_an_answer_that_names_no_folder_is_not_this_one(self):
        previous = os.getcwd()
        os.chdir(self.home)  # an empty path reads as the current folder, here the data folder itself
        self.addCleanup(os.chdir, previous)
        for health in ({"ok": True}, {"ok": True, "home": ""}, {"ok": True, "home": None}):
            with self.subTest(health=health), self.answering(health):
                self.assertFalse(daemon.running_here())


def alive(pid):
    try:
        os.kill(pid, 0)  # signal 0: no signal, only whether the process exists
    except ProcessLookupError:
        return False
    return True


class Stop(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-daemon-stop-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)

    def stand_in(self, code):
        """A stand-in server's pid, written to cake.pid as `agentcake start` does; killed after the test."""
        launched = subprocess.run([sys.executable, "-I", "-c", LAUNCHER, code], capture_output=True, encoding="utf-8",
                                  check=True)
        pid = int(launched.stdout)
        self.addCleanup(kill, pid, command_of(pid))  # killed only while it is still the stand-in
        self.write_pid_file(str(pid))
        return pid

    def write_pid_file(self, content):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(content)

    def settings(self, **values):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump(values, f)

    def stop(self):
        """stop()'s exit code and printed text."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = daemon.stop()
        return code, out.getvalue().strip()

    def answering_as(self, pid, home=None):
        """A health answer from a cake with this data folder (or home) and this process id."""
        return mock.patch.object(daemon, "running", return_value={"ok": True, "home": home or self.home, "pid": pid})

    @staticmethod
    def no_signal():
        """os.kill that fails the test on any signal but 0, which only asks whether a process exists."""
        really_kill = os.kill

        def kill(pid, signum):
            if signum != 0:
                raise AssertionError(f"signal {signum} sent to process {pid}")
            return really_kill(pid, signum)
        return mock.patch("os.kill", side_effect=kill)

    def unsure(self, pid):
        return text("stop_unsure_running", pid=pid, pid_file=paths.tilde(paths.pid_file()), port=load_cfg()["port"])

    @unittest.skipIf(os.name == "nt", SIGNALS)
    def test_stop_returns_once_the_process_has_exited(self):
        pid = self.stand_in(SLOW_TO_EXIT)
        with self.answering_as(pid):
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(alive(pid), "stop said stopped while the process still ran")
        self.assertFalse(os.path.exists(paths.pid_file()))

    @unittest.skipIf(os.name == "nt", SIGNALS)
    def test_a_process_that_has_not_exited_in_time_is_reported_and_its_pid_file_kept(self):
        """It is the server, which got SIGTERM, by its command line just after and at the end of the wait: kill -9
        ends it. A second stop would find its page gone."""
        self.settings(stop_wait_s=0.2)
        pid = self.stand_in(IGNORES_SIGTERM)
        with self.answering_as(pid), mock.patch.object(processes, "serves", return_value=True):
            code, said = self.stop()
        self.assertEqual(code, 1)
        self.assertEqual(said, text("did_not_stop", pid=pid, seconds=0.2, log=paths.tilde(paths.log_file()),
                                    launcher=paths.launcher()))
        self.assertIn(f"kill -9 {pid}", said)
        self.assertNotIn(f"{paths.launcher()} stop", said)
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()), "kept: the server it names still runs")

    @unittest.skipIf(os.name == "nt", SIGNALS)
    def test_a_live_process_that_no_cake_answers_for_is_left_alone(self):
        """After a restart the id in cake.pid may be another program's: it was sent SIGTERM, and stop said stopped."""
        pid = self.stand_in(SLOW_TO_EXIT)  # it would end on SIGTERM
        with self.no_signal(), mock.patch.object(daemon, "running", return_value=None):
            code, said = self.stop()
        self.assertEqual((code, said), (1, self.unsure(pid)))
        self.assertLess(said.index(f"ps -p {pid} -o command="), said.index(f" kill {pid}"), "kill after the look")
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()), "kept: the process may be the server on another port")

    @unittest.skipIf(os.name == "nt", SIGNALS)
    def test_a_cake_of_another_folder_or_with_another_id_is_left_alone(self):
        """Another folder's with the id (a data folder copied with its cake.pid) is named, with its folder: the look
        and the wait said for any other process change nothing for a cake that answers (test_unsure_steps.py)."""
        pid = self.stand_in(SLOW_TO_EXIT)
        elsewhere = tempfile.mkdtemp(prefix="agentcake-daemon-stop-elsewhere-")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        named = text("stop_other_folder", pid=pid, pid_file=paths.tilde(paths.pid_file()), other=paths.tilde(elsewhere),
                     folder=paths.tilde(self.home), launcher=paths.launcher())
        for answering, said in ((self.answering_as(pid, home=elsewhere), named), (self.answering_as(pid + 1),
                                                                                    self.unsure(pid))):
            with self.subTest(said=said), self.no_signal(), answering:
                self.assertEqual(self.stop(), (1, said))
        self.assertTrue(alive(pid))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_sandbox_that_blocks_the_local_page_is_named_and_nothing_is_signalled(self):
        """An AI tool's sandbox without network access may connect to no local port: stop cannot check the process
        there, and what to do is to run it elsewhere, not to look for another program or port."""
        self.write_pid_file(str(os.getpid()))  # a live process: this test's own
        blocked = PermissionError(errno.EPERM, os.strerror(errno.EPERM))  # as macOS's sandbox refuses a connect
        with self.no_signal(), mock.patch("socket.create_connection", side_effect=blocked):
            code, said = self.stop()
        self.assertEqual((code, said), (1, text("stop_blocked", pid=os.getpid(), base=base_url(load_cfg()),
                                                error=os.strerror(errno.EPERM), launcher=paths.launcher())))
        self.assertIn(f"{paths.launcher()} stop", said)
        self.assertNotIn("kill", said)
        self.assertTrue(os.path.exists(paths.pid_file()))

    @unittest.skipIf(os.name == "nt", SIGNALS)
    def test_an_id_that_is_no_whole_number_is_not_the_pid_files(self):
        """JSON true equals 1 in Python, and 4242.0 equals 4242: /api/stop refuses both, and so does stop."""
        pid = self.stand_in(SLOW_TO_EXIT)
        for written, answered in ((str(pid), float(pid)), ("1", True)):  # 1: launchd, or Linux's init
            with self.subTest(answered=answered), self.no_signal(), self.answering_as(answered):
                self.write_pid_file(written)
                self.assertEqual(self.stop(), (1, self.unsure(int(written))))
        self.assertTrue(alive(pid))

    def test_without_a_pid_file_it_was_not_running(self):
        self.assertEqual(self.stop(), (0, text("was_not_running")))

    def test_the_pid_file_of_a_process_that_has_ended_is_removed(self):
        self.write_pid_file(str(NO_SUCH_PID))
        self.assertEqual(self.stop(), (0, text("was_not_running")))
        self.assertFalse(os.path.exists(paths.pid_file()))

    @unittest.skipIf(os.name == "nt", SIGNALS)
    def test_a_stop_that_is_not_allowed_is_reported_not_swallowed(self):
        # a sandbox (an AI tool's) or another user's process: os.kill fails with EPERM
        self.write_pid_file(str(NO_SUCH_PID))
        refused = PermissionError(errno.EPERM, os.strerror(errno.EPERM))
        with mock.patch("os.kill", side_effect=refused), self.answering_as(NO_SUCH_PID):
            code, said = self.stop()
        self.assertEqual(code, 1)
        self.assertEqual(said, text("stop_not_allowed", pid=NO_SUCH_PID, error=os.strerror(errno.EPERM),
                                    launcher=paths.launcher()))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_pid_file_without_a_pid_is_reported(self):
        self.write_pid_file("not a pid")
        code, said = self.stop()
        self.assertEqual(code, 1)
        self.assertEqual(said, text("stop_pid_invalid", file=paths.tilde(paths.pid_file()), launcher=paths.launcher()))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_a_pid_file_that_names_a_process_group_is_reported_and_nothing_is_signalled(self):
        """os.kill(0, SIGTERM) ends this process's whole group, and os.kill(-1, SIGTERM) every process of this user."""
        for content in ("0", "-1"):
            with self.subTest(content=content), mock.patch("os.kill") as kill:
                self.write_pid_file(content)
                code, said = self.stop()
                self.assertEqual((code, said), (1, text("stop_pid_invalid", file=paths.tilde(paths.pid_file()),
                                                        launcher=paths.launcher())))
                kill.assert_not_called()


class Start(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-daemon-start-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_server_is_this_python_in_utf8_mode_its_output_appended_to_cake_log(self):
        started = []

        def start_detached(command, log, env):
            started.append((command, log.name, log.mode))
            return mock.Mock(pid=4242), False

        with mock.patch.object(processes, "start_detached", start_detached), \
                mock.patch.object(daemon, "running", side_effect=[None, {"ok": True, "pid": 4242}]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(start_command.start(), 0)
        self.assertEqual(started, [([sys.executable, "-I", "-X", "utf8", paths.MAIN_FILE, "_serve"],
                                    paths.log_file(), "ab")])
        self.assertEqual(processes.read_pid(paths.pid_file()), 4242)

    def test_a_data_folder_named_in_another_script_reaches_cake_log(self):
        """The server prints its data folder to cake.log. Windows wrote that in the locale's code page, which has no
        数, and the server stopped with UnicodeEncodeError (on macOS and Linux the locale is UTF-8 already)."""
        env = dict(os.environ, CAKE_HOME=os.path.join(self.home, "数据-ü"))
        configured = subprocess.run(AGENTCAKE + ["config", "set", "lists_auto_update", "false"], env=env,
                                    capture_output=True, encoding="utf-8")  # a test never goes online
        self.assertEqual(configured.returncode, 0, configured.stdout + configured.stderr)
        self.addCleanup(stop_cake, env)  # also one slow to start
        started = subprocess.run(AGENTCAKE + ["start"], env=env, capture_output=True, encoding="utf-8")
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        with open(os.path.join(env["CAKE_HOME"], "cake.log"), encoding="utf-8") as log:
            self.assertIn(f"home={env['CAKE_HOME']}", log.read())

    def test_a_cake_that_answers_with_another_id_is_not_the_one_started(self):
        """Another server took the port first (two starts at once, say): the one started cannot bind it, and start
        does not call the other one its own."""
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 0.2, "start_poll_s": 0.05}, f)
        answers = iter([None])  # nothing runs yet; then another server answers
        out = io.StringIO()
        with mock.patch.object(processes, "start_detached", return_value=(mock.Mock(pid=4242), False)), \
                mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, {"ok": True, "pid": 555})), \
                contextlib.redirect_stdout(out):
            self.assertEqual(start_command.start(), 1)
        self.assertEqual(out.getvalue().strip(), text("did_not_start", log=paths.log_file()))
        self.assertEqual(processes.read_pid(paths.pid_file()), 4242, "not handed to a cake of no known folder")

    def test_a_start_that_lost_the_port_to_another_start_of_this_folder_hands_it_the_pid_file(self):
        """Two starts at once: each wrote cake.pid, and the server of only one could listen. Were the file left naming
        the server that ended, stop would find no process there and call the cake that runs not running."""
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 0.2, "start_poll_s": 0.05}, f)
        answers = iter([None])  # nothing runs yet; then the other start's server answers
        ended = mock.Mock(pid=4242, **{"poll.return_value": 1})  # this start's server, which could not listen
        out = io.StringIO()
        with mock.patch.object(processes, "start_detached", return_value=(ended, False)), \
                mock.patch.object(daemon, "running",
                                  side_effect=lambda *_: next(answers, {"ok": True, "home": self.home, "pid": 555})), \
                contextlib.redirect_stdout(out):
            self.assertEqual(start_command.start(), 0)
        self.assertEqual(out.getvalue().strip(), text("already_running", base=base_url(load_cfg())))
        self.assertEqual(processes.read_pid(paths.pid_file()), 555)

    def test_a_pid_file_this_account_cannot_write_ends_the_server_it_started(self):
        """cake.pid is written once the server runs: one this account may not write (here a folder in its place) left
        that server running without it, which stop then could not find, and start ended in a traceback (Codex's sixth
        review)."""
        os.mkdir(paths.pid_file())
        server = mock.Mock(pid=4242, **{"poll.return_value": None})
        out = io.StringIO()
        with mock.patch.object(processes, "start_detached", return_value=(server, False)), \
                mock.patch.object(daemon, "running", return_value=None), contextlib.redirect_stdout(out):
            code = start_command.start()
        server.terminate.assert_called_once_with()
        head, tail = text("start_pid_unwritten", file=paths.tilde(paths.pid_file()), error="\0").split("\0")
        said = out.getvalue().strip()  # the error in the system's words: Windows words a folder in the way its own way
        self.assertEqual(code, 1)
        self.assertTrue(said.startswith(head) and said.endswith(tail), said)


if __name__ == "__main__":
    unittest.main()
