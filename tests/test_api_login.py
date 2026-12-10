"""The dashboard's login (api/login.py) on the dashboard listener: GET /api/login, POST /api/login, POST /api/logout.

    python3 -I -m unittest discover -s tests -p test_api_login.py -v      (from the AgentCake folder)

GET /api/login says whether this browser is logged in, and whether the account is set up ({"logged_in": bool,
"password_set": bool}, web/src/data/schema/login.schema.json), with the account's email address once logged in.
POST /api/login takes {"email": "<text>", "password": "<text>"} (login-payload.schema.json): the account's gives a new
login in the cookie __Host-agentcake_session; a wrong email address or a wrong password 401, one sentence for both, and
the password hashed either way; an address with address_tries failed attempts in a row waits address_wait_minutes (429,
Retry-After); total_tries failed attempts in a row close logging in until the password is set again (403). A body
without both is 400, not counted and not hashed. POST /api/logout ends this browser's login. Every non-2xx answer is
{"error": "<sentence>"}. The server's log gets one line for each attempt: the time, the result and the first 8 digits of
the address's salted hash, never the email address, the password, the cookie, the address or the browser; and one line
when the password changes, with how many logins that ended. The email address as the login name:
test_api_login_email.py.
"""
import hashlib
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from api_client import contract_problems  # noqa: E402
from dashboard_harness import (ADDRESS, COOKIE, EMAIL, PASSWORD, Running, set_cookie_attributes,  # noqa: E402
                               set_cookie_value)
from agentcake import dashboard_logins, dashboard_password, datafiles, store  # noqa: E402
from agentcake.api import login  # noqa: E402
from agentcake.wording import product  # noqa: E402
from tools import privacy_scan  # noqa: E402

LOGIN = datafiles.load("data/login.json")
MINUTE_MS = 60_000
WRONG = "a wrong password, long enough"
OTHER_ADDRESS = "198.51.100.23"
UA = "Mozilla/5.0 (Macintosh) TestBrowser/1.0"
REAL_SCRYPT = hashlib.scrypt  # before a test's harness counts its calls


