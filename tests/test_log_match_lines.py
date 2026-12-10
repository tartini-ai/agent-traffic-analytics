"""A log line that cannot be checked is that line's problem, not the import's (agentcake/log_match.py, edge_api.py,
detect/webbotauth.py).

    python3 -I -m unittest discover -s tests -p test_log_match_lines.py -v      (from the AgentCake folder)

Anyone can put a line in a site's access log: one request to the site is enough. A Host whose port holds a digit
int() refuses (U+00B2: nginx logs its bytes as \\xC2\\xB2, which the import reads back as that character) with Web Bot
Auth headers naming a published key, any signature, made the signature base raise ValueError. Nothing caught it: POST
/edge failed for the whole batch, `logs import` stopped there, and every run after stopped at the same line, so no
later line of any visitor came in. Now such a port is no port, the base cannot hold it, and the signature is
unrebuildable (declared), as for any component that cannot be derived; a ValueError of any other component is
unrebuildable too; and a line whose reading still fails is counted bad on its own while the others are read.
"""
import contextlib
import io
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import config, edge_api, log_match, store  # noqa: E402
from agentcake.detect import httpsig, lists, webbotauth  # noqa: E402
from agentcake.edge_secret import create_secret, srv_secret  # noqa: E402
from agentcake.edge_signature import HEADER, sign as edge_sign  # noqa: E402
from agentcake.responses import Request  # noqa: E402
from agentcake.units import MS_PER_S  # noqa: E402
from log_samples import SIGNER_HOST, SITE_HOST  # noqa: E402
from test_edge_api import envelope, headers_of  # noqa: E402
from test_webbotauth import AGENT, sign  # noqa: E402

T_MS = 1794500000000  # when the lines were logged
NO_DIGIT_PORT = SITE_HOST + ":\u00b2"  # str.isdigit() passes it, int() refuses it
FAILING_IP = "192.0.2.7"


