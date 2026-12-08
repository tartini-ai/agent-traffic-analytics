"""How long `agentcake doctor` on a server looks for its self-check upload in cake.db after the exchange
(agentcake/doctor_selfcheck.py's awaited_arrival), with a clock and pause of the test's own: after an answer of success
or a gateway timeout, or none once the request went out, until the upload is there or data/doctor.json's
arrival_wait_s has passed; after any other answer, or an error before the request went out, one read.

    python3 -I -m unittest discover -s tests -p test_doctor_wait.py -v      (from the AgentCake folder)
"""
import errno
import http.client
import os
import socket
import ssl
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
from agentcake import doctor_public, doctor_selfcheck  # noqa: E402
from agentcake.doctor_net import Answer, Exchange  # noqa: E402


class ArrivalWait(unittest.TestCase):
    """After an answer of success (2xx), a 504 (a proxy that gave up waiting while AgentCake may still be writing it)
    or none after the request went out, doctor reads cake.db again until the upload is there, every arrival_poll_s for
    data/doctor.json's arrival_wait_s and no longer: a relay may answer before it sends the upload on. After any other
    answer, which something in front made for AgentCake, or an error before the request went out (the name, the
    connection or the TLS handshake failed): one read."""
    REGISTRATION, ARRIVAL = {"names": ["user-agent"]}, {"names": ["user-agent", "host"]}
    SENT = (TimeoutError("timed out"), http.client.RemoteDisconnected("Remote end closed connection without response"),
            ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"))
    UNSENT = (socket.gaierror(socket.EAI_NONAME, "nodename nor servname provided, or not known"),
              ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"),
              ssl.SSLCertVerificationError(1, "certificate verify failed"))

    def awaited(self, exchange, reads):
        """(the arrival doctor takes, the clock at each read, the clock at the end); reads: what each read finds, the
        last one again after them."""
        clock, at = [0.0], []

        def arrivals(session_id):
            at.append(clock[0])
            return reads[min(len(at), len(reads)) - 1]

        def pause(seconds):
            clock[0] += seconds
        with mock.patch.object(doctor_selfcheck, "arrivals", arrivals):
            return doctor_selfcheck.awaited_arrival("s", exchange, clock=lambda: clock[0], pause=pause), at, clock[0]

    @staticmethod
    def answered(status):
        return Exchange(Answer(status, [], b""), None, None)

    def test_an_upload_that_comes_after_a_success_or_a_gateway_timeout_is_waited_for(self):
        poll = doctor_public.load("data/doctor.json")["arrival_poll_s"]
        for status in (204, 200, 202, 504):
            arrival, at, _ = self.awaited(self.answered(status), [[self.REGISTRATION]] * 2 + [
                [self.REGISTRATION, self.ARRIVAL]])
            with self.subTest(status=status):
                self.assertIs(arrival, self.ARRIVAL)
                self.assertEqual(at, [0, poll, 2 * poll])

    def test_after_no_answer_once_the_request_went_out_too(self):
        for error in self.SENT + (ssl.SSLError(1, "tlsv1 alert internal error"),):  # an alert while the answer came
            arrival, at, _ = self.awaited(Exchange(None, error, None, True), [[self.REGISTRATION],
                                                                        [self.REGISTRATION, self.ARRIVAL]])
            with self.subTest(error=type(error).__name__):
                self.assertIs(arrival, self.ARRIVAL)
                self.assertEqual(len(at), 2)

    def test_an_upload_that_never_comes_is_looked_for_until_arrival_wait_s_and_no_longer(self):
        """Also with a poll interval that does not divide the wait (Codex review, B7 round 5, item 4): the last pause
        stops at the bound, where a full one would pass it."""
        doctor, real = doctor_public.load("data/doctor.json"), doctor_selfcheck.load
        for poll in (doctor["arrival_poll_s"], 0.4):
            data = dict(doctor, arrival_poll_s=poll)
            with mock.patch.object(doctor_selfcheck, "load",
                                   lambda name, data=data: data if name == "data/doctor.json" else real(name)):
                arrival, at, end = self.awaited(self.answered(204), [[self.REGISTRATION]])
            with self.subTest(poll=poll):
                self.assertIsNone(arrival)
                self.assertAlmostEqual(at[-1], doctor["arrival_wait_s"])
                self.assertAlmostEqual(end, doctor["arrival_wait_s"])
                self.assertGreater(len(at), 2)

    def test_after_an_answer_that_something_in_front_made_there_is_one_read(self):
        for status in (403, 404, 502, 503):
            arrival, at, _ = self.awaited(self.answered(status), [[self.REGISTRATION]])
            with self.subTest(status=status):
                self.assertIsNone(arrival)
                self.assertEqual(at, [0])

    def test_after_an_error_before_the_request_went_out_there_is_one_read(self):
        """The stage the exchange failed at says it, not the error's class: a timeout while connecting is no answer
        to a request that went out."""
        for error in self.UNSENT + (TimeoutError("timed out"), OSError(errno.EHOSTUNREACH, "No route to host")):
            arrival, at, _ = self.awaited(Exchange(None, error, None, False), [[self.REGISTRATION]])
            with self.subTest(error=type(error).__name__):
                self.assertIsNone(arrival)
                self.assertEqual(at, [0])

    def test_an_upload_already_there_is_taken_at_the_first_read(self):
        arrival, at, _ = self.awaited(self.answered(204), [[self.REGISTRATION, self.ARRIVAL]])
        self.assertIs(arrival, self.ARRIVAL)
        self.assertEqual(at, [0])


if __name__ == "__main__":
    unittest.main()
