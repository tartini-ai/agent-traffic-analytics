"""Pointer input that no mouse or trackpad made, in the verdict (agentcake/detect/verdict_soft.py).

    python3 -I -m unittest discover -s tests -p test_verdict_injected_pointer.py -v      (from the repository root)

Chrome gives a mouse or trackpad press a pressure of 0.5 and, on a screen with a pixel ratio of 2 or more, gives the
pointer positions between whole CSS pixels. A program that sends input through the DevTools protocol
(Input.dispatchMouseEvent) moves the pointer to a spot and presses there with a pressure of 0, usually at whole pixels.
Chrome's accessibility clicks (a screen reader's: Chromium's simulated clicks) also press with 0 at the rounded centre
of the element, but move no pointer. The two environment rules that read this are one family (env_rules.json
injected_pointer):
- env.auto.zero-pressure-press is soft. It holds only when a page had presses at 2 or more different spots, all with
  a pressure of 0 and each at the spot of the pointer's last move, so accessibility clicks don't make it hold (even
  where a parked pointer happens to sit on one element's centre, pressed once or twice). Alone, or with a trace that
  a remote browser or a debugger-based tool people use also leaves, or that a site's own markup can make (a cloud
  machine, the DevTools-protocol leak and bindings, a Chromium-only brand list, no PDF viewer, a closed shadow host,
  old automation tools' globals), the visit is judged as before; with agent behaviour or a trace of another kind it
  is an Agent in the Automated browser row, whose reason says it can be an AI tool working for a human or a script.
  Assistive-tool signs keep agent behaviour from counting, as before.
- env.auto.whole-pixel-pointer is weak: only one person's trackpad was measured, so it goes into the reasons and
  changes no conclusion.
Safari, Firefox, phones, tablets and ChromeOS are never read.
"""
import itertools, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from test_env_rules import load_cases, merge  # noqa: E402
from verdict_cases import AGENT_RUN, HUMAN_RUN, behavior, evidence, hit, run, too_little  # noqa: E402
import cake_home  # noqa: E402
from agentcake.detect import env_rules, verdict  # noqa: E402

ZERO_PRESSURE, WHOLE_PIXELS = "env.auto.zero-pressure-press", "env.auto.whole-pixel-pointer"
FAMILY = (ZERO_PRESSURE, WHOLE_PIXELS)
SAME_CAUSE = ("env.auto.cdp-runtime-leak", "env.auto.cdp-binding-globals", "env.auto.chromium-only-brand",
              "env.auto.plugins-empty", "env.auto.legacy-automation-globals", "env.cloud.linux-swiftshader")
OTHER_KINDS = ("env.auto.chrome-object-missing", "env.spoof.webdriver-getter-patched", "env.auto.languages-empty")
AGENT_CLASSES = ("agent", "mixed")
ASSISTIVE = {"keys": 6, "pointer_moves": 0}
SAFARI = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 "
          "Safari/605.1.15")
FIREFOX = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14.5; rv:140.0) Gecko/20100101 Firefox/140.0"
IPHONE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
          "Version/19.0 Mobile/15E148 Safari/604.1")
PIXEL = ("Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
         "Mobile Safari/537.36")
CHROMEBOOK = ("Mozilla/5.0 (X11; CrOS x86_64 14541.0.0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
              "Safari/537.36")
BRANDS = [{"brand": "Google Chrome", "version": "157"}]
BEHAVIOURS = {"human": lambda: behavior("human", HUMAN_RUN), "agent": lambda: behavior("agent", AGENT_RUN),
              "unsure": lambda: behavior("unsure", run("unsure", 0, 30, 6, 0.5)), "too_little": too_little,
              "human_then_agent": lambda: behavior("agent", HUMAN_RUN, run("agent", 60, 90, 6, 0.95, acts=0))}


def judged(*rule_ids, result=None, assistive=None):
    """A desktop Chrome visit judged on these hits and this behaviour (too little data by default)."""
    return verdict.decide(evidence(hits=[hit(r) for r in rule_ids], assistive=assistive,
                                   behavior_result=result or too_little(n_actions=2)))


