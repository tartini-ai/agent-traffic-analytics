"""Rule 0 of the verdict (agentcake/detect/verdict_exclusion.py): a page requested in advance is no visit yet. A
prefetch's or a prerender's server half is not used, its page half counts, and so it is for a page that itself says it
was requested in advance; a page prerendered and never shown is left out, and a session with no page left is no visit.
A hit that held on a page left out and on one that counts quotes the one that counts, and the prefetch reason quotes
the whole Sec-Purpose.

    python3 -I -m unittest discover -s tests -p "test_verdict_exclusion.py" -v      (from the repository root)
"""
import dataclasses, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from verdict_cases import HUMAN_RUN, T0, S, behavior, evidence, hit  # noqa: E402
import cake_home  # noqa: E402
from agentcake.detect import env_rules, verdict, verdict_exclusion  # noqa: E402


def ids(result):
    return [r["id"] for r in result["reasons"]]


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class Exclusion(unittest.TestCase):
    """Rule 0: a prefetch or prerender is not a visit."""

    def test_prefetched_page_drops_its_server_half(self):
        result = verdict.decide(evidence(hits=[hit("env.ext.cross-site-landing")], pages=[{"t": T0, "sp": "prefetch"}],
                                         behavior_result=behavior("human", HUMAN_RUN)))
        self.assertNotIn("env.ext.cross-site-landing", ids(result))
        self.assertIn("exclude.prefetch", ids(result))
        self.assertEqual(result["class"], "human")

    def test_prerender_is_read_from_sec_purpose_parameters(self):
        result = verdict.decide(evidence(hits=[hit("env.auto.headless-ua-server")],
                                         pages=[{"t": T0, "sp": "prefetch;prerender"}],
                                         behavior_result=behavior("human", HUMAN_RUN)))
        self.assertNotIn("env.auto.headless-ua-server", ids(result))
        self.assertEqual(result["class"], "human")

    def test_the_prefetch_reason_quotes_the_whole_sec_purpose(self):
        """prefetch;prerender is a prerender, and the reason says the header as the request sent it."""
        result = verdict.decide(evidence(pages=[{"t": T0, "sp": "prefetch;prerender"}],
                                         behavior_result=behavior("human", HUMAN_RUN)))
        reason = next(r for r in result["reasons"] if r["id"] == "exclude.prefetch")
        self.assertEqual((reason["value"], reason["facts"]["purpose"]), ("prefetch;prerender", "prerender"))
        self.assertIn("Sec-Purpose: prefetch;prerender.", reason["detail"])

    def test_a_page_that_says_it_was_requested_in_advance_drops_its_server_half(self):
        """Its request says no Sec-Purpose, but the page says it was prerendered or that a prefetch delivered it
        (agentcake/evidence.py's in_advance, given only to a page with server data): rule 0 uses none of its server
        half, with a reason of its own; its page half counts."""
        for purpose in ("prerender", "prefetch"):
            with self.subTest(purpose):
                result = verdict.decide(evidence(hits=[hit("env.auto.headless-ua-server")],
                                                 pages=[{"t": T0, "sp": None, "in_advance": purpose}],
                                                 behavior_result=behavior("human", HUMAN_RUN)))
                self.assertNotIn("env.auto.headless-ua-server", ids(result))
                reason = next(r for r in result["reasons"] if r["id"] == "exclude.prefetch-page")
                self.assertEqual((reason["source"], reason["value"], reason["facts"]),
                                 ("page", purpose, {"page": 1, "purpose": purpose}))
                self.assertNotIn("exclude.prefetch", ids(result))
                self.assertEqual(result["class"], "human")
        page_half = verdict.decide(evidence(hits=[hit("env.auto.webdriver")],
                                            pages=[{"t": T0, "in_advance": "prefetch"}],
                                            behavior_result=behavior("human", HUMAN_RUN)))
        self.assertEqual((page_half["class"], page_half["row"]), ("agent", "automated"))

    def test_the_requests_sec_purpose_is_the_reason_when_both_say_so_and_other_reports_are_none(self):
        both = verdict.exclusion([{"t": T0, "sp": "prefetch;prerender", "in_advance": "prerender"}],
                                 verdict.load_settings())
        self.assertEqual((both[1], [r["id"] for r in both[2]]), ({0}, ["exclude.prefetch"]))
        for other in ("", "navigational-prefetch", None, True):
            with self.subTest(other):
                self.assertEqual(verdict.exclusion([{"t": T0, "in_advance": other}], verdict.load_settings()),
                                 (set(), set(), []))

    def test_a_page_whose_reports_disagree_drops_its_server_half_with_a_reason_of_its_own(self):
        """evidence.py's in_advance "unsure": the page's own reports disagree on whether a prefetch delivered it. Its
        server half is not used, under a reason that says so, not the definite exclude.prefetch-page."""
        pages = [{"t": T0, "in_advance": "unsure"}, {"t": T0 + 5 * S}]
        dropped, no_server, reasons = verdict.exclusion(pages, verdict.load_settings())
        self.assertEqual((dropped, no_server), (set(), {0}))
        self.assertEqual([(r["id"], r["source"], r["facts"]) for r in reasons],
                         [("exclude.prefetch-unsure", "page", {"page": 1})])

    def test_page_half_of_a_prefetched_page_still_counts(self):
        result = verdict.decide(evidence(hits=[hit("env.auto.webdriver")], pages=[{"t": T0, "sp": "prefetch"}],
                                         behavior_result=behavior("human", HUMAN_RUN)))
        self.assertEqual((result["class"], result["row"]), ("agent", "automated"))

    def test_page_prerendered_and_never_shown_is_left_out(self):
        pages = [{"t": T0}, {"t": T0 + 5 * S, "prerendered": True, "shown": False}]
        result = verdict.decide(evidence(hits=[hit("env.auto.webdriver", pages=(1,))], pages=pages,
                                         behavior_result=behavior("human", HUMAN_RUN)))
        self.assertNotIn("env.auto.webdriver", ids(result))
        self.assertIn("exclude.never-shown", ids(result))
        self.assertEqual(result["class"], "human")

    def test_a_hit_quotes_what_it_matched_on_the_first_page_that_counts(self):
        """A hit that held on a prefetched page and on one that counts quotes the one that counts; a hit made without
        its pages' values keeps its own."""
        pages = [{"t": T0, "sp": "prefetch"}, {"t": T0 + 5 * S}, {"t": T0 + 9 * S}]
        held = dataclasses.replace(hit("env.auto.headless-ua-server", pages=(0, 1, 2), value="v1"),
                                   values=("v1", "v2", "v3"))
        for found, value in ((held, "v2"), (hit("env.auto.headless-ua-server", pages=(0, 1, 2), value="v1"), "v1")):
            with self.subTest(values=found.values):
                result = verdict.decide(evidence(hits=[found], pages=pages,
                                                 behavior_result=behavior("human", HUMAN_RUN)))
                reason = next(r for r in result["reasons"] if r["id"] == "env.auto.headless-ua-server")
                self.assertEqual((reason["value"], reason["pages"]), (value, [1, 2]))

    def test_a_page_hit_on_no_page_counts_nothing(self):
        """A page rule's hit that holds on no page at all (pages=()) is no hit: it gives no reason and no verdict."""
        pages = [{"t": T0}]
        empty = dataclasses.replace(hit("env.auto.headless-ua-server", pages=(), value="HeadlessChrome/148"), values=())
        self.assertEqual(verdict_exclusion.usable_hits([empty], set(), set()), [])
        result = verdict.decide(evidence(hits=[empty], pages=pages, behavior_result=behavior("human", HUMAN_RUN)))
        self.assertNotIn("env.auto.headless-ua-server", [r["id"] for r in result["reasons"]])

    def test_values_that_do_not_say_what_the_page_left_matched_give_no_quote(self):
        """Two pages, one value: which page matched it is not known, so when page 0 is left out the hit stays on page
        1 without quoting what page 0 may have shown."""
        pages = [{"t": T0, "sp": "prefetch"}, {"t": T0 + 5 * S}]
        unsure = dataclasses.replace(hit("env.auto.headless-ua-server", pages=(0, 1), value="HeadlessChrome/148"),
                                     values=("HeadlessChrome/148",))
        (kept,) = verdict_exclusion.usable_hits([unsure], set(), {0})
        self.assertEqual((kept.pages, kept.value, kept.values), ((1,), None, None))
        # the first page stays and only a later one goes: a hit's own value is its first page's (env_rules)
        (kept,) = verdict_exclusion.usable_hits([unsure], set(), {1})
        self.assertEqual((kept.pages, kept.value, kept.values), ((0,), "HeadlessChrome/148", None))

    def test_the_environment_layer_keeps_the_value_a_page_rule_matched_on_each_page(self):
        """The hit's value is the first page's; values keeps every page's, for rule 0 to quote a page that counts, and
        two hits that differ only there are equal."""
        pages = [{"nav": {"headers": {"user-agent": f"Mozilla/5.0 HeadlessChrome/{v}.0.0.0"}}} for v in (148, 149)]
        found = next(h for h in env_rules.evaluate({"pages": pages}).hits if h.rule == "env.auto.headless-ua-server")
        self.assertEqual((found.pages, found.value), ((0, 1), found.values[0]))
        self.assertEqual([("148" in str(value), "149" in str(value)) for value in found.values],
                         [(True, False), (False, True)])
        self.assertEqual(dataclasses.replace(found, values=None), found)

    def test_no_page_left_is_not_a_visit(self):
        pages = [{"t": T0, "prerendered": True, "shown": False}]
        result = verdict.decide(evidence(hits=[hit("env.auto.webdriver")], pages=pages))
        self.assertEqual(result["class"], "excluded")
        self.assertIn("exclude.all", ids(result))
        self.assertIsNone(result["confidence"])


