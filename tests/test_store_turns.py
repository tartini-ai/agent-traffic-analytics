"""store.LOCK counts the threads waiting for it, and store.in_turn lets them go first (agentcake/store.py).

    python3 -I -m unittest discover -s tests -p test_store_turns.py -v      (from the AgentCake folder)

A loop that takes LOCK once per item (the judging of many sessions) calls in_turn: each thread already waiting for LOCK
has it before the loop's next item, so an upload or a page waits for one item at most. A thread that has LOCK, or gave
up waiting (a timeout), is no longer counted, so in_turn does not wait for it; nor for one that came to wait after it
asked, so that a server never without a request waiting does not hold the loop up for good. A request that takes LOCK
several times in a row within store.serving() (a page's catch-up) holds in_turn back until it ends, by an error too. Two
loops at once wait for their turn one at a time (store.TURNS), and a request's own in_turn waits for no one. Threads
hand each other the lock through threading.Event and the count, never a sleep that has to be long enough.
"""
import os
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from agentcake import config, store  # noqa: E402

TIMEOUT_S = 30  # how long a test waits for another thread before it fails, rather than hang
POLL_S = 0.001  # between two looks at the count of waiting threads


def until(condition):
    """Wait until condition() holds, for TIMEOUT_S at most; whether it does."""
    deadline = time.monotonic() + TIMEOUT_S
    while not condition():
        if time.monotonic() > deadline:
            return False
        threading.Event().wait(POLL_S)
    return True


def started(target):
    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    return thread


class WokenLate(store.Lock):
    """store.Lock as a busy small server runs it (flower's e2-micro on 12/8, at 210-270% of its two processors): its
    waiting thread (late) is woken late. It is counted as waiting at once, as store.Lock counts a thread asking, and
    tries the lock only once another thread has taken it meanwhile (as a threading.Lock let go is taken again by the
    thread that let it go) or steps aside for it (after_waiting: parked while it waits there). Each of its takes is
    woken anew. A computer with idle processors wakes it at once, and it often has the lock first by chance."""

    def __init__(self):
        super().__init__()
        self.late, self.woken, self.parked = None, threading.Event(), threading.Event()

    def acquire(self, blocking=True, timeout=-1):
        if threading.current_thread() is not self.late:
            taken = super().acquire(blocking, timeout)
            self.wake_if_waiting()
            return taken
        ticket = self._take(self._waiting)
        try:
            until(lambda: self.woken.is_set() or self.parked.is_set())
            self.woken.clear()
            return self._lock.acquire(True, timeout)
        finally:
            self._give_back(self._waiting, ticket)

    def after_waiting(self):
        if threading.current_thread() is self.late:
            return super().after_waiting()
        self.wake_if_waiting()
        self.parked.set()
        try:
            super().after_waiting()
        finally:
            self.parked.clear()

    def wake_if_waiting(self):
        if self.waiting():
            self.woken.set()


