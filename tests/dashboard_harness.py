"""What the tests of the dashboard at a web address share (option A, SERVER.md): a real dashboard listener
(dashboard_server.py) on a free port of 127.0.0.1, run in a thread with a scratch CAKE_HOME, and requests sent to it
the way Caddy passes a browser's on: Host the dashboard's name, X-Cake-Client-IP the browser's address.

    Running(test, password=PASSWORD)    starts one for a test, stopped by the test's cleanups; password=None: no account
                                        set up; else the account EMAIL with that password
        .restart()                      a new listener on the same data folder, without what the last kept in memory
                                        A clock of its own (.clock.ms, moved by .clock.advance(ms)), scrypt's cheapest
                                        parameters, the server's output kept in .output (log()) and its errors in
                                        .error_output (errors())
        .send(method, path, body=b"", headers=None) -> Answer    headers: those to add or (None) to leave out
        .get(path, headers=None) / .post(path, value, headers=None) -> Answer    a POST as the dashboard's own page
                                        sends one: JSON, Sec-Fetch-Site same-origin, Origin the dashboard's
        .raw(data) -> Answer             data sent as it is (a header twice, any framing), body as bytes
        .log_in(password=PASSWORD, address=ADDRESS, email=EMAIL) -> the login's cookie value (the test fails without
                                        one)
        .cookie(value) -> {"Cookie": ...}   the header that presents a login
        .log() -> str                   what the server wrote to its output so far
        .errors() -> str                what it wrote to stderr so far (http.server's lines, a traceback)
        .hashes                         how many scrypt hashes the listener computed (set_password's not counted)
    Answer(status, headers, body)       body: JSON as a value when the answer is JSON, else bytes

The listener binds a port of 127.0.0.1, as dashboard_listen allows; a test never opens a port to the network.
"""
import http.client
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
from collections import namedtuple
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cake_home import scratch  # noqa: E402
from cake_server import POLL_S, START_TIMEOUT_S, free_port  # noqa: E402
from agentcake import config, dashboard_password, datafiles, login_limits, store  # noqa: E402

URL = "https://agentcake.example.com"
HOST = "agentcake.example.com"
SITE = "shop.example.com"
PASSWORD = "violet tractor midnight harbour"
EMAIL = "owner@example.com"  # the account's (RFC 2606's example domain)
ADDRESS = "203.0.113.7"  # documentation addresses (RFC 5737)
COOKIE = "__Host-agentcake_session"
NOW_MS = 1_800_000_000_000  # 2027-01-15
CHEAP = {"n": 2, "r": 1, "p": 1}  # scrypt's cheapest parameters: a login test does not wait 0.6 s for each hash
Answer = namedtuple("Answer", "status headers body")


class Clock:
    def __init__(self, ms=NOW_MS):
        self.ms = ms

    def __call__(self):
        return self.ms

    def advance(self, ms):
        self.ms += ms


