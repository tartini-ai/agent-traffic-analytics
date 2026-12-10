"""Who acted when, on the page of a session (agentcake/api/session_tabs.py, session.py) and in the session list
(agentcake/api/rows.py): one reading tells the title, the timeline's hand-offs, the shares and each action's actor.

    python3 -I -m unittest discover -s tests -p test_api_tab_turns.py -v      (from the AgentCake folder)

Each tab is judged on its own, and the page puts their turns together (tests/test_api_tabs.py and
test_api_tabs_handoffs.py have the rest of the page). Reviews of owner list item 4 found the title, the hand-offs, the
shares and the actors telling different stories, as each came from its own reading. Here they tell one: a turn is an
actor's actions (a run of pointer moves only is none, as its judge marks no hand-off to it or from it, first or not);
"then" joins turns, one for each hand-off the timeline marks; who is in the title is the verdict's, and a side it has
that took no turn is told "with … in the browser"; an action's actor is the same in the list's
share, on the page and in what the session's likely intent reads (visit_intent.facts).
"""
import os
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import visit_rows  # noqa: E402
from test_api_tabs import CLAUDE, CODEX, FIRST, SECOND, T0, THIRD, VISIT, TabsCase, click  # noqa: E402
from test_judging import S  # noqa: E402
from agentcake import intent  # noqa: E402
from agentcake.api import answers  # noqa: E402

WITH_CLAUDE = "A human, with Claude in Chrome in the browser"  # api.en.json title with_agent
CLAUDE_WITH_A_HUMAN = "Claude in Chrome, with a human in the browser"  # its mirror, with_human
BOT = {"display_name": "HeadlessChrome", "category": "automated-browser"}


def moves(t, n=8):
    """A hand moving the pointer for a moment from t, without a click."""
    return [{"t": t + k * 40, "ty": "mousemove", "cx": 100 + 9 * k, "cy": 200 + 4 * k, "tr": 1} for k in range(n)]


class TurnsCase(TabsCase):
    def judged(self, sid, verdict_class, detail=None, runs=()):
        """The verdict and runs given here, instead of the ones the judge left when the tab's batch came in: each run
        (t_start, t_end, actor), or with its number of steps after them (else 1)."""
        self.con.execute("DELETE FROM segments WHERE session_id=?", (sid,))
        super().judged(sid, verdict_class, detail, [run[:3] for run in runs])
        self.con.executemany("UPDATE segments SET n_actions=? WHERE session_id=? AND t_start=?",
                             [(run[3], sid, run[0]) for run in runs if len(run) > 3])
        self.con.commit()

    def page(self, *tabs):
        visit_rows.joined(self.con, VISIT, [(sid, f"w{n}") for n, sid in enumerate(tabs, 1)])
        return self.get(f"/api/session/{VISIT}", "session")

    def listed(self):
        """The session's row in the session list."""
        return self.get("/api/sessions", "sessions")["results"][0]

    def thin(self, sid, verdict_class="too_little_data", human_run=None, runs=()):
        """A tab on limited evidence; human_run: behaviour found a human's run long enough to count (owner list B5);
        None: a verdict kept before that was kept."""
        self.judged(sid, verdict_class, {"percent": None} if human_run is None else {"percent": 55,
                                                                                       "human_run": human_run},
                    runs=runs)

    def assert_shares(self, detail, share):
        """The page's share is the list's, and both are share."""
        self.assertEqual((detail["session"]["share"], self.listed()["share"]), (share, share))

    def read_by_the_intent(self, *tabs):
        """The page, and the actions the session's likely intent read when the page computed it (intent.decide's)."""
        with mock.patch.object(intent, "decide", wraps=intent.decide) as decide:
            detail = self.page(*tabs)
        return detail, decide.call_args.args[1]

    def assert_the_intent_reads_the_page(self, detail, read, said=None):
        """Each action the intent reads is the page's All actions' (its opens aside), by the same actor."""
        opened = answers.words()["actions"]["open"]
        listed = sorted((action["at_ms"], action.get("tab"), action["who"]) for action in detail["actions"]
                        if action["what"] != opened.format(page=action["page"]))
        self.assertEqual(sorted((action["at_ms"], action["tab"], action["who"]) for action in read), listed, said)


