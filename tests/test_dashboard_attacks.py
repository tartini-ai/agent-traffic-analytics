"""The attacks the dashboard at a web address (option A, SERVER.md) opens up, one class each, as SECURITY.md's table
of them lists: each test is an attack sent to a real dashboard listener (dashboard_harness.py), and what stops it.

    python3 -I -m unittest discover -s tests -p test_dashboard_attacks.py -v      (from the AgentCake folder)

Guessing the password; reading it on the way; a stolen login cookie; a visitor's script stored in the data
(the pages show it as text; the Content-Security-Policy is the second layer); cross-site requests (CSRF);
clickjacking; calling the API directly; opening the dashboard through the collection address; Host and
X-Forwarded-* headers; DNS rebinding; reaching other machines through the dashboard (SSRF). Guesses sent all at once,
requests no browser sends, what an answer says of the server, and slowing the server down are in
tests/test_dashboard_requests.py.
"""
import base64
import hashlib
import http.client
import json
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_server import POLL_S, START_TIMEOUT_S  # noqa: E402
from dashboard_harness import (ADDRESS, COOKIE, EMAIL, HOST, PASSWORD, URL, Running, set_cookie_attributes,  # noqa: E402
                               set_cookie_value)
from agentcake import (config, dashboard_logins, dashboard_password, datafiles, paths, routes, server,  # noqa: E402
                       store)
from agentcake.config import LOCAL_HOST  # noqa: E402
from agentcake.api import login  # noqa: E402

LOGIN = datafiles.load("data/login.json")
WRONG = "a wrong password, long enough"
FORM_TYPES = ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x",
              "text/plain; x=application/json", "application/jsonx", "application/json-patch+json")
DAY_MS, MINUTE_MS = 86_400_000, 60_000
REAL_SCRYPT = hashlib.scrypt  # before a test's harness counts its calls


def policy(headers):
    """The Content-Security-Policy as {directive: {source, ...}}: a source beside 'none' would count, and one
    'unsafe-' word would undo a directive, which a search of the text cannot tell."""
    directives = {}
    for words in (part.split() for part in (headers.get("Content-Security-Policy") or "").split(";")):
        if words:
            directives[words[0].lower()] = set(words[1:])
    return directives


class Attack(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def wrong(self, times, address=ADDRESS, headers=None):
        for _ in range(times):
            self.running.post("/api/login", {"email": EMAIL, "password": WRONG},
                              {"X-Cake-Client-IP": address, **(headers or {})})

    def logged_in(self):
        return self.running.cookie(self.running.log_in())


class Guessing(Attack):
    def test_a_short_or_obvious_password_cannot_be_set(self):
        c = config.load_cfg()
        for weak in ("short one", "agentcake rules forever", "shop.example.com is ours", "a" * 20, f"{EMAIL} is mine"):
            self.assertIsNotNone(dashboard_password.problem(weak, c, EMAIL), weak)

    def test_the_limits_and_the_hash_are_the_designs(self):
        """SERVER.md's numbers, read from the file itself: the tests here take theirs from data/login.json as the code
        does, so a change there would leave them passing. scrypt's are OWASP's (N=2^14, r=8, p=5)."""
        with open(os.path.join(os.path.dirname(HERE), "agentcake", "data", "login.json"), encoding="utf-8") as f:
            pinned = json.load(f)
        self.assertEqual((pinned["address_tries"], pinned["address_wait_minutes"], pinned["total_tries"],
                          pinned["session_days"]), (5, 15, 100, 14))
        self.assertEqual({key: pinned["scrypt"][key] for key in "nrp"}, {"n": 16384, "r": 8, "p": 5})

    def test_an_address_waits_after_five_wrong_and_nothing_is_hashed_meanwhile(self):
        self.wrong(LOGIN["address_tries"])
        hashed = self.running.hashes
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 429)
        self.assertEqual(self.running.hashes, hashed)

    def test_new_addresses_in_one_ipv6_network_give_no_new_tries(self):
        for number in range(LOGIN["address_tries"]):
            self.wrong(1, f"2001:db8:7:{number:x}::1")
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                           {"X-Cake-Client-IP": "2001:db8:7:ffff::2"}).status, 429)

    def test_a_hundred_wrong_from_anywhere_close_logging_in_and_nothing_more_is_hashed(self):
        for number in range(LOGIN["total_tries"]):
            self.wrong(1, f"203.0.113.{number}")
        hashed = self.running.hashes
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                           {"X-Cake-Client-IP": "198.51.100.1"}).status, 403)
        self.assertEqual(self.running.hashes, hashed)

    def test_a_hash_is_computed_only_while_holding_the_one_lock(self):
        held = []

        def scrypt(*args, **kwargs):
            held.append(login.HASHING.locked())
            return REAL_SCRYPT(*args, **kwargs)
        self.running.calls.side_effect = scrypt
        self.running.log_in()
        self.wrong(1)
        self.assertEqual(held, [True, True])


