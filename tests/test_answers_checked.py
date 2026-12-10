"""What a command takes an answer of the local page for (agentcake/local_answers.py, daemon.py): Codex's sixth review
of job W1.

    python3 -I -m unittest discover -s tests -p test_answers_checked.py -v      (from the AgentCake folder)

A folder written another way than this cake's own is looked at before it is taken for this one: on Windows a directory
can tell case apart (fsutil's per-directory case sensitivity), so C:\\data\\Cake and C:\\data\\cake may be two folders.
Only the stop route's own answer,
exactly {"pid": <id>} with 200, says the server took the request. An answer is read up to answer_max_bytes, and one
nested deeper than Python's parser goes is a bad answer, as one that is no JSON is: never a traceback, and never memory
without end from whatever listens on the port. A start whose server ended hands cake.pid only to an answer that is ok.

From Claude's review of job W1: on Windows a link on a drive of this computer may lead to another computer's share, and
a look through it reaches the share with this user's credentials, as a look at a share or at a drive letter mapped to
one does (C:x means the folder C: was last in). So only this folder's own names are looked at there, in another case or
with / for \\; any other path never is. An error answer's words come from whatever listens on the port: they are printed
as one line of printable text, at most said_max_chars long, never a terminal's escapes or megabytes. AgentCake frames
every answer with its Content-Length: a chunked one (http.client reads a chunk of size -1 to the end of the connection,
past answer_max_bytes) is a bad answer.
"""
import contextlib
import http.server
import io
import json
import ntpath
import os
import sys
import tempfile
import shutil
import threading
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cake_server import free_port  # noqa: E402
from agentcake import daemon, local_answers, paths, processes, start_command  # noqa: E402
from agentcake.config import LOCAL_HOST  # noqa: E402
from agentcake.wording import text  # noqa: E402

OURS = "C:\\Users\\me\\.cake"  # this cake's folder, as Windows names it
DEEP = 10 ** 6  # brackets deep: past what Python's JSON parser takes (RecursionError on 3.11 and on 3.14)
SMALL_CAP = 1000  # answer_max_bytes for a test: the bodies below are longer
CHUNKED = "chunked"  # an answer's framing: chunks, as no AgentCake sends


class Answering(http.server.BaseHTTPRequestHandler):
    """Answers every request with the server's status and body."""

    def answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        status, body, framed = self.server.answer
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        if framed == CHUNKED:
            self.send_header("Transfer-Encoding", "chunked")
            body = b"%x\r\n%s\r\n0\r\n\r\n" % (len(body), body)
        elif framed:  # else the body ends where the connection closes (HTTP/1.0, as this handler answers)
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = answer

    def log_message(self, *args):  # quiet
        pass


class Page(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-answers-")
        self.addCleanup(shutil.rmtree, self.home, True)
        server = http.server.ThreadingHTTPServer((LOCAL_HOST, 0), Answering)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.server = server
        self.base = f"http://{LOCAL_HOST}:{server.server_address[1]}"
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(server.server_address[1])})
        patch.start()
        self.addCleanup(patch.stop)

    def answers(self, status, body, framed=True):
        self.server.answer = (status, body, framed)

    def ask(self):
        return daemon.ask(self.base, "/api/stop", {"pid": 4242}, 5)


