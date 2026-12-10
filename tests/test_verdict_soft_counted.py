"""Only the soft hits that count are evidence (agentcake/detect/verdict_soft.py, rule 4 of verdict.py).

    python3 -I -m unittest discover -s tests -p test_verdict_soft_counted.py -v      (from the repository root)

Three kinds of soft hit can stand in one session: rules outside every family, and the hits of one family or of
another (env_rules.json legend.families). Each kind counts on its own terms, so one kind can count while another does
not: two rules outside every family back each other, while the injected-pointer family's hit beside them has no
company, both rules being among what its collisions leave. Only the hits that count are evidence. The others are
listed as what was seen, for neither side, and give the verdict neither a kind of evidence nor its row nor its name.
Where nothing counts, the soft hits lean to an agent as before (the environment layer is unsure). The class is the
same either way: a session has evidence from its soft hits exactly when 0.6.4's rule said they count.
"""
import dataclasses
import itertools
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

from verdict_cases import GOOGLEBOT, AGENT_RUN, HUMAN_RUN, behavior, evidence, first_address, hit  # noqa: E402
from agentcake.detect import env_rules, verdict, verdict_soft  # noqa: E402

PRESSURE = "env.auto.zero-pressure-press"  # the injected_pointer family
# outside every family, both in the injected_pointer family's collisions
PLUGINS, DEVTOOLS = "env.auto.plugins-empty", "env.auto.cdp-runtime-leak"
CLOUD_MACHINE = "env.cloud.password-manager"  # hard, of a kind the injected_pointer family's collisions leave
AGENT_TONE, NO_TONE = "agent", "none"
SETTINGS = verdict.load_settings()
SOFT_RULES = tuple(rule.id for rule in env_rules.load_rules().rules if rule.strength == "soft" and rule.enabled)
HARD_COMPANY = ((), (CLOUD_MACHINE,), ("env.product.instinct",))


def decided(rules, who):
    return verdict.decide(evidence(hits=[hit(rule) for rule in rules],
                                   behavior_result=behavior(who, HUMAN_RUN if who == "human" else AGENT_RUN)))


def tones(result):
    return {r["id"]: r["tone"] for r in result["reasons"] if r.get("strength") == "soft"}


def counts_0_6_4(soft, hard, says_agent, settings):
    """0.6.4's verdict_soft.counts(), word for word: whether any soft hit counts. The class rests on this alone."""
    hits = list(soft) + list(hard)
    others = [found for found in hits if not found.family]
    if any(not found.family for found in soft) and (len({found.rule for found in others}) > 1 or says_agent):
        return True
    families = settings["families"]
    for family in {found.family for found in soft if found.family}:
        own = [found for found in soft if found.family == family]
        if says_agent or any(_backs_0_6_4(families, family, own, found) for found in hits if found.family != family):
            return True
    return False


def _backs_0_6_4(families, family, own, found):
    def foreign(alike, other):
        return other.kind not in alike["kinds"] and other.rule not in alike["rules"]
    if not foreign(families[family], found):
        return False
    return found.family is None or any(foreign(families[found.family], mine) for mine in own)


