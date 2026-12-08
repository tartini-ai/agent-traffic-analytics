"""A real `agentcake serve` for the server-mode tests, and the small helpers they share.

CakeServer starts one in a scratch CAKE_HOME, its local page and public listener on free ports of 127.0.0.1, with the
settings SERVER.md tells `agentcake config set` to make, written the way that command writes them (config.coerce,
config.save_user) in one go: a command per key cost a Python start each. test_server_docs.py runs SERVER.md's own
commands. A test never opens a port to the network, so the public listener
binds 127.0.0.1 here where a server binds 0.0.0.0; the code path is the same. test_server_mode.py runs the listeners,
test_server_docs.py reads SERVER.md and the deploy files; documented_public_routes() is the one reading of SERVER.md's
table of what the public listener answers that both use. pages_stub() stands in for the compiled local pages
($CAKE_WEB_DIR): the Python tests never build web/, and a real `agentcake serve` answers / with them.
"""
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from agentcake import config  # noqa: E402  (needs the repository first)

AGENTCAKE = [sys.executable, "-I", os.path.join(ROOT, "agentcake", "__main__.py")]  # what bin/agentcake runs
SERVER_MD = os.path.join(ROOT, "SERVER.md")
PREFIX = "/cake"  # the path_prefix SERVER.md uses
SITE_KEY = "ck_servermode"
START_TIMEOUT_S = 10
# How often a test asks whether a server it started answers yet, and how often a test server running in a thread looks
# for shutdown() (serve_forever's poll_interval): with the default 0.5 s every stop waited about that long.
POLL_S = 0.01


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(url, body=None, headers=None, method=None):
    """(status, headers, body) of one request; an HTTP error status is returned, not raised."""
    request = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=START_TIMEOUT_S) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        with error:
            return error.code, dict(error.headers), error.read()


def pages_stub():
    """A folder holding an index.html, for $CAKE_WEB_DIR: what / answers when the pages are built."""
    folder = tempfile.mkdtemp(prefix="agentcake-pages-")
    try:
        with open(os.path.join(folder, "index.html"), "w", encoding="utf-8") as f:
            f.write("<!doctype html><title>pages</title>")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder


def run_cli(env, *args):
    return subprocess.run(AGENTCAKE + list(args), env=env, capture_output=True, text=True, encoding="utf-8")


def stop_cake(env, wait_s=START_TIMEOUT_S):
    """`agentcake stop` of the background cake a test started in env, again until it has stopped or none runs, for
    up to wait_s, each stop given wait_s too: stop asks only a server that answers, and one still coming up does not
    answer yet. A cake still running then fails the test, whose cleanup this is, rather than run on unnoticed."""
    deadline = time.monotonic() + wait_s
    while True:
        done = subprocess.run(AGENTCAKE + ["stop"], env=env, capture_output=True, encoding="utf-8", timeout=wait_s)
        if done.returncode == 0:
            return
        if time.monotonic() >= deadline:
            raise AssertionError("the test's cake did not stop: " + done.stdout + done.stderr)
        time.sleep(POLL_S)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def documented_public_routes(markdown):
    """(method, path) of each row of SERVER.md's table of what the public listener answers."""
    return set(re.findall(r"^\|\s*(GET|POST)\s*\|\s*`([^`]+)`", markdown, re.M))


class CakeServer:
    """One `agentcake serve` in a scratch CAKE_HOME, its local page and public listener on free ports of 127.0.0.1. One
    that does not come up, at whatever step, is removed before its error goes on (stopped, its output pipe closed, its
    folders deleted): the test never gets it to remove."""

    def __init__(self, trust_lb, settings=()):
        """settings: more (key, value) pairs to set, after the server-mode ones."""
        self.home = self.pages = self.process = None
        try:
            self.home = tempfile.mkdtemp(prefix="agentcake-server-mode-")
            self.pages = pages_stub()
            self.env = dict(os.environ, CAKE_HOME=self.home, CAKE_WEB_DIR=self.pages)
            self.env.pop("CAKE_PORT", None)
            self.local_port, self.public_port = free_port(), free_port()
            self.local = f"http://127.0.0.1:{self.local_port}"
            self.public = f"http://127.0.0.1:{self.public_port}{PREFIX}"
            # lists_auto_update off: a test never goes online, and a server without a city database would download
            # one at its first monthly check, minutes after it starts (agentcake/updates.py)
            settings = (("port", self.local_port), ("public_listen", f"127.0.0.1:{self.public_port}"),
                        ("path_prefix", PREFIX), ("trust_lb", str(trust_lb).lower()), ("site_key", SITE_KEY),
                        ("lists_auto_update", "false")) + tuple(settings)
            with mock.patch.dict(os.environ, {"CAKE_HOME": self.home}):
                config.save_user(**{key: config.coerce(key, str(value)) for key, value in settings})
            self.process = subprocess.Popen(AGENTCAKE + ["serve"], env=self.env, stdout=subprocess.PIPE,
                                            stderr=subprocess.STDOUT, text=True, encoding="utf-8")
            self.wait_until_both_listeners_answer()
        except BaseException as error:  # the error that stopped the start goes on, a cleanup's noted on it
            try:
                self.remove()
            except BaseException as also:
                error.add_note(f"then, cleaning up: {also!r}")
            raise

    def wait_until_both_listeners_answer(self):
        deadline = time.monotonic() + START_TIMEOUT_S
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("agentcake serve exited: " + self.process.stdout.read())
            try:
                if http(self.public + "/healthz")[0] == 200 and http(self.local + "/api/health")[0] == 200:
                    return
            except OSError:  # not listening yet
                time.sleep(POLL_S)
        raise RuntimeError(f"agentcake serve did not answer within {START_TIMEOUT_S} s")

    def stop(self):
        """Ends the server and returns everything it printed."""
        self.process.terminate()
        output, _ = self.process.communicate(timeout=START_TIMEOUT_S)
        return output

    def remove(self):
        """Stops the server, closes its output pipe and deletes its folders, each step even when one before it failed:
        the first error goes on, with any later one noted on it. A server stop() does not end in time is killed. A
        folder that cannot be deleted (on Windows another program may still hold a file in it) is left in the
        temporary folder: not the test's error."""
        errors = []
        if self.process is not None and self.process.poll() is None:
            try:
                self.stop()
            except BaseException as error:
                errors.append(error)
                try:
                    self.process.kill()
                    self.process.wait(timeout=START_TIMEOUT_S)
                except BaseException as also:
                    errors.append(also)
        if self.process is not None:
            try:
                self.process.stdout.close()  # stop() closed it; a server that ended by itself left it open
            except BaseException as error:
                errors.append(error)
        for folder in (self.home, self.pages):
            if folder is not None:
                shutil.rmtree(folder, ignore_errors=True)
        for later in errors[1:]:
            errors[0].add_note(f"then, cleaning up: {later!r}")
        if errors:
            raise errors[0]

    def database(self):
        return sqlite3.connect(os.path.join(self.home, "cake.db"))

    def net_of(self, session_id):
        """sessions.net of one session: the network facts collect kept, or None."""
        con = self.database()
        try:
            row = con.execute("SELECT net FROM sessions WHERE id=?", (session_id,)).fetchone()
        finally:
            con.close()
        if row is None:
            raise AssertionError(f"session {session_id} was not recorded")
        return json.loads(row[0]) if row[0] else None
