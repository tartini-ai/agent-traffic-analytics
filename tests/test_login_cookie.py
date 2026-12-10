"""The dashboard's cookie when another subdomain of the site sets one of the same name (api/login.py, dashboard_logins.py).

    python3 -I -m unittest discover -s tests -p test_login_cookie.py -v      (from the AgentCake folder)

The cookie is __Host-agentcake_session: Secure, Path=/, no Domain, so a browser keeps it for this host name only. An
older browser still takes a nameless cookie that another subdomain sets on the whole domain
("=__Host-agentcake_session=junk") and sends its value first when its path is longer. Every value is read: a planted
one neither logs in nor pushes the real login out, and Log out ends the real one all the same.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dashboard_harness import COOKIE, Running  # noqa: E402


class SiblingCookie(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def both(self, real, planted="junk"):
        return {"Cookie": f"{COOKIE}={planted}; {COOKIE}={real}"}

    def test_a_planted_value_alone_is_no_login(self):
        self.assertEqual(self.running.get("/api/overview", {"Cookie": f"{COOKIE}=junk"}).status, 401)
        self.assertFalse(self.running.get("/api/login", self.both("more junk")).body["logged_in"])

    def test_a_planted_value_before_the_real_login_leaves_it_logged_in(self):
        real = self.running.log_in()
        self.assertTrue(self.running.get("/api/login", self.both(real)).body["logged_in"])
        self.assertEqual(self.running.get("/api/overview", self.both(real)).status, 200)

    def test_log_out_ends_the_real_login_behind_a_planted_value(self):
        real = self.running.log_in()
        self.assertEqual(self.running.post("/api/logout", {}, self.both(real)).status, 200)
        self.assertEqual(self.running.get("/api/overview", self.running.cookie(real)).status, 401)


if __name__ == "__main__":
    unittest.main()