class Running:
    def __init__(self, test, password=PASSWORD, url=URL, site=SITE, pages=None):
        from agentcake.api import login  # here: a test module that fails to import it still loads, and fails its tests

        self.home = scratch(test.addCleanup, "agentcake-dashboard-")
        for patcher in (mock.patch.dict(datafiles.load("data/login.json")["scrypt"], CHEAP),
                        mock.patch.dict(os.environ, {"CAKE_WEB_DIR": pages or self.pages(test)})):
            patcher.start()
            test.addCleanup(patcher.stop)
        self.clock = Clock()
        self.output, self.error_output = io.StringIO(), io.StringIO()
        self.calls = mock.Mock(wraps=dashboard_password.hashlib.scrypt)
        for patcher in (mock.patch.object(login, "clock_ms", self.clock),
                        mock.patch.object(login, "LIMITS", login_limits.AddressLimits()),
                        mock.patch.object(dashboard_password.hashlib, "scrypt", self.calls),
                        mock.patch("sys.stdout", self.output), mock.patch("sys.stderr", self.error_output)):
            patcher.start()
            test.addCleanup(patcher.stop)
        self.test, self.url, self.site, self.own_hashes = test, url, site, 0
        if password is not None:
            self.set_password(password)
        self.start()

    def start(self):
        """A listener on a new free port, which the test's cleanups stop."""
        from agentcake import dashboard_server

        self.port = free_port()
        config.save_user(dashboard_listen=f"127.0.0.1:{self.port}", dashboard_url=self.url, site_domain=self.site)
        self.listener = dashboard_server.listener(config.load_cfg())
        self.test.assertIsNotNone(self.listener)
        threading.Thread(target=self.listener.serve_forever, kwargs={"poll_interval": POLL_S}, daemon=True).start()
        self.test.addCleanup(self.listener.server_close)
        self.test.addCleanup(self.listener.shutdown)

    def restart(self):
        """What a restart of AgentCake does to the dashboard: what it kept in memory is gone, cake.db stays."""
        from agentcake.api import login

        self.listener.shutdown()
        self.listener.server_close()
        patcher = mock.patch.object(login, "LIMITS", login_limits.AddressLimits())
        patcher.start()
        self.test.addCleanup(patcher.stop)
        self.start()

    @staticmethod
    def pages(test):
        """Compiled pages for $CAKE_WEB_DIR: an index.html and one file under assets/, as Vite names them."""
        folder = tempfile.mkdtemp(prefix="agentcake-pages-")
        test.addCleanup(shutil.rmtree, folder, True)
        os.makedirs(os.path.join(folder, "assets"))
        for name, text in (("index.html", "<!doctype html><title>pages</title>"), ("assets/app-1a2b.js", "app()")):
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write(text)
        return folder

    def set_password(self, password, at_ms=None, email=EMAIL):
        """What `agentcake dashboard password` does, in this process: the record replaced, every login ended."""
        con = store.db()
        try:
            record = dashboard_password.made(password, at_ms or self.clock.ms, email)
            self.own_hashes += 1
            return dashboard_password.replace(con, record)
        finally:
            con.close()

    @property
    def hashes(self):
        return self.calls.call_count - self.own_hashes

    def send(self, method, path, body=b"", headers=None):
        sent = {"Host": HOST, "X-Cake-Client-IP": ADDRESS, **(headers or {})}
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=START_TIMEOUT_S)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for name, value in sent.items():
                if value is not None:
                    connection.putheader(name, value)
            if body or method == "POST":
                connection.putheader("Content-Length", str(len(body)))
            connection.endheaders(body or None)
            response = connection.getresponse()
            raw = response.read()
            kind = response.headers.get("Content-Type") or ""
            as_json = kind.startswith("application/json") and method != "HEAD"  # whose answer has no body
            return Answer(response.status, response.headers, json.loads(raw) if as_json else raw)
        finally:
            connection.close()

    def get(self, path, headers=None):
        return self.send("GET", path, b"", headers)

    def post(self, path, value, headers=None):
        own = {"Content-Type": "application/json", "Sec-Fetch-Site": "same-origin", "Origin": URL}
        return self.send("POST", path, json.dumps(value).encode(), {**own, **(headers or {})})

    def log_in(self, password=PASSWORD, address=ADDRESS, email=EMAIL):
        answer = self.post("/api/login", {"email": email, "password": password}, {"X-Cake-Client-IP": address})
        self.test.assertEqual(answer.status, 200, answer.body)
        value = set_cookie_value(answer.headers)
        self.test.assertIsNotNone(value, answer.headers)
        return value

    def raw(self, data):
        with socket.create_connection(("127.0.0.1", self.port), timeout=START_TIMEOUT_S) as connection:
            connection.sendall(data)
            response = http.client.HTTPResponse(connection)
            response.begin()
            return Answer(response.status, response.headers, response.read())

    @staticmethod
    def cookie(value):
        return {"Cookie": f"{COOKIE}={value}"}

    def log(self):
        return self.output.getvalue()

    def errors(self):
        return self.error_output.getvalue()


def set_cookie_value(headers):
    """The value the answer's Set-Cookie gives the login's cookie, or None without one."""
    for line in headers.get_all("Set-Cookie") or []:
        name, _, rest = line.partition("=")
        if name == COOKIE:
            return rest.split(";")[0]
    return None


def set_cookie_attributes(headers):
    """The attributes of the login cookie's Set-Cookie, names in lower case: {"max-age": "1209600", "secure": "", ...}."""
    for line in headers.get_all("Set-Cookie") or []:
        if line.startswith(COOKIE + "="):
            parts = [part.strip() for part in line.split(";")[1:]]
            return {part.partition("=")[0].lower(): part.partition("=")[2] for part in parts}
    return None
