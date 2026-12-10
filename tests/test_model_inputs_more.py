"""The behaviour model's inputs, continued (agentcake/detect/model.py, features.py, pointer_features.py, arrival.py,
timeline.py): from the Codex review's fifth and sixth rounds, and from the review of those two rounds' own changes.
test_model_inputs.py has the earlier rounds.

    python3 -I -m unittest discover -s tests -p test_model_inputs_more.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

import cake_home  # noqa: E402
from agentcake.detect import features, model, segment, timeline  # noqa: E402
from test_model import ev  # noqa: E402


def setUpModule():
    cake_home.scratch(unittest.addModuleCleanup)  # the lists in use are read from the data folder


class FifthRound(unittest.TestCase):
    """From the review's fifth round."""

    def test_a_move_dispatched_after_a_press_in_its_millisecond_keeps_the_offset(self):
        """The window moved 40 px between the hand's moves and the press: the move dispatched right after the press,
        stamped its millisecond, reports the new offset as well, so the press's offset did not jump."""
        from test_features import ev as raw, feats, move
        session = [move(0, 300, 200, sx=340, sy=347, pg="/"), move(20, 310, 200, sx=350, sy=347, pg="/"),
                   raw(5000, "mousedown", cx=320, cy=210, sx=400, sy=357, pg="/", d=1),
                   move(5000, 320, 210, sx=400, sy=357, pg="/"),
                   raw(5080, "contextmenu", cx=320, cy=210, sx=400, sy=357, pg="/")]
        self.assertEqual(feats(session[2:], session)["screen_offset_jump"], 0.0)


    def test_the_timeline_reads_no_scripted_move_as_an_approach(self):
        """A page that dispatches moves before each click lends the click no hand's approach."""
        scripted = [ev(4000 + 10 * k, "mousemove", cx=10 * k, cy=5 * k, tr=0) for k in range(20)]
        clicked = [ev(0, "mousemove", cx=1, cy=1), ev(5000, "click", cx=200, cy=100, d=1, pt="mouse")]
        found = timeline.actions(sorted(clicked + scripted, key=lambda e: e["t"]), session_start=0)
        self.assertEqual(found[0]["features"], timeline.actions(clicked, session_start=0)[0]["features"])

    def test_scripted_moves_are_no_hand_gliding(self):
        moves = [ev(1000 + 10 * k, "mousemove", cx=3 * k, cy=2 * k, tr=0) for k in range(30)]
        segments = features.session_features(moves)
        rules = [step["rules"] for step in model.movement_evidence(segments)]
        self.assertFalse(any(model.GLIDES in fired for fired in rules), rules)


    def test_a_colour_depth_written_as_text_is_no_second_depth(self):
        from agentcake.detect import weak
        pages = [{"env": {"screen": {"w": 1280, "h": 800, "cd": depth}}} for depth in (24, "24")]
        self.assertEqual(weak.facts({"pages": pages}, [], [])["color_depths"], [24])

    def test_a_finger_still_on_the_screen_holds_the_press_when_another_lifts(self):
        """Two fingers down, one lifted: the other still scrolls the page 600 ms later (a touchscreen laptop)."""
        events = [ev(1000, "pointerdown", pt="touch", pid=1), ev(1000, "touchstart"),
                  ev(1100, "pointerdown", pt="touch", pid=2), ev(1100, "touchstart"),
                  ev(1300, "pointerup", pt="touch", pid=1), ev(1300, "touchend"), ev(1900, "scroll", x=0, y=120)]
        index = features.SessionIndex(events, segment.load_params()["features"])
        self.assertTrue(index.scroll_input_before(1900))

    def test_the_evaluation_reads_a_phone_as_the_server_does(self):
        from agentcake.evaluation import evidence as evaluation_evidence
        phone = {"userAgent": "iPhone", "uaData": {"mobile": True}, "anyPointer": ["coarse"], "maxTouchPoints": 5}
        built = evaluation_evidence.from_signals({"pages": [{"env": phone}]}, raw=[ev(1000, "click", cx=5, cy=5)])
        self.assertTrue(built["touch"])

    def test_a_move_recorded_twice_is_one_move_for_the_teleport_check(self):
        """A replay holds one move twice (one millisecond, one place): the step into it is from the move before both,
        as 0.6.3 read it; round 3's dispatch order compared it with its own copy, no step (four sessions of PostHog's
        Claude in Chrome and the demo stores lost their teleports)."""
        moves = [ev(1000, "mousemove", cx=900, cy=600), ev(1030, "mousemove", cx=100, cy=80),
                 ev(1030, "mousemove", cx=100, cy=80)]
        click = ev(1060, "click", cx=100, cy=80, d=1, pt="mouse")
        self.assertEqual(model.teleport_clicks(moves + [click]), [1060.0])
        apart = [ev(1000, "mousemove", cx=900, cy=600), ev(1030, "mousemove", cx=95, cy=80),
                 ev(1030, "mousemove", cx=100, cy=80)]  # two places in one millisecond: a hand on a coarse clock
        self.assertEqual(model.teleport_clicks(apart + [click]), [])


