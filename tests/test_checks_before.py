"""The behaviour model's session-level checks for 0.6.5 (B3, the owner list's O1 (b) and O2 (b)), each only taking
agent evidence away (when the judge is not sure, it calls no one an Agent), and what keeps the rest of the verdict from
moving towards an Agent when a check no longer counts: each one's own test, failing on the judge before it.

    python3 -I -m unittest discover -s tests -p test_checks_before.py -v      (from the AgentCake folder)

- O1 (b): a click counts as a teleport only when a jump between two recorded moves is seen; a click right after the
  session's first recorded move (a resting pointer that moved once) is none. A click with no move before it at all
  still counts, as before.
- O2 (b): a press arrives fast only when its path does and so does the path's own part after the press before it
  (its own tests: test_arrivals_before.py).
- Where the checks read a session otherwise before (model.loose_reading()), the stretches they gave the agent then
  stay edges of the timeline's smoothing (timeline bounds: test_timeline_bounds.py), the behaviour's chance reads
  them as when they counted, and a session named by a product that drives its own cloud browser (Muse, Grok Bot:
  Human + agent only with a person's takeover on the timeline) keeps the person's part the checks found before
  (result "loose", verdict_runs.takeover_reading). On made-up sessions, the whole verdict with the checks as now and
  as before: never a class nearer an Agent (Agent, then Human + agent, then Script bot, as the evaluation ranks
  them), a surer agent's side, or a person's run lost. A Human on thin evidence becomes a Human only where a check
  the reading before had alone, uncorroborated, no longer holds: agent evidence taken away.
"""
import os
import random
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from verdict_cases import (AGENT_RUN, CHROME_LINUX, HUMAN_RUN, MANUS, behavior, evidence, hit, run)  # noqa: E402
from agentcake.detect import arrival, confidence, model, timeline, verdict  # noqa: E402
from test_cadence import script, typed  # noqa: E402
from test_model import hand_clicks  # noqa: E402

RANK = {"agent": 3, "mixed": 2, "bot": 1}  # towards Agent, as the evaluation ranks a class (any other 0)


def loose(result, said, *runs):
    """A behaviour result with the reading its checks gave before (model.py "loose"): said, over these runs."""
    runs = [dict(r) for r in runs]
    return dict(result, loose={"verdict": said, "basis": ["fast_arrivals"],
                               "timeline": {"runs": runs, "handoffs": timeline.handoffs(runs)}})


def in_muses_browser(behavior_result, product="env.product.muse"):
    return evidence(uas=CHROME_LINUX, platform="Linux x86_64", hits=[hit(product)], behavior_result=behavior_result)


TAKEOVER = (AGENT_RUN, run("human", 61, 120, 15, 0.08))  # the agent acts, then a person takes over its live view


def ev(t, ty, **fields):
    return {"t": float(t), "ty": ty, "tr": 1, "hf": 1, "vs": 1, **fields}


def mouse_click(t, x, y):
    return ev(t, "click", cx=x, cy=y, d=1, pt="mouse", r=[x - 50, y - 20, 100, 40])


class TeleportOnlyAfterAJump(unittest.TestCase):
    def test_a_click_right_after_the_sessions_first_move_is_no_teleport(self):
        """A pointer at rest moved once onto a button and clicked: no jump was seen."""
        events = [ev(1000, "mousemove", cx=400, cy=300), mouse_click(1005, 400, 300)]
        self.assertEqual(model.teleport_clicks(events), [])
        self.assertEqual(model.teleport_click_share(events), 0.0)

    def test_a_jump_between_two_recorded_moves_still_counts(self):
        events = [ev(0, "mousemove", cx=0, cy=0), ev(30, "mousemove", cx=500, cy=0), mouse_click(80, 500, 0)]
        self.assertEqual(model.teleport_clicks(events), [80.0])

    def test_a_click_with_no_move_before_it_still_counts(self):
        self.assertEqual(model.teleport_clicks([mouse_click(0, 5, 5)]), [0.0])

    def test_the_first_move_recorded_twice_is_still_the_first_move(self):
        """A replay's copy of the first move (the same record) is one move: still no jump."""
        first = ev(1000, "mousemove", cx=400, cy=300)
        self.assertEqual(model.teleport_clicks([first, dict(first), mouse_click(1005, 400, 300)]), [])

    def test_the_reading_before_still_counts_it(self):
        """How the check read it before (judge_session keeps the stretches it gave then as edges of the timeline)."""
        events = [ev(1000, "mousemove", cx=400, cy=300), mouse_click(1005, 400, 300)]
        self.assertEqual(model.teleport_clicks(events, first_move=True), [1005.0])
        self.assertEqual(model.teleport_click_share(events, first_move=True), 1.0)


