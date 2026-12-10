"""The behaviour timeline keeps the edges of a check's stretch that no longer counts: timeline.build(..., bounds=...).

    python3 -I -m unittest discover -s tests -p test_timeline_bounds.py -v

A session-level check of the behaviour model gives the steps inside its stretch to the agent, and the timeline smooths
the steps between the stretches group by group (timeline.py). When a check stops holding, or holds on fewer moments, the
stretch it gave is handed to build() as a bound: the smoothing is still cut at its edges, so every step outside it is
smoothed with the same neighbours as when it counted, and its own steps are judged on their own evidence, smoothed among
themselves, never given to the agent. Without the bound the stretch's neighbours would be smoothed as one group across
it, and the agent's steps on one side could pull a person's steps on the other its way (judge-audit-group-b's review: a
session from Human to Agent, an earlier human run smoothed away). So a check that stops counting only takes the agent's
steps away: no step outside changes, none inside becomes surer of an agent, a person's run only grows and an agent's
only shrinks.
"""
import os
import random
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import datafiles  # noqa: E402
from agentcake.detect import timeline, verdict_runs  # noqa: E402
from test_timeline import ev, hand_click, jump_click  # noqa: E402
from test_timeline_turns import check, clicks, turn  # noqa: E402

HMM = timeline.load_params()["timeline"]["hmm"]
MIXED = datafiles.load("data/verdict.json")["mixed"]
TOWARD_AGENT = {"human": 0, "unsure": 1, "agent": 2}


def agent_person_agent():
    """The agent's jump clicks, a person's two clicks, the agent's jump clicks again."""
    return clicks(jump_click, 5000, 10000, 15000) + clicks(hand_click, 20000, 25000) + \
        clicks(jump_click, 30000, 35000, 40000)


STRETCH = check(19000, 26000, "fast_arrivals")  # around the person's two clicks


def inside(step, spans):
    return any(span["from"] <= step["t"] <= span["to"] for span in spans)


def steps(result):
    return sorted(result["actions"] + result["evidence"], key=lambda step: step["t"])


