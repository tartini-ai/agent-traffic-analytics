"""The server owns its data folder from start to end (owner.lock: agentcake/locks.py owner()), and start asks for it.

    CAKE_HOME="$(mktemp -d)" python3 -I -m unittest discover -s tests -p test_serve_owner.py -v

serve (`agentcake serve`, and the server `agentcake start` starts) takes the data folder's owner.lock before it writes
anything or binds a port, and holds it until it returns. One that cannot have it within owner_wait_s says which process
has which folder (locks.Owned) and exits 1, with no port bound and nothing written. start asks for the folder before it
starts a server, and lets it go at once: a second cake of the same folder, on another port, says which process has it
instead of starting a server that would give up, and cake.pid keeps naming the server that runs; when another start's
server took the folder meanwhile and answers by then, the cake runs, as start says. The update program serve starts
never has the folder: once serve has ended, the folder is free while that program runs on. The checks in this process
run with this system's lock and, on other systems, with the Windows branch (test_locks.py's stand-in msvcrt); the
others start real processes.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_server import AGENTCAKE, POLL_S, ROOT, START_TIMEOUT_S, free_port, http, listening, pages_stub, \
    stop_cake  # noqa: E402
from test_locks import StandInMsvcrt  # noqa: E402
from test_owner_lock import ask_elsewhere, owned_elsewhere, waits_in_no_time  # noqa: E402
from agentcake import config, daemon, locks, paths, processes, server, start_command, wording  # noqa: E402
from agentcake.datafiles import load  # noqa: E402

# The update program's stand-in: writes its process id to the file its first argument names, then runs until the file
# its second argument names exists, that file's folder is gone, or the seconds its third argument names have passed:
# a test cut short leaves nothing running (the test's cleanup makes the file, waits for the end, removes the folder).
UPDATE_STAND_IN = ("import os, sys, time\n"
                   "with open(sys.argv[1] + '.part', 'w', encoding='utf-8') as f:\n"
                   "    f.write(str(os.getpid()))\n"
                   "os.replace(sys.argv[1] + '.part', sys.argv[1])\n"
                   "go, end = sys.argv[2], time.monotonic() + float(sys.argv[3])\n"
                   "while not os.path.exists(go) and os.path.isdir(os.path.dirname(go)) and time.monotonic() < end:\n"
                   "    time.sleep(0.01)\n")
UPDATE_LIMIT_S = START_TIMEOUT_S * 6  # longer than the test takes: it ends by itself only when the test was cut short
# A real server whose monthly update is due at once and starts UPDATE_STAND_IN as updates.check starts the update
# program (processes.child_options): arguments the repository, the stand-in's code, then the stand-in's own.
UPDATING_SERVER = ("import sys\n"
                   "sys.path.insert(0, sys.argv[1])\n"
                   "from agentcake import server, updates\n"
                   "updates.first_wait = lambda *_: 0\n"
                   "updates.due = lambda *_: ['lists']\n"
                   "updates.child_command = lambda parts: [sys.executable, '-I', '-c', *sys.argv[2:]]\n"
                   "sys.exit(server.serve())\n")
QUICK_START = {"start_wait_s": 0.2, "start_poll_s": 0.05}  # how long start waits for a server stood in


def stop_servers(*envs):
    """Stops the cake that answers on each env's port with env's folder, whichever start wrote cake.pid last (before
    owner.lock, a second cake of a folder ran beside the first)."""
    for env in envs:
        try:
            status, _, body = http(f"http://127.0.0.1:{env['CAKE_PORT']}/api/health")
        except OSError:  # nothing listens there
            continue
        health = json.loads(body) if status == 200 else {}
        if health.get("home") == env["CAKE_HOME"] and type(health.get("pid")) is int:
            with open(os.path.join(env["CAKE_HOME"], "cake.pid"), "w", encoding="utf-8") as f:
                f.write(str(health["pid"]))
            stop_cake(env)


class Home:
    """A data folder of the test's own: CAKE_HOME here, and in env for the processes it starts, with a free port."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-serve-owner-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.env = dict(os.environ, CAKE_HOME=self.home, CAKE_PORT=str(free_port()))
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": self.env["CAKE_PORT"]})
        patch.start()
        self.addCleanup(patch.stop)


