"""How a page's document arrived, as its automation records report it (agentcake/evidence.py, detect/interception.py):
every report of one document reads the same navigation entry, so the reports are agreed field by field. A field one
leaves out keeps the others' value, and reports that disagree on whether a prefetch delivered the page say nothing,
whichever came last (Codex review, rounds 5 and 6).

    python3 -I -m unittest discover -s tests -p test_evidence_delivery.py -v      (from the repository root)
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake.detect import verdict  # noqa: E402
from evidence_log_cases import INTERCEPTED_RULE, REFERRER_RULE, LogCase  # noqa: E402
from test_evidence import CHROME, T0, S  # noqa: E402


class Delivery(LogCase):
    ARRIVED = {"nextHopProtocol": "", "workerStart": 0, "transferSize": 300}

    def disagreeing(self):
        """(which came last, the records) for two automation records of one page, one saying a prefetch delivered it
        and one saying it did not, each with the intercepted flag cake.js derives from it, in both orders; with
        timed(records, at) giving them their times."""
        prefetched = dict(self.DELIVERY[0], docInterception=dict(self.ARRIVED, deliveryType="navigational-prefetch",
                                                                 intercepted=False))
        direct = dict(self.DELIVERY[0], docInterception=dict(self.ARRIVED, deliveryType="", intercepted=True))
        return (("empty", [prefetched, direct]), ("prefetch", [direct, prefetched]))

    @staticmethod
    def timed(records, at):
        return [dict(record, t=at + 6 + k) for k, record in enumerate(records)]

    def test_records_that_disagree_on_a_prefetch_leave_out_the_server_half_with_a_reason_of_their_own(self):
        """One document's delivery type does not change, so neither record can be taken, and the page may have been
        requested in advance: its server half does not count (the token's User-Agent too), under exclude.prefetch-unsure
        and not the definite exclude.prefetch-page, and the rules that read how the document arrived are unknown,
        whichever record came last (Codex review, rounds 5 and 6)."""
        sf = {"s": "none", "m": "navigate", "d": "document"}
        for i, (last, records) in enumerate(self.disagreeing()):
            sid, at = f"{i}8" * 16, T0 + i * 60 * S
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, token=self.token(at, sf=sf, ua=CHROME),
                            signals=self.timed(records, at))
            case = self.evidence(sid)[0]
            reasons = [r["id"] for r in verdict.decide(case)["reasons"]]
            with self.subTest(last=last):
                self.assertEqual(case["pages"][0]["in_advance"], "unsure")
                self.assertEqual(verdict.exclusion(case["pages"], verdict.load_settings())[1], {0})
                self.assertIn("exclude.prefetch-unsure", reasons)
                self.assertNotIn("exclude.prefetch-page", reasons)
                self.assertNotIn(CHROME, case["user_agents"]["server"])
                for rule in (REFERRER_RULE, INTERCEPTED_RULE):
                    self.assertNotIn(rule, [h.rule for h in case["env"].hits] + reasons)
                    self.assertIn(rule, case["env"].unknown)

    def test_a_line_of_a_page_whose_records_disagree_decides_nothing(self):
        """Codex review, round 6, item 2: a person's prefetched page, matched to a line in a format that cannot log
        Sec-Purpose whose Sec-CH-UA says HeadlessChrome (it may be another request, from the same address and
        browser): with the page's records disagreeing on the prefetch, the line names no automation, in either order."""
        for i, (last, records) in enumerate(self.disagreeing()):
            sid, at = f"{i}5" * 16, T0 + i * 60 * S
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, signals=self.timed(records, at))
            line = self.log_rec(at_ms=at - 500, **dict(self.DIRECT, **{"sec-ch-ua": '"HeadlessChrome";v="149"'}))
            self.import_log("nginx-agentcake", [line])
            decided = verdict.decide(self.evidence(sid)[0])
            with self.subTest(last=last):
                self.assertNotIn("env.auto.headless-ua-server", [r["id"] for r in decided["reasons"]])
                self.assertNotEqual(decided["class"], "agent", decided["reasons"])

    def test_a_record_that_leaves_a_field_out_keeps_the_others_value_in_either_order(self):
        """One record says the delivery type ("" : not a prefetch), the other only the protocol: a field one report of
        the document leaves out is the other's, so the rule reads the same in either order."""
        typed = dict(self.DELIVERY[0], docInterception={"deliveryType": ""})
        protocol = dict(self.DELIVERY[0], docInterception={"nextHopProtocol": "h2"})
        outcomes = []
        for i, records in enumerate(([typed, protocol], [protocol, typed])):
            sid, at = f"{i}6" * 16, T0 + i * 60 * S
            token = self.token(at, sf={"s": "none", "m": "navigate", "d": "document"})
            self.open_visit(sid=sid, at_ms=at, env=self.SEARCHED, token=token,
                            signals=[dict(record, t=at + 6 + k) for k, record in enumerate(records)])
            env = self.evidence(sid)[0]["env"]
            outcomes.append((REFERRER_RULE in [h.rule for h in env.hits], REFERRER_RULE in env.unknown))
        self.assertEqual(outcomes[0], outcomes[1])


if __name__ == "__main__":
    unittest.main()
