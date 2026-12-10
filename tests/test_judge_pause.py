"""A loop's judgement pauses while a page is answered (agentcake/judge_pause.py).

    python3 -I -m unittest discover -s tests -p test_judge_pause.py -v      (from the AgentCake folder)

After an upgrade the maintenance round judges every session anew, one after another, in turn (store.in_turn); a log
import judges the sessions its lines name the same way. Python runs one thread at a time, and a page answered during
one such judgement (seconds long on a small server) shared the processor with it: on flower's e2-micro the session list
took 29 seconds instead of half a second. Now the judgement pauses at its next Python call or loop while a GET is
answered (store.serving()), and goes on once no GET is, or once a thread waits for store.LOCK, which it holds: the page
itself, or an upload; its pauses together last judge_pause_max_ms at most. It pauses as it reads and judges, never as it
writes, and a page's or an upload's own judging never pauses. On a Python without sys.monitoring (3.11) nothing pauses,
as before.

The judgement is held at its start (verdict.judge) by a loop of Python calls until a threading.Event lets it go on; its
pause is seen by store.Lock.give_way's start and end. Nothing sleeps to let another thread go first.
"""
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
from judge_pause_harness import (MONITORING, NOW, PAUSE_MS, SESSIONS, Judgement, PauseBase,  # noqa: E402
                                 PausingBase, step)
from test_store_turns import TIMEOUT_S, started, until  # noqa: E402
from agentcake import judge_pause, judging, store  # noqa: E402
from agentcake.api import overview, session  # noqa: E402
from agentcake.responses import Request  # noqa: E402

PAGE_WORK = 20_000  # Python calls a page makes while the judgement is paused


@unittest.skipUnless(MONITORING, "sys.monitoring: Python 3.12 and newer")
class JudgementPausesForPages(PausingBase):
    def test_a_loops_judgement_pauses_while_a_page_is_answered_and_goes_on_after_it(self):
        j = self.judgement
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        with store.serving():
            self.assertTrue(j.paused.wait(TIMEOUT_S), "the judgement pauses at its next call")
            before = j.steps[0]
            work = [0]
            for _ in range(PAGE_WORK):
                step(work)
            self.assertEqual(j.steps[0], before, "no step of the judgement while the page is answered")
            self.assertFalse(j.resumed.is_set())
            self.assertEqual(sys.monitoring.get_events(judge_pause._tool), 0,
                             "the events are off while it waits: the page pays nothing for them")
            with store.serving():  # a page's catch-up within its GET
                self.assertEqual(sys.monitoring.get_events(judge_pause._tool), 0, "nor for a page's own serving()")
        self.assertTrue(j.resumed.wait(TIMEOUT_S), "the page answered: it goes on")
        j.go.set()
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())
        self.assertEqual(self.judged_ms(SESSIONS[0]), NOW, "and is written")

    def test_the_judgement_writes_its_verdict_without_pausing(self):
        j = self.judgement
        j.go.set()
        writing, write = threading.Event(), threading.Event()
        real_write = judging._write

        def held_write(*args):
            writing.set()
            self.assertTrue(write.wait(TIMEOUT_S))
            return real_write(*args)
        self.enterContext(mock.patch.object(judging, "_write", held_write))
        thread = j.start()
        self.assertTrue(writing.wait(TIMEOUT_S))
        with store.serving():
            write.set()
            self.assertTrue(until(j.done.is_set), "it writes while the page is answered")
        self.assertFalse(j.paused.is_set())
        thread.join(TIMEOUT_S)

    def test_a_pages_own_judging_never_pauses(self):
        self.judgement.go.set()
        store.locked(lambda con: con.execute("UPDATE sessions SET judged_ms = 0"))  # stale: the page judges them
        with store.serving():
            self.assertEqual(judging.catch_up(now_ms=NOW), 2)
        self.assertFalse(self.judgement.paused.is_set())

    def test_its_pauses_together_end_after_judge_pause_max_ms(self):
        self.pause_max_ms(PAUSE_MS)
        j = self.judgement
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        with store.serving():
            self.assertTrue(j.paused.wait(TIMEOUT_S))
            self.assertTrue(j.resumed.wait(TIMEOUT_S), "the page still answered")
        self.assertGreaterEqual(j.pauses[0], PAUSE_MS / 1000)
        with store.serving():  # the next page: steady pages hold a judgement up no longer
            before = j.steps[0]
            self.assertTrue(until(lambda: j.steps[0] > before), "no pause is left")
        self.assertEqual(j.began[0], 1)
        j.go.set()
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())

    def test_a_page_that_begins_as_a_pause_ends_has_a_pause_of_its_own(self):
        j = self.judgement
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        give_way, inside, leave = store.LOCK.give_way, threading.Event(), threading.Event()
        self.addCleanup(leave.set)

        def page():
            with store.serving():
                inside.set()
                leave.wait(TIMEOUT_S)

        def ends_as_a_page_begins(timeout_s):
            give_way(timeout_s)
            if not inside.is_set():
                started(page)
                inside.wait(TIMEOUT_S)  # its arm() finds the judgement still paused
        self.enterContext(mock.patch.object(store.LOCK, "give_way", ends_as_a_page_begins))
        with store.serving():
            self.assertTrue(j.paused.wait(TIMEOUT_S))
        self.assertTrue(inside.wait(TIMEOUT_S))
        self.assertTrue(until(lambda: j.began[0] == 2), "it pauses again, for the page that began")
        self.assertEqual(len(j.pauses), 1)
        leave.set()
        self.assertTrue(until(lambda: len(j.pauses) == 2), "and goes on once it is answered")
        j.go.set()
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())

    def test_a_page_answered_as_the_judgement_starts_to_read_pauses_it_at_once(self):
        j = self.judgement
        inside, leave = threading.Event(), threading.Event()
        self.addCleanup(leave.set)
        real_region = judge_pause.region

        def page():
            with store.serving():
                inside.set()
                leave.wait(TIMEOUT_S)

        def region(lock):  # the loop's turn came (store.in_turn waits for the pages answered when it asks); a page now
            started(page)
            inside.wait(TIMEOUT_S)
            return real_region(lock)
        self.enterContext(mock.patch.object(judge_pause, "region", region))
        thread = j.start()
        self.assertTrue(j.paused.wait(TIMEOUT_S), "it pauses before it judges")
        self.assertFalse(j.held.is_set())
        leave.set()
        self.assertTrue(j.held.wait(TIMEOUT_S), "the page answered: it goes on")
        j.go.set()
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())

    def test_several_pages_at_once_the_judgement_goes_on_after_the_last(self):
        j = self.judgement
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        inside, leave, left = [threading.Event() for _ in range(2)], [threading.Event() for _ in range(2)], []

        def page(n):
            with store.serving():
                inside[n].set()
                self.assertTrue(leave[n].wait(TIMEOUT_S))
            left.append(n)
        pages = [started(lambda n=n: page(n)) for n in range(2)]
        self.assertTrue(all(e.wait(TIMEOUT_S) for e in inside))
        self.assertTrue(j.paused.wait(TIMEOUT_S))
        leave[0].set()
        pages[0].join(TIMEOUT_S)
        self.assertEqual(left, [0])
        self.assertFalse(j.resumed.is_set(), "one page is still answered")
        before = j.steps[0]
        leave[1].set()
        pages[1].join(TIMEOUT_S)
        self.assertTrue(j.resumed.wait(TIMEOUT_S), "the last one answered: it goes on")
        self.assertTrue(until(lambda: j.steps[0] > before))
        j.go.set()
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())

    def test_the_dashboard_and_a_session_page_answer_while_the_judgement_is_paused(self):
        j = self.judgement
        visit = store.locked(lambda con: con.execute("SELECT visit_id FROM session_web WHERE session_id = ?",
                                                     (SESSIONS[1],)).fetchone()[0])
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        guard = threading.Timer(TIMEOUT_S, j.go.set)  # a session page that came to wait for the lock fails, not hangs
        guard.start()
        self.addCleanup(guard.cancel)
        with store.serving():
            self.assertTrue(j.paused.wait(TIMEOUT_S))
            answer = store.answered("GET", lambda: session.view.handler(Request("/api/session/" + visit, {}, {})))
            self.assertEqual(answer.status, 200, answer.body)
            self.assertFalse(j.resumed.is_set(), "the session page leaves its judging and its intent to the loop")
            j.go.set()  # the overview fills in what its tabs lack (web.fill): it waits for the lock; the judgement ends
            answer = store.answered("GET", lambda: overview.view.handler(Request("/api/overview", {}, {})))
            self.assertEqual(answer.status, 200, answer.body)
        thread.join(TIMEOUT_S)
        self.assertTrue(j.done.is_set())