class Bounds(unittest.TestCase):
    def test_steps_outside_a_bound_are_smoothed_as_when_its_check_counted(self):
        events = agent_person_agent()
        counted, bounded = timeline.build(events, checks=[STRETCH]), timeline.build(events, bounds=[STRETCH])
        outside = [(a["t"], a["p"], a["who"]) for a in counted["actions"] if not inside(a, [STRETCH])]
        self.assertEqual([(a["t"], a["p"], a["who"]) for a in bounded["actions"] if not inside(a, [STRETCH])], outside)

    def test_steps_inside_a_bound_are_judged_on_their_own_evidence(self):
        result = timeline.build(agent_person_agent(), bounds=[STRETCH])
        own = [a for a in result["actions"] if inside(a, [STRETCH])]
        self.assertEqual([a["p"] for a in own], timeline.smooth([a["score"] for a in own], HMM))
        self.assertEqual({a["who"] for a in own}, {"human"})
        self.assertFalse([a for a in own if "check" in a], "a bound gives no step to a check")

    def test_without_the_bound_its_neighbours_would_be_smoothed_across_it(self):
        events = agent_person_agent()
        counted, unbounded = timeline.build(events, checks=[STRETCH]), timeline.build(events)
        self.assertNotEqual([a["p"] for a in counted["actions"] if not inside(a, [STRETCH])],
                            [a["p"] for a in unbounded["actions"] if not inside(a, [STRETCH])])

    def test_the_person_gets_the_steps_the_check_had_given_the_agent(self):
        events = agent_person_agent()
        counted, bounded = timeline.build(events, checks=[STRETCH]), timeline.build(events, bounds=[STRETCH])
        self.assertEqual([r["who"] for r in counted["runs"]], ["agent"])
        self.assertEqual([(r["who"], r["n"]) for r in bounded["runs"]], [("agent", 3), ("human", 2), ("agent", 3)])
        self.assertEqual(bounded["shares"]["agent"], 6 / 8)

    def test_the_timeline_lists_its_bounds_apart_from_its_checks(self):
        result = timeline.build(agent_person_agent(), checks=[check(4000, 6000, "teleport_clicks")], bounds=[STRETCH])
        self.assertEqual((result["checks"], result["bounds"]), ([check(4000, 6000, "teleport_clicks")], [STRETCH]))
        self.assertEqual(timeline.build(agent_person_agent())["bounds"], [])

    def test_a_step_inside_a_bound_and_a_counted_check_is_the_agents(self):
        typing = check(24000, 27000, "typing_cadence")  # starts after the bound: the last to start before
        result = timeline.build(agent_person_agent(), checks=[typing], bounds=[STRETCH])
        [second] = [a for a in result["actions"] if a["t"] == 25000]
        self.assertEqual((second["who"], second["p"], second["check"]), ("agent", 1.0, "typing_cadence"))
        [first] = [a for a in result["actions"] if a["t"] == 20000]
        self.assertEqual(first["who"], "human")

    def test_a_step_inside_a_bound_and_a_lit_indicator_is_the_agents(self):
        lit = turn(24000, 27000)
        result = timeline.build(agent_person_agent(), turns=[lit], bounds=[STRETCH])
        [second] = [a for a in result["actions"] if a["t"] == 25000]
        self.assertEqual((second["who"], second["marker"]), ("agent", lit["marker"]))

    def test_a_step_inside_a_bound_that_began_after_a_lit_indicator_keeps_the_agents_run_as_it_was(self):
        """The bound started after the indicator lit: while its check counted, the steps inside both were the check's,
        so the agent's run neither noted the indicator's moment nor began where it lit. Its own steps stay the agent's
        (the indicator holds them) and the run stays as it was (the review of 12/7, part 1 finding 1)."""
        events, lit = [ev(2000, "scroll")] + clicks(jump_click, 9000, 10000), turn(1000, 20000)
        stretch = check(8000, 20000, "fast_arrivals")
        counted = timeline.build(events, turns=[lit], checks=[stretch])
        bounded = timeline.build(events, turns=[lit], bounds=[stretch])
        self.assertEqual(bounded["runs"], counted["runs"])
        self.assertEqual(bounded["handoffs"], counted["handoffs"])
        for step in [a for a in bounded["actions"] if a["t"] >= 9000]:
            self.assertEqual((step["who"], step["p"], "marker" in step, "check" in step), ("agent", 1.0, False, False))

    def test_a_step_inside_a_bound_that_began_after_a_counted_check_is_that_checks(self):
        typing = check(18000, 27000, "typing_cadence")  # starts before the bound: the bound was the last to start
        counted = timeline.build(agent_person_agent(), checks=[typing, STRETCH])
        bounded = timeline.build(agent_person_agent(), checks=[typing], bounds=[STRETCH])
        for t in (20000, 25000):
            [step] = [a for a in bounded["actions"] if a["t"] == t]
            self.assertEqual((step["who"], step["p"], step["check"]), ("agent", 1.0, "typing_cadence"))
        self.assertEqual(bounded["runs"], counted["runs"])

    def test_a_moments_bound_covers_the_click_at_that_moment(self):
        """A teleport click's stretch is its own moment (model.checked_stretches)."""
        events = agent_person_agent()
        moment = check(20000, 20000, "teleport_clicks")
        counted, bounded = timeline.build(events, checks=[moment]), timeline.build(events, bounds=[moment])
        [was] = [a for a in counted["actions"] if a["t"] == 20000]
        [now] = [a for a in bounded["actions"] if a["t"] == 20000]
        self.assertEqual((was["who"], now["who"]), ("agent", "human"))
        self.assertEqual([a["p"] for a in counted["actions"] if a["t"] != 20000],
                         [a["p"] for a in bounded["actions"] if a["t"] != 20000])


