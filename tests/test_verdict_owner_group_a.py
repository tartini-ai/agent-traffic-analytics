"""The owner's group A options (judge-audit's README, "For the owner"), prepared on a side branch for the owner's
decision: each option's own test, failing on the judge before it.

    python3 -I -m unittest discover -s tests -p test_verdict_owner_group_a.py -v      (from the AgentCake folder)

- O16 (b): behaviour alone makes an Agent only when its agent runs made a click or an input; scrolls and pointer
  moves alone leave a Human on thin evidence, as they never make an agent's part beside a person's (verdict_runs.py).
- O5 (b): the uploads' missing Accept-Language is a weak hint, as its sibling for a proxy is: a person behind a proxy
  that strips the header becomes no Agent from it (chrome-headless-shell keeps its other headless traces).
- O4 (b): with hook_dom on, the generic DOM-lookup stack rule holds only beside Puppeteer's or Playwright's own frame
  check, so a site's own UtilityScript.js makes no visitor an Agent.
- O10 (b): the two traces one extension leaves are one kind of evidence (a user-agent switcher's platform and worker
  mismatches; a fingerprint spoofer's fake plugins and MIME types), and the Chromium-only brand rule reads no Android
  page (a plain Chromium on an Android tablet reports mobile false).
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from verdict_cases import AGENT_RUN, behavior, evidence, hit, run, too_little  # noqa: E402
import cake_home  # noqa: E402
from agentcake.detect import verdict  # noqa: E402


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class BehaviourAloneWithoutActs(unittest.TestCase):
    def test_scrolls_and_moves_alone_make_no_agent(self):
        """The model said agent from scrolls and moves only (no click, no input): a Human on thin evidence, and the
        agent's run is said to be too short to count."""
        moved = run("agent", 0, 20, 6, 0.9, acts=0)
        found = verdict.decide(evidence(behavior_result=behavior("agent", moved)))
        self.assertEqual(found["class"], "not_sure")
        self.assertIn("behavior.short-run", [r["id"] for r in found["reasons"]])

    def test_an_agent_run_that_clicked_still_makes_an_agent(self):
        found = verdict.decide(evidence(behavior_result=behavior("agent", AGENT_RUN)))
        self.assertEqual(found["class"], "agent")



class AcceptLanguage(unittest.TestCase):
    def test_no_accept_language_alone_makes_no_agent(self):
        found = verdict.decide(evidence(hits=[hit("env.auto.collect-no-accept-language")], behavior_result=too_little()))
        self.assertNotEqual(found["class"], "agent")

    def test_with_its_headless_traces_a_headless_shell_stays_an_agent(self):
        hits = [hit("env.auto.collect-no-accept-language"), hit("env.auto.headless-ua-collector")]
        self.assertEqual(verdict.decide(evidence(hits=hits, behavior_result=too_little()))["class"], "agent")


class GenericStack(unittest.TestCase):
    def test_a_frame_flag_without_a_tool_s_own_frame_holds_no_rule(self):
        from agentcake.detect import env_rules
        from test_env_rules import load_cases, merge
        flag = {"fn": "querySelector", "utilityScript": True, "pptrFrame": False, "utilityScriptFrame": False}
        page = merge(load_cases()["page"], {"auto": {"hookHits": [flag]}})
        found = env_rules.evaluate({"pages": [page], "script_settings": {"hook_dom": True}}, env_rules.load_rules())
        self.assertNotIn("env.auto.main-world-eval-stack", [h.rule for h in found.hits])

    def test_beside_a_tool_s_own_frame_it_still_holds(self):
        from agentcake.detect import env_rules
        from test_env_rules import load_cases, merge
        own = {"fn": "querySelector", "pptr": True, "pptrFrame": True}
        page = merge(load_cases()["page"], {"auto": {"hookHits": [own]}})
        found = env_rules.evaluate({"pages": [page], "script_settings": {"hook_dom": True}}, env_rules.load_rules())
        self.assertIn("env.auto.main-world-eval-stack", [h.rule for h in found.hits])



class OneExtensionsTraces(unittest.TestCase):
    def test_a_user_agent_switchers_two_traces_make_no_agent(self):
        hits = [hit("env.spoof.ua-platform-mismatch"), hit("env.spoof.worker-mismatch")]
        self.assertNotEqual(verdict.decide(evidence(hits=hits, behavior_result=too_little()))["class"], "agent")

    def test_a_fingerprint_spoofers_two_traces_make_no_agent(self):
        hits = [hit("env.spoof.plugins-array-fake"), hit("env.spoof.mimetypes-inconsistent")]
        self.assertNotEqual(verdict.decide(evidence(hits=hits, behavior_result=too_little()))["class"], "agent")

    def test_with_agent_behaviour_or_a_trace_of_another_kind_they_still_count(self):
        hits = [hit("env.spoof.ua-platform-mismatch"), hit("env.spoof.worker-mismatch")]
        self.assertEqual(verdict.decide(evidence(hits=hits, behavior_result=behavior("agent", AGENT_RUN)))["class"],
                         "agent")

    def test_the_chromium_only_brand_rule_reads_no_android_page(self):
        from agentcake.detect import env_rules
        from test_env_rules import load_cases, merge
        brands = [{"brand": "Chromium", "version": "157"}, {"brand": "Not.A/Brand", "version": "24"}]
        tablet = {"env": {"uaData": {"brands": brands, "mobile": False, "platform": "Android"}}}
        page = merge(load_cases()["page"], tablet)
        found = env_rules.evaluate({"pages": [page]}, env_rules.load_rules())
        self.assertNotIn("env.auto.chromium-only-brand", [h.rule for h in found.hits])


if __name__ == "__main__":
    unittest.main()
