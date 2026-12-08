"""One request of doctor and its answer (agentcake/doctor_net.py's exchange), against a server on 127.0.0.1 that
answers each way a relay may: whether the request went out before an error, and an answer whose body is cut short or
stalls after its status and headers, which the self-check upload keeps, as cake.js reads an upload's answer by its
status alone (Codex review, B7 rounds 4 and 5).

    python3 -I -m unittest discover -s tests -p test_doctor_exchange.py -v      (from the AgentCake folder)
"""
import os
import socket
import sys
import threading
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake.doctor_net import Network, exchange  # noqa: E402

TIMEOUT_S = 0.3  # the exchange's own; the stalling server waits longer
HEAD = b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\nX-Test: kept\r\n\r\nok"  # ten bytes said, two sent


class Relay:
    """A server on 127.0.0.1 that reads one request and then does what `answer` says: send these bytes and close
    ("close"), send them and stall past the exchange's timeout ("stall"), or close at once ("none")."""

    def __init__(self, answer, sent=HEAD):
        self.answer, self.sent = answer, sent
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        connection, _ = self.listener.accept()
        with connection:
            connection.recv(65536)
            if self.answer != "none":
                connection.sendall(self.sent)
            if self.answer == "stall":
                time.sleep(TIMEOUT_S * 4)

    def close(self):
        self.thread.join(TIMEOUT_S * 10)
        self.listener.close()


class Exchange(unittest.TestCase):
    def post(self, url, cut_body=True):
        return exchange(Network(), url, "POST", {"Content-Type": "text/plain"}, b"{}", TIMEOUT_S, cut_body=cut_body)

    def relay(self, answer):
        relay = Relay(answer)
        self.addCleanup(relay.close)
        return f"http://127.0.0.1:{relay.port}/cake/collect"

    def test_an_answer_whose_body_is_cut_short_or_stalls_keeps_its_status_and_headers(self):
        for answer in ("close", "stall"):
            got = self.post(self.relay(answer))
            with self.subTest(answer=answer):
                self.assertIsNone(got.error)
                self.assertEqual(got.answer.status, 200)
                self.assertIn(("X-Test", "kept"), got.answer.headers)
                self.assertTrue(got.sent)

    def test_without_cut_body_such_an_answer_is_an_error(self):
        got = self.post(self.relay("close"), cut_body=False)
        self.assertIsNone(got.answer)
        self.assertIsNotNone(got.error)

    def test_a_request_that_went_out_and_got_no_answer_says_so(self):
        got = self.post(self.relay("none"))
        self.assertIsNone(got.answer)
        self.assertTrue(got.sent)

    def test_a_request_that_could_not_go_out_says_so(self):
        closed = socket.create_server(("127.0.0.1", 0))
        port = closed.getsockname()[1]
        closed.close()  # nothing listens there now: the connection is refused
        plain = Relay("none")
        self.addCleanup(plain.close)
        for url in (f"http://127.0.0.1:{port}/cake/collect",
                    f"https://127.0.0.1:{plain.port}/cake/collect"):  # TLS to a server that speaks none
            got = self.post(url)
            with self.subTest(url=url):
                self.assertIsNone(got.answer)
                self.assertFalse(got.sent)


if __name__ == "__main__":
    unittest.main()
