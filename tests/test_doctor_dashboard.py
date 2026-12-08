"""`agentcake doctor`'s lines on the dashboard: agentcake/doctor_dashboard.py.

    python3 -I -m unittest discover -s tests -p test_doctor_dashboard.py -v      (from the AgentCake folder)

In server mode, under both options, the public address (public_url, or path_prefix on the site's domain) answers 404
to / and /api/overview: it never opens the dashboard. Option B, the default, has one more line: the dashboard opens
only on this server's 127.0.0.1. Option A has the checks of the dashboard at a web address, in a browser's order: both
settings set as `config set` saves them, a password set, the DNS record, the HTTPS certificate, http sent on to https,
no data without a login (401), the security headers, and logging in not closed (a WARN from warn_failures wrong
passwords in a row). A line that needs an earlier one that failed is a SKIP.

A real dashboard listener runs in this process (dashboard_harness.Running), with a password set unless a test removes
it. In front of it stands Caddy as SERVER.md's block for the dashboard sets it up: an HTTPS server with the test
authority's certificate for agentcake.example.com, which keeps Host and writes X-Cake-Client-IP
(doctor_public_fixtures.Front), and on port 80 a server that sends every request on to https. The public address is a
server that answers 404 to everything, as deploy/Caddyfile does outside cake.js and collect. Made-up DNS
(doctor_public_fixtures.FakeNet) leads each name there; nothing leaves 127.0.0.1. Every line doctor prints here is at
most 5 sentences and 54 words. doctor never logs in: it is never given the password, and computes no hash.
"""
import contextlib
import errno
import io
import os
import re
import sqlite3
import sys
import threading
import unittest
from http import HTTPStatus
from http.server import ThreadingHTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from agentcake import config, dashboard_password, datafiles, doctor, doctor_public, paths, store, wording  # noqa: E402
from agentcake.doctor_lines import SKIP, VERDICT_WORDS, WARN  # noqa: E402
from agentcake.doctor_net import Exchange  # noqa: E402
from cake_server import free_port  # noqa: E402
from dashboard_harness import ADDRESS, HOST, URL, Running  # noqa: E402
from doctor_public_fixtures import (LOOPBACK, Certificates, Elsewhere, FakeNet, Front, Platform, Quiet,  # noqa: E402
                                    TLSServer)

DASHBOARD_ADDRESS, PUBLIC_ADDRESS, SITE_ADDRESS = "198.51.100.20", "198.51.100.10", "198.51.100.30"  # RFC 5737
PUBLIC_HOST, SITE_HOST, PREFIX = "cake.example.com", "www.example.com", "/cake"
HTTPS_PORT, HTTP_PORT = 443, 80
MAX_SENTENCES, MAX_WORDS = 5, 54  # every line doctor prints (tests/test_doctor_line_length.py)
A_LINES = ("doctor_dashboard_public", "doctor_dashboard_settings", "doctor_dashboard_password", "doctor_public_dns",
           "doctor_public_cert", "doctor_dashboard_http", "doctor_dashboard_login", "doctor_dashboard_headers",
           "doctor_dashboard_closed")
AFTER_SETTINGS = A_LINES[2:]
AFTER_DNS = ("doctor_public_cert", "doctor_dashboard_http", "doctor_dashboard_login", "doctor_dashboard_headers")
LOGIN = datafiles.load("data/login.json")
CERTIFICATES = None


def setUpModule():
    global CERTIFICATES
    CERTIFICATES = Certificates()
    unittest.addModuleCleanup(CERTIFICATES.remove)


def command(*words):
    return " ".join((paths.launcher(),) + words)


class RedirectHandler(Quiet):
    """Caddy on port 80: every request sent on to https, the same host and path (308), or to server.target."""

    def do_GET(self):
        target = self.server.target or f"https://{self.headers['Host']}{self.path}"
        self.answer(HTTPStatus.PERMANENT_REDIRECT, [("Location", target), ("Server", "Caddy")])


class OpenHandler(Quiet):
    """A server that answers 200 to everything, as a site's own pages do."""

    def do_GET(self):
        self.answer(HTTPStatus.OK, [("Content-Type", "text/html")], b"<!doctype html><title>open</title>")


class AskedHandler(Quiet):
    """A server that answers 404 to everything and keeps the paths it was asked for (server.asked)."""

    def do_GET(self):
        self.server.asked.append(self.path)
        self.answer(HTTPStatus.NOT_FOUND, [("Content-Type", "text/plain")], b"not found")


