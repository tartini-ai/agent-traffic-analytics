"""`agentcake serve` ends cleanly on SIGINT, SIGTERM and POST /api/stop: agentcake/server.py's serve().

    python3 -I -m unittest discover -s tests -p test_serve.py -v      (from the AgentCake folder)

serve runs in the foreground under systemd, in a container (where Python is PID 1 and gets no default action for
SIGTERM) and in a terminal (Ctrl+C is SIGINT). Each signal ends it with exit status 0, one line saying it stopped, no
traceback, and its port free again; so does POST /api/stop with its own process id, which `agentcake stop` sends on
Windows, while another id leaves it running. Every run uses a scratch CAKE_HOME and a free port. On Windows only the
POST runs: there send_signal(SIGTERM) ends a process at once (TerminateProcess), and SIGINT cannot be sent at all.
POST /api/stop names the server's own id as its health gives it. StopServing checks server.stop_serving with stand-in
listeners: asked by a request, serve() ends only once the thread answering it has sent its answer, or after
answer_wait_s, also one longer than a thread can wait; on a signal, at once.
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from agentcake import server, wording  # noqa: E402
from agentcake.api import stop  # noqa: E402
from cake_server import AGENTCAKE, START_TIMEOUT_S, POLL_S, free_port, http  # noqa: E402

NO_SIGNALS = "Windows ends a process at once on SIGTERM (TerminateProcess) and sends SIGINT to none: StopAsked runs"


class Run(unittest.TestCase):
    """What both kinds of ending share: a serve to end, and what a clean end leaves."""

    def start(self, *settings):
        home = tempfile.mkdtemp(prefix="agentcake-serve-")
        self.addCleanup(shutil.rmtree, home, True)
        self.port = free_port()
        env = dict(os.environ, CAKE_HOME=home, CAKE_PORT=str(self.port))
        for key, value in (("lists_auto_update", "false"),) + settings:  # a test never goes online (updates.py)
            subprocess.run(AGENTCAKE + ["config", "set", key, value], env=env, capture_output=True, check=True)
        process = subprocess.Popen(AGENTCAKE + ["serve"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   text=True, encoding="utf-8")
        self.addCleanup(lambda: process.poll() is None and process.kill())
        deadline = time.monotonic() + START_TIMEOUT_S
        while time.monotonic() < deadline:
            try:
                status, _, body = http(f"http://127.0.0.1:{self.port}/api/health")
            except OSError:  # not listening yet
                time.sleep(POLL_S)
                continue
            try:
                health = json.loads(body) if status == 200 else {}
            except ValueError:  # another program's page on the port: no cake's
                health = {}
            if isinstance(health, dict) and type(health.get("pid")) is int and health.get("home") == home:
                # not a cake that took the port, nor another program's answer (a JSON list, say), nor one that names
                # no id (a release before 0.6.5): the server's own id, which from a venv on Windows is not the
                # process started, a launcher (CPython bpo-35797). Its folder as this test wrote it (serve names its
                # CAKE_HOME by os.path.abspath): never looked up, which could reach a share the answer names.
                self.server_pid = health["pid"]
                return process
            time.sleep(POLL_S)
        process.kill()  # before its output is read: a serve that still runs would keep the pipe open
        raise AssertionError("agentcake serve did not answer: " + process.communicate(timeout=START_TIMEOUT_S)[0])

    def stop_with(self, process, signum):
        process.send_signal(signum)
        output, _ = process.communicate(timeout=START_TIMEOUT_S)
        return process.returncode, output

    def ask_to_stop(self, pid):
        """(status, answer) of POST /api/stop naming pid, sent as `agentcake stop` sends it."""
        base = f"http://127.0.0.1:{self.port}"
        status, _, body = http(base + stop.ROUTE, json.dumps({"pid": pid}).encode(),
                               {"Content-Type": "application/json", "Origin": base}, "POST")
        return status, json.loads(body)

    def assert_clean(self, code, output):
        self.assertEqual(code, 0, output)
        self.assertNotIn("Traceback", output)
        self.assertNotIn("KeyboardInterrupt", output)
        self.assertEqual(output.splitlines()[-1], wording.text("serve_stopped"))

    def assert_port_free(self):
        with socket.socket() as listener:
            if os.name != "nt":  # as the server binds it (http.server), past connections still closing; on Windows
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # it would bind a port in use too
            listener.bind(("127.0.0.1", self.port))


@unittest.skipIf(os.name == "nt", NO_SIGNALS)
class Serve(Run):
    def test_sigterm_ends_it_cleanly(self):
        self.assert_clean(*self.stop_with(self.start(), signal.SIGTERM))

    def test_sigint_ends_it_cleanly(self):
        self.assert_clean(*self.stop_with(self.start(), signal.SIGINT))

    def test_server_mode_ends_with_both_listeners(self):
        public = free_port()
        process = self.start(("public_listen", f"127.0.0.1:{public}"), ("path_prefix", "/cake"))
        self.assertEqual(http(f"http://127.0.0.1:{public}/cake/healthz")[0], 200)
        self.assert_clean(*self.stop_with(process, signal.SIGTERM))

    def test_a_signal_while_a_request_waits_still_ends_it(self):
        process = self.start()
        with socket.create_connection(("127.0.0.1", self.port)):  # a client that connected and sends nothing
            self.assert_clean(*self.stop_with(process, signal.SIGTERM))


class StopAsked(Run):
    def test_its_own_id_ends_it_cleanly_with_its_port_free(self):
        process = self.start()
        self.assertEqual(self.ask_to_stop(self.server_pid), (200, {"pid": self.server_pid}))
        output, _ = process.communicate(timeout=START_TIMEOUT_S)
        self.assert_clean(process.returncode, output)
        self.assert_port_free()

    def test_server_mode_ends_with_both_listeners(self):
        public = free_port()
        process = self.start(("public_listen", f"127.0.0.1:{public}"), ("path_prefix", "/cake"))
        self.assertEqual(self.ask_to_stop(self.server_pid)[0], 200)
        output, _ = process.communicate(timeout=START_TIMEOUT_S)
        self.assert_clean(process.returncode, output)
        with self.assertRaises(OSError, msg="the public listener still answers"):
            http(f"http://127.0.0.1:{public}/cake/healthz")

    def test_another_id_leaves_it_running(self):
        process = self.start()
        status, answer = self.ask_to_stop(self.server_pid + 1)
        self.assertEqual(status, 409, answer)
        self.assertEqual(http(f"http://127.0.0.1:{self.port}/api/health")[0], 200)
        self.assertIsNone(process.poll())
        self.assertEqual(self.ask_to_stop(self.server_pid)[0], 200)  # its own id still ends it, on every system
        output, _ = process.communicate(timeout=START_TIMEOUT_S)
        self.assert_clean(process.returncode, output)


class StopServing(unittest.TestCase):
    """The process may end as soon as serve_forever() returns, and a request's thread is a daemon thread (Listener)
    that would end with it: the answer to POST /api/stop must be out before the listeners shut down."""
    WAIT_S = 30  # far longer than any step here takes

    def setUp(self):
        self.order, self.shut = [], threading.Event()
        self.listener = mock.Mock()
        self.listener.shutdown.side_effect = lambda: (self.order.append("shut down"), self.shut.set())
        self.go = threading.Event()

    def answering(self):
        """A stand-in for the thread that answers the request: it sends its answer once the test lets it go."""
        thread = threading.Thread(target=lambda: self.go.wait(self.WAIT_S) and self.order.append("answered"))
        thread.start()
        self.addCleanup(thread.join, self.WAIT_S)
        self.addCleanup(self.go.set)  # before the join: cleanups run last first
        return thread

    def test_asked_by_a_request_it_ends_once_the_answer_is_out(self):
        server.stop_serving([self.listener], self.answering(), answer_wait_s=self.WAIT_S)
        self.assertFalse(self.shut.wait(0.2), "shut down while the answer was still being sent")
        self.go.set()
        self.assertTrue(self.shut.wait(self.WAIT_S))
        self.assertEqual(self.order, ["answered", "shut down"])

    def test_an_answer_not_out_in_time_holds_it_up_no_longer(self):
        started = time.monotonic()
        server.stop_serving([self.listener], self.answering(), answer_wait_s=0.2)
        self.assertTrue(self.shut.wait(self.WAIT_S))
        self.assertLess(time.monotonic() - started, self.WAIT_S / 2)
        self.assertEqual(self.order, ["shut down"])

    def test_an_answer_wait_longer_than_a_thread_can_wait_still_ends_it(self):
        """health_timeout_s is a setting the user may raise: past threading.TIMEOUT_MAX the join raised OverflowError
        in the thread that was to shut the listeners down, and serve() never ended."""
        server.stop_serving([self.listener], self.answering(), answer_wait_s=10 ** 400)
        self.go.set()
        self.assertTrue(self.shut.wait(self.WAIT_S))
        self.assertEqual(self.order, ["answered", "shut down"])

    def test_on_a_signal_it_ends_at_once(self):
        server.stop_serving([self.listener])
        self.assertTrue(self.shut.wait(self.WAIT_S))


if __name__ == "__main__":
    unittest.main()
