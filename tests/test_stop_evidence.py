"""What stop takes for evidence (agentcake/daemon.py), beyond test_daemon.py and test_daemon_windows.py.

    python3 -I -m unittest discover -s tests -p test_stop_evidence.py -v      (from the AgentCake folder)

On Windows taskkill is named only for a server that answered that it is stopping ({"pid": <its id>}) and has not
exited. A request that never reached the server (its connection refused, or cut off while it went out: urllib's
URLError), or whose answer was lost on the way back (a reset, an answer cut short), is not known to have been taken:
stop waits for the server's end, which may come all the same (another stop may have asked), and else says that it was
not stopped and why, naming no command that ends it. An answer that names another id comes from another process, as a
refusal does. On macOS and Linux kill -9 is named only for an id that ran AgentCake's server both just after SIGTERM
and at the end of the wait (processes.serves): one that ran it then and runs another program by the end passed on as
the server ended (stop says it stopped, removes the pid file, and never names that program's id), and any other id may
be another program's (the server may have exited at once and its id passed on before the first look, or ps may not
say): stop says it cannot tell, names no kill, and keeps the pid file. A health answer is a server's only when it is ok,
whatever it names, and a version too long for a number is no release. On Windows a folder of another computer's share
that the answer names is never looked at: that would reach the share with this user's credentials. Where health gives
no answer, whether a sandbox forbids the connection is told from a connection alone, with no request: a second request,
through urllib's usual opener, could follow a redirect or a proxy off this computer.
"""
import contextlib
import errno
import http.client
import io
import json
import os
import shutil
import socket
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cake_server import free_port  # noqa: E402
from test_daemon import IGNORES_SIGTERM, SIGNALS, alive  # noqa: E402
from test_processes import STAYS, launched  # noqa: E402
from test_stop_older import no_signal  # noqa: E402
from winapi_stand_in import RUNNING, Winapi, exists  # noqa: E402
from agentcake import daemon, paths, processes  # noqa: E402
from agentcake.config import LOCAL_HOST  # noqa: E402
from agentcake.units import MS_PER_S  # noqa: E402
from agentcake.wording import product, text  # noqa: E402

POSIX_HERE = "stands in Windows over this computer's processes, which os.kill(pid, 0) sees on macOS and Linux"
SERVER = 4242  # a server of the Winapi stand-in's own processes
WAIT_S = 0.2  # stop_wait_s: how long stop waits for an end that does not come


def refused():
    """urllib's error for a connection refused before anything was sent, as a request meets a closed listener."""
    return urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED, os.strerror(errno.ECONNREFUSED)))


class Evidence(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-stop-evidence-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.port = free_port()  # nothing listens there
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(self.port)})
        patch.start()
        self.addCleanup(patch.stop)
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"stop_wait_s": WAIT_S}, f)

    def write_pid_file(self, pid):
        with open(paths.pid_file(), "w", encoding="utf-8") as f:
            f.write(str(pid))

    def stop(self):
        """stop()'s exit code and printed text."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = daemon.stop()
        return code, out.getvalue().strip()

    def answering_as(self, pid):
        """Health answers as this folder's cake with this id."""
        return mock.patch.object(daemon, "running", return_value={"ok": True, "home": self.home, "pid": pid})

    def answering_once_as(self, pid):
        """Health answers as this folder's cake with this id once; then its page is gone."""
        answers = iter([{"ok": True, "home": self.home, "pid": pid}])
        return mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, None))

    def unsure(self, pid):
        """stop_unsure_running for process pid, in this system's words (or the stood-in Windows')."""
        return text("stop_unsure_running", pid=pid, pid_file=paths.tilde(paths.pid_file()), port=self.port)


