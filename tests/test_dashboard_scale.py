"""The dashboard's answers take work that grows with the sessions, not with the sessions squared: GET /api/overview,
/api/web, /api/sessions (on a path too) and /api/funnel over four times the sessions do at most SLACK
times four times the work in SQLite.

    python3 -I -m unittest discover -s tests -p test_dashboard_scale.py -v      (from the AgentCake folder)

The work is counted, not timed: SQLite's virtual machine steps in the statements of the connections the views open
(visits.connect), so the test reads the same on a slow computer and a busy one. A statement that looks every tab session
up again for each session (as the lists' tab join once did, through an index SQLite built of sessions.is_test, nearly
all of them 0) does about sixteen times the work over four times the sessions.
"""
import json
import os
import sqlite3
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cake_home  # noqa: E402
import visit_rows  # noqa: E402
from api_client import Client  # noqa: E402
from agentcake import config, judging, store  # noqa: E402
from agentcake.api import periods, visits  # noqa: E402

NOW = 1_794_500_000_000
MINUTE_MS = 60_000
SMALL, GROWTH = 40, 4  # sessions, and how many times as many the second count is over
SLACK = 1.5  # linear work over GROWTH times the sessions is about GROWTH times; the squared, about GROWTH squared
STEP = 10  # the progress handler is called every STEP virtual machine instructions
VERDICTS = ("human", "agent", "mixed", "bot", "not_sure")
DETAIL = json.dumps({"display_name": "Claude", "category": None, "operator": "Anthropic", "name_certainty": "likely"})
# each request's query as Client.send takes it (a list of values per name: "path" is also Client.get's own argument)
ASKED = {"overview": ("/api/overview", {}),
         "web": ("/api/web", {}),
         "sessions": ("/api/sessions", {}),
         "agent sessions": ("/api/sessions", {"verdict": ["agent"], "agent": ["Claude"]}),
         "sessions on a path": ("/api/sessions", {"path": ["/cart"]}),
         "funnel": ("/api/funnel", {"step": ["/product", "/cart"]})}


class Scale(unittest.TestCase):
    def shortDescription(self):
        """What `unittest -v` prints under the test's name: the SQLite it counted on (each Python brings its own)."""
        return f"the work over {GROWTH} times the sessions, on SQLite {sqlite3.sqlite_version}"

    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key="ck_scale", disk_min_free_mb=0)

    def fill(self, first, sessions):
        """sessions sessions (numbered from first), one every 7 minutes back from NOW, every third of two tabs, each tab
        with page views on two paths and its first page record read (session_web.entry_t), but every fifth session's
        tabs, which web.fill describes at the first request; with the first ones, a self-check and another site's
        upload besides."""
        con = store.db()
        try:
            tabs = []
            for n in range(first, first + sessions):
                start = NOW - (n + 1) * 7 * MINUTE_MS
                verdict = VERDICTS[n % len(VERDICTS)]
                ids = [f"t{n:05d}a"] + ([f"t{n:05d}b"] if n % 3 == 0 else [])
                for k, tab in enumerate(ids):
                    tabs.append((tab, start + k * MINUTE_MS, verdict, n, None if n % 5 == 4 else start))
            if not first:
                tabs += [("self-check", NOW - MINUTE_MS, "human", None, NOW), ("other-site", NOW - MINUTE_MS, "human",
                                                                                 None, NOW)]
            for tab, start, verdict, n, entry_t in tabs:
                con.execute("INSERT INTO sessions(id, start_ms, end_ms, url, origin, is_test, verdict_class, "
                            "verdict_detail, model_version) VALUES(?,?,?,?,?,?,?,?,?)",
                            (tab, start, start + MINUTE_MS, "https://shop.example/product", "other"
                             if tab == "other-site" else "site", int(tab == "self-check"), verdict,
                             DETAIL if verdict in ("agent", "mixed") else None, judging.model_version()))
                con.execute("INSERT INTO session_web(session_id, tab_id, visitor, entry_t, first_t, last_t, "
                            "referring_domain, channel, browser, os, device_type) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (tab, tab, f"visitor{n}", entry_t, start, start + MINUTE_MS, "", "Direct", "Chrome",
                             "macOS", "Desktop"))
                con.executemany("INSERT INTO web_paths(session_id, path, views) VALUES(?,?,?)",
                                [(tab, "/product", 2), (tab, "/cart", 1)])
            con.commit()
            for n in range(first, first + sessions):
                if n % 3:
                    continue
                visit_rows.joined(con, f"v{n:05d}", [(f"t{n:05d}a", None), (f"t{n:05d}b", None)])
            visit_rows.alone(con)
        finally:
            con.close()

    def work(self, sessions):
        """{request: SQLite steps of its answer}, each answered 200, the session list holding all the sessions and
        web.fill having described every tab."""
        steps = [0]

        def counted():
            con = connect()

            def step():
                steps[0] += STEP
                return 0  # go on
            con.set_progress_handler(step, STEP)
            return con
        connect, found = visits.connect, {}
        with mock.patch.object(visits, "connect", counted), mock.patch.object(judging, "catch_up"), \
                mock.patch.object(periods, "now_ms", lambda: NOW):
            for name, (route, query) in ASKED.items():
                steps[0] = 0
                answer = Client().send("GET", route, b"", None, query)
                self.assertEqual(answer.status, 200, (name, answer.body))
                found[name] = steps[0]
                if name == "sessions":
                    self.assertEqual(answer.body["total"], sessions)
        con = store.db()
        try:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM session_web WHERE entry_t IS NULL").fetchone()[0], 0)
        finally:
            con.close()
        return found

    def test_work_grows_with_the_sessions(self):
        self.fill(0, SMALL)
        few = self.work(SMALL)
        self.fill(SMALL, SMALL * (GROWTH - 1))  # more sessions, older ones: GROWTH times as many in all
        many = self.work(SMALL * GROWTH)
        grew = {name: round(many[name] / few[name], 1) for name in ASKED}
        self.assertEqual({name: times for name, times in grew.items() if times > GROWTH * SLACK}, {},
                         f"how many times the work grew over {GROWTH} times the sessions: {grew}")


if __name__ == "__main__":
    unittest.main()
