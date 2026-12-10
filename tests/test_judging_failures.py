"""A judgement that fails (agentcake/judging.py): rolled back and written to the log, and not tried again by the same
judge on the same data.

    python3 -I -m unittest discover -s tests -p test_judging_failures.py -v      (from the AgentCake folder)

The session keeps the verdict it had (none at all: the pages show it as a Human on thin evidence) and the data its
verdict did not see, so its replay is never freed for space (space.py). The maintenance round, the dashboard's
catch-up and an opened page leave it alone until new data comes, another judge is installed or a Python that reads
more codecs runs it, so it takes no turn from the sessions that can be judged: not the round's limit, not the sessions
an older judge judged after an upgrade.
"""
import http.client
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from agentcake import collect, config, evidence, judging, space, store  # noqa: E402
from agentcake.responses import Request  # noqa: E402

KEY = "ck_judging_failures"
T0 = 1_794_500_000_000
S = 1000
GOOD, BAD, OTHER = "a" * 32, "b" * 32, "c" * 32
CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
          "Safari/537.36")


def batch(sid, seq, t):
    """Three clicks after short pointer paths, on one page view."""
    raw = []
    for i in range(3):
        at = t + i * S
        raw += [{"t": at - 300 + k * 50, "ty": "mousemove", "cx": 100 + 7 * k, "cy": 200 + 3 * k, "tr": 1}
                for k in range(5)]
        raw.append({"t": at, "ty": "click", "cx": 135, "cy": 215, "tr": 1})
    page = [{"t": t, "ty": "page", "n": 1, "nav": "navigate"}] if seq == 0 else []
    return {"v": 1, "k": KEY, "s": sid, "pv": sid[:8] + "0" * 24, "seq": seq, "t": t, "u": "https://shop.example/",
            "why": "timer", "ua": CHROME, "wd": False, "e": [], "r": raw, "x": page}