class AKindWithoutCompany(unittest.TestCase):
    def test_a_familys_hit_beside_a_pair_that_counts_is_seen_not_counted(self):
        """The pair outside every family backs itself; the family's hit has no company: both are in its collisions."""
        result = decided([PRESSURE, PLUGINS, DEVTOOLS], "human")
        self.assertEqual(tones(result), {PRESSURE: NO_TONE, PLUGINS: AGENT_TONE, DEVTOOLS: AGENT_TONE})
        self.assertEqual((result["class"], result["layers"]["environment"]["state"]), ("mixed", "agent"))

    def test_a_familys_hit_beside_a_hard_trace_its_collisions_leave_is_seen_not_counted(self):
        result = decided([PRESSURE, CLOUD_MACHINE], "human")
        self.assertEqual(tones(result), {PRESSURE: NO_TONE})
        self.assertEqual(result["class"], "mixed")

    def test_a_hit_seen_not_counted_gives_the_verdict_neither_its_row_nor_a_kind_of_evidence(self):
        """Today every soft rule but one is of the automation or spoofing kind, with the row and the sureness of the
        hits that count beside it, and the one of another kind (a cloud host's) is never only seen. So the family's hit
        here is made up as an extension's (the AI agent row): were it evidence, the row would be the AI agent's and the
        verdict would name an extension found."""
        made_up = dataclasses.replace(hit(PRESSURE), kind="extension")
        pair = [hit(PLUGINS), hit(DEVTOOLS)]
        result, alone = (verdict.decide(evidence(hits=hits, behavior_result=behavior("human", HUMAN_RUN)))
                         for hits in ([made_up] + pair, pair))
        self.assertEqual(tones(result)[PRESSURE], NO_TONE)
        self.assertEqual((result["class"], result["row"], result["confidence"]),
                         (alone["class"], alone["row"], alone["confidence"]))
        self.assertEqual([r["id"] for r in result["reasons"] if r["id"] != PRESSURE],
                         [r["id"] for r in alone["reasons"]])

    def test_a_listed_bots_reasons_are_as_before(self):
        """A listed Bot's class is its list's: verdict.py weighs no trace there, so its soft hits keep 0.6.4's tone."""
        result = verdict.decide(evidence(uas=GOOGLEBOT, platform="Linux x86_64", address=first_address(
            "google-common-crawlers"), hits=[hit(PRESSURE), hit(CLOUD_MACHINE)]))
        self.assertEqual((result["class"], tones(result)), ("bot", {PRESSURE: AGENT_TONE}))


class AsBefore(unittest.TestCase):
    def test_with_agent_behaviour_every_soft_hit_counts(self):
        result = decided([PRESSURE, PLUGINS, DEVTOOLS], "agent")
        self.assertEqual(set(tones(result).values()), {AGENT_TONE})

    def test_soft_hits_alone_still_lean_to_an_agent(self):
        for rules in ([PLUGINS], [PRESSURE, DEVTOOLS]):
            with self.subTest(rules=rules):
                result = decided(rules, "human")
                self.assertEqual(result["layers"]["environment"]["state"], "unsure")
                self.assertEqual(set(tones(result).values()), {AGENT_TONE})
                self.assertIn("env.soft-alone", [r["id"] for r in result["reasons"]])

    def test_two_rules_outside_every_family_both_count(self):
        result = decided([PLUGINS, DEVTOOLS], "human")
        self.assertEqual(tones(result), {PLUGINS: AGENT_TONE, DEVTOOLS: AGENT_TONE})


class Counted(unittest.TestCase):
    """verdict_soft.counted() on every mix of up to three soft rules, beside each kind of hard company, with and
    without agent behaviour."""

    @classmethod
    def setUpClass(cls):
        cls.mixes = [(tuple(hit(rule) for rule in rules), tuple(hit(rule) for rule in hard), says_agent)
                     for size in (1, 2, 3) for rules in itertools.combinations(SOFT_RULES, size)
                     for hard in HARD_COMPANY for says_agent in (False, True)]

    def test_some_hit_counts_exactly_when_0_6_4_said_the_soft_hits_count(self):
        for soft, hard, says_agent in self.mixes:
            with self.subTest(soft=[h.rule for h in soft], hard=[h.rule for h in hard], says_agent=says_agent):
                self.assertEqual(bool(verdict_soft.counted(soft, hard, says_agent, SETTINGS)),
                                 counts_0_6_4(soft, hard, says_agent, SETTINGS))

    def test_the_hits_that_count_are_soft_hits_in_their_order(self):
        for soft, hard, says_agent in self.mixes:
            found = verdict_soft.counted(soft, hard, says_agent, SETTINGS)
            self.assertEqual(found, [h for h in soft if h in found])

    def test_a_kind_counts_whole_or_not_at_all(self):
        """The hits outside every family count together, and so do a family's: one kind of evidence each."""
        for soft, hard, says_agent in self.mixes:
            found = verdict_soft.counted(soft, hard, says_agent, SETTINGS)
            for family in {h.family for h in soft}:
                kind = [h for h in soft if h.family == family]
                with self.subTest(soft=[h.rule for h in soft], hard=[h.rule for h in hard], family=family):
                    self.assertIn(sum(h in found for h in kind), (0, len(kind)))

    def test_with_agent_behaviour_every_soft_hit_counts(self):
        for soft, hard, says_agent in self.mixes:
            if says_agent:
                self.assertEqual(verdict_soft.counted(soft, hard, says_agent, SETTINGS), list(soft))


if __name__ == "__main__":
    unittest.main()
