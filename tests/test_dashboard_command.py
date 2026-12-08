"""`agentcake dashboard password` (dashboard_command.py): sets the password of the dashboard at a web address.

    python3 -I -m unittest discover -s tests -p test_dashboard_command.py -v      (from the AgentCake folder)

It asks for the password twice without showing it, in a terminal only: it takes no argument and reads no
environment variable, so the password stays out of the shell's history and the list of processes, and a pipe is
refused. A new password follows dashboard_password.problem (15 characters, not a word of the context), and the two
entries are compared as the login compares a password, after NFKC. It is refused until dashboard_listen and
dashboard_url are both set as config set saves them, and says so when this Python has no hashlib.scrypt. Setting it
ends every login (it counts those still open), starts the wrong passwords counted again from 0 and opens logging in
again; it takes effect at once, AgentCake running or not. Nothing it prints holds the password.
"""
import contextlib
import getpass
import io
import os
import subprocess
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_home import scratch  # noqa: E402
from cake_server import AGENTCAKE  # noqa: E402
from agentcake import cli, config, dashboard_logins, dashboard_password, datafiles, store  # noqa: E402
from agentcake.wording import text  # noqa: E402

URL = "https://agentcake.example.com"
GOOD = "violet tractor midnight harbour"
OTHER = "orange bicycle sunrise meadow"
CHEAP = {"n": 2, "r": 1, "p": 1}


class Command(unittest.TestCase):
    def setUp(self):
        self.home = scratch(self.addCleanup, "agentcake-dashboard-command-")
        cheap = mock.patch.dict(datafiles.load("data/login.json")["scrypt"], CHEAP)
        cheap.start()
        self.addCleanup(cheap.stop)
        config.save_user(dashboard_listen="127.0.0.1:7879", dashboard_url=URL, site_domain="shop.example.com")

    def run_command(self, typed, args=("password",)):
        """(exit status, what it printed, how many times it asked), the person typing each of typed in turn."""
        out = io.StringIO()
        with mock.patch("getpass.getpass", side_effect=list(typed)) as asked, contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            status = cli.main(["dashboard", *args])
        return status, out.getvalue(), asked.call_count

    def current(self):
        con = store.db()
        try:
            return dashboard_password.current(con)
        finally:
            con.close()


class SettingIt(Command):
    def test_the_password_typed_twice_is_set(self):
        status, _, asked = self.run_command([GOOD, GOOD])
        self.assertEqual((status, asked), (0, 2))
        self.assertTrue(dashboard_password.matches(GOOD, self.current()))

    def test_it_ends_every_login_and_opens_logging_in_again(self):
        """Logins ended: those that were live, not those that had ended already (14 days old), which go too."""
        con = store.db()
        self.addCleanup(con.close)
        dashboard_password.replace(con, dashboard_password.made(OTHER, 1))
        dashboard_logins.start(con, int(time.time() * 1000))
        dashboard_logins.start(con, 1)  # ended long ago (start deletes those ended at its own time only)
        for _ in range(datafiles.load("data/login.json")["total_tries"]):
            dashboard_logins.failed(con)
        con.commit()
        self.assertTrue(dashboard_logins.closed(dashboard_password.current(con)))
        status, said, _ = self.run_command([GOOD, GOOD])
        self.assertEqual(status, 0)
        self.assertEqual(con.execute("SELECT COUNT(*) FROM dashboard_logins").fetchone()[0], 0)
        self.assertFalse(dashboard_logins.closed(dashboard_password.current(con)))
        self.assertEqual(said.strip().splitlines(),
                         [text("dashboard_password_done", url=URL, count=1), text("dashboard_password_restart")])

    def test_two_entries_that_differ_only_in_unicode_form_are_one_password(self):
        """The login compares the password after NFKC: an e with its accent typed once as one character and once as
        two (pasted) is the same password here too."""
        typed, pasted = "violet tractor caf\u00e9 harbour", "violet tractor cafe\u0301 harbour"
        status, _, asked = self.run_command([typed, pasted])
        self.assertEqual((status, asked), (0, 2))
        self.assertTrue(dashboard_password.matches(pasted, self.current()))

    def test_what_it_prints_never_holds_the_password(self):
        for typed in ([GOOD, GOOD], [GOOD, OTHER], ["shop.example.com rules all", "never asked for at all"]):
            with self.subTest(typed=typed):
                said = self.run_command(typed)[1]
                for password in typed:
                    self.assertNotIn(password, said)