class Read(Page):
    def test_only_200_is_the_stop_routes_answer(self):
        """Another success (202, say) is no answer api/stop gives: an error answer, as a redirect is."""
        self.answers(202, b'{"pid": 4242}')
        with self.assertRaises(daemon.ErrorAnswer) as raised:
            self.ask()
        self.assertEqual(raised.exception.status, 202)

    def test_an_answer_nested_past_the_parser_is_a_bad_answer(self):
        """RecursionError went through ask() and said() as a traceback."""
        nested = b"[" * DEEP + b"]" * DEEP
        self.answers(200, nested)
        with self.assertRaises(OSError):  # as an answer cut short: it may or may not have been taken
            self.ask()
        self.answers(409, nested)
        with self.assertRaises(daemon.ErrorAnswer) as raised:
            self.ask()
        self.assertEqual((raised.exception.status, str(raised.exception)), (409, "HTTP 409"))

    def test_an_answer_longer_than_answer_max_bytes_is_a_bad_answer(self):
        """Whatever listens on the port could send a body without end: it is read up to answer_max_bytes."""
        long = json.dumps({"error": "x" * SMALL_CAP, "pid": 4242}).encode()
        with mock.patch.object(local_answers, "ANSWER_MAX_BYTES", SMALL_CAP, create=True):
            self.answers(200, long)
            with self.assertRaises(OSError):
                self.ask()
            self.assertIsNone(daemon.running())
            self.answers(409, long)
            with self.assertRaises(daemon.ErrorAnswer) as raised:
                self.ask()
            self.assertEqual(str(raised.exception), "HTTP 409")
        self.answers(200, long)  # with the real cap the same body is an answer
        self.assertEqual(self.ask()["pid"], 4242)

    def test_an_answer_without_a_length_is_read_up_to_answer_max_bytes(self):
        """A body that ends where the connection closes has no Content-Length to check first."""
        long = json.dumps({"error": "x" * SMALL_CAP, "pid": 4242}).encode()
        self.answers(200, long, framed=False)
        with mock.patch.object(local_answers, "ANSWER_MAX_BYTES", SMALL_CAP), self.assertRaises(OSError):
            self.ask()
        self.assertEqual(self.ask()["pid"], 4242)

    def test_a_body_without_a_length_past_answer_max_bytes_is_a_bad_answer_though_json_ends_it_sooner(self):
        """An answer padded past the cap with white space, which JSON allows: what was read is JSON all the same."""
        self.answers(200, b'{"pid": 4242}' + b" " * SMALL_CAP, framed=False)
        with mock.patch.object(local_answers, "ANSWER_MAX_BYTES", SMALL_CAP), self.assertRaises(OSError):
            self.ask()

    def test_a_length_past_answer_max_bytes_is_never_read(self):
        """A Content-Length past the cap is a bad answer before its body is read into memory."""
        past = mock.Mock(length=local_answers.ANSWER_MAX_BYTES + 1, **{"read.side_effect": AssertionError("read")})
        with self.assertRaises(ValueError):
            local_answers.read(past)

    def test_a_chunked_answer_is_a_bad_answer(self):
        self.answers(200, b'{"pid": 4242}', framed=CHUNKED)
        with self.assertRaises(OSError):  # as an answer cut short: it may or may not have been taken
            self.ask()
        self.answers(409, b'{"error": "refused"}', framed=CHUNKED)
        with self.assertRaises(daemon.ErrorAnswer) as raised:
            self.ask()
        self.assertEqual(str(raised.exception), "HTTP 409")


class Said(Page):
    def refused(self, words):
        """What ask() makes of a 409 whose error has these words."""
        self.answers(409, json.dumps({"error": words}).encode())
        with self.assertRaises(daemon.ErrorAnswer) as raised:
            self.ask()
        return str(raised.exception)

    def test_an_errors_words_are_one_line_of_printable_text_within_said_max_chars(self):
        """A terminal's escapes, line ends, a lone surrogate (which no output encodes) and megabytes were printed."""
        said = self.refused("\x1b[2Jcleared\r\nnext line\u202eturned\ud800" + " more" * 10 ** 5)
        self.assertTrue(said.isprintable(), ascii(said[:80]))
        self.assertLessEqual(len(said), local_answers.SAID_MAX_CHARS)
        self.assertTrue(said.startswith("[2Jcleared next line turned more more"), ascii(said[:80]))

    def test_words_with_nothing_printable_are_none(self):
        self.assertEqual(self.refused("\x1b\x07\r\n"), "HTTP 409")
        body = io.BytesIO(json.dumps({"error": "\x1b\x07\r\n"}).encode())
        self.assertIsNone(local_answers.said(urllib.error.HTTPError(self.base, 409, "Conflict", {}, body)))


