"""Made-up tabs at the edges of their runs (agentcake/api/session.py, session_tabs.py, actions.py): owner list item 4,
the check of its second review.

    python3 -I -m unittest discover -s tests -p test_api_tab_turns_edges.py -v      (from the AgentCake folder)

A Human + agent tab's stored runs touch (one begins where the one before it ended) or not, with clicks on their edges
and a wheel whose scroll the browser reports in the next run; its judge's hand-offs are the ones detect/handoff.py finds
from its runs and its raw actions (ends included), or it kept none (a verdict kept before). Alone and beside an idle
tab, the title, the hand-offs and the share are the same, and so are the tab's own hand-offs; each "then" of the title
is one of the timeline's hand-offs, to the actor it names; each action's actor is the run its moment falls in (a
scroll's, its wheel's). A known limitation: where the new actor's only action is on the edge its run shares with the run
before, its judge marks the hand-off at the next action after that edge, past the new actor's run (detect/handoff.py
_first_action), at times the previous actor's, so two hand-offs fall at one moment; the page of one tab marks them as
its judge kept them, as the reasons name them, which its title does not tell, and the session tells its title's turns. A
tab on limited evidence counts every human run its judge counted, though storage moved its start, and none with fewer
steps than a run needs. Two inputs the made-up tabs found are named: Claude's return on the edge of the human's run,
which the session tells beside an idle tab and the human's click on that edge does not take back; and a wheel whose
scroll the browser reports in the human's run, the run its judge hands off from, so the tab begins with the human's
turn. Without tabs, the title alone (agentcake/api/session_title.py): a side of a Human + agent session the page
lists an action of, but whose run no hand-off began, is "with … in the browser" beside the other's turns, the agent
as the human is.
"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
from test_api_tab_turns import CLAUDE_WITH_A_HUMAN, TurnsCase, moves  # noqa: E402
from test_api_tab_turns_actions import scrolled, wheel  # noqa: E402
from test_api_tabs import CLAUDE, FIRST, SECOND, T0, click  # noqa: E402
from test_judging import S  # noqa: E402
from agentcake.api import actions, session as session_api  # noqa: E402
from agentcake.detect import handoff, verdict_runs, visitor_actions  # noqa: E402
from agentcake.detect.verdict import load_settings  # noqa: E402

HUMANS = ("a human", "the human again")  # api.en.json title human_later, human_again


def made_up(rng, opened):
    """A Human + agent tab's raw input and its stored runs, two to four, each touching the one before it or after a
    gap, of a person, Claude or no one sure: clicks (on the run's start, maybe), a wheel 10 ms before the run's end
    whose scroll comes 40 ms later, or pointer moves only."""
    raw, runs, t = [], [], opened + S // 5
    for _ in range(rng.choice((2, 3, 4))):
        start = t + rng.choice((0, 0, S // 4, S))
        end = start + rng.choice((1, 2, 3)) * S
        shape = rng.random()
        if shape < 0.5:
            raw += [click(at) for at in sorted({start + rng.randrange(0, end - start + 1, S // 4)
                                                for _ in range(rng.choice((1, 2)))})]
        elif shape < 0.7:
            raw += [wheel(end - 10), scrolled(end + 30)]
        else:
            raw += moves(start + 10, 6)
        runs.append((start, end, rng.choice(("human", "agent", "unsure"))))
        t = end
    return sorted(raw, key=lambda record: record["t"]), runs


def judge_marks(raw, runs):
    """The hand-offs its judge would keep: detect/handoff.py over the runs, at the new actor's first raw action."""
    return handoff.handoffs([{"who": who, "start": start, "end": end} for start, end, who in runs],
                            action_times=visitor_actions.times(raw))


class MadeUpEdges(TurnsCase):
    def test_made_up_tabs(self):
        rng = random.Random(4654)
        for case in range(80):
            with self.subTest(case=case):
                self.one_tab(rng, case)

    def one_tab(self, rng, case):
        epoch = T0 + case * 40 * S
        raw, runs = made_up(rng, epoch)
        detail = dict(CLAUDE, handoffs=judge_marks(raw, runs)) if rng.random() < 0.7 else dict(CLAUDE)
        alone, beside, idle = (f"{case:04x}{n}".ljust(32, "e") for n in range(3))
        pages = []
        for visit, sids in ((f"{case:04x}1".ljust(32, "d"), (alone,)), (f"{case:04x}2".ljust(32, "d"), (beside, idle))):
            self.tab(sids[0], epoch, "/", raw)
            self.judged(sids[0], "mixed", detail, runs)
            if len(sids) > 1:
                self.tab(idle, epoch + S // 2, "/shop")
                self.thin(idle)
            visit_rows.joined(self.con, visit, [(sid, f"w{n}") for n, sid in enumerate(sids, 1)])
            pages.append(self.get(f"/api/session/{visit}", "session"))
        one, two = pages
        said, marks = (raw, runs, detail), detail.get("handoffs") or []
        past = any(not any(start <= mark["t"] <= end and who == mark["to"] for start, end, who in runs)
                   for mark in marks)  # the known limitation (see the module docstring)
        told = lambda page: (page["title"], page["session"]["share"]) + ((page["timeline"]["handoffs"],)  # noqa: E731
                                                                         if not past else ())
        self.assertEqual(told(two), told(one), said)
        self.assertEqual(two["tabs"][0]["handoffs"], one["timeline"]["handoffs"], said)
        self.assert_each_then_a_handoff(two if past else one, said)
        for action in one["actions"]:
            if not action["what"].startswith("Open "):
                run = actions.run_at(runs, epoch + action["at_ms"])
                self.assertEqual(action["who"], run[-1] if run else "unsure", (action, said))

    def assert_each_then_a_handoff(self, page, said):
        title, handoffs = page["title"], page["timeline"]["handoffs"]
        told = "A human" if title.startswith("A human, with ") else title.removesuffix(CLAUDE_WITH_A_HUMAN[16:])
        turns = told.split(", then ")
        self.assertEqual(len(turns) - 1, len(handoffs), (title, handoffs, said))
        self.assertEqual([handoff["to"] for handoff in handoffs],
                         ["human" if turn in HUMANS else "agent" for turn in turns[1:]], (title, said))


class CountingAsItsJudge(TurnsCase):
    """Made-up timelines of a tab on limited evidence, runs beginning before the one ahead of them ended or after it,
    stored as judging stores them (detect/verdict_runs.py segments: never overlapping)."""

    def test_made_up_timelines(self):
        rng, rule = random.Random(4655), load_settings()["mixed"]
        for case in range(300):
            with self.subTest(case=case):
                runs, end = [], S
                for _ in range(rng.choice((1, 2, 3, 4))):
                    end += rng.choice((S // 2, S, 3 * S))
                    runs.append({"who": rng.choice(("human", "agent", "unsure")), "start": end - rng.choice(
                        (S // 2, 2 * S, 3 * S, 5 * S)), "end": end, "n": rng.choice((1, 2, 3, 5)), "p": 0.5})
                stored = verdict_runs.segments(runs, "not_sure")
                sid = f"{case:04x}".ljust(32, "c")
                self.con.executemany("INSERT INTO segments(session_id, t_start, t_end, actor, n_actions) "
                                     "VALUES(?,?,?,?,?)", [(sid, run["start"], run["end"], run["who"], run["n"])
                                                           for run in stored])
                counted = actions.counting(self.con, sid)
                judged = [index for index, run in enumerate(runs)
                          if run in verdict_runs.long_runs(runs, "human", rule)]
                self.assertLessEqual({stored[index]["start"] for index in judged}, counted, (runs, stored))
                self.assertTrue(all(run["who"] == "human" and run["n"] >= rule["min_actions"]
                                    for run in stored if run["start"] in counted), (runs, stored))


class ClaudeBackOnAnEdge(TurnsCase):
    """Claude clicks at 0.7 s and 2.45 s, the human at 6.2 s and 6.7 s, and a click at 7.45 s falls where the human's
    run ends and Claude's begins: All actions finds it in the human's run, and its judge hands back to Claude there
    (the first action after the human's run, ends included). Beside an idle tab the session tells Claude's return, as
    the tab alone does (a hand-off after the tab's previous turn began, not only after its previous run ended), and
    the human's click on that edge does not take the turn back: Claude's turn has begun."""

    def clicks(self):
        self.tab(FIRST, T0, "/", [click(T0 + t) for t in (700, 2450, 6200, 6700, 7450)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 6200, "from": "agent", "to": "human"},
                                                          {"t": T0 + 7450, "from": "human", "to": "agent"}]),
                    runs=[(T0 + 450, T0 + 3450, "agent"), (T0 + 4450, T0 + 7450, "human"),
                          (T0 + 7450, T0 + 10450, "agent")])

    HANDOFFS = [{"at_ms": 6200, "to": "human"}, {"at_ms": 7450, "to": "agent"}]

    def assert_told(self, detail):
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"], detail["session"]["share"]),
                         ("Claude in Chrome, then a human, then Claude in Chrome again", self.HANDOFFS,
                          {"human": 60, "agent": 40, "unsure": 0}))

    def test_alone(self):
        self.clicks()
        self.assert_told(self.page(FIRST))

    def test_beside_an_idle_tab(self):
        self.clicks()
        self.tab(SECOND, T0 + 2 * S, "/shop")
        self.thin(SECOND)
        detail = self.page(FIRST, SECOND)
        self.assert_told(detail)
        self.assertEqual(detail["tabs"][0]["handoffs"], self.HANDOFFS)


class AScrollInTheHumansRun(TurnsCase):
    """The human turns the wheel at 3.19 s, at the end of an unsure run, and the browser reports its scroll at 3.23 s,
    in the human's run; Claude clicks at 10.2 s and 10.7 s. Its judge counts the scroll in the human's run and hands
    off from the human to Claude at 10.2 s; All actions joins the scroll to its wheel, unsure. The tab begins with the
    human's turn, at the human's last run before the hand-off, alone and beside an idle tab."""

    def scroll_then_claude(self):
        self.tab(FIRST, T0, "/", [wheel(T0 + 3190), scrolled(T0 + 3230), click(T0 + 10200), click(T0 + 10700)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 10200, "from": "human", "to": "agent"}]),
                    runs=[(T0 + 1200, T0 + 3200, "unsure"), (T0 + 3200, T0 + 6200, "human"),
                          (T0 + 6450, T0 + 8450, "unsure"), (T0 + 9450, T0 + 12450, "agent")])

    HANDOFFS = [{"at_ms": 10200, "to": "agent"}]

    def assert_told(self, detail):
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"], detail["session"]["share"]),
                         ("A human, then Claude in Chrome", self.HANDOFFS, {"human": 0, "agent": 67, "unsure": 33}))

    def test_alone(self):
        self.scroll_then_claude()
        self.assert_told(self.page(FIRST))

    def test_beside_an_idle_tab(self):
        self.scroll_then_claude()
        self.tab(SECOND, T0 + 2 * S, "/shop")
        self.thin(SECOND)
        detail = self.page(FIRST, SECOND)
        self.assert_told(detail)
        self.assertEqual(detail["tabs"][0]["handoffs"], self.HANDOFFS)


class ATurnNoHandOffBegan(unittest.TestCase):
    def test_a_side_no_hand_off_began_a_turn_of_is_in_the_browser(self):
        """Who is in the title is the verdict's, and each "then" is a hand-off its judge marked: a side of a Human +
        agent session with no turn told (the page lists an action of its, but no hand-off began its run) is in the
        browser beside the other's turns, the agent as the human is."""
        title = session_api.title
        runs, acted = [(0, 1, "human"), (2, 3, "agent")], [0.5, 2.5]
        self.assertEqual(title("agent", "human_agent", "mixed", "Muse", runs, handoffs=[], acted=acted),
                         "A human, with Muse in the browser")
        self.assertEqual(title("agent", "human_agent", "mixed", "Muse", [(0, 1, "agent"), (2, 3, "human")],
                               handoffs=[], acted=acted), "Muse, with a human in the browser")


if __name__ == "__main__":
    unittest.main()
