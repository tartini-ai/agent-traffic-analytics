"""The two settings of the dashboard at a web address (option A, SERVER.md): dashboard_listen and dashboard_url.

    python3 -I -m unittest discover -s tests -p test_dashboard_settings.py -v      (from the AgentCake folder)

dashboard_listen is where the dashboard listener binds: 127.0.0.1 or [::1] and a port, never another address, since
only Caddy on the same server connects to it (0.0.0.0 would put a login page without HTTPS on the internet).
dashboard_url is the address browsers open: https:// and a host name, nothing else, the way public_url names the
subdomain that collects. Both empty is option B, the default: the dashboard opens on this computer's local page only,
as before. Neither can be changed on the settings page, as no other server setting can.
"""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from api_client import Client  # noqa: E402
from cake_home import scratch  # noqa: E402
from agentcake import config  # noqa: E402  (api_client puts the repository first)

AGENTCAKE = [sys.executable, "-I", os.path.join(os.path.dirname(HERE), "agentcake", "__main__.py")]
SETTINGS = ("dashboard_listen", "dashboard_url")


def setUpModule():
    scratch(unittest.addModuleCleanup)


class Defaults(unittest.TestCase):
    def test_both_are_empty_by_default_which_is_option_b(self):
        for key in SETTINGS:
            self.assertEqual(config.DEFAULTS[key], "", key)

    def test_an_empty_value_clears_either(self):
        for key in SETTINGS:
            for value in ("", " "):  # Windows' PowerShell empties a setting with ' ' (config set strips it)
                self.assertEqual(config.coerce(key, value), "", (key, value))


