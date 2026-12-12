"""`agentcake serve` restarts instead of hanging: agentcake/liveness.py.

    python3 -I -m unittest discover -s tests -p test_liveness.py -v      (from the AgentCake folder)

A listener that stops answering is probed probe_failures rounds in a row, then serve stops and returns exit_status,
with one line in the log (the words SERVER.md tells people to look for) and the restart kept in the data folder, in
the shape /api/health's contract gives it; memory still at restart_share of the limit after a reclaim restarts it (the
reclaim is test_liveness_reclaim.py's). A round where all answered tells systemd so (WATCHDOG=1); one that missed does
not. The probes are real requests to real listeners: one that answers, one whose answer never comes (each test's own),
a port where nothing listens, and an address this computer cannot reach, which gives way to the next. A restart ends
the process even when it cannot start a thread or write its lines, or when a line never returns. The memory side is
test_liveness_memory.py's, systemd's notify socket test_sd_notify.py's. Every run uses a scratch CAKE_HOME.
"""
import contextlib
import errno
import io
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from agentcake import liveness, server  # noqa: E402
from cake_server import START_TIMEOUT_S, free_port  # noqa: E402

END_AFTER = liveness._end_after  # the real one: Restart replaces it in the module for its loops
FAST = dict(liveness.settings(), check_s=0.05, probe_timeout_s=0.5, probe_failures=3, stop_wait_s=0.2, line_wait_s=0.2)
MB = 1024 * 1024
ROOT = os.path.dirname(HERE)
with open(os.path.join(ROOT, "SERVER.md"), encoding="utf-8") as _f:
    LOOK_FOR = re.search(r'journalctl -u cake \| grep "([^"]+)"', _f.read()).group(1)  # SERVER.md, "Memory"
with open(os.path.join(ROOT, "web/src/data/schema/health.schema.json"), encoding="utf-8") as _f:
    RESTART_KEYS = set(json.load(_f)["properties"]["memory"]["properties"]["restarts"]["items"]["properties"])


def scratch_home(test):
    home = tempfile.mkdtemp(prefix="agentcake-liveness-")
    test.addCleanup(shutil.rmtree, home, True)
    patcher = mock.patch.dict(os.environ, {"CAKE_HOME": home})
    patcher.start()
    test.addCleanup(patcher.stop)
    return home


def stuck():
    """A handler that never answers: the listener accepts and reads the request, then nothing comes back until its
    release is set. Each test makes its own, so that one test's end cannot make another's listener answer."""
    class Stuck(BaseHTTPRequestHandler):
        release = threading.Event()

        def do_OPTIONS(self):
            self.release.wait()

        def log_message(self, *a):
            pass
    return Stuck


def no_ipv6_loopback(real, tried):
    """socket.create_connection on a computer whose IPv6 is turned off: ::1 cannot be reached at all."""
    def connect(address, *args, **kwargs):
        tried.append(address)
        if address[0] == "::1":
            raise OSError(errno.EADDRNOTAVAIL, os.strerror(errno.EADDRNOTAVAIL))
        return real(address, *args, **kwargs)
    return connect


def serving(test, handler):
    """A listener on 127.0.0.1 serving in a thread of its own; shut down and closed after the test."""
    listener = server.Listener(("127.0.0.1", 0), handler)
    listener.thread = threading.Thread(target=listener.serve_forever, daemon=True)
    listener.thread.start()
    test.addCleanup(listener.server_close)
    test.addCleanup(lambda: listener.thread.is_alive() and listener.shutdown())
    return listener


