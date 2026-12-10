"""The settings page's "Change password" (api/login.py change_password), on the dashboard at a web address only.

    python3 -I -m unittest discover -s tests -p test_api_password.py -v      (from the AgentCake folder)

POST /api/password {"current", "password"} (password-payload.schema.json), with a login: the current password checked as
a login checks one, the new one held to the command's rules (the account's email address among their words). The new
password is set, every other browser's login ends and this browser's stays (Django's update_session_auth_hash, which
PostHog's change of password calls). A wrong current password is a failed login attempt with the same limits, so a
copied cookie guesses no faster here than at the login. Without a login it is 401 before anything is read; never on
the local page or the public listener. The log holds one line for the attempt and one for the new password, never a
password or the email address.
"""
import hashlib
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from api_client import contract_problems  # noqa: E402
from dashboard_harness import EMAIL, PASSWORD, Running, set_cookie_value  # noqa: E402
from agentcake import config, dashboard_logins, dashboard_password, datafiles, routes, store  # noqa: E402
from agentcake.api import answers  # noqa: E402

LOGIN = datafiles.load("data/login.json")
CHANGE = "/api/password"
NEW = "a quiet orchard after the rain"
OTHER_ADDRESS = "198.51.100.23"
REAL_SCRYPT = hashlib.scrypt  # before a test's harness counts its calls


def stored():
    con = store.db()
    try:
        return dashboard_password.current(con)
    finally:
        con.close()


