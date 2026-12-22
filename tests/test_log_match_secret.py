"""The web server's log has the address of a page request as the browser sent it, and an upload has it with the secrets
in its query string masked (agentcake/upload.py): the two are matched all the same, as the path alone is compared, and
the path stays whole (agentcake/log_match.py).

    python3 -I -m unittest discover -s tests -p test_log_match_secret.py -v      (from the AgentCake folder)

The middleware's token of such a page: test_edge_token.py. The addresses stored before: test_url_cleanup.py.
"""
import json
import os
import random
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
import cake_home  # noqa: E402
from agentcake import config, log_match, store  # noqa: E402
from log_samples import FORMATS, LANGUAGES, SITE_HOST, USER_AGENTS  # noqa: E402
from test_log_match import IMPORT_AT, T0, PageView, Visitor, envelopes, log_rows, page_lines, store_visits  # noqa: E402

SECRET = "4F2a9-secret"
CART, RESET = f"/cart;jsessionid={SECRET}", f"/reset;jsessionid={SECRET}"  # as Java servers write the addresses
# Two tabs opened a second apart. The first one's upload comes last: by the time alone, each line is the other tab's.
OPENED = ((f"{CART}?sid={SECRET}", 0, 9_000), (f"{RESET}?token={SECRET}&utm_source=news", 1_000, 2_000))


class ASecretInThePagesAddress(unittest.TestCase):
    def test_each_line_is_kept_with_the_page_view_it_opened_in_every_format(self):
        for sample in FORMATS:
            with self.subTest(format=sample):
                cake_home.scratch(self.addCleanup)
                con, c = store.db(), config.load_cfg()
                self.addCleanup(con.close)
                person, lines = Visitor("192.0.2.44", USER_AGENTS[0], LANGUAGES[0]), []
                for number, (address, opened, first) in enumerate(OPENED):
                    view = PageView(f"s{number}", f"p{number}", address, T0 + opened, [T0 + first])
                    person.sessions.append([view])
                    lines += page_lines(random.Random(1), person, view)
                store_visits(con, [person], c)
                counts = [log_match.record(con, envelope, IMPORT_AT, c) for envelope in envelopes(sample, lines)]
                self.assertEqual(len(OPENED), sum(count["matched"] for count in counts))
                self.assertEqual({("s0", "p0", CART), ("s1", "p1", RESET)},
                                 {(session, view, facts["path"]) for session, _, view, facts in log_rows(con)})
                stars = "*" * len(SECRET)
                self.assertEqual([(f"https://{SITE_HOST}{CART}?sid={stars}",),
                                  (f"https://{SITE_HOST}{RESET}?token={stars}&utm_source=news",)],
                                 con.execute("SELECT url FROM batches ORDER BY session_id").fetchall())
                kept = json.dumps(con.execute("SELECT facts FROM requests").fetchall())
                self.assertNotIn("token=", kept)


if __name__ == "__main__":
    unittest.main()