class AnActionNoRunHolds(TurnsCase):
    """The first to act, by an action no run of its tab holds (its judge kept none there), has the turn: the timeline
    marks the hand-off from it, so the title tells its turn before the next."""

    def test_an_agent_that_acted_first_is_told_first(self):
        self.tab(FIRST, T0, "/", [click(T0 + S)])
        self.tab(SECOND, T0 + 4 * S, "/shop", [click(T0 + 5 * S), click(T0 + 7 * S), click(T0 + 9 * S)])
        self.judged(FIRST, "agent", CLAUDE)
        self.judged(SECOND, "human", runs=[(T0 + 5 * S, T0 + 9 * S, "human")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["session"]["agent_turns"], "human_agent")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "human"}])
        self.assertEqual(detail["title"], "Claude in Chrome, then a human")

    def test_a_human_that_acted_first_is_told_first(self):
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 2 * S)])
        self.tab(SECOND, T0 + 4 * S, "/shop", [click(T0 + 5 * S), click(T0 + 7 * S)])
        self.judged(FIRST, "human")
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 5 * S, T0 + 7 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")

    def test_a_run_that_came_first_is_told_as_before(self):
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 2 * S)])
        self.tab(SECOND, T0 + 4 * S, "/shop", [click(T0 + 5 * S), click(T0 + 7 * S)])
        self.judged(FIRST, "human", runs=[(T0 + S, T0 + 2 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 5 * S, T0 + 7 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")


class ATabOnLimitedEvidence(TurnsCase):
    """Beside an agent's tab, a tab on limited evidence counts only by a human's run that counted (visit_verdict.merge):
    what it holds outside that run is nobody's, as in a Human + agent session of one tab, on the page and in the
    list."""

    def three_tabs(self, first_thin=False, tabs_only=False):
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 2.5 * S), click(T0 + 4 * S)])
        self.tab(SECOND, T0 + 5 * S, "/shop", [click(T0 + 6 * S), click(T0 + 10 * S)])
        self.tab(THIRD, T0 + 13 * S, "/cart", [click(T0 + 14 * S)])
        human = [(T0 + S, T0 + 4 * S, "human", 3)]  # three steps over three seconds: a run that counts
        if first_thin:
            self.thin(FIRST, "not_sure", human_run=True, runs=human)
        else:
            self.judged(FIRST, "human", runs=human)
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 6 * S, T0 + 10 * S, "agent")])
        self.thin(THIRD)
        return (FIRST, SECOND, THIRD) if tabs_only else self.page(FIRST, SECOND, THIRD)

    def assert_nobodys(self, detail):
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 6 * S, "to": "agent"}])
        clicks = [(action["at_ms"], action["who"]) for action in detail["actions"] if action["tab"] == 3
                  and action["at_ms"] > 13 * S]
        self.assertEqual(clicks, [(14 * S, "unsure")])
        self.assert_shares(detail, {"human": 50, "agent": 33, "unsure": 17})

    def test_its_click_after_the_agent_hands_nothing_back(self):
        self.assert_nobodys(self.three_tabs())

    def test_the_likely_intent_reads_its_click_as_nobodys_too(self):
        detail, read = self.read_by_the_intent(*self.three_tabs(tabs_only=True))
        self.assert_the_intent_reads_the_page(detail, read)
        self.assertEqual([(action["at_ms"], action["who"]) for action in read if action["tab"] == 3], [(14 * S, "unsure")])

    def test_so_too_beside_a_tab_on_limited_evidence_with_a_humans_run(self):
        detail = self.three_tabs(first_thin=True)
        self.assertEqual(detail["session"]["agent_turns"], "human_agent")
        self.assert_nobodys(detail)

    def test_the_likely_intent_reads_the_run_that_tab_counted_as_the_humans(self):
        """The run its stored verdict counted (human_run) is the person's for the intent too, as on the page."""
        detail, read = self.read_by_the_intent(*self.three_tabs(first_thin=True, tabs_only=True))
        self.assert_the_intent_reads_the_page(detail, read)
        self.assertEqual([action["who"] for action in read if action["tab"] == 1], ["human"] * 3)

    def agent_beside(self, verdict_class="too_little_data", human_run=None, runs=(), at=6):
        """Claude's two clicks in the first tab, a click at `at` s in a second tab on limited evidence."""
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 3 * S)])
        self.tab(SECOND, T0 + 5 * S, "/shop", [click(T0 + at * S)])
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0 + S, T0 + 3 * S, "agent")])
        self.thin(SECOND, verdict_class, human_run, runs)
        return self.page(FIRST, SECOND)

    def assert_agent_only(self, detail, at=6):
        self.assertEqual((detail["session"]["agent_turns"], detail["title"]), ("agent_only", "Claude in Chrome"))
        self.assertEqual(detail["timeline"]["handoffs"], [])
        self.assertEqual([action["who"] for action in detail["actions"] if action["at_ms"] == round(at * S)],
                         ["unsure"])
        self.assert_shares(detail, {"human": 0, "agent": 67, "unsure": 33})

    def test_in_an_agent_only_session_it_is_nobodys_too(self):
        self.assert_agent_only(self.agent_beside())

    def test_a_human_run_that_did_not_count_is_nobodys_too(self):
        """A half-second human run its verdict did not count (human_run false): the visit is an Agent's, and the click
        in that run is nobody's, as the visit's merge counts the tab for nothing."""
        detail = self.agent_beside("not_sure", False, [(T0 + 6 * S, T0 + 6.5 * S, "human")], at=6.2)
        self.assert_agent_only(detail, at=6.2)

    def test_so_is_one_in_a_verdict_kept_before_human_runs_were(self):
        detail = self.agent_beside("not_sure", None, [(T0 + 6 * S, T0 + 6.5 * S, "human")], at=6.2)
        self.assert_agent_only(detail, at=6.2)

    def test_beside_no_agent_its_actions_stay_the_humans(self):
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 3 * S)])
        self.tab(SECOND, T0 + 5 * S, "/shop", [click(T0 + 6 * S)])
        self.judged(FIRST, "human", runs=[(T0 + S, T0 + 3 * S, "human")])
        self.thin(SECOND)
        detail = self.page(FIRST, SECOND)
        self.assertEqual((detail["session"]["verdict"], detail["title"]), ("human", "A human"))
        self.assert_shares(detail, {"human": 100, "agent": 0, "unsure": 0})