class Status(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def test_without_a_login_it_says_logged_out(self):
        answer = self.running.get("/api/login")
        self.assertEqual((answer.status, answer.body), (200, {"logged_in": False, "password_set": True,
                                                              "reset": login._reset()}))
        self.assertEqual(contract_problems(answer.body, "login"), [])

    def test_without_a_login_it_says_how_to_set_the_password_again_on_the_server(self):
        """The login page's "Forgot password?": both commands in full, the login page's and doctor's own
        (login.password_commands), and that a new password logs everyone out, whoever set the old one."""
        said = self.running.get("/api/login").body["reset"]
        command = product()["command"]
        self.assertIn(f"docker compose exec {command} python3 -I -m {command} dashboard password", said)
        self.assertIn(f"sudo -u cake env CAKE_HOME=/var/lib/cake python3 -I /opt/cake/app/{command}/__main__.py "
                      "dashboard password", said)
        self.assertIn(login.password_commands(), said)
        self.assertIn("logs out everyone", said)
        cookie = self.running.cookie(self.running.log_in())  # logged in: the page shows it again after Log out
        self.assertEqual(self.running.get("/api/login", cookie).body["reset"], said)

    def test_with_a_login_it_says_logged_in_and_the_accounts_email_address(self):
        cookie = self.running.cookie(self.running.log_in())
        answer = self.running.get("/api/login", cookie)
        self.assertEqual(answer.body, {"logged_in": True, "password_set": True, "email": EMAIL, "reset": login._reset()})
        self.assertEqual(contract_problems(answer.body, "login"), [])

    def test_without_a_login_it_never_says_the_accounts_email_address(self):
        self.assertNotIn(EMAIL, repr(self.running.get("/api/login").body))

    def test_a_login_14_days_old_has_ended(self):
        cookie = self.running.cookie(self.running.log_in())
        self.running.clock.advance(LOGIN["session_days"] * 24 * 60 * MINUTE_MS)
        self.assertEqual(self.running.get("/api/login", cookie).body, {"logged_in": False, "password_set": True,
                                                                       "reset": login._reset()})
        self.assertEqual(self.running.get("/api/overview", cookie).status, 401)


class LoggingIn(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def test_the_right_password_logs_in_with_a_new_cookie(self):
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})
        self.assertEqual((answer.status, answer.body), (200, {"logged_in": True}))
        self.assertEqual(contract_problems({"email": EMAIL, "password": PASSWORD}, "login-payload"), [])
        self.assertRegex(set_cookie_value(answer.headers), r"^[A-Za-z0-9_-]{43}$")

    def test_the_cookie_is_host_only_secure_http_only_lax_for_14_days(self):
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})
        self.assertEqual(set_cookie_attributes(answer.headers), {
            "max-age": str(LOGIN["session_days"] * 86_400), "path": "/", "secure": "", "httponly": "",
            "samesite": "Lax"})

    def test_each_login_gets_a_new_value_never_the_one_the_browser_brought(self):
        first = self.running.log_in()
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}, self.running.cookie(first))
        self.assertNotIn(set_cookie_value(answer.headers), (None, first))

    def test_the_password_is_compared_after_nfkc_normalization(self):
        self.running.set_password("cafe\u0301 au lait in the morning")
        answer = self.running.post("/api/login", {"email": EMAIL, "password": "caf\u00e9 au lait in the morning"})
        self.assertEqual(answer.status, 200)

    def test_a_wrong_password_is_401_without_a_cookie(self):
        answer = self.running.post("/api/login", {"email": EMAIL, "password": WRONG})
        self.assertEqual(answer.status, 401)
        self.assertIsInstance(answer.body["error"], str)
        self.assertIsNone(answer.headers.get("Set-Cookie"))

    def test_a_body_without_an_email_address_and_a_password_is_400_not_counted_not_hashed(self):
        for body in (b"[]", b"{}", b'{"password": 7}', b'{"password": ""}', b'{"password": null}', b"not json",
                     b'{"password": "violet tractor midnight harbour"}', b'{"email": "owner@example.com"}',
                     b'{"email": "", "password": "violet tractor midnight harbour"}',
                     b'{"email": 7, "password": "violet tractor midnight harbour"}'):
            with self.subTest(body=body):
                answer = self.running.send("POST", "/api/login", body, {
                    "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"})
                self.assertEqual(answer.status, 400, answer.body)
        self.assertEqual(self.running.hashes, 0)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 200)
        self.assertNotIn("wrong_password", self.running.log())

    def test_a_lone_surrogate_is_a_wrong_password_not_an_error(self):
        answer = self.running.post("/api/login", {"email": EMAIL, "password": "\ud800 and the rest of it"})
        self.assertEqual(answer.status, 401, answer.body)
        self.assertIn("result=wrong_password", self.running.log())

    def test_a_password_set_again_while_one_is_checked_starts_no_login_and_counts_nothing(self):
        """The command sets a new password (another process) while the old one is being hashed for a login: the login
        it was right for is not started, as setting the password ends every login, and nothing is counted."""
        replaced = []

        def scrypt(*args, **kwargs):
            if not replaced:
                replaced.append(True)
                self.running.set_password("a brand new phrase for the dashboard")
            return REAL_SCRYPT(*args, **kwargs)
        self.running.calls.side_effect = scrypt
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})
        self.assertEqual(answer.status, 401, answer.body)
        self.assertIsNone(set_cookie_value(answer.headers))
        con = store.db()
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM dashboard_logins").fetchone()[0], 0)
        self.assertEqual(dashboard_logins.failures(con), 0)

    def test_a_login_clears_both_counts(self):
        for _ in range(LOGIN["address_tries"] - 1):
            self.running.post("/api/login", {"email": EMAIL, "password": WRONG})
        self.running.log_in()
        for _ in range(LOGIN["address_tries"] - 1):
            self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": WRONG}).status, 401)
        con = store.db()
        self.addCleanup(con.close)
        self.assertEqual(dashboard_logins.failures(con), LOGIN["address_tries"] - 1)


