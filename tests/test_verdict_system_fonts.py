"""Apple's system font names on a browser that reports another system, in the verdict (env.spoof.system-font-names).

    python3 -I -m unittest discover -s tests -p test_verdict_system_fonts.py -v      (from the repository root)

A browser that reports Windows, Linux or Android and resolves -apple-system or BlinkMacSystemFont is a Mac in
disguise, or a Linux system whose fontconfig gives those names an alias: some developers' desktops have one, and so
has Anthropic's hosted browser (the Claude-Agent token, issue 35). The rule is weak for that reason: it goes into the
reasons only. As a soft rule it backed the DevTools-protocol leak, which a person with DevTools open leaves too, and
the two together made that person an Agent.
"""
import os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from verdict_cases import AGENT_RUN, CHROME_LINUX, HUMAN_RUN, behavior, evidence, hit, too_little  # noqa: E402
from agentcake.detect import env_rules, verdict  # noqa: E402

FONTS = "env.spoof.system-font-names"
DEVTOOLS = "env.auto.cdp-runtime-leak"  # soft: a person with DevTools open has it too
CLAUDE_AGENT = CHROME_LINUX.replace("like Gecko)", "like Gecko; compatible; Claude-Agent/1.0)")


def decided(hits, behavior_result, uas=CHROME_LINUX, mode="server"):
    return verdict.decide(evidence(mode=mode, uas=uas, platform="Linux x86_64", hits=[hit(rule) for rule in hits],
                                   behavior_result=behavior_result))


def reasons(result):
    return {r["id"]: r for r in result["reasons"]}


class ALinuxDesktopWithTheAlias(unittest.TestCase):
    def test_the_rule_is_weak(self):
        rule = env_rules.load_rules().rule(FONTS)
        self.assertEqual((rule.strength, rule.kind, rule.scope, rule.enabled), ("weak", "spoofing", "page", True))

    def test_alone_it_leaves_a_person_human_and_says_what_was_seen(self):
        result = decided([FONTS], behavior("human", HUMAN_RUN))
        self.assertEqual((result["class"], result["name"]), ("human", None))
        self.assertEqual(reasons(result)[FONTS]["tone"], "none")
        self.assertNotIn("env.soft-alone", reasons(result))  # nothing leans towards an agent

    def test_with_devtools_open_the_person_stays_human(self):
        """The case of issue 35: the alias and the DevTools-protocol leak are not two traces that back each other."""
        result = decided([FONTS, DEVTOOLS], behavior("human", HUMAN_RUN))
        self.assertEqual((result["class"], result["name"]), ("human", None))
        self.assertEqual(result["layers"]["environment"]["state"], "unsure")
        self.assertIn("env.soft-alone", reasons(result))  # the DevTools leak alone

    def test_with_devtools_open_and_too_few_actions_nobody_is_an_agent(self):
        self.assertNotIn(decided([FONTS, DEVTOOLS], too_little())["class"], ("agent", "mixed"))


class WhatStillCounts(unittest.TestCase):
    def test_agent_behaviour_is_an_agent_as_before(self):
        self.assertEqual(decided([FONTS, DEVTOOLS], behavior("agent", AGENT_RUN))["class"], "agent")

    def test_a_declared_agent_keeps_its_name_and_the_reason(self):
        """Anthropic's hosted browser has the alias: the name comes from its User-Agent, the rule is only a reason."""
        result = decided([FONTS, DEVTOOLS], too_little(n_actions=0), uas=CLAUDE_AGENT, mode="local")
        self.assertEqual(result["class"], "agent")
        self.assertEqual((result["name"], result["display_name"]), ("claude-agent", "Claude Duet"))
        self.assertIn(FONTS, reasons(result))


if __name__ == "__main__":
    unittest.main()
