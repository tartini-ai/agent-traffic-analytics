"""A GET of either listener of the dashboard is answered within store.serving() (agentcake/store.py's answered).

    python3 -I -m unittest discover -s tests -p test_pages_serving.py -v      (from the AgentCake folder)

A page, or what one shows, may take store.LOCK more than once: the judging of its stale sessions (judging.catch_up),
then what it fills in (api/web.py). Within store.serving(), a round judging meanwhile takes no turn in between
(tests/test_judging_turns.py). A POST is answered as before. Each view here says whether it ran within serving().
The dashboard's overview and its web page read in one snapshot (visits.snapshot), as the other pages do: a page drawn
while the round judges, which it does not wait for (judging.catch_up), shows no session two ways.
"""
import http.client
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from dashboard_harness import Running  # noqa: E402
from agentcake import config, dashboard_server, routes, server, store  # noqa: E402
from agentcake.api import visits, web_sessions  # noqa: E402
from agentcake.responses import Request, not_found  # noqa: E402


def serving():
    return bool(store.LOCK._own())


class PagesServing(unittest.TestCase):
    def setUp(self):
        self.seen = []

    def view(self, request):
        self.seen.append(serving())
        return not_found()

    def test_the_local_listener_answers_a_get_within_serving_and_a_post_as_before(self):
        cake_home.scratch(self.addCleanup)
        with mock.patch.object(routes, "resolve", lambda table, method, path: self.view):
            for method in ("GET", "POST"):
                server.answer(routes.LOCAL, method, Request("/api/overview", {}, http.client.HTTPMessage()))
        self.assertEqual(self.seen, [True, False])
        self.assertFalse(serving(), "ended with the answer")

    def test_the_dashboard_listener_answers_a_get_within_serving(self):
        dashboard = Running(self)
        real = dashboard_server.answers.answered

        def answered(handler, request):
            self.seen.append(serving())
            return real(handler, request)
        with mock.patch.object(dashboard_server.answers, "answered", answered):
            dashboard.get("/api/login")  # a view that needs no login
        self.assertEqual(self.seen, [True])


class PagesReadOneSnapshot(unittest.TestCase):
    def read_within(self, path, module, name):
        """Whether each call of module.<name>(con, ...) by the page at path found its connection in a transaction."""
        cake_home.scratch(self.addCleanup)
        real, seen = getattr(module, name), []

        def recorded(con, *args, **kwargs):
            seen.append(con.in_transaction)
            return real(con, *args, **kwargs)
        headers = http.client.HTTPMessage()
        headers["Host"] = f"127.0.0.1:{config.load_cfg()['port']}"  # the local page's own address
        with mock.patch.object(module, name, recorded):
            answer = server.answer(routes.LOCAL, "GET", Request(path, {}, headers))
        self.assertEqual(answer.status, 200, answer.body)
        self.assertTrue(seen, "never read")
        return all(seen)

    def test_the_overview_reads_its_counts_in_one_snapshot(self):
        self.assertTrue(self.read_within("/api/overview", visits, "counts"))

    def test_the_web_page_reads_its_sessions_in_one_snapshot(self):
        self.assertTrue(self.read_within("/api/web", web_sessions, "load"))


if __name__ == "__main__":
    unittest.main()
