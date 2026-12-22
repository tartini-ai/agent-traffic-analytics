"""A HEAD is answered as the GET of its path, without the body, on every listener.

    python3 -I -m unittest discover -s tests -p test_head_requests.py -v      (from the AgentCake folder)

RFC 9110 9.1: every general-purpose server supports GET and HEAD; 9.3.2: a HEAD's answer has the headers its GET's would
have, and no content. Many health checks and uptime monitors send one. The dashboard at a web address, whose API answers
are gzipped, is in test_compression.py, and its login in test_dashboard_requests.py.
"""
import os
import socket
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cake_server import PREFIX, START_TIMEOUT_S, CakeServer  # noqa: E402


def answer(port, method, path, more=""):
    """(the status, the headers but Date, what came after them) of a listener's answer on 127.0.0.1:port."""
    with socket.create_connection(("127.0.0.1", port), timeout=START_TIMEOUT_S) as s:
        s.sendall(f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n{more}\r\n".encode())
        head, _, rest = s.makefile("rb").read().partition(b"\r\n\r\n")
    status, *headers = head.split(b"\r\n")
    return int(status.split()[1]), [line for line in headers if not line.startswith(b"Date:")], rest


class HeadRequests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = CakeServer(trust_lb=True)
        cls.addClassCleanup(cls.server.remove)

    def test_each_listener_answers_it_as_its_get(self):
        public, local = self.server.public_port, self.server.local_port
        for port, path, status in ((public, PREFIX + "/healthz", 200), (public, PREFIX + "/cake.js", 200),
                                   (public, PREFIX + "/api/overview", 404), (public, "/", 404),
                                   (local, "/", 200), (local, "/cake.js", 200), (local, "/api/settings", 200)):
            with self.subTest(path=path, listener="public" if port == public else "local"):
                got, headers, body = answer(port, "GET", path)
                length = dict(h.split(b": ") for h in headers)[b"Content-Length"]
                self.assertEqual((got, len(body)), (status, int(length)))
                self.assertEqual(answer(port, "HEAD", path), (status, headers, b""))

    def test_a_copy_still_current_is_304_for_both(self):
        _, headers, _ = answer(self.server.public_port, "GET", PREFIX + "/cake.js")
        etag = dict(h.split(b": ") for h in headers)[b"ETag"].decode()
        current = answer(self.server.public_port, "GET", PREFIX + "/cake.js", f"If-None-Match: {etag}\r\n")
        self.assertEqual((current[0], current[2]), (304, b""))
        self.assertEqual(answer(self.server.public_port, "HEAD", PREFIX + "/cake.js", f"If-None-Match: {etag}\r\n"),
                         current)

    def test_a_method_is_a_word_of_its_own_in_its_own_case(self):
        """RFC 9110 9.1: methods are case-sensitive, so head and Head are none this server knows: 501."""
        for method in ("head", "Head", "PROPFIND", "M-SEARCH"):
            with self.subTest(method=method):
                self.assertEqual(answer(self.server.public_port, method, PREFIX + "/healthz")[0], 501)


if __name__ == "__main__":
    unittest.main()
