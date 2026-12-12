"""env_signals.from_cake on reports and uploads far longer than cake.js sends: the names a global-variable scan found,
a page view's watched DOM lookups and the upload requests' headers are each read in bounded time on long input
(tests/long_input.py), and what each gives on a report cake.js sends is unchanged.

    python3 -I -m unittest discover -s tests -p test_env_signals_long_input.py
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402,F401  (a scratch CAKE_HOME)
import long_input  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from agentcake.detect import env_signals  # noqa: E402

ITEMS = 1 << 16  # names in one scan, DOM lookups in one record, upload requests in one session: far more than cake.js's
HITS_MAX = load("data/cakejs.json")["script"]["env"]["hook"]["hits_max"]  # the DOM lookups cake.js keeps of a page
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
      "Safari/537.36")


def batch(*records):
    return {"v": 1, "k": "site", "s": "visit-1", "pv": "pv1", "seq": 0, "t": 1000, "u": "https://shop.example.com/",
            "ua": UA, "wd": False, "why": "timer", "e": [], "r": [], "x": list(records)}


def watched(count):
    """A page view's records with count DOM lookups, each of another method, each with Puppeteer's frame."""
    hits = [{"fn": f"querySelector{index}", "arg": "#buy", "t": index, "pptr": True, "utilityScript": False,
             "puppeteerEval": False, "stack": "    at pptr:evaluate;x:1:2"} for index in range(count)]
    return [batch({"t": 10, "ty": "auto", "globalsAtLoad": {}},
                  {"t": 20, "ty": "globals", "globalsAtEnd": {}, "lookups": {"total": count}, "hookHits": hits})]


class LongReportTest(unittest.TestCase):
    def test_scanned_names_are_read_in_bounded_time_on_long_input(self):
        names = [f"name{index}" for index in range(ITEMS)]
        scans = batch({"t": 10, "ty": "auto", "globalsAtLoad": {"framework": names + names[:3]}},
                      {"t": 20, "ty": "globals", "globalsAtEnd": {"framework": [7, *reversed(names), "last"]}})
        signals, took = long_input.seconds(env_signals.from_cake, [scans])
        self.assertEqual(signals["pages"][0]["auto"]["globals"]["framework"], names + ["last"])  # each once, in order
        self.assertLess(took, long_input.LONG_INPUT_S)

    def test_a_page_view_keeps_as_many_dom_lookups_as_cake_js_sends(self):
        kept = env_signals.from_cake(watched(HITS_MAX + 1))["pages"][0]["auto"]["hookHits"]
        self.assertEqual([hit["fn"] for hit in kept], [f"querySelector{index}" for index in range(HITS_MAX)])
        self.assertTrue(all(hit["pptr"] and hit["pptrFrame"] for hit in kept))
        same = env_signals.from_cake(watched(HITS_MAX))["pages"][0]["auto"]["hookHits"]
        self.assertEqual(same, kept)

    def test_dom_lookups_are_read_in_bounded_time_on_long_input(self):
        signals, took = long_input.seconds(env_signals.from_cake, watched(ITEMS))
        self.assertEqual(len(signals["pages"][0]["auto"]["hookHits"]), HITS_MAX)
        self.assertLess(took, long_input.LONG_INPUT_S)

    def test_upload_requests_are_counted_in_bounded_time_on_long_input(self):
        agents = [f"{UA} {index}" for index in range(ITEMS // 2)]
        requests = [{"method": "POST", "path": "/collect", "headers": [["User-Agent", agents[index % len(agents)]]]}
                    for index in range(ITEMS)]
        signals, took = long_input.seconds(env_signals.from_cake, [batch()], requests)
        self.assertEqual(signals["collect"]["headers"]["user-agent"], {"present": ITEMS, "values": agents})
        self.assertLess(took, long_input.LONG_INPUT_S)


if __name__ == "__main__":
    unittest.main()
