"""One page request opens one page view, also when an import holds the same log line twice, and a long path matches
its own page view (agentcake/log_match.py).

    python3 -I -m unittest discover -s tests -p test_log_match_copies.py -v      (from the AgentCake folder)

Behind one address, with one User-Agent, two visits open the same path. The import holds one signed page request
twice (a log written twice, or two copies of one file): the first copy matches a page view, the second is a duplicate,
not a page request of the other visit (it would give that visit the signature it never sent). A path longer than
the 200 characters the fact keeps is matched whole, so its line finds its own page view, not the nearest in time.
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
import cake_home  # noqa: E402
from agentcake import collect_store, config, log_formats, log_match, netfacts, store, upload  # noqa: E402
from agentcake.datafiles import sizes  # noqa: E402

KEY = "ck_logmatchcopies"
T0 = 1794500000000
IP = "203.0.113.9"  # RFC 5737 documentation address
CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
          "Safari/537.36")
LB = netfacts.lb_headers()


class Copies(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0)
        self.c = config.load_cfg()
        self.con = store.db()
        self.addCleanup(self.con.close)

    def page_view(self, sid, at_ms, path="/docs"):
        pairs = [("Host", "shop.example"), ("User-Agent", CHROME), (LB["ip"], IP)]
        facts = netfacts.request_facts(dict(pairs), "site", True, netfacts.look_up(IP))
        batch = upload.read_batch({"v": 1, "k": KEY, "s": sid, "pv": sid[::-1], "seq": 0, "t": at_ms,
                                   "u": "https://shop.example" + path, "ua": CHROME, "x": [{"t": at_ms, "ty": "page"}]},
                                  sizes()["max_chars"], self.c["max_events_per_post"])
        visit = collect_store.Visit(origin="site", sec_fetch="{}", net=None, address=IP, public=True, facts=facts)
        collect_store.record(self.con, batch, visit, at_ms, self.c)
        self.con.commit()

    def test_a_line_twice_in_one_import_opens_one_page_view(self):
        self.page_view("a" * 32, T0 + 500)
        self.page_view("b" * 32, T0 + 900)
        line = {"t": T0, "ip": IP, "m": "GET", "u": "/docs", "s": 200, "h": "shop.example", "sc": "https",
                "hd": {"user-agent": CHROME}}
        envelope = {"v": 1, "run": "copies", "format": log_formats.named("combined").name,
                    "fields": {"missing": [], "empty": []}, "records": [line, dict(line)]}
        counts = log_match.record(self.con, envelope, T0 + 60_000, self.c)
        self.assertEqual((counts["matched"], counts["duplicates"]), (1, 1))


    def test_a_long_path_matches_its_own_page_view(self):
        first, second = "/" + "a" * 219, "/" + "a" * 210 + "b" * 9
        self.page_view("a" * 32, T0 + 900, first)
        self.page_view("b" * 32, T0 + 500, second)
        line = {"t": T0, "ip": IP, "m": "GET", "u": first, "s": 200, "h": "shop.example", "sc": "https",
                "hd": {"user-agent": CHROME}}
        envelope = {"v": 1, "run": "long", "format": log_formats.named("combined").name,
                    "fields": {"missing": [], "empty": []}, "records": [line]}
        log_match.record(self.con, envelope, T0 + 60_000, self.c)
        found = self.con.execute("SELECT session_id FROM requests WHERE json_extract(facts, '$.source') = ?",
                                 (log_match.SOURCE,)).fetchall()
        self.assertEqual(found, [("a" * 32,)])


if __name__ == "__main__":
    unittest.main()
