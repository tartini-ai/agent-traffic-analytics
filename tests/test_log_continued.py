"""A page view that continues in a session after the one it opened in (agentcake/visit_batches.py's continued(), read
by log_match.py and evidence.py): no page request in an imported log opens it there, and no line kept for it is read.

    python3 -I -m unittest discover -s tests -p test_log_continued.py -v      (from the AgentCake folder)

Its page request came before, in the session it opened in, so a request now is another tab's (from the same address
and browser) and would lend the page what that request said. A page view continues when this session has no page
record of it, and cake.js began this session on it (its session record says so by itself, kept or not the session
before), or an earlier session of the same tab holds it (the collector cut the tab's visit, session_split.py); another
tab's session with the same page view id says nothing (Codex review, rounds 5 and 6).
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import (collect_store, config, evidence, log_formats, log_match, netfacts, session_split,  # noqa: E402
                       store, upload)
from agentcake.datafiles import sizes  # noqa: E402

KEY = "ck_logcontinued"
T0 = 1794500000000
MINUTE = 60_000
IP, OTHER_IP = "203.0.113.9", "203.0.113.77"  # RFC 5737 documentation addresses
TAB, ROTATED, OTHER_TAB, PV = "a" * 32, "b" * 32, "d" * 32, "c" * 32
QUEUED = "f" * 32  # a tab whose next session's id (session_split.continuation_id) sorts before its own
CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
          "Safari/537.36")
LB = netfacts.lb_headers()
HEADLESS = '"HeadlessChrome";v="149"'


class Continued(unittest.TestCase):
    def setUp(self):
        os.environ["CAKE_HOME"] = tempfile.mkdtemp(prefix="cake-test-")
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0, public_listen="127.0.0.1:9", trust_lb=True)
        self.c = config.load_cfg()
        self.con = store.db()
        self.addCleanup(self.con.close)

    def send(self, tab, pv, seq, at_ms, record=None, ip=IP, recv_ms=None):
        """One cake.js upload of a tab's page view, made at at_ms with a pointer move and the signal record given,
        routed to its session as collect routes it (session_split.route) and received at recv_ms (else at_ms); the
        session it went to."""
        pairs = [("Host", "shop.example"), ("User-Agent", CHROME), (LB["ip"], ip)]
        facts = netfacts.request_facts(dict(pairs), "site", True, netfacts.look_up(ip))
        body = {"v": 1, "k": KEY, "s": tab, "pv": pv, "seq": seq, "t": at_ms, "u": "https://shop.example/docs",
                "ua": CHROME, "r": [{"t": at_ms, "ty": "pointermove", "cx": 1, "cy": 1, "tr": 1}],
                "x": [{"t": at_ms, "ty": record}] if record else []}
        batch = session_split.route(self.con, upload.read_batch(body, sizes()["max_chars"],
                                                                self.c["max_events_per_post"]))
        visit = collect_store.Visit(origin="site", sec_fetch="{}", net=None, address=ip, public=True, facts=facts)
        collect_store.record(self.con, batch, visit, at_ms if recv_ms is None else recv_ms, self.c)
        self.con.commit()
        return batch.session

    def import_line(self, at_ms, ip=IP, fmt="combined", **headers):
        """One page request for another path, as `logs import` sends it, through log_match; its counts."""
        log_format = log_formats.named(fmt)
        line = {"t": at_ms, "ip": ip, "m": "GET", "u": "/elsewhere", "s": 200, "h": "shop.example", "sc": "https",
                "hd": {"user-agent": CHROME, **headers}}
        fields = {"missing": log_format.missing(), "empty": [], "logged": log_format.headers_sent()}
        envelope = {"v": 1, "run": "continued", "format": log_format.name, "fields": fields, "records": [line]}
        counts = log_match.record(self.con, envelope, at_ms + MINUTE, self.c)
        self.con.commit()
        return counts

    def test_a_page_view_cake_js_began_a_session_on_is_opened_by_no_line(self):
        """cake.js began a new session on the open page after 31 idle minutes (its session record; the upload is not
        the page view's first, seq 1). A request 100 ms before, from the same address and browser, opens nothing."""
        self.send(TAB, PV, 0, T0, record="page")
        later = T0 + 31 * MINUTE
        self.send(ROTATED, PV, 1, later, record="session")
        self.assertEqual(self.import_line(later - 100)["matched"], 0)

    def test_the_session_record_says_so_without_the_session_before(self):
        """Codex review, round 6, item 5: the session the page opened in is not kept (retention deleted it, or its
        uploads are still parked in the browser): the session record says by itself that the page view continues."""
        later = T0 + 31 * MINUTE
        self.send(ROTATED, PV, 1, later, record="session")
        self.assertEqual(self.import_line(later - 100)["matched"], 0)

    def test_a_page_view_the_collector_cut_is_opened_by_no_line(self):
        """A script that kept one session id: the collector cut the tab's visit after 31 idle minutes. The later
        session holds the page view without its page record, and the tab's session before holds it."""
        first = self.send(TAB, PV, 0, T0, record="page")
        later = T0 + 31 * MINUTE
        self.assertNotEqual(self.send(TAB, PV, 1, later), first)
        self.assertEqual(self.import_line(later - 100)["matched"], 0)

    def test_a_cut_whose_uploads_came_in_the_same_millisecond_is_opened_by_no_line(self):
        """Codex review, round 7, item 2: the tab's uploads from before and after 31 idle minutes waited in the browser
        and came in together, so both sessions began in the same millisecond, and the later one's id sorts first. The
        tab's session before still holds the page view: a line opens it there, and another line opens nothing."""
        later = T0 + 31 * MINUTE
        first = self.send(QUEUED, PV, 0, T0, record="page", recv_ms=later)
        cut = self.send(QUEUED, PV, 1, later, recv_ms=later)
        self.assertLess(cut, first, "the order of the ids that hid the session before")
        self.assertEqual(self.import_line(later - 200)["matched"], 1)
        headless = self.import_line(later - 100, fmt="nginx-agentcake-2", **{"sec-ch-ua": HEADLESS})
        self.assertEqual(headless["matched"], 0)

    def test_a_signal_record_whose_kind_is_no_text_stops_nothing(self):
        """Codex review, round 7, item 6: the upload reader keeps a signal record whose ty is a list. Its page view is
        read as its other records say (opened here): a line opens it, and the session is judged."""
        self.send(TAB, PV, 0, T0, record="page")
        session = self.send(TAB, PV, 1, T0 + 1000, record=["page"])
        self.assertEqual(self.import_line(T0 - 100)["matched"], 1)
        self.assertIsNotNone(evidence.session_evidence(self.con, session, self.c, now_s=T0 / 1000 + 5)[0])

    def test_a_page_view_id_another_tab_holds_is_still_opened_by_its_own_line(self):
        """Codex review, round 6, item 5: another visitor's tab holds the same page view id; this tab's first upload
        of it was lost, so no page record and no session record are here. Another tab's session says nothing of this
        one: the line from this visitor's own address opens it."""
        self.send(TAB, PV, 0, T0, record="page")
        later = T0 + 5 * MINUTE
        self.send(OTHER_TAB, PV, 1, later, ip=OTHER_IP)
        self.assertEqual(self.import_line(later - 100, ip=OTHER_IP)["matched"], 1)

    def test_a_line_kept_for_a_continued_page_view_is_not_read_when_judging(self):
        """Codex review, round 6, item 7: a line that the matcher before 0.6.5 kept for a page view that continues,
        whose Sec-CH-UA says HeadlessChrome. Judging the session reads it no more: no HeadlessChrome hit."""
        self.send(TAB, PV, 0, T0, record="page")
        later = T0 + 31 * MINUTE
        session = self.send(ROTATED, PV, 1, later, record="session")
        with mock.patch.object(log_match.visit_batches, "continued", lambda con, session_id, views: set()):
            kept = self.import_line(later - 100, fmt="nginx-agentcake-2", **{"sec-ch-ua": HEADLESS})
        self.assertEqual(kept["matched"], 1)  # as the matcher before 0.6.5 kept it
        case = evidence.session_evidence(self.con, session, self.c, now_s=later / 1000)[0]
        self.assertNotIn("env.auto.headless-ua-server", [hit.rule for hit in case["env"].hits])


if __name__ == "__main__":
    unittest.main()
