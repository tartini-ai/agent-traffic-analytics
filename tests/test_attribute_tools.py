"""Which automation tool an automated browser is named after (agentcake.detect.attribute, level 5), through the whole
verdict.

    python3 -I -m unittest discover -s tests -v      (from the repository root)

A tool is named from its own trace (its globals, the frames the DOM-lookup watch sees), its User-Agent token, or, when
nothing else points to a name and a hard trace shows the browser is automated, the page size it gives by default
(a weak trace that changes no class). Its reason says that an AI tool or a script may run it, in place of the sentence
that no tool shows. Tools that disagree name none, and no later tool evidence names one then.
"""
import os, re, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from verdict_cases import (AGENT_RUN, AUTOMATION_HITS, CHROME_LINUX, GOOGLEBOT, HEADLESS, HUMAN_RUN,  # noqa: E402
                           behavior, evidence, hit, too_little, verified)
import cake_home  # noqa: E402
from agentcake.detect import verdict, verdict_text  # noqa: E402

NO_NAME = re.compile(r"no name|without a name|isn't named|gets no name", re.IGNORECASE)  # a reason saying none is shown


def ids(result):
    return [r["id"] for r in result["reasons"]]


def naming(result):
    return result["name"], result["name_certainty"], result["category"]


AI_OR_SCRIPT = "This can be an AI tool working for a human or a script."


