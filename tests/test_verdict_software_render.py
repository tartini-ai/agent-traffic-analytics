"""Browsers that draw in software or report only the Chromium brand, in the verdict (agentcake/detect/verdict_soft.py).

    python3 -I -m unittest discover -s tests -p test_verdict_software_render.py -v      (from the repository root)

env.cloud.linux-swiftshader (Linux, Chrome 139+, SwiftShader), env.auto.software-render-headless (SwiftShader on
another system) and env.auto.chromium-only-brand (a plain Chromium build's brand list) are one kind of evidence
together (env_rules.json family software_or_chromium): a person's virtual machine without a GPU that runs a Linux
distribution's Chromium holds them at once, and opening DevTools adds the DevTools-protocol leak. Alone, together or
with that leak they leave a person Human; with agent behaviour, or with a trace of another kind, they count as before.
The cost: a cloud browser that leaves nothing else and whose actions read as human is Human too (Muse's cloud browser,
should it drop 1Password).
"""
import collections, itertools, os, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from verdict_cases import AGENT_RUN, HUMAN_RUN, behavior, evidence, hit  # noqa: E402
import cake_home  # noqa: E402
from agentcake.detect import verdict, verdict_soft  # noqa: E402

FAMILY = ("env.cloud.linux-swiftshader", "env.auto.software-render-headless", "env.auto.chromium-only-brand")
DEVTOOLS = "env.auto.cdp-runtime-leak"  # soft: a person with DevTools open has it too


def decided(hits, behavior_result):
    return verdict.decide(evidence(hits=[hit(rule) for rule in hits], behavior_result=behavior_result))


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class APersonsMachine(unittest.TestCase):
    def test_the_family_alone_together_or_with_the_devtools_leak_leaves_a_person_human(self):
        for size in (1, 2):
            for members, extra in itertools.product(itertools.combinations(FAMILY, size), ((), (DEVTOOLS,))):
                hits = list(members) + list(extra)
                with self.subTest(hits=hits):
                    result = decided(hits, behavior("human", HUMAN_RUN))
                    self.assertEqual((result["class"], result["name"]), ("human", None))
                    self.assertIn("env.soft-alone", [r["id"] for r in result["reasons"]])

    def test_the_cost_a_cloud_browser_that_leaves_nothing_else_is_human_too(self):
        """Muse's cloud browser without 1Password: its machine matches the family, its actions read as human."""
        result = decided(["env.cloud.linux-swiftshader", "env.auto.chromium-only-brand"], behavior("human", HUMAN_RUN))
        self.assertEqual((result["class"], result["name"]), ("human", None))


class CountsAsBefore(unittest.TestCase):
    def test_with_agent_behaviour(self):
        for member in FAMILY:
            with self.subTest(member):
                self.assertEqual(decided([member], behavior("agent", AGENT_RUN))["class"], "agent")

    def test_with_a_trace_of_another_kind(self):
        """Plugins missing from a desktop Chrome (soft automation, outside the family) still backs it."""
        for member in FAMILY:
            with self.subTest(member):
                result = decided([member, "env.auto.plugins-empty"], behavior("human", HUMAN_RUN))
                self.assertIn(result["class"], ("agent", "mixed"))

    def test_with_a_hard_trace(self):
        """The family's soft hits count beside a hard trace (which makes an agent on its own anyway)."""
        settings = verdict.load_settings()
        for member in FAMILY:
            with self.subTest(member):
                self.assertTrue(verdict_soft.counted([hit(member)], [hit("env.cloud.password-manager")], False,
                                                     settings))


Hit = collections.namedtuple("Hit", "rule kind family")


class TwoFamilies(unittest.TestCase):
    """Two families back each other only when neither's collisions leave the other's hit: a family whose collisions
    leave a cloud machine (a remote browser forwarding a person's clicks runs on one) is not backed by a cloud-machine
    family's hit, nor does it back that family."""

    SETTINGS = {"families": {"pointer": {"kinds": ["cloud_host"], "rules": []}, "machine": {"kinds": [], "rules": []},
                             "other": {"kinds": [], "rules": []}}}
    POINTER, CLOUD = Hit("pointer-rule", "automation", "pointer"), Hit("cloud-rule", "cloud_host", "machine")
    OTHER = Hit("other-rule", "automation", "other")

    def counts(self, *soft):
        return verdict_soft.counted(soft, [], False, self.SETTINGS)

    def test_a_family_that_leaves_the_others_hit_neither_backs_it_nor_is_backed(self):
        self.assertFalse(self.counts(self.POINTER, self.CLOUD))

    def test_two_families_that_leave_nothing_of_each_other_back_each_other(self):
        self.assertTrue(self.counts(self.POINTER, self.OTHER))
        self.assertTrue(self.counts(self.CLOUD, self.OTHER))

    def test_a_rule_outside_every_family_backs_a_family_as_before(self):
        self.assertTrue(self.counts(self.CLOUD, Hit("lone-rule", "automation", None)))


class WithTheInjectedPointerFamily(unittest.TestCase):
    """With the real rules: own-rules' injected_pointer family (a press at pressure 0 where the pointer last moved)
    leaves cloud machines and a Chromium-only brand list, since a remote browser forwarding a person's clicks shows
    them; so neither backs it nor, the families backing each other or neither, is backed by it. Software rendering on
    another system is no such trace: there the two count, as they did before this family."""

    PRESSURE = "env.auto.zero-pressure-press"

    def test_a_remote_linux_chromium_with_a_persons_clicks_stays_human(self):
        for extra in (["env.cloud.linux-swiftshader"], ["env.auto.chromium-only-brand"],
                      ["env.cloud.linux-swiftshader", "env.auto.chromium-only-brand"]):
            with self.subTest(extra):
                result = decided([self.PRESSURE] + extra, behavior("human", HUMAN_RUN))
                self.assertEqual(result["class"], "human")

    def test_software_rendering_elsewhere_still_backs_it(self):
        result = decided([self.PRESSURE, "env.auto.software-render-headless"], behavior("human", HUMAN_RUN))
        self.assertEqual(result["class"], "mixed")


if __name__ == "__main__":
    unittest.main()