def fast_approach_then_a_tiny_move(t0=1000):
    """A path traced at an even pace onto a button (a move every 16 ms) and a click; one move of 1 px, and a second
    click 10 ms later: the second press's own path is that one move."""
    approach = [ev(t0 + 16 * k, "mousemove", cx=round(100 + 295 * k / 24), cy=round(520 - 230 * k / 24))
                for k in range(25)]
    first = [ev(t0 + 400, "mousedown", cx=395, cy=290), ev(t0 + 410, "mouseup", cx=395, cy=290),
             mouse_click(t0 + 411, 395, 290)]
    tiny = [ev(t0 + 420, "mousemove", cx=396, cy=290)]
    second = [ev(t0 + 430, "mousedown", cx=396, cy=290), ev(t0 + 440, "mouseup", cx=396, cy=290),
              mouse_click(t0 + 441, 396, 290)]
    return approach + first + tiny + second


def four_approaches_pressed_twice():
    """Four fast approaches, each pressed twice: eight movements, as the check read them before eight fast ones."""
    return [e for k in range(4) for e in fast_approach_then_a_tiny_move(1000 + k * 5000)]


def resting_pointer_click():
    """A pointer at rest moves once onto a button, at its centre, and clicks; then a hand's three clicks. As the
    teleport check read it before: a teleport click in four (above its share), with the click's own aim and approach
    two kinds, an Agent."""
    return [ev(500, "mousemove", cx=400, cy=300), mouse_click(505, 400, 300)] + hand_clicks(3, t0=3000)


def resting_pointer_off_centre(hands=3):
    """The reviewer's session (the review of 12/7, part 2 finding 1): the resting pointer clicks off its button's
    centre, so its aim is no second kind, then a hand's clicks. Before, the teleport check held alone, uncorroborated
    (unsure)."""
    return [ev(500, "mousemove", cx=400, cy=300), dict(mouse_click(505, 400, 300), r=[380, 280, 300, 40])] + \
        hand_clicks(hands, t0=3000)


def resting_pointer_then_typing():
    """The same, then typing that ends at bot: its own check, which holds with or without the teleport."""
    return resting_pointer_click() + typed(script(t0=40_000))


FIRST_CLICK = {"check": "teleport_clicks", "from": 505.0, "to": 505.0}
TYPING = {"check": "typing_cadence", "from": 40_000.0, "to": 44_400.0}


