"""Name-only traces (agentcake/detect/attribute.py name_only(): weak rules that suggest a product). They name an agent
that the other layers found when no other evidence finds a name, agreeing or not; they never change a class, and never
replace, clear or dispute another level's name (they are then only listed among the reasons).

    python3 -I -m unittest discover -s tests -p test_verdict_name_only.py -v      (from the repository root)

env.ext.closed-shadow-host (the attribute-less element Claude in Chrome adds, which an ordinary element can look like)
is one too since 0.6.4 (the owner's O9 (b)): beside the DevTools-protocol leak it made a person an Agent.

env.ext.muse-overlay-host: while it acts, Muse's Chrome extension adds one element under <html>, a random two-part
uppercase tag with the popover and style attributes (a full-page overlay that takes no clicks; 3 of 3 recorded runs,
test shop 2026-11-26; never in the other data sets). A person with DevTools open has the DevTools-protocol leak, and a
page script could add a look-alike element: neither may make an agent. A name from a trace is no strong name, so
verdict.json "mixed" "handoff_only" (Muse's own cloud browser, where a person can only take over) does not apply: in the
person's own Chrome a human-looking stretch stays the person's.
"""
import itertools, json, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from verdict_cases import (AGENT_RUN, CHATGPT_USER, HUMAN_RUN, MANUS, behavior, evidence, hit, run,  # noqa: E402
                           too_little)
import cake_home  # noqa: E402
from agentcake.api import reasons as shown_reasons  # noqa: E402
from agentcake.detect import verdict, verdict_text  # noqa: E402

OVERLAY = "env.ext.muse-overlay-host"
CLAUDE_TRACE = "env.ext.closed-shadow-host"  # weak, suggests claude-chrome
NAME_ONLY = (OVERLAY, "env.cloud.instinct-computer", CLAUDE_TRACE)  # Muse's overlay, Instinct's computer, Claude's host
CLOUD = "env.cloud.linux-swiftshader"  # soft: Linux, Chrome 139+ and SwiftShader
DEVTOOLS = "env.auto.cdp-runtime-leak"  # soft: a person with DevTools open has it too
PLAYWRIGHT = "env.auto.playwright-globals"  # hard, names playwright
TAKEOVER = (AGENT_RUN, run("human", 61, 120, 15, 0.08))  # the agent acts, then a person acts
NAMING = ("name", "display_name", "operator", "kind", "name_certainty", "name_method", "category", "form", "candidates",
          "reasons")  # what a name-only trace may change; every other key of a verdict stays as it was


def ids(result):
    return [r["id"] for r in result["reasons"]]


def outranked(result):
    return [r for r in result["reasons"] if r["id"] == "name.outranked"]


def without_handoffs(result):
    """The same behaviour with no hand-off on its timeline."""
    return dict(result, timeline=dict(result["timeline"], handoffs=[]))