class Names(unittest.TestCase):
    def test_only_a_whole_number_names_a_process(self):
        """In Python true equals 1 and 4242.0 equals 4242: neither is the id api/stop answers with."""
        for answer, pid in (({"pid": 4242.0}, 4242), ({"pid": True}, 1), ({"pid": "4242"}, 4242)):
            with self.subTest(answer=answer):
                self.assertIs(local_answers.acknowledges(answer, pid), False)
        self.assertIs(local_answers.acknowledges({"pid": 4242}, 4242), True)


class Folders(unittest.TestCase):
    """On Windows, stood in: paths.windows(), Windows' os.path.normcase and this cake's folder."""

    def setUp(self):
        for stand_in in (mock.patch.object(paths, "windows", return_value=True),
                         mock.patch("os.path.normcase", ntpath.normcase),
                         mock.patch.object(paths, "home", return_value=OURS)):
            stand_in.start()
            self.addCleanup(stand_in.stop)

    def here(self, home):
        return local_answers.here({"ok": True, "home": home, "pid": 4242})

    def test_this_folder_written_the_same_way_needs_no_look(self):
        with mock.patch("os.path.samefile", side_effect=AssertionError("looked at")):
            self.assertTrue(self.here(OURS))

    def test_a_folder_written_another_way_is_looked_at(self):
        """It was taken for this one unlooked when only its case differed: in a directory that tells case apart
        (fsutil file setCaseSensitiveInfo) that is another folder, and a delete would go to that folder's cake."""
        for other in ("c:\\users\\me\\.cake", "C:/Users/me/.cake", "C:\\Users\\me\\.cake\\"):
            for same in (True, False):
                with self.subTest(home=other, same=same), \
                        mock.patch("os.path.samefile", return_value=same) as looked:
                    self.assertIs(self.here(other), same)
                looked.assert_called_once_with(other, OURS)

    def test_only_this_folders_own_names_are_looked_at(self):
        """Any other path may lead through a link to another computer's share."""
        for home in ("C:\\Users\\Public\\link", "C:\\Users\\Public\\link\\me\\.cake", "C:\\Users\\me",
                     "C:\\Users\\me\\.cake\\..\\..\\Public\\link", "C:\\Users\\me\\.\\.cake", "C:\\Users\\me\\.cake\\x",
                     "\\\\host\\share\\.cake", "\\\\?\\C:\\Users\\me\\.cake", "D:\\Users\\me\\.cake",
                     "C:Users\\me\\.cake", "C:", "Z:\\cake", "z:\\Users\\me\\.cake"):
            with self.subTest(home=home), mock.patch("os.path.samefile", side_effect=AssertionError("looked at")):
                self.assertFalse(self.here(home))


class HandOver(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="agentcake-hand-over-")
        self.addCleanup(shutil.rmtree, self.home, True)
        patch = mock.patch.dict(os.environ, {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())})
        patch.start()
        self.addCleanup(patch.stop)
        with open(paths.config_file(), "w", encoding="utf-8") as f:
            json.dump({"start_wait_s": 0.2, "start_poll_s": 0.05}, f)

    def test_a_start_whose_server_ended_hands_the_pid_file_only_to_a_cake_that_is_ok(self):
        """An answer of this folder with another id after this start's server ended was taken for another start's
        server whether or not it was ok: /api/health always says ok."""
        ended = mock.Mock(pid=4242, **{"poll.return_value": 1})
        for health in ({"ok": False, "home": self.home, "pid": 555}, {"home": self.home, "pid": 555}):
            answers, out = iter([None]), io.StringIO()
            with self.subTest(health=health), mock.patch.object(processes, "start_detached",
                                                                return_value=(ended, False)), \
                    mock.patch.object(daemon, "running", side_effect=lambda *_: next(answers, health)), \
                    contextlib.redirect_stdout(out):
                code = start_command.start()
            self.assertEqual((code, out.getvalue().strip()), (1, text("did_not_start", log=paths.log_file())))
            self.assertEqual(processes.read_pid(paths.pid_file()), 4242)


if __name__ == "__main__":
    unittest.main()