class SixthRound(unittest.TestCase):
    """From the review's sixth round."""

    def test_an_arrival_is_gated_on_where_the_pointer_was_at_each_moment(self):
        """Round 4 gave the grid the last move of a millisecond; the distance gate still read the first, so a 5 px path
        that began with a jump passed the 80 px gate and arrived fast."""
        from agentcake.detect import arrival
        path = [ev(1000, "mousemove", cx=0, cy=0), ev(1000, "mousemove", cx=100, cy=0)]
        path += [ev(1000 + 25 * k, "mousemove", cx=100 + k, cy=0) for k in range(1, 6)]
        events = path + [ev(1150, "mousedown", cx=105, cy=0, d=1)]
        self.assertEqual(arrival.end_shares(events, model.load_params()["arrival"]), [])

    def test_an_aimed_path_is_the_press_s_own_page_s(self):
        """The moves before a navigation are another document's places: the next page's first press has no path."""
        from agentcake.detect import arrival
        events = [ev(1000 + 16 * k, "mousemove", cx=98 + k, cy=300, pg="a") for k in range(3)]
        events.append(ev(1132, "mousedown", cx=700, cy=300, pg="b", d=1))
        self.assertEqual(list(arrival.aimed_paths(events, model.load_params()["arrival"])), [])

    def test_a_scripts_press_makes_no_scroll_the_visitors(self):
        """A widget's own pointerdown (isTrusted false) before its scrollTo: the scroll is the page's, no visitor action
        (it would release an indicator's tail for a visitor who did nothing)."""
        from agentcake.detect import visitor_actions
        events = [ev(5000, "pointerdown", tr=0), ev(5100, "scroll", x=0, y=300)]
        self.assertEqual(visitor_actions.times(events), [])

    def test_moves_without_a_place_lead_up_to_no_action(self):
        placeless = [ev(t, "mousemove") for t in (6500, 8000, 9500)]
        click = [ev(9900, "mousemove", cx=300, cy=200), ev(10000, "click", cx=300, cy=200, d=1, pt="mouse")]
        self.assertEqual(timeline.actions(placeless + click, session_start=0)[0]["start"], 9900)

    def test_the_evaluation_says_a_phone_is_one_with_no_events(self):
        from agentcake.evaluation import evidence as evaluation_evidence
        phone = {"userAgent": "iPhone", "uaData": {"mobile": True}, "anyPointer": ["coarse"], "maxTouchPoints": 5}
        built = evaluation_evidence.from_signals({"pages": [{"env": phone}]})
        self.assertEqual((built["behavior"] or {}).get("evidence", {}).get("reason"), "touch")

    def test_the_evaluation_reads_the_user_agent_comparison_as_both_halves(self):
        from agentcake.evaluation import evidence as evaluation_evidence
        self.assertIn("page", evaluation_evidence.rule_halves("env.auto.collect-no-accept-language"))