class Limits(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def wrong(self, times, address=ADDRESS):
        for _ in range(times):
            self.running.post("/api/login", {"email": EMAIL, "password": WRONG}, {"X-Cake-Client-IP": address})

    def test_an_address_with_five_wrong_in_a_row_waits_15_minutes(self):
        self.wrong(LOGIN["address_tries"])
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})
        self.assertEqual(answer.status, 429)
        self.assertEqual(answer.headers.get("Retry-After"), str(LOGIN["address_wait_minutes"] * 60))
        self.assertIn(f"{LOGIN['address_wait_minutes']} minutes", answer.body["error"])

    def test_the_wait_counts_down_and_then_it_may_try_again(self):
        self.wrong(LOGIN["address_tries"])
        self.running.clock.advance(14 * MINUTE_MS)
        self.assertIn("1 minute", self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).body["error"])
        self.running.clock.advance(MINUTE_MS)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 200)

    def test_another_address_may_still_try(self):
        self.wrong(LOGIN["address_tries"])
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                           {"X-Cake-Client-IP": OTHER_ADDRESS}).status, 200)

    def test_total_tries_in_a_row_from_anywhere_close_logging_in(self):
        for number in range(LOGIN["total_tries"]):
            self.wrong(1, f"203.0.113.{number}")
        answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                   {"X-Cake-Client-IP": OTHER_ADDRESS})
        self.assertEqual(answer.status, 403)
        self.assertIn("dashboard password", answer.body["error"])
        self.assertIn("failed login attempts", answer.body["error"])
        self.assertEqual(self.running.get("/api/login").status, 403)

    def test_a_login_made_before_logging_in_closed_goes_on(self):
        """Closing logging in stops new logins only: one made before goes on until it ends (dashboard_logins.py), and
        GET /api/login says so, 200 and true, while a browser without a login gets 403."""
        cookie = self.running.cookie(self.running.log_in())
        for number in range(LOGIN["total_tries"]):
            self.wrong(1, f"203.0.113.{number}")
        answer = self.running.get("/api/login", cookie)
        self.assertEqual((answer.status, answer.body), (200, {"logged_in": True, "password_set": True, "email": EMAIL,
                                                              "reset": login._reset()}))
        self.assertEqual(self.running.get("/api/overview", cookie).status, 200)
        self.assertEqual(self.running.get("/api/login").status, 403)

    def test_closed_stays_closed_after_a_restart_until_the_password_is_set_again(self):
        for number in range(LOGIN["total_tries"]):
            self.wrong(1, f"203.0.113.{number}")
        self.running.restart()
        self.assertEqual(self.running.get("/api/login").status, 403)
        self.running.set_password(PASSWORD)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 200)

    def test_a_new_password_clears_an_addresss_wait(self):
        self.wrong(LOGIN["address_tries"])
        self.running.set_password("a brand new phrase for the dashboard")
        answer = self.running.post("/api/login", {"email": EMAIL, "password": "a brand new phrase for the dashboard"})
        self.assertEqual(answer.status, 200)


class LoggingOut(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)
        self.cookie = self.running.cookie(self.running.log_in())

    def test_logging_out_ends_the_login_and_empties_the_cookie(self):
        answer = self.running.post("/api/logout", {}, self.cookie)
        self.assertEqual((answer.status, answer.body), (200, {"logged_in": False}))
        self.assertEqual(set_cookie_value(answer.headers), "")
        self.assertEqual(set_cookie_attributes(answer.headers)["max-age"], "0")
        self.assertEqual(self.running.get("/api/overview", self.cookie).status, 401)

    def test_another_browsers_login_goes_on(self):
        other = self.running.cookie(self.running.log_in())
        self.running.post("/api/logout", {}, self.cookie)
        self.assertEqual(self.running.get("/api/overview", other).status, 200)

    def test_setting_the_password_again_ends_every_login(self):
        self.running.set_password(PASSWORD)
        self.assertEqual(self.running.get("/api/overview", self.cookie).status, 401)

    def test_a_login_that_has_ended_still_logs_out_and_empties_the_cookie(self):
        """A login ended by a new password, or 14 days old, is gone already: logging out answers 200 all the same and
        empties the browser's cookie, which would otherwise stay. Without any cookie it is 200 too."""
        self.running.set_password("a brand new phrase for the dashboard")
        for headers in (self.cookie, {}):
            with self.subTest(cookie=bool(headers)):
                answer = self.running.post("/api/logout", {}, headers)
                self.assertEqual((answer.status, answer.body), (200, {"logged_in": False}))
                self.assertEqual(set_cookie_attributes(answer.headers)["max-age"], "0")


class PasswordChanges(unittest.TestCase):
    def test_a_request_that_read_the_old_password_never_logs_it_as_set(self):
        """Two requests around `agentcake dashboard password`: the one that read the old record before the change
        would follow it after the other followed the new one. The new password is logged once, and the old one never
        as set again: reading the password and following it are one step."""
        running = Running(self)
        old = login.password()
        new = old._replace(salt="ab" * 16, set_ms=old.set_ms + MINUTE_MS, logins_ended=7)
        before = len(running.log())
        reads, other = [], threading.Thread(target=login.password)

        def current(con):
            reads.append(con)
            if len(reads) > 1:
                return new
            other.start()
            other.join(timeout=1)  # the other request reads the new password meanwhile, or waits for this one
            return old
        with mock.patch.object(dashboard_password, "current", side_effect=current):
            login.password()
            other.join()
            login.password()
        added = running.log()[before:]
        self.assertEqual(added.count("dashboard password set"), 1, added)
        self.assertIn("logins_ended=7", added)


    def test_a_password_set_while_one_is_hashed_starts_no_login_and_counts_nothing(self):
        """`agentcake dashboard password` while a request's hash runs: the password it checked is no longer the one set,
        so a right one starts no login that would outlive the change, and a wrong one is not counted (login._write
        looks again, in the transaction that would write)."""
        running, new = Running(self), "an entirely new phrase for it"
        for sent in (PASSWORD, WRONG):
            with self.subTest(sent=sent):
                changed = []

                def scrypt(*args, **kwargs):
                    if not changed:  # first: set_password's own hash comes back here
                        changed.append(True)
                        running.set_password(new if sent == PASSWORD else new + " again")
                    return REAL_SCRYPT(*args, **kwargs)
                running.calls.side_effect = scrypt
                answer = running.post("/api/login", {"email": EMAIL, "password": sent})
                running.calls.side_effect = None
                self.assertEqual(answer.status, 401)
                self.assertIsNone(set_cookie_value(answer.headers))
                self.assertEqual(login.password().failures, 0)
        self.assertEqual(running.post("/api/login", {"email": EMAIL, "password": new + " again"}).status, 200)


