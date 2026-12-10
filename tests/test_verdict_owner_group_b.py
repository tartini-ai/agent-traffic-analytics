"""The owner's group B options (judge-audit's README, "For the owner"), each one only weakening the agent evidence
it touches (when the judge is not sure, it calls no one an Agent): each option's own test, failing on the judge
before it.

    python3 -I -m unittest discover -s tests -p test_verdict_owner_group_b.py -v      (from the AgentCake folder)

- O6: env.auto.playwright-globals and env.auto.selenium-globals accept only the global names our recordings show and
  the documented ones (cake.js reports any name with Playwright in it, and Selenium's by patterns), so a site's own
  window.playwrightBiography makes no visitor an Agent; the Playwright reason names the globals found.
- O9 (b): env.ext.closed-shadow-host (the element Claude in Chrome adds, which an ordinary element can look like) is
  a name-only trace: it names Claude in Chrome when another layer found an agent and never counts toward a class, so
  a person with DevTools open (the protocol leak, another soft trace) becomes no Agent with it.
- O15 (b): when no User-Agent the uploads sent is one the page reported (a site's own code forwards them with its
  own, Go-http-client; or a script posts to collect itself), a tool anyone runs that only the uploads name is no
  claim, when it is the only tool named. With another tool named, the tools disagree as before; an agent product, a
  bot or a browser only the uploads name counts as before: taking those away could make an Agent of a session (a
  product's name keeps a page's tool claim from making an automated Agent). So this only takes claims away.
"""
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from verdict_cases import (AGENT_RUN, ANTIGRAVITY, CHATGPT_USER, CHROME_MAC, GOOGLEBOT, HEADLESS,  # noqa: E402
                           HUMAN_RUN, MANUS, behavior, evidence, hit, too_little)