class FailedJudgement(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0, stale_judge_batch_sessions=1)
        self.con = store.db()
        self.addCleanup(self.con.close)
        self.tried = []
        real = evidence.session_evidence

        self.failing = {BAD}

        def read(con, session_id, c=None, now_s=None):
            self.tried.append(session_id)
            if session_id in self.failing:
                raise ValueError("a record this judge cannot read")
            return real(con, session_id, c, now_s)
        patcher = mock.patch.object(judging.evidence, "session_evidence", side_effect=read)
        patcher.start()
        self.addCleanup(patcher.stop)
        logged = mock.patch.object(judging.traceback, "print_exc")
        self.logged = logged.start()
        self.addCleanup(logged.stop)

    def post(self, sid, seq, t, replay=False):
        body = batch(sid, seq, t)
        if replay:  # an rrweb event: a replay space.py may free
            body["e"] = [{"type": 3, "timestamp": t + 1, "data": {"source": 1, "positions": []}}]
        with mock.patch.object(collect, "clock_ms", return_value=t):
            answer = collect.from_local(Request("/collect", {}, http.client.HTTPMessage(), json.dumps(body).encode()))
        self.assertEqual(answer.status, 204)

    def row(self, sid, *columns):
        return self.con.execute(f"SELECT {', '.join(columns)} FROM sessions WHERE id=?", (sid,)).fetchone()

    def test_the_round_leaves_a_session_that_cannot_be_judged_alone_until_new_data_comes(self):
        quiet_ms = config.load_cfg()["judge_quiet_s"] * S
        self.post(BAD, 0, T0)
        self.assertEqual((self.tried, self.logged.call_count), ([BAD], 1), "judged on its data, failed, logged")
        self.assertEqual(self.row(BAD, "verdict_class", "judged_ms"), (None, 0), "no verdict; its data not seen")
        for n in range(3):
            judging.tick(T0 + quiet_ms + n * S)
            judging.catch_up(now_ms=T0 + quiet_ms + n * S)
            judging.on_open(BAD, T0 + quiet_ms + n * S)
        self.assertEqual((self.tried, self.logged.call_count), ([BAD], 1), "the same judge on the same data: not again")
        later = T0 + 300 * S
        self.post(BAD, 1, later)
        self.assertEqual((self.tried, self.logged.call_count), ([BAD, BAD], 2), "new data: tried again")

    def test_it_takes_no_turn_from_the_sessions_an_older_judge_judged(self):
        quiet_ms = config.load_cfg()["judge_quiet_s"] * S
        self.post(GOOD, 0, T0)
        self.post(BAD, 0, T0 + S)  # the newest: the round, latest first, comes to it first
        judging.tick(T0 + S + quiet_ms)
        self.con.execute("UPDATE sessions SET model_version='an older judge'")  # an upgrade
        self.con.commit()
        for n in range(1, 4):  # one judgement a round (stale_judge_batch_sessions 1)
            judging.tick(T0 + S + quiet_ms + n * S)
        self.assertEqual(self.row(GOOD, "model_version"), (judging.model_version(),), "GOOD was reached")
        self.assertEqual(self.tried.count(BAD), 2, "BAD: once on its data, once by the new judge")

    def test_a_python_that_reads_more_codecs_tries_it_again(self):
        """The judge failed on a Python that could not read some of its records (lzma on one built without it; zstd an
        AgentCake before 0.6.5 wrote, before Python 3.14), whose doctor says to run another: there the same judge tries
        it again, once."""
        quiet_ms = config.load_cfg()["judge_quiet_s"] * S
        with mock.patch("agentcake.codecs.readable", return_value=("zlib",)):
            self.post(BAD, 0, T0)
        self.assertEqual(self.tried, [BAD])
        self.failing = set()  # this Python reads them
        for n in range(2):
            judging.tick(T0 + quiet_ms + n * S)
        self.assertEqual(self.tried, [BAD, BAD])
        self.assertIsNotNone(self.row(BAD, "verdict_class")[0])


    def test_a_judgement_that_failed_on_imported_log_lines_keeps_the_replay(self):
        """Log lines bring a session no new end (end_ms), so its judged_ms still reaches it when judging them fails:
        the verdict is older than its data all the same, and space.py frees no replay a later judge would need."""
        quiet_ms = config.load_cfg()["judge_quiet_s"] * S
        self.post(GOOD, 0, T0, replay=True)
        judging.tick(T0 + quiet_ms)
        later = T0 + config.load_cfg()["auto_free_quiet_ms"] + quiet_ms  # quiet long enough to be freed
        self.assertIn(GOOD, space._freeable(self.con, config.load_cfg(), later, 10), "a final verdict: freeable")
        self.failing.add(GOOD)
        judging.on_log_lines([GOOD], T0 + 2 * quiet_ms)
        self.assertEqual(self.logged.call_count, 1)
        self.assertNotIn(GOOD, space._freeable(self.con, config.load_cfg(), later, 10))

    def test_a_freed_session_that_got_another_upload_takes_no_turn_in_the_round(self):
        """Its verdict stands (rejudge), so the round of final verdicts leaves it out, as it says: else, the newest,
        it took the round's one turn (stale_judge_batch_sessions 1) every time and an older session waited."""
        quiet_ms = config.load_cfg()["judge_quiet_s"] * S
        self.post(GOOD, 0, T0)
        self.post(OTHER, 0, T0 + S)
        judging.tick(T0 + S + quiet_ms)
        judging.tick(T0 + S + quiet_ms + 1)
        self.con.execute("UPDATE sessions SET replay_freed_ms=? WHERE id=?", (T0 + S + quiet_ms, OTHER))
        self.con.commit()
        self.post(GOOD, 1, T0 + 100 * S)
        self.post(OTHER, 1, T0 + 101 * S)
        self.tried.clear()
        for n in range(3):
            judging.tick(T0 + 101 * S + quiet_ms + n * S)
        self.assertEqual(self.tried, [GOOD], "GOOD's final verdict, once; OTHER's freed replay is not read")


if __name__ == "__main__":
    unittest.main()
