"""agentcake/detect/verdict_runs.py: which behaviour runs count as one side of a Human + agent session.

    python3 -I -m unittest discover -s tests -p test_verdict_runs.py -v

Made-up runs, timed in seconds: a human's run counts with enough steps over enough time, an agent's with enough clicks
or inputs of its own however fast, and its scrolling and pointer movement alone never; the reasons name each run of
the other side that does not count, with what it was counted in. With agent evidence, a long enough human run makes a
session Human + agent; where the name it rests on drives its own cloud browser (verdict.json "mixed" "handoff_only",
each one a cloud agent of the lists), only with the agent's part and a hand-off too, else it is the agent's, and a
reason says why. The segments a verdict keeps never overlap: a run whose activity began before the run ahead of it
ended (a typing burst around a scroll) begins where that one ended. The whole verdict is in test_verdict.py (Muse and
Grok Bot: test_verdict_browsers.py).
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from verdict_cases import AGENT_RUN, S, T0, UPTIMEROBOT, behavior, evidence, hit, run, too_little  # noqa: E402
import cake_home  # noqa: E402
from agentcake import datafiles  # noqa: E402
from agentcake.detect import timeline, verdict, verdict_runs  # noqa: E402

RULE = verdict.load_settings()["mixed"]
MUSE = {"id": "muse", "name": "Muse"}  # the list entries with_agent() reads: the name the class rests on
MANUS = {"id": "manus", "name": "Manus"}  # a cloud agent's name not in "handoff_only"
HUMAN = run("human", 61, 120, 15, 0.08)
ACTED = run("agent", 0, 60, 20, 0.97)  # 20 clicks or inputs of its own
ONE_CLICK = run("agent", 0, 60, 20, 0.97, acts=1)


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class LongRuns(unittest.TestCase):
    def test_a_humans_run_needs_its_steps_over_its_time(self):
        counted = run("human", 0, 30, 3, 0.1)
        typed_too_fast = run("human", 0, 0.66, 12, 0.2)  # the lab's cic-03: Claude in Chrome typing
        too_few = run("human", 0, 30, 2, 0.1)
        self.assertEqual(verdict_runs.long_runs([counted, typed_too_fast, too_few], "human", RULE), [counted])

    def test_an_agents_run_needs_its_own_clicks_or_inputs_however_fast(self):
        fast = run("agent", 0, 1, 3, 0.9)
        scrolled_and_moved = run("agent", 0, 200, 12, 0.9, acts=0)
        two_clicks = run("agent", 0, 60, 6, 0.9, acts=2)
        found = verdict_runs.long_runs([fast, scrolled_and_moved, two_clicks], "agent", RULE)
        self.assertEqual(found, [fast])

    def test_the_minimum_comes_from_the_settings(self):
        two_clicks = run("agent", 0, 60, 6, 0.9, acts=2)
        self.assertEqual(verdict_runs.long_runs([two_clicks], "agent", dict(RULE, min_actions=2)), [two_clicks])


class ShortReasons(unittest.TestCase):
    def test_each_run_of_the_other_side_that_does_not_count_says_what_it_held(self):
        runs = [run("human", 0, 30, 6, 0.1), run("agent", 31, 90, 9, 0.9, acts=1), run("human", 91, 92, 1, 0.2)]
        said = verdict_runs.short_reasons(runs, "human", RULE)
        self.assertEqual([(r["id"], r["value"]) for r in said], [("behavior.short-run", 1)])
        self.assertIn("included 1 actions", said[0]["detail"])
        self.assertEqual(verdict_runs.short_reasons(runs, "agent", RULE)[0]["value"], 1, "the human's short run")


class BothSides(unittest.TestCase):
    def test_a_long_human_run_and_an_agents_part_by_its_runs_or_the_models_verdict(self):
        self.assertTrue(verdict_runs.both_sides([ACTED, HUMAN], False, RULE))
        self.assertTrue(verdict_runs.both_sides([HUMAN], True, RULE), "the model judged an agent")
        self.assertFalse(verdict_runs.both_sides([ONE_CLICK, HUMAN], False, RULE), "one click is no agent's part")
        self.assertFalse(verdict_runs.both_sides([ACTED, run("human", 61, 62, 15, 0.08)], True, RULE),
                         "a human's run too fast for a hand")


class WithAgent(unittest.TestCase):
    """The class of a session with agent evidence: with_agent(runs, handoffs, says_agent, named, rule, reasons)."""

    def judged(self, runs, named, says_agent=False):
        reasons = []
        return verdict_runs.with_agent(runs, timeline.handoffs(runs), says_agent, named, RULE, reasons), reasons

    def test_a_name_not_listed_with_a_human_run_alone_is_human_plus_agent(self):
        for named in (None, MANUS):
            with self.subTest(named=named):
                self.assertEqual(self.judged([HUMAN], named), ("mixed", []))
        self.assertEqual(self.judged([ACTED], MANUS), ("agent", []), "no human run long enough")

    def test_a_listed_name_with_a_human_run_and_no_hand_off_is_the_agents_with_one_reason(self):
        for says_agent in (False, True):
            with self.subTest(says_agent=says_agent):
                cls, reasons = self.judged([HUMAN], MUSE, says_agent)
                self.assertEqual((cls, [(r["id"], r["value"]) for r in reasons]),
                                 ("agent", [("behavior.humanlike-cloud-agent", "muse")]))
                self.assertIn("Muse", reasons[0]["text"])

    def test_a_listed_name_whose_agent_part_is_one_click_is_the_agents_despite_a_hand_off(self):
        runs = [ONE_CLICK, HUMAN]
        self.assertTrue(timeline.handoffs(runs))
        cls, reasons = self.judged(runs, MUSE)
        self.assertEqual((cls, len(reasons)), ("agent", 1))

    def test_a_listed_name_with_both_sides_and_a_hand_off_is_human_plus_agent(self):
        self.assertEqual(self.judged([ACTED, HUMAN], MUSE), ("mixed", []))
        self.assertEqual(self.judged([ONE_CLICK, HUMAN], MUSE, says_agent=True), ("mixed", []), "the model said agent")


class HandoffOnlyNames(unittest.TestCase):
    def test_every_name_listed_is_a_cloud_agent_of_the_lists_with_why(self):
        entries = {entry["id"]: entry for entry in datafiles.load("data/lists/names.json")["names"]}
        listed = RULE["handoff_only"]
        self.assertLessEqual({"muse", "grok-bot"}, set(listed))
        for list_id, why in listed.items():
            with self.subTest(list_id):
                self.assertIn(list_id, entries)
                self.assertEqual(entries[list_id]["kind"], "cloud-agent")
                self.assertTrue(why.strip())


class Segments(unittest.TestCase):
    def test_the_segments_a_verdict_keeps_never_overlap_and_their_counts_stay(self):
        """A typing burst begun before the scrolls that came during it: its run starts before the run ahead of it
        ends, as the timeline orders steps by their last input; the segment kept starts where that run ended."""
        runs = (run("human", 0, 26, 4, 0.1), run("unsure", 22, 45, 1, 0.5), run("human", 46, 70, 6, 0.1))
        found = verdict.decide(evidence(behavior_result=behavior("human", *runs)))
        starts = [(s["start"], s["end"]) for s in found["segments"]]
        self.assertEqual(starts, [(runs[0]["start"], runs[0]["end"]), (runs[0]["end"], runs[1]["end"]),
                                  (runs[2]["start"], runs[2]["end"])])
        self.assertEqual([(s["model_who"], s["n"]) for s in found["segments"]], [("human", 4), ("unsure", 1),
                                                                                  ("human", 6)])

    def test_an_agent_run_the_assistive_exception_does_not_count_is_nobodys(self):
        """Keyboard navigation without a pointer is not treated as agent behaviour (behavior.assistive): the Human on
        thin evidence it leaves keeps no Agent segment and no agent share, its run's own label in model_who."""
        found = verdict.decide(evidence(behavior_result=behavior("agent", AGENT_RUN),
                                        assistive={"keys": 40, "pointer_moves": 0}))
        self.assertEqual(found["class"], "not_sure")
        self.assertEqual([(s["who"], s["model_who"]) for s in found["segments"]], [("unsure", "agent")])
        self.assertEqual(found["shares"]["agent"], 0.0)

    def test_a_human_on_thin_evidence_has_no_agent_segment(self):
        """Agent evidence of one kind does not count (behavior.one-kind): the runs the timeline gave an agent are
        nobody's, as the class says, their own label kept in model_who."""
        result = behavior("unsure", run("agent", 0, 20, 3, 0.9))
        result["evidence"]["one_kind"] = "approach"
        found = verdict.decide(evidence(behavior_result=result))
        self.assertEqual(found["class"], "not_sure")
        self.assertEqual([(s["who"], s["model_who"]) for s in found["segments"]], [("unsure", "agent")])
        self.assertEqual(found["shares"]["agent"], 0.0)

    def test_a_segment_never_begins_where_the_one_before_it_did(self):
        """The segments table keys a segment by its start (schema.sql): a typing burst whose segment would begin where
        a click's point run ahead of it is would replace that run there, so it begins a millisecond later."""
        runs = [run("human", 50, 50, 1, 0.1), run("agent", 40, 55, 6, 0.9), run("agent", 55, 55, 1, 0.9)]
        starts = [(s["start"] - T0, s["end"] - T0) for s in verdict_runs.segments(runs, "mixed")]
        self.assertEqual(starts, [(50 * S, 50 * S), (50 * S + 1, 55 * S), (55 * S, 55 * S)])


