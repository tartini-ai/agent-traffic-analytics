"""A turn is its actor's actions as All actions lists them (agentcake/api/session_tabs.py, session.py, actions.py): the
second review of owner list item 4, and its check.

    python3 -I -m unittest discover -s tests -p test_api_tab_turns_actions.py -v      (from the AgentCake folder)

An action has one actor: keys on one field join only while the same actor presses them, so a turn that begins with a
key is told; a wheel and the scroll it causes are one scroll, its wheel's. A run holds an action All actions gives its
actor (the run the action falls in, as who_at finds it), so an unsure click on a run's edge gives the next run's agent
no turn; a tab whose judge kept a hand-off begins with the actor its judge hands off from. Beside an agent's tab, a tab
on limited evidence counts by its human runs long enough to count (detect/verdict_runs.py long_runs), not by a shorter
one; a run whose stored start is not its judge's counts by its steps. A tab whose judge kept its hand-offs changes actor
only where its judge marked one, as its page of one tab tells it, so an idle tab beside it changes nothing; a verdict
kept before its judge kept them has them where its actions change actor. Two tabs' actions at one moment, with no run
going on, are told in the tabs' order.
"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
import test_api_tab_turns as turns  # noqa: E402
from test_api_tab_turns import WITH_CLAUDE, TurnsCase  # noqa: E402
from test_api_tabs import CLAUDE, FIRST, SECOND, T0, click  # noqa: E402
from test_judging import S  # noqa: E402


def key(t, target="#q"):
    """A key pressed on a field (cake.js keeps the key's class, never the key)."""
    return {"t": t, "ty": "keydown", "kc": "letter", "s": target, "tr": 1}


def wheel(t):
    """A wheel turned over #main."""
    return {"t": t, "ty": "wheel", "dy": 120, "s": "#main"}


def scrolled(t):
    """The scroll a wheel caused, which the browser reports after it."""
    return {"t": t, "ty": "scroll", "y": 120}


def whose(detail, tab=None):
    """(ms, who) of each action All actions lists, pages opened aside."""
    return [(action["at_ms"], action["who"]) for action in detail["actions"]
            if not action["what"].startswith("Open ") and (tab is None or action["tab"] == tab)]


class KeysOfTwoActors(TurnsCase):
    """Keys on one field, the first in an unsure run and the next in the human's: two actions, the second the human's,
    which tells the human's turn before the judge's hand-off to Claude at 5 s (once on each timeline)."""

    def keys_then_claude(self):
        self.tab(FIRST, T0, "/", [key(T0 + 0.8 * S), key(T0 + S)] + [click(T0 + t * S) for t in (5, 6, 7)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 5 * S, "from": "human", "to": "agent"}]),
                    runs=[(T0 + 0.5 * S, T0 + 0.8 * S, "unsure"), (T0 + S, T0 + 3 * S, "human"),
                          (T0 + 5 * S, T0 + 7 * S, "agent")])

    def test_in_a_session_of_one_tab(self):
        self.keys_then_claude()
        detail = self.page(FIRST)
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])
        self.assertEqual(whose(detail)[:2], [(800, "unsure"), (S, "human")])
        self.assert_shares(detail, {"human": 20, "agent": 60, "unsure": 20})

    def test_beside_a_humans_click_in_another_tab(self):
        self.keys_then_claude()
        self.tab(SECOND, T0 + 2 * S, "/shop", [click(T0 + 3 * S)])
        self.judged(SECOND, "human")
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])
        self.assertEqual(detail["tabs"][0]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])