class Changing(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)
        self.mine = self.running.cookie(self.running.log_in())

    def change(self, current=PASSWORD, new=NEW, cookie=None, headers=None):
        return self.running.post(CHANGE, {"current": current, "password": new}, {**(cookie or self.mine),
                                                                                 **(headers or {})})

    def test_the_new_password_is_set_and_this_browser_stays_logged_in(self):
        answer = self.change()
        self.assertEqual((answer.status, answer.body), (200, {"logged_in": True}))
        self.assertEqual(contract_problems({"current": PASSWORD, "password": NEW}, "password-payload"), [])
        self.assertIsNone(set_cookie_value(answer.headers))  # the same login, kept: no new cookie
        self.assertEqual(self.running.get("/api/overview", self.mine).status, 200)
        self.assertTrue(dashboard_password.matches(NEW, stored()))
        self.assertEqual(stored().email, EMAIL)
        self.running.log_in(NEW, OTHER_ADDRESS)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 401)

    def test_every_other_browser_is_logged_out(self):
        others = [self.running.cookie(self.running.log_in()) for _ in range(2)]
        self.assertEqual(self.change().status, 200)
        for other in others:
            self.assertEqual(self.running.get("/api/overview", other).status, 401)
        self.assertEqual(self.running.get("/api/overview", self.mine).status, 200)
        self.assertIn("logins_ended=2", self.running.log())

    def test_a_wrong_current_password_is_400_and_counted_as_a_failed_login_attempt(self):
        answer = self.change(current="not the password at all, sorry")
        self.assertEqual((answer.status, answer.body), (400, {"error": "Incorrect current password."}))
        self.assertTrue(dashboard_password.matches(PASSWORD, stored()))
        self.assertEqual(stored().failures, 1)
        self.assertIn("result=wrong_current_password", self.running.log())
        self.assertEqual(self.running.get("/api/overview", self.mine).status, 200)  # still logged in

    def test_wrong_current_passwords_meet_the_logins_limits(self):
        for _ in range(LOGIN["address_tries"]):
            self.assertEqual(self.change(current="not the password at all, sorry").status, 400)
        answer = self.change()
        self.assertEqual(answer.status, 429)
        self.assertIn("Retry-After", answer.headers)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 429)
        self.assertTrue(dashboard_password.matches(PASSWORD, stored()))

    def test_while_logging_in_is_closed_it_changes_nothing_and_names_the_server_commands(self):
        con = store.db()
        self.addCleanup(con.close)
        for _ in range(LOGIN["total_tries"]):
            dashboard_logins.failed(con)
        con.commit()
        answer = self.change()
        self.assertEqual(answer.status, 403)
        self.assertIn("dashboard password", answer.body["error"])
        self.assertEqual(self.running.hashes, 1)  # the login's own, none here
        self.assertTrue(dashboard_password.matches(PASSWORD, stored()))

    def test_the_right_current_password_clears_the_failed_attempts(self):
        self.change(current="not the password at all, sorry")
        self.assertEqual(self.change().status, 200)
        self.assertEqual(stored().failures, 0)

    def test_a_new_password_the_rules_refuse_is_400_with_their_sentence_not_counted_not_hashed(self):
        c = config.load_cfg()
        before = self.running.hashes
        for new in ("too short", "a" * 20, "agentcake for everyone here", f"{EMAIL} and some more words"):
            with self.subTest(new=new):
                answer = self.change(new=new)
                self.assertEqual((answer.status, answer.body["error"]),
                                 (400, dashboard_password.problem(new, c, EMAIL)))
        self.assertEqual(self.running.hashes, before)
        self.assertEqual(stored().failures, 0)
        self.assertEqual(self.change(new=f"{EMAIL} river").body["error"],
                         "The password can't contain your email address.")

    def test_a_body_without_both_is_400(self):
        for body in ({}, {"current": PASSWORD}, {"password": NEW}, {"current": "", "password": NEW},
                     {"current": PASSWORD, "password": 7}):
            with self.subTest(body=body):
                answer = self.running.post(CHANGE, body, self.mine)
                self.assertEqual(answer.status, 400, answer.body)
                self.assertEqual(answer.body["error"], answers.words()["errors"]["bad_change"])
        self.assertTrue(dashboard_password.matches(PASSWORD, stored()))

    def test_a_password_set_on_the_server_while_this_one_is_checked_wins_and_this_login_has_ended(self):
        calls = []

        def scrypt(*args, **kwargs):
            if not calls:
                calls.append(True)
                self.running.set_password("set on the server meanwhile, long")
            return REAL_SCRYPT(*args, **kwargs)
        self.running.calls.side_effect = scrypt
        answer = self.change()
        self.running.calls.side_effect = None
        self.assertEqual(answer.status, 401, answer.body)
        self.assertTrue(dashboard_password.matches("set on the server meanwhile, long", stored()))

    def test_the_log_holds_no_password_and_no_email_address(self):
        self.change(current="not the password at all, sorry")
        self.change()
        log = self.running.log()
        self.assertIn("result=password_changed", log)
        self.assertIn("dashboard password set", log)
        for secret in (PASSWORD, NEW, "not the password at all, sorry", EMAIL):
            self.assertNotIn(secret, log)


class Guards(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def test_without_a_login_it_is_401_and_hashes_nothing(self):
        for headers in ({}, self.running.cookie("not-a-login-value")):
            with self.subTest(headers=bool(headers)):
                answer = self.running.post(CHANGE, {"current": PASSWORD, "password": NEW}, headers)
                self.assertEqual(answer.status, 401)
        self.assertEqual(self.running.hashes, 0)
        self.assertTrue(dashboard_password.matches(PASSWORD, stored()))

    def test_a_change_another_site_sends_is_refused(self):
        cookie = self.running.cookie(self.running.log_in())
        hashed = self.running.hashes
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                        {"Sec-Fetch-Site": None, "Origin": "https://shop.example.com"}):
            with self.subTest(headers=headers):
                answer = self.running.post(CHANGE, {"current": PASSWORD, "password": NEW}, {**cookie, **headers})
                self.assertEqual(answer.status, 403)
        self.assertEqual(self.running.hashes, hashed)

    def test_it_is_on_the_dashboard_listener_only_and_needs_a_login(self):
        self.assertIsNone(routes.route_for(routes.PUBLIC, "POST", CHANGE))
        self.assertIs(routes.resolve(routes.LOCAL, "POST", CHANGE), answers.no_route)
        self.assertTrue(routes.route_for(routes.DASHBOARD, "POST", CHANGE).login)


if __name__ == "__main__":
    unittest.main()
