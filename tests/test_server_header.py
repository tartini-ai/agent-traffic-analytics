"""The Server header of every listener's answers (server.py's two and the dashboard's, dashboard_server.py): the
product's name alone, never http.server's and Python's versions (BaseHTTP/0.6 Python/3.14.7). The public listener is
reached from the internet, where that would tell anyone which Python's flaws to try. Checked on a view's answer, on the
404 of a path no route takes, and on the two answers http.server writes itself: 400 for a request line it cannot read
and 501 for a method with no do_ method. The 400's line has a version http.server reads (four words, the last
HTTP/1.1): on Python 3.11 to 3.13, a request line whose version it cannot read gets an answer in HTTP/0.9's form, with
no status line and no header at all, Server included.

    python3 -I -m unittest discover -s tests -p test_server_header.py -v      (from the AgentCake folder)
"""
import http.client
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cake_server import POLL_S, START_TIMEOUT_S, free_port  # noqa: E402
from dashboard_harness import HOST, URL  # noqa: E402
from agentcake import config, dashboard_server, server  # noqa: E402  (cake_server puts the repository first)
from agentcake.config import LOCAL_HOST  # noqa: E402
from agentcake.wording import product  # noqa: E402

# Each listener's handler, the Host it answers ({port}: its own), a path one of its views answers and that view's status
LISTENERS = ((server.LocalHandler, LOCAL_HOST + ":{port}", "/api/health", 200),
             (server.PublicHandler, "cake.example.com", "/healthz", 200),
             (dashboard_server.DashboardHandler, HOST, "/api/login", 200))  # no password set: the form that sets one


class ServerHeader(unittest.TestCase):
    def setUp(self):
        home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": home})
        patch.start()
        self.addCleanup(patch.stop)
        config.save_user(dashboard_listen=f"{LOCAL_HOST}:{free_port()}", dashboard_url=URL)  # the dashboard's own name

    def listen(self, handler):
        listener = server.Listener((LOCAL_HOST, 0), handler)
        self.addCleanup(listener.server_close)
        threading.Thread(target=listener.serve_forever, kwargs={"poll_interval": POLL_S}, daemon=True).start()
        self.addCleanup(listener.shutdown)
        return listener.server_address[1]

    def answer(self, port, data):
        """The status and the Server headers of the listener's answer to data, sent as it is."""
        with socket.create_connection((LOCAL_HOST, port), timeout=START_TIMEOUT_S) as connection:
            connection.sendall(data)
            response = http.client.HTTPResponse(connection)
            response.begin()
            response.read()
            return response.status, response.headers.get_all("Server")

    def test_every_answer_of_every_listener_names_the_product_alone(self):
        for handler, host, view, viewed in LISTENERS:
            port = self.listen(handler)
            host = host.format(port=port)
            requests = {"a view's": (f"GET {view} HTTP/1.1\r\nHost: {host}\r\n\r\n", viewed),
                        "no route's": (f"GET /no-such-path HTTP/1.1\r\nHost: {host}\r\n\r\n", 404),
                        "an unreadable request line's": ("GET / x HTTP/1.1\r\n\r\n", 400),
                        "an unknown method's": (f"BREW / HTTP/1.1\r\nHost: {host}\r\n\r\n", 501)}
            for what, (request, status) in requests.items():
                with self.subTest(handler=handler.__name__, answer=what):
                    answered, servers = self.answer(port, request.encode())
                    self.assertEqual(answered, status)
                    self.assertEqual(servers, [product()["name"]])


if __name__ == "__main__":
    unittest.main()