class Log(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def attempt(self, password):
        return self.running.post("/api/login", {"email": EMAIL, "password": password}, {"User-Agent": UA})

    def lines(self):
        return [line for line in self.running.log().splitlines() if "dashboard login" in line]

    def test_each_attempt_is_one_line_with_the_time_the_result_and_eight_digits_of_the_address(self):
        self.attempt(PASSWORD)
        self.attempt(WRONG)
        first, second = self.lines()
        self.assertIn("2027-01-15T", first)
        self.assertIn("result=success", first)
        self.assertIn("result=wrong_password", second)
        self.assertRegex(first, r"address=[0-9a-f]{8}(\s|$)")

    def test_a_wait_has_a_result_of_its_own(self):
        for _ in range(LOGIN["address_tries"] + 1):
            self.attempt(WRONG)
        self.assertIn("result=address_waits", self.lines()[-1])

    def test_closed_has_a_result_of_its_own(self):
        for number in range(LOGIN["total_tries"] + 1):
            self.running.post("/api/login", {"email": EMAIL, "password": WRONG},
                              {"X-Cake-Client-IP": f"203.0.113.{number}"})
        self.assertIn("result=closed", self.lines()[-1])

    def test_a_request_without_an_address_is_named_by_a_dash(self):
        self.running.post("/api/login", {"email": EMAIL, "password": WRONG}, {"X-Cake-Client-IP": None})
        self.assertIn("address=-", self.lines()[-1])

    def test_the_log_never_holds_the_password_the_cookie_the_address_or_the_browser(self):
        cookie = set_cookie_value(self.attempt(PASSWORD).headers)
        self.attempt(WRONG)
        self.running.get("/api/sessions", self.running.cookie(cookie))
        said = self.running.log()
        for secret in (EMAIL, PASSWORD, WRONG, cookie, hashlib.sha256(cookie.encode()).hexdigest(), ADDRESS, UA,
                       "/api/sessions", COOKIE):
            self.assertNotIn(secret, said)

    def test_a_new_password_is_one_line_saying_how_many_logins_it_ended(self):
        self.running.log_in(); self.running.log_in()
        self.running.set_password("a brand new phrase for the dashboard")
        self.running.get("/api/login")
        changed = [line for line in self.running.log().splitlines() if "dashboard password" in line]
        self.assertEqual(len(changed), 1, changed)
        self.assertIn("logins_ended=2", changed[0])
        self.assertTrue(re.search(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", changed[0]), changed[0])


class PrivacyScan(unittest.TestCase):
    """What the design asks of the log and the data folder, checked by the privacy scan run before each release: the
    passwords typed, the cookie and the address are canaries, found nowhere."""

    def test_neither_the_data_folder_nor_the_log_holds_a_password_the_cookie_or_the_address(self):
        running = Running(self)
        new = "a brand new phrase for the dashboard"
        cookie = running.log_in()
        running.post("/api/login", {"email": EMAIL, "password": WRONG})
        running.get("/api/overview", running.cookie(cookie))
        running.post("/api/logout", {}, running.cookie(cookie))
        running.set_password(new)
        running.get("/api/login")
        logs = tempfile.mkdtemp(prefix="agentcake-dashboard-log-")
        self.addCleanup(shutil.rmtree, logs, True)
        with open(os.path.join(logs, "serve.log"), "w", encoding="utf-8") as f:
            f.write(running.log())
        scanned = privacy_scan.scan(running.home, [logs], [PASSWORD, WRONG, new, cookie, ADDRESS])
        self.assertEqual((scanned["found"], scanned["unreadable"]), (0, []), scanned["by_kind"])
        self.assertGreater(scanned["read"].get("cells", 0), 0, "cake.db was read")
        self.assertGreater(scanned["read"].get("lines", 0), 0, "the log was read")
        self.assertGreater(privacy_scan.scan(running.home, [logs], ["result=success"])["found"], 0, "a canary is found")


class LogWithoutAPassword(unittest.TestCase):
    def test_an_attempt_without_a_password_set_has_a_result_of_its_own(self):
        running = Running(self, password=None)
        self.assertEqual(running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 503)
        self.assertIn("result=no_password", running.log())


if __name__ == "__main__":
    unittest.main()
