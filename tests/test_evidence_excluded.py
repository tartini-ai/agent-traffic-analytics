"""What evidence.py builds from what verdict.py's rule 0 leaves out, and from values of another shape
(agentcake/evidence.py, visit_batches.py), from the Codex review's second and third rounds.

    python3 -I -m unittest discover -s tests -p test_evidence_excluded.py -v      (from the AgentCake folder)

A page prerendered and never shown is left out of every key of the evidence: its uploads (the address they came from),
its records (the visit-wide frames record too), its indicator spans, its User-Agent as the session's first batch gave
it, and its raw input, without the replay standing in for it. A page record or an environment record that saw the page
visible proves the prerender was shown. A raw record's own pg, a token's sg of another shape and a session after the
same address's window change nothing.
"""
import json
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from test_evidence import CHROME, GPTBOT, KEY, LB, OTHER, PV1, PV2, S, SID, T0, EvidenceCase, page_batch  # noqa: E402
from verdict_cases import NOWHERE, first_address  # noqa: E402
from agentcake import config, evidence, visit_batches  # noqa: E402
from agentcake.detect import verdict  # noqa: E402

CURL = "curl/8.10.1"  # what a site's own forwarding code may send in place of the browser's
INDICATOR = [{"t": T0 + 9 * S + 50, "ty": "markers", "why": "start", "list": "1", "every_ms": 250},
             {"t": T0 + 9 * S + 60, "ty": "marker", "m": "claude-chrome.working", "on": 1},
             {"t": T0 + 9 * S + 90, "ty": "marker", "m": "claude-chrome.working", "on": 0}]


class LeftOut(EvidenceCase):
    def setUp(self):
        super().setUp()
        config.save_user(site_key=KEY, disk_min_free_mb=0, public_listen="127.0.0.1:9", trust_lb=True)

    def never_shown(self, at_ms=T0 + 9 * S, **fields):
        return page_batch(PV2, 2, at_ms, prerendering=True, shown=False, **fields)

    def test_a_never_shown_pages_uploads_indicator_and_records_are_no_evidence(self):
        unseen = self.never_shown()
        unseen["x"] += INDICATOR + [{"t": T0 + 9 * S + 70, "ty": "frames", "ipcFlooding": {"all300": True}}]
        self.post(page_batch(PV1, 1, T0), T0, public=True, **{LB["ip"]: NOWHERE})
        self.post(unseen, T0 + 9 * S, public=True, **{LB["ip"]: first_address("openai-chatgpt-user")})
        case, raw, rrweb = self.evidence()
        self.assertNotEqual((case["network"] or {}).get("range_id"), "openai-chatgpt-user")
        self.assertEqual(case["marks"], [])
        self.assertNotIn("env.auto.ipc-flooding-off", [hit.rule for hit in case["env"].hits])
        self.assertEqual(({r["pg"] for r in raw}, rrweb), ({PV1}, None))

    def test_a_never_shown_first_batch_gives_no_user_agent(self):
        self.post(self.never_shown(at_ms=T0, ua=GPTBOT), T0)
        self.post(page_batch(PV1, 1, T0 + 9 * S), T0 + 9 * S)
        case, _, _ = self.evidence()
        self.assertEqual(case["user_agents"]["page"], [CHROME])

    def test_without_raw_input_on_the_shown_page_the_replay_does_not_stand_in(self):
        shown = page_batch(PV1, 1, T0, r=[])
        self.post(shown, T0)
        unseen = self.never_shown(e=[{"type": 3, "timestamp": T0 + 9 * S + 10 * k,
                                      "data": {"source": 2, "type": 2, "x": 100 * k, "y": 50}} for k in range(8)])
        self.post(unseen, T0 + 9 * S)
        _, raw, rrweb = self.evidence()
        self.assertEqual((raw, rrweb), ([], None))

    def test_an_environment_record_that_saw_the_page_visible_proves_it_was_shown(self):
        body = page_batch(PV1, 1, T0, prerendering=True, shown=False, r=[])
        body["x"][1]["env"]["visibilityState"] = "visible"
        self.post(body, T0)
        case, _, _ = self.evidence()
        self.assertEqual([(page["prerendered"], page["shown"]) for page in case["pages"]], [(True, True)])


