"""doctor's dashboard lines without a dashboard listener (doctor_dashboard.py): where doctor prints them (shown), and
the password it reads from cake.db.

    python3 -I -m unittest discover -s tests -p test_doctor_dashboard_scope.py -v      (from the AgentCake folder)

In server mode, and wherever dashboard_listen or dashboard_url is set, doctor prints the dashboard's lines; not on a
computer that names a server, whose server's own doctor checks its dashboard, as it checks the public address. A
cake.db without the password table (one the server has not opened since 0.6.5) has no password. The lines with a
listener, and every form they print, are in tests/test_doctor_dashboard.py.
"""
import os
import sqlite3
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from agentcake import config, paths  # noqa: E402
from cake_home import scratch  # noqa: E402
from dashboard_harness import URL  # noqa: E402

PUBLIC_HOST, PREFIX = "cake.example.com", "/cake"


class WithoutTheListener(unittest.TestCase):
    def setUp(self):
        scratch(self.addCleanup, "agentcake-doctor-dashboard-")

    def test_a_database_without_the_password_table_has_no_password(self):
        """cake.db from before 0.6.5, which the server has not opened since: no password is set."""
        from agentcake import doctor_dashboard

        os.makedirs(os.path.dirname(paths.db_file()), exist_ok=True)
        sqlite3.connect(paths.db_file()).close()
        self.assertIsNone(doctor_dashboard.stored_password())

    def test_a_computer_that_names_a_server_leaves_the_dashboard_to_that_server(self):
        """Its visits, cake.db and dashboard are the server's, and doctor does not ask AgentCake here: the server's
        own doctor checks the dashboard, as it checks the public address."""
        from agentcake import doctor_dashboard

        dashboard = {"dashboard_listen": "127.0.0.1:7879", "dashboard_url": URL}
        for settings, shown in (({}, False), (dashboard, True), ({"dashboard_url": URL}, True),
                                ({"public_listen": "127.0.0.1:8080"}, True),
                                ({"public_listen": "127.0.0.1:8080", **dashboard}, True),
                                ({"public_url": "https://" + PUBLIC_HOST, **dashboard}, False),
                                ({"path_prefix": PREFIX, **dashboard}, False)):
            with self.subTest(settings=settings):
                config.save_cfg({**config.user_settings(), "public_listen": "", "public_url": "", "path_prefix": "",
                                 "dashboard_listen": "", "dashboard_url": "", **settings})
                self.assertIs(doctor_dashboard.shown(config.load_cfg()), shown)


if __name__ == "__main__":
    unittest.main()
