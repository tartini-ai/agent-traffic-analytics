"""What the tests of a loop's judgement pausing for pages share (test_judge_pause.py, test_judge_pause_locks.py): the
judgement of a session by a log import, held at its start, and the checks once a test is over."""
import json
import os
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from test_judging_turns import KEY, SESSIONS, T0, S, batch  # noqa: E402
from test_store_turns import TIMEOUT_S, started  # noqa: E402
from agentcake import collect, config, datafiles, judge_pause, judging, store  # noqa: E402
from agentcake.responses import Request  # noqa: E402

MONITORING = hasattr(sys, "monitoring")
NOW = T0 + 10 * S
PAUSE_MS = 200  # judge_pause_max_ms in the tests of how long it pauses in all


def step(counter):
    counter[0] += 1


class Judgement:
    """The judgement of SESSIONS[0] by a log import (judging.on_log_lines: in turn, as the round after an upgrade), held
    at its start until go is set: meanwhile it makes Python calls (steps), each one an event to pause at."""

    def __init__(self, test):
        self.test = test
        self.held, self.go, self.done = threading.Event(), threading.Event(), threading.Event()
        self.paused, self.resumed = threading.Event(), threading.Event()
        self.steps, self.began, self.pauses = [0], [0], []  # pauses: how long each one lasted, in seconds
        real_judge, real_give_way = judging.verdict.judge, store.LOCK.give_way

        def judge(case, **kwargs):
            self.inside()
            return real_judge(case, **kwargs)

        def give_way(timeout_s):
            self.began[0] += 1
            self.paused.set()
            began = time.monotonic()
            try:
                return real_give_way(timeout_s)
            finally:
                self.pauses.append(time.monotonic() - began)
                self.resumed.set()
        test.enterContext(mock.patch.object(judging.verdict, "judge", judge))
        test.enterContext(mock.patch.object(store.LOCK, "give_way", give_way))
        test.addCleanup(self.go.set)  # a test that failed lets it end, and give the lock back for the next one

    def inside(self):
        """Held: Python calls until go."""
        self.held.set()
        while not self.go.is_set():
            step(self.steps)

    def start(self):
        def run():
            judging.on_log_lines([SESSIONS[0]], NOW)
            self.done.set()
        thread = started(run)
        self.test.addCleanup(self.end, thread)  # before the checks of PauseBase.assert_left_off, added earlier
        return thread

    def end(self, thread):
        """A test that failed lets it end: the next test, and the checks after this one, find the lock free."""
        self.go.set()
        thread.join(TIMEOUT_S)


class PauseBase(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0)
        for n, sid in enumerate(SESSIONS[:2]):
            self.post(batch(sid, T0 + n * S), T0 + n * S)
        self.addCleanup(self.assert_left_off)

    def post(self, body, at_ms):
        import http.client
        headers = http.client.HTTPMessage()
        headers["User-Agent"], headers["Accept-Language"] = "Mozilla/5.0", "en-US,en"
        with mock.patch.object(collect, "clock_ms", return_value=at_ms):
            answer = collect.from_local(Request("/collect", {}, headers, json.dumps(body).encode()))
        self.assertEqual(answer.status, 204, answer.body)

    def judged_ms(self, sid):
        return store.locked(lambda con: con.execute("SELECT judged_ms FROM sessions WHERE id = ?",
                                                    (sid,)).fetchone()[0])

    def pause_max_ms(self, ms):
        self.enterContext(mock.patch.dict(datafiles.load("data/api.json"), judge_pause_max_ms=ms))

    def assert_left_off(self):
        """Once it is over, no part that may pause is left, the events are off, and no GET is counted."""
        self.assertIsNone(judge_pause._region)
        self.assertFalse(judge_pause._armed)
        if judge_pause._tool:
            self.assertEqual(sys.monitoring.get_events(judge_pause._tool), 0)
        self.assertFalse(store.LOCK.served())



class PausingBase(PauseBase):
    """With sys.monitoring: the judgement of SESSIONS[0], and pauses longer than any test waits."""

    def setUp(self):
        super().setUp()
        self.pause_max_ms(TIMEOUT_S * 4 * 1000)  # only the page or a waiting thread ends one
        self.judgement = Judgement(self)

