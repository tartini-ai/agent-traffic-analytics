"""The lines of `agentcake doctor` on the dashboard (agentcake/doctor_dashboard.py) that no test of
test_doctor_dashboard.py prints, with the longest values they take: each within 5 sentences and 54 words, as every
line doctor prints. Split from test_doctor_dashboard.py.

    python3 -I -m unittest discover -s tests -p test_doctor_dashboard_forms.py -v      (from the AgentCake folder)
"""
import errno
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from agentcake import doctor_public, wording  # noqa: E402
from agentcake.doctor_lines import SKIP, VERDICT_WORDS  # noqa: E402
from agentcake.doctor_net import Exchange  # noqa: E402
from dashboard_harness import URL  # noqa: E402

SITE_HOST = "www.example.com"
MAX_SENTENCES, MAX_WORDS = 5, 54  # every line doctor prints (tests/test_doctor_line_length.py)


class OtherForms(unittest.TestCase):
    def test_the_forms_no_test_above_prints_are_within_5_sentences_and_54_words_too(self):
        """The public address's FAIL on the same-site path and its two SKIPs, and the login line of a request that got
        no answer, with the longest values they take: a path_prefix of many parts, an error cut at error_words."""
        from agentcake import doctor_dashboard

        long_prefix = "/" + "/".join(["shop"] * 12)
        unanswered = Exchange(None, OSError(errno.EHOSTUNREACH, " ".join(["unreachable"] * 20)), None)
        lines = [(wording.text("doctor_dashboard_public"), False, wording.text(
                     "doctor_dashboard_public_bad", url=f"https://{SITE_HOST}{long_prefix}/api/overview", status=502,
                     fix=wording.text("doctor_dashboard_public_path", prefix=long_prefix))),
                 (wording.text("doctor_dashboard_public"), SKIP, doctor_public.no_site_domain()),
                 (wording.text("doctor_dashboard_public"), SKIP, wording.text(
                     "doctor_public_not_checked", why=wording.text("doctor_public_why_https"))),
                 doctor_dashboard.login_check({"dashboard_listen": "[::1]:65535"}, URL + doctor_dashboard.API,
                                              unanswered, None)]
        self.assertIn("unreachable", lines[-1][2])
        for check, verdict, info in lines:
            printed = wording.text("doctor_line", verdict=wording.text(VERDICT_WORDS[verdict]), check=check, info=info)
            self.assertLessEqual(len(re.findall(r"\.(?:\s|$)", printed)), MAX_SENTENCES, printed)
            self.assertLessEqual(len(printed.split()), MAX_WORDS, printed)


if __name__ == "__main__":
    unittest.main()