class ChecksAsBefore(unittest.TestCase):
    """model.judge_session: the stretches the checks gave before stay edges of the timeline, and the reading they gave
    before is kept beside the session's own (result "loose") for verdict_runs.takeover_reading."""

    def test_a_resting_pointers_click_no_longer_makes_an_agent(self):
        result = model.judge_session(resting_pointer_click())
        self.assertEqual((result["verdict"], result["basis"]), ("human", ["rules"]))

    def test_its_moment_stays_an_edge_of_the_timeline(self):
        line = model.judge_session(resting_pointer_click())["timeline"]
        self.assertEqual((line["checks"], line["bounds"]), ([], [FIRST_CLICK]))
        self.assertFalse([step for step in line["actions"] + line["evidence"] if "check" in step])

    def test_a_check_that_still_holds_keeps_its_stretch(self):
        result = model.judge_session(resting_pointer_then_typing())
        self.assertEqual((result["verdict"], result["basis"]), ("agent", ["typing_cadence"]))
        self.assertEqual((result["timeline"]["checks"], result["timeline"]["bounds"]), ([TYPING], [FIRST_CLICK]))

    def test_the_reading_before_is_kept_beside_it(self):
        events = resting_pointer_click()
        before = model.judge_session(events)["loose"]
        self.assertEqual((before["verdict"], before["basis"]), ("agent", ["teleport_clicks"]))
        steps = model.movement_evidence(model.features.session_features(model.features.visitor_events(events)))
        counted = timeline.build(events, checks=[FIRST_CLICK], evidence=steps)
        self.assertEqual(before["timeline"], {"runs": counted["runs"], "handoffs": counted["handoffs"]})
        self.assertEqual([(r["who"], r["n"]) for r in before["timeline"]["runs"]], [("agent", 1), ("human", 3)])

    def test_where_the_checks_read_the_session_as_before_there_is_no_reading_before(self):
        for events in (hand_clicks(5), resting_pointer_then_typing()[2:]):
            with self.subTest(events=len(events)):
                self.assertNotIn("loose", model.judge_session(events))

    def test_where_the_checks_decide_the_session_as_before_there_is_no_reading_before(self):
        """Fast arrivals that held only by the whole paths, where they count for nothing (no raw input): the reading
        before decides it the same way (the review of 12/7, part 2 finding 3)."""
        result = model.judge_session(four_approaches_pressed_twice(), raw_input=False)
        self.assertNotIn("loose", result)
        self.assertEqual(result["timeline"]["bounds"], [])

    def test_an_uncorroborated_teleport_that_no_longer_counts_leaves_a_human(self):
        """The reviewer's session (part 2 finding 1): the resting pointer's click off its button's centre, so its aim
        is no second kind. Before, the teleport check held alone, uncorroborated: unsure, a Human on thin evidence
        (not sure). Now no teleport: a Human. Agent evidence taken away, the class no nearer an Agent."""
        events = resting_pointer_off_centre()
        result, before = model.judge_session(events), as_before(model.judge_session)(events)
        self.assertEqual((before["verdict"], before["basis"], result["verdict"]), ("unsure", [], "human"))
        self.assertEqual(result["loose"]["verdict"], "unsure")
        classes = [verdict.decide(evidence(behavior_result=r))["class"] for r in (before, result)]
        self.assertEqual(classes, ["not_sure", "human"])


