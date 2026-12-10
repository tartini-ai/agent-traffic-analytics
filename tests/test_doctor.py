"""`agentcake doctor`: agentcake/doctor.py's checks of the user's own website and of reaching AgentCake.

    python3 -I -m unittest discover -s tests -p test_doctor.py -v      (from the cake folder)

The checks of the running server need a running cake and are covered in tests/test_cli.py. The website checks (`doctor
--dir`) need no server: every page of a static site must load this cake's page script with its site key; a page without
it is named; a data folder with no site key yet fails the check instead of crashing. Reaching AgentCake: nothing
listening is "not running, start it"; a connection a sandbox forbids (EPERM, EACCES, ENETUNREACH) is said to be the
sandbox's doing, never "not running", and the lines that need the server are skipped. The running server's lines, with
its answers made up (there is no demo shop to check): the page script line passes when /cake.js answers with this
installation's site key in it, and a visit has arrived once a self-check or a real session has.
WARN and SKIP lines are printed and do not fail doctor. In server mode doctor prints AgentCake's public lines under
their own heading (doctor_public.py, whose test file runs them against stand-ins); on this computer alone it prints
none, and a sandbox that blocks connections leaves them out. The other lines have their own test files:
test_doctor_storage.py, test_doctor_machine.py, test_doctor_site.py, test_doctor_live.py, test_doctor_public.py.
"""
import contextlib
import errno
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from agentcake import config, doctor, doctor_lines, doctor_public, paths, wording  # noqa: E402
from cake_server import free_port  # noqa: E402
from doctor_public_fixtures import FakeNet  # noqa: E402

SITE_KEY = "ck_doctortest"


class ScratchHome(unittest.TestCase):
    """A scratch CAKE_HOME, and a $CAKE_PORT nothing listens on (doctor finds no running cake)."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        env.start()
        self.addCleanup(env.stop)


class WebsiteChecks(ScratchHome):
    """`agentcake doctor --dir <site>` on a static site of two pages."""

    def setUp(self):
        super().setUp()
        self.site = tempfile.mkdtemp(prefix="cake-test-site-")
        self.addCleanup(shutil.rmtree, self.site, True)

    def page(self, name, carries_script):
        tag = f'<script src="{config.base_url()}/cake.js" data-site="{SITE_KEY}" defer></script>'
        if not carries_script:
            tag = ""
        with open(os.path.join(self.site, name), "w", encoding="utf-8") as f:
            f.write(f"<html><head>{tag}</head><body></body></html>")

    def settings(self, **values):
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as f:
            json.dump(values, f)

    def doctor_lines(self):
        """doctor's printed lines for the site, and its exit code."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = doctor.doctor(self.site)
        return out.getvalue().splitlines(), code

    def script_line(self, lines):
        name = wording.text("doctor_site_script")
        return next(line for line in lines if f"] {name}: " in line)

    def test_every_page_with_the_script_passes(self):
        self.settings(site_key=SITE_KEY, site_domain="example.com", site_dir=self.site)
        self.page("index.html", True)
        self.page("about.html", True)
        lines, _ = self.doctor_lines()
        self.assertEqual(self.script_line(lines), wording.text(
            "doctor_line", verdict="PASS", check=wording.text("doctor_site_script"), info="about.html, index.html"))
        self.assertIn(wording.text("doctor_line", verdict="PASS", check=wording.text("doctor_site_settings"),
                                   info=wording.text("doctor_site_domain", domain="example.com")), lines)

    def test_a_page_without_the_script_is_named(self):
        self.settings(site_key=SITE_KEY, site_domain="example.com", site_dir=self.site)
        self.page("index.html", True)
        self.page("about.html", False)
        lines, code = self.doctor_lines()
        self.assertTrue(self.script_line(lines).startswith("[FAIL]"))
        self.assertIn(wording.text("doctor_site_missing_in", files="about.html"), self.script_line(lines))
        self.assertEqual(code, 1)

    def test_no_site_key_yet_fails_the_check_instead_of_crashing(self):
        self.page("index.html", True)  # config.json does not exist yet: no site key
        lines, code = self.doctor_lines()
        self.assertEqual(self.script_line(lines), wording.text(
            "doctor_line", verdict="FAIL", check=wording.text("doctor_site_script"),
            info=wording.text("doctor_site_found_none") + wording.text("doctor_site_missing_in", files="index.html")))
        self.assertEqual(code, 1)