class ReadingThePasswordOnTheWay(Attack):
    def test_every_answer_asks_for_https_for_a_year(self):
        self.assertEqual(self.running.get("/").headers.get("Strict-Transport-Security"), "max-age=31536000")

    def test_the_listener_cannot_be_put_on_a_public_address(self):
        for listen in ("0.0.0.0:7879", "[::]:7879", "192.0.2.10:7879"):
            with self.assertRaises(ValueError):
                config.coerce("dashboard_listen", listen)

    def test_the_dashboards_address_must_be_https(self):
        with self.assertRaises(ValueError):
            config.coerce("dashboard_url", "http://agentcake.example.com")


class StolenCookie(Attack):
    def test_scripts_cannot_read_it_and_it_goes_over_https_only_to_this_name_only(self):
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})
        attributes = set_cookie_attributes(answer.headers)
        self.assertTrue(COOKIE.startswith("__Host-"))
        self.assertLessEqual({"httponly", "secure"}, set(attributes))
        self.assertEqual(attributes["path"], "/")
        self.assertNotIn("domain", attributes)

    def test_the_data_folder_never_holds_its_value(self):
        """Neither the cookie's value nor the token it encodes, as bytes or in hex: cake.db keeps its SHA-256 only."""
        value, read = self.running.log_in(), []
        token = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        for folder, _, files in os.walk(self.running.home):
            for name in files:
                with open(os.path.join(folder, name), "rb") as f:
                    data = f.read()
                read.append(name)
                for form in (value.encode(), token, token.hex().encode()):
                    self.assertNotIn(form, data, name)
        self.assertIn(os.path.basename(paths.db_file()), read)

    def test_it_stops_working_at_logout(self):
        cookie = self.logged_in()
        self.assertEqual(self.running.get("/api/overview", cookie).status, 200)
        self.assertEqual(self.running.post("/api/logout", {}, cookie).status, 200)
        self.assertEqual(self.running.get("/api/overview", cookie).status, 401)

    def test_it_stops_working_when_the_password_is_set_again(self):
        cookie = self.logged_in()
        self.assertEqual(self.running.get("/api/overview", cookie).status, 200)
        self.running.set_password(PASSWORD)
        self.assertEqual(self.running.get("/api/overview", cookie).status, 401)

    def test_it_works_until_14_days_after_logging_in_and_never_longer(self):
        """The end is set at login: a request a minute before it works, and does not move it."""
        cookie = self.logged_in()
        self.running.clock.advance(LOGIN["session_days"] * DAY_MS - MINUTE_MS)
        self.assertEqual(self.running.get("/api/overview", cookie).status, 200)
        self.running.clock.advance(MINUTE_MS)
        self.assertEqual(self.running.get("/api/overview", cookie).status, 401)

    def test_a_value_the_attacker_chose_is_never_made_a_login(self):
        planted = self.running.cookie("A" * 43)
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}, planted)
        self.assertEqual(answer.status, 200)
        self.assertNotIn(set_cookie_value(answer.headers), (None, "A" * 43))
        self.assertEqual(self.running.get("/api/overview", planted).status, 401)

    def test_the_log_never_holds_it(self):
        """Nothing the listener writes, on stdout or stderr, holds the cookie, a password tried, the browser's address or
        its User-Agent: the login's line names the address's hash only (dashboard_login_log)."""
        marker = "MarkerBrowser/9.9"
        value = self.running.log_in()
        self.running.get("/api/overview", self.running.cookie(value))
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": WRONG}, {"User-Agent": marker}).status, 401)
        written = self.running.log() + self.running.errors()
        self.assertIn(" dashboard login ", self.running.log())
        for kept_out in (value, PASSWORD, WRONG, ADDRESS, marker, "Traceback"):
            self.assertNotIn(kept_out, written, kept_out)