class HumanRun(unittest.TestCase):
    """The verdict's human_run: whether behaviour found a human's run long enough to count as one side of a Human +
    agent session (long_runs), whatever the class. A visit's merge reads it for a tab on thin evidence beside an agent
    tab (visit_verdict.py, owner list B5)."""

    def test_a_human_on_thin_evidence_with_a_run_long_enough_has_one(self):
        found = verdict.decide(evidence(behavior_result=behavior("unsure", ACTED, run("human", 61, 64, 3, 0.1))))
        self.assertEqual((found["class"], found["human_run"]), ("not_sure", True))

    def test_a_run_with_too_few_steps_or_too_little_time_is_none(self):
        for short in (run("human", 61, 120, 2, 0.1), run("human", 61, 63.9, 3, 0.1)):
            found = verdict.decide(evidence(behavior_result=behavior("unsure", ACTED, short)))
            self.assertEqual((found["class"], found["human_run"]), ("not_sure", False), short)

    def test_a_run_counts_by_its_own_start_where_its_segment_begins_later(self):
        """A typing burst begun before the run ahead of it ended: its segment begins where that run ended, less than
        3 s before its end, while the run itself lasts 4.5 s."""
        runs = (run("unsure", 0, 26, 1, 0.5), run("human", 22, 26.5, 3, 0.1))
        found = verdict.decide(evidence(behavior_result=behavior("unsure", *runs)))
        segment = found["segments"][-1]
        self.assertLess(segment["end"] - segment["start"], RULE["min_span_s"] * S)
        self.assertEqual((found["class"], found["human_run"]), ("not_sure", True))

    def test_without_a_behaviour_timeline_there_is_none(self):
        self.assertFalse(verdict.decide(evidence(behavior_result=too_little()))["human_run"])
        self.assertFalse(verdict.decide(evidence())["human_run"])
        bot = verdict.decide(evidence(uas=UPTIMEROBOT, behavior_result=behavior("human", HUMAN)))
        self.assertEqual((bot["class"], bot["human_run"]), ("bot", False))
        never_shown = verdict.decide(evidence(pages=[{"t": T0, "prerendered": True, "shown": False}]))
        self.assertEqual((never_shown["class"], never_shown["human_run"]), ("excluded", False))