class AnUnsureClick(TurnsCase):
    """Claude's only click, on the edge of an unsure run and its agent run, is unsure in All actions (who_at: the first
    run it falls in): Claude took no turn, as both shares say."""

    def test_on_the_edge_of_an_agents_run(self):
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 2 * S)])
        self.tab(SECOND, T0 + 0.5 * S, "/shop", [click(T0 + 3 * S)])
        self.judged(FIRST, "human", runs=[(T0 + S, T0 + 2 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 2.5 * S, T0 + 3 * S, "unsure"),
                                                   (T0 + 3 * S, T0 + 4 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (WITH_CLAUDE, []))
        self.assertEqual(whose(detail, tab=2), [(3 * S, "unsure")])
        self.assert_shares(detail, {"human": 67, "agent": 0, "unsure": 33})

    def test_nor_does_one_begin_the_first_turn_of_a_session_of_one_tab(self):
        """Its summary tells the human's turn, the first run with an action of its actor's."""
        self.tab(FIRST, T0, "/", [click(T0 + S)] + [click(T0 + t * S) for t in (3, 4, 5)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[]),
                    runs=[(T0 + 0.5 * S, T0 + S, "unsure"), (T0 + S, T0 + 2 * S, "agent"),
                          (T0 + 3 * S, T0 + 5 * S, "human")])
        detail = self.page(FIRST)
        self.assertEqual(detail["title"], WITH_CLAUDE)
        self.assertTrue(detail["summary"].startswith("A human was active from 0:03"), detail["summary"])


class ARunThatCounts(TurnsCase):
    """Beside Claude's tab, a tab on limited evidence counts by its human run that counted (three or more steps over
    three seconds or more): its click in a half-second human run after Claude's clicks is nobody's, and the human does
    not come back."""

    def test_a_shorter_human_run_counts_for_nothing(self):
        self.tab(FIRST, T0, "/", [click(T0 + t * S) for t in (1, 3, 5, 10.2)])
        self.tab(SECOND, T0 + 5.5 * S, "/shop", [click(T0 + 6 * S), click(T0 + 7 * S)])
        self.thin(FIRST, "not_sure", human_run=True,
                  runs=[(T0 + S, T0 + 5 * S, "human", 4), (T0 + 10 * S, T0 + 10.5 * S, "human", 1)])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 6 * S, T0 + 7 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 6 * S, "to": "agent"}])
        self.assertEqual(whose(detail, tab=1)[-1], (10.2 * S, "unsure"))
        self.assert_shares(detail, {"human": 50, "agent": 33, "unsure": 17})


class AnIdleTab(TurnsCase):
    """A tab whose judge kept its hand-offs, none here, beside a tab where nobody acted: its human's click at 1 s and
    the agent's at 4 s are told as its page of one tab tells them, with no hand-off between."""

    def human_then_claude(self):
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 4 * S)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[]),
                    runs=[(T0 + S, T0 + 3 * S, "human"), (T0 + 3.5 * S, T0 + 5 * S, "agent")])

    def test_alone(self):
        self.human_then_claude()
        detail = self.page(FIRST)
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (WITH_CLAUDE, []))

    def test_beside_an_idle_tab(self):
        self.human_then_claude()
        self.tab(SECOND, T0 + 2 * S, "/shop")
        self.thin(SECOND)
        detail = self.page(FIRST, SECOND)
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (WITH_CLAUDE, []))
        self.assertEqual(detail["tabs"][0]["handoffs"], [])

    def test_made_up_tabs_alone_and_beside_one(self):
        """Made-up tabs of a person and Claude, their judge's hand-offs at the new actor's first click (OneStory): the
        title, the hand-offs and the share alone are the ones beside an idle tab, and the tab's own hand-offs too."""
        rng = random.Random(4652)
        for case in range(40):
            with self.subTest(case=case):
                self.alone_and_beside(rng, case)

    def alone_and_beside(self, rng, case):
        epoch = T0 + case * 40 * S
        raw, runs, verdict_class, judge = turns.OneStory.made_up(rng, "mixed", epoch)
        alone, beside, idle = (f"{case:04x}{n}".ljust(32, "e") for n in range(3))
        pages = []
        for visit, sids in ((f"{case:04x}1".ljust(32, "d"), (alone,)), (f"{case:04x}2".ljust(32, "d"), (beside, idle))):
            self.tab(sids[0], epoch, "/", raw)
            self.judged(sids[0], verdict_class, judge, runs)
            if len(sids) > 1:
                self.tab(idle, epoch + S // 2, "/shop")
                self.thin(idle)
            visit_rows.joined(self.con, visit, [(sid, f"w{n}") for n, sid in enumerate(sids, 1)])
            pages.append(self.get(f"/api/session/{visit}", "session"))
        one, two = pages
        told = lambda detail: (detail["title"], detail["timeline"]["handoffs"], detail["session"]["share"])  # noqa
        self.assertEqual(told(two), told(one), (raw, runs, judge))
        self.assertEqual(two["tabs"][0]["handoffs"], one["timeline"]["handoffs"], (raw, runs, judge))


class ActionsAtOneMoment(TurnsCase):
    """Claude clicks at 1 s; at 2 s the human in the first tab and Claude in the second click together. No run of the
    human's goes on, so Claude's click takes the turn back: two hand-offs at 2 s, in the tabs' order."""

    def test_two_tabs_act_together(self):
        self.tab(FIRST, T0, "/", [click(T0 + 2 * S)])
        self.tab(SECOND, T0 + 0.5 * S, "/shop", [click(T0 + S), click(T0 + 2 * S)])
        self.judged(FIRST, "human")
        self.judged(SECOND, "agent", CLAUDE)
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "Claude in Chrome, then a human, then Claude in Chrome again")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 2 * S, "to": "human"},
                                                          {"at_ms": 2 * S, "to": "agent"}])