class Plain(ThreadingHTTPServer):
    """An http server on a free port of 127.0.0.1, in a thread, until close()."""
    daemon_threads = True
    block_on_close = False

    def __init__(self, handler, target=None):
        super().__init__((LOOPBACK, 0), handler)
        self.port, self.asked, self.target = self.server_address[1], [], target
        threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def close(self):
        self.shutdown()
        self.server_close()


class Served(TLSServer):
    """An HTTPS server of handler, which keeps the paths an AskedHandler was asked for."""

    def __init__(self, certificate, handler):
        self.asked = []
        super().__init__(certificate, handler)


class Dashboard(unittest.TestCase):
    def setUp(self):
        if not CERTIFICATES.available:
            self.skipTest("no openssl command to make the test certificates with")
        self.running = Running(self)
        self.listen = f"127.0.0.1:{self.running.port}"
        config.save_user(public_listen=f"127.0.0.1:{free_port()}", public_url="https://" + PUBLIC_HOST,
                         path_prefix=PREFIX)
        self.names = {HOST: [DASHBOARD_ADDRESS], PUBLIC_HOST: [PUBLIC_ADDRESS], SITE_HOST: [SITE_ADDRESS]}
        self.servers = {(DASHBOARD_ADDRESS, HTTPS_PORT): self.caddy(),
                        (DASHBOARD_ADDRESS, HTTP_PORT): self.started(Plain(RedirectHandler)).port,
                        PUBLIC_ADDRESS: self.started(Elsewhere(CERTIFICATES.site)).port}
        self.health = {"version": "test"}  # /api/health's answer: AgentCake answers on 127.0.0.1

    def started(self, server):
        self.addCleanup(server.close)
        return server

    def caddy(self, certificate=None, upstream=None, **changes):
        """The port of Caddy's block for the dashboard, as SERVER.md sets it up, with changes (Platform's)."""
        platform = Platform(**dict(dict(client_ip=ADDRESS, answer={"Server": "Caddy"}), **changes))
        return self.started(Front(certificate or CERTIFICATES.site, upstream or self.running.port, platform)).port

    def lines(self, health=True):
        from agentcake import doctor_dashboard  # here: until it exists, each test fails on its own

        net = FakeNet(CERTIFICATES.ca, self.names, self.servers)
        made = doctor_dashboard.dashboard_checks(config.load_cfg(), self.health if health else None, net)
        for check, verdict, info in made:
            printed = wording.text("doctor_line", verdict=wording.text(VERDICT_WORDS[verdict]), check=check, info=info)
            self.assertLessEqual(len(re.findall(r"\.(?:\s|$)", printed)), MAX_SENTENCES, printed)
            self.assertLessEqual(len(printed.split()), MAX_WORDS, printed)
        return made

    def doctor(self, health=True):
        """{copy key of each line's name: (verdict, info)}, in the order doctor prints them."""
        keys = {wording.text(key): key for key in A_LINES + ("doctor_dashboard_local",)}
        found = {}
        for check, verdict, info in self.lines(health):
            self.assertNotIn(keys[check], found)
            found[keys[check]] = (verdict, info)
        return found

    def stored(self, sql, *values):
        con = store.db()
        try:
            con.execute(sql, values)
            con.commit()
        finally:
            con.close()