class PointerMovesOnly(TurnsCase):
    """A run of pointer moves only is no turn, first or not: no hand-off goes to it or from it. The side the verdict
    has that took no turn is still in the title, "with … in the browser": the human beside the agent's turns, wherever
    the human's moves came, and the agent beside the human's."""

    def human_moves_beside(self, human_at, agent_runs, agent_clicks):
        self.tab(FIRST, T0, "/", sum((moves(T0 + (human_at + k) * S) for k in (0, 1.5, 3, 4.5)), []))
        self.tab(SECOND, T0 + 0.5 * S, "/shop", [click(T0 + t * S) for t in agent_clicks])
        self.judged(FIRST, "human", runs=[(T0 + human_at * S, T0 + (human_at + 5) * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + a * S, T0 + b * S, "agent") for a, b in agent_runs])
        return self.page(FIRST, SECOND)

    def assert_claude_with_a_human(self, detail, share=None):
        self.assertEqual(detail["session"]["agent_turns"], "human_agent")
        self.assertEqual(detail["title"], CLAUDE_WITH_A_HUMAN)
        self.assertEqual(detail["timeline"]["handoffs"], [])
        if share:
            self.assert_shares(detail, share)

    def test_a_human_who_only_moved_the_pointer_before_the_agent_acted(self):
        self.assert_claude_with_a_human(self.human_moves_beside(1, [(8, 9)], [8]))

    def test_or_after_it(self):
        self.assert_claude_with_a_human(self.human_moves_beside(4, [(1, 3)], [1, 3]))

    def test_or_while_the_agents_one_action_no_run_holds_came(self):
        """The human moves the pointer from 1 to 6 s; Claude's only click, at 3 s, is in no run of its tab."""
        self.assert_claude_with_a_human(self.human_moves_beside(1, [], [3]), {"human": 0, "agent": 100, "unsure": 0})

    def test_an_agent_that_only_moved_the_pointer_before_the_human_acted(self):
        self.tab(FIRST, T0, "/", moves(T0 + S) + moves(T0 + 2 * S))
        self.tab(SECOND, T0 + 4 * S, "/shop", [click(T0 + 5 * S), click(T0 + 7 * S)])
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0 + S, T0 + 3 * S, "agent")])
        self.judged(SECOND, "human", runs=[(T0 + 5 * S, T0 + 7 * S, "human")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (WITH_CLAUDE, []))

    def test_both_only_moved_the_pointer(self):
        self.tab(FIRST, T0, "/", moves(T0 + S) + moves(T0 + 2 * S))
        self.tab(SECOND, T0 + 4 * S, "/shop", moves(T0 + 5 * S) + moves(T0 + 6 * S))
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0 + S, T0 + 3 * S, "agent")])
        self.judged(SECOND, "human", runs=[(T0 + 5 * S, T0 + 7 * S, "human")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (WITH_CLAUDE, []))

    def test_the_mirror_stands_beside_its_sentence_in_the_copy(self):
        words = answers.words()["title"]
        self.assertEqual(words["with_human"].format(agent="Claude in Chrome"), CLAUDE_WITH_A_HUMAN)
        keys = list(words)
        self.assertEqual(keys.index("with_human"), keys.index("with_agent") + 1)


class OneTab(TurnsCase):
    """A session of one tab tells its turns from its judge's hand-offs, which skip a run of pointer moves only (the
    first one too, detect/handoff.py): its title and summary told the human's moves as the first turn, and the agent's
    actions, which no hand-off began, not at all."""

    def one_tab(self, runs, raw):
        self.tab(FIRST, T0, "/", raw)
        self.judged(FIRST, "mixed", dict(CLAUDE, handoffs=[]), runs=runs)
        return self.page(FIRST)

    def test_a_human_who_only_moved_the_pointer_before_the_agent_acted(self):
        detail = self.one_tab([(T0 + S, T0 + 6 * S, "human"), (T0 + 8 * S, T0 + 10 * S, "agent")],
                              moves(T0 + S) + moves(T0 + 4 * S) + [click(T0 + t * S) for t in (8, 9, 10)])
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (CLAUDE_WITH_A_HUMAN, []))
        self.assertEqual(detail["session"]["share"], {"human": 0, "agent": 100, "unsure": 0})
        self.assertTrue(detail["summary"].startswith("Claude in Chrome was active from"), detail["summary"])

    def test_or_after_it(self):
        detail = self.one_tab([(T0 + S, T0 + 3 * S, "agent"), (T0 + 5 * S, T0 + 9 * S, "human")],
                              [click(T0 + S), click(T0 + 3 * S)] + moves(T0 + 5 * S) + moves(T0 + 8 * S))
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (CLAUDE_WITH_A_HUMAN, []))