@unittest.skipIf(os.name == "nt", POSIX_HERE)
class UnsentOnWindows(Evidence):
    def as_on_windows(self, calls=None):
        self.calls = calls or Winapi()
        for stand_in in (mock.patch.object(paths, "windows", return_value=True),
                         mock.patch.object(processes, "_windows_calls", return_value=self.calls),
                         mock.patch("os.kill", side_effect=AssertionError("a signal on Windows"))):
            stand_in.start()
            self.addCleanup(stand_in.stop)

    def test_a_request_refused_before_it_went_asked_nothing_and_no_command_ends_the_server(self):
        """The page answered as the server, then refused the connection that was to carry the request: the server
        never had it. stop waits for an end that may come all the same, then says the server was not stopped and why,
        and to stop it again: taskkill would end a server nobody asked."""
        server = launched(self, STAYS)  # held all along, and never asked: it stays
        self.as_on_windows()
        self.write_pid_file(server)
        with self.answering_once_as(server):  # the request itself goes to the port, where nothing listens
            code, said = self.stop()
        self.assertEqual((code, said), (1, text("stop_unanswered", pid=server, error=os.strerror(errno.ECONNREFUSED))))
        self.assertTrue(said.endswith("Run this command again."), said)
        self.assertNotIn("taskkill", said)
        waited = [wait for wait in self.calls.waits if wait[1]]  # without alive()'s looks, a wait of 0 ms
        self.assertEqual(waited, [(server, round(WAIT_S * MS_PER_S))], "an end that may come all the same")
        self.assertTrue(exists(server))
        self.assertTrue(os.path.exists(paths.pid_file()), "kept: the server it names still runs")

    def test_a_server_that_ends_all_the_same_is_stopped(self):
        """Another stop asked it a moment before: its listener closed first, and its end says it has stopped."""
        calls = Winapi(states={SERVER: RUNNING})
        self.as_on_windows(calls)
        self.write_pid_file(SERVER)

        def ends_and_refuses(*_):
            calls.end(SERVER)
            raise refused()
        with self.answering_once_as(SERVER), mock.patch.object(daemon, "ask", side_effect=ends_and_refuses):
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(os.path.exists(paths.pid_file()))

    def test_an_answer_lost_on_the_way_back_is_no_word_that_the_server_took_the_request(self):
        """The connection was reset after the request went out: whether the server had it is not known, and it does
        not end. stop waits for its end, then says that it was not stopped and why, naming no taskkill."""
        server = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(server)
        lost = ConnectionResetError(errno.ECONNRESET, os.strerror(errno.ECONNRESET))
        with self.answering_once_as(server), mock.patch.object(daemon, "ask", side_effect=lost):
            code, said = self.stop()
        self.assertEqual((code, said), (1, text("stop_unanswered", pid=server, error=os.strerror(errno.ECONNRESET))))
        self.assertTrue(said.endswith("Run this command again."), said)
        self.assertNotIn("taskkill", said)
        waited = [wait for wait in self.calls.waits if wait[1]]
        self.assertEqual(waited, [(server, round(WAIT_S * MS_PER_S))], "an end that may come all the same")
        self.assertTrue(os.path.exists(paths.pid_file()), "kept: the server it names still runs")

    def test_an_answer_that_names_another_id_comes_from_another_process(self):
        """Only the server the pid file names answers with its own id; another id is another process's answer, as a
        refusal is: the server was not asked, and nothing is waited for."""
        server = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(server)
        for answer in ({"pid": server + 1}, {"pid": str(server)}, {}, None, [server]):
            with self.subTest(answer=answer), self.answering_once_as(server), \
                    mock.patch.object(daemon, "ask", return_value=answer):
                code, said = self.stop()
            self.assertEqual((code, said), (1, self.unsure(server)))
        self.assertEqual([wait for wait in self.calls.waits if wait[1]], [])
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_only_the_stop_routes_own_answer_says_it_took_the_request(self):
        """api/stop answers exactly {"pid": <its id>}: an answer that names the id beside anything else (a health
        answer, an error) is no word that the server is stopping, and taskkill is named for none of them."""
        server = launched(self, STAYS)
        self.as_on_windows()
        self.write_pid_file(server)
        for answer in ({"ok": True, "home": self.home, "pid": server}, {"pid": server, "error": "unavailable"},
                       {"pid": server, "stopping": True}):
            with self.subTest(answer=answer), self.answering_once_as(server), \
                    mock.patch.object(daemon, "ask", return_value=answer):
                code, said = self.stop()
            self.assertEqual((code, said), (1, self.unsure(server)))
        self.assertEqual([wait for wait in self.calls.waits if wait[1]], [])
        self.assertTrue(os.path.exists(paths.pid_file()))


