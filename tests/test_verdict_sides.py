"""A verdict's class and its percent never say opposite things (agentcake/detect/verdict_sides.py, verdict.py rule 9).

    python3 -I -m unittest discover -s tests -p test_verdict_sides.py -v      (from the repository root)

The percent is the chance of the side the class names: of a human for a Human, of an agent for an Agent or a Human +
agent (detect/confidence.py). When the chances put a session on the other side of what its rules found, the session is
shown on the side the chances give, as long as that side is not an agent's: agent evidence that a human's behaviour
outweighs (an agent's chance under 50%) makes a Human, with the chance of a human, its traces still listed; a Human
whose own chance is under 50% has no evidence that counts, a Human on limited evidence. A Human on limited evidence
(no layer found anything that counts) shows no percent. Soft traces alone count for nothing, in the percent too: the
page shows their layer unable to tell.

The cases are made up from the layer values of sessions that contradicted themselves in 0.6.4: traces that count
beside a human's long run (90% agent, 97.6% human: shown as Human + agent at 18%), a soft trace alone beside a human's
behaviour (69% human: shown as a Human at 43%), sessions on limited evidence (shown as a Human at 19% and 25%: one
pointer movement the model could not tell, or a soft trace alone and too few actions), and a Human whose behaviour's
own chance leans to an agent (19%). A Human the chances gave is as sure of the person as the agent's side was unsure
(100 less its percent, read from the same part of the behaviour), and its behaviour layer is on the human's side.
Under 50% is the percent shown: at 50 the two sides are even, and the class stays.
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from verdict_cases import AGENT_RUN, HUMAN_RUN, S, T0, behavior, evidence, hit, run, too_little  # noqa: E402
from agentcake.detect import verdict, verdict_sides  # noqa: E402

# one segment score each, read through data/calibration.json's blocks: the chance of an agent they give (every one
# under 0.5 labelled a human's, as the model labels it)
HUMAN_LIKE, FAIRLY_HUMAN, LEANS_AGENT, AGENT_LIKE = 0.002, 0.0998, 0.45, 0.995  # 0.0237, 0.3055, 0.8096, 0.9988
NEARLY_HUMAN_LIKE = 0.005  # 0.0668
AGENT_AFTER = run("agent", 60, 120, 20, 0.97)  # an agent's run after HUMAN_RUN: a hand-off
LEAK, REFERRER = "env.auto.cdp-runtime-leak", "env.auto.referrer-on-direct-open"  # soft: together they count
BINDING = "env.auto.cdp-binding-globals"  # soft
MOVED = run("human", 0, 2, 1, 0.5, acts=0)  # one pointer movement


def scored(verdict_word, p, *runs, n=6):
    """A behaviour result (verdict_cases.behavior) whose n segments all score p."""
    found = behavior(verdict_word, *runs)
    return dict(found, segments=[{"p": p, "who": "human" if p < 0.5 else "agent", "act_t": T0 + i * S}
                                 for i in range(n)])


def judged(*hits, behaviour=None):
    return verdict.decide(evidence(hits=[hit(rule) for rule in hits], behavior_result=behaviour))


def ids(result):
    return [r["id"] for r in result["reasons"]]


class AgentEvidenceOutweighed(unittest.TestCase):
    def test_counted_traces_a_humans_behaviour_outweighs_make_a_human_with_the_chance_of_a_human(self):
        """90% agent by the environment, 97.6% human by the behaviour: 18% agent, so a Human at 82% (it was a
        Human + agent at 18%), the traces still listed in an environment layer that says agent."""
        result = judged(LEAK, REFERRER, behaviour=scored("human", HUMAN_LIKE, HUMAN_RUN))
        self.assertEqual((result["class"], result["percent"]), ("human", 82))
        self.assertEqual((result["layers"]["environment"]["state"], result["layers"]["environment"]["percent"]),
                         ("agent", 90))
        self.assertIn(LEAK, ids(result))
        self.assertIn(REFERRER, ids(result))
        self.assertEqual((result["row"], result["handoffs"]), (None, []))
        self.assertEqual({segment["who"] for segment in result["segments"]}, {"human"})
        self.assertEqual(result["layers"]["behavior"], {"state": "human", "leans": "human", "percent": 98})
        self.assertIn("behavior.outweighs", ids(result))

    def test_the_human_is_as_sure_as_the_agent_side_was_unsure(self):
        """Read from the agent's part (a stretch a check covers, 6.68% agent), a Human + agent at 39% is a Human at
        61%, not at the 82% the whole session would read (2.37% agent): one reading, both sides."""
        found = scored("human", HUMAN_LIKE, HUMAN_RUN)
        found["segments"][:3] = [dict(segment, p=NEARLY_HUMAN_LIKE) for segment in found["segments"][:3]]
        found["timeline"] = dict(found["timeline"], checks=[{"from": T0, "to": T0 + 2 * S}])
        result = judged(LEAK, REFERRER, behaviour=found)
        self.assertEqual((result["class"], result["percent"]), ("human", 61))
        self.assertEqual(result["layers"]["behavior"], {"state": "human", "leans": "human", "percent": 93})

    def test_a_human_and_agent_the_model_called_an_agent_has_its_behaviour_on_the_humans_side(self):
        """The model's rules found an agent that took a turn after the human, but every action scores as a person's:
        a Human at 82%, with no turn or hand-off of an agent's, whose behaviour layer says human at 98% beside
        behavior.outweighs (not the model's agent at 2%, which would say the opposite of the class)."""
        result = judged(LEAK, REFERRER, behaviour=scored("agent", HUMAN_LIKE, HUMAN_RUN, AGENT_AFTER))
        self.assertEqual((result["class"], result["percent"]), ("human", 82))
        self.assertEqual((result["handoffs"], {segment["who"] for segment in result["segments"]}), ([], {"human"}))
        self.assertEqual(result["layers"]["behavior"], {"state": "human", "leans": "human", "percent": 98})
        self.assertIn("behavior.outweighs", ids(result))

    def test_an_agent_the_chances_back_stays_an_agent(self):
        hard = judged("env.auto.webdriver", behaviour=scored("human", HUMAN_LIKE, HUMAN_RUN))
        self.assertEqual(hard["class"], "agent")
        self.assertGreaterEqual(hard["percent"], 50)
        acted = judged(LEAK, REFERRER, behaviour=scored("agent", AGENT_LIKE, AGENT_RUN))
        self.assertEqual(acted["class"], "agent")
        self.assertGreaterEqual(acted["percent"], 50)


class AHumansOwnChance(unittest.TestCase):
    def test_a_soft_trace_alone_lowers_no_percent(self):
        """A soft trace alone does not count, and its layer is shown unable to tell: the Human is as sure as its
        behaviour, 69% (it was 43%)."""
        result = judged(LEAK, behaviour=scored("human", FAIRLY_HUMAN, HUMAN_RUN))
        self.assertEqual((result["class"], result["percent"]), ("human", 69))
        environment = result["layers"]["environment"]
        self.assertEqual((environment["state"], environment["leans"], environment["percent"]), ("unsure", None, None))

    def test_a_human_whose_own_chance_leans_agent_is_a_human_on_limited_evidence(self):
        """The behaviour's rules found a human, its scores lean agent (19% human): no side can be told, so a Human on
        limited evidence, never an Agent."""
        result = judged(behaviour=scored("human", LEANS_AGENT, HUMAN_RUN))
        self.assertEqual((result["class"], result["percent"]), ("not_sure", None))
        self.assertIn("behavior.both-ways", ids(result))
        self.assertEqual(result["confidence"], "unsure")


class LimitedEvidence(unittest.TestCase):
    def test_limited_evidence_shows_no_percent(self):
        cases = {"one pointer movement the model cannot tell": judged(behaviour=scored("unsure", LEANS_AGENT, MOVED,
                                                                                    n=1)),
                 "a soft trace alone and too few actions": judged(BINDING, behaviour=too_little(n_actions=2)),
                 "nothing recorded": judged()}
        for name, result in cases.items():
            with self.subTest(name):
                self.assertIn(result["class"], ("not_sure", "too_little_data"))
                self.assertIsNone(result["percent"])
        self.assertIn(BINDING, ids(cases["a soft trace alone and too few actions"]))  # still listed


class TheBoundary(unittest.TestCase):
    def test_a_percent_of_50_stays_on_its_side(self):
        """Under 50% is the percent shown: an Agent or a Human + agent at 50 is not a Human, a Human at 50 is not on
        limited evidence."""
        for cls in ("agent", "mixed", "human"):
            with self.subTest(cls):
                shown = verdict_sides.shown(lambda side, cls=cls: {"class": side or cls, "percent": 50})
                self.assertEqual(shown["class"], cls)

    def test_a_percent_of_49_goes_to_the_side_the_chances_give(self):
        """Decided again on that side, its percent is 100 less: 51."""
        for cls, side in (("agent", "human"), ("mixed", "human"), ("human", "not_sure")):
            with self.subTest(cls):
                shown = verdict_sides.shown(lambda given, cls=cls: {"class": given or cls,
                                                                    "percent": 51 if given else 49})
                self.assertEqual(shown["class"], side)


if __name__ == "__main__":
    unittest.main()