class RoundsFiveAndSixReviewed(unittest.TestCase):
    """From the review of rounds 5 and 6's own changes."""

    def test_two_moves_of_one_millisecond_and_place_that_differ_are_two_moves(self):
        """Only a record recorded twice is one move: a move that reports its movement beside one that reports none is
        another record, and the step into the last move is from it (round 3's reading)."""
        moves = [ev(1000, "mousemove", cx=900, cy=600, mx=0, my=0), ev(1030, "mousemove", cx=100, cy=80, mx=115, my=0),
                 ev(1030, "mousemove", cx=100, cy=80, mx=0, my=0)]
        click = ev(1060, "click", cx=100, cy=80, d=1, pt="mouse")
        self.assertEqual(model.teleport_clicks(moves + [click]), [])

    def test_a_path_of_enough_samples_counts_whatever_its_moments(self):
        """Five samples at four moments are an aimed movement, as before: the moments decide its distance, not
        whether it counts (else slow paths leave the denominator and the fast share rises)."""
        from agentcake.detect import arrival
        path = [ev(1000, "mousemove", cx=0, cy=0), ev(1050, "mousemove", cx=40, cy=0),
                ev(1050, "mousemove", cx=45, cy=0), ev(1100, "mousemove", cx=90, cy=0),
                ev(1150, "mousemove", cx=120, cy=0)]
        events = path + [ev(1160, "mousedown", cx=120, cy=0, d=1)]
        self.assertEqual(len(arrival.end_shares(events, model.load_params()["arrival"])), 1)

    def test_a_window_move_recorded_in_the_press_s_millisecond_is_seen(self):
        """On a coarse clock a move, the geometry record of a 100 px window move and the press share a millisecond, in
        that order: the window's place before the move is the record before it."""
        from test_features import ev as raw, feats, move
        from test_pointer_features import geo
        session = [geo(0, 0, 0), move(4000, 300, 200, sx=300, sy=287, pg="/"),
                   move(5000, 300, 200, sx=300, sy=287, pg="/"), geo(5000, 100, 0),
                   raw(5000, "mousedown", cx=300, cy=200, sx=400, sy=287, pg="/", d=1)]
        self.assertEqual(feats(session[-1:], session)["screen_offset_jump"], 0.0)

    def test_two_fingers_lifted_together_end_the_press(self):
        """One touchend lifts both fingers whose pointerups came before it: a page's scroll after it is no finger's."""
        events = [ev(1000, "pointerdown", pt="touch", pid=1), ev(1000, "touchstart"),
                  ev(1100, "pointerdown", pt="touch", pid=2), ev(1100, "touchstart"),
                  ev(1300, "pointerup", pt="touch", pid=1), ev(1300, "pointerup", pt="touch", pid=2),
                  ev(1300, "touchend"), ev(1900, "scroll", x=0, y=120)]
        index = features.SessionIndex(events, segment.load_params()["features"])
        self.assertFalse(index.scroll_input_before(1900))

    def test_an_agent_run_begun_where_the_page_was_shown_again_begins_at_its_first_input(self):
        """The indicator stayed on while the page was hidden: no lighting is said at 20 s, but the agent's run still
        begins at its first input after the page was shown again (a wheel at 20.5 s), not at its click."""
        from test_timeline import hand_click, jump_click
        lit = {"marker": "claude-chrome.working", "product": "claude-chrome", "kind": "indicator", "from": 10000,
               "to": 12000, "went_off": False, "came_on": True}
        shown_again = dict(lit, **{"from": 20000, "to": 30000, "came_on": False})
        events = hand_click(2000) + hand_click(5000) + hand_click(8000) + [ev(20500, "wheel", dx=0, dy=100)]
        events += jump_click(23000)
        result = timeline.build(sorted(events, key=lambda e: e["t"]), turns=[lit, shown_again])
        agent = [run for run in result["runs"] if run["who"] == "agent"][-1]
        self.assertEqual(agent["start"], 20500)
        self.assertNotIn("lit", agent)


if __name__ == "__main__":
    unittest.main()
