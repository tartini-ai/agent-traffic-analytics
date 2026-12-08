"""daemon.ask() and running(): what each answer to the requests that `agentcake stop` (on Windows) and `delete` send
to the running cake becomes. An answer cut short is an OSError, also a 200 cut short before its length; an error keeps
its status when its words are cut short; a redirect is an error answer and is not followed (nor by running()); and a
Python started where a proxy is set still asks the local page directly.

    python3 -I -m unittest discover -s tests -p test_daemon_ask.py -v      (from the AgentCake folder)
"""
import contextlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import daemon  # noqa: E402
from agentcake.config import load_cfg  # noqa: E402
from cake_server import free_port  # noqa: E402


def http_answer(status, body, length=None):
    """The bytes of an HTTP answer with this JSON body, whose Content-Length may claim more than it holds."""
    return (f"HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: "
            f"{len(body) if length is None else length}\r\nConnection: close\r\n\r\n").encode() + body


class Canned:
    """A server on this computer for one request: it reads the request whole, answers it with the bytes given, and
    hangs up; it waits for the request, and for each of its parts, up to WAIT_S. requests: how many it answered."""
    WAIT_S = 30

    def __init__(self, test, answer):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.listener.settimeout(self.WAIT_S)
        test.addCleanup(self.listener.close)
        self.port = self.listener.getsockname()[1]
        self.requests = 0
        threading.Thread(target=self.serve, args=(answer,), daemon=True).start()

    def serve(self, answer):
        with contextlib.suppress(OSError):  # none came in time, the client hung up, or the listener closed
            connection, _ = self.listener.accept()
            with connection:
                connection.settimeout(self.WAIT_S)
                if self.read_request(connection):
                    self.requests += 1  # before the answer, which the client may have read before a count after it
                    connection.sendall(answer)

    @staticmethod
    def read_request(connection):
        """Whether a whole request came: its head, and as much body as its Content-Length says."""
        request = b""
        while b"\r\n\r\n" not in request:
            part = connection.recv(65536)
            if not part:
                return False
            request += part
        head, _, body = request.partition(b"\r\n\r\n")
        length = re.search(rb"(?im)^content-length:\s*(\d+)", head)
        while length and len(body) < int(length.group(1)):
            part = connection.recv(65536)
            if not part:
                return False
            body += part
        return True


# Asks the local page at argv[2] and the health of port argv[3] as stop does, from the AgentCake folder argv[1], and
# prints both answers.
ASKS_BOTH = """\
import json, sys
sys.path.insert(0, sys.argv[1])
from agentcake import daemon
from agentcake.config import load_cfg
print(json.dumps(daemon.ask(sys.argv[2], "/api/stop", {"pid": 4242}, 30)))
print(json.dumps(daemon.running(dict(load_cfg(), port=int(sys.argv[3])))))
"""


class Ask(unittest.TestCase):
    """daemon.ask: what each answer to the POST becomes for stop and delete."""
    WAIT_S = 30

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-daemon-ask-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)

    def ask(self, answer):
        canned = Canned(self, answer)
        return daemon.ask(f"http://127.0.0.1:{canned.port}", "/api/stop", {"pid": 4242}, self.WAIT_S)

    def test_a_json_answer(self):
        self.assertEqual(self.ask(http_answer("200 OK", b'{"pid": 4242}')), {"pid": 4242})

    def test_an_answer_cut_short_is_an_oserror(self):
        """The server may end inside its answer: stop then waits for the process, and delete reports a failure."""
        with self.assertRaises(OSError) as raised:
            self.ask(http_answer("200 OK", b'{"pid"', length=40))
        self.assertIn("IncompleteRead", str(raised.exception))

    def test_a_success_cut_short_before_its_length_is_an_oserror_too(self):
        """Ended after its first headers, a 200 has no Content-Length to check: urllib reads an empty body."""
        with self.assertRaises(OSError):
            self.ask(b"HTTP/1.0 200 OK\r\nContent-Type: application/json\r\n")

    def test_a_redirect_is_an_error_answer_and_no_request_goes_elsewhere(self):
        """Whatever listens on the port may answer with a redirect: neither the health check nor the request (which a
        302 turns into a GET) goes to the address it names."""
        elsewhere = Canned(self, http_answer("200 OK", b'{"ok": true, "pid": 4242}'))
        moved = (f"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1:{elsewhere.port}/\r\n"
                 "Content-Length: 0\r\nConnection: close\r\n\r\n").encode()
        with self.assertRaises(daemon.ErrorAnswer) as raised:
            self.ask(moved)
        self.assertEqual(raised.exception.status, 302)
        health = Canned(self, moved)
        self.assertIsNone(daemon.running(dict(load_cfg(), port=health.port)))
        self.assertEqual(health.requests, 1)
        self.assertEqual(elsewhere.requests, 0)

    def test_a_redirect_to_an_address_no_url_can_have_is_an_error_answer_too(self):
        """urllib reads the address of a redirect it follows before it asks whether to follow it."""
        for status in ("301 Moved Permanently", "302 Found", "303 See Other", "307 Temporary Redirect",
                       "308 Permanent Redirect"):
            moved = (f"HTTP/1.1 {status}\r\nLocation: http://[no-address/\r\n"
                     "Content-Length: 0\r\nConnection: close\r\n\r\n").encode()
            with self.subTest(status=status):
                with self.assertRaises(daemon.ErrorAnswer) as raised:
                    self.ask(moved)
                self.assertEqual(raised.exception.status, int(status.split()[0]))

    def test_an_error_keeps_its_status_and_its_words(self):
        with self.assertRaises(daemon.ErrorAnswer) as raised:
            self.ask(http_answer("409 Conflict", b'{"error": "another process"}'))
        self.assertEqual((raised.exception.status, str(raised.exception)), (409, "another process"))

    def test_an_error_whose_words_are_cut_short_keeps_its_status(self):
        with self.assertRaises(daemon.ErrorAnswer) as raised:
            self.ask(http_answer("409 Conflict", b'{"err', length=40))
        self.assertEqual((raised.exception.status, str(raised.exception)), (409, "HTTP 409"))

    def test_the_local_page_is_asked_directly_by_a_python_started_where_a_proxy_is_set(self):
        """urllib sends a request for 127.0.0.1 to HTTP_PROXY too, unless NO_PROXY names it, and an opener takes the
        proxies of the moment it is made: so the proxy is set before daemon is imported, in a Python of its own."""
        asked = Canned(self, http_answer("200 OK", b'{"pid": 4242}'))
        health = Canned(self, http_answer("200 OK", b'{"ok": true}'))
        no_proxy = f"http://127.0.0.1:{free_port()}"  # nothing listens there
        env = dict(os.environ, http_proxy=no_proxy, HTTP_PROXY=no_proxy, no_proxy="", NO_PROXY="")
        out = subprocess.run([sys.executable, "-I", "-c", ASKS_BOTH, ROOT, f"http://127.0.0.1:{asked.port}",
                              str(health.port)], env=env, capture_output=True, encoding="utf-8", timeout=self.WAIT_S)
        self.assertEqual(out.stdout.splitlines(), ['{"pid": 4242}', '{"ok": true}'], out.stderr)


if __name__ == "__main__":
    unittest.main()
