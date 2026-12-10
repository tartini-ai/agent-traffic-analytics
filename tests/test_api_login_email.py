"""The email address of the dashboard's account as its login name (api/login.py log_in), as PostHog's: POST /api/login
{"email", "password"} with a wrong email address answers as a wrong password does (401, one sentence for both) and
counts as a failed attempt, the password hashed either way, so that neither the answer nor its time says whether an
address has the account; the address compared in lower case, without the spaces around it; and a password a 0.6.5
candidate set without an email address opens no login. Split from test_api_login.py.

    python3 -I -m unittest discover -s tests -p test_api_login_email.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dashboard_harness import EMAIL, PASSWORD, Running, set_cookie_value  # noqa: E402
from agentcake import dashboard_logins, datafiles, store  # noqa: E402

LOGIN = datafiles.load("data/login.json")
WRONG = "a wrong password, long enough"


class EmailAddress(unittest.TestCase):
    """The email address is the login name (PostHog's): one sentence for a wrong address and a wrong password, which
    count alike, and the password hashed either way, so that neither the answer nor its time says whether an address
    has the account."""

    def setUp(self):
        self.running = Running(self)

    def test_a_wrong_email_address_with_the_right_password_is_401_with_the_wrong_passwords_sentence(self):
        wrong_email = self.running.post("/api/login", {"email": "someone@example.net", "password": PASSWORD})
        wrong_password = self.running.post("/api/login", {"email": EMAIL, "password": WRONG})
        self.assertEqual((wrong_email.status, wrong_password.status), (401, 401))
        self.assertEqual(wrong_email.body, wrong_password.body)
        self.assertEqual(wrong_email.body["error"], "Incorrect email address or password.")
        self.assertIsNone(set_cookie_value(wrong_email.headers))

    def test_the_password_is_hashed_whatever_the_email_address(self):
        self.running.post("/api/login", {"email": "someone@example.net", "password": WRONG})
        self.assertEqual(self.running.hashes, 1)

    def test_a_wrong_email_address_counts_as_a_failed_attempt(self):
        for _ in range(LOGIN["address_tries"]):
            self.running.post("/api/login", {"email": "someone@example.net", "password": PASSWORD})
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 429)
        con = store.db()
        self.addCleanup(con.close)
        self.assertEqual(dashboard_logins.failures(con), LOGIN["address_tries"])

    def test_the_email_address_is_compared_in_lower_case_without_the_spaces_around_it(self):
        for typed in ("Owner@Example.COM", "  owner@example.com ", "OWNER@EXAMPLE.COM"):
            with self.subTest(typed=typed):
                self.assertEqual(self.running.post("/api/login", {"email": typed, "password": PASSWORD}).status, 200)

    def test_a_password_set_by_a_candidate_without_an_email_address_opens_no_login(self):
        """A cake.db a 0.6.5 candidate set up has a password and no email address (store.ADDED_COLUMNS): no login
        opens it, whatever is typed, until the command sets the account again. It is not "no account": the page
        never asks for a new one then."""
        con = store.db()
        self.addCleanup(con.close)
        con.execute("UPDATE dashboard_password SET email = NULL")
        con.commit()
        for typed in (EMAIL, "", "None"):
            with self.subTest(typed=typed):
                self.assertEqual(self.running.post("/api/login", {"email": typed or " ", "password": PASSWORD}).status,
                                 401)
        self.assertEqual(self.running.get("/api/login").body["password_set"], True)
        self.running.set_password(PASSWORD)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD}).status, 200)


if __name__ == "__main__":
    unittest.main()