class Round(unittest.TestCase):
    """One check at a time, with a stand-in probe and memory."""

    def watch(self, answers=(True,), memory=(None, None), clock=time.monotonic):
        listeners = [mock.Mock(server_address=("127.0.0.1", 7000 + n)) for n in range(len(answers))]
        replies = dict(zip(((l.server_address) for l in listeners), answers))
        self.reclaims = []  # the soft step before a restart for memory: test_liveness_reclaim.py's
        return liveness.Watch(listeners, probe=lambda addresses, timeout: replies[addresses[0]],
                              memory=lambda: memory, cfg=FAST, clock=clock,
                              reclaim=lambda: self.reclaims.append(True)), replies

    def test_all_answer(self):
        watch, _ = self.watch((True, True), (100 * MB, 600 * MB))
        self.assertEqual(liveness.OK, watch.round())

    def test_memory_still_at_the_share_after_a_reclaim_restarts(self):
        watch, _ = self.watch((True,), (int(0.8 * 600 * MB), 600 * MB))
        found = watch.round()
        self.assertEqual([True], self.reclaims)
        self.assertEqual((liveness.RESTART, liveness.MEMORY), found[:2])
        self.assertEqual((480, 600), (found[2]["used"], found[2]["limit"]))

    def test_memory_unknown_is_left_alone(self):
        for memory in ((None, None), (100 * MB, None), (None, 600 * MB)):
            self.assertEqual(liveness.OK, self.watch((True,), memory)[0].round())

    def test_a_listener_that_misses_rounds_in_a_row_restarts(self):
        watch, replies = self.watch((True, False))
        self.assertEqual([liveness.MISSED, liveness.MISSED], [watch.round(), watch.round()])
        found = watch.round()
        self.assertEqual((liveness.RESTART, liveness.STALLED), found[:2])
        self.assertEqual("127.0.0.1:7001", found[2]["address"])

    def test_an_answer_starts_the_count_again(self):
        watch, replies = self.watch((False,))
        self.assertEqual([liveness.MISSED, liveness.MISSED], [watch.round(), watch.round()])
        replies[("127.0.0.1", 7000)] = True
        self.assertEqual(liveness.OK, watch.round())
        replies[("127.0.0.1", 7000)] = False
        self.assertEqual([liveness.MISSED, liveness.MISSED], [watch.round(), watch.round()])

    def test_a_stall_says_how_long_it_lasted(self):
        watch, replies = self.watch((False,), clock=iter([0, 10, 20, 31, 40, 41, 50, 60, 70]).__next__)
        self.assertEqual([liveness.MISSED, liveness.MISSED], [watch.round(), watch.round()])
        self.assertEqual(31, watch.round()[2]["seconds"])  # from the start of the first round missed
        replies[("127.0.0.1", 7000)] = True
        self.assertEqual(liveness.OK, watch.round())
        replies[("127.0.0.1", 7000)] = False
        self.assertEqual([liveness.MISSED, liveness.MISSED], [watch.round(), watch.round()])
        self.assertEqual(29, watch.round()[2]["seconds"])  # an answer started the count again

    def test_a_stall_names_the_listener_as_it_listens(self):
        listener = mock.Mock(server_address=("::", 8080, 0, 0))
        watch = liveness.Watch([listener], probe=lambda addresses, timeout: False, memory=lambda: (None, None),
                               cfg=FAST)
        self.assertEqual([liveness.MISSED, liveness.MISSED], [watch.round(), watch.round()])
        self.assertEqual("[::]:8080", watch.round()[2]["address"])

    def test_listeners_on_all_addresses_are_asked_on_loopback(self):
        for host, asked in (("0.0.0.0", ["127.0.0.1"]), ("::", ["127.0.0.1", "::1"]), ("192.0.2.7", ["192.0.2.7"])):
            listener = mock.Mock(server_address=(host, 8080, 0, 0))
            self.assertEqual([(name, 8080) for name in asked], liveness.probe_addresses(listener, FAST))


