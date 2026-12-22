"""A request whose view fails, on a listener of server.py in this process (test_server.py runs the rest of a real
one): answered 500 and its connection closed, GET or POST, on either listener, with one short line in the log instead
of a traceback; one that fails once its answer's headers went out is closed, with one line too; and the next request
is answered.

    python3 -I -m unittest discover -s tests -p test_server_failing_view.py -v      (from the AgentCake folder)
"""
import contextlib
import io
import itertools
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from http import HTTPStatus
from http.client import HTTPException
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cake_server import POLL_S, http  # noqa: E402
from agentcake import routes, server  # noqa: E402  (cake_server puts the repository first)
from agentcake.config import LOCAL_HOST  # noqa: E402
from agentcake.datafiles import sizes  # noqa: E402
from agentcake.responses import JSON, Response  # noqa: E402


class AFailingView(unittest.TestCase):
    """A view that raises (none is known to: a body json cannot read is refused 400, test_server_mode.py), a
    TimeoutError of its own too (a call that waited too long on something else: only a client too slow is dropped
    without a word, server.py), or whose answer cannot be written as UTF-8 or has a header Latin-1 cannot hold, is
    answered 500 and its connection closed, GET, HEAD or POST, on both listeners, with one line in the log, at most so
    long whatever the error says, instead of a traceback; and the next request is answered. A GET used to go unanswered,
    with the traceback in the log."""

    def setUp(self):
        home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": home})
        patch.start()
        self.addCleanup(patch.stop)

    def test_both_listeners_answer_500_and_write_one_short_line(self):
        cap = sizes()["max_chars"]["log_error"]
        said = {failing("a view that fails\n  on two lines"): "RuntimeError: a view that fails on two lines. ",
                failing("x" * (cap * 10)): "RuntimeError: " + "x" * (cap - len("RuntimeError: ")) + ". ",
                unencodable: "UnicodeEncodeError: ", odd_header: "UnicodeEncodeError: ",
                timed_out: "TimeoutError: a call of the view's own timed out. "}
        for handler, health in ((server.LocalHandler, "/api/health"), (server.PublicHandler, "/healthz")):
            base = self.listen(handler)
            for (view, shown), (method, sent) in itertools.product(
                    said.items(), (("POST", b"{}"), ("GET", None), ("HEAD", None))):
                log = io.StringIO()
                with mock.patch.object(routes, "resolve", return_value=view), contextlib.redirect_stderr(log):
                    status, _, body = http(base + routes.COLLECT, sent, {"Content-Type": "text/plain"}, method)
                self.assertEqual((status, body), (500, b"" if method == "HEAD" else b"server error"),
                                 (handler.__name__, method))
                self.assertEqual(len(log.getvalue().splitlines()), 1, log.getvalue())
                self.assertIn(shown, log.getvalue())
                self.assertNotIn("Traceback", log.getvalue())
            self.assertEqual(http(base + health)[0], 200, handler.__name__)

    def test_a_failure_once_the_headers_went_out_closes_the_connection_with_one_line(self):
        """Its status cannot change any more: the answer is cut short, the log says so in one line, and no 500."""
        cut, end_headers = [], server.LocalHandler.end_headers

        def failing_after(handler):  # the first answer's headers go out, then something fails before its body does
            end_headers(handler)
            if not cut:
                cut.append(handler.path)
                raise RuntimeError("after the headers")

        for handler, health in ((server.LocalHandler, "/api/health"), (server.PublicHandler, "/healthz")):
            base, log = self.listen(handler), io.StringIO()
            cut.clear()
            with mock.patch.object(server.LocalHandler, "end_headers", failing_after), contextlib.redirect_stderr(log):
                with self.assertRaises((HTTPException, OSError)):  # the headers of a 200, then the connection closed
                    http(base + health)
                self.assertEqual(http(base + health)[0], 200, handler.__name__)
            self.assertEqual(len(log.getvalue().splitlines()), 1, log.getvalue())
            self.assertIn("RuntimeError: after the headers", log.getvalue())
            self.assertNotIn("Traceback", log.getvalue())
            self.assertNotIn("500", log.getvalue())

    def test_a_client_gone_is_let_go_without_a_line(self):
        """A ConnectionError while a request is handled, here the one reading or writing a reset connection raises
        (the view raises it), is the client gone, no failure of a view: nothing to answer and nothing to log, as
        http.server lets a timed-out one go. It used to write a line saying it answered 500, then fail to."""
        for handler, health in ((server.LocalHandler, "/api/health"), (server.PublicHandler, "/healthz")):
            base, log = self.listen(handler), io.StringIO()
            with mock.patch.object(routes, "resolve", return_value=reset), contextlib.redirect_stderr(log):
                with self.assertRaises((HTTPException, OSError)):  # no answer: the connection closed
                    http(base + routes.COLLECT, b"{}", {"Content-Type": "text/plain"}, "POST")
            self.assertEqual(log.getvalue(), "", handler.__name__)
            self.assertEqual(http(base + health)[0], 200, handler.__name__)

    def test_a_preflight_passes_the_same_guard(self):
        """An OPTIONS (collect's preflight, which anyone may send the public listener) is answered through the same
        guard as a GET or a POST: its client gone is let go without a line, and any other failure writes one line, not
        a traceback. It used to run outside the guard, and each such preflight wrote a whole traceback in the log."""
        for error, lines in ((ConnectionResetError("reset by peer"), 0), (RuntimeError("the preflight failed"), 1)):
            for handler, health in ((server.LocalHandler, "/api/health"), (server.PublicHandler, "/healthz")):
                base, log, failed = self.listen(handler), io.StringIO(), []
                end_headers = server.LocalHandler.end_headers

                def failing_once(answering, error=error, failed=failed):
                    if not failed:
                        failed.append(answering.command)
                        raise error
                    end_headers(answering)

                with mock.patch.object(server.LocalHandler, "end_headers", failing_once), \
                        contextlib.redirect_stderr(log):
                    with contextlib.suppress(HTTPException, OSError):  # closed without an answer, or a 500
                        http(base + routes.COLLECT, None, {"Origin": "https://shop.example"}, "OPTIONS")
                    self.assertEqual(http(base + health)[0], 200, handler.__name__)
                self.assertEqual(failed, ["OPTIONS"], handler.__name__)
                self.assertEqual(len(log.getvalue().splitlines()), lines, (handler.__name__, log.getvalue()))
                self.assertNotIn("Traceback", log.getvalue())

    def test_a_500_before_the_body_was_read_lingers(self):
        """Closed at once with its body unread, the connection could be reset before the client reads the 500 (as
        server.linger says): a failure before the body is read (here, the settings) lingers as a refusal does."""
        base, log = self.listen(server.LocalHandler), io.StringIO()
        with mock.patch.object(server, "load_cfg", side_effect=RuntimeError("no settings")), \
                mock.patch.object(server, "linger", wraps=server.linger) as lingered, contextlib.redirect_stderr(log):
            status, _, body = http(base + routes.COLLECT, b"{" + b" " * 50_000 + b"}", {"Content-Type": "text/plain"},
                                   "POST")
            deadline = time.monotonic() + POLL_S * 50
            while not lingered.called and time.monotonic() < deadline:  # finish() runs once the answer is out
                time.sleep(POLL_S)
        self.assertEqual((status, body, lingered.called), (500, b"server error", True))

    def listen(self, handler):
        """The address of a listener with this handler on a free port, answering in a thread until the test ends."""
        listener = server.Listener((LOCAL_HOST, 0), handler)
        self.addCleanup(listener.server_close)
        threading.Thread(target=listener.serve_forever, kwargs={"poll_interval": POLL_S}, daemon=True).start()
        self.addCleanup(listener.shutdown)
        return f"http://{LOCAL_HOST}:{listener.server_address[1]}"


def failing(message):
    """A view that raises RuntimeError(message)."""
    def view(request):
        raise RuntimeError(message)
    return view


def odd_header(request):
    """A view whose answer has a header Latin-1 cannot hold: http.server raises once the status line is buffered,
    before anything is written (guarded drops the buffer, so the 500 is the only answer)."""
    return Response(HTTPStatus.OK, "{}", JSON, {"X-Note": "\u2603"})


def reset(request):
    """A view that meets its client gone (ConnectionResetError, as reading or writing a reset connection raises)."""
    raise ConnectionResetError("reset by peer")


def timed_out(request):
    """A view whose own call timed out (as urllib's reading of a stalled answer raises), not its client."""
    raise TimeoutError("a call of the view's own timed out")


def unencodable(request):
    """A view whose answer UTF-8 cannot write (a lone surrogate, as json.loads reads one from an upload's escape)."""
    return Response(HTTPStatus.OK, '{"echo": "\ud800"}', JSON)


if __name__ == "__main__":
    unittest.main()
