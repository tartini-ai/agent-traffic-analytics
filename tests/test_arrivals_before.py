"""The fast-arrival check for 0.6.5 (B3, the owner list's O2 (b)), only taking agent evidence away: a press arrives fast
only when its path does and so does the path's own part after the press before it. One fast approach followed by quick
presses with tiny moves in between is one fast arrival, not several. The movements counted, the stretch the check covers
and the paths approach_speed.py reads stay as they were; where the check held only as it read the session before, the
stretch where its arrivals gathered stays an edge of the timeline (test_checks_before.py has the rest of B3's checks).

    python3 -I -m unittest discover -s tests -p test_arrivals_before.py -v      (from the AgentCake folder)
"""
import os
import random
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake.detect import approach_speed, arrival, model  # noqa: E402
from test_checks_before import as_before, ev, mouse_click  # noqa: E402
from test_checks_before import fast_approach_then_a_tiny_move, four_approaches_pressed_twice  # noqa: E402


class FastArrivalsAfterThePressBefore(unittest.TestCase):
    PARAMS = model.load_params()

    def test_a_press_after_a_tiny_move_is_no_fast_arrival_of_its_own(self):
        events = fast_approach_then_a_tiny_move()
        whole = arrival.end_shares(events, self.PARAMS["arrival"])
        own = arrival.own_end_shares(events, self.PARAMS["arrival"])
        self.assertEqual([press for _, press, _ in whole], [1400.0, 1430.0])
        self.assertTrue(all(share >= self.PARAMS["arrival"]["fast_end_share"] for _, _, share in whole))
        self.assertEqual(own[1], None)  # the second press's own part is one move of 1 px
        self.assertEqual(own[0], whole[0][2])  # the first has no press before it: its own part is the whole path

    def test_such_presses_count_as_movements_that_did_not_arrive_fast(self):
        found = arrival.judge(four_approaches_pressed_twice(), self.PARAMS["arrival"])
        self.assertEqual((found["movements"], found["fast"], found["holds"]), (8, 4, False))

    def test_the_reading_before_counts_the_whole_paths(self):
        found = arrival.judge(four_approaches_pressed_twice(), self.PARAMS["arrival"], own_part=False)
        self.assertEqual((found["movements"], found["fast"], found["holds"]), (8, 8, True))

    def test_approach_speed_reads_the_same_paths_as_before(self):
        paths = list(arrival.aimed_paths(fast_approach_then_a_tiny_move(), self.PARAMS["arrival"]))
        self.assertEqual([press for press, _ in paths], [1400.0, 1430.0])
        self.assertEqual(paths[1][1][0], (1000.0, 100, 520))  # the second path reaches back across the first press
        found = approach_speed.approaches(fast_approach_then_a_tiny_move(), self.PARAMS["approach_speed"])
        self.assertEqual([press for _, press, _, _ in found], [1400.0])

    def test_it_can_only_take_fast_arrivals_away(self):
        """On made-up sessions of every shape: the movements counted and the stretch covered are the whole paths' (what
        the check read before), and the fast arrivals are a part of the whole paths' fast arrivals."""
        params = self.PARAMS["arrival"]
        rng = random.Random(64)
        for case in range(300):
            events, t, x, y = [], 1000.0, 400, 300
            for _ in range(rng.randint(8, 30)):
                for _ in range(rng.choice((1, 2, 6, 12, 25))):  # moves at a steady, rising or falling pace
                    t += rng.choice((8, 16, 25, 40, 120, 260))
                    x, y = x + rng.randint(-60, 60), y + rng.randint(-60, 60)
                    events.append(ev(t, "mousemove", cx=x, cy=y))
                for _ in range(rng.choice((1, 1, 2, 3))):  # a press, sometimes pressed again after a tiny move
                    t += rng.choice((5, 30, 120))
                    events += [ev(t, "mousedown", cx=x, cy=y), ev(t + 8, "mouseup", cx=x, cy=y),
                               mouse_click(t + 9, x, y)]
                    t += 12
                    x += rng.choice((0, 1))
                    events.append(ev(t, "mousemove", cx=x, cy=y))
            whole = arrival.end_shares(events, params)
            found, before = arrival.judge(events, params), arrival.judge(events, params, own_part=False)
            with self.subTest(case=case):
                if len(whole) < params["min_fast"]:
                    self.assertIsNone(found)
                    continue
                was = [share >= params["fast_end_share"] for _, _, share in whole]
                self.assertEqual((found["movements"], before["movements"]), (len(whole), len(whole)))
                self.assertEqual(before["fast"], sum(was))
                self.assertLessEqual(found["fast"], sum(was))
                own = arrival.own_end_shares(events, params)  # movement by movement, a fast one is fast both ways
                self.assertEqual(found["fast"], sum(w and o is not None and o >= params["fast_end_share"]
                                                    for w, o in zip(was, own)))
                self.assertTrue(before["holds"] or not found["holds"])
                self.assertEqual(found["span"], before["span"])


class FastArrivalsAsBefore(unittest.TestCase):
    """model.judge_session where fast arrivals held only as the check read them before."""

    def test_the_stretch_where_they_gathered_stays_an_edge_of_the_timeline(self):
        events = four_approaches_pressed_twice()
        result, before = model.judge_session(events), as_before(model.judge_session)(events)
        self.assertIn("fast_arrivals", before["basis"])
        self.assertNotIn("fast_arrivals", result["basis"])
        [stretch] = [c for c in before["timeline"]["checks"] if c["check"] == "fast_arrivals"]
        self.assertIn(stretch, result["timeline"]["bounds"])
        self.assertEqual(result["loose"]["basis"], before["basis"])


if __name__ == "__main__":
    unittest.main()