class Probe(unittest.TestCase):
    """answers() sends a real OPTIONS / and takes any status."""

    def setUp(self):
        scratch_home(self)  # the public listener reads its settings

    def test_a_listener_of_serve_answers(self):
        for handler in (server.LocalHandler, server.PublicHandler):
            listener = serving(self, handler)
            self.assertTrue(liveness.answers([listener.server_address[:2]], FAST["probe_timeout_s"]))

    def test_one_that_never_answers_does_not(self):
        handler = stuck()
        listener = serving(self, handler)
        self.addCleanup(handler.release.set)
        began = time.monotonic()
        self.assertFalse(liveness.answers([listener.server_address[:2]], FAST["probe_timeout_s"]))
        # it waited for the answer: a wait on Windows can end one clock tick (about 15.6 ms) early
        self.assertGreaterEqual(time.monotonic() - began, FAST["probe_timeout_s"] - 0.02)
        self.assertLess(time.monotonic() - began, FAST["probe_timeout_s"] + 2)

    def test_nothing_listening_does_not(self):
        self.assertFalse(liveness.answers([("127.0.0.1", free_port())], FAST["probe_timeout_s"]))

    def test_an_address_that_cannot_be_reached_gives_way_to_the_next(self):
        listener = serving(self, server.LocalHandler)
        address = listener.server_address[:2]
        # Windows refuses a connection to a closed port only after it has tried again, later than FAST's timeout: the
        # probe's own timeout leaves time for that.
        self.assertTrue(liveness.answers([("127.0.0.1", free_port()), address], liveness.settings()["probe_timeout_s"]))
        tried = []
        with mock.patch.object(socket, "create_connection",
                               side_effect=no_ipv6_loopback(socket.create_connection, tried)):
            self.assertTrue(liveness.answers([("::1", address[1]), address], FAST["probe_timeout_s"]))
        self.assertEqual([("::1", address[1]), address], tried)

    def test_one_that_takes_no_connection_in_time_is_a_miss(self):
        tried = []

        def full_queue(address, *args, **kwargs):
            tried.append(address)
            raise TimeoutError("timed out")
        with mock.patch.object(socket, "create_connection", side_effect=full_queue):
            self.assertFalse(liveness.answers([("::1", 8080), ("127.0.0.1", 8080)], FAST["probe_timeout_s"]))
        self.assertEqual([("::1", 8080)], tried)  # the listener's queue is full, whichever address asks