import cake_home  # noqa: E402
from agentcake.detect import env_rules, verdict, verdict_text  # noqa: E402


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class UploadsUserAgentNotThePages(unittest.TestCase):
    def test_a_forwarders_user_agent_makes_no_agent(self):
        """The page reported Chrome; the uploads came with the site's forwarder's Go-http-client."""
        uas = {"page": [CHROME_MAC], "collector": ["Go-http-client/1.1"], "server": [CHROME_MAC]}
        found = verdict.decide(evidence(uas=uas, behavior_result=too_little()))
        self.assertEqual((found["class"], found["name"]), ("too_little_data", None))
        self.assertNotIn("name.ua-generic", [r["id"] for r in found["reasons"]])

    def test_the_page_and_the_server_half_still_claim(self):
        """A script's own User-Agent on the page and on its page request still names it, whatever the uploads say."""
        script = "python-requests/2.32.3"
        uas = {"page": [script], "collector": ["Go-http-client/1.1"], "server": [script]}
        found = verdict.decide(evidence(uas=uas, behavior_result=too_little()))
        self.assertEqual(found["class"], "agent")
        self.assertIn("name.ua-generic", [r["id"] for r in found["reasons"]])

    def test_uploads_with_the_pages_user_agent_still_claim(self):
        uas = {"page": [CHROME_MAC], "collector": [CHROME_MAC, "Python-urllib/3.12"], "server": []}
        found = verdict.decide(evidence(uas=uas, behavior_result=too_little()))
        self.assertEqual(found["class"], "agent")

    def test_uploads_alone_still_claim(self):
        """No page reported a User-Agent (a page left before its first snapshot): nothing to compare with."""
        uas = {"page": [], "collector": ["Python-urllib/3.12"], "server": []}
        found = verdict.decide(evidence(uas=uas, behavior_result=too_little()))
        self.assertEqual(found["class"], "agent")

    def test_the_uploads_tool_still_disagrees_with_a_tool_the_page_names(self):
        """The page says curl, the uploads Go-http-client: two tools, no name, as before."""
        uas = {"page": ["curl/8.2.1"], "collector": ["Go-http-client/1.1"], "server": []}
        found = verdict.decide(evidence(uas=uas, behavior_result=too_little()))
        self.assertEqual((found["class"], found["name"]), ("agent", None))

    def test_where_the_uploads_opposed_the_pages_claim_they_still_do(self):
        uas = {"page": [MANUS], "collector": [CHATGPT_USER], "server": []}
        found = verdict.decide(evidence(uas=uas, behavior_result=too_little()))
        self.assertEqual(found["name"], None)
        self.assertIn("name.disagree", [r["id"] for r in found["reasons"]])

    def test_a_product_only_the_uploads_name_still_keeps_a_pages_tool_from_making_an_automated_agent(self):
        """The page says HeadlessChrome, the uploads Manus, and a person's long run follows the agent's: Human + agent,
        as before (without the uploads' name the page's tool alone would make an automated Agent)."""
        uas = {"page": [HEADLESS], "collector": [MANUS], "server": []}
        found = verdict.decide(evidence(uas=uas, behavior_result=behavior("agent", AGENT_RUN, HUMAN_RUN)))
        self.assertEqual((found["class"], found["name"]), ("mixed", "manus"))

    def test_it_can_only_take_claims_away(self):
        """Every mix of User-Agents and behaviour, with and without an address, against the same judge with the
        uploads' tools always counted (as before): never a stronger class, a name only where there was the same one, no
        tool that was not there."""
        import itertools
        from agentcake.detect import verdict_identity
        rank = {"agent": 3, "mixed": 2, "bot": 1}
        tools = ("Python-urllib/3.12", "curl/8.7.1", "Go-http-client/1.1")
        pages = ([], [CHROME_MAC], [MANUS], [ANTIGRAVITY], [HEADLESS], ["curl/8.2.1"])
        uploads = [[], [CHROME_MAC], [MANUS], [CHATGPT_USER], [ANTIGRAVITY], [HEADLESS], [GOOGLEBOT],
                   *[[tool] for tool in tools], [CHROME_MAC, tools[0]]]
        servers = ([], [CHROME_MAC], [CHATGPT_USER], [GOOGLEBOT])
        results = (too_little(), behavior("agent", AGENT_RUN), behavior("human", HUMAN_RUN),
                   behavior("agent", AGENT_RUN, HUMAN_RUN))
        for page, collector, server, result, mode in itertools.product(pages, uploads, servers, results,
                                                                       ("server", "local")):
            case = evidence(mode=mode, uas={"page": page, "collector": collector, "server": server},
                            behavior_result=result)
            with mock.patch.object(verdict_identity, "_without_uploads_tools", lambda claims, *rest: claims):
                before, was = verdict.decide(case), verdict_identity.identify(case)
            now, found = verdict.decide(case), verdict_identity.identify(case)
            with self.subTest(page=page, collector=collector, server=server, behaviour=result["verdict"], mode=mode):
                self.assertLessEqual(rank.get(now["class"], 0), rank.get(before["class"], 0))
                self.assertIn(now["name"], (before["name"], None))
                self.assertLessEqual({e["id"] for e in found.generic}, {e["id"] for e in was.generic})


def page_hits(override):
    from test_env_rules import load_cases, merge
    found = env_rules.evaluate({"pages": [merge(load_cases()["page"], override)]}, env_rules.load_rules())
    return {hit.rule: hit for hit in found.hits}


def page_globals(**found):
    return {"auto": {"globals": found}}