@unittest.skipIf(os.name == "nt", SIGNALS)
class PassedOn(Evidence):
    def test_an_id_that_runs_another_program_by_the_end_of_the_wait_is_the_servers_end(self):
        """The server exited on SIGTERM, and the system gave its id to another program, which stays: kill -9 with that
        id would end the other program."""
        other = launched(self, IGNORES_SIGTERM)  # the program that has the id at the end of the wait
        self.write_pid_file(other)
        with self.answering_as(other), mock.patch.object(processes, "serves", side_effect=[True, False]):
            self.assertEqual(self.stop(), (0, text("stopped")))
        self.assertFalse(os.path.exists(paths.pid_file()))
        self.assertTrue(alive(other), "the program that has the id now is left alone")

    def test_an_id_that_still_runs_the_server_is_named_for_kill(self):
        """AgentCake's server just after SIGTERM and at the end of the wait: kill -9 is for the server stop
        signalled."""
        server = launched(self, IGNORES_SIGTERM)
        self.write_pid_file(server)
        with self.answering_as(server), mock.patch.object(processes, "serves", side_effect=[True, True]):
            self.assertEqual(self.stop(), (1, text("did_not_stop", pid=server, seconds=WAIT_S,
                                                   log=paths.tilde(paths.log_file()))))
        self.assertTrue(os.path.exists(paths.pid_file()))

    def test_an_id_whose_command_line_was_not_seen_as_the_servers_both_times_is_left_to_a_look_with_ps(self):
        """The server may have exited at once and its id gone to another program before the look just after SIGTERM,
        or ps may not say (denied, slow, an ended process not collected yet): the id may be another program's, so
        stop says it cannot tell and keeps the pid file. A second stop finds the page gone (the module docstring of
        daemon.py): stop names ps for the person to look, kill -9 for what it shows to be AgentCake, and the pid file
        to delete otherwise."""
        server = launched(self, IGNORES_SIGTERM)
        self.write_pid_file(server)
        for then, now in ((True, None), (None, False), (False, False), (False, True), (False, None), (None, None),
                          (None, True)):
            with self.subTest(then=then, now=now), self.answering_as(server), \
                    mock.patch.object(processes, "serves", side_effect=[then, now]):
                code, said = self.stop()
            self.assertEqual((code, said), (1, text("stop_exit_unknown", pid=server, seconds=WAIT_S,
                                                    log=paths.tilde(paths.log_file()),
                                                    pid_file=paths.tilde(paths.pid_file()))))
            name, pid_file = product()["name"], paths.tilde(paths.pid_file())
            look = said.find(f"ps -p {server} -o command= .")
            kill = said.find(f"If it shows {name}, run  kill -9 {server} .")
            self.assertGreater(look, -1, said)
            self.assertGreater(kill, look, said)
            self.assertTrue(said.endswith(f"If not, {name} has stopped: delete {pid_file}."), said)
            self.assertTrue(os.path.exists(paths.pid_file()))
        self.assertTrue(alive(server))