class OneOrder(TurnsCase):
    """The title and the hand-offs come in one order, also where two tabs' runs begin at the same moment (the tabs'
    order): each "then" of the title is one hand-off of the timeline, to the actor it names."""

    def test_runs_that_begin_together(self):
        self.tab(FIRST, T0, "/", [click(T0 + 2 * S)])
        self.tab(SECOND, T0 + 0.5 * S, "/shop", [click(T0 + 2.5 * S), click(T0 + 5 * S)])
        self.judged(FIRST, "human", runs=[(T0 + S, T0 + 3 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + S, T0 + 6 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "A human, then Claude in Chrome")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": S, "to": "agent"}])

    def test_two_agents_in_turn(self):
        """An Agent session that two agents acted in is told turn by turn: each turn after the first is a hand-off."""
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 3 * S)])
        self.tab(SECOND, T0 + 4 * S, "/shop", [click(T0 + 5 * S), click(T0 + 7 * S)])
        self.judged(FIRST, "agent", CLAUDE, runs=[(T0 + S, T0 + 3 * S, "agent")])
        self.judged(SECOND, "agent", CODEX, runs=[(T0 + 5 * S, T0 + 7 * S, "agent")])
        detail = self.page(FIRST, SECOND)
        self.assertEqual(detail["title"], "Claude in Chrome, then Codex in-app browser")
        self.assertEqual(detail["timeline"]["handoffs"], [{"at_ms": 5 * S, "to": "agent"}])


class WhoActed(TurnsCase):
    """An Agent session is told by the agents that acted: a tab whose agent only opened a page names no one."""

    def test_the_agent_that_acted_not_the_first_tabs(self):
        self.tab(FIRST, T0, "/")
        self.tab(SECOND, T0 + 4 * S, "/shop", [click(T0 + 5 * S)])
        self.judged(FIRST, "agent", CLAUDE)
        self.judged(SECOND, "agent", CODEX)
        detail = self.page(FIRST, SECOND)
        self.assertEqual((detail["session"]["agent_turns"], detail["title"]), ("agent_only", "Codex in-app browser"))


class AScriptBotDecidesNothing(TurnsCase):
    """Beside other tabs a Script bot decides nothing: its click, even in a run its verdict left as an agent's, is
    nobody's, and gives no agent a part."""

    def test_its_click_in_an_agents_run(self):
        self.tab(FIRST, T0, "/", [click(T0 + S), click(T0 + 3 * S)])
        self.tab(SECOND, T0 + 4 * S, "/shop", moves(T0 + 5 * S) + moves(T0 + 6 * S))
        self.tab(THIRD, T0 + 8 * S, "/cart", [click(T0 + 10 * S)])
        self.judged(FIRST, "human", runs=[(T0 + S, T0 + 3 * S, "human")])
        self.judged(SECOND, "agent", CLAUDE, runs=[(T0 + 5 * S, T0 + 7 * S, "agent")])
        self.judged(THIRD, "bot", BOT, runs=[(T0 + 9 * S, T0 + 11 * S, "agent")])
        detail = self.page(FIRST, SECOND, THIRD)
        self.assertEqual((detail["title"], detail["timeline"]["handoffs"]), (WITH_CLAUDE, []))
        self.assertEqual([action["who"] for action in detail["actions"] if action["tab"] == 3
                          and action["at_ms"] == 10 * S], ["unsure"])
        self.assert_shares(detail, {"human": 67, "agent": 0, "unsure": 33})