class GlobalNamesExactly(unittest.TestCase):
    PLAYWRIGHT, SELENIUM = "env.auto.playwright-globals", "env.auto.selenium-globals"

    def test_a_sites_own_variable_with_playwright_in_its_name_holds_no_rule(self):
        self.assertNotIn(self.PLAYWRIGHT, page_hits(page_globals(playwright_globals=["playwrightBiography"])))

    def test_playwrights_own_globals_and_codexs_still_hold(self):
        for name in ("__pwInitScripts", "__playwright__binding__", "__playwright__binding__controller__",
                     "__codexPlaywrightInjected"):
            self.assertIn(self.PLAYWRIGHT, page_hits(page_globals(playwright_globals=[name])), name)

    def test_the_reason_names_the_globals_found(self):
        hit = page_hits(page_globals(playwright_globals=["playwrightBiography", "__codexPlaywrightInjected"]))[
            self.PLAYWRIGHT]
        said = verdict_text.env_reason(hit)
        self.assertIn("__codexPlaywrightInjected", said["detail"])
        self.assertNotIn("__pwInitScripts", said["detail"])
        self.assertNotIn("playwrightBiography", said["detail"])
        self.assertEqual(verdict_text.words(said), (said["text"], said["detail"]))

    def test_a_kept_reason_names_only_what_the_rule_accepts_now(self):
        """A verdict kept before (0.6.3's rule held on any name with Playwright in it): its words name only the globals
        the rule accepts now, and say no detail when it accepts none of them, whatever the kept value is."""
        kept = {"id": self.PLAYWRIGHT, "value": ["playwrightBiography", "__pwInitScripts"]}
        self.assertIn("__pwInitScripts", verdict_text.words(kept)[1])
        self.assertNotIn("playwrightBiography", verdict_text.words(kept)[1])
        for value in (["playwrightBiography"], [""], [], True, None, [7], "__pwInitScripts"):
            self.assertIsNone(verdict_text.words({"id": self.PLAYWRIGHT, "value": value})[1], value)

    def test_a_sites_own_variables_shaped_like_seleniums_hold_no_rule(self):
        for name in ("abc_cache_Array", "driverConfig", "$wdc_cache"):
            self.assertNotIn(self.SELENIUM, page_hits(page_globals(selenium_cdc=[name])), name)

    def test_botds_selenium_pattern_alone_holds_no_rule(self):
        """BotD's Selenium check reads a pattern (three letters, a word, Array, Promise or Symbol) a site's own variable
        can match; ChromeDriver's own names reach the rule through cake.js's list."""
        said = {"botd": {"detections": {"detectDistinctiveProperties": {"bot": True, "botKind": "selenium"}}}}
        self.assertNotIn(self.SELENIUM, page_hits(said))

    def test_chromedrivers_own_globals_still_hold(self):
        for name in ("cdc_adoQpoasnfa76pfcZLmcfl_Array", "cdc_adoQpoasnfa76pfcZLmcfl_Window",
                     "$cdc_asdjflasutopfhvcZLmcfl_", "__webdriver_evaluate"):
            self.assertIn(self.SELENIUM, page_hits(page_globals(selenium_cdc=[name])), name)
        said = {"botd": {"detections": {"detectDistinctiveProperties": {"bot": True, "botKind": "webdriver"}}}}
        self.assertIn(self.SELENIUM, page_hits(said))


class ClosedShadowHostNamesOnly(unittest.TestCase):
    TRACE, LEAK = "env.ext.closed-shadow-host", "env.auto.cdp-runtime-leak"

    def test_beside_devtools_open_it_makes_no_agent(self):
        hits = [hit(self.TRACE), hit(self.LEAK)]
        found = verdict.decide(evidence(mode="local", hits=hits, behavior_result=too_little()))
        self.assertNotEqual(found["class"], "agent")
        self.assertIn(self.TRACE, [r["id"] for r in found["reasons"]])

    def test_alone_it_says_nothing_of_the_class(self):
        found = verdict.decide(evidence(mode="local", hits=[hit(self.TRACE)], behavior_result=too_little()))
        self.assertEqual(found["class"], "too_little_data")
        self.assertEqual(found["layers"]["environment"]["state"], "no_hit")

    def test_it_names_claude_in_chrome_when_behaviour_found_an_agent(self):
        found = verdict.decide(evidence(mode="local", hits=[hit(self.TRACE)],
                                        behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual((found["class"], found["name"], found["name_method"]), ("agent", "claude-chrome",
                                                                                "extension-trace"))


if __name__ == "__main__":
    unittest.main()
