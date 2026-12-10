"""log_match.py's views_without_address: the candidate page views whose uploads carried no visitor address, which
doctor names when no line matched (turn on trust_lb). A page view whose upload has an address but no User-Agent can
match no line either, but its address is there: it is not counted, so doctor does not point at the address.

    python3 -I -m unittest discover -s tests -p test_log_without_address.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
import cake_home  # noqa: E402
from agentcake import (collect_store, config, log_formats, log_match, netfacts, session_split, store,  # noqa: E402
                       upload)
from agentcake.datafiles import sizes  # noqa: E402
from test_log_continued import CHROME, IP, KEY, LB, MINUTE, T0  # noqa: E402

TAB, PV = "e" * 32, "9" * 32


class WithoutAddress(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0, public_listen="127.0.0.1:9", trust_lb=True)
        self.c = config.load_cfg()
        self.con = store.db()
        self.addCleanup(self.con.close)

    def send(self, headers, address):
        """The first cake.js upload of a page view at T0, with these request headers, from this address (None: none
        came with it)."""
        facts = netfacts.request_facts(dict(headers), "site", True, netfacts.look_up(address) if address else None)
        body = {"v": 1, "k": KEY, "s": TAB, "pv": PV, "seq": 0, "t": T0, "u": "https://shop.example/docs", "ua": CHROME,
                "r": [{"t": T0, "ty": "pointermove", "cx": 1, "cy": 1, "tr": 1}], "x": [{"t": T0, "ty": "page"}]}
        batch = session_split.route(self.con, upload.read_batch(body, sizes()["max_chars"],
                                                                self.c["max_events_per_post"]))
        visit = collect_store.Visit(origin="site", sec_fetch="{}", net=None, address=address, public=True, facts=facts)
        collect_store.record(self.con, batch, visit, T0, self.c)
        self.con.commit()

    def counted(self):
        """views_without_address of one imported line of another path, a second before the upload."""
        log_format = log_formats.named("combined")
        line = {"t": T0 - 1000, "ip": IP, "m": "GET", "u": "/elsewhere", "s": 200, "h": "shop.example", "sc": "https",
                "hd": {"user-agent": CHROME}}
        fields = {"missing": log_format.missing(), "empty": [], "logged": log_format.headers_sent()}
        envelope = {"v": 1, "run": "without", "format": log_format.name, "fields": fields, "records": [line]}
        return log_match.record(self.con, envelope, T0 + MINUTE, self.c)["views_without_address"]

    def test_an_upload_without_an_address_is_counted(self):
        self.send([("Host", "shop.example"), ("User-Agent", CHROME)], None)
        self.assertEqual(self.counted(), 1)

    def test_an_upload_with_an_address_and_no_user_agent_is_not(self):
        self.send([("Host", "shop.example"), (LB["ip"], IP)], IP)
        self.assertEqual(self.counted(), 0)


if __name__ == "__main__":
    unittest.main()