class RunStart(unittest.TestCase):
    """A person's run that a bound's step begins (judged on its own evidence) begins no later than its first other
    step's activity, where the run began while the bound counted, so the step never makes it shorter; any other
    begins as before."""

    def test_without_a_bound_a_persons_run_begins_where_its_first_step_began(self):
        """As before 0.6.5: a later step whose activity began earlier moves no run's start where no bound is (the
        review of 12/7, part 1 finding 3), so B3 changes no session whose checks read it as before."""
        events = clicks(hand_click, 3600, 6000, 8000) + [ev(5000, "scroll")]
        scroll = {"kind": "scroll", "t": 5000, "first": 5000, "start": 2500, "score": 0.1}  # began before the first
        result = timeline.build(events, evidence=[scroll])
        [run] = result["runs"]
        self.assertEqual((run["who"], run["start"], run["n"]), ("human", result["actions"][0]["start"], 4))
        self.assertGreater(run["start"], 2500)

    def test_a_bounds_step_at_a_persons_runs_back_moves_no_start(self):
        """The short review of 12/7, finding 1: the agent's three clicks, a hand's click, then a scroll whose activity
        began during the agent's clicks, given to the agent by a check. With that check a bound, the scroll joins the
        person's run at its back: the run begins at the hand's click, as with the check counted, not at 5500 ms,
        before the agent's last click."""
        events = clicks(jump_click, 4000, 5000, 6000) + hand_click(8000) + [ev(9000, "scroll")]
        scroll = {"kind": "scroll", "t": 9000, "first": 9000, "start": 5500, "score": 0.1}
        teleports, arrivals = check(3000, 6500, "teleport_clicks"), check(8500, 9000, "fast_arrivals")
        counted = timeline.build(events, evidence=[scroll], checks=[teleports, arrivals])
        bounded = timeline.build(events, evidence=[scroll], checks=[teleports], bounds=[arrivals])
        [(start, n)] = [(r["start"], r["n"]) for r in counted["runs"] if r["who"] == "human"]
        self.assertEqual([(r["who"], r["start"], r["n"]) for r in bounded["runs"] if r["who"] != "agent"],
                         [("human", start, n + 1)])
        self.assertGreater(start, 6000)

    def test_a_step_joining_a_persons_run_at_its_front_keeps_it_as_long(self):
        """A click whose approach began at 3450 ms, counted as a teleport, then a scroll whose activity began at
        2500 ms and two clicks: the person's run of 3.1 s counts. With the click's moment a bound, the click joins the
        run at its front; the run still begins at 2500 ms, not at the click's 3450 ms (2.15 s, too short to count)."""
        events = hand_click(3600, moves=3) + clicks(hand_click, 5300, 5600) + [ev(5000, "scroll")]
        scroll = {"kind": "scroll", "t": 5000, "first": 5000, "start": 2500, "score": 0.1}
        moment = check(3600, 3600, "teleport_clicks")
        counted = timeline.build(events, evidence=[scroll], checks=[moment])
        bounded = timeline.build(events, evidence=[scroll], bounds=[moment])
        self.assertEqual([(r["who"], r["start"], r["n"]) for r in counted["runs"]],
                         [("agent", 3600, 1), ("human", 2500, 3)])
        self.assertEqual([(r["who"], r["start"], r["n"]) for r in bounded["runs"]], [("human", 2500, 4)])
        self.assertTrue(verdict_runs.long_runs(counted["runs"], "human", MIXED))
        self.assertTrue(verdict_runs.long_runs(bounded["runs"], "human", MIXED))


def by_start(spans):
    return sorted(spans, key=lambda span: span["from"])


def made_up(rng):
    """(events, evidence steps, last moment) of a session of a person's and an agent's clicks, typing and scrolls."""
    events, evidence, t = [], [], 2000
    for _ in range(rng.randint(3, 14)):
        t += rng.choice((700, 1600, 3100, 6000))
        kind = rng.choice(("hand", "hand", "jump", "jump", "type", "scroll"))
        if kind == "hand":
            events += hand_click(t, x=300 + rng.randint(0, 400), moves=rng.choice((2, 6, 20)))
        elif kind == "jump":
            events += jump_click(t)
        elif kind == "type":
            burst = rng.randint(1, 6)
            events += [ev(t + 120 * k, "input") for k in range(burst)]
            t += 120 * burst
        else:
            events.append(ev(t, "scroll"))
            evidence.append({"kind": "scroll", "t": t, "first": t, "start": t - rng.choice((0, 400, 2500)),
                             "score": rng.random()})
    return events, evidence, t + 1000