class HandoffOnlyKeepsThePersonsPart(unittest.TestCase):
    """The check that gave Muse's agent its part no longer counts: the steps are judged on their own evidence, a
    person's run with no agent's part and no hand-off, which Muse's rule would make the agent's."""

    def test_the_person_the_checks_found_before_keeps_the_session_human_plus_agent(self):
        found = verdict.decide(in_muses_browser(loose(behavior("human", HUMAN_RUN), "agent", *TAKEOVER)))
        self.assertEqual((found["class"], found["name"]), ("mixed", "muse"))
        self.assertEqual([(h["from"], h["to"]) for h in found["handoffs"]], [("agent", "human")])
        self.assertEqual([s["who"] for s in found["segments"]], ["agent", "human"])
        self.assertNotIn("behavior.humanlike-cloud-agent", [r["id"] for r in found["reasons"]])
        self.assertTrue(found["human_run"])

    def test_without_the_reading_before_it_is_the_agents_as_in_0_6_4(self):
        found = verdict.decide(in_muses_browser(behavior("human", HUMAN_RUN)))
        self.assertEqual(found["class"], "agent")
        self.assertIn("behavior.humanlike-cloud-agent", [r["id"] for r in found["reasons"]])

    def test_a_reading_before_with_no_takeover_either_changes_nothing(self):
        result = loose(behavior("human", HUMAN_RUN), "agent", run("agent", 0, 120, 20, 0.97))
        self.assertEqual(verdict.decide(in_muses_browser(result)), verdict.decide(in_muses_browser(
            behavior("human", HUMAN_RUN))))

    def test_a_takeover_of_its_own_is_read_as_it_is(self):
        own = behavior("agent", run("agent", 0, 30, 10, 0.97), run("human", 31, 120, 20, 0.08))
        found = verdict.decide(in_muses_browser(loose(own, "agent", *TAKEOVER)))
        self.assertEqual(found["class"], "mixed")
        self.assertEqual([(s["n"], s["who"]) for s in found["segments"]], [(10, "agent"), (20, "human")])

    def test_a_name_that_needs_no_hand_off_reads_its_own_runs(self):
        """Manus needs no takeover on the timeline: its long human run makes it Human + agent anyway."""
        own = behavior("human", run("human", 0, 50, 6, 0.08))
        found = verdict.decide(evidence(uas=MANUS, behavior_result=loose(own, "agent", *TAKEOVER)))
        self.assertEqual(found["class"], "mixed")
        self.assertEqual([s["n"] for s in found["segments"]], [6])

    def test_it_only_ever_takes_an_agent_to_human_plus_agent(self):
        """Every pair of readings of a few shapes, for Muse, Grok Bot, Manus and no name, with and without the
        reading before: the class only moves from Agent to Human + agent, never towards an agent."""
        shapes = [(), (HUMAN_RUN,), (AGENT_RUN,), TAKEOVER, (run("human", 0, 2, 3, 0.1),),
                  (run("agent", 0, 30, 10, 0.97, acts=1), run("human", 31, 90, 9, 0.1)),
                  (run("human", 0, 50, 9, 0.1), run("agent", 51, 90, 9, 0.97))]
        sessions = [lambda b: in_muses_browser(b), lambda b: in_muses_browser(b, "env.product.grok-bot"),
                    lambda b: evidence(uas=MANUS, behavior_result=b), lambda b: evidence(behavior_result=b)]
        for make in sessions:
            for said in ("human", "agent", "unsure"):
                for own in shapes:
                    without = verdict.decide(make(behavior(said, *own)))
                    for before_said in ("human", "agent", "unsure"):
                        for before in shapes:
                            found = verdict.decide(make(loose(behavior(said, *own), before_said, *before)))
                            with self.subTest(said=said, own=own, before_said=before_said, before=before):
                                self.assertIn(found["class"], (without["class"], "mixed"))
                                self.assertLessEqual(RANK.get(found["class"], 0), RANK.get(without["class"], 0))


def segment(act_t, p, who):
    return {"start": act_t - 1000, "end": act_t, "act_t": act_t, "kind": "click", "p_rules": p, "p": p, "who": who,
            "rules": []}


class PercentReadsTheStretchesBefore(unittest.TestCase):
    """confidence.agent_part reads the segments inside a bound as it read them when its check counted: a check that
    no longer counts leaves the chance that an agent acted where it was, never surer. Read without them, an Agent's
    agent part would lose the person's segments its check had covered (verdict_sides makes an Agent under 50% a
    Human: it would stay an Agent)."""

    MOMENT = {"check": "teleport_clicks", "from": 5000.0, "to": 5000.0}

    def result(self, checks=(), bounds=()):
        return {"verdict": "agent", "evidence": {}, "raw_input": True,
                "segments": [segment(1000.0, 0.95, "agent"), segment(5000.0, 0.05, "human")],
                "timeline": {"checks": list(checks), "bounds": list(bounds)}}

    def test_a_bounds_segments_are_read_as_when_its_check_counted(self):
        counted, bounded = self.result(checks=[self.MOMENT]), self.result(bounds=[self.MOMENT])
        self.assertEqual(len(confidence.agent_part(counted, "agent")), 2)
        self.assertEqual(confidence.agent_part(bounded, "agent"), confidence.agent_part(counted, "agent"))
        self.assertEqual(confidence.behaviour_chance(bounded, "agent"), confidence.behaviour_chance(counted, "agent"))

    def test_without_them_the_chance_would_be_surer(self):
        self.assertGreater(confidence.behaviour_chance(self.result(), "agent"),
                           confidence.behaviour_chance(self.result(checks=[self.MOMENT]), "agent"))


def as_before(judge):
    """judge (model.judge_session) with the session-level checks read as before 0.6.5's (owner list O1 (b), O2 (b))."""
    teleports, arrivals = model.teleport_clicks, arrival.judge

    def judged(*args, **kwargs):
        with mock.patch.object(model, "teleport_clicks",
                               lambda events, params=None, first_move=False: teleports(events, params, True)), \
                mock.patch.object(arrival, "judge", lambda events, params, own_part=True: arrivals(events, params,
                                                                                                    False)):
            return judge(*args, **kwargs)
    return judged


