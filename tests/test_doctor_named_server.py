"""`agentcake doctor` on a computer that names a server (site_setup.names_a_server: public_url on the subdomain route,
path_prefix on the same-site path, never public_listen): the six lines that are the server's to check.

    python3 -I -m unittest discover -s tests -p test_doctor_named_server.py -v      (from the AgentCake folder)

The site's visits go to the server, which stores their replays and whose own doctor runs those checks: the first five
lines (agentcake/doctor.py's AgentCake is running, Local page opens, Page script served, Visit received and Replay
storage) and Free disk space (agentcake/doctor_machine.py) are SKIPs that say so, the first with how to run doctor
there, and the Data folder line is not printed. doctor does not ask this computer's port at all. Where nothing
listens, the lines used to fail ("start it"); where something else answers (a trial of AgentCake here, an SSH tunnel
to the server's local page), they used to pass on its answers. On this computer alone and on the server the lines are
what they were.
"""
import collections
import contextlib
import http.server
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from agentcake import config, doctor, doctor_machine, doctor_public, paths, wording  # noqa: E402
from cake_server import free_port  # noqa: E402
from doctor_public_fixtures import FakeNet  # noqa: E402

SITE_KEY = "ck_doctornamed"
DiskUsage = collections.namedtuple("DiskUsage", "total used free")  # shutil.disk_usage's answer, for a pretend disk
FULL_DISK = DiskUsage(1000 * 1000 * 1024 * 1024, 0, 100 * 1024 * 1024)  # 100 MB free: below the default floor
AFTER_THE_FIRST = ("doctor_page", "doctor_script", "doctor_visit")
ROUTES = {"subdomain": {"public_url": "https://cake.brewbean.example", "path_prefix": "/cake"},
          "same-site path": {"public_url": "", "path_prefix": "/cake"}}
SERVER = {"public_url": "", "path_prefix": "/cake"}  # with a public_listen of this run's own


class AnswersAsAgentCake(http.server.BaseHTTPRequestHandler):
    """Something on this computer's port that answers every request as a running AgentCake would, noting its path."""

    def do_GET(self):
        self.server.asked.append(self.path)
        answer = {"ok": True, "selfcheck_visits": 1, "real_sessions": 3} if self.path == "/api/health" else None
        body = (json.dumps(answer) if answer else f'window.cake={{"site_key":"{SITE_KEY}"}}').encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """Quiet: the requests are noted in self.server.asked."""


class Listener(http.server.ThreadingHTTPServer):
    """Something on this computer's port (AnswersAsAgentCake), noting each connection it accepts by the port it came
    from, in the order it accepts them: a connection that sends nothing, and is closed at once, is noted too."""

    def __init__(self, port):
        super().__init__(("127.0.0.1", port), AnswersAsAgentCake)
        self.asked, self.accepted, self.noted = [], [], threading.Condition()

    def verify_request(self, request, client_address):
        """Called right after each accept, in the thread that accepts them."""
        with self.noted:
            self.accepted.append(client_address[1])
            self.noted.notify_all()
        return True

    def accepted_before_mine(self):
        """The connections accepted before one this test makes now: they are accepted in the order they came, so once
        this test's is noted, every earlier one is."""
        with socket.create_connection(self.server_address) as mine:
            port = mine.getsockname()[1]
        with self.noted:
            self.noted.wait_for(lambda: port in self.accepted, timeout=10)
            return self.accepted[:self.accepted.index(port)]


class NamedServer(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        env.start()
        self.addCleanup(env.stop)
        config.save_user(site_key=SITE_KEY)

    def printed(self, **settings):
        """What doctor prints with these settings, on a network where no name resolves (doctor_public_fixtures)."""
        config.save_user(**settings)
        out, net = io.StringIO(), FakeNet(None, {}, {})
        with contextlib.redirect_stdout(out), mock.patch.object(doctor_public, "Network", lambda: net):
            doctor.doctor()
        return out.getvalue()

    def line(self, printed, entry):
        """The printed line of the check named by entry: "[VERDICT] <check>: <info>"."""
        mark = f"] {wording.text(entry)}: "
        return next(line for line in printed.splitlines() if line.startswith("[") and mark in line)

    def assertTheServersLines(self, printed):
        for entry in ("doctor_running", *AFTER_THE_FIRST):
            self.assertTrue(self.line(printed, entry).startswith("[SKIP] "), self.line(printed, entry))
        self.assertIn(f"[SKIP] {wording.text('doctor_running')}: {wording.text('doctor_server_named')}", printed)
        for entry in AFTER_THE_FIRST:
            self.assertIn(f"[SKIP] {wording.text(entry)}: {wording.text('doctor_not_checked_server')}", printed)

    def test_with_nothing_listening_here_the_first_four_lines_are_the_servers(self):
        for route, settings in ROUTES.items():
            with self.subTest(route):
                printed = self.printed(**settings)
                self.assertTheServersLines(printed)
                self.assertNotIn(wording.text("doctor_start_it", launcher=paths.launcher()), printed)
                self.assertNotIn(wording.text("doctor_sandbox_note"), printed)

    def test_what_answers_on_this_computers_port_is_not_asked(self):
        """Not even connected to: a connection that asks nothing (as reach() makes first) counts."""
        other = Listener(int(os.environ["CAKE_PORT"]))
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        for route, settings in ROUTES.items():
            with self.subTest(route):
                self.assertTheServersLines(self.printed(**settings))
        self.assertEqual(other.accepted_before_mine(), [])
        self.assertEqual(other.asked, [])

    def test_the_disk_and_the_replays_folder_here_are_the_servers_to_check(self):
        """The server stores the visits' replays: a full disk here, or a data folder on a network share, says nothing of
        them, and the server's doctor checks its own. Alone, a full disk still fails."""
        not_here = wording.text("doctor_not_checked_server")
        with mock.patch("shutil.disk_usage", return_value=FULL_DISK), \
                mock.patch.object(doctor_machine, "network_share", lambda folder: "smbfs"):
            for route, settings in ROUTES.items():
                with self.subTest(route):
                    printed = self.printed(**settings)
                    for entry in ("doctor_disk", "doctor_replays"):
                        self.assertEqual(self.line(printed, entry), f"[SKIP] {wording.text(entry)}: {not_here}")
                    self.assertNotIn(f"] {wording.text('doctor_share')}: ", printed)
            with self.subTest("alone"):
                printed = self.printed(public_url="", path_prefix="")
                self.assertTrue(self.line(printed, "doctor_disk").startswith("[FAIL] "), printed)
                self.assertTrue(self.line(printed, "doctor_share").startswith("[WARN] "), printed)

    def test_on_this_computer_alone_and_on_the_server_the_lines_are_their_own(self):
        """Nothing listens: AgentCake is not running here, and the lines say so as they always did."""
        start_it = wording.text("doctor_start_it", launcher=paths.launcher())
        start_it = f"[FAIL] {wording.text('doctor_running')}: {start_it}"
        for where, settings in (("alone", {}), ("server", dict(SERVER, public_listen=f"127.0.0.1:{free_port()}"))):
            with self.subTest(where):
                printed = self.printed(**settings)
                self.assertIn(start_it, printed)
                for entry in AFTER_THE_FIRST:
                    self.assertEqual(self.line(printed, entry),
                                     f"[FAIL] {wording.text(entry)}: {wording.text('doctor_not_running')}")


if __name__ == "__main__":
    unittest.main()