class RoundThree(EvidenceCase):
    """From the review's third round: the uploads' User-Agents of a page rule 0 leaves out, the session's batch
    User-Agent when a page is left out, and a site's own token whose fields are of another shape or cut short."""

    def test_a_never_shown_pages_upload_names_no_collector(self):
        self.post(page_batch(PV1, 1, T0), T0)
        self.post(page_batch(PV2, 2, T0 + 9 * S, prerendering=True, shown=False), T0 + 9 * S,
                  **{"User-Agent": GPTBOT})
        case, _, _ = self.evidence()
        self.assertEqual(case["user_agents"]["collector"], [CHROME])

    def test_the_sessions_batch_user_agent_is_not_read_when_a_page_is_left_out(self):
        first = page_batch(PV1, 1, T0)
        del first["ua"]
        self.post(first, T0)
        self.post(page_batch(PV2, 2, T0 + 9 * S, prerendering=True, shown=False, ua=GPTBOT), T0 + 9 * S)
        case, _, _ = self.evidence()
        self.assertEqual(case["user_agents"]["page"], [CHROME])

    def test_a_tool_only_the_uploads_name_names_no_one_when_a_left_out_page_withholds_the_batch_user_agent(self):
        """Codex review, round 5, item 5: the shown page's batches say Chrome and it left no environment record of
        its User-Agent; its uploads came through code that sends curl's; a prerender never shown shares the session, so
        the session's batch User-Agent is not read as a name (it may be the left-out page's). It still says the page
        reported a User-Agent other than the uploads', so curl names no one there, as without the prerender: never an
        Agent from it."""
        no_user_agent = {"platform": "MacIntel", "anyPointer": ["fine"], "maxTouchPoints": 0}
        for i, prerender in enumerate((False, True)):
            sid = f"{i}c" * 16
            self.post(page_batch(PV1, 1, T0, sid=sid, env=no_user_agent), T0, **{"User-Agent": CURL})
            if prerender:
                self.post(page_batch(PV2, 2, T0 + 9 * S, sid=sid, prerendering=True, shown=False, env=no_user_agent),
                          T0 + 9 * S, **{"User-Agent": CURL})
            case, _, _ = self.evidence(sid)
            decided = verdict.decide(case)
            with self.subTest(prerender=prerender):
                self.assertNotEqual(decided["class"], "agent", decided["reasons"])
                self.assertNotIn("name.ua-generic", [reason["id"] for reason in decided["reasons"]])
                self.assertEqual(CHROME in case["user_agents"]["page"], not prerender)  # withheld: no name

    def test_a_tokens_fields_of_another_shape_or_cut_short_stop_nothing(self):
        for n, fields in enumerate(({"sp": ["prefetch"]}, {"ua": {"a": 1}}, {"extra": "x" * 20000}), start=1):
            with self.subTest(fields=list(fields)):
                sid = f"{n:032x}"
                self.post(page_batch(PV1, 1, T0 + n, sid=sid, token=self.token(T0 + n, **fields)), T0 + n,
                          **({"User-Agent": ""} if "ua" in fields else {}))
                case, _, _ = self.evidence(sid)
                self.assertIsNone(case["pages"][0]["sp"])
                (body,) = self.con.execute("SELECT body FROM srv WHERE session_id=?", (sid,)).fetchone()
                self.assertIsInstance(json.loads(body), dict, "the kept body is JSON (the session page reads it)")


class RoundFour(EvidenceCase):
    def test_a_visit_with_no_environment_record_is_a_phone_by_its_user_agent(self):
        """A cake 0.3.4 visit records no environment: an iPhone's User-Agent keeps it from the desktop model."""
        iphone = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                  "Version/17.1 Mobile/15E148 Safari/604.1")
        legacy = {"k": KEY, "s": SID, "u": "https://shop.example/demo", "ua": iphone, "wd": False,
                  "e": [{"type": 3, "timestamp": T0 + 1000 * k, "data": {"source": 2, "type": 2, "x": 100 * k, "y": 50}}
                        for k in range(1, 4)]}
        self.post(legacy, T0, **{"User-Agent": iphone})
        self.assertTrue(self.evidence()[0]["touch"])


class RoundFive(EvidenceCase):
    IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
              "Version/17.1 Mobile/15E148 Safari/604.1")

    def test_a_phone_left_before_its_snapshot_beside_a_never_shown_page_is_a_phone(self):
        """The left-out page takes the session's batch User-Agent with it: the kept page's uploads still say iPhone."""
        shown = page_batch(PV1, 1, T0, ua=self.IPHONE)
        shown["x"] = shown["x"][:1]  # left before its environment snapshot
        self.post(shown, T0, **{"User-Agent": self.IPHONE})
        self.post(page_batch(PV2, 2, T0 + 9 * S, prerendering=True, shown=False, ua=self.IPHONE,
                             env={"userAgent": self.IPHONE}), T0 + 9 * S, **{"User-Agent": self.IPHONE})
        self.assertTrue(self.evidence()[0]["touch"])

    def test_a_token_kept_as_none_is_no_server_half(self):
        """A token over the cap is kept as {} (edge_token): it is no server half, which would stand in for the page
        request a site's log gives."""
        self.post(page_batch(PV1, 1, T0, token=self.token(T0, extra="x" * 20000)), T0)
        self.assertEqual(evidence._server_halves(self.con, SID), {})

    def test_a_never_shown_pages_screen_is_no_display_change(self):
        screen = {"userAgent": CHROME, "screen": {"w": 1440, "h": 900, "cd": 24}}
        self.post(page_batch(PV1, 1, T0, env=screen), T0)
        other = dict(screen, screen={"w": 1280, "h": 720, "cd": 30})
        self.post(page_batch(PV2, 2, T0 + 9 * S, prerendering=True, shown=False, env=other), T0 + 9 * S)
        found = self.evidence()[0]["weak"]
        self.assertEqual((found["screens"], found["color_depths"]), (["1440x900"], [24]))