class Refusals(Command):
    def test_two_different_entries_set_nothing(self):
        status, said, _ = self.run_command([GOOD, OTHER])
        self.assertEqual(status, 1)
        self.assertIsNone(self.current())
        self.assertTrue(said.strip())

    def test_a_password_the_rules_refuse_is_refused_before_it_is_asked_again(self):
        for weak in ("too short", "agentcake for everyone", "a" * 20):
            with self.subTest(weak=weak):
                status, said, asked = self.run_command([weak, weak])
                self.assertEqual((status, asked), (1, 1))
                self.assertEqual(said.strip().splitlines()[0], dashboard_password.problem(weak, config.load_cfg()))
        self.assertIsNone(self.current())

    def test_without_both_settings_it_asks_nothing_and_gives_the_command_of_each_one_not_set(self):
        """A password opens the dashboard only where the listener opens it: dashboard_listen and dashboard_url both.
        The refusal names both, and gives the `config set` command of each one not set, and only of those: a setting
        already set, such as dashboard_listen on [::1] where Caddy reaches it, is not to be changed."""
        listen_command, url_command = text("dashboard_set_listen"), text("dashboard_set_url")
        for listen, url, given in (("[::1]:7880", "", [url_command]), ("", URL, [listen_command]),
                                   ("", "", [listen_command, url_command])):
            with self.subTest(listen=listen, url=url):
                config.save_user(dashboard_listen=listen, dashboard_url=url)
                status, said, asked = self.run_command([GOOD, GOOD])
                self.assertEqual((status, asked), (1, 0))
                self.assertIn("dashboard_listen", said)
                self.assertIn("dashboard_url", said)
                for command in (listen_command, url_command):
                    (self.assertIn if command in given else self.assertNotIn)(command, said)
        self.assertIsNone(self.current())

    def test_a_setting_written_into_config_json_by_hand_that_config_set_refuses_asks_nothing(self):
        """The setting is read as written, and refused by config set's rule, which the refusal names with the value."""
        config.save_cfg(dict(config.user_settings(), dashboard_listen="0.0.0.0:7879"))
        key, rule = config.refused(config.load_cfg(), config.DASHBOARD_SETTINGS)
        status, said, asked = self.run_command([GOOD, GOOD])
        self.assertEqual((key, status, asked), ("dashboard_listen", 1, 0))
        self.assertIn(text("dashboard_invalid", key=key, value="0.0.0.0:7879", rule=rule), said)
        self.assertIsNone(self.current())

    def test_a_setting_of_another_type_written_by_hand_asks_nothing(self):
        config.save_cfg(dict(config.user_settings(), dashboard_url=443))
        status, said, asked = self.run_command([GOOD, GOOD])
        self.assertEqual((status, asked), (1, 0))
        self.assertIn("dashboard_url: 443", said)
        self.assertIsNone(self.current())

    def test_without_scrypt_it_says_what_this_python_lacks(self):
        with mock.patch.object(dashboard_password, "available", return_value=False):
            status, said, asked = self.run_command([GOOD, GOOD])
        self.assertEqual((status, asked), (1, 0))
        self.assertIn("OpenSSL", said)

    def test_without_a_terminal_the_real_getpass_reads_nothing_from_the_input(self):
        """getpass as it is, where it cannot turn echo off (its fallback, as without a terminal): the command refuses
        before anything is read, so what was piped in stays unread and is never shown."""
        piped = io.StringIO(GOOD + "\n" + GOOD + "\n")
        out = io.StringIO()
        with mock.patch("getpass.getpass", getpass.fallback_getpass), mock.patch("sys.stdin", piped), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = cli.main(["dashboard", "password"])
        self.assertEqual(status, 1)
        self.assertIn(text("dashboard_password_no_terminal"), out.getvalue())
        self.assertEqual(piped.read(), GOOD + "\n" + GOOD + "\n")
        self.assertIsNone(self.current())

    def test_without_a_terminal_it_reads_nothing(self):
        status, said, _ = self.run_command([getpass.GetPassWarning("Can not control echo on the terminal.")])
        self.assertEqual(status, 1)
        self.assertIn("terminal", said)
        self.assertIsNone(self.current())

    def test_stopped_while_typing_sets_nothing(self):
        for stop in (KeyboardInterrupt(), EOFError()):
            with self.subTest(stop=type(stop).__name__):
                self.assertEqual(self.run_command([GOOD, stop])[0], 1)
        self.assertIsNone(self.current())

    def test_it_takes_no_other_word(self):
        for args in ((), ("password", GOOD), ("passwd",), ("password", "--stdin")):
            with self.subTest(args=args):
                status, _, asked = self.run_command([GOOD, GOOD], args)
                self.assertEqual((status, asked), (cli.EXIT_USAGE, 0))

    @unittest.skipIf(os.name == "nt", "a session without a terminal is made with setsid, which Windows lacks")
    def test_a_password_piped_in_is_refused(self):
        env = dict(os.environ, CAKE_HOME=self.home)
        done = subprocess.run(AGENTCAKE + ["dashboard", "password"], input=f"{GOOD}\n{GOOD}\n", env=env,
                              capture_output=True, text=True, encoding="utf-8", start_new_session=True, timeout=60)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn(text("dashboard_password_no_terminal"), done.stderr)
        self.assertNotIn(GOOD, done.stdout + done.stderr)
        self.assertIsNone(self.current())


class Help(unittest.TestCase):
    def setUp(self):
        scratch(self.addCleanup, "agentcake-dashboard-help-")

    def test_the_help_lists_it(self):
        self.assertIn("dashboard password", cli.help_text())

    def test_its_own_help_is_its_usage(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["dashboard", "--help"]), 0)
        self.assertIn("dashboard password", out.getvalue())


if __name__ == "__main__":
    unittest.main()