class TheRuleAlone(unittest.TestCase):
    """Rule 0's own functions, on what the whole sessions above leave out: a prerendered page that was shown, a
    Sec-Purpose in any case, with spaces or as a list, a purpose that is none of the rule's, a session-wide hit, and a
    hit on pages some of which are left out."""

    @staticmethod
    def excluded(*pages):
        return verdict_exclusion.exclusion(list(pages), verdict.load_settings())

    def test_a_page_prerendered_then_shown_counts(self):
        self.assertEqual(self.excluded({"t": 1, "prerendered": True, "shown": True}), (set(), set(), []))

    def test_sec_purpose_is_read_in_any_case_with_spaces_and_as_a_list(self):
        for purpose, said in (("prefetch", "prefetch"), (" Prefetch ", "prefetch"), ("prefetch;prerender", "prerender"),
                              ("prefetch, prerender", "prerender")):
            with self.subTest(purpose=purpose):
                dropped, no_server, reasons = self.excluded({"t": 1}, {"t": 2, "sp": purpose})
                self.assertEqual((dropped, no_server), (set(), {1}))
                self.assertEqual([(r["id"], r["source"]) for r in reasons], [("exclude.prefetch", "server")])
                self.assertEqual(reasons[0]["facts"], {"page": 2, "purpose": said})

    def test_any_other_purpose_counts(self):
        self.assertEqual(self.excluded({"t": 1, "sp": "anything"}, {"t": 2, "sp": None}), (set(), set(), []))

    def test_a_session_wide_hit_stays(self):
        found = hit("env.auto.headless-ua-collector")
        self.assertEqual(verdict_exclusion.usable_hits([found], {0}, {0}), [found])

    def test_a_hit_holds_only_on_the_pages_left(self):
        found = hit("env.auto.webdriver", pages=(0, 1, 2))
        [kept] = verdict_exclusion.usable_hits([found], {1}, set())
        self.assertEqual(kept.pages, (0, 2))
        self.assertEqual(verdict_exclusion.usable_hits([hit("env.auto.webdriver", pages=(1,))], {1}, set()), [])


if __name__ == "__main__":
    unittest.main()
