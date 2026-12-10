"""start and the AgentCake already answering on its port: this data folder's is running already; another's is named.

    CAKE_HOME="$(mktemp -d)" python3 -I -m unittest discover -s tests -p test_start_answered.py -v

start says the cake is already running only when the AgentCake answering on the configured port keeps its data in
this $CAKE_HOME (its /api/health names its folder, which local_answers.here compares, as stop does). It used to say so
of any answer: another CAKE_HOME's cake on the port, or a server an SSH tunnel brings to this computer's port, and
nothing started. Such an answer is now named for what it is, with what to do (start_other_folder), nothing started and
cake.pid as it was; so is an answer that names no folder. A start that another process keeps from the data folder
(owner.lock) names that process, as when nothing answers, unless this folder's own cake answers by then (another
start's server). The checks in this process stand the answer in; the last one runs two real cakes, one on the other's
port.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_server import AGENTCAKE, START_TIMEOUT_S, free_port, http, pages_stub, stop_cake  # noqa: E402
from test_owner_lock import owned_elsewhere, waits_in_no_time  # noqa: E402
from agentcake import config, daemon, locks, paths, processes, start_command, wording  # noqa: E402


class Answered(unittest.TestCase):
    """What start says, the answer on its port stood in."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-start-answered-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        env.start()
        self.addCleanup(env.stop)

    def start(self, health):
        """start's exit code and what it printed, with health answering on its port; it starts nothing."""
        out = io.StringIO()
        with mock.patch.object(daemon, "running", return_value=health), \
                mock.patch.object(processes, "start_detached") as starts, contextlib.redirect_stdout(out):
            code = start_command.start()
        starts.assert_not_called()
        self.assertFalse(os.path.exists(paths.pid_file()), "cake.pid not written")
        return code, out.getvalue()

    def assert_another_folders(self, health):
        """start, with health answering, says the AgentCake on its port is another folder's, exit 1."""
        code, out = self.start(health)
        self.assertEqual(code, 1, out)  # not "already running"
        said = wording.text("start_other_folder", port=config.load_cfg()["port"], folder=paths.tilde(paths.home()),
                            launcher=paths.launcher())
        self.assertEqual(out, said + "\n")

    def test_this_folders_cake_is_already_running(self):
        said = wording.text("already_running", base=daemon.base_url(config.load_cfg()))
        self.assertEqual(self.start({"ok": True, "pid": 4242, "home": self.home}), (0, said + "\n"))

    def test_another_folders_cake_is_named_and_nothing_starts(self):
        """Another CAKE_HOME's cake on this port, or a server an SSH tunnel brings to it."""
        elsewhere = tempfile.mkdtemp(prefix="agentcake-elsewhere-")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        self.assert_another_folders({"ok": True, "pid": 4242, "home": elsewhere})

    def test_an_answer_that_names_no_folder_is_not_this_folders_cake(self):
        for health in ({"ok": True, "pid": 4242}, {"ok": True, "home": None}, {"ok": True, "home": ""}):
            with self.subTest(health=health):
                self.assert_another_folders(health)

    def test_a_start_kept_from_its_folder_names_the_process_though_another_folders_cake_came_up(self):
        """Nothing answered at first, and another process kept the data folder past owner_wait_s. An AgentCake that
        answers by then is another start's server only when its health names this folder: another folder's is not."""
        elsewhere = tempfile.mkdtemp(prefix="agentcake-elsewhere-")
        self.addCleanup(shutil.rmtree, elsewhere, True)
        answers, health, out = iter([None]), {"ok": True, "pid": 4242, "home": elsewhere}, io.StringIO()
        with owned_elsewhere() as holder, waits_in_no_time(), \
                mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, health)), \
                mock.patch.object(processes, "start_detached") as starts, contextlib.redirect_stdout(out):
            code = start_command.start()
        starts.assert_not_called()
        self.assertEqual((code, out.getvalue()), (1, f"{locks.Owned(self.home, holder.pid)}\n"))
        self.assertFalse(os.path.exists(paths.pid_file()), "cake.pid not written")


class TwoCakes(unittest.TestCase):
    """A real cake of one folder on a port, then start of another folder's cake on the same port."""

    def cake_env(self, port):
        env = dict(os.environ, CAKE_HOME=tempfile.mkdtemp(prefix="agentcake-two-cakes-"), CAKE_PORT=port,
                   CAKE_WEB_DIR=pages_stub())
        self.addCleanup(shutil.rmtree, env["CAKE_HOME"], True)
        self.addCleanup(shutil.rmtree, env["CAKE_WEB_DIR"], True)
        configured = self.cake(env, "config", "set", "lists_auto_update", "false")  # a test never goes online
        self.assertEqual(configured.returncode, 0, configured.stdout + configured.stderr)
        return env

    @staticmethod
    def cake(env, *args):
        return subprocess.run(AGENTCAKE + list(args), env=env, capture_output=True, text=True, encoding="utf-8",
                              timeout=START_TIMEOUT_S * 3)

    def test_start_names_the_cake_of_another_folder_on_its_port(self):
        port = str(free_port())
        first, second = self.cake_env(port), self.cake_env(port)
        self.addCleanup(stop_cake, first)
        started = self.cake(first, "start")
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        out = self.cake(second, "start")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        with mock.patch.dict(os.environ, {"CAKE_HOME": second["CAKE_HOME"]}):
            begin, end = wording.text("start_other_folder", port=port, folder=paths.tilde(paths.home()),
                                      launcher="\0").split("\0")  # the launcher depends on how the command was run
        self.assertTrue(out.stdout.startswith(begin) and out.stdout.endswith(end + "\n"), out.stdout)
        self.assertFalse(os.path.exists(os.path.join(second["CAKE_HOME"], "cake.pid")), "cake.pid not written")
        status, _, body = http(f"http://127.0.0.1:{port}/api/health")
        self.assertEqual((status, json.loads(body)["home"]), (200, first["CAKE_HOME"]), "the first cake answers")


if __name__ == "__main__":
    unittest.main()