def tool_words(result):
    """The text and detail of the reason that names an automation tool."""
    return verdict_text.words(next(r for r in result["reasons"] if r["id"] == "name.tool"))


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class AutomatedBrowsers(unittest.TestCase):
    def test_tool_named_by_its_own_globals(self):
        for rule, tool, shown in (("env.auto.playwright-globals", "playwright", "Playwright"),
                                  ("env.auto.puppeteer-globals", "puppeteer", "Puppeteer"),
                                  ("env.auto.selenium-globals", "selenium", "Selenium")):
            with self.subTest(tool):
                result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"), hit(rule)],
                                                 behavior_result=behavior("agent", AGENT_RUN)))
                self.assertEqual((result["row"], naming(result)), ("automated", (tool, "likely", None)))
                self.assertEqual(result["judging"], "agent_automated")
                # the tool's reason says what drives the browser and who may run it: no sentence says no tool shows
                self.assertEqual(tool_words(result)[0], f"The automation tool is {shown}. {AI_OR_SCRIPT}")
                self.assertNotIn("env.automated", ids(result))

    def test_the_dom_watch_names_a_tool_only_from_its_own_frame(self):
        watch = hit("env.auto.main-world-eval-stack")
        for frame, tool in ((None, None), ("env.auto.puppeteer-eval-stack", "puppeteer"),
                            ("env.auto.playwright-eval-stack", "playwright")):
            with self.subTest(frame):
                result = verdict.decide(evidence(mode="local", hits=[watch] + ([hit(frame)] if frame else []),
                                                 behavior_result=behavior("agent", AGENT_RUN)))
                self.assertEqual((result["class"], result["row"], result["name"]), ("agent", "automated", tool))
                self.assertIn("name.tool" if tool else "env.automated", ids(result))

    def test_a_default_size_names_no_tool_when_the_name_layer_points_to_a_name(self):
        size = hit("env.auto.playwright-default-screen")
        cases = {"user-agent tools in conflict": dict(uas=CHROME_LINUX + " Playwright/1.0 Puppeteer/24.0"),
                 "an impersonated crawler": dict(uas=GOOGLEBOT),
                 "a product's cloud browser with no brand list": dict(hits=[hit("env.cloud.password-manager")])}
        for label, case in cases.items():
            with self.subTest(label):
                extra = case.pop("hits", [])
                result = verdict.decide(evidence(hits=[hit("env.auto.webdriver"), size] + extra,
                                                 behavior_result=too_little(), **case))
                self.assertNotEqual(result["name"], "playwright")
                self.assertNotIn("tool-default", [c["method"] for c in result["candidates"]] + [result["name_method"]])

    def test_a_default_size_names_no_tool_while_an_agent_product_s_indicator_was_on_the_page(self):
        result_of_behavior = behavior("agent", AGENT_RUN)
        result_of_behavior["timeline"]["marks"] = [{"marker": "stagehand.overlay", "product": "stagehand",
                                                    "kind": "indicator", "from": 0, "to": 60}]
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"),
                                                             hit("env.auto.playwright-default-screen")],
                                         behavior_result=result_of_behavior))
        self.assertIsNone(result["name"])

    def test_a_default_size_names_no_tool_beside_an_indicator_the_behaviour_model_did_not_read(self):
        """Too few actions for the behaviour model, so no timeline holds the indicator's span: the page recorded it
        all the same (evidence marks), and a default size names no tool beside it either."""
        span = {"marker": "stagehand.overlay", "product": "stagehand", "kind": "indicator", "from": 0, "to": 60}
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"),
                                                             hit("env.auto.playwright-default-screen")],
                                         behavior_result=too_little(), marks=[span]))
        self.assertEqual((result["row"], result["name"]), ("automated", None))

    def test_a_default_size_needs_a_hard_automation_trace(self):
        # soft traces that count together put the session in the Automated browser row, but a default size then
        # names no tool; nor does it when the row rests on an impersonated name alone
        soft = [hit("env.auto.cdp-runtime-leak"), hit("env.auto.cdp-binding-globals")]
        cases = {"two soft traces": evidence(mode="local", hits=soft + [hit("env.auto.puppeteer-default-viewport")],
                                             behavior_result=behavior("agent", AGENT_RUN)),
                 "an impersonated name": evidence(uas=GOOGLEBOT, hits=[hit("env.auto.puppeteer-default-viewport")],
                                                  behavior_result=too_little())}
        for label, case in cases.items():
            with self.subTest(label):
                result = verdict.decide(case)
                self.assertEqual((result["row"], result["name"]), ("automated", None))

    def test_a_default_size_names_no_tool_beside_a_trace_of_a_tool_the_lists_dont_name(self):
        # the watch's automation frame it can't name (no stack text kept), Sequentum's own trace: another tool is here
        for trace in ("env.auto.main-world-eval-stack", "env.auto.sequentum"):
            with self.subTest(trace):
                result = verdict.decide(evidence(mode="local", hits=[hit(trace), hit("env.auto.playwright-default-screen")],
                                                 behavior_result=too_little()))
                self.assertEqual(naming(result), (None, None, "automated"))

    def test_two_tools_default_sizes_name_none_and_say_nothing_of_the_visitor(self):
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"),
                                                             hit("env.auto.playwright-default-screen", pages=(0,)),
                                                             hit("env.auto.puppeteer-default-viewport", pages=(1,))],
                                         behavior_result=too_little()))
        self.assertEqual(naming(result), (None, None, "automated"))
        self.assertNotIn("name.disagree", ids(result))  # the visitor reported neither name

    def test_no_later_tool_evidence_names_once_the_tools_own_traces_disagree(self):
        result = verdict.decide(evidence(mode="local", uas=CHROME_LINUX + " Selenium/4.27",
                                         hits=[hit("env.auto.webdriver"), hit("env.auto.playwright-globals"),
                                               hit("env.auto.puppeteer-eval-stack")],
                                         behavior_result=too_little()))
        self.assertEqual(naming(result), (None, None, "automated"))
        self.assertIn("name.disagree", ids(result))

    def test_playwright_default_screen_names_only_a_browser_other_traces_show_is_automated(self):
        screen = hit("env.auto.playwright-default-screen")
        named = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"), screen],
                                        behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual((named["class"], named["row"], naming(named)),
                         ("agent", "automated", ("playwright", "likely", None)))
        text, detail = tool_words(named)
        self.assertEqual(text, f"The automation tool is Playwright. {AI_OR_SCRIPT}")
        self.assertIn(verdict_text.reasons()["methods"]["tool-default"], detail)  # says it is the default size
        self.assertNotIn("env.automated", ids(named))
        for result_of_behavior in (behavior("agent", AGENT_RUN), behavior("human", HUMAN_RUN), too_little()):
            with self.subTest(result_of_behavior["verdict"]):  # alone, the screen changes nothing and names no one
                alone = verdict.decide(evidence(mode="local", hits=[screen], behavior_result=result_of_behavior))
                without = verdict.decide(evidence(mode="local", behavior_result=result_of_behavior))
                self.assertEqual((alone["class"], alone["row"], naming(alone)),
                                 (without["class"], without["row"], naming(without)))
                self.assertNotIn("playwright", [c["name"] for c in alone["candidates"]])
                self.assertNotIn("env.auto.playwright-default-screen", ids(alone))  # nor is it a reason there

    def test_puppeteer_default_viewport_names_only_a_browser_other_traces_show_is_automated(self):
        page = hit("env.auto.puppeteer-default-viewport")
        named = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"), page],
                                        behavior_result=too_little()))
        self.assertEqual((named["class"], named["row"], naming(named)),
                         ("agent", "automated", ("puppeteer", "likely", None)))
        self.assertEqual(tool_words(named)[0], f"The automation tool is Puppeteer. {AI_OR_SCRIPT}")
        for result_of_behavior in (behavior("agent", AGENT_RUN), behavior("human", HUMAN_RUN)):
            with self.subTest(result_of_behavior["verdict"]):  # alone, the page size changes nothing and names no one
                alone = verdict.decide(evidence(mode="local", hits=[page], behavior_result=result_of_behavior))
                without = verdict.decide(evidence(mode="local", behavior_result=result_of_behavior))
                self.assertEqual((alone["class"], alone["row"], naming(alone)),
                                 (without["class"], without["row"], naming(without)))

    def test_a_default_size_names_no_tool_when_the_tools_own_traces_disagree(self):
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"), hit("env.auto.puppeteer-globals"),
                                                             hit("env.auto.playwright-globals"),
                                                             hit("env.auto.puppeteer-default-viewport")],
                                         behavior_result=too_little()))
        self.assertEqual(naming(result), (None, None, "automated"))
        self.assertIn("name.disagree", ids(result))

    def test_no_sentence_says_no_tool_shows_when_a_tool_trace_is_outranked_by_a_product(self):
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"), hit("env.auto.puppeteer-globals"),
                                                             hit("env.product.cloudflare-browser-run")],
                                         behavior_result=too_little()))
        self.assertEqual(result["name"], "cloudflare-browser-run")
        self.assertIn("name.outranked", ids(result))
        self.assertNotIn("env.automated", ids(result))

    def test_a_tool_s_own_trace_names_it_and_the_default_screen_is_not_weighed(self):
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"), hit("env.auto.puppeteer-globals"),
                                                             hit("env.auto.playwright-default-screen")],
                                         behavior_result=too_little()))
        self.assertEqual(naming(result), ("puppeteer", "likely", None))
        self.assertNotIn("name.outranked", ids(result))  # a default size names only when nothing else points to a name
        self.assertNotIn("playwright", [c["name"] for c in result["candidates"]])  # nor is it a candidate then
        self.assertNotIn("env.auto.playwright-default-screen", ids(result))  # nor a reason

    def test_a_tool_s_trace_is_its_first_candidate_before_its_default_size(self):
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"), hit("env.auto.playwright-globals"),
                                                             hit("env.auto.playwright-default-screen")],
                                         behavior_result=too_little()))
        methods = [c["method"] for c in result["candidates"] if c["name"] == "playwright"]
        self.assertEqual(methods, ["automation-trace"])  # the labels table keeps one row per name and layer

    def test_tool_named_by_its_user_agent_token(self):
        ua = CHROME_LINUX + " Puppeteer/24.0"
        result = verdict.decide(evidence(mode="local", uas=ua, hits=[hit("env.auto.webdriver")],
                                         behavior_result=too_little()))
        self.assertEqual(naming(result), ("puppeteer", "likely", None))

    def test_headless_chrome_is_no_tool_name(self):
        result = verdict.decide(evidence(mode="local", uas=HEADLESS, hits=[hit(r) for r in AUTOMATION_HITS],
                                         behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual(naming(result), (None, None, "automated"))
        self.assertIn("env.automated", ids(result))  # no tool is named: the sentence says the tool doesn't show

    def test_no_reason_says_there_is_no_name_when_another_method_names_the_visit(self):
        # names that conflict, disagree or were impersonated count for nothing, but a method of another priority
        # may still name the visit: then no reason on its page may say that the visit has no name
        conflict = CHROME_LINUX + " Manus-User/1.0 ChatGPT-User/1.0"  # two product names at once
        cases = {"user-agent names in conflict, a verified signature":
                 evidence(uas=conflict, signatures={"collector": verified("chatgpt.com")},
                          behavior_result=behavior("agent", AGENT_RUN)),
                 "product rules that disagree, a verified signature":
                 evidence(uas=CHROME_LINUX, hits=[hit("env.product.muse"), hit("env.product.instinct")],
                          signatures={"collector": verified("chatgpt.com")}, behavior_result=behavior("agent", AGENT_RUN)),
                 "an impersonated crawler's name, a product rule":
                 evidence(uas=GOOGLEBOT, hits=[hit("env.product.muse")], behavior_result=behavior("agent", AGENT_RUN))}
        for label, case in cases.items():
            with self.subTest(label):
                result = verdict.decide(case)
                said = [verdict_text.words(r)[0] for r in result["reasons"]]
                self.assertIsNotNone(result["name"])
                self.assertEqual([text for text in said if NO_NAME.search(text)], [])

    def test_tools_that_disagree_name_none(self):
        result = verdict.decide(evidence(mode="local", hits=[hit("env.auto.webdriver"),
                                                             hit("env.auto.playwright-globals"),
                                                             hit("env.auto.puppeteer-globals")],
                                         behavior_result=too_little()))
        self.assertEqual(naming(result), (None, None, "automated"))
        self.assertIn("name.disagree", ids(result))


if __name__ == "__main__":
    unittest.main()