class AWheelAndItsScroll(TurnsCase):
    """A person's wheel at the end of their run, and the scroll it causes, which the browser reports 40 ms later, in
    Claude's run: one scroll, the person's (Codex's check of the second review, 1)."""

    def test_the_scroll_stays_with_its_wheel(self):
        self.tab(FIRST, T0, "/", [click(T0 + S), wheel(T0 + 4990), scrolled(T0 + 5030)]
                 + [click(T0 + t * S) for t in (6, 7)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 6 * S, "from": "human", "to": "agent"}]),
                    runs=[(T0 + S, T0 + 5 * S, "human"), (T0 + 5020, T0 + 7 * S, "agent")])
        detail = self.page(FIRST)
        self.assertEqual(whose(detail), [(S, "human"), (4990, "human"), (6 * S, "agent"), (7 * S, "agent")])
        self.assert_shares(detail, {"human": 50, "agent": 50, "unsure": 0})


class AHumanRunStoredShorter(TurnsCase):
    """Beside Claude's tab, a tab on limited evidence whose only human run counted for its judge (three steps from 1 s
    to 4 s) is stored from 1.5 s, where the unsure run before it ended (stored runs never overlap): it counts by its
    steps, so its clicks are the person's (Codex's check, 2). A run of three steps over less than a second, begun after
    the runs before it ended, did not count, and its clicks are no one's."""

    def test_its_clicks_are_the_persons(self):
        self.tab(FIRST, T0, "/", [click(T0 + t * S) for t in (2, 3, 4)])
        self.tab(SECOND, T0 + 5 * S, "/shop", [click(T0 + 6 * S)])
        self.thin(FIRST, "not_sure", human_run=True,
                  runs=[(T0 + 0.5 * S, T0 + 1.5 * S, "unsure"), (T0 + 1.5 * S, T0 + 4 * S, "human", 3)])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 6 * S, T0 + 7 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 6 * S, "to": "agent"}])
        self.assert_shares(detail, {"human": 75, "agent": 25, "unsure": 0})

    def test_a_short_run_after_the_others_counts_for_nothing(self):
        self.tab(FIRST, T0, "/", [click(T0 + t * S) for t in (1, 3, 5, 10, 10.4, 10.8)])
        self.tab(SECOND, T0 + 5.5 * S, "/shop", [click(T0 + 6 * S), click(T0 + 7 * S)])
        self.thin(FIRST, "not_sure", human_run=True,
                  runs=[(T0 + S, T0 + 5 * S, "human", 3), (T0 + 10 * S, T0 + 10.8 * S, "human", 3)])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 6 * S, T0 + 7 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual([who for _, who in whose(detail, tab=1)], ["human"] * 3 + ["unsure"] * 3)