class Reach(ScratchHome):
    """How doctor tells "nothing listens on 127.0.0.1" from "this process may not connect there" (a sandbox
    without network, such as Codex's workspace-write, fails the connection with EPERM while AgentCake runs outside)."""

    def doctor_output(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = doctor.doctor()
        return out.getvalue(), code

    def test_nothing_listening_says_not_running_and_to_start_it(self):
        reached = doctor.reach(config.load_cfg())
        self.assertEqual((reached.health, reached.problem), (None, doctor.REFUSED))
        output, code = self.doctor_output()
        self.assertIn(wording.text("doctor_start_it", launcher=paths.launcher()), output)
        self.assertEqual(code, 1)

    def test_a_sandbox_that_forbids_the_connection_is_not_called_agent_cake_down(self):
        for error in (errno.EPERM, errno.EACCES, errno.ENETUNREACH):
            with self.subTest(error=errno.errorcode[error]):
                refused = OSError(error, os.strerror(error))
                with mock.patch("socket.create_connection", side_effect=refused):
                    self.assertEqual(doctor.reach(config.load_cfg()).problem, doctor.BLOCKED)
                    output, code = self.doctor_output()
                self.assertIn(wording.text("doctor_blocked", base=config.base_url(), error=os.strerror(error)), output)
                self.assertIn(wording.text("doctor_blocked_next", launcher=paths.launcher()), output)
                self.assertNotIn(wording.text("doctor_start_it", launcher=paths.launcher()), output)
                self.assertNotIn(wording.text("doctor_not_running"), output)
                self.assertIn(f"[SKIP] {wording.text('doctor_page')}: {wording.text('doctor_not_checked_blocked')}", output)
                self.assertEqual(code, 1)

    def test_a_refused_connection_is_not_said_to_be_a_sandbox_alone(self):
        """A connection to 127.0.0.1 refused with these errors is usually an AI tool's sandbox, but a firewall or
        security software can refuse it too: doctor, stop, start's note and setup's steps say so, and doctor in the
        user's own terminal tells them apart."""
        with mock.patch("socket.create_connection", side_effect=OSError(errno.EPERM, os.strerror(errno.EPERM))):
            output, _ = self.doctor_output()
        launcher, base = paths.launcher(), config.base_url()
        for said in (output, wording.text("stop_blocked", pid=1, base=base, error="x", launcher=launcher),
                     wording.text("doctor_sandbox_note"),
                     wording.text("setup_local", version="0", home="~", base=base, launcher=launcher)):
            with self.subTest(said[:60]):
                self.assertIn("firewall", said)

    def test_another_error_is_reported_as_it_is(self):
        with mock.patch("socket.create_connection", side_effect=TimeoutError("timed out")):
            reached = doctor.reach(config.load_cfg())
        self.assertIsNone(reached.health)
        self.assertEqual(reached.problem, "timed out")


class ServerChecks(ScratchHome):
    """doctor.server_checks() on a cake that answered its health check; the local page and cake.js answers made up."""

    def setUp(self):
        super().setUp()
        config.save_user(site_key=SITE_KEY)
        self.c, self.base = config.load_cfg(), config.base_url()

    def lines(self, script=(200, f'window.cake={{"site_key":"{SITE_KEY}"}}'), selfcheck=0, real=0):
        answers = {self.base + "/": (200, "<html>"), self.base + "/cake.js": script}
        health = {"ok": True, "selfcheck_visits": selfcheck, "real_sessions": real}
        with mock.patch.object(doctor, "http_get", side_effect=lambda url, timeout: answers[url]) as asked:
            checks = doctor.server_checks(self.c, doctor.Reach(health, None, None), self.base)
        self.assertNotIn(self.base + "/demo", [call.args[0] for call in asked.call_args_list], "no demo shop to open")
        return {check: (verdict, info) for check, verdict, info in checks}

    def test_the_page_script_line_passes_with_this_site_key(self):
        verdict, info = self.lines()[wording.text("doctor_script")]
        self.assertIs(verdict, True)
        self.assertEqual(info, wording.text("doctor_script_info", base=self.base, status=200))

    def test_the_page_script_line_fails_without_the_script_or_the_site_key(self):
        for script in ((404, "not found"), (None, "connection refused"), (200, "window.cake={}")):
            with self.subTest(script=script):
                self.assertIs(self.lines(script=script)[wording.text("doctor_script")][0], False)

    def test_a_visit_has_arrived_once_a_self_check_or_a_real_session_has(self):
        visit = wording.text("doctor_visit")
        self.assertIs(self.lines()[visit][0], False)
        self.assertIs(self.lines(selfcheck=1)[visit][0], True)
        self.assertIs(self.lines(real=2)[visit][0], True, "a server that records real visits never needs ping")
        self.assertEqual(self.lines(selfcheck=1, real=2)[visit][1],
                         wording.text("doctor_visit_info", selfcheck=1, real=2))

    def test_the_words_name_no_demo_shop(self):
        for check, (_, info) in self.lines(selfcheck=1).items():
            self.assertNotIn("demo", (check + info).lower())


class ServerModeLines(ScratchHome):
    """doctor() with a network where no name resolves (doctor_public_fixtures.FakeNet) and no AgentCake running."""
    PUBLIC_HOST, SITE_DOMAIN, PREFIX = "cake.example.com", "example.com", "/cake"
    PUBLIC_URL = "https://" + PUBLIC_HOST
    PUBLIC_KEYS = ("doctor_public_dns", "doctor_public_cert", "doctor_public_this", "doctor_public_cors",
                   "doctor_public_upload", "doctor_public_address", "doctor_public_visitors")

    def printed(self, **settings):
        config.save_user(**settings)
        out, net = io.StringIO(), FakeNet(None, {}, {})
        with contextlib.redirect_stdout(out), mock.patch.object(doctor_public, "Network", lambda: net):
            doctor.doctor()
        return out.getvalue()

    def server(self, **settings):
        return dict(site_key="ck_doctorserver", public_listen=f"127.0.0.1:{free_port()}", path_prefix=self.PREFIX,
                    **settings)

    def test_on_this_computer_doctor_prints_no_server_mode_lines(self):
        printed = self.printed(site_key="ck_doctorlocal")
        for key in self.PUBLIC_KEYS:
            self.assertNotIn(wording.text(key), printed)

    def test_in_server_mode_the_lines_come_under_the_public_address(self):
        printed = self.printed(**self.server(site_domain=self.SITE_DOMAIN, public_url=self.PUBLIC_URL))
        self.assertIn(wording.text("doctor_public_header", url=self.PUBLIC_URL), printed)
        self.assertIn(f"[FAIL] {wording.text('doctor_public_dns')}: No DNS record exists for {self.PUBLIC_HOST} yet", printed)

    def test_the_same_site_path_without_site_domain_says_to_set_it(self):
        printed = self.printed(**self.server())
        self.assertIn(wording.text("doctor_public_header_path", url=self.PREFIX + "/"), printed)
        no_domain = wording.text("doctor_public_no_site_domain", launcher=paths.launcher())
        self.assertIn(f"[SKIP] {wording.text('doctor_public_upload')}: {no_domain}", printed)

    def test_a_sandbox_blocking_connections_leaves_them_out(self):
        blocked = doctor.Reach(None, doctor.BLOCKED, "Operation not permitted")
        with mock.patch.object(doctor, "reach", return_value=blocked):
            printed = self.printed(**self.server(site_domain=self.SITE_DOMAIN, public_url=self.PUBLIC_URL))
        self.assertNotIn(wording.text("doctor_public_header", url=self.PUBLIC_URL), printed)
        self.assertIn(wording.text("doctor_blocked_next", launcher=paths.launcher()), printed)


class Verdicts(unittest.TestCase):
    def test_warn_and_skip_are_printed_and_do_not_fail(self):
        checks = [("a", True, "x"), ("b", doctor_lines.WARN, "y"), ("c", doctor_lines.SKIP, "z")]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor_lines.print_checks(checks)
        self.assertEqual(out.getvalue().splitlines(), ["[PASS] a: x", "[WARN] b: y", "[SKIP] c: z"])
        self.assertTrue(doctor_lines.passed(checks))
        self.assertFalse(doctor_lines.passed(checks + [("d", False, "w")]))


if __name__ == "__main__":
    unittest.main()