class OneStory(TurnsCase):
    """Made-up sessions of two or three tabs (a person's, Claude's, Codex's, one of both with its judge's hand-offs, one
    on limited evidence, a Script bot's; runs with clicks or with pointer moves only; a click no run holds): each "then"
    of the title is one of the timeline's hand-offs, to the actor it names; a title with a side "in the browser" has no
    hand-off to that side; a session that is no Agent's has none; the list's share is the page's."""
    KINDS = ("human", "claude", "codex", "mixed", "thin", "bot")
    HUMANS = ("a human", "the human again")  # api.en.json title human_later, human_again

    def test_made_up_sessions(self):
        rng = random.Random(65)
        for case in range(48):
            with self.subTest(case=case):
                self.one_story(rng, case)

    def one_story(self, rng, case):
        epoch, visit = T0 + case * 40 * S, f"{case:04x}".ljust(32, "d")
        sids = [f"{case:04x}{n}".ljust(32, "e") for n in range(rng.choice((2, 3)))]
        for n, sid in enumerate(sids):
            opened = epoch + n * S // 2
            raw, runs, verdict_class, detail = self.made_up(rng, rng.choice(self.KINDS), opened)
            self.tab(sid, opened, f"/p{n}", raw)
            self.judged(sid, verdict_class, detail, runs)
        visit_rows.joined(self.con, visit, [(sid, f"w{n}") for n, sid in enumerate(sids, 1)])
        with mock.patch.object(intent, "decide", wraps=intent.decide) as decide:
            detail = self.get(f"/api/session/{visit}", "session")
        self.assert_the_intent_reads_the_page(detail, decide.call_args.args[1], detail["title"])
        row = next(row for row in self.get("/api/sessions", "sessions")["results"] if row["id"] == visit)
        title, handoffs = detail["title"], detail["timeline"]["handoffs"]
        self.assertEqual(detail["session"]["share"], row["share"], title)
        if detail["session"]["verdict"] != "agent":
            self.assertEqual(handoffs, [], title)
            return
        told = "A human" if title.startswith("A human, with ") else title.removesuffix(CLAUDE_WITH_A_HUMAN[16:])
        turns = told.split(", then ")
        self.assertEqual(len(turns) - 1, len(handoffs), (title, handoffs))
        self.assertEqual([handoff["to"] for handoff in handoffs],
                         ["human" if turn in self.HUMANS else "agent" for turn in turns[1:]], title)

    @staticmethod
    def made_up(rng, kind, opened):
        """One tab's raw input, its runs, its verdict's class and detail (a judge's hand-offs: at the new actor's
        first click, from a run with a click to the next with one)."""
        actors = {"human": "h", "thin": "h", "mixed": "ha", "claude": "a", "codex": "a", "bot": "a"}[kind]
        raw, runs, marks, before, t = [], [], [], None, opened + S // 5
        for _ in range(rng.choice((1, 2, 3))):
            who = {"h": "human", "a": "agent"}[rng.choice(actors)]
            start = t + rng.randrange(3) * S
            end = start + rng.choice((1, 2, 4)) * S
            if rng.random() < 0.6:
                clicks = sorted(rng.randrange(start, end + 1, S // 4) for _ in range(rng.choice((1, 2))))
                raw += [click(at) for at in clicks]
                if before not in (None, who):
                    marks.append({"t": clicks[0], "from": before, "to": who})
                before = who
            else:
                raw += moves(start, 6)
            runs.append((start, end, who))
            t = end + S // 2
        if rng.random() < 0.3:
            raw.append(click(t + rng.randrange(2) * S))
        detail = {"human": None, "claude": CLAUDE, "codex": CODEX, "mixed": dict(CLAUDE, handoffs=marks), "bot": BOT,
                  "thin": {"percent": 55, "human_run": rng.choice((True, False))}}[kind]
        verdict_class = {"human": "human", "claude": "agent", "codex": "agent", "mixed": "mixed", "bot": "bot",
                         "thin": rng.choice(("not_sure", "too_little_data"))}[kind]
        return sorted(raw, key=lambda event: event["t"]), runs, verdict_class, detail


if __name__ == "__main__":
    unittest.main()