class AClickOnARunsEdge(TurnsCase):
    """A click at 1 s, where an unsure run ends and the human's begins: All actions finds it in the unsure run, its
    judge in the human's (detect/handoff.py, ends included), from which it marks the hand-off to Claude at 5 s; the
    human only moves the pointer after it. The click stays unsure, and the human's turn is told before Claude's, the
    hand-off once on each timeline (Codex's check, 3)."""

    def edge_then_claude(self):
        self.tab(FIRST, T0, "/", [click(T0 + t * S) for t in (1, 5, 6, 7)])
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[{"t": T0 + 5 * S, "from": "human", "to": "agent"}]),
                    runs=[(T0 + 0.5 * S, T0 + S, "unsure"), (T0 + S, T0 + 3 * S, "human"),
                          (T0 + 5 * S, T0 + 7 * S, "agent")])

    def assert_told(self, detail):
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])

    def test_alone(self):
        self.edge_then_claude()
        detail = self.page(FIRST)
        self.assert_told(detail)
        self.assertEqual(whose(detail)[0], (S, "unsure"))

    def test_beside_an_idle_tab(self):
        self.edge_then_claude()
        self.tab(SECOND, T0 + 2 * S, "/shop")
        self.thin(SECOND)
        detail = self.page(FIRST, SECOND)
        self.assert_told(detail)
        self.assertEqual(detail["tabs"][0]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])

    def test_beside_a_humans_click(self):
        self.edge_then_claude()
        self.tab(SECOND, T0 + 2 * S, "/shop", [click(T0 + 3 * S)])
        self.judged(SECOND, "human")
        detail = self.page(FIRST, SECOND)
        self.assert_told(detail)
        self.assertEqual(detail["tabs"][0]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])


class AVerdictKeptBefore(TurnsCase):
    """A Human + agent verdict kept before its judge kept hand-offs (its replay freed, its verdict stands): its
    hand-offs are where the actions All actions lists change actor, at the new actor's first action, so its track, its
    title and the session tell one story (Codex's check, 4)."""

    def claude_then_a_human(self):
        """Claude clicks at 1 s and 2 s; the human moves the pointer from 4 s to 5 s and clicks first at 7 s."""
        self.tab(FIRST, T0, "/", [click(T0 + t * S) for t in (1, 2, 7)])
        self.judged(FIRST, "mixed", dict(CLAUDE), runs=[(T0 + S, T0 + 2 * S, "agent"),
                                                         (T0 + 4 * S, T0 + 5 * S, "human"),
                                                         (T0 + 5.5 * S, T0 + 6.5 * S, "unsure"),
                                                         (T0 + 7 * S, T0 + 8 * S, "human")])

    def test_alone(self):
        self.claude_then_a_human()
        detail = self.page(FIRST)
        self.assertEqual(detail["title"], "Claude in Chrome, then a human")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 7 * S, "to": "human"}])

    def test_beside_an_idle_tab(self):
        self.claude_then_a_human()
        self.tab(SECOND, T0 + 3 * S, "/shop")
        self.thin(SECOND)
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "Claude in Chrome, then a human")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 7 * S, "to": "human"}])
        self.assertEqual(detail["tabs"][0]["handoffs"], [{"at_ms": 7 * S, "to": "human"}])

    def test_an_agent_that_only_moved_the_pointer(self):
        """No hand-off to it or from it, as its title says."""
        self.tab(FIRST, T0, "/", [click(T0 + t * S) for t in (1, 2, 6, 7)])
        self.judged(FIRST, "mixed", dict(CLAUDE), runs=[(T0 + S, T0 + 3 * S, "human"),
                                                         (T0 + 4 * S, T0 + 5 * S, "agent"),
                                                         (T0 + 6 * S, T0 + 8 * S, "human")])
        detail = self.page(FIRST)
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (WITH_CLAUDE, []))


if __name__ == "__main__":
    unittest.main()
