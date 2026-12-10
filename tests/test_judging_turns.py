"""The judging of many sessions takes store.LOCK in turns with the requests waiting for it (agentcake/judging.py).

    python3 -I -m unittest discover -s tests -p test_judging_turns.py -v      (from the AgentCake folder)

After an upgrade the maintenance round judges every session anew (an older judge's), a session at a time; it judges the
quiet ones' final verdicts too, and a log import judges the sessions its lines name. Each judgement holds store.LOCK,
which an upload, a page and doctor's self-check wait for: a request that comes during such a loop has the lock after the
judgement under way, never after the whole loop (store.in_turn). A page's catch-up, which judges its stale sessions
before the dashboard is drawn, does not wait for a loop's judgement at all: it leaves them to the next page, their next
upload or the round's final verdict; it waits for an upload as before. The first judgement is held up by a threading.Event until the
request waits for the lock; nothing sleeps to let it.

The lock is WokenLate (test_store_turns.py), store.Lock as a busy small server runs it: the thread waiting for the lock is
woken only after the thread that let it go has gone on to ask for it again. A computer with idle processors wakes it at
once, and it often has the lock first by chance. An upload, which stores its batch, then judges a new session, does both
before the loop's next judgement (store.serving). Sessions are looked up first and judged later, each under the lock: one
that another page, the round or an upload judged meanwhile is left alone (two pages drawn at once look up the same).
"""
import http.client
import json
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from test_store_turns import TIMEOUT_S, WokenLate, started, until  # noqa: E402
from agentcake import collect, config, judging, store, visit_intent  # noqa: E402
from agentcake.responses import Request  # noqa: E402

KEY = "ck_judging_turns"
T0 = 1_794_500_000_000
S = 1000
SESSIONS = ("a" * 32, "b" * 32, "c" * 32)
CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
          "Safari/537.36")
REQUEST = "request"


def batch(sid, t):
    """Three clicks after short pointer paths, on one page view."""
    raw = []
    for i in range(3):
        at = t + i * S
        raw += [{"t": at - 300 + k * 50, "ty": "mousemove", "cx": 100 + 7 * k, "cy": 200 + 3 * k, "tr": 1}
                for k in range(5)]
        raw.append({"t": at, "ty": "click", "cx": 135, "cy": 215, "tr": 1})
    return {"v": 1, "k": KEY, "s": sid, "pv": sid[:8] + "0" * 24, "seq": 0, "t": t, "u": "https://shop.example/",
            "why": "timer", "ua": CHROME, "wd": False, "e": [], "r": raw,
            "x": [{"t": t, "ty": "page", "n": 1, "nav": "navigate"}]}