class InThisProcess(Home):
    """serve() and start() while another process owns the folder, its wait taken in no time."""

    def test_serve_says_which_process_has_the_folder_and_neither_writes_nor_listens(self):
        out = io.StringIO()
        with owned_elsewhere() as holder, waits_in_no_time() as waits, \
                mock.patch.object(server, "ensure_cfg") as configures, \
                mock.patch.object(server, "make_listeners", return_value=(mock.Mock(), None)) as listens, \
                mock.patch.object(server, "stop_on_signals"), mock.patch.object(server.maintenance, "start"), \
                mock.patch.object(server.updates, "start"), contextlib.redirect_stdout(out):
            self.assertEqual(server.serve(), 1)
        self.assertAlmostEqual(sum(waits), load("data/files.json")["owner_wait_s"])
        configures.assert_not_called()
        listens.assert_not_called()
        self.assertEqual(out.getvalue(), f"{locks.Owned(self.home, holder.pid)}\n")

    def test_start_says_which_process_has_the_folder_and_starts_no_server(self):
        self.quick_start()
        out = io.StringIO()
        with owned_elsewhere() as holder, waits_in_no_time(), mock.patch.object(daemon, "running", return_value=None), \
                mock.patch.object(processes, "start_detached", return_value=(self.ended(), False)) as starts, \
                contextlib.redirect_stdout(out):
            self.assertEqual(start_command.start(), 1)
        starts.assert_not_called()
        self.assertEqual(out.getvalue(), f"{locks.Owned(self.home, holder.pid)}\n")
        self.assertFalse(os.path.exists(paths.pid_file()), "cake.pid not written")

    def test_a_start_whose_server_another_start_beat_says_the_cake_runs(self):
        """Two starts at once: the other's server took the folder while this start waited for it, and answers now."""
        self.quick_start()
        answers, out = iter([None]), io.StringIO()  # nothing answers yet; then the other start's server
        health = {"ok": True, "pid": 555, "home": self.home}
        with owned_elsewhere(), waits_in_no_time(), \
                mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, health)), \
                mock.patch.object(processes, "start_detached", return_value=(self.ended(), False)) as starts, \
                contextlib.redirect_stdout(out):
            self.assertEqual(start_command.start(), 0)
        starts.assert_not_called()
        said = wording.text("already_running", base=daemon.base_url(config.load_cfg()))
        self.assertEqual(out.getvalue(), said + "\n")

    def test_start_lets_the_folder_go_before_it_starts_the_server(self):
        """Else the server would wait for the start that started it, and give up."""
        told = []

        def start_detached(command, log, env):
            told.append(ask_elsewhere(wait=False))
            return mock.Mock(pid=4242), False

        with mock.patch.object(processes, "start_detached", start_detached), \
                mock.patch.object(daemon, "running", side_effect=[None, {"ok": True, "pid": 4242}]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(start_command.start(), 0)
        self.assertEqual(told, ["held"])

    def quick_start(self):
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump(QUICK_START, f)

    @staticmethod
    def ended():
        """A server stood in that has ended (it could not have the folder)."""
        return mock.Mock(pid=4242, **{"poll.return_value": 1})


class ThisSystemsLock(InThisProcess, unittest.TestCase):
    """flock here; msvcrt.locking on Windows."""


@unittest.skipIf(locks.WINDOWS, "on Windows, ThisSystemsLock runs the real msvcrt")
class WindowsBranch(InThisProcess, unittest.TestCase):
    """The Windows branch of locks.py on this system, with the stand-in msvcrt; the other process runs this system's
    own lock, which holds the same file against it as Windows' does."""

    def setUp(self):
        super().setUp()
        for patch in (mock.patch.object(locks, "WINDOWS", True),
                      mock.patch.dict(sys.modules, {"msvcrt": StandInMsvcrt()})):
            patch.start()
            self.addCleanup(patch.stop)


class RealProcesses(Home, unittest.TestCase):
    """`agentcake serve` and `start` as people run them."""

    def setUp(self):
        super().setUp()
        self.env["CAKE_WEB_DIR"] = pages_stub()
        self.addCleanup(shutil.rmtree, self.env["CAKE_WEB_DIR"], True)
        configured = self.cake("config", "set", "lists_auto_update", "false")  # a test never goes online
        self.assertEqual(configured.returncode, 0, configured.stdout + configured.stderr)

    def cake(self, *args, env=None):
        return subprocess.run(AGENTCAKE + list(args), env=env or self.env, capture_output=True, text=True,
                              encoding="utf-8", timeout=START_TIMEOUT_S * 3)

    def serving(self, *command):
        """A server started with command (`agentcake serve` when none), once it listens; ended after the test."""
        process = subprocess.Popen(list(command) or AGENTCAKE + ["serve"], env=self.env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait, START_TIMEOUT_S)
        self.addCleanup(process.terminate)  # no signal once it has ended
        deadline = time.monotonic() + START_TIMEOUT_S
        while not listening(int(self.env["CAKE_PORT"])):
            if process.poll() is not None or time.monotonic() > deadline:
                raise AssertionError(f"the server did not come up (exit {process.poll()})")
            time.sleep(POLL_S)
        return process

    def assert_refusal(self, said, pid):
        """said is the refusal of a command for process pid, whatever launcher the command names in it."""
        first, last = wording.text("data_folder_in_use", pid=pid, folder=paths.tilde(self.home),
                                   launcher="\0").split("\0")
        self.assertTrue(said.startswith(first) and said.endswith(last + "\n"), said)

    def test_a_server_owns_its_folder_while_it_runs_and_lets_it_go_when_it_ends(self):
        process = self.serving()
        self.assertEqual(ask_elsewhere(wait=False), f"Owned {process.pid}")
        process.terminate()
        process.wait(START_TIMEOUT_S)
        self.assertEqual(ask_elsewhere(), "held")  # Windows lets go of an ended process's lock a little later

    def test_serve_refuses_a_folder_another_process_owns_and_writes_nothing(self):
        with owned_elsewhere() as holder:
            before = sorted(os.listdir(self.home))
            out = self.cake("serve")
            after = sorted(os.listdir(self.home))
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assert_refusal(out.stdout, holder.pid)
        self.assertEqual(after, before, "nothing written")

    def test_a_second_cake_of_the_folder_says_which_process_has_it(self):
        """A second cake of one folder on another port ran beside the first, both writing cake.db and the chunks."""
        other = dict(self.env, CAKE_PORT=str(free_port()))
        self.addCleanup(stop_servers, self.env, other)
        started = self.cake("start")
        self.assertEqual(started.returncode, 0, started.stdout)
        first = processes.read_pid(paths.pid_file())
        out = self.cake("start", env=other)
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assert_refusal(out.stdout, first)
        self.assertEqual(processes.read_pid(paths.pid_file()), first, "cake.pid names the server that runs")
        self.assertFalse(listening(int(other["CAKE_PORT"])))

    def test_a_start_straight_after_stop_has_the_folder(self):
        self.addCleanup(stop_cake, self.env)
        for _ in range(2):
            started = self.cake("start")
            self.assertEqual(started.returncode, 0, started.stdout)
            stopped = self.cake("stop")
            self.assertEqual(stopped.returncode, 0, stopped.stdout)

    def test_a_server_killed_leaves_the_folder_to_the_next(self):
        process = self.serving()
        process.kill()  # SIGKILL; TerminateProcess on Windows: nothing of serve's own runs
        process.wait(START_TIMEOUT_S)
        self.addCleanup(stop_cake, self.env)
        started = self.cake("start")
        self.assertEqual(started.returncode, 0, started.stdout)

    def test_the_update_program_a_server_started_does_not_keep_the_folder(self):
        """The monthly update runs in a program of its own, which goes on when serve ends (it may take minutes): were
        it given serve's lock, the next server could not have the folder until that program ended."""
        folder = tempfile.mkdtemp(prefix="agentcake-update-")
        self.addCleanup(shutil.rmtree, folder, True)
        named, go = os.path.join(folder, "pid"), os.path.join(folder, "go")
        self.addCleanup(self.update_ends, named, go)  # before the folder goes: cleanups run last added first
        process = self.serving(sys.executable, "-I", "-c", UPDATING_SERVER, ROOT, UPDATE_STAND_IN, named, go,
                               str(UPDATE_LIMIT_S))
        deadline = time.monotonic() + START_TIMEOUT_S
        while not os.path.exists(named):
            self.assertLess(time.monotonic(), deadline, "the update program did not start")
            time.sleep(POLL_S)
        with open(named, encoding="utf-8") as f:
            program = int(f.read())
        self.assertEqual(ask_elsewhere(wait=False), f"Owned {process.pid}")
        process.terminate()
        process.wait(START_TIMEOUT_S)
        self.assertTrue(processes.alive(program), "the update program goes on")
        self.assertEqual(ask_elsewhere(), "held")

    def update_ends(self, named, go):
        """The update program's end: the file it waits for, then its exit, before its folder is removed. A folder
        removed straight after the file was made took the file away before the program looked, and it ran on."""
        open(go, "wb").close()
        if not os.path.exists(named):  # it never started (one that starts late finds the file at once)
            return
        with open(named, encoding="utf-8") as f:
            program = int(f.read())
        deadline = time.monotonic() + START_TIMEOUT_S
        while processes.alive(program):
            self.assertLess(time.monotonic(), deadline, "the update program did not end")
            time.sleep(POLL_S)


if __name__ == "__main__":
    unittest.main()
