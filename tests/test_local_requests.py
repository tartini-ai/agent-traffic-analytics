"""Requests to this computer's AgentCake (config.base_url, 127.0.0.1) go to it directly, never through a proxy: ping's
request for the page script and its upload, doctor's requests to the local page (ping.http_get), the self-check's
registration upload, and the log importer when it sends to this computer (by default, or --to with any of its
addresses). Where it sends to a server (logs import --to), the proxy is used as before.

    python3 -I -m unittest discover -s tests -p test_local_requests.py -v      (from the AgentCake folder)

urllib sends a request for 127.0.0.1 to HTTP_PROXY too (on macOS and Windows to the system's proxy where no proxy
variable is set), unless NO_PROXY or the settings' exceptions name it, and an opener takes the proxies of the moment it
is made: so the requests are made in a Python of its own, started where a proxy is set that nothing answers.

The opener for them has no HTTPS handler: since Python 3.12 urllib's HTTPS handler loads the TLS settings as it is
made, which can fail (an SSLKEYLOGFILE that cannot be written), and neither importing doctor, logs or ping nor their
plain HTTP requests to this computer need them. A log importer sending to this computer over TLS (--to https://...)
makes an opener that has one. A log importer's address that cannot be read (logs import --to http://[::1:8765/edge),
which urllib refuses as the request is made, stops the import in its words.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from agentcake import logs  # noqa: E402
from agentcake.site_setup import COLLECT_PATH, SCRIPT_PATH  # noqa: E402
from cake_server import free_port  # noqa: E402

EDGE_ROUTE = "/edge"  # protocol: the log importer's route (data/logs.json edge.route)
WAIT_S = 60
# From the AgentCake folder argv[1], with CAKE_HOME's config naming the local server's port: each request to this
# computer's AgentCake, one answer a line, then the log importer's to a server (argv[2]) as what stopped it.
ASKS = """
import sys
sys.path.insert(0, sys.argv[1])
from agentcake import config, doctor_selfcheck, logs, ping
c = config.load_cfg()
print(ping.http_get(config.base_url(c) + "/api/health", 10)[0])
print(ping.ping())
print(doctor_selfcheck.register(c, b"{}"))
print(logs.Sender(config.base_url(c) + "/edge", b"a secret long enough to sign with", c).post(b"{}"))
print(logs.Sender(f"http://localhost:{c['port']}/edge", b"a secret long enough to sign with", c).post(b"{}"))
try:
    logs.Sender(sys.argv[2], b"a secret long enough to sign with", c).post(b"{}")
except logs.ImportStopped as stopped:
    print(stopped)
"""
# What ASKS prints before the server's line, but ping's own line, and what the local server is asked
ANSWERS = ["200", "0", "True", "{'ok': True}", "{'ok': True}"]
ASKED = [("GET", "/api/health"), ("GET", SCRIPT_PATH), ("POST", COLLECT_PATH), ("POST", COLLECT_PATH),
         ("POST", EDGE_ROUTE), ("POST", EDGE_ROUTE)]


class LocalAgentCake(BaseHTTPRequestHandler):
    """This computer's AgentCake, as far as these requests go: each is noted (method and path); a GET or a POST to the
    log importer's route is answered 200 with a JSON body, any other POST 204."""

    def do_GET(self):
        self.answer()

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.answer()

    def answer(self):
        self.server.asked.append((self.command, self.path))
        if self.command == "POST" and self.path != EDGE_ROUTE:
            self.send_response(204)
            self.end_headers()
            return
        body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # the test's output stays its own
        pass


class LocalServer(unittest.TestCase):
    """This computer's AgentCake (LocalAgentCake), at a port of its own that CAKE_HOME's config names."""

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalAgentCake)
        self.server.asked = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"port": self.server.server_address[1], "site_key": "ck_local"}, f)

    def ask(self, flags, env, server):
        """ASKS's lines, in a Python of its own started with flags, env and this test's CAKE_HOME; and all it said."""
        out = subprocess.run([sys.executable, *flags, "-c", ASKS, ROOT, server], env=dict(env, CAKE_HOME=self.home),
                             capture_output=True, encoding="utf-8", timeout=WAIT_S)
        return out.stdout.splitlines(), out.stdout + out.stderr