class JudgingInTurns(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0)
        self.quiet_ms = config.load_cfg()["judge_quiet_s"] * S
        for n, sid in enumerate(SESSIONS):
            self.post(batch(sid, T0 + n * S), T0 + n * S)
        self.final = T0 + len(SESSIONS) * S + self.quiet_ms
        self.assertEqual(judging.tick(self.final), len(SESSIONS), "each one's final verdict")
        self.order = []

    def post(self, body, at_ms):
        headers = http.client.HTTPMessage()
        headers["User-Agent"], headers["Accept-Language"] = CHROME, "en-US,en"
        with mock.patch.object(collect, "clock_ms", return_value=at_ms):
            answer = collect.from_local(Request("/collect", {}, headers, json.dumps(body).encode()))
        self.assertEqual(answer.status, 204, answer.body)

    def change(self, sql):
        store.locked(lambda con: con.execute(sql))

    def assert_a_waiting_request_goes_after_one_judgement(self, loop, request=None, first=(REQUEST,)):
        """loop() judges every session; a request that waits for store.LOCK during the first judgement (by default an
        upload's, as collect.py takes the lock) does first, what it does with the lock (REQUEST for each judgement it
        makes), before the loop's second judgement. Returns the loop's judgements, in order."""
        first_started, go_on, real = threading.Event(), threading.Event(), judging.rejudge

        def slow_rejudge(con, session_id, now_ms=None, c=None):
            self.order.append(REQUEST if threading.current_thread() is lock.late else session_id)
            if len(self.order) == 1:
                first_started.set()
                self.assertTrue(go_on.wait(TIMEOUT_S), "the request never waited")
            return real(con, session_id, now_ms, c)

        def upload():
            with store.LOCK:
                self.order.append(REQUEST)

        lock = WokenLate()
        with mock.patch.object(judging, "rejudge", slow_rejudge), mock.patch.object(store, "LOCK", lock):
            done = []
            worker = started(lambda: done.append(loop()))
            self.assertTrue(first_started.wait(TIMEOUT_S), "the loop judged nothing")
            waiter = threading.Thread(target=request or upload, daemon=True)
            lock.late = waiter
            waiter.start()
            self.assertTrue(until(lambda: lock.waiting() == 1), "the request waits for the lock")
            go_on.set()
            for thread in (worker, waiter):
                thread.join(TIMEOUT_S)
        self.assertEqual(done, [len(SESSIONS)], "every session judged")
        after = 1 + len(first)
        self.assertEqual(tuple(self.order[1:after]), first,
                         f"the request waited for more than one judgement: {self.order}")
        return self.order[:1] + self.order[after:]

    def test_the_round_judging_an_older_judges_sessions_anew_lets_a_waiting_upload_in_after_one(self):
        self.change("UPDATE sessions SET model_version = 'older'")  # as after an upgrade
        judged = self.assert_a_waiting_request_goes_after_one_judgement(lambda: judging.tick(self.final + S))
        self.assertEqual(sorted(judged), sorted(SESSIONS))

    def test_the_round_giving_quiet_sessions_their_final_verdict_lets_a_waiting_upload_in_after_one(self):
        self.change("UPDATE sessions SET judged_ms = end_ms")  # judged when they sent, not since they went quiet
        judged = self.assert_a_waiting_request_goes_after_one_judgement(lambda: judging.tick(self.final + S))
        self.assertEqual(sorted(judged), sorted(SESSIONS))

    def test_judging_the_sessions_of_imported_log_lines_lets_a_waiting_upload_in_after_one(self):
        judged = self.assert_a_waiting_request_goes_after_one_judgement(
            lambda: judging.on_log_lines(list(SESSIONS), self.final + S))
        self.assertEqual(judged, list(SESSIONS))

    def test_an_upload_of_a_new_session_stores_it_and_judges_it_after_one_of_the_rounds_judgements(self):
        """After an upgrade: the round judges the three sessions anew, and an upload of a fourth, new session that
        comes during the first judgement stores its batch and has it judged (on_data) before the round's second."""
        self.change("UPDATE sessions SET model_version = 'older'")
        new = "d" * 32
        judged = self.assert_a_waiting_request_goes_after_one_judgement(
            lambda: judging.tick(self.final + S), lambda: self.post(batch(new, self.final), self.final))
        self.assertEqual(sorted(judged), sorted(SESSIONS))
        self.assertEqual(store.locked(lambda con: con.execute("SELECT judged_ms FROM sessions WHERE id = ?",
                                                              (new,)).fetchone()), (self.final,))

    def judged_meanwhile(self, take_name, loop):
        """loop(), with every session judged anew by another page just before its first take of store.LOCK (by
        store.<take_name>) and after it looked them up: how many it judged itself."""
        real, calls = getattr(store, take_name), []

        def first_another_page(*args):
            if not calls:
                store.locked(lambda con: [judging.rejudge(con, sid, self.final + 2 * S) for sid in SESSIONS])
            calls.append(take_name)
            return real(*args)
        with mock.patch.object(store, take_name, first_another_page):
            return loop()

    def test_a_page_leaves_alone_the_stale_sessions_another_page_judged_since_it_looked_them_up(self):
        self.change("UPDATE sessions SET judged_ms = end_ms - 1")
        self.assertEqual(self.judged_meanwhile("serving", lambda: judging.catch_up(now_ms=self.final + S)), 0)

    def test_the_round_leaves_alone_the_final_verdicts_a_page_gave_since_it_looked_them_up(self):
        self.change("UPDATE sessions SET judged_ms = end_ms")
        self.assertEqual(self.judged_meanwhile("in_turn", lambda: judging.tick(self.final + S)), 0)

    def test_the_round_leaves_alone_an_older_judges_sessions_a_page_judged_since_it_looked_them_up(self):
        self.change("UPDATE sessions SET model_version = 'older'")
        self.assertEqual(self.judged_meanwhile("in_turn", lambda: judging.tick(self.final + S)), 0)

    def stale(self):
        return store.locked(lambda con: [sid for (sid,) in con.execute(
            "SELECT id FROM sessions WHERE judged_ms < end_ms ORDER BY id")])

    def page(self, at_ms):
        """A page drawn (store.answered, as both listeners answer a GET): what its catch-up judged."""
        return store.answered("GET", lambda: judging.catch_up(now_ms=at_ms))

    def a_page_drawn_while_a_loop_judges(self, view=None):
        """The last two sessions have data newer than their verdict; a log import judges the first, and a page is drawn
        during that judgement (by default the dashboard's catch-up; else view()). Returns what the page's view
        returned and whether it had answered before the judgement went on (or waited for the lock); the import then
        ends."""
        self.change(f"UPDATE sessions SET judged_ms = end_ms - 1 WHERE id IN ('{SESSIONS[1]}', '{SESSIONS[2]}')")
        judging_now, go_on, real, caught_up = threading.Event(), threading.Event(), judging.rejudge, []

        def held(con, session_id, now_ms=None, c=None):
            if session_id == SESSIONS[0]:  # the import's: the page judges only the stale two
                judging_now.set()
                self.assertTrue(go_on.wait(TIMEOUT_S), "the page never answered")
            return real(con, session_id, now_ms, c)
        with mock.patch.object(judging, "rejudge", held):
            loop = started(lambda: judging.on_log_lines([SESSIONS[0]], self.final + S))
            self.assertTrue(judging_now.wait(TIMEOUT_S), "the import judged nothing")
            page = started(lambda: caught_up.append(self.page(self.final + S) if view is None else
                                                     store.answered("GET", view)))
            self.assertTrue(until(lambda: not page.is_alive() or store.LOCK.waiting()), "the page neither ends nor waits")
            answered_first = not page.is_alive()
            go_on.set()
            for thread in (loop, page):
                thread.join(TIMEOUT_S)
        return caught_up, answered_first

    def test_a_page_drawn_while_a_loop_judges_does_not_wait_for_it_and_leaves_its_stale_sessions(self):
        self.assertEqual(self.a_page_drawn_while_a_loop_judges(), ([0], True))
        self.assertEqual(self.stale(), [SESSIONS[1], SESSIONS[2]])

    def test_the_stale_sessions_a_page_left_are_judged_by_the_next_page(self):
        self.a_page_drawn_while_a_loop_judges()
        self.assertEqual(self.page(self.final + 2 * S), 2)
        self.assertEqual(self.stale(), [])

    def test_the_stale_sessions_a_page_left_are_judged_by_their_next_upload(self):
        self.a_page_drawn_while_a_loop_judges()
        later = dict(batch(SESSIONS[1], self.final), seq=1)  # not a copy of the first batch; its clicks are over
        self.post(later, self.final + 3 * S)
        self.assertEqual(self.stale(), [SESSIONS[2]])

    def test_the_stale_sessions_a_page_left_get_their_final_verdict_from_the_round(self):
        self.a_page_drawn_while_a_loop_judges()
        self.assertEqual(judging.tick(self.final + self.quiet_ms + S), 2)
        self.assertEqual(self.stale(), [])

    def test_a_session_opened_while_a_loop_judges_does_not_wait_for_it_and_keeps_its_verdict(self):
        """A session's page (judging.on_open): one with data newer than its verdict is shown with the verdict it has."""
        opened = self.a_page_drawn_while_a_loop_judges(lambda: judging.on_open(SESSIONS[1], self.final + S))
        self.assertEqual(opened, ([False], True))
        self.assertEqual(self.stale(), [SESSIONS[1], SESSIONS[2]])

    def test_a_session_an_older_judge_judged_opened_while_a_loop_judges_is_judged_when_opened_again(self):
        self.change(f"UPDATE sessions SET model_version = 'older' WHERE id = '{SESSIONS[1]}'")
        opened = self.a_page_drawn_while_a_loop_judges(lambda: judging.on_open(SESSIONS[1], self.final + S))
        self.assertEqual(opened, ([False], True))
        self.assertTrue(store.answered("GET", lambda: judging.on_open(SESSIONS[1], self.final + 2 * S)))
        self.assertEqual(store.locked(lambda con: con.execute("SELECT model_version FROM sessions WHERE id = ?",
                                                              (SESSIONS[1],)).fetchone()), (judging.model_version(),))

    def drawn_while_a_loop_waits_for_its_turn(self, view):
        """A log import has its turn and waits for an upload holding the lock; a page drawn then (store.answered) may
        have the lock only after the import's judgement (the import does not wait for a request that came after it
        asked). Returns what view() returned and whether the page had answered before the upload went on (or waited
        for the lock)."""
        holding, go_on, answered = threading.Event(), threading.Event(), []

        def upload():
            with store.serving(), store.LOCK:
                holding.set()
                self.assertTrue(go_on.wait(TIMEOUT_S), "the page never answered")
        holder = started(upload)
        self.assertTrue(holding.wait(TIMEOUT_S), "the upload never held the lock")
        loop = started(lambda: judging.on_log_lines([SESSIONS[0]], self.final + S))
        self.assertTrue(until(store.TURNS.locked), "the import never had its turn")
        page = started(lambda: answered.append(store.answered("GET", view)))
        self.assertTrue(until(lambda: not page.is_alive() or store.LOCK.waiting()), "the page neither ends nor waits")
        answered_first = not page.is_alive()
        go_on.set()
        for thread in (holder, loop, page):
            thread.join(TIMEOUT_S)
        return answered, answered_first

    def test_a_page_drawn_while_a_loop_waits_for_its_turn_does_not_wait_for_its_judgement(self):
        self.change(f"UPDATE sessions SET judged_ms = end_ms - 1 WHERE id IN ('{SESSIONS[1]}', '{SESSIONS[2]}')")
        caught_up = self.drawn_while_a_loop_waits_for_its_turn(lambda: judging.catch_up(now_ms=self.final + S))
        self.assertEqual(caught_up, ([0], True))
        self.assertEqual(self.stale(), [SESSIONS[1], SESSIONS[2]])

    def test_a_session_page_leaves_the_intent_it_found_to_the_round_while_a_loop_has_its_turn(self):
        """visit_intent.keep, after the page's read: the round's refresh keeps it (the intent is shown as found)."""
        with mock.patch.object(visit_intent, "_keep") as kept:
            self.assertEqual(self.drawn_while_a_loop_waits_for_its_turn(
                lambda: visit_intent.keep((SESSIONS[1], 1, "start", None))), ([None], True))
            kept.assert_not_called()
            visit_intent.keep((SESSIONS[1], 1, "start", None))  # no loop in turn: kept as before
            kept.assert_called_once_with(SESSIONS[1], 1, "start", None)

    def test_a_loop_that_has_its_turn_after_a_page_looked_waits_for_the_page(self):
        """catch_up looks for a loop in turn within its own serving(): the import that asks after that look (the page
        held up just after it) judges only once the page has judged its two sessions."""
        self.change(f"UPDATE sessions SET judged_ms = end_ms - 1 WHERE id IN ('{SESSIONS[1]}', '{SESSIONS[2]}')")
        looked, go_on, real_db, real_rejudge, caught_up = threading.Event(), threading.Event(), store.db, judging.rejudge, []

        def held_db(*args, **kwargs):  # the page's look-up of its stale sessions, after it looked for a loop
            if threading.current_thread() is page and not looked.is_set():
                looked.set()
                self.assertTrue(go_on.wait(TIMEOUT_S), "the import never had its turn")
            return real_db(*args, **kwargs)

        def judged(con, session_id, now_ms=None, c=None):
            self.order.append(session_id)
            return real_rejudge(con, session_id, now_ms, c)
        with mock.patch.object(store, "db", held_db), mock.patch.object(judging, "rejudge", judged):
            page = threading.Thread(target=lambda: caught_up.append(judging.catch_up(now_ms=self.final + S)),
                                    daemon=True)
            page.start()
            self.assertTrue(looked.wait(TIMEOUT_S), "the page never looked")
            loop = started(lambda: judging.on_log_lines([SESSIONS[0]], self.final + S))
            self.assertTrue(until(store.TURNS.locked), "the import never had its turn")
            go_on.set()
            for thread in (page, loop):
                thread.join(TIMEOUT_S)
        self.assertEqual((caught_up, self.order), ([2], [SESSIONS[2], SESSIONS[1], SESSIONS[0]]))

    def test_a_request_a_loop_in_turn_waits_for_judges_the_sessions_it_opens(self):
        """A session page of two tabs (on_open for each, within the page's serving): the round has its turn after the
        first and waits for the page, so the page judges the second as well."""
        self.change(f"UPDATE sessions SET model_version = 'older' WHERE id IN ('{SESSIONS[1]}', '{SESSIONS[2]}')")
        opened = []
        with store.serving():
            opened.append(judging.on_open(SESSIONS[1], self.final + S))
            loop = started(lambda: judging.on_log_lines([SESSIONS[0]], self.final + S))
            self.assertTrue(until(store.TURNS.locked), "the import never had its turn")
            opened.append(judging.on_open(SESSIONS[2], self.final + S))
        loop.join(TIMEOUT_S)
        self.assertEqual(opened, [True, True])

    def test_a_page_waits_for_an_upload_that_holds_the_lock_and_judges_its_stale_sessions(self):
        """Not a loop's judgement: the page waits for the upload, as before, then judges them."""
        self.change(f"UPDATE sessions SET judged_ms = end_ms - 1 WHERE id IN ('{SESSIONS[1]}', '{SESSIONS[2]}')")
        holding, go_on, caught_up = threading.Event(), threading.Event(), []

        def upload():
            with store.LOCK:
                holding.set()
                self.assertTrue(go_on.wait(TIMEOUT_S), "the page never waited")
        holder = started(upload)
        self.assertTrue(holding.wait(TIMEOUT_S), "the upload never held the lock")
        page = started(lambda: caught_up.append(self.page(self.final + S)))
        self.assertTrue(until(lambda: store.LOCK.waiting() == 1), "the page waits for the upload")
        go_on.set()
        for thread in (holder, page):
            thread.join(TIMEOUT_S)
        self.assertEqual(caught_up, [2])
        self.assertEqual(self.stale(), [])


if __name__ == "__main__":
    unittest.main()