class TakingTurns(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        config.save_user(site_key="ck_store_turns", disk_min_free_mb=0)
        self.order = []

    def request(self):
        with store.LOCK:
            self.order.append("request")

    def test_a_thread_waiting_for_the_lock_has_it_before_in_turn_takes_it(self):
        lock = WokenLate()
        with mock.patch.object(store, "LOCK", lock):
            lock.acquire()
            lock.late = waiter = started(self.request)
            self.assertTrue(until(lambda: lock.waiting() == 1), "the request waits for the lock")
            loop = started(lambda: store.in_turn(lambda con: self.order.append("loop")))
            self.assertTrue(until(lambda: lock.parked.is_set()), "the loop lets the request go first")
            lock.release()
            for thread in (waiter, loop):
                thread.join(TIMEOUT_S)
        self.assertEqual(self.order, ["request", "loop"])
        self.assertEqual(lock.waiting(), 0)

    def test_in_turn_does_not_wait_for_a_thread_that_came_to_wait_after_it_asked(self):
        """The request there when the loop asked has the lock first; one that comes after (here one that never stops
        waiting) does not hold the loop up."""
        lock = WokenLate()
        with mock.patch.object(store, "LOCK", lock):
            lock.acquire()
            lock.late = waiter = started(self.request)
            self.assertTrue(until(lambda: lock.waiting() == 1), "the request waits for the lock")
            loop = started(lambda: store.in_turn(lambda con: self.order.append("loop")))
            # the loop waits on the condition: the tickets it waits for are taken (CPython's Condition._waiters)
            self.assertTrue(until(lambda: lock.parked.is_set() and lock._changed._waiters), "the loop asked")
            ticket = lock._take(lock._waiting)  # another request, come after: it keeps waiting
            try:
                lock.release()
                for thread in (waiter, loop):
                    thread.join(TIMEOUT_S)
                self.assertEqual(self.order, ["request", "loop"])
            finally:
                lock._give_back(lock._waiting, ticket)

    def test_in_turn_takes_a_free_lock_at_once_commits_and_answers_what_the_work_did(self):
        self.assertEqual(store.in_turn(lambda con: store.set_setting(con, "turn", 1, 0) or "written"), "written")
        con = store.db()
        try:
            self.assertEqual(store.setting(con, "turn"), 1, "committed")
        finally:
            con.close()
        self.assertFalse(store.LOCK.locked())

    def test_a_thread_that_has_the_lock_is_no_longer_counted(self):
        with store.LOCK:
            self.assertEqual(store.LOCK.waiting(), 0)
            self.assertTrue(store.LOCK.locked())
        self.assertFalse(store.LOCK.locked())

    def test_one_that_gives_up_waiting_is_no_longer_counted(self):
        with store.LOCK:
            given_up = []
            waiter = started(lambda: given_up.append(store.LOCK.acquire(timeout=POLL_S)))
            waiter.join(TIMEOUT_S)
            self.assertEqual((given_up, store.LOCK.waiting()), ([False], 0))
            self.assertFalse(store.LOCK.acquire(blocking=False), "held: not taken without waiting")
        self.assertTrue(until(lambda: store.LOCK.waiting() == 0))
        store.LOCK.after_waiting()  # nobody waits: it returns at once

    def test_two_loops_at_once_let_a_waiting_request_in_after_one_judgement(self):
        """The round and a log import (POST /edge) each judge in turn. The second asks while the first judges, and a
        request comes after it: the request has the lock after the first's judgement, never after the second's too."""
        lock, go_on, first_judging = WokenLate(), threading.Event(), threading.Event()

        def first(con):
            first_judging.set()
            self.assertTrue(go_on.wait(TIMEOUT_S))
            self.order.append("first")
        with mock.patch.object(store, "LOCK", lock):
            loops = [started(lambda: store.in_turn(first))]
            self.assertTrue(first_judging.wait(TIMEOUT_S))
            loops.append(started(lambda: store.in_turn(lambda con: self.order.append("second"))))
            self.assertTrue(until(lambda: lock.waiting() + store.TURNS.waiting() == 1), "the second loop asked")
            lock.late = waiter = started(self.request)
            self.assertTrue(until(lambda: lock.waiting() + store.TURNS.waiting() == 2), "the request waits")
            go_on.set()
            for thread in loops + [waiter]:
                thread.join(TIMEOUT_S)
        self.assertEqual(self.order, ["first", "request", "second"])

    def test_two_loops_at_once_take_turns_an_item_each(self):
        """A log import that asks while the round judges an item has its turn before the round's next item: the
        round does not take its turn again at once (a threading.Lock let go mostly is), which could hold the import's
        request up for a whole batch of judgements."""
        go_on, first_judging = threading.Event(), threading.Event()

        def item(name, held=False):
            def work(con):
                if held:
                    first_judging.set()
                    self.assertTrue(go_on.wait(TIMEOUT_S))
                self.order.append(name)
            return work

        def round_():
            store.in_turn(item("round 1", held=True))
            store.in_turn(item("round 2"))
        loops = [started(round_)]
        self.assertTrue(first_judging.wait(TIMEOUT_S))
        loops.append(started(lambda: store.in_turn(item("import 1"))))
        self.assertTrue(until(lambda: store.TURNS.waiting() == 1), "the import asked")
        go_on.set()
        for thread in loops:
            thread.join(TIMEOUT_S)
        self.assertEqual(self.order, ["round 1", "import 1", "round 2"])

    def test_a_request_within_serving_that_a_loop_waits_for_judges_in_turn_at_once(self):
        """A loop holding its turn waits for a request within serving() to end; that request's own in_turn must not
        wait for the loop's turn (no request ever takes TURNS)."""
        go_on, inside = threading.Event(), threading.Event()

        def request():
            with store.serving():
                inside.set()
                self.assertTrue(go_on.wait(TIMEOUT_S))
                store.in_turn(lambda con: self.order.append("request"))
        threads = [started(request)]
        self.assertTrue(inside.wait(TIMEOUT_S))
        threads.append(started(lambda: store.in_turn(lambda con: self.order.append("loop"))))
        # the loop waits on the condition for the request's ticket (CPython's Condition._waiters)
        self.assertTrue(until(lambda: store.LOCK._changed._waiters), "the loop waits for the request")
        go_on.set()
        for thread in threads:
            thread.join(TIMEOUT_S)
        self.assertEqual(self.order, ["request", "loop"])

    def test_a_loop_is_in_turn_from_waiting_for_the_requests_there_to_the_end_of_its_item(self):
        """A page's catch-up does not wait for a loop's item (judging.catch_up): loop_in_turn() says whether a loop has
        its turn, waiting for the requests there or holding LOCK; not for locked(), nor a request's in_turn."""
        seen, inside, go_on = [], threading.Event(), threading.Event()

        def request():
            with store.serving():
                inside.set()
                self.assertTrue(go_on.wait(TIMEOUT_S), "the loop never had its turn")
        serving = started(request)
        self.assertTrue(inside.wait(TIMEOUT_S), "the request never served")
        loop = started(lambda: store.in_turn(lambda con: seen.append(store.loop_in_turn())))
        self.assertTrue(until(store.loop_in_turn), "a loop waiting for a request has its turn")
        go_on.set()
        for thread in (serving, loop):
            thread.join(TIMEOUT_S)
        store.locked(lambda con: seen.append(store.loop_in_turn()))
        with store.serving():
            store.in_turn(lambda con: seen.append(store.loop_in_turn()))
        seen.append(store.loop_in_turn())
        self.assertEqual(seen, [True, False, False, False])

    def test_in_turn_within_a_requests_own_serving_takes_the_lock_as_locked_does(self):
        """A request never gives way: in_turn within its serving() waits for no other thread (here one that never
        stops waiting), so no loop and request can wait for each other."""
        ticket = store.LOCK._take(store.LOCK._waiting)
        try:
            def request():
                with store.serving():
                    self.order.append(store.in_turn(lambda con: "judged"))
            started(request).join(TIMEOUT_S)
            self.assertEqual(self.order, ["judged"])
        finally:
            store.LOCK._give_back(store.LOCK._waiting, ticket)

    def test_in_turn_waits_for_a_request_serving_to_end_even_by_an_error(self):
        with self.assertRaises(ValueError), store.serving():
            loop = started(lambda: store.in_turn(lambda con: self.order.append("loop")))
            store.locked(lambda con: self.order.append("request 1"))
            store.locked(lambda con: self.order.append("request 2"))
            raise ValueError("the request failed")
        loop.join(TIMEOUT_S)
        self.assertEqual(self.order, ["request 1", "request 2", "loop"])


if __name__ == "__main__":
    unittest.main()