@unittest.skipUnless(MONITORING, "sys.monitoring: Python 3.12 and newer")
class NoFreeToolId(PauseBase):
    def test_with_every_free_tool_id_taken_a_judgement_goes_on_while_a_page_is_answered(self):
        for tool in judge_pause.FREE_TOOL_IDS:  # a coverage tool or a debugger took them, say
            if sys.monitoring.get_tool(tool) is None:
                sys.monitoring.use_tool_id(tool, "stand-in")
                self.addCleanup(sys.monitoring.free_tool_id, tool)
        self.enterContext(mock.patch.object(judge_pause, "_tool", None))
        j = Judgement(self)
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        with store.serving():
            before = j.steps[0]
            self.assertTrue(until(lambda: j.steps[0] > before), "it goes on as before")
            j.go.set()
            self.assertTrue(until(j.done.is_set))
        self.assertFalse(j.paused.is_set())
        thread.join(TIMEOUT_S)
        self.assertEqual(self.judged_ms(SESSIONS[0]), NOW)



class ServingGivesItsTicketBack(unittest.TestCase):
    def test_a_get_whose_start_fails_counts_no_longer(self):
        with mock.patch.object(judge_pause, "arm", side_effect=RuntimeError("stand-in")):
            with self.assertRaises(RuntimeError):
                with store.serving():
                    pass
        self.assertFalse(store.LOCK.served(), "a loop's turn does not wait for it for good (after_waiting)")



class NothingPausesWithoutMonitoring(PauseBase):
    def test_without_sys_monitoring_a_judgement_goes_on_while_a_page_is_answered(self):
        self.enterContext(mock.patch.object(judge_pause, "MONITORING", None))
        self.enterContext(mock.patch.object(judge_pause, "_tool", None))
        j = Judgement(self)
        thread = j.start()
        self.assertTrue(j.held.wait(TIMEOUT_S))
        with store.serving():
            before = j.steps[0]
            self.assertTrue(until(lambda: j.steps[0] > before), "it goes on as before")
            j.go.set()
            self.assertTrue(until(j.done.is_set))
        self.assertFalse(j.paused.is_set())
        thread.join(TIMEOUT_S)



if __name__ == "__main__":
    unittest.main()
