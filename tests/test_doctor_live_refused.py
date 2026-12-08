"""`agentcake doctor --url` on a page this computer cannot reach: agentcake/doctor_live.py's why_not_opened.

    python3 -I -m unittest discover -s tests -p test_doctor_live_refused.py -v      (from the AgentCake folder)

connect(2) gives EPERM or EACCES where a connection is refused here: by an AI tool's sandbox, a local firewall rule or
an SELinux policy (and a firewall on the way can refuse it too). It gives ENETUNREACH where there is no route to the
network: this computer's network or VPN, or a sandbox without network access. The page's line tells no route apart
from a refusal, and says the error in its own words; tests/test_doctor_windows.py has the numbers Windows gives.
"""
import errno
import os
import sys
import unittest
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_doctor_live import PageChecks  # noqa: E402  (its website)
from agentcake import wording  # noqa: E402


class Refused(PageChecks):
    def test_no_route_to_the_site_is_told_apart_and_each_line_says_the_errors_words(self):
        """ENETUNREACH to the website is no route from this computer (its network or VPN, or an AI tool's sandbox
        without network access); EPERM and EACCES can be a firewall or security software as well as a sandbox. Each
        line says the error in its own words."""
        for number, entry in ((errno.ENETUNREACH, "doctor_live_no_route"), (errno.EPERM, "doctor_live_blocked"),
                              (errno.EACCES, "doctor_live_blocked")):
            refused = urllib.error.URLError(OSError(number, os.strerror(number)))
            with self.subTest(errno.errorcode[number]), mock.patch("urllib.request.urlopen", side_effect=refused):
                ok, info = self.line(self.checks("http://localhost:3000/"), "doctor_live_script")
            self.assertIs(ok, False)
            self.assertIn(wording.text(entry, error=os.strerror(number)), info)
        self.assertIn("firewall", wording.text("doctor_live_blocked", error=os.strerror(errno.EPERM)))


if __name__ == "__main__":
    unittest.main()