def decided(hits, behavior_result):
    return verdict.decide(evidence(hits=[hit(rule) for rule in hits], behavior_result=behavior_result))


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class NamesAnAgentFoundOtherwise(unittest.TestCase):
    def test_with_agent_behaviour_the_overlay_names_muse_as_likely(self):
        result = decided([OVERLAY], behavior("agent", AGENT_RUN))
        self.assertEqual((result["class"], result["name"], result["name_certainty"], result["name_method"]),
                         ("agent", "muse", "likely", "extension-trace"))
        self.assertIn("name.from-trace", ids(result))
        self.assertIn(OVERLAY, ids(result))
        said = next(r for r in result["reasons"] if r["id"] == "name.from-trace")
        self.assertEqual((said["text"], said["detail"].split(". ")[0]),
                         ("This visit is likely from Muse.", "AgentCake has seen this trace from Muse"))

    def test_the_session_page_says_why_the_overlay_named_muse(self):
        """The environment layer finds no agent (the overlay is weak), and the page shows a layer only the reasons that
        agree with its conclusion: the naming reason, in no side's tone, still says there why the agent is Muse."""
        result = decided([OVERLAY], behavior("agent", AGENT_RUN))
        said = next(r for r in result["reasons"] if r["id"] == "name.from-trace")
        self.assertEqual(said["tone"], verdict_text.NO_TONE)
        page = shown_reasons.layers(json.dumps(result["layers"]), json.dumps(result["reasons"]))
        environment = next(layer for layer in page if layer["layer"] == "environment")
        self.assertEqual(environment["state"], "no_hit")
        self.assertIn("This visit is likely from Muse.", [found["text"] for found in environment["reasons"]])

    def test_claude_in_chromes_own_trace_names_an_agent_found_otherwise(self):
        """Claude in Chrome's own trace is name-only too: it names the agent behaviour found, its naming reason in no
        side's tone, and the environment layer finds no agent."""
        result = decided([CLAUDE_TRACE], behavior("agent", AGENT_RUN))
        said = next(r for r in result["reasons"] if r["id"] == "name.from-trace")
        self.assertEqual((result["name"], said["tone"]), ("claude-chrome", verdict_text.NO_TONE))
        self.assertEqual(result["layers"]["environment"]["state"], "no_hit")

    def test_it_says_the_form_muse_acted_in(self):
        """The overlay's rule says Muse acted as a browser extension; Muse's cloud-browser rule, as a cloud browser."""
        extension = decided([OVERLAY], behavior("agent", AGENT_RUN))
        cloud = decided(["env.product.muse"], behavior("agent", AGENT_RUN))
        self.assertEqual((extension["form"], cloud["form"]), ("extension", "cloud_browser"))
        self.assertEqual(verdict_text.agent_label(extension), "Muse · Browser extension")
        self.assertEqual(verdict_text.agent_label(cloud), "Muse · Cloud browser")

    def test_a_person_taking_over_in_their_own_chrome_stays_human_and_agent(self):
        """No hand-off on the timeline: Muse's cloud browser would be an Agent (handoff_only), its extension is not."""
        result = decided([OVERLAY], without_handoffs(behavior("agent", *TAKEOVER)))
        self.assertEqual((result["class"], result["name"]), ("mixed", "muse"))
        cloud = decided(["env.product.muse"], without_handoffs(behavior("agent", *TAKEOVER)))
        self.assertEqual((cloud["class"], cloud["name"]), ("agent", "muse"))  # the cloud browser's rule, for contrast


class NeverReplacesAnotherName(unittest.TestCase):
    def test_a_tools_own_trace_keeps_its_name(self):
        result = decided([PLAYWRIGHT, OVERLAY], behavior("agent", AGENT_RUN))
        self.assertEqual((result["name"], result["name_method"]), ("playwright", "automation-trace"))
        self.assertEqual(outranked(result), [])
        self.assertIn(OVERLAY, ids(result))

    def test_two_name_only_traces_that_point_two_ways_name_nobody(self):
        result = decided([CLAUDE_TRACE, OVERLAY], behavior("agent", AGENT_RUN))
        self.assertEqual((result["class"], result["name"]), ("agent", None))
        self.assertEqual((outranked(result), ids(result).count("name.disagree")), ([], 1))

    def test_declarations_that_disagree_still_name_nobody(self):
        uas = {"page": [MANUS], "collector": [MANUS], "server": [CHATGPT_USER]}
        for rule in NAME_ONLY:
            with self.subTest(rule=rule):
                result = verdict.decide(evidence(mode="local", uas=uas, hits=[hit(rule)],
                                                 behavior_result=behavior("agent", AGENT_RUN)))
                self.assertEqual((result["class"], result["name"]), ("agent", None))
                self.assertIn("name.disagree", ids(result))

    def test_a_user_agent_that_names_two_products_still_names_nobody(self):
        """One User-Agent with two products' tokens (name.ua-conflict): the name layer points to names, so no trace
        below names one."""
        ua = MANUS + " ChatGPT-User/1.0"
        result = verdict.decide(evidence(mode="local", uas=ua, hits=[hit(OVERLAY)],
                                         behavior_result=behavior("agent", AGENT_RUN)))
        self.assertIn("name.ua-conflict", ids(result))
        self.assertIsNone(result["name"])

    def test_a_tools_defaults_and_the_overlay_name_neither(self):
        """An automated browser (webdriver) with Playwright's default screen and the overlay: both are weak and point
        to different products, so neither names it (a tool's defaults name only when nothing points elsewhere)."""
        for default in ("env.auto.playwright-default-screen", "env.auto.puppeteer-default-viewport"):
            with self.subTest(default):
                alone = decided(["env.auto.webdriver", default], behavior("agent", AGENT_RUN))
                self.assertIsNotNone(alone["name"])  # the tool's defaults name it when nothing points elsewhere
                result = decided(["env.auto.webdriver", default, OVERLAY], behavior("agent", AGENT_RUN))
                self.assertEqual((result["class"], result["row"], result["name"]), ("agent", "automated", None))

    def test_a_tools_defaults_and_instincts_machine_name_neither(self):
        """Instinct's cloud computer is an agent product's trace too: beside it a tool's defaults name no tool."""
        for default in ("env.auto.playwright-default-screen", "env.auto.puppeteer-default-viewport"):
            with self.subTest(default):
                result = decided(["env.auto.webdriver", default, "env.cloud.instinct-computer"],
                                 behavior("agent", AGENT_RUN))
                self.assertEqual((result["class"], result["row"], result["name"]), ("agent", "automated", None))

    def test_a_name_from_the_overlay_leaves_no_sentence_that_no_tool_shows(self):
        """Agent behaviour backs the DevTools-protocol leak (an automated browser) and the overlay names Muse: the page
        shows Muse's row, and no reason says the browser doesn't show which tool (Codex review, round 6)."""
        result = decided([DEVTOOLS, OVERLAY], behavior("agent", AGENT_RUN))
        self.assertEqual(result["name"], "muse")
        self.assertNotIn("env.automated", [r["id"] for r in result["reasons"]])

    def test_product_rules_that_disagree_still_name_nobody(self):
        result = decided(["env.product.muse", "env.product.grok-bot-password-manager", OVERLAY],
                         behavior("agent", AGENT_RUN))
        self.assertEqual((result["class"], result["name"]), ("agent", None))
        self.assertIn("name.disagree", ids(result))