class StoredScript(Attack):
    def test_the_pages_run_only_their_own_scripts(self):
        directives = policy(self.running.get("/").headers)
        self.assertEqual(directives["script-src"], {"'self'"})
        for name in ("object-src", "base-uri", "frame-ancestors"):
            self.assertEqual(directives[name], {"'none'"}, name)
        loose = {source for source in set().union(*directives.values())
                 if source.startswith("'unsafe-") or source in ("*", "data:", "http:", "https:")}
        self.assertEqual(loose, set())


class CrossSiteRequests(Attack):
    def test_another_site_cannot_delete_the_data(self):
        cookie = self.logged_in()
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                        {"Sec-Fetch-Site": "none"}):
            with self.subTest(headers=headers):
                answer = self.running.post("/api/delete", {"all": True}, {**cookie, **headers})
                self.assertEqual(answer.status, 403, answer.body)

    def test_a_get_from_another_site_or_from_the_website_gets_nothing_even_logged_in(self):
        """SameSite=Lax sends the cookie with another site's links, and with every request the website's own pages send
        (same-site): an /api GET the browser marks as either is refused, so its answer's size and time say nothing of
        the data either (Fetch Metadata's resource isolation). The dashboard's own page (same-origin), an address typed
        or bookmarked (none) and a browser that sends no Sec-Fetch-Site still get it."""
        cookie = self.logged_in()
        for path in ("/api/overview", "/api/login"):
            for site, status in (("cross-site", 403), ("same-site", 403), ("same-origin", 200), ("none", 200),
                                 (None, 200)):
                with self.subTest(path=path, site=site):
                    answer = self.running.get(path, {**cookie, "Sec-Fetch-Site": site})
                    self.assertEqual(answer.status, status, answer.body)

    def test_where_a_request_comes_from_is_checked_before_its_login(self):
        """An /api GET that another site or the website's pages sent, and a POST the dashboard's own page did not send,
        get 403 with a login, with one that has ended and with none alike: the answer says nothing of whether the owner
        is logged in, and no login is looked up for them (Django, too, checks a POST's origin before a view's login)."""
        cookies = {"live": self.logged_in(), "ended": self.running.cookie("a-login-that-has-ended"), "none": {}}
        refused = (("GET", {"Sec-Fetch-Site": "cross-site"}), ("GET", {"Sec-Fetch-Site": "same-site"}),
                   ("POST", {"Sec-Fetch-Site": "cross-site"}),
                   ("POST", {"Sec-Fetch-Site": None, "Origin": "https://evil.example"}))
        with mock.patch.object(dashboard_logins, "live", wraps=dashboard_logins.live) as looked_up:
            for method, headers in refused:
                for name, cookie in cookies.items():
                    with self.subTest(method=method, headers=headers, cookie=name):
                        sent = {**cookie, **headers}
                        answer = (self.running.get("/api/overview", sent) if method == "GET"
                                  else self.running.post("/api/delete", {"all": True}, sent))
                        self.assertEqual(answer.status, 403, answer.body)
        self.assertEqual(looked_up.call_count, 0)

    def test_a_page_opened_from_a_link_on_another_site_still_loads(self):
        """A link in an e-mail or a chat opens the dashboard (SameSite=Lax): only the API refuses another site."""
        for path in ("/", "/assets/app-1a2b.js"):
            with self.subTest(path=path):
                self.assertEqual(self.running.get(path, {"Sec-Fetch-Site": "cross-site"}).status, 200)

    def test_without_sec_fetch_site_the_origin_must_be_the_dashboards(self):
        cookie = self.logged_in()
        for origin in ("https://evil.example", "https://cake.example.com", "http://agentcake.example.com", "null",
                       "https://agentcake.example.com.evil.example", "https://agentcake.example.com:8443", None):
            with self.subTest(origin=origin):
                answer = self.running.post("/api/delete", {"all": True},
                                           {**cookie, "Sec-Fetch-Site": None, "Origin": origin})
                self.assertEqual(answer.status, 403, answer.body)
        allowed = self.running.post("/api/delete", {"all": True}, {**cookie, "Sec-Fetch-Site": None, "Origin": URL})
        self.assertEqual(allowed.status, 200, allowed.body)

    def test_a_form_cannot_post_at_all(self):
        cookie = self.logged_in()
        for kind in FORM_TYPES:
            with self.subTest(kind=kind):
                self.assertEqual(self.running.post("/api/delete", {"all": True},
                                                   {**cookie, "Content-Type": kind}).status, 415)

    def test_a_login_from_another_site_is_refused_and_neither_counted_nor_hashed(self):
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": None, "Origin": "https://evil.example"},
                        {"Content-Type": "text/plain"}):
            with self.subTest(headers=headers):
                self.assertIn(self.running.post("/api/login", {"email": EMAIL, "password": WRONG}, headers).status, (403, 415))
        self.assertEqual(self.running.hashes, 0)
        con = store.db()
        self.addCleanup(con.close)
        self.assertEqual(dashboard_logins.failures(con), 0)

    def test_no_preflight_is_ever_allowed(self):
        answer = self.running.send("OPTIONS", "/api/delete", b"", {
            "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
        self.assertGreaterEqual(answer.status, 400)
        self.assertIsNone(answer.headers.get("Access-Control-Allow-Origin"))


class Clickjacking(Attack):
    def test_no_page_may_be_framed(self):
        headers = self.running.get("/").headers
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(policy(headers)["frame-ancestors"], {"'none'"})


class DirectAPICalls(Attack):
    def test_a_made_up_cookie_or_an_api_key_gets_nothing(self):
        for headers in (self.running.cookie("made-up"), {"Authorization": "Bearer made-up"},
                        {"Cookie": f"agentcake_session={self.running.log_in()}"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.running.get("/api/sessions", headers).status, 401)

    def test_the_server_settings_cannot_be_changed_from_the_dashboard(self):
        cookie, before = self.logged_in(), config.load_cfg()
        for key, value in (("dashboard_url", "https://evil.example"), ("dashboard_listen", "127.0.0.1:9"),
                           ("register_url", "https://evil.example/"), ("public_listen", "0.0.0.0:80")):
            with self.subTest(key=key):
                self.assertEqual(self.running.post("/api/settings", {key: value}, cookie).status, 400)
                self.assertEqual(config.load_cfg()[key], before[key])


class TheCollectionAddress(Attack):
    def test_the_public_listener_has_no_dashboard_route(self):
        """Neither in its route table nor from a public listener running: a fallback in its handler would answer what
        the table does not name. Each request names the collection's address, as Caddy passes it."""
        public = server.Listener((LOCAL_HOST, 0), server.PublicHandler)
        self.addCleanup(public.server_close)
        threading.Thread(target=public.serve_forever, kwargs={"poll_interval": POLL_S}, daemon=True).start()
        self.addCleanup(public.shutdown)
        for method, path in (("GET", "/"), ("GET", "/api/overview"), ("GET", "/api/login"), ("POST", "/api/login"),
                             ("GET", "/static/rrweb-player.umd.cjs")):
            with self.subTest(method=method, path=path):
                self.assertIsNone(routes.resolve(routes.PUBLIC, method, path))
                connection = http.client.HTTPConnection(LOCAL_HOST, public.server_address[1], timeout=START_TIMEOUT_S)
                try:
                    connection.request(method, path, b"{}" if method == "POST" else None,
                                       {"Host": "cake.example.com", "Content-Type": "application/json"})
                    response = connection.getresponse()
                    response.read()
                finally:
                    connection.close()
                self.assertEqual(response.status, 404)

    def test_the_dashboard_listener_refuses_the_collection_name(self):
        self.assertEqual(self.running.get("/", {"Host": "cake.example.com"}).status, 421)


class HostAndForwardedHeaders(Attack):
    def test_only_the_dashboards_own_name_is_answered(self):
        for host in ("cake.example.com", f"127.0.0.1:{self.running.port}", "localhost", "evil.example",
                     "agentcake.example.com.evil.example", "agentcake.example.com:8443", "", None,
                     "xagentcake.example.com", "a.agentcake.example.com", "agentcake.example.com.",
                     "agentcake.example.com:80", "agentcake.example.com:"):
            with self.subTest(host=host):
                self.assertEqual(self.running.get("/api/login", {"Host": host}).status, 421)

    def test_the_name_in_any_case_or_with_the_https_port_is_its_own(self):
        for host in ("AGENTCAKE.Example.COM", "agentcake.example.com:443"):
            self.assertEqual(self.running.get("/api/login", {"Host": host}).status, 200, host)

    def test_x_forwarded_host_is_never_read(self):
        for host in ("evil.example", None):
            with self.subTest(host=host):
                answer = self.running.get("/api/login", {"Host": host, "X-Forwarded-Host": HOST})
                self.assertEqual(answer.status, 421)

    def test_the_limit_counts_by_the_address_caddy_gives_whatever_else_is_sent(self):
        for number in range(LOGIN["address_tries"]):
            spoofed = f"192.0.2.{number}"
            self.wrong(1, headers={"X-Forwarded-For": spoofed, "X-Real-IP": spoofed, "Forwarded": f"for={spoofed}"})
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                           {"X-Forwarded-For": "192.0.2.99"}).status, 429)

    def test_an_empty_or_unreadable_address_shares_the_count_of_none(self):
        for address in ("", "not an address", f"{ADDRESS}, 198.51.100.1", "999.1.1.1", "[2001:db8::1]"):
            self.wrong(1, address)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                           {"X-Cake-Client-IP": None}).status, 429)

    def test_requests_without_caddys_address_share_one_count(self):
        for number in range(LOGIN["address_tries"]):
            self.wrong(1, None, {"X-Forwarded-For": f"192.0.2.{number}"})
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                           {"X-Cake-Client-IP": None}).status, 429)


class DNSRebinding(Attack):
    def test_a_name_that_resolves_here_is_still_not_the_dashboards(self):
        self.assertEqual(self.running.get("/api/overview", {**self.logged_in(), "Host": "rebind.example"}).status,
                         421)


class ReachingOtherMachines(Attack):
    def test_the_only_outgoing_address_is_a_server_setting_the_dashboard_cannot_change(self):
        cookie, before = self.logged_in(), config.load_cfg()["register_url"]
        for value in ("http://169.254.169.254/", "https://169.254.169.254/"):
            with self.subTest(value=value):
                self.assertEqual(self.running.post("/api/settings", {"register_url": value}, cookie).status, 400)
                self.assertEqual(config.load_cfg()["register_url"], before)


if __name__ == "__main__":
    unittest.main()