class ListenAddress(unittest.TestCase):
    def test_loopback_and_a_port_are_accepted(self):
        for value in ("127.0.0.1:7879", "[::1]:7879", "127.0.0.1:1", "127.0.0.1:65535"):
            self.assertEqual(config.coerce("dashboard_listen", value), value)

    def test_any_other_address_is_refused(self):
        for value in ("0.0.0.0:7879", "[::]:7879", "192.0.2.10:7879", "127.0.0.2:7879", "localhost:7879",
                      "[::ffff:127.0.0.1]:7879", ":7879", "7879", "0:7879", "[::0]:7879", "[::ffff:0.0.0.0]:7879",
                      "[::ffff:192.0.2.10]:7879", "127.1:7879", "2130706433:7879"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                config.coerce("dashboard_listen", value)

    def test_a_port_out_of_range_or_missing_is_refused(self):
        for value in ("127.0.0.1", "127.0.0.1:", "127.0.0.1:0", "127.0.0.1:65536", "127.0.0.1:07879", "[::1]"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                config.coerce("dashboard_listen", value)

    def test_the_refusal_says_what_it_takes(self):
        with self.assertRaises(ValueError) as refused:
            config.coerce("dashboard_listen", "0.0.0.0:7879")
        self.assertIn("127.0.0.1", str(refused.exception))
        self.assertIn("[::1]", str(refused.exception))


class Address(unittest.TestCase):
    def test_https_and_a_host_name_are_accepted(self):
        for value in ("https://agentcake.example.com", "https://agentcake.203-0-113-10.sslip.io",
                      "https://dash-board.example.co.uk"):
            self.assertEqual(config.coerce("dashboard_url", value), value)

    def test_it_is_kept_in_lower_case_without_spaces(self):
        """Browsers write a host name in lower case in Origin and Host, which the listener compares with it."""
        self.assertEqual(config.coerce("dashboard_url", " HTTPS://AgentCake.Example.com "),
                         "https://agentcake.example.com")

    def test_anything_but_https_and_a_host_name_is_refused(self):
        for value in ("http://agentcake.example.com", "agentcake.example.com", "ftp://agentcake.example.com",
                      "https://agentcake.example.com/", "https://agentcake.example.com/dashboard",
                      "https://agentcake.example.com:8443", "https://agentcake.example.com?x=1",
                      "https://agentcake.example.com#login", "https://user@agentcake.example.com",
                      "https://203.0.113.10", "https://[2001:db8::1]", "https://localhost",
                      "https://-agentcake.example.com", "https://agentcake.example.com.", "https://agentcake..com",
                      "https://agent cake.example.com"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                config.coerce("dashboard_url", value)

    def test_the_refusal_says_what_it_takes(self):
        with self.assertRaises(ValueError) as refused:
            config.coerce("dashboard_url", "http://agentcake.example.com")
        self.assertIn("https://", str(refused.exception))


class WrittenByHand(unittest.TestCase):
    """config.json edited by hand skips config set's checks: config.refused holds both settings to them and says what
    to write, for the dashboard listener at AgentCake's start, doctor and `agentcake dashboard password`."""
    GOOD = {"dashboard_listen": "127.0.0.1:7879", "dashboard_url": "https://agentcake.example.com"}

    def refused(self, **written):
        return config.refused({**self.GOOD, **written}, SETTINGS)

    @staticmethod
    def rule(key):
        """What config set says to a value it refuses."""
        try:
            config.coerce(key, "not one")
        except ValueError as said:
            return str(said)
        raise AssertionError(f"config set took {key} = 'not one'")

    def test_values_as_config_set_saves_them_pass(self):
        self.assertIsNone(self.refused())

    def test_a_value_config_set_refuses_gets_what_config_set_says(self):
        self.assertEqual(self.refused(dashboard_listen="0.0.0.0:7879"), ("dashboard_listen", self.rule("dashboard_listen")))

    def test_a_value_of_another_type_is_refused_with_the_rule(self):
        """JSON holds numbers, true and lists too: config set saves text only, so any of them is refused."""
        for key, value in (("dashboard_url", 443), ("dashboard_url", True), ("dashboard_listen", 7879),
                           ("dashboard_listen", ["127.0.0.1:7879"])):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.refused(**{key: value}), (key, self.rule(key)))

    def test_a_value_config_set_saves_in_another_form_is_refused_with_that_form(self):
        """A value config set takes but writes otherwise (lower case, no spaces around it) is refused, and the words
        give the form it saves: the rule would not say what is wrong with a value that meets it."""
        for key, written, saved in (("dashboard_url", "https://Stats.Example.net", "https://stats.example.net"),
                                    ("dashboard_listen", "[::1]:7880 ", "[::1]:7880")):
            with self.subTest(key=key, written=written):
                refused_key, words = self.refused(**{key: written})
                self.assertEqual(refused_key, key)
                self.assertIn(saved, words)

    def test_the_listener_stays_closed_says_why_and_agentcake_goes_on(self):
        """dashboard_server.listener at AgentCake's start: it opens nothing, returns, and names the value."""
        from agentcake import dashboard_server

        for key, value in (("dashboard_url", 443), ("dashboard_listen", "0.0.0.0:7879")):
            with self.subTest(key=key, value=value):
                said = io.StringIO()
                with contextlib.redirect_stderr(said):
                    self.assertIsNone(dashboard_server.listener({**config.load_cfg(), **self.GOOD, key: value}))
                self.assertIn(f"{key}: {value}", said.getvalue())


class Commands(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-dashboard-settings-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.env = dict(os.environ, CAKE_HOME=self.home)

    def config(self, *words):
        return subprocess.run(AGENTCAKE + ["config", *words], env=self.env, capture_output=True, text=True,
                              encoding="utf-8")

    def test_config_set_takes_both_and_refuses_an_open_address(self):
        self.assertEqual(self.config("set", "dashboard_listen", "127.0.0.1:7879").returncode, 0)
        self.assertEqual(self.config("set", "dashboard_url", "https://agentcake.example.com").returncode, 0)
        refused = self.config("set", "dashboard_listen", "0.0.0.0:7879")
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("127.0.0.1", refused.stdout)
        self.assertEqual(self.config("get", "dashboard_listen").stdout.strip(), '"127.0.0.1:7879"')


class SettingsPage(unittest.TestCase):
    """The settings page changes what it lists; the server's own settings stay the server's (SERVER.md)."""

    def setUp(self):
        home = tempfile.mkdtemp(prefix="agentcake-dashboard-settings-page-")
        self.addCleanup(shutil.rmtree, home, True)
        patched = mock.patch.dict(os.environ, {"CAKE_HOME": home})
        patched.start(); self.addCleanup(patched.stop)

    def test_neither_can_be_changed_there(self):
        for key, value in (("dashboard_listen", "0.0.0.0:7879"), ("dashboard_url", "https://evil.example.net")):
            answer = Client().post("/api/settings", {key: value})
            self.assertEqual(answer.status, 400, (key, answer.body))
            self.assertEqual(config.load_cfg()[key], "", key)


if __name__ == "__main__":
    unittest.main()