class OptionA(Dashboard):
    def test_set_up_as_server_md_says_every_line_passes_in_a_browsers_order(self):
        lines = self.doctor()
        self.assertEqual(tuple(lines), A_LINES)
        for key, (verdict, info) in lines.items():
            self.assertIs(verdict, True, f"{key}: {info}")
        self.assertIn(self.listen, lines["doctor_dashboard_settings"][1])
        self.assertIn(DASHBOARD_ADDRESS, lines["doctor_public_dns"][1])
        self.assertIn("401", lines["doctor_dashboard_login"][1])

    def test_one_setting_without_the_other_fails_and_skips_the_rest(self):
        for listen, url in ((self.listen, ""), ("", URL)):
            with self.subTest(listen=listen, url=url):
                config.save_user(dashboard_listen=listen, dashboard_url=url)
                lines = self.doctor()
                verdict, info = lines["doctor_dashboard_settings"]
                self.assertIs(verdict, False, info)
                self.assertIn("dashboard_listen", info)
                self.assertIn("dashboard_url", info)
                self.assertEqual([lines[key][0] for key in AFTER_SETTINGS], [SKIP] * len(AFTER_SETTINGS))

    def test_a_value_written_into_config_json_by_hand_that_config_set_refuses_fails(self):
        right = config.user_settings()
        for key, value in (("dashboard_listen", f"0.0.0.0:{self.running.port}"), ("dashboard_url", "http://" + HOST),
                           ("dashboard_url", URL + "/")):
            with self.subTest(key=key, value=value):
                config.save_cfg(dict(right, **{key: value}))
                lines = self.doctor()
                verdict, info = lines["doctor_dashboard_settings"]
                self.assertIs(verdict, False, info)
                self.assertIn(key, info)
                self.assertIn(value, info)
                self.assertEqual([lines[k][0] for k in AFTER_SETTINGS], [SKIP] * len(AFTER_SETTINGS))

    def test_a_value_of_another_type_written_by_hand_fails_and_names_it(self):
        right = config.user_settings()
        for key, value in (("dashboard_url", 443), ("dashboard_listen", 7879)):
            with self.subTest(key=key, value=value):
                config.save_cfg(dict(right, **{key: value}))
                verdict, info = self.doctor()["doctor_dashboard_settings"]
                self.assertIs(verdict, False, info)
                self.assertIn(f"{key}: {value}", info)

    def test_a_password_doctor_cannot_read_is_said_so_and_not_said_to_be_missing(self):
        """An error reading cake.db (locked, or not readable by this user) is printed as it is: the line does not say
        that no password is set, which would send the owner to set one, and that ends every login."""
        real = dashboard_password.current

        def locked(con):  # doctor's own read, on this thread; the listener's threads read as before
            if threading.current_thread() is threading.main_thread():
                raise sqlite3.OperationalError("database is locked")
            return real(con)

        with mock.patch.object(dashboard_password, "current", side_effect=locked):
            lines = self.doctor()
        verdict, info = lines["doctor_dashboard_password"]
        self.assertIs(verdict, False, info)
        self.assertIn("database is locked", info)
        self.assertNotIn(wording.text("doctor_dashboard_password_none", launcher=paths.launcher()), info)
        self.assertIs(lines["doctor_dashboard_closed"][0], SKIP)

    def test_no_password_fails_and_names_the_command_that_sets_one(self):
        self.stored("DELETE FROM dashboard_password")
        lines = self.doctor()
        verdict, info = lines["doctor_dashboard_password"]
        self.assertIs(verdict, False, info)
        self.assertIn(command("dashboard", "password"), info)
        self.assertEqual(lines["doctor_dashboard_login"][0], SKIP)  # every request gets 503 until one is set
        self.assertEqual(lines["doctor_dashboard_closed"][0], SKIP)
        self.assertIs(lines["doctor_dashboard_headers"][0], True)  # a 503 carries them too

    def test_logging_in_closed_fails_and_says_to_set_the_password_again(self):
        self.stored("UPDATE dashboard_password SET failures = ?", LOGIN["total_tries"])
        verdict, info = self.doctor()["doctor_dashboard_closed"]
        self.assertIs(verdict, False, info)
        self.assertIn(str(LOGIN["total_tries"]), info)
        self.assertIn(command("dashboard", "password"), info)

    def test_many_wrong_passwords_in_a_row_are_a_warning_before_it_closes(self):
        for count, verdict in ((0, True), (LOGIN["warn_failures"] - 1, True), (LOGIN["warn_failures"], WARN),
                               (LOGIN["total_tries"] - 1, WARN)):
            with self.subTest(failures=count):
                self.stored("UPDATE dashboard_password SET failures = ?", count)
                found, info = self.doctor()["doctor_dashboard_closed"]
                self.assertEqual(found, verdict, info)
                self.assertIn(str(count), info)

    def test_a_name_without_a_dns_record_fails_and_skips_what_needs_it(self):
        del self.names[HOST]
        lines = self.doctor()
        verdict, info = lines["doctor_public_dns"]
        self.assertIs(verdict, False, info)
        self.assertIn(HOST, info)
        self.assertEqual([lines[key][0] for key in AFTER_DNS], [SKIP] * len(AFTER_DNS))
        self.assertIs(lines["doctor_dashboard_password"][0], True)  # read on this server, not through the name
        self.assertIs(lines["doctor_dashboard_closed"][0], True)

    def test_a_certificate_browsers_refuse_fails_and_skips_what_needs_https(self):
        self.servers[(DASHBOARD_ADDRESS, HTTPS_PORT)] = self.caddy(CERTIFICATES.self_signed)
        lines = self.doctor()
        self.assertIs(lines["doctor_public_cert"][0], False, lines["doctor_public_cert"][1])
        self.assertIs(lines["doctor_dashboard_http"][0], True)  # port 80 has no certificate
        self.assertEqual([lines[key][0] for key in ("doctor_dashboard_login", "doctor_dashboard_headers")], [SKIP] * 2)

    def test_http_that_does_not_send_browsers_on_to_https_fails(self):
        open_http = self.started(Plain(OpenHandler)).port
        elsewhere = self.started(Plain(RedirectHandler, target=f"https://{SITE_HOST}/")).port
        for port, said in ((open_http, "HTTP 200"), (None, os.strerror(errno.ECONNREFUSED)),
                           (elsewhere, "HTTP 308")):
            with self.subTest(said=said):
                self.servers.pop((DASHBOARD_ADDRESS, HTTP_PORT), None)
                if port:
                    self.servers[(DASHBOARD_ADDRESS, HTTP_PORT)] = port
                verdict, info = self.doctor()["doctor_dashboard_http"]
                self.assertIs(verdict, False, info)
                self.assertIn(said, info)

    def test_a_caddy_that_does_not_reach_the_dashboard_listener_fails_the_login_line(self):
        other = self.started(Plain(AskedHandler)).port  # another listener: the public one, as it answers here
        for case, port, status in (("nothing on dashboard_listen", self.caddy(upstream=free_port()), "502"),
                                   ("Host not kept", self.caddy(keep_host=False), "421"),
                                   ("another listener", self.caddy(upstream=other), "404")):
            with self.subTest(case):
                self.servers[(DASHBOARD_ADDRESS, HTTPS_PORT)] = port
                lines = self.doctor()
                verdict, info = lines["doctor_dashboard_login"]
                self.assertIs(verdict, False, info)
                self.assertIn("HTTP " + status, info)
                self.assertIn(self.listen, info)  # where Caddy must send it
                self.assertEqual(lines["doctor_dashboard_headers"][0], SKIP)

    def test_headers_changed_in_front_fail_and_are_named(self):
        changed = {"Server": "Caddy", "X-Frame-Options": "SAMEORIGIN", "Cache-Control": "max-age=60"}
        self.servers[(DASHBOARD_ADDRESS, HTTPS_PORT)] = self.caddy(answer=changed)
        verdict, info = self.doctor()["doctor_dashboard_headers"]
        self.assertIs(verdict, False, info)
        for name in ("X-Frame-Options", "Cache-Control"):
            self.assertIn(name, info)
        for name in ("Content-Security-Policy", "Strict-Transport-Security", "Referrer-Policy"):
            self.assertNotIn(name, info)

    def test_agentcake_not_answering_skips_only_the_lines_that_need_it(self):
        lines = self.doctor(health=False)
        for key in ("doctor_dashboard_public", "doctor_dashboard_login", "doctor_dashboard_headers"):
            self.assertEqual(lines[key][0], SKIP, key)
        for key in ("doctor_dashboard_settings", "doctor_dashboard_password", "doctor_public_dns",
                    "doctor_public_cert", "doctor_dashboard_http", "doctor_dashboard_closed"):
            self.assertIs(lines[key][0], True, key)

    def test_doctor_never_tries_a_password(self):
        self.doctor()
        self.assertEqual(self.running.hashes, 0)


