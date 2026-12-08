"""`agentcake doctor` after the first answer for the page: agentcake/doctor_live.py's page_checks, and when it asks for
the page a second time (past_the_cache, earlier_token).

    python3 -I -m unittest discover -s tests -p test_doctor_live_retry.py -v      (from the AgentCake folder)

Only a first answer that opens (HTTP 200, as Page loading cake.js asks of the page) says anything of the site's server
half: an error page leaves the token and the lines that read it unchecked, even when the middleware signed it, and
doctor asks for the page no second time. So a redirect that urllib refuses to follow (to a file: address) is never
opened, neither where it led nor with doctor's query string added.

A token that fails, or a line that reads it, is checked once more past any page cache, and a token there whose lines
all check out shows that a cache sent an earlier request's token. A token this computer cannot read there (on a
computer that names a server, one the server's secret signed) shows nothing of the kind: the first answer's lines
stand. An AgentCake without a secret reads no token, there or anywhere: it asks for the page once. A second request
that a redirect took elsewhere says nothing of the page, but the same address written otherwise (the host in other
letter case, the scheme's default port written out) is not elsewhere.
"""
import os
import pathlib
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_doctor_live import OTHER_SECRET, PageChecks, proxy_dropping  # noqa: E402  (its website)
import cake_edge  # noqa: E402  (on the path test_doctor_live gives it)
from agentcake import config, doctor_lines, doctor_live, site_setup, wording  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from site_fixtures import page  # noqa: E402  (on the path test_doctor_live gives it)

TOKEN_LINES = ("doctor_live_token", "doctor_live_sec_fetch", "doctor_live_signature")  # the token's and those reading it
SEC_FETCH = ("sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest", "sec-fetch-user")


def answering(status, html):
    """A site's server that answers every request with status (such as "404 Not Found") and html."""
    def app(environ, start_response):
        start_response(status, [("Content-Type", "text/html; charset=utf-8")])
        return [html.encode("utf-8")]
    return app


def redirecting(location):
    """A site's server that sends every request on to location."""
    def app(environ, start_response):
        start_response("302 Found", [("Location", location), ("Content-Type", "text/html; charset=utf-8")])
        return [b""]
    return app


def by_request(first, second):
    """A site's server whose answer to doctor's second request (with doctor's query parameter) comes from second, and
    every other answer from first."""
    query = load("data/doctor.json")["page_cache"]["query"] + "="

    def app(environ, start_response):
        return (second if query in environ.get("QUERY_STRING", "") else first)(environ, start_response)
    return app


class Asked(PageChecks):
    def asked(self):
        """doctor_live.open_page, noting each address it is asked for in self.addresses."""
        self.addresses, opened = [], doctor_live.open_page

        def note(url, headers, timeout):
            self.addresses.append(url)
            return opened(url, headers, timeout)
        return mock.patch.object(doctor_live, "open_page", note)


class AFirstAnswerThatDoesNotOpen(Asked):
    def test_an_error_page_the_middleware_signed_checks_no_token(self):
        url = self.serve(cake_edge.CakeEdgeWSGI(answering("404 Not Found", self.page), secret=self.secret))
        with self.asked():
            checks = self.checks(url)
        self.assertIs(self.line(checks, "doctor_live_script")[0], False)
        for name in TOKEN_LINES:
            ok, info = self.line(checks, name)
            self.assertEqual(ok, doctor_lines.SKIP, f"{name}: {info}")
        self.assertEqual(self.addresses, [url], "the page is asked for once")

    def test_a_redirect_urllib_refuses_to_follow_is_never_opened(self):
        local = os.path.join(self.home, "local.html")
        with open(local, "w", encoding="utf-8") as f:
            f.write(self.page)
        url = self.serve(redirecting(pathlib.Path(local).as_uri()))
        for framework in ("flask", "unknown"):
            with self.subTest(framework), self.asked():
                checks = self.checks(url, framework=framework)
                self.assertIs(self.line(checks, "doctor_live_script")[0], False)
                self.assertEqual(self.addresses, [url], "the page is asked for once, and the file never")


class ASecondAnswerThisComputerCannotRead(Asked):
    def test_leaves_the_first_answers_lines(self):
        config.save_user(path_prefix="/cake")  # a computer that names a server on the same-site path
        self.page = page("Brew Bean", site_setup.snippet(config.load_cfg()))
        first = proxy_dropping(self.mounted(), *SEC_FETCH)  # a token this computer reads, without the Sec-Fetch values
        url = self.serve(by_request(first, self.mounted(secret=OTHER_SECRET)))
        with self.asked():
            checks = self.checks(url)
        self.assertEqual(len(self.addresses), 2, "the page is asked for past any cache too")
        self.assertEqual(self.line(checks, "doctor_live_token"),
                         (doctor_lines.WARN, wording.text("doctor_live_token_this_computer")))
        ok, info = self.line(checks, "doctor_live_sec_fetch")
        self.assertIs(ok, False, info)


class WithoutASecret(Asked):
    def test_a_page_with_a_token_is_asked_for_once(self):
        url = self.serve(self.mounted())
        os.remove(os.path.join(self.home, "srv_secret"))
        with self.asked():
            checks = self.checks(url)
        self.assertEqual(self.line(checks, "doctor_live_token"),
                         (False, wording.text("doctor_live_no_secret", launcher=doctor_live.paths.launcher())))
        self.assertEqual(self.addresses, [url], "no secret reads a token past a page cache either")


class WhereARedirectLed(unittest.TestCase):
    ASKED = "http://example.com/a?x=1"

    def test_the_same_address_written_otherwise_is_not_elsewhere(self):
        for asked, came in (("http://localhost:8080/a?x=1", "http://LOCALHOST:8080/a?x=1"),
                            ("https://example.com/a?x=1", "https://Example.COM:443/a?x=1"),
                            (self.ASKED, "HTTP://example.com:80/a?x=1"), (self.ASKED, self.ASKED + "#top")):
            with self.subTest(came):
                self.assertFalse(doctor_live.moved(doctor_live.Page(200, "", "", {}, came), asked))

    def test_another_address_is_elsewhere(self):
        for came in ("http://example.com/b?x=1", "http://example.com/a", "http://example.com/a?x=2",
                     "https://example.com/a?x=1", "http://example.com:8080/a?x=1", "http://other.example/a?x=1",
                     "http://example.com/A?x=1"):
            with self.subTest(came):
                self.assertTrue(doctor_live.moved(doctor_live.Page(200, "", "", {}, came), self.ASKED))


if __name__ == "__main__":
    unittest.main()
