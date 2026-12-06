"""A page view that a new session continues, after 30 minutes without activity (agentcake/visit_batches.py,
session_split.py), judged through collect and judging.rejudge.

    python3 -I -m unittest discover -s tests -p test_judging_continued.py -v      (from the AgentCake folder)

The new session takes the page view's records that describe the browser it runs in from the earlier one (the page
record, the environment and the checks, made once when the page opened), never what an agent product showed at a moment
of the earlier session: Claude in Chrome's indicator lit while it acted there does not make a person's clicks half an
hour later a Human + agent session. The indicator's watch still counts as running on the page, so an agent that acts in
the new session with its indicator lit is named by it there. botscent's reasons are told apart the same way: those that
describe the browser and its machine come along (env_rules.json botscent.machine_reasons), so Muse's cloud browser
holding its place on a page is still Muse's half an hour later; those of a moment of the earlier session stay there.
"""
import http.client
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))
from test_judging_cloud_brands import MUSE_BRANDS, MUSE_GPU, MUSE_RULE, MUSE_UA, PASSWORD_MANAGER  # noqa: E402
from agentcake import collect, config, judging, store, visit_batches  # noqa: E402
from agentcake.responses import Request  # noqa: E402

KEY = "ck_continued"
T0 = 1_794_500_000_000
S, MINUTE = 1000, 60_000
TAB, PV = "1" * 32, "2" * 32
CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
          "Safari/537.36")
INDICATOR = "claude-chrome.working"  # agent_markers.json: Claude in Chrome's "working" indicator
AGENT_CLASSES = ("agent", "mixed")
# Muse's cloud browser as cake.js records it (test_judging_cloud_brands.py: a browser's values, no visitor's data)
MUSE_ENV = {"userAgent": MUSE_UA, "platform": "Linux x86_64", "vendor": "Google Inc.", "languages": ["en-US", "en"],
            "screen": {"w": 1920, "h": 1080}, "webgl": {"vendor": "Google Inc. (Google)", "renderer": MUSE_GPU},
            "hasFocus": True, "visibilityState": "visible",
            "uaData": {"brands": [{"brand": brand, "version": version} for brand, version in MUSE_BRANDS],
                       "platform": "Linux", "mobile": False}}


def clicks(n, start_ms, wobble):
    """n clicks 1.5 s apart, each after a path of twelve moves (wobble: px of sideways drift)."""
    out = []
    for i in range(n):
        t = start_ms + i * 1500
        out += [{"t": t - 600 + k * 45, "ty": "mousemove", "cx": 100 + 9 * k + (k % 3) * wobble,
                 "cy": 200 + 4 * k - (k % 2) * wobble, "sx": 110 + 9 * k, "sy": 280 + 4 * k, "mx": 3, "my": 1,
                 "tr": 1} for k in range(12)]
        out += [{"t": t - 80, "ty": "mousedown", "cx": 199, "cy": 247, "sx": 209, "sy": 327, "d": 1, "tr": 1},
                {"t": t, "ty": "click", "cx": 199, "cy": 247, "sx": 209, "sy": 327, "d": 1, "tr": 1, "s": "#b",
                 "r": [150, 230, 100, 30]}]
    return out


def indicator(on_ms, off_ms):
    return [{"t": on_ms, "ty": "marker", "m": INDICATOR, "on": 1}, {"t": off_ms, "ty": "marker", "m": INDICATOR, "on": 0}]