class PublicAddress(Dashboard):
    def test_option_b_says_in_one_line_that_the_dashboard_opens_only_on_this_server(self):
        config.save_user(dashboard_listen="", dashboard_url="")
        lines = self.doctor()
        self.assertEqual(tuple(lines), ("doctor_dashboard_public", "doctor_dashboard_local"))
        self.assertEqual([verdict for verdict, _ in lines.values()], [True, True])
        self.assertIn(config.base_url(config.load_cfg()), lines["doctor_dashboard_local"][1])

    def test_no_server_and_no_dashboard_setting_gives_no_line(self):
        from agentcake import doctor_dashboard

        config.save_user(dashboard_listen="", dashboard_url="", public_listen="", public_url="", path_prefix="")
        self.assertFalse(doctor_dashboard.shown(config.load_cfg()))
        config.save_user(dashboard_url=URL)  # one setting on a computer that is no server and names none: a line says so
        self.assertTrue(doctor_dashboard.shown(config.load_cfg()))

    def test_a_public_address_that_does_not_answer_404_fails_under_both_options(self):
        to_dashboard = self.caddy()  # its block passing every request on to the dashboard listener
        open_site = self.started(Served(CERTIFICATES.site, OpenHandler)).port
        for listen, url in ((self.listen, URL), ("", "")):
            for port, status in ((to_dashboard, "421"), (open_site, "200")):
                with self.subTest(option="A" if url else "B", status=status):
                    config.save_user(dashboard_listen=listen, dashboard_url=url)
                    self.servers[PUBLIC_ADDRESS] = port
                    verdict, info = self.doctor()["doctor_dashboard_public"]
                    self.assertIs(verdict, False, info)
                    self.assertIn("HTTP " + status, info)
                    self.assertIn(f"https://{PUBLIC_HOST}{PREFIX}/", info)

    def test_on_the_same_site_path_it_is_path_prefix_on_the_sites_domain(self):
        config.save_user(public_url="", site_domain=SITE_HOST)
        site = self.started(Served(CERTIFICATES.site, AskedHandler))
        self.servers[SITE_ADDRESS] = site.port
        verdict, info = self.doctor()["doctor_dashboard_public"]
        self.assertIs(verdict, True, info)
        self.assertEqual(sorted(site.asked), [PREFIX + "/", PREFIX + "/api/overview"])

    def test_doctor_prints_them_under_their_header_after_the_public_ones(self):
        self.stored("DELETE FROM dashboard_password")
        out, net = io.StringIO(), FakeNet(CERTIFICATES.ca, self.names, self.servers)
        with contextlib.redirect_stdout(out), mock.patch.object(doctor_public, "Network", lambda: net), \
                mock.patch.dict(os.environ, {"CAKE_PORT": str(free_port())}):
            doctor.doctor()
        printed = out.getvalue().splitlines()
        header = printed.index(wording.text("doctor_dashboard_header"))
        self.assertGreater(header, printed.index(wording.text("doctor_public_header", url="https://" + PUBLIC_HOST)))
        failed = wording.text("doctor_line", verdict=wording.text("doctor_fail"),
                              check=wording.text("doctor_dashboard_password"), info="")
        self.assertTrue(any(line.startswith(failed) for line in printed[header:]), printed[header:])