def made_up_session(rng):
    """A pointer at rest that moves once and clicks, then clicks a hand, a script or a pointer that jumps makes, and
    typing, a hand's or a script's: the shapes the checks read, in every mix."""
    events, t = [], 1000.0
    if rng.random() < 0.7:  # a resting pointer's first click, at its button's centre or off it (no aim then)
        box = rng.choice(([350, 280, 100, 40], [380, 280, 300, 40]))
        events += [ev(t, "mousemove", cx=400, cy=300), dict(mouse_click(t + 5, 400, 300), r=box)]
    for _ in range(rng.randint(2, 14)):
        t += rng.choice((900, 2500, 5000))
        x = rng.randint(100, 900)
        kind = rng.choice(("hand", "hand", "jump", "seen-jump", "no-move", "even", "even"))
        if kind == "hand":
            events += [dict(e, t=e["t"] - 1000 + t) for e in hand_clicks(1, t0=1000)]
        elif kind == "even":  # a fast approach, sometimes pressed again after a tiny move
            approach = fast_approach_then_a_tiny_move(t)
            events += approach if rng.random() < 0.7 else approach[:-5]
        elif kind == "jump":
            events += [ev(t - 5, "mousemove", cx=x, cy=300), mouse_click(t, x, 300)]
        elif kind == "seen-jump":
            events += [ev(t - 35, "mousemove", cx=x - 400, cy=0), ev(t - 5, "mousemove", cx=x, cy=300),
                       mouse_click(t, x, 300)]
        else:
            events.append(mouse_click(t, x, 300))
    if rng.random() < 0.5:
        t += 3000
        presses = script(keys=rng.choice((20, 30)), t0=t) if rng.random() < 0.6 else \
            [(t + 260 * k + rng.randint(0, 80), t + 260 * k + 90 + rng.randint(0, 40)) for k in range(25)]
        events += typed(presses)
    return sorted(events, key=lambda e: e["t"])


def sessions_named(result):
    """The made-up session's behaviour beside each kind of identity the classes read it with."""
    return {"none": evidence(behavior_result=result), "soft": evidence(behavior_result=result,
                                                                        hits=[hit("env.auto.cdp-runtime-leak")]),
            "manus": evidence(uas=MANUS, behavior_result=result), "muse": in_muses_browser(result),
            "grok-bot": in_muses_browser(result, "env.product.grok-bot")}


class AgainstTheChecksBefore(unittest.TestCase):
    """On made-up sessions of every shape, the whole verdict with the checks as they read now and as they read before
    0.6.5: never a class nearer an Agent, nor a surer agent's side."""

    def test_on_made_up_sessions(self):
        rng, thin_to_human = random.Random(653), 0
        for case, events in enumerate([resting_pointer_off_centre(hands) for hands in (3, 4)] +
                                      [made_up_session(rng) for _ in range(150)]):
            now, before = model.judge_session(events), as_before(model.judge_session)(events)
            self.assertNotIn("loose", before)
            for name, session in sessions_named(now).items():
                with self.subTest(case=case, name=name):
                    found = verdict.decide(session)
                    was = verdict.decide(sessions_named(before)[name])
                    self.assertLessEqual(RANK.get(found["class"], 0), RANK.get(was["class"], 0))
                    if (was["class"], found["class"]) == ("not_sure", "human"):  # a check held alone before
                        self.assertEqual((before["verdict"], now["verdict"]), ("unsure", "human"))
                        self.assertIn("one_kind", before["evidence"])  # _decide: an uncorroborated check
                        thin_to_human += 1
                    if found["class"] == was["class"] and found["class"] in ("agent", "mixed"):
                        self.assertLessEqual(found["percent"], was["percent"])
                    self.assertTrue(found["human_run"] or not was["human_run"])
        self.assertTrue(thin_to_human)  # the case the review found is among them


if __name__ == "__main__":
    unittest.main()
