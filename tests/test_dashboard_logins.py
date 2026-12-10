"""Logins to the dashboard at a web address (dashboard_logins.py), their cookie, and the wrong passwords in a row.

    python3 -I -m unittest discover -s tests -p test_dashboard_logins.py -v      (from the AgentCake folder)

A login is token_bytes of random data in the cookie __Host-agentcake_session (Secure, HttpOnly, SameSite=Lax, Path=/,
no Domain, Max-Age of 14 days); cake.db keeps only its SHA-256, so that the database or a backup gives no login that
works. A login ends after 14 days whatever its use (never extended, as Django's sessions in PostHog 1.0), or when its
browser logs out. Wrong passwords in a row from anywhere are counted in cake.db, so a restart keeps them; at
total_tries logging in is closed until a password is set again, and a login starts the count again from 0. The clock is
passed in.
"""
import hashlib
import http.client
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from agentcake import dashboard_logins, dashboard_password, datafiles, store  # noqa: E402

NOW_MS = 1_800_000_000_000  # a fixed clock: 2027-01-15
DAY_MS = 86_400_000
COOKIE = "__Host-agentcake_session"
LOGIN = datafiles.load("data/login.json")
EMAIL = "owner@example.com"  # the account's


def headers(*cookies):
    message = http.client.HTTPMessage()
    for line in cookies:
        message["Cookie"] = line
    return message