class Restart(unittest.TestCase):
    """The watch's loop: a stall or memory ends serve with exit_status, logged and kept; WATCHDOG=1 only when well."""

    def setUp(self):
        self.home = scratch_home(self)
        self.addCleanup(liveness._restarted.clear)
        self.ended = []  # what _end_after was asked: replaced, so that no real os._exit can follow a test
        patches = [mock.patch.object(liveness, "settings", return_value=FAST),
                   mock.patch.object(liveness, "_end_after", side_effect=lambda wait_s, status: self.ended.append(
                       (wait_s, status))),
                   mock.patch.object(liveness.sd_notify, "notify")]
        self.notify = [patch.start() for patch in patches][2]
        for patch in patches:
            self.addCleanup(patch.stop)

    def run_loop(self, watch, listeners):
        """The loop until it returns (a restart), its log lines kept."""
        log = tempfile.TemporaryFile("w+", encoding="utf-8")
        self.addCleanup(log.close)
        thread = threading.Thread(target=liveness._loop, args=(watch, listeners, threading.Event(), None), daemon=True)
        with contextlib.redirect_stderr(log):
            thread.start()
            thread.join(FAST["probe_failures"] * (FAST["check_s"] + FAST["probe_timeout_s"]) + START_TIMEOUT_S)
        self.assertFalse(thread.is_alive())
        log.seek(0)
        return log.read()

    def test_a_stalled_listener_ends_serve_to_be_started_again(self):
        handler = stuck()
        good, stalled = serving(self, server.LocalHandler), serving(self, handler)
        self.addCleanup(handler.release.set)
        listeners = [good, stalled]
        began = time.monotonic()
        said = self.run_loop(liveness.Watch(listeners), listeners)
        self.assertGreaterEqual(time.monotonic() - began, FAST["probe_failures"] * FAST["probe_timeout_s"])
        self.assertEqual(FAST["exit_status"], liveness.restart_status())
        kept = liveness.restarts()
        self.assertEqual([liveness.STALLED], [entry["why"] for entry in kept])
        self.assertEqual("127.0.0.1:%d" % stalled.server_address[1], kept[0]["address"])
        self.assertLessEqual(set(kept[0]), RESTART_KEYS)  # as /api/health's contract has them
        self.assertIn("did not answer on 127.0.0.1:%d" % stalled.server_address[1], said)
        self.assertIn(LOOK_FOR, said)
        self.assertEqual([(FAST["stop_wait_s"], FAST["exit_status"])], self.ended)
        good.thread.join(START_TIMEOUT_S)  # stop_serving shut the listeners down, as SIGTERM does
        self.assertFalse(good.thread.is_alive())
        self.notify.assert_not_called()  # no round where all answered

    def test_memory_still_over_the_share_after_a_reclaim_ends_serve(self):
        listener, reclaims = serving(self, server.LocalHandler), []
        watch = liveness.Watch([listener], memory=lambda: (500 * MB, 600 * MB), reclaim=lambda: reclaims.append(True))
        said = self.run_loop(watch, [listener])
        self.assertEqual([True], reclaims)
        self.assertIn("uses 500 MB of memory, near the 600 MB it may use", said)
        self.assertIn(LOOK_FOR, said)
        self.assertEqual(FAST["exit_status"], liveness.restart_status())
        entry = liveness.restarts()[0]
        self.assertEqual((liveness.MEMORY, 500 * MB, 600 * MB),
                         (entry["why"], entry["used_bytes"], entry["limit_bytes"]))

    def test_rounds_where_all_answer_tell_systemd(self):
        listener = serving(self, server.LocalHandler)
        stop = threading.Event()
        watch = liveness.Watch([listener], memory=lambda: (100 * MB, 600 * MB))
        thread = threading.Thread(target=liveness._loop, args=(watch, [listener], stop, None), daemon=True)
        thread.start()
        deadline = time.monotonic() + START_TIMEOUT_S
        while self.notify.call_count < 3 and time.monotonic() < deadline:
            time.sleep(FAST["check_s"])
        stop.set()
        thread.join(START_TIMEOUT_S)
        self.assertGreaterEqual(self.notify.call_count, 3)
        self.assertEqual({"WATCHDOG=1"}, {call.args[0] for call in self.notify.call_args_list})
        self.assertIsNone(liveness.restart_status())

    def test_a_stop_that_does_not_end_ends_the_process(self):
        with mock.patch.object(liveness.os, "_exit") as end, contextlib.redirect_stderr(io.StringIO()) as said:
            END_AFTER(0, 75)
        end.assert_called_once_with(75)
        self.assertIn("did not stop within 0 seconds", said.getvalue())

    def test_a_late_stop_whose_line_fails_still_ends_the_process(self):
        with mock.patch.object(liveness.os, "_exit") as end, \
                mock.patch.object(liveness, "text", side_effect=BrokenPipeError(errno.EPIPE, "Broken pipe")):
            with self.assertRaises(BrokenPipeError):
                END_AFTER(0, 75)
        end.assert_called_once_with(75)

    def test_a_late_stop_whose_line_never_returns_still_ends_the_process(self):
        written = threading.Event()  # a log no one reads: the write waits for ever
        self.addCleanup(written.set)
        began = time.monotonic()
        with mock.patch.object(liveness.os, "_exit") as end, \
                mock.patch.object(liveness, "_say", side_effect=lambda line: written.wait()):
            END_AFTER(0, 75)
        end.assert_called_once_with(75)
        self.assertLess(time.monotonic() - began, FAST["line_wait_s"] + START_TIMEOUT_S)

    def test_a_restart_without_a_thread_to_be_had_ends_the_process_at_once(self):
        class Ended(BaseException):  # what os._exit does: nothing after it runs
            pass

        for error in (RuntimeError("can't start new thread"), MemoryError()):
            class NoThread:
                def __init__(self, *args, **kwargs):
                    pass

                def start(self, error=error):
                    raise error
            with mock.patch.object(liveness.threading, "Thread", NoThread), \
                    mock.patch.object(liveness.os, "_exit", side_effect=Ended) as end, \
                    mock.patch.object(liveness, "stop_serving") as stop:
                with self.assertRaises(Ended):
                    liveness.restart(liveness.STALLED, {"address": "127.0.0.1:1", "seconds": 60}, ["listener"])
            end.assert_called_once_with(FAST["exit_status"])
            stop.assert_not_called()
        self.assertEqual(["127.0.0.1:1"] * 2, [entry["address"] for entry in liveness.restarts()])  # kept first

    def test_kept_restarts_are_the_last_ones(self):
        for n in range(FAST["restarts_kept"] + 3):
            liveness._record(liveness.STALLED, {"address": "127.0.0.1:%d" % n}, FAST)
        kept = liveness.restarts()
        self.assertEqual(FAST["restarts_kept"], len(kept))
        self.assertEqual("127.0.0.1:%d" % (FAST["restarts_kept"] + 2), kept[-1]["address"])

    def test_a_record_that_cannot_be_written_leaves_no_file(self):
        full = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        with mock.patch.object(liveness.json, "dump", side_effect=full), \
                contextlib.redirect_stderr(io.StringIO()) as said:
            liveness._record(liveness.STALLED, {"address": "127.0.0.1:1"}, FAST)
        self.assertEqual([], os.listdir(self.home))  # neither the record nor its staging file
        self.assertIn(os.strerror(errno.ENOSPC), said.getvalue())

    def test_a_restart_whose_log_line_fails_still_stops_and_ends(self):
        with mock.patch.object(liveness, "stop_serving") as stop, \
                mock.patch.object(liveness, "text", side_effect=BrokenPipeError(errno.EPIPE, "Broken pipe")):
            with self.assertRaises(BrokenPipeError):
                liveness.restart(liveness.STALLED, {"address": "127.0.0.1:1", "seconds": 60}, ["listener"])
        stop.assert_called_once_with(["listener"])
        self.assertEqual([(FAST["stop_wait_s"], FAST["exit_status"])], self.ended)
        self.assertEqual(FAST["exit_status"], liveness.restart_status())

    def test_a_file_that_cannot_be_read_holds_none(self):
        with open(os.path.join(self.home, FAST["restarts_file"]), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual([], liveness.restarts())

    def test_entries_of_another_shape_are_left_out(self):
        good = {"at_ms": 1794456000000, "why": liveness.MEMORY, "used_bytes": 480 * MB, "limit_bytes": 600 * MB}
        with open(os.path.join(self.home, FAST["restarts_file"]), "w", encoding="utf-8") as f:
            json.dump([good, "x", {"at_ms": 1, "why": "other", "address": "a"}, {"why": liveness.STALLED, "address": "a"},
                       {"at_ms": "1", "why": liveness.STALLED, "address": "a"}, {"at_ms": 1, "why": liveness.MEMORY},
                       {"at_ms": True, "why": liveness.MEMORY, "used_bytes": 1, "limit_bytes": 2},
                       {"at_ms": 1, "why": liveness.MEMORY, "used_bytes": "1", "limit_bytes": 2},
                       {"at_ms": 1, "why": liveness.STALLED, "address": 8080}], f)
        self.assertEqual([good], liveness.restarts())

    def test_serve_returns_the_restart_status(self):
        home_lock = mock.patch.object(server.locks, "owner", return_value=contextlib.nullcontext())
        with home_lock, mock.patch.object(server, "_serve", lambda: liveness._restarted.append(75)):
            self.assertEqual(75, server.serve())
        liveness._restarted.clear()
        with home_lock, mock.patch.object(server, "_serve", lambda: None):
            self.assertEqual(0, server.serve())


if __name__ == "__main__":
    unittest.main()