class ContinuedPage(unittest.TestCase):
    def setUp(self):
        os.environ["CAKE_HOME"] = tempfile.mkdtemp(prefix="cake-test-")
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0)
        self.con = store.db()
        self.addCleanup(self.con.close)

    def post(self, seq, t, raw, signals, tab=TAB, ua=CHROME):
        body = {"v": 1, "k": KEY, "s": tab, "pv": PV, "seq": seq, "t": t, "u": "https://shop.example/x",
                "why": "timer", "ua": ua, "wd": False, "e": [], "r": raw, "x": signals}
        answer = collect.from_local(Request("/collect", {}, http.client.HTTPMessage(), json.dumps(body).encode()))
        self.assertEqual(answer.status, 204)

    def agent_first(self):
        """The page opens, Claude in Chrome clicks with its indicator lit, and the page goes quiet."""
        opened = [{"t": T0, "ty": "page", "n": 1, "nav": "navigate", "prerendering": False, "vis": "visible"},
                  {"t": T0 + 100, "ty": "markers", "why": "start", "list": "1", "every_ms": 250}]
        self.post(0, T0, clicks(8, T0 + 2 * S, 0), opened + indicator(T0 + S, T0 + 20 * S))

    def sessions(self):
        """The tab's sessions, oldest first: the one the page opened in, then the one that continues it."""
        return [sid for (sid,) in self.con.execute("SELECT id FROM sessions ORDER BY start_ms, id")]

    def judged(self, sid):
        return judging.rejudge(self.con, sid, now_ms=T0 + 90 * MINUTE)

    def test_a_person_continuing_the_page_is_not_judged_by_the_earlier_agents_indicator(self):
        self.agent_first()
        later = T0 + 31 * MINUTE
        self.post(1, later, clicks(8, later + 2 * S, 3), [])
        first, continued = self.sessions()
        self.assertEqual((self.judged(first)["class"], self.judged(first)["name"]), ("agent", "claude-chrome"))
        verdict = self.judged(continued)
        self.assertNotIn(verdict["class"], AGENT_CLASSES)
        self.assertIsNone(verdict["name"])
        self.assertFalse([r for r in verdict["reasons"] if r["id"].startswith("behavior.indicator")])
        self.assertFalse([r for r in verdict["reasons"] if r["id"].startswith("env.product.claude-chrome")])

    def test_an_agent_acting_with_its_indicator_lit_in_the_continued_session_is_named_by_it(self):
        self.agent_first()
        later = T0 + 31 * MINUTE
        self.post(1, later, clicks(8, later + 2 * S, 0), indicator(later + S, later + 20 * S))
        _, continued = self.sessions()
        verdict = self.judged(continued)
        self.assertEqual((verdict["class"], verdict["name"]), ("agent", "claude-chrome"))

    def test_the_continued_page_view_brings_what_describes_the_browser_and_the_watch_not_the_agents_marks(self):
        env = {"t": T0 + 200, "ty": "env", "env": {"userAgent": CHROME, "webdriver": False}}
        scent = {"t": T0 + 300, "ty": "botscent", "why": "change", "type": "agent", "agent": "claude",
                 "reasons": ["claude.marker.active"], "probes": {}, "ver": "1.2.0"}
        opened = [{"t": T0, "ty": "page", "n": 1, "nav": "navigate"}, env,
                  {"t": T0 + 100, "ty": "markers", "why": "start", "list": "1", "every_ms": 250}, scent]
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), opened + indicator(T0 + S, T0 + 20 * S))
        later = T0 + 31 * MINUTE
        self.post(1, later, clicks(3, later + 2 * S, 3), [])
        _, continued = self.sessions()
        (view,) = visit_batches.batches(self.con, continued)
        self.assertEqual([record["ty"] for record in view["x"]], ["page", "markers", "env"])

    def test_the_continued_page_view_brings_botscents_reasons_that_describe_the_machine_and_no_other(self):
        """botscent made its checks when the page opened: its reasons that describe the browser and its machine
        (env_rules.json botscent.machine_reasons) hold in the session that continues the page. What it saw of an agent
        at work there (Claude in Chrome's marker), and the verdict and the name it drew from that, stay behind."""
        page = {"t": T0, "ty": "page", "n": 1, "nav": "navigate"}
        scent = {"t": T0 + 300, "ty": "botscent", "why": "change", "type": "agent", "agent": "claude-chrome",
                 "reasons": [PASSWORD_MANAGER, "claude.marker.active"], "probes": {}, "ver": "1.2.0"}
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), [page, scent])
        later = T0 + 31 * MINUTE
        self.post(1, later, clicks(3, later + 2 * S, 3), [])
        _, continued = self.sessions()
        (view,) = visit_batches.batches(self.con, continued)
        self.assertEqual(view["x"], [page, {"t": T0 + 300, "ty": "botscent", "ver": "1.2.0",
                                            "reasons": [PASSWORD_MANAGER]}])

    def test_muses_cloud_browser_holding_its_page_is_still_muses_in_the_session_that_continues_it(self):
        """Muse opens a page, clicks once and holds its place; 38 minutes later the pointer moves on the same page, in
        a new session with no action (issue 33). Its browser is the one botscent found 1Password's credential
        accessors in when the page opened, so the new session is Muse's too, whichever way it began: the collector
        cut the tab, or cake.js began a new tab session on the page."""
        scent = {"t": T0 + 300, "ty": "botscent", "why": "start", "type": "agent", "agent": "muse",
                 "reasons": [PASSWORD_MANAGER], "probes": {}, "ver": "1.2.0"}
        opened = [{"t": T0, "ty": "page", "n": 1, "nav": "navigate", "prerendering": False, "vis": "visible"},
                  {"t": T0 + 200, "ty": "env", "env": MUSE_ENV}, scent]
        later = T0 + 38 * MINUTE
        moves = [{"t": later + k * 45, "ty": "mousemove", "cx": 100 + 9 * k, "cy": 200 + 4 * k, "sx": 110 + 9 * k,
                  "sy": 280 + 4 * k, "mx": 3, "my": 1, "tr": 1} for k in range(3)]
        began = {"the collector cut the tab": (1, TAB, []),
                 "cake.js began a new tab session": (0, "4" * 32, [{"t": later, "ty": "session", "why": "idle"}])}
        for how, (seq, tab, signals) in began.items():
            with self.subTest(how):
                self.setUp()
                self.post(0, T0, clicks(1, T0 + 2 * S, 0), opened, ua=MUSE_UA)
                self.post(seq, later, moves, signals, tab=tab, ua=MUSE_UA)
                first, continued = self.sessions()
                self.assertEqual((self.judged(first)["class"], self.judged(first)["name"]), ("agent", "muse"))
                verdict = self.judged(continued)
                self.assertEqual((verdict["class"], verdict["name"]), ("agent", "muse"))
                self.assertIn(MUSE_RULE, [reason["id"] for reason in verdict["reasons"]])

    def test_a_page_continued_twice_brings_its_records_in_the_order_they_were_made(self):
        """Readers take the last record of a kind (the environment, BotD's result): the oldest session's come first."""
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), [{"t": T0, "ty": "page", "n": 1},
                                                     {"t": T0 + 100, "ty": "probes", "uaFullVersion": "157.0.1"}])
        second = T0 + 31 * MINUTE
        self.post(1, second, clicks(3, second + 2 * S, 3), [{"t": second + 100, "ty": "probes",
                                                              "uaFullVersion": "157.0.2"}])
        third = second + 31 * MINUTE
        self.post(2, third, clicks(3, third + 2 * S, 3), [])
        *_, last = self.sessions()
        (view,) = visit_batches.batches(self.con, last)
        self.assertEqual([(record["ty"], record.get("uaFullVersion")) for record in view["x"]],
                         [("page", None), ("probes", "157.0.1"), ("probes", "157.0.2")])


    def test_a_dom_lookup_made_before_the_session_began_is_no_evidence_in_it(self):
        """The page's exit record lists every DOM lookup the watch saw on the page (hookHits), each with its time: one
        Puppeteer made in the earlier session says nothing of who acts in this one; one made in this one still does."""
        opened = [{"t": T0, "ty": "page", "n": 1, "nav": "navigate", "hook_dom": True}]
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), opened)
        later = T0 + 31 * MINUTE
        lookup = {"fn": "querySelector", "arg": "#b", "t": T0 + 3 * S, "pptr": True, "utilityScript": False,
                  "puppeteerEval": False, "stack": "at pptr:evaluate;file:///script.js:3:9"}
        for after in (None, later + 9 * S):
            with self.subTest(lookup_in_this_session=after is not None):
                hits = [lookup] + ([dict(lookup, t=after)] if after else [])
                self.post(1 if after is None else 2, later + (40 if after else 30) * S, clicks(3, later + 2 * S, 3),
                          [{"t": later + 30 * S, "ty": "globals", "globalsAtEnd": {}, "hookHits": hits,
                            "lookups": {"total": len(hits), "checked": len(hits)}}])
                _, continued = self.sessions()
                (view,) = visit_batches.batches(self.con, continued)
                kept = [hit["t"] for record in view["x"] if record["ty"] == "globals" for hit in record["hookHits"]]
                self.assertEqual(kept, [after] if after else [])

    def test_a_page_cake_js_began_a_new_tab_session_on_brings_what_describes_its_browser(self):
        """cake.js since 0.6.2 begins a new tab id on the page itself after 30 idle minutes (its first record is a
        session record, why idle): the page view continues under the new id and brings its environment."""
        env = {"t": T0 + 200, "ty": "env", "env": {"userAgent": CHROME, "webdriver": False}}
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), [{"t": T0, "ty": "page", "n": 1, "nav": "navigate"}, env])
        later = T0 + 31 * MINUTE
        self.post(0, later, clicks(3, later + 2 * S, 3), [{"t": later, "ty": "session", "why": "idle"}], tab="4" * 32)
        (view,) = visit_batches.batches(self.con, "4" * 32)
        self.assertEqual([record["ty"] for record in view["x"]], ["page", "env", "session"])

    def test_a_page_the_collector_cut_after_cake_js_began_a_new_tab_session_on_it_still_brings_its_records(self):
        """The page opened under one tab id, cake.js began another on it, then the collector cut that one: the third
        session's page view continues the first's, as the second's did."""
        env = {"t": T0 + 200, "ty": "env", "env": {"userAgent": CHROME, "webdriver": True}}
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), [{"t": T0, "ty": "page", "n": 1, "nav": "navigate"}, env])
        later = T0 + 31 * MINUTE
        self.post(0, later, clicks(3, later + 2 * S, 3), [{"t": later, "ty": "session", "why": "idle"}], tab="4" * 32)
        third = later + 31 * MINUTE
        self.post(1, third, clicks(3, third + 2 * S, 3), [], tab="4" * 32)
        *_, cut = self.sessions()
        (view,) = visit_batches.batches(self.con, cut)
        self.assertEqual([record["ty"] for record in view["x"]], ["page", "env"])

    def test_a_data_folder_from_before_session_split_is_read_as_it_is(self):
        """The evaluation reads older data folders as they are (no session_web table, which session_split.py added):
        their page views still come back, and one cake.js began a new tab session on still brings its records."""
        env = {"t": T0 + 200, "ty": "env", "env": {"userAgent": CHROME, "webdriver": False}}
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), [{"t": T0, "ty": "page", "n": 1, "nav": "navigate"}, env])
        later = T0 + 31 * MINUTE
        self.post(0, later, clicks(3, later + 2 * S, 3), [{"t": later, "ty": "session", "why": "idle"}], tab="4" * 32)
        self.con.execute("DROP TABLE session_web")
        (view,) = visit_batches.batches(self.con, "4" * 32)
        self.assertEqual([record["ty"] for record in view["x"]], ["page", "env", "session"])

    def test_a_page_view_that_opened_in_its_own_session_brings_nothing_from_another(self):
        """Only a page view a session continues has its records elsewhere: one whose page record (made when it
        opened) is its own is no continuation, whatever page view id another tab's session used."""
        driven = {"t": T0 + 200, "ty": "env", "env": {"userAgent": CHROME, "webdriver": True}}
        self.post(0, T0, clicks(3, T0 + 2 * S, 0), [{"t": T0, "ty": "page", "n": 1}, driven])
        later = T0 + 5 * MINUTE
        self.post(0, later, clicks(3, later + 2 * S, 3), [{"t": later, "ty": "page", "n": 1}], tab="3" * 32)
        (view,) = visit_batches.batches(self.con, "3" * 32)
        self.assertEqual([record["ty"] for record in view["x"]], ["page"])


if __name__ == "__main__":
    unittest.main()