def made_up_spans(rng, events, end, name, most):
    """Up to `most` stretches: some a click's own moment, the rest from one moment to a later one."""
    times = [e["t"] for e in events if e["ty"] in ("click", "input")]
    out = []
    for _ in range(rng.randint(0, most)):
        if times and rng.random() < 0.4:
            moment = rng.choice(times)
            out.append(check(moment, moment, name))
        else:
            start = rng.uniform(0, end)
            out.append(check(start, min(end, start + rng.choice((500, 3000, 9000, 20000))), name))
    return out


class OnlyTakesTheAgentsStepsAway(unittest.TestCase):
    """On made-up sessions of every shape: a check's stretch as a bound instead of counted."""

    def test_on_made_up_sessions(self):
        rng = random.Random(65)
        for case in range(600):
            events, evidence, end = made_up(rng)
            dropped = made_up_spans(rng, events, end, "fast_arrivals", 3) or [check(end / 3, end / 2, "fast_arrivals")]
            kept = made_up_spans(rng, events, end, "typing_cadence", 1)
            lit = [turn(span["from"], span["to"]) for span in made_up_spans(rng, events, end, "lit", 1)]
            counted = timeline.build(events, evidence=evidence, turns=lit, checks=kept + dropped)
            bounded = timeline.build(events, evidence=evidence, turns=lit, checks=kept, bounds=dropped)
            with self.subTest(case=case):
                self.assertEqual((bounded["checks"], bounded["bounds"]), (kept, by_start(dropped)))
                self._each_step(steps(counted), steps(bounded), kept + lit, dropped)
                self._runs(counted, bounded)

    def _each_step(self, counted, bounded, giving, dropped):
        self.assertEqual([s["t"] for s in counted], [s["t"] for s in bounded])
        for was, now in zip(counted, bounded):
            if inside(was, dropped) and not inside(was, giving):
                self.assertLessEqual(now["p"], was["p"])
                self.assertLessEqual(TOWARD_AGENT[now["who"]], TOWARD_AGENT[was["who"]])
            else:
                self.assertEqual((now["p"], now["who"]), (was["p"], was["who"]))

    def _runs(self, counted, bounded):
        for who, grows in (("human", True), ("agent", False)):
            before, after = (verdict_runs.long_runs(line["runs"], who, MIXED) for line in (counted, bounded))
            more, fewer = (after, before) if grows else (before, after)
            self.assertTrue(bool(more) or not fewer, f"a long {who} run {'lost' if grows else 'gained'}")
        self.assertTrue(verdict_runs.agent_acted(counted["runs"]) or not verdict_runs.agent_acted(bounded["runs"]))
        for run in (r for r in bounded["runs"] if r["who"] == "agent"):  # each agent's run lies in one it was part of
            self.assertTrue([r for r in counted["runs"] if r["who"] == "agent" and r["start"] <= run["start"]
                             and run["end"] <= r["end"] and r["n"] >= run["n"]], run)
        self.assertLessEqual(bounded["shares"]["agent"], counted["shares"]["agent"])
        self.assertGreaterEqual(bounded["shares"]["human"], counted["shares"]["human"])
        for run in (r for r in counted["runs"] if r["who"] == "human"):  # each person's run lies in a longer one
            self.assertTrue([r for r in bounded["runs"] if r["who"] == "human" and r["n"] >= run["n"]
                             and r["end"] >= run["end"] and r["end"] - r["start"] >= run["end"] - run["start"]],
                            run)


if __name__ == "__main__":
    unittest.main()
