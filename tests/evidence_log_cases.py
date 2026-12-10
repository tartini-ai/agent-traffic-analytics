"""The visits the evidence tests of log-imported page requests start from (tests/test_evidence_logs.py,
test_evidence_delivery.py): a page view posted through the public listener with the load balancer's address, an
imported log's records, and pages that report a search engine's referrer and how their document arrived.
"""
import os
import sys

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import config, log_formats, log_match  # noqa: E402
from test_evidence import CHROME, KEY, LB, PV1, SID, T0, EvidenceCase, S, page_batch  # noqa: E402

HEADLESS_UA = CHROME.replace("Chrome/157.0.0.0", "HeadlessChrome/149.0.7827.55")
VISITOR_IP = "198.51.100.25"
REFERRER_RULE = "env.auto.referrer-on-direct-open"
INTERCEPTED_RULE = "env.auto.document-intercepted"


class LogCase(EvidenceCase):
    def setUp(self):
        super().setUp()
        config.save_user(site_key=KEY, disk_min_free_mb=0, public_listen="127.0.0.1:9", trust_lb=True)

    def open_visit(self, sid=SID, pv=PV1, n=1, at_ms=T0, ua=CHROME, token=None, env=None, signals=(), **page):
        batch = page_batch(pv, n, at_ms, sid=sid, env={"userAgent": ua, "platform": "MacIntel",
                                                       "anyPointer": ["fine"], "maxTouchPoints": 0, **(env or {})},
                           token=token, **page)
        batch["ua"] = ua
        batch["x"] += list(signals)
        self.post(batch, at_ms, public=True, **{"User-Agent": ua, LB["ip"]: VISITOR_IP})

    def import_log(self, fmt, records, missing=None, logged=None):
        """logged: the fields.logged an import since 0.6.5 sends; None, an earlier import's envelope without it."""
        fields = {"missing": log_formats.named(fmt).missing() if missing is None else missing, "empty": []}
        if logged is not None:
            fields["logged"] = logged
        counts = log_match.record(self.con, {"v": 1, "run": "r", "format": fmt, "fields": fields, "records": records},
                                  T0 + 5 * S, config.load_cfg())
        self.con.commit()
        self.assertEqual(counts["matched"], len(records), counts)

    def log_rec(self, at_ms=T0 - 500, ua=CHROME, **headers):
        return {"t": at_ms, "ip": VISITOR_IP, "m": "GET", "u": "/demo", "s": 200, "h": "shop.example", "sc": "https",
                "hd": {"user-agent": ua, **headers}}

    SEARCHED = {"referringDomain": "search.example",
                "uaData": {"brands": [{"brand": "Google Chrome", "version": "157"}], "mobile": False}}
    DELIVERY = [{"t": T0 + 6, "ty": "auto", "docInterception": {"deliveryType": ""}}]
    DIRECT = {"sec-fetch-site": "none", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}

    def searched_visit(self, sid, at_ms, token=None):
        """A page that reports a search engine's referrer and an empty delivery type, so the browser does not say
        that it prefetched the page: only the page request's Sec-Purpose can. (A browser that reports no delivery
        type at all leaves the rule unknown.)"""
        self.open_visit(sid=sid, at_ms=at_ms, env=self.SEARCHED, signals=self.DELIVERY, token=token)
