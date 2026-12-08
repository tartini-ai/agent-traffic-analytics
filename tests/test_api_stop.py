"""POST /api/stop: agentcake/api/stop.py and its route.

    python3 -I -m unittest discover -s tests -p test_api_stop.py -v      (from the AgentCake folder)

The view ends serve() only for a request that names this process's own id, from this computer's own pages or a
program on this computer, and only the local listener has it. A real `agentcake serve` ending on it is in
test_serve.py, and `agentcake stop` sending it on Windows in test_daemon.py.
"""
import os
import shutil
import sys
import tempfile
import threading
import unittest
from http import HTTPStatus
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from api_client import Client  # noqa: E402
from cake_server import free_port  # noqa: E402
from agentcake import routes  # noqa: E402
from agentcake.api import answers, stop  # noqa: E402


class StopView(unittest.TestCase):
    def setUp(self):
        home = tempfile.mkdtemp(prefix="agentcake-api-stop-")
        self.addCleanup(shutil.rmtree, home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)
        self.ended = []
        named = mock.patch.object(stop, "_ENDS", [])
        named.start()
        self.addCleanup(named.stop)
        stop.when_asked(self.ended.append)  # what serve() names: it is given the thread that answers
        self.client = Client()

    def post(self, body, **options):
        return self.client.post(stop.ROUTE, body, **options)

    def test_its_own_id_ends_serve(self):
        answer = self.post({"pid": os.getpid()})
        self.assertEqual(answer.status, HTTPStatus.OK, answer.body)
        self.assertEqual(answer.body, {"pid": os.getpid()})
        self.assertEqual(self.ended, [threading.current_thread()], "ended once the thread answering has sent it")

    def test_another_id_is_refused_and_nothing_ends(self):
        """The pid file names another process: a server's id that passed to another program, or another AgentCake."""
        answer = self.post({"pid": os.getpid() + 1})
        self.assertEqual(answer.status, HTTPStatus.CONFLICT, answer.body)
        self.assertIn(str(os.getpid()), answer.body["error"])
        self.assertEqual(self.ended, [])

    def test_a_body_that_names_no_process_is_refused(self):
        for body in ({}, {"pid": str(os.getpid())}, {"pid": True}, {"pid": float(os.getpid())}, {"pid": None},
                     {"pid": os.getpid(), "all": True}, [os.getpid()]):
            with self.subTest(body=body):
                answer = self.post(body)
                self.assertEqual(answer.status, HTTPStatus.BAD_REQUEST, answer.body)
                self.assertIn("error", answer.body)
        self.assertEqual(self.ended, [])

    def test_only_this_computers_own_pages_and_programs_may_ask(self):
        refused = [(self.post({"pid": os.getpid()}, headers={"Origin": "https://evil.example"}), HTTPStatus.FORBIDDEN),
                   (Client(host="evil.example").post(stop.ROUTE, {"pid": os.getpid()}, headers={"Origin": None}),
                    HTTPStatus.FORBIDDEN),  # the Host alone: a page whose name points here (DNS rebinding)
                   (self.post({"pid": os.getpid()}, content_type="text/plain"), HTTPStatus.UNSUPPORTED_MEDIA_TYPE)]
        for answer, status in refused:
            self.assertEqual(answer.status, status, answer.body)
        self.assertEqual(self.ended, [])
        answer = self.post({"pid": os.getpid()}, headers={"Origin": None})  # a program on this computer: no Origin
        self.assertEqual(answer.status, HTTPStatus.OK, answer.body)

    def test_before_serve_names_what_ends_it_nothing_is_stopped(self):
        with mock.patch.object(stop, "_ENDS", []):
            answer = self.post({"pid": os.getpid()})
        self.assertEqual(answer.status, HTTPStatus.SERVICE_UNAVAILABLE, answer.body)
        self.assertEqual(self.ended, [])

    def test_only_the_local_listener_has_it(self):
        self.assertIs(routes.resolve(routes.LOCAL, "POST", stop.ROUTE), stop.view)
        self.assertIsNone(routes.resolve(routes.PUBLIC, "POST", stop.ROUTE))
        self.assertIs(routes.resolve(routes.LOCAL, "GET", stop.ROUTE), answers.no_route)  # a JSON 404


if __name__ == "__main__":
    unittest.main()
