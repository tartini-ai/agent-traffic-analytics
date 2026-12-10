"""How long `agentcake doctor` on a server looks for its self-check upload in cake.db after the exchange
(agentcake/doctor_selfcheck.py's awaited_arrival), with a clock and pause of the test's own: after an answer of success
or a gateway timeout, or none once the request went out, until the upload is there or data/doctor.json's
arrival_wait_s has passed; after any other answer, or an error before the request went out, one read. And how long it
waits for this computer's AgentCake to take the self-check's registration (register): connecting, http_timeout_s, as
for any local page; once connected, the answer up to register_wait_s, as an AgentCake judging a large session after an
upgrade answers an upload only when that judgement is over (store.LOCK). The AgentCake there is a stand-in that answers
a given time after the request came, or not at all. And the self-check upload while AgentCake is busy (BusyAgentCake):
skipped as when it does not answer, never a failure of the route; a route that fails while it is free still fails.

    python3 -I -m unittest discover -s tests -p test_doctor_wait.py -v      (from the AgentCake folder)
"""
import errno
import http.client
import http.server
import json
import os
import socket
import ssl
import sys
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), HERE]
import cake_home  # noqa: E402
from agentcake import config, doctor_public, doctor_selfcheck, store  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from agentcake.doctor_lines import SKIP  # noqa: E402
from agentcake.doctor_net import Answer, Exchange  # noqa: E402
from agentcake.storage_config import now_ms  # noqa: E402
from agentcake.wording import text  # noqa: E402

CONNECT_S = 0.2  # http_timeout_s in these tests: what any local page gets
LATE_S = 10 * CONNECT_S  # a busy AgentCake answers this long after the request came, within register_wait_s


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