def ids(result):
    return [r["id"] for r in result["reasons"]]


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class Rules(unittest.TestCase):
    def test_the_family_holds_a_soft_pressure_rule_and_a_weak_whole_pixel_rule(self):
        table = env_rules.load_rules()
        family = {rule.id: rule for rule in table.rules if rule.family == "injected_pointer"}
        self.assertEqual(sorted(family), sorted(FAMILY))
        self.assertEqual(family[ZERO_PRESSURE].strength, "soft")
        self.assertEqual(family[WHOLE_PIXELS].strength, "weak")
        for rule in family.values():
            with self.subTest(rule=rule.id):
                self.assertEqual((rule.kind, rule.scope, rule.half, rule.enabled), ("automation", "page", "page", True))
                self.assertIn("AI tool working for a human or a script", rule.title)

    def test_no_family_rule_holds_outside_chrome_on_a_mac_windows_or_linux_computer(self):
        page = load_cases()["page"]
        browsers = ({"userAgent": SAFARI, "uaData": None}, {"userAgent": FIREFOX, "uaData": None},
                    {"userAgent": IPHONE, "uaData": None},
                    {"userAgent": PIXEL, "uaData": {"brands": BRANDS, "platform": "Android", "mobile": True}},
                    {"userAgent": PIXEL, "uaData": {"brands": BRANDS, "platform": "Android", "mobile": False}},
                    {"userAgent": CHROMEBOOK, "uaData": {"brands": BRANDS, "platform": "Chrome OS", "mobile": False}})
        pointers = ({"presses": 5, "presses_above_zero": 0, "presses_after_move": 5, "press_places": 4},
                    {"move_places": 300, "fractional_move_places": 0},
                    {"presses": 5, "presses_above_zero": 0, "presses_after_move": 5, "press_places": 4,
                     "move_places": 300, "fractional_move_places": 0, "dpr_min": 3})
        for browser, pointer in itertools.product(browsers, pointers):
            found = env_rules.evaluate({"pages": [merge(page, {"env": browser, "pointer_input": pointer})]})
            held = set(FAMILY) & {h.rule for h in found.hits}
            self.assertFalse(held, f"{sorted(held)} held on {browser['userAgent']} with {pointer}")


class ZeroPressure(unittest.TestCase):
    def test_alone_it_leaves_a_human_with_human_behaviour_as_before(self):
        result = judged(ZERO_PRESSURE, result=behavior("human", HUMAN_RUN))
        self.assertEqual(result["class"], "human")
        self.assertIn(ZERO_PRESSURE, ids(result))
        self.assertIn("env.soft-alone", ids(result))
        self.assertEqual(result["layers"]["environment"]["state"], "unsure")

    def test_alone_without_a_judgement_it_is_not_sure_as_any_soft_trace(self):
        self.assertEqual(judged(ZERO_PRESSURE)["class"], "not_sure")

    def test_with_agent_behaviour_it_is_an_automated_browser_an_ai_tool_or_a_script(self):
        result = judged(ZERO_PRESSURE, result=behavior("agent", AGENT_RUN))
        self.assertEqual((result["class"], result["row"], result["category"]), ("agent", "automated", "automated"))
        self.assertIn("env.automated", ids(result))
        self.assertIn(ZERO_PRESSURE, ids(result))

    def test_assistive_signs_keep_agent_behaviour_from_counting_as_before(self):
        result = judged(ZERO_PRESSURE, result=behavior("agent", AGENT_RUN), assistive=ASSISTIVE)
        self.assertEqual(result["class"], "not_sure")
        self.assertIn("behavior.assistive", ids(result))

    def test_with_a_trace_a_remote_browser_or_a_debugger_based_tool_leaves_it_is_judged_as_before(self):
        for other in SAME_CAUSE:
            with self.subTest(other):
                for name, result in BEHAVIOURS.items():
                    if name in ("agent", "human_then_agent"):
                        continue
                    self.assertEqual(judged(ZERO_PRESSURE, other, result=result())["class"],
                                     judged(other, result=result())["class"], name)
                self.assertNotIn(judged(ZERO_PRESSURE, other)["class"], AGENT_CLASSES)

    def test_with_a_trace_of_another_kind_it_is_an_agent(self):
        for other in OTHER_KINDS:
            with self.subTest(other):
                result = judged(ZERO_PRESSURE, other)
                self.assertEqual(result["class"], "agent")
                self.assertIn(ZERO_PRESSURE, ids(result))
                self.assertIn(other, ids(result))

    def test_the_other_rules_count_with_each_other_as_before(self):
        pair = ("env.auto.cdp-runtime-leak", "env.auto.chrome-object-missing")
        self.assertEqual(judged(*pair)["class"], "agent")
        self.assertEqual(judged(*pair, *FAMILY)["class"], "agent")
        self.assertEqual(judged(pair[0])["class"], "not_sure")


class WholePixels(unittest.TestCase):
    def test_it_changes_no_conclusion_beside_any_behaviour_or_trace(self):
        companions = ((), (ZERO_PRESSURE,), ("env.auto.chrome-object-missing",), ("env.auto.cdp-runtime-leak",),
                      ("env.ext.closed-shadow-host",), ("env.cloud.linux-swiftshader",))
        for (name, result), others in itertools.product(BEHAVIOURS.items(), companions):
            for assistive in (None, ASSISTIVE):
                with self.subTest(behaviour=name, others=others, assistive=bool(assistive)):
                    before = judged(*others, result=result(), assistive=assistive)
                    after = judged(*others, WHOLE_PIXELS, result=result(), assistive=assistive)
                    self.assertEqual((after["class"], after["row"], after["name"]),
                                     (before["class"], before["row"], before["name"]))
                    self.assertIn(WHOLE_PIXELS, ids(after))


if __name__ == "__main__":
    unittest.main()