class Answers(Evidence):
    """What a health answer is taken for, on every system (Windows stood in where it says so)."""

    def test_a_version_too_long_for_a_number_is_no_release(self):
        """A release number's part past the length Python turns into a number (sys.get_int_max_str_digits) was a
        ValueError, also on Windows: it is no release, and the answer no older server's. Python's own limit is set
        here: with the limit off (PYTHONINTMAXSTRDIGITS=0) int() reads the part, and the test would check nothing."""
        self.addCleanup(sys.set_int_max_str_digits, sys.get_int_max_str_digits())
        sys.set_int_max_str_digits(sys.int_info.default_max_str_digits)
        too_long = "0." + "9" * (sys.get_int_max_str_digits() + 1)
        self.write_pid_file(os.getpid())  # a live process: this test's own
        with no_signal(), mock.patch.object(daemon, "running", return_value={"ok": True, "home": self.home,
                                                                              "version": too_long}):
            self.assertEqual(self.stop(), (1, self.unsure(os.getpid())))

    def test_an_answer_that_is_not_ok_is_no_servers_whatever_it_names(self):
        """/api/health always says ok: an answer that does not, with this folder and the pid file's id, is asked
        nothing and sent no signal."""
        self.write_pid_file(os.getpid())
        for answer in ({"home": self.home, "pid": os.getpid()}, {"ok": False, "home": self.home, "pid": os.getpid()},
                       {"ok": 1, "home": self.home, "pid": os.getpid()}):
            with self.subTest(answer=answer), no_signal(), mock.patch.object(daemon, "running", return_value=answer), \
                    mock.patch.object(daemon, "ask", side_effect=AssertionError("asked to stop")):
                self.assertEqual(self.stop(), (1, self.unsure(os.getpid())))

    def test_on_windows_a_folder_on_another_computer_is_never_looked_at(self):
        """A share's path (\\\\server\\share) is opened over the network with this user's credentials, and whatever
        answers on the port names the folder: only this folder's own names are looked at. Any other path, however
        written (mixed slashes, a device's \\\\?\\ or the system's own \\??\\ prefix), is no folder of this cake,
        unless it is this cake's own, written the same way, which needs no look either."""
        never = AssertionError("a folder looked at to compare it")
        for home, here in (("\\\\files.example\\share\\.cake", False), ("//files.example/share/.cake", False),
                           ("\\/files.example/share/.cake", False), ("/\\files.example\\share\\.cake", False),
                           ("\\\\?\\UNC\\files.example\\share\\.cake", False),
                           ("\\??\\UNC\\files.example\\share\\.cake", False), (self.home, True)):
            with self.subTest(home=home), mock.patch.object(paths, "windows", return_value=True), \
                    mock.patch.object(daemon, "running", return_value={"ok": True, "home": home, "pid": 4242}), \
                    mock.patch("os.path.samefile", side_effect=never):
                self.assertIs(daemon.running_here(), here)


class SandboxCheck(Evidence):
    def test_a_page_that_takes_the_connection_but_gives_no_health_gets_no_second_request(self):
        """Health came to nothing (a redirect, which stop takes as no answer, or no answer in time): whether a sandbox
        forbids the connection is told from a connection alone, and this one was allowed."""
        listener = socket.create_server((LOCAL_HOST, 0))  # takes connections, answers nothing
        self.addCleanup(listener.close)
        port = listener.getsockname()[1]
        sent = []

        def request(connection, method, url, *args, **kwargs):
            sent.append((method, url))
            raise ConnectionResetError(errno.ECONNRESET, os.strerror(errno.ECONNRESET))
        self.write_pid_file(os.getpid())  # a live process: this test's own
        with mock.patch.dict(os.environ, {"CAKE_PORT": str(port)}), no_signal(), \
                mock.patch.object(daemon, "running", return_value=None), \
                mock.patch.object(http.client.HTTPConnection, "request", request):
            code, said = self.stop()
        self.assertEqual(sent, [], "a request went out to tell a sandbox from nothing listening")
        self.assertEqual((code, said), (1, text("stop_unsure_running", pid=os.getpid(), port=port,
                                                pid_file=paths.tilde(paths.pid_file()))))
        self.assertTrue(os.path.exists(paths.pid_file()))


if __name__ == "__main__":
    unittest.main()