class RoundSix(EvidenceCase):
    def test_a_legacy_page_view_rule_0_leaves_out_takes_its_uploads_with_it(self):
        """The page view a batch without a version gives (stored under no page view id) is left out like any other
        when it was a prerender never shown: its uploads' headers are no evidence either (Codex review, round 6)."""
        headless = CHROME.replace("Chrome/", "HeadlessChrome/")
        legacy = {"k": KEY, "s": SID, "u": "https://shop.example/demo", "ua": headless, "wd": False, "e": [],
                  "x": [{"t": T0, "ty": "page", "n": 1, "nav": "prerender", "prerendering": True, "vis": "hidden"}]}
        self.post(legacy, T0, **{"User-Agent": headless})
        self.post(page_batch(PV1, 2, T0 + 9 * S), T0 + 9 * S)
        case = self.evidence()[0]
        self.assertNotIn(headless, case["user_agents"]["collector"])
        self.assertNotIn("env.auto.headless-ua-collector", [hit.rule for hit in case["env"].hits])


class RoundsFiveAndSixReviewed(EvidenceCase):
    def test_an_upload_user_agent_does_not_overrule_the_pages(self):
        """No environment record, a desktop page User-Agent and an iPhone User-Agent on the uploads (a proxy rewrote
        it): the page's says desktop, so the desktop model judges; the uploads' count only when the page says
        nothing."""
        iphone = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                  "Version/17.1 Mobile/15E148 Safari/604.1")
        desktop = page_batch(PV1, 1, T0)
        desktop["x"] = desktop["x"][:1]  # left before its environment snapshot
        self.post(desktop, T0, **{"User-Agent": iphone})
        self.assertFalse(self.evidence()[0]["touch"])


class OtherShapes(EvidenceCase):
    def setUp(self):
        super().setUp()
        config.save_user(site_key=KEY, disk_min_free_mb=0, public_listen="127.0.0.1:9", trust_lb=True)

    def test_a_raw_records_own_page_field_is_no_page(self):
        legacy = {"k": KEY, "s": SID, "u": "https://shop.example/demo", "ua": CHROME, "wd": False,
                  "e": [{"type": 3, "timestamp": T0, "data": {"source": 2, "type": 2, "x": 1, "y": 1}}]}
        self.post(legacy, T0)
        from agentcake import streams
        streams.append(self.con, SID, "raw", [(T0 + 50, {"t": T0 + 50, "ty": "click", "cx": 1, "cy": 1, "pg": []})],
                       T0 + 50)
        self.con.commit()
        _, raw, _ = self.evidence()
        self.assertEqual([record.get("pg") for record in raw], [None])

    def test_a_tokens_signature_field_of_another_shape_claims_nothing(self):
        for n, sg in enumerate(("muse.ai", {"a": ["muse.ai"]}, 7), start=1):
            with self.subTest(sg=sg):
                sid = f"{n:032x}"
                self.post(page_batch(PV1, 1, T0 + n, sid=sid, token=self.token(T0 + n, sg=sg)), T0 + n)
                self.assertNotIn("server", self.evidence(sid)[0]["signatures"])

    def test_the_same_address_count_ends_with_the_session(self):
        address = {LB["ip"]: NOWHERE}
        self.post(page_batch(PV1, 1, T0), T0, public=True, **address)
        self.post(page_batch(PV2, 1, T0 + 3600 * S, sid=OTHER), T0 + 3600 * S, public=True, **address)
        self.assertEqual(self.evidence(SID)[0]["weak"]["address_sessions"], 1)
        self.assertEqual(self.evidence(OTHER)[0]["weak"]["address_sessions"], 2)


class Continued(EvidenceCase):
    def test_a_page_view_id_of_another_tab_brings_nothing(self):
        driven = page_batch(PV1, 1, T0, env={"userAgent": CHROME, "webdriver": True})
        self.post(driven, T0)
        later = dict(page_batch(PV1, 1, T0 + 31 * 60 * S, sid=OTHER), seq=1, why="timer")
        later["x"] = []  # no page record of its own: its first batch was lost
        self.post(later, T0 + 31 * 60 * S)
        (view,) = visit_batches.batches(self.con, OTHER)
        self.assertEqual([record["ty"] for record in view["x"]], [])

    def test_a_continued_page_views_earlier_lookups_go_whether_or_not_its_first_session_is_kept(self):
        lookup = {"fn": "querySelector", "t": T0 + 10, "pptr": True, "stack": "at pptr:evaluate;file:///s.js:3:9"}
        exit_batch = dict(page_batch(PV1, 1, T0 + 900 * S), seq=3, why="pagehide")
        hits = [lookup, dict(lookup, t=None)]  # one whose time is unreadable goes too
        exit_batch["x"] = [{"t": T0 + 900 * S, "ty": "globals", "globalsAtEnd": {}, "hookHits": hits,
                            "lookups": {"total": 2, "checked": 2}}]
        self.post(exit_batch, T0 + 900 * S)  # the page's first batches never came
        (view,) = visit_batches.batches(self.con, SID)
        self.assertEqual([hit for record in view["x"] for hit in record.get("hookHits", [])], [])


if __name__ == "__main__":
    unittest.main()