def line(t_ms=T_MS, ip="192.0.2.44", host=SITE_HOST, signed=False):
    """A page request as `logs import` sends it; signed: by the test agent for SITE_HOST, whatever host it came to."""
    headers = [("User-Agent", "Mozilla/5.0")]
    if signed:
        headers = sign(headers, AGENT, "sig1", ['"@authority"'], url=f"https://{SIGNER_HOST}",
                       created=t_ms // MS_PER_S, authority=SITE_HOST)
    return {"t": t_ms, "ip": ip, "m": "GET", "u": "/", "s": 200, "h": host, "sc": "https",
            "hd": {name.lower(): value for name, value in headers}}


def directory():
    """The keys published: the test agent's only."""
    return webbotauth.KeyDirectory({SIGNER_HOST: [AGENT.jwk]}, webbotauth.default_settings())


class OneLine(unittest.TestCase):
    def setUp(self):
        home = tempfile.mkdtemp(prefix="agentcake-log-lines-")
        self.addCleanup(shutil.rmtree, home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": home})
        patch.start()
        self.addCleanup(patch.stop)
        self.c = config.load_cfg()
        self.con = store.db()
        self.addCleanup(self.con.close)

    def test_a_port_no_digit_can_be_makes_the_signature_unrebuildable(self):
        checked = log_match._Verifier(directory()).check(log_match._well_formed(line(host=NO_DIGIT_PORT, signed=True)))
        self.assertEqual((checked["outcome"], checked["code"]), ("declared", "unrebuildable"))
        self.assertEqual(log_match._Verifier(directory()).check(log_match._well_formed(line(signed=True)))["outcome"],
                         "verified")  # the same signature, at the host it was made for

    def test_any_value_error_of_a_component_is_unrebuildable(self):
        record = log_match._well_formed(line(signed=True))
        with mock.patch.object(httpsig, "signature_base", side_effect=ValueError("a component of its own kind")):
            checked = log_match._Verifier(directory()).check(record)
        self.assertEqual((checked["outcome"], checked["code"]), ("declared", "unrebuildable"))

    def test_a_line_whose_reading_fails_is_counted_bad_and_the_others_are_read(self):
        def check(verifier, record):
            if record.ip == FAILING_IP:
                raise RuntimeError(f"a fault of this line's own, at {record.ip}")
            return None

        lines = [line(ip=FAILING_IP), line(t_ms=T_MS + MS_PER_S)]
        log = io.StringIO()
        with mock.patch.object(log_match._Verifier, "check", autospec=True, side_effect=check), \
                contextlib.redirect_stderr(log):
            totals = log_match.record(self.con, json.loads(envelope(lines)), T_MS, self.c)
        self.assertEqual((totals["bad"], totals["records"]), (1, 1))
        self.assertEqual(len(log.getvalue().splitlines()), 1, log.getvalue())  # one line a batch: a bug shows
        self.assertIn("The first one failed with RuntimeError (test_log_match_lines.py, line ", log.getvalue())
        self.assertNotIn(FAILING_IP, log.getvalue())  # what an error says may quote the line: its kind and place only
        self.assertNotIn("a fault", log.getvalue())

    def test_a_log_that_cannot_be_written_fails_no_batch(self):
        """The line naming a batch's bad lines goes to a log that may be a pipe nobody reads any more: that fails the
        batch no more than the bad line does."""
        class ClosedPipe(io.StringIO):
            def write(self, text):
                raise BrokenPipeError("nobody reads the log")

        with mock.patch.object(log_match._Verifier, "check", autospec=True, side_effect=RuntimeError("a bug")), \
                contextlib.redirect_stderr(ClosedPipe()):
            totals = log_match.record(self.con, json.loads(envelope([line()])), T_MS, self.c)
        self.assertEqual((totals["bad"], totals["records"]), (1, 0))

    def test_an_error_of_this_computers_fails_the_batch_to_be_sent_again(self):
        """A folder, the database or memory failing is no line's fault: counted bad, every line would be dropped for
        good with a 200; the batch fails instead, and `logs import` sends it again on its next run."""
        for error in (OSError("the lists cannot be read"), sqlite3.OperationalError("database is locked"),
                      lists.ListsError("no lists"), MemoryError()):
            with self.subTest(error=type(error).__name__), \
                    mock.patch.object(log_match._Verifier, "check", autospec=True, side_effect=error), \
                    self.assertRaises(type(error)):
                log_match.record(self.con, json.loads(envelope([line()])), T_MS, self.c)

    def test_post_edge_lets_an_error_of_this_computers_out_to_be_answered_500(self):
        """POST /edge does not answer 200 for a batch this computer failed on: the error leaves edge_api.receive, the
        listener answers it 500 (server.guarded), and `logs import` sends the batch again."""
        create_secret()
        body = envelope([line()])
        request = Request(edge_api.ROUTE, {}, headers_of({HEADER: edge_sign(srv_secret(), body, int(time.time() *
                                                                                                    MS_PER_S))}), body)
        with mock.patch.object(log_match._Verifier, "check", autospec=True, side_effect=OSError("the lists")), \
                self.assertRaises(OSError):
            edge_api.receive(request)

    def test_post_edge_answers_a_batch_holding_such_a_line_and_reads_every_line(self):
        create_secret()
        body = envelope([line(host=NO_DIGIT_PORT, signed=True), line(t_ms=T_MS + MS_PER_S)])
        request = Request(edge_api.ROUTE, {}, headers_of({HEADER: edge_sign(srv_secret(), body, int(time.time() *
                                                                                                    MS_PER_S))}), body)
        with mock.patch.object(log_match._Verifier, "_directory", autospec=True, return_value=directory()):
            answer = edge_api.receive(request)
        self.assertEqual(answer.status, 200)
        self.assertEqual((json.loads(answer.body)["records"], json.loads(answer.body)["bad"]), (2, 0))


if __name__ == "__main__":
    unittest.main()