class Busy(http.server.ThreadingHTTPServer):
    """This computer's AgentCake, or what is in front of it, as a stand-in on a port of its own: it reads the request
    whole, then answers status after answer_after_s (none once the test has ended); answering() first."""

    def __init__(self, answer_after_s, status=204, answering=lambda: None):
        self.answer_after_s, self.status, self.answering = answer_after_s, status, answering
        self.done = threading.Event()
        super().__init__((config.LOCAL_HOST, 0), BusyHandler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def stop(self):
        self.done.set()
        self.shutdown()
        self.server_close()


class BusyHandler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if self.server.done.wait(self.server.answer_after_s):  # the test ended first
            return
        self.server.answering()
        self.send_response(self.server.status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        """Nothing printed."""


class RegistrationWait(unittest.TestCase):
    """doctor_selfcheck.register: connected, the answer may take as long as register_wait_s; nothing listening
    fails at once, as before."""
    BODY = b'{"k": "ck_doctor_wait", "s": "selfcheck0", "e": []}'

    def setUp(self):
        cake_home.scratch(self.addCleanup)

    def c(self, port):
        return dict(config.load_cfg(), port=port, http_timeout_s=CONNECT_S)

    def registered(self, answer_after_s):
        busy = Busy(answer_after_s)
        self.addCleanup(busy.stop)
        return doctor_selfcheck.register(self.c(busy.server_address[1]), self.BODY)

    def test_a_busy_agentcake_that_answers_after_the_local_pages_timeout_takes_the_registration(self):
        """Connecting waits http_timeout_s, as for any local page; the answer, register_wait_s."""
        self.assertGreater(load("data/doctor.json")["register_wait_s"], LATE_S)
        with mock.patch.object(socket, "create_connection", wraps=socket.create_connection) as connected:
            self.assertTrue(self.registered(LATE_S))
        self.assertEqual(connected.call_args.args[1], CONNECT_S)

    def test_one_that_does_not_answer_within_register_wait_s_has_not_taken_it(self):
        numbers = dict(load("data/doctor.json"), register_wait_s=CONNECT_S)
        with mock.patch.object(doctor_selfcheck, "load", lambda name: numbers):
            self.assertFalse(self.registered(LATE_S))

    def test_nothing_listening_is_no_registration(self):
        with socket.socket() as closed:
            closed.bind((config.LOCAL_HOST, 0))
            port = closed.getsockname()[1]  # bound, not listening: the connection is refused
            self.assertFalse(doctor_selfcheck.register(self.c(port), self.BODY))


class Net:
    """doctor_public.Network with every name at a documentation address, where the stand-in at port listens."""

    def __init__(self, port):
        self.port = port

    def resolve(self, host, port):
        return ["192.0.2.10"]

    def connect(self, address, port, timeout):
        return socket.create_connection((config.LOCAL_HOST, self.port), timeout)


class BusyAgentCake(unittest.TestCase):
    """The self-check upload while this computer's AgentCake judges a large session (after an upgrade every session is
    judged anew): it reads the answer for as long as the registration, register_wait_s (connecting stays
    public_timeout_s). A proxy in front that gives up first (a 5xx), none, or a relay's answer before it sends the
    upload on (a 2xx), and the upload not arrived: doctor waits for AgentCake to take a local upload again (no longer
    busy), then looks for the upload. After a 5xx or none, kept only after the answer came, or not taken: the
    self-check's lines are skipped as when AgentCake does not answer (doctor_public_why_local), never a failure of the
    route. A route that fails while AgentCake is free still fails, without waiting register_wait_s. The AgentCake here
    keeps each upload request it takes in cake.db's requests table, as collect does."""
    URL, ORIGIN = "http://cake.example/collect", "https://shop.example"
    REGISTRATION, ARRIVAL = {"names": ["user-agent"]}, {"names": ["user-agent", "origin", "host"]}

    def setUp(self):
        cake_home.scratch(self.addCleanup)
        config.save_user(site_key="ck_doctor_wait")
        self.session, self.registered, self.kept_later = None, [], False
        self.numbers = dict(load("data/doctor.json"), public_timeout_s=CONNECT_S, register_wait_s=4 * LATE_S,
                            arrival_wait_s=CONNECT_S, arrival_poll_s=CONNECT_S / 10)
        read = doctor_selfcheck.arrivals

        def arrivals(session_id):
            if self.kept_later and len(read(session_id)) == 1:  # AgentCake keeps it now, after the answer came
                self.keep(self.ARRIVAL)
            return read(session_id)
        for patcher in (mock.patch.object(doctor_selfcheck, "load",
                                          lambda name: self.numbers if name == "data/doctor.json" else load(name)),
                        mock.patch.object(doctor_selfcheck, "arrivals", arrivals)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def keep(self, facts, session_id=None):
        """AgentCake keeps an upload request of the self-check's session (or another) now."""
        store.locked(lambda con: con.execute("INSERT INTO requests(session_id, recv_ms, facts) VALUES(?,?,?)", (
            session_id or self.session, now_ms(), json.dumps(facts))))

    def self_check(self, public, local=lambda: True):
        """send_self_check through a route whose end is public (a Busy); local(): whether this computer's AgentCake
        takes an upload after the registration (which it keeps)."""
        def register(c, body):
            self.registered.append(body)
            if len(self.registered) == 1:
                self.session = json.loads(body)["s"]
                self.keep(self.REGISTRATION)
                return True
            taken = local()
            if taken:
                self.keep(self.REGISTRATION, json.loads(body)["s"])
            return taken
        self.addCleanup(public.stop)
        with mock.patch.object(doctor_selfcheck, "register", register):
            return doctor_selfcheck.send_self_check(config.load_cfg(), {"ok": True}, Net(public.server_address[1]),
                                                    self.URL, self.ORIGIN)

    def skipped(self, upload):
        lines = doctor_selfcheck.upload_lines(config.load_cfg(), upload, path=False)
        return {verdict for _, verdict, _ in lines}, {info for _, _, info in lines}

    def test_an_answer_later_than_public_timeout_s_is_read_for_as_long_as_the_registration(self):
        upload = self.self_check(Busy(LATE_S, answering=lambda: self.keep(self.ARRIVAL)))
        self.assertIsNotNone(upload)
        self.assertEqual(upload.exchange.answer.status, 204, upload.exchange.error)
        self.assertEqual(upload.arrival, self.ARRIVAL)

    def test_a_proxy_that_gives_up_while_agentcake_judges_is_a_skip(self):
        """A 504 at once; AgentCake takes the upload once its judgement is over, the local upload with it."""
        def judged():
            self.keep(self.ARRIVAL)
            return True
        upload = self.self_check(Busy(0, status=504), local=judged)
        self.assertIsNone(upload)
        verdicts, infos = self.skipped(upload)
        self.assertEqual(verdicts, {SKIP})
        self.assertTrue(all(text("doctor_public_why_local") in info for info in infos), infos)

    def test_an_upload_kept_only_after_the_gateways_answer_is_a_skip(self):
        self.kept_later = True
        self.assertIsNone(self.self_check(Busy(0, status=504)))

    def test_an_upload_kept_before_the_gateways_answer_is_judged_as_before(self):
        """AgentCake kept it, then something in front answered 504: cake.js sends it again, a failure of the route."""
        upload = self.self_check(Busy(0, status=504, answering=lambda: self.keep(self.ARRIVAL)))
        self.assertEqual(upload.arrival, self.ARRIVAL)
        verdicts, _ = self.skipped(upload)
        self.assertIn(False, verdicts)

    def test_a_relay_that_answers_first_while_agentcake_judges_is_waited_for(self):
        """A 204 at once, the upload sent on behind a judgement: kept once AgentCake took a local upload again."""
        def judged():
            self.keep(self.ARRIVAL)
            return True
        upload = self.self_check(Busy(0, status=204), local=judged)
        self.assertEqual(upload.arrival, self.ARRIVAL)

    def test_an_agentcake_that_does_not_take_an_upload_again_is_a_skip(self):
        self.assertIsNone(self.self_check(Busy(0, status=502), local=lambda: False))

    def test_a_route_that_fails_while_agentcake_is_free_fails_without_waiting_register_wait_s(self):
        began = time.monotonic()
        upload = self.self_check(Busy(0, status=502))
        self.assertLess(time.monotonic() - began, self.numbers["register_wait_s"] / 2)
        self.assertEqual(upload.exchange.answer.status, 502)
        self.assertIsNone(upload.arrival)
        verdicts, _ = self.skipped(upload)
        self.assertIn(False, verdicts)


if __name__ == "__main__":
    unittest.main()