class NeverDecidesAClass(unittest.TestCase):
    def test_alone_with_human_behaviour_it_is_a_human_with_no_name(self):
        result = decided([OVERLAY], behavior("human", HUMAN_RUN))
        self.assertEqual((result["class"], result["name"]), ("human", None))

    def test_beside_another_soft_trace_it_backs_nothing(self):
        """DevTools open: the leak alone leaves a person Human; the overlay beside it must not make an agent."""
        result = decided([OVERLAY, DEVTOOLS], behavior("human", HUMAN_RUN))
        self.assertEqual((result["class"], result["name"]), ("human", None))

    def test_only_an_unnamed_agent_gains_a_name(self):
        """Every behaviour and trace mix: with a name-only trace, everything but the naming is as it was (class,
        confidence, percent, layers, timeline), and the name changes only from none to the product it suggests. The
        Agent row is the naming's too: an agent the trace names is in its product's row (an AI agent's, never the
        Automated browser's), and an agent it does not name keeps its row."""
        behaviours = [behavior("human", HUMAN_RUN), behavior("agent", AGENT_RUN), too_little(),
                      behavior("unsure", run("unsure", 0, 30, 6, 0.5)), behavior("agent", *TAKEOVER),
                      without_handoffs(behavior("agent", *TAKEOVER)),
                      behavior("agent", run("agent", 0, 20, 8, 0.9, acts=0), run("human", 21, 90, 15, 0.08))]
        grok = "env.product.grok-bot-password-manager"
        others = [[], [DEVTOOLS], [CLOUD], [PLAYWRIGHT], [DEVTOOLS, "env.ext.viewport-shrink"],
                  ["env.product.muse"], [grok], ["env.product.muse", grok]]
        for rule, (index, result), traces in itertools.product(NAME_ONLY, enumerate(behaviours), others):
            with self.subTest(rule=rule, behaviour=index, traces=traces):
                before, after = decided(traces, result), decided(traces + [rule], result)
                suggested, disputed = hit(rule).suggests, "name.disagree" in ids(before)
                unnamed_agent = before["name"] is None and before["class"] in ("agent", "mixed") and not disputed
                rows = ("row", "judging") if unnamed_agent else ()
                self.assertEqual({k: v for k, v in after.items() if k not in NAMING + rows},
                                 {k: v for k, v in before.items() if k not in NAMING + rows})
                self.assertEqual(after["name"], suggested if unnamed_agent else before["name"])
                self.assertEqual(after["row"], "ai" if unnamed_agent else before["row"])
                self.assertEqual(outranked(after), outranked(before))
                self.assertEqual(ids(after).count("name.disagree"), ids(before).count("name.disagree"))


if __name__ == "__main__":
    unittest.main()