class SessionStart(unittest.TestCase):
    def test_moments_count_from_the_earliest_page_whatever_the_page_order(self):
        """A session begun on a page left open for 30 minutes numbers its later pages from 1 again, so the page order
        (page numbers first) can put a later page first; a hand-off is said from the session's earliest page."""
        runs = (run("human", 0, 30, 6, 0.1), run("agent", 31, 60, 8, 0.95))
        pages = [{"t": T0 + 20 * S}, {"t": T0}]  # the later page first, as its number (1) puts it
        found = verdict.decide(evidence(hits=[hit("env.product.claude-chrome-indicator")], pages=pages,
                                        behavior_result=behavior("agent", *runs)))
        self.assertEqual(found["class"], "mixed")
        (handoff,) = [r for r in found["reasons"] if r["id"] == "behavior.handoff"]
        self.assertEqual(handoff["facts"]["at"], 31)


    def test_a_hand_off_is_said_in_whole_seconds_down_as_the_player_says_it(self):
        """33.75 s in is 0:33 on the replay's clock (markers.clock): the reason kept without the replay's start says
        the same moment."""
        runs = (run("human", 0, 30, 6, 0.1), run("agent", 33.75, 60, 8, 0.95))
        found = verdict.decide(evidence(hits=[hit("env.product.claude-chrome-indicator")], pages=[{"t": T0}],
                                        behavior_result=behavior("agent", *runs)))
        (handoff,) = [r for r in found["reasons"] if r["id"] == "behavior.handoff"]
        self.assertEqual(handoff["facts"]["at"], 33)

if __name__ == "__main__":
    unittest.main()
