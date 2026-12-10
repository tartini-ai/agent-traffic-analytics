"""The account of the dashboard at a web address beyond its password (dashboard_password.py): the email address, which
is its login name, matched in lower case without the spaces around it; the settings page's new password
(dashboard_password.change), which keeps the logins of the tokens given and ends every other one; and a cake.db a 0.6.5
candidate set up, which gets the email column, empty. Split from test_dashboard_password.py, whose helpers it uses.

    python3 -I -m unittest discover -s tests -p test_dashboard_account.py -v      (from the AgentCake folder)
"""
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_home import scratch  # noqa: E402
from test_dashboard_password import EMAIL, GOOD, NOW_MS, Home, cheap_scrypt  # noqa: E402
from agentcake import dashboard_logins, dashboard_password, store  # noqa: E402


def setUpModule():
    scratch(unittest.addModuleCleanup)


class EmailAddress(unittest.TestCase):
    def setUp(self):
        cheap_scrypt(self)
        self.record = dashboard_password.made(GOOD, NOW_MS, EMAIL)

    def test_it_matches_in_lower_case_without_the_spaces_around_it(self):
        for typed in (EMAIL, "Owner@Example.com", " OWNER@EXAMPLE.COM\t"):
            self.assertTrue(dashboard_password.email_matches(typed, self.record), typed)

    def test_another_address_does_not_match(self):
        for typed in ("owner@example.org", "owner@mail.example.com", "", "ownerexample.com", "owner@example.com.",
                      "\ud800@example.com"):
            self.assertFalse(dashboard_password.email_matches(typed, self.record), repr(typed))

    def test_a_record_without_one_matches_none(self):
        """A 0.6.5 candidate's record: no email address, so no login opens it, not even an empty one."""
        for email in (None, ""):
            record = self.record._replace(email=email)
            for typed in ("", " ", EMAIL, "None"):
                self.assertFalse(dashboard_password.email_matches(typed, record), (email, typed))


class Changing(Home):
    """The settings page's new password (dashboard_password.change): this browser's login stays, every other one ends."""

    def test_the_logins_of_the_tokens_given_stay_and_the_rest_end(self):
        self.set_password(GOOD)
        mine = dashboard_logins.start(self.con, NOW_MS)
        for _ in range(2):
            dashboard_logins.start(self.con, NOW_MS)
        self.con.execute("UPDATE dashboard_password SET failures = 3")
        self.con.commit()
        salt = dashboard_password.current(self.con).salt
        new = dashboard_password.made("another phrase entirely", NOW_MS + 1, EMAIL)
        self.assertEqual(dashboard_password.change(self.con, salt, new, ["planted-value", mine]), 2)
        self.assertTrue(dashboard_logins.live(self.con, mine, NOW_MS + 2))
        self.assertEqual(len(self.rows("dashboard_logins")), 1)
        record = dashboard_password.current(self.con)
        self.assertTrue(dashboard_password.matches("another phrase entirely", record))
        self.assertEqual((record.failures, record.logins_ended, record.email), (0, 2, EMAIL))

    def test_a_password_set_again_meanwhile_stays_and_nothing_is_written(self):
        self.set_password(GOOD)
        mine = dashboard_logins.start(self.con, NOW_MS)
        self.con.commit()
        checked = dashboard_password.current(self.con).salt
        self.set_password("set on the server meanwhile", NOW_MS + 1)
        new = dashboard_password.made("another phrase entirely", NOW_MS + 2, EMAIL)
        self.assertIsNone(dashboard_password.change(self.con, checked, new, [mine]))
        self.assertTrue(dashboard_password.matches("set on the server meanwhile", dashboard_password.current(self.con)))


class CandidateDatabase(unittest.TestCase):
    """A cake.db a 0.6.5 candidate set up: dashboard_password without the email column. Opened by this AgentCake, it
    gets the column (store.ADDED_COLUMNS), empty: the password stays, and no login opens it until the command sets
    the account again. No released version had the table, so no other database needs it."""

    def test_the_email_column_is_added_and_the_password_kept(self):
        home = tempfile.mkdtemp(prefix="agentcake-candidate-")
        self.addCleanup(shutil.rmtree, home, True)
        patched = mock.patch.dict(os.environ, {"CAKE_HOME": home})
        patched.start(); self.addCleanup(patched.stop)
        old = sqlite3.connect(os.path.join(home, "cake.db"))
        old.execute("CREATE TABLE dashboard_password(id INTEGER PRIMARY KEY CHECK (id = 1), algorithm TEXT NOT NULL, "
                    "n INT NOT NULL, r INT NOT NULL, p INT NOT NULL, salt TEXT NOT NULL, hash TEXT NOT NULL, "
                    "set_ms INT NOT NULL, logins_ended INT NOT NULL DEFAULT 0, failures INT NOT NULL DEFAULT 0)")
        old.execute("INSERT INTO dashboard_password VALUES (1, 'scrypt', 2, 1, 1, 'ab', 'cd', 5, 0, 7)")
        old.commit()
        old.close()
        con = store.db()
        self.addCleanup(con.close)
        record = dashboard_password.current(con)
        self.assertEqual((record.salt, record.failures, record.email), ("ab", 7, None))


if __name__ == "__main__":
    unittest.main()