class Home(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-dashboard-logins-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patched = mock.patch.dict(os.environ, {"CAKE_HOME": self.home})
        patched.start(); self.addCleanup(patched.stop)
        cheap = mock.patch.dict(datafiles.load("data/login.json")["scrypt"], {"n": 2, "r": 1, "p": 1})
        cheap.start(); self.addCleanup(cheap.stop)
        self.con = store.db()
        self.addCleanup(self.con.close)
        dashboard_password.replace(self.con, dashboard_password.made("violet tractor midnight harbour", NOW_MS, EMAIL))

    def start(self, now_ms=NOW_MS):
        token = dashboard_logins.start(self.con, now_ms)
        self.con.commit()
        return token


class Logins(Home):
    def test_a_new_login_is_live(self):
        self.assertTrue(dashboard_logins.live(self.con, self.start(), NOW_MS))

    def test_only_the_sha256_of_its_cookie_is_stored(self):
        token = self.start()
        rows = self.con.execute("SELECT hash FROM dashboard_logins").fetchall()
        self.assertEqual(rows, [(hashlib.sha256(token.encode()).hexdigest(),)])
        self.con.close()
        for name in os.listdir(self.home):
            with open(os.path.join(self.home, name), "rb") as f:
                self.assertNotIn(token.encode(), f.read(), name)

    def test_each_login_gets_a_new_random_value(self):
        tokens = {self.start() for _ in range(3)}
        self.assertEqual(len(tokens), 3)
        for token in tokens:
            self.assertGreaterEqual(len(token), LOGIN["token_bytes"])  # base64url: 4 characters for every 3 bytes

    def test_an_unknown_or_empty_value_is_no_login(self):
        self.start()
        for token in ("", "x", "A" * 43, None):
            self.assertFalse(dashboard_logins.live(self.con, token, NOW_MS), repr(token))

    def test_it_ends_14_days_later_however_much_it_is_used(self):
        token = self.start()
        for day in range(LOGIN["session_days"]):
            self.assertTrue(dashboard_logins.live(self.con, token, NOW_MS + day * DAY_MS))
        self.assertFalse(dashboard_logins.live(self.con, token, NOW_MS + LOGIN["session_days"] * DAY_MS))
        created, expires = self.con.execute("SELECT created_ms, expires_ms FROM dashboard_logins").fetchone()
        self.assertEqual((created, expires), (NOW_MS, NOW_MS + LOGIN["session_days"] * DAY_MS))

    def test_logging_out_ends_that_login_only(self):
        mine, other = self.start(), self.start()
        dashboard_logins.end(self.con, mine)
        self.con.commit()
        self.assertFalse(dashboard_logins.live(self.con, mine, NOW_MS))
        self.assertTrue(dashboard_logins.live(self.con, other, NOW_MS))

    def test_a_new_login_clears_the_logins_that_have_ended(self):
        self.start(NOW_MS)
        self.start(NOW_MS + LOGIN["session_days"] * DAY_MS)
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM dashboard_logins").fetchone()[0], 1)

    def test_setting_a_password_ends_every_login(self):
        token = self.start()
        dashboard_password.replace(self.con, dashboard_password.made("another phrase entirely", NOW_MS + 1, EMAIL))
        self.assertFalse(dashboard_logins.live(self.con, token, NOW_MS + 1))

    def test_ending_the_others_keeps_the_logins_given_and_counts_the_live_ones_it_ended(self):
        mine, other = self.start(), self.start()
        self.start(NOW_MS - LOGIN["session_days"] * DAY_MS)  # ended by itself: goes, uncounted
        self.assertEqual(dashboard_logins.end_others(self.con, [mine, "", "not-a-login"], NOW_MS + 1), 1)
        self.assertTrue(dashboard_logins.live(self.con, mine, NOW_MS + 1))
        self.assertFalse(dashboard_logins.live(self.con, other, NOW_MS + 1))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM dashboard_logins").fetchone()[0], 1)


class Cookie(unittest.TestCase):
    def attributes(self, set_cookie):
        name_value, *rest = [part.strip() for part in set_cookie.split(";")]
        return name_value, {part.split("=")[0].lower(): part.partition("=")[2] for part in rest}

    def test_a_login_cookie_is_host_only_secure_http_only_lax_and_lasts_14_days(self):
        name_value, attributes = self.attributes(dashboard_logins.set_cookie("tok3n"))
        self.assertEqual(name_value, f"{COOKIE}=tok3n")
        self.assertEqual(attributes, {"max-age": str(LOGIN["session_days"] * 86_400), "path": "/", "secure": "",
                                      "httponly": "", "samesite": "Lax"})

    def test_logging_out_sends_the_cookie_back_empty_and_ended(self):
        name_value, attributes = self.attributes(dashboard_logins.ended_cookie())
        self.assertEqual(name_value, f"{COOKIE}=")
        self.assertEqual(attributes["max-age"], "0")
        self.assertEqual({"path", "secure", "httponly", "samesite"} - set(attributes), set())
        self.assertNotIn("domain", attributes)

    def test_only_the_dashboards_own_cookie_is_read_every_value_once_in_order(self):
        """Another cookie's name, however alike, is never read; every value of the dashboard's own is, each once:
        an older browser also sends a nameless cookie another subdomain set on the whole domain, its value
        "__Host-agentcake_session=junk" read as one of these, before the real one when its path is longer."""
        sent = headers(f"theme=dark; {COOKIE}=one; agentcake_session=two", f"x{COOKIE}=three; {COOKIE}2=four",
                       f"{COOKIE} = five ;{COOKIE}=six; {COOKIE}=one")
        self.assertEqual(dashboard_logins.presented(sent), ["one", "six"])
        self.assertEqual(dashboard_logins.presented(headers(f"x{COOKIE}=three", f"{COOKIE}=six")), ["six"])
        self.assertEqual(dashboard_logins.presented(headers()), [])

    def test_no_more_values_are_read_than_a_browser_keeps_for_one_site(self):
        most = LOGIN["cookie"]["most_values"]
        sent = headers("; ".join(f"{COOKIE}=v{number}" for number in range(most * 3)))
        self.assertEqual(dashboard_logins.presented(sent), [f"v{number}" for number in range(most)])


class Shadowed(Home):
    """A sibling subdomain (a dangling CNAME, a host serving others' pages) sets a cookie of the same name on the whole
    site, as an older browser takes a nameless one: it neither logs in nor pushes the real login out."""

    def test_a_planted_value_before_the_real_login_leaves_it_logged_in(self):
        real = self.start()
        self.assertTrue(dashboard_logins.any_live(self.con, ["junk", "more junk", real], NOW_MS))

    def test_planted_values_alone_are_no_login(self):
        self.assertFalse(dashboard_logins.any_live(self.con, ["junk", "", "x" * 43], NOW_MS))
        self.assertFalse(dashboard_logins.any_live(self.con, [], NOW_MS))

    def test_many_values_are_looked_up_in_parts_of_what_one_statement_takes(self):
        real = self.start()
        planted = [f"junk{number}" for number in range(store.SQL_VARIABLES * 2)]
        self.assertTrue(dashboard_logins.any_live(self.con, planted + [real], NOW_MS))
        self.assertFalse(dashboard_logins.any_live(self.con, planted, NOW_MS))


class WrongPasswords(Home):
    def test_none_are_counted_at_first(self):
        self.assertEqual(dashboard_logins.failures(self.con), 0)

    def test_each_is_counted_and_a_restart_keeps_the_count(self):
        for count in range(1, 4):
            self.assertEqual(dashboard_logins.failed(self.con), count)
        self.con.commit()
        reopened = store.db()
        self.addCleanup(reopened.close)
        self.assertEqual(dashboard_logins.failures(reopened), 3)

    def test_a_login_starts_the_count_again(self):
        dashboard_logins.failed(self.con); dashboard_logins.failed(self.con)
        dashboard_logins.succeeded(self.con)
        self.assertEqual(dashboard_logins.failures(self.con), 0)

    def test_logging_in_closes_at_total_tries_until_a_password_is_set_again(self):
        for _ in range(LOGIN["total_tries"] - 1):
            dashboard_logins.failed(self.con)
        self.assertFalse(dashboard_logins.closed(dashboard_password.current(self.con)))
        dashboard_logins.failed(self.con)
        self.con.commit()
        self.assertTrue(dashboard_logins.closed(dashboard_password.current(self.con)))
        dashboard_password.replace(self.con, dashboard_password.made("another phrase entirely", NOW_MS + 1, EMAIL))
        self.assertFalse(dashboard_logins.closed(dashboard_password.current(self.con)))

    def test_the_count_names_no_address(self):
        columns = {column[0] for column in self.con.execute("SELECT * FROM dashboard_password").description}
        self.assertIn("failures", columns)
        self.assertEqual(columns & {"address", "ip", "ip_hash"}, set())

    def test_without_a_password_nothing_is_counted(self):
        dashboard_password.forget(self.con, NOW_MS)
        self.assertEqual(dashboard_logins.failed(self.con), 0)
        self.assertEqual(dashboard_logins.failures(self.con), 0)


if __name__ == "__main__":
    unittest.main()