class OtherForms(unittest.TestCase):
    def test_the_forms_no_test_above_prints_are_within_5_sentences_and_54_words_too(self):
        """The public address's FAIL on the same-site path and its two SKIPs, and the login line of a request that got
        no answer, with the longest values they take: a path_prefix of many parts, an error cut at error_words."""
        from agentcake import doctor_dashboard

        long_prefix = "/" + "/".join(["shop"] * 12)
        unanswered = Exchange(None, OSError(errno.EHOSTUNREACH, " ".join(["unreachable"] * 20)), None)
        lines = [(wording.text("doctor_dashboard_public"), False, wording.text(
                     "doctor_dashboard_public_bad", url=f"https://{SITE_HOST}{long_prefix}/api/overview", status=502,
                     fix=wording.text("doctor_dashboard_public_path", prefix=long_prefix))),
                 (wording.text("doctor_dashboard_public"), SKIP, doctor_public.no_site_domain()),
                 (wording.text("doctor_dashboard_public"), SKIP, wording.text(
                     "doctor_public_not_checked", why=wording.text("doctor_public_why_https"))),
                 doctor_dashboard.login_check({"dashboard_listen": "[::1]:65535"}, URL + doctor_dashboard.API,
                                              unanswered, None)]
        self.assertIn("unreachable", lines[-1][2])
        for check, verdict, info in lines:
            printed = wording.text("doctor_line", verdict=wording.text(VERDICT_WORDS[verdict]), check=check, info=info)
            self.assertLessEqual(len(re.findall(r"\.(?:\s|$)", printed)), MAX_SENTENCES, printed)
            self.assertLessEqual(len(printed.split()), MAX_WORDS, printed)


if __name__ == "__main__":
    unittest.main()