class WhereAProxyIsSet(LocalServer):
    def test_this_computers_agentcake_is_asked_directly_and_a_server_through_the_proxy(self):
        proxy = f"http://127.0.0.1:{free_port()}"  # nothing listens there
        env = dict(os.environ, http_proxy=proxy, HTTP_PROXY=proxy, https_proxy=proxy, HTTPS_PROXY=proxy, no_proxy="",
                   NO_PROXY="")
        lines, said = self.ask(["-I"], env, "http://cake.example.invalid/edge")
        self.assertEqual(lines[:1] + lines[2:6], ANSWERS, said)
        self.assertEqual(self.server.asked, ASKED)
        self.assertIn("refused", lines[6].lower(), "a server's address goes to the proxy, which nothing answers")


# From the AgentCake folder argv[1]: the modules that make requests to this computer's AgentCake, imported.
IMPORTS = """
import sys
sys.path.insert(0, sys.argv[1])
import agentcake.doctor, agentcake.logs, agentcake.ping
print("imported")
"""


class ThisComputersAddresses(unittest.TestCase):
    def test_none_goes_through_a_proxy(self):
        proxied = dict.fromkeys(("http_proxy", "https_proxy"), "http://127.0.0.1:9")
        with mock.patch.dict(os.environ, {**proxied, "no_proxy": ""}):
            for host in ("127.0.0.1", "127.0.0.2", "0.0.0.0", "[::1]", "[::]", "LOCALHOST", "cake.localhost"):
                for scheme in ("http", "https"):
                    with self.subTest(host=host, scheme=scheme):
                        self.assertIsNot(urllib.request.urlopen, self.opener(f"{scheme}://{host}:7878/edge"),
                                         "which takes the system's proxy")
            for host in ("cake.example", "10.0.0.2", "localhost.example"):
                self.assertIs(urllib.request.urlopen, self.opener(f"http://{host}/edge"), host)

    @staticmethod
    def opener(url):
        return logs.Sender(url, b"secret", {"public_max_body_bytes": 1}).opener()


class WhereRequestsCannotBeMade(LocalServer):
    def test_this_computers_agentcake_is_asked_where_the_tls_settings_cannot_be_loaded(self):
        """An SSLKEYLOGFILE in a folder that is not there (a Python started without -I reads it) fails the TLS
        settings, which none of these plain HTTP requests needs."""
        keys = os.path.join(self.home, "not-there", "keys.log")
        lines, said = self.ask([], dict(os.environ, SSLKEYLOGFILE=keys), "http://[cake]/edge")
        self.assertEqual(lines[:1] + lines[2:6], ANSWERS, said)
        self.assertEqual(self.server.asked, ASKED)

    def test_an_importer_sending_to_this_computer_over_tls_connects(self):
        """--to https://127.0.0.1:...: where nothing listens, the connection is refused, as an opener with TLS tries it
        (one without would refuse the address itself)."""
        url = f"https://127.0.0.1:{free_port()}/edge"
        with self.assertRaises(logs.ImportStopped) as stopped:
            logs.Sender(url, b"a secret long enough to sign with", {"public_max_body_bytes": 1000}).post(b"{}")
        self.assertIn("refused", str(stopped.exception).lower())

    def test_importing_the_modules_that_make_them_needs_no_tls_settings(self):
        """Where the TLS settings cannot be loaded, as with an SSLKEYLOGFILE in a folder that is not there (a Python
        started without -I reads it), importing doctor, logs and ping still works."""
        home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, home, True)
        env = dict(os.environ, CAKE_HOME=home, SSLKEYLOGFILE=os.path.join(home, "not-there", "keys.log"))
        out = subprocess.run([sys.executable, "-c", IMPORTS, ROOT], env=env, capture_output=True, encoding="utf-8",
                             timeout=WAIT_S)
        self.assertEqual((out.returncode, out.stdout.strip()), (0, "imported"), out.stderr[-2000:])

    def test_an_importers_address_that_cannot_be_read_stops_the_import_in_its_words(self):
        for url in ("http://[::1:8765/edge", "http://[cake]/edge"):
            with self.subTest(url), self.assertRaises(logs.ImportStopped):
                logs.Sender(url, b"a secret long enough to sign with", {"public_max_body_bytes": 1000}).post(b"{}")


if __name__ == "__main__":
    unittest.main()
