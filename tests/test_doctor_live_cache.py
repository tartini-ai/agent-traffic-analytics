"""`agentcake doctor`'s token line past a page cache: agentcake/doctor_live.py's past_the_cache, the cases that
test_doctor_live.py's PageCache (a full file) does not hold.

    python3 -I -m unittest discover -s tests -p test_doctor_live_cache.py -v      (from the AgentCake folder)

A page that came without a token is asked for once more at an address no page cache has stored (a random query
string). Only a page that opens there (HTTP 200, as Page loading cake.js asks of the page itself) says anything of
the page: an error page, even one the middleware signed, is a WARN that the server middleware was not checked, with
its status, and the lines that read the token are not checked. Where doctor knows no site folder or framework (doctor
--url on a server), the site may have the middleware all the same: the page is asked for there too, and a token there
names the cache and the middleware's no-store option in general.

A page that is redirected (a canonical redirect, such as WordPress's to an address with a trailing slash, which drops
the query string) is asked for once more where the redirect led, with the query string added there: else the canonical
redirect would take the second request back to the cached page. A second request that is itself redirected (to a
sign-in page, for one) says nothing of the page, even when the middleware signed where it led: a WARN that names where
it led, and the lines that read the token are not checked.

A cache that keeps the site's headers with the page (a CDN's full-page cache, Varnish) sends the token of the request
that filled it: an hour old, or with a visitor's Sec-Fetch values and no signature headers. When the token or a line
that reads it fails, the page is asked for once more past the cache too: where that token checks out, the line is a
WARN that the cache served an earlier request's token, and the lines that read the token are the uncached copy's. A
token that fails there too fails as before. So does the token of an earlier run of doctor: each run sends a
Signature-Agent of its own, which the token holds.
"""
import errno
import os
import shutil
import sys
import tempfile
import time
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_doctor_live import CACHE_HEADER, HOUR_MS, OTHER_SECRET, PageChecks, html_app, page_cache  # noqa: E402
import cake_edge  # noqa: E402  (on the path test_doctor_live gives it)
from agentcake import config, doctor, doctor_lines, doctor_live, paths, site_setup, wording  # noqa: E402
from agentcake.datafiles import load  # noqa: E402
from agentcake.units import MS_PER_S  # noqa: E402
from site_fixtures import page  # noqa: E402  (on the path test_doctor_live gives it)

IN_TOKEN = ("doctor_live_sec_fetch", "doctor_live_signature")  # the lines that read the token
NOT_FOUND = 404


def not_found_with_a_query(html):
    """A site's server that answers the page, and Not Found to its address with a query string added."""
    def app(environ, start_response):
        if environ.get("QUERY_STRING"):
            start_response(f"{NOT_FOUND} Not Found", [("Content-Type", "text/html; charset=utf-8")])
            return [b"<!doctype html><title>Not found</title>"]
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        return [html.encode("utf-8")]
    return app


def cache_named():
    """How the token line names the test's page cache (doctor_live_cache_seen)."""
    return wording.text("doctor_live_cache_seen", header=CACHE_HEADER[0], value=CACHE_HEADER[1])


class Cached(PageChecks):
    def cached(self, app):
        """The site behind a page cache that a visitor's view has filled: (its URL, the requests the cache got)."""
        asked = []
        url = self.serve(page_cache(app, asked))
        with urllib.request.urlopen(url) as first_view:
            first_view.read()
        asked.clear()
        return url, asked


class AnErrorPagePastTheCache(Cached):
    def test_is_no_answer_for_the_page_even_with_the_middlewares_token(self):
        app = cake_edge.CakeEdgeWSGI(not_found_with_a_query(self.page), secret=self.secret)
        url, asked = self.cached(app)
        checks = self.checks(url, framework="wordpress")
        ok, info = self.line(checks, "doctor_live_token")
        self.assertEqual(ok, doctor_lines.WARN, info)
        self.assertIn(f"HTTP {NOT_FOUND}", info)
        self.assertEqual(info, wording.text("doctor_live_token_cache_status", seen=cache_named(), status=NOT_FOUND))
        for name in IN_TOKEN:
            self.assertEqual(self.line(checks, name)[0], doctor_lines.SKIP, name)
        self.assertEqual(len(asked), 2, "the page as it is, then once more past the cache")


class ARetryThatDoesNotOpen(Cached):
    """The page asked for once more does not open (here the connection is reset): the server middleware was not
    checked, a WARN that says why, for a framework with the middleware and for one doctor does not know alike, never the
    line of a middleware that is missing or optional."""

    def test_is_a_warn_with_the_error(self):
        opened, query = doctor_live.open_page, load("data/doctor.json")["page_cache"]["query"] + "="

        def reset_past_the_cache(url, headers, timeout):
            if query in url:
                raise doctor_live.PageNotOpened(ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"), url)
            return opened(url, headers, timeout)

        for framework in ("wordpress", "unknown"):
            with self.subTest(framework), mock.patch.object(doctor_live, "open_page", reset_past_the_cache):
                url, _ = self.cached(self.mounted())
                checks = self.checks(url, framework=framework)
                ok, info = self.line(checks, "doctor_live_token")
                self.assertEqual(ok, doctor_lines.WARN, info)
                self.assertIn("Connection reset by peer", info)
                self.assertIn(": ".join(CACHE_HEADER), info)
                for name in IN_TOKEN:
                    self.assertEqual(self.line(checks, name)[0], doctor_lines.SKIP, name)


def canonical(app, path):
    """A site's server that sends path, with a query string or without, on to path + "/" without it, the way a canonical
    redirect does, and every other request to app."""
    def site(environ, start_response):
        if environ.get("PATH_INFO") == path:
            start_response("301 Moved Permanently", [("Location", path + "/"), ("Content-Type", "text/html")])
            return [b""]
        return app(environ, start_response)
    return site


def to_sign_in(app):
    """A site's server that sends a request with a query string on to /login, and every other request to app."""
    def site(environ, start_response):
        if environ.get("QUERY_STRING"):
            start_response("302 Found", [("Location", "/login"), ("Content-Type", "text/html")])
            return [b""]
        return app(environ, start_response)
    return site


class ARedirect(Cached):
    def test_the_page_is_asked_for_once_more_where_the_redirect_led(self):
        asked = []
        url = self.serve(page_cache(cake_edge.CakeEdgeWSGI(canonical(html_app(self.page), "/items"),
                                                           secret=self.secret), asked))
        with urllib.request.urlopen(url + "items/") as first_view:  # a visitor's view fills the cache
            first_view.read()
        asked.clear()
        checks = self.checks(url + "items", framework="wordpress")
        ok, info = self.line(checks, "doctor_live_token")
        self.assertEqual(ok, doctor_lines.WARN, info)
        self.assertIn(": ".join(CACHE_HEADER), info)
        for name in IN_TOKEN:
            self.assertIs(self.line(checks, name)[0], True, name)
        query = load("data/doctor.json")["page_cache"]["query"] + "="
        self.assertEqual([path for path, sent in asked if sent.startswith(query)], ["/items/"], asked)

    def test_a_second_request_that_is_redirected_says_nothing_of_the_page(self):
        url, _ = self.cached(cake_edge.CakeEdgeWSGI(to_sign_in(html_app(self.page)), secret=self.secret))
        checks = self.checks(url, framework="wordpress")
        ok, info = self.line(checks, "doctor_live_token")
        self.assertIn(url + "login", info)
        self.assertEqual(ok, doctor_lines.WARN, info)
        for name in IN_TOKEN:
            self.assertEqual(self.line(checks, name)[0], doctor_lines.SKIP, name)
        self.assertEqual(info, wording.text("doctor_live_token_cache_moved", seen=cache_named(), address=url + "login"))


def header_cache(app, asked):
    """A page cache that keeps the site's headers with the page: the first view of a page goes through to the site,
    and every later view gets the stored page with the site's headers of that first view, its Server-Timing among
    them, and the cache's own header. A URL with a query string goes through to the site and is not stored. Every
    request's path and query is noted in asked."""
    stored = {}

    def cache(environ, start_response):
        path, query = environ.get("PATH_INFO") or "/", environ.get("QUERY_STRING", "")
        asked.append((path, query))
        if query:
            return app(environ, start_response)
        if path not in stored:
            answer = {}
            body = b"".join(app(environ, lambda status, headers, exc_info=None: answer.update(status=status,
                                                                                               headers=headers)))
            stored[path] = (answer["status"], answer["headers"], body)
        status, headers, body = stored[path]
        start_response(status, [*headers, CACHE_HEADER])
        return [body]
    return cache


class ACacheThatKeepsServerTiming(Cached):
    def filled(self, app):
        """The site behind such a cache that a visitor's view has filled, the view of a browser that followed a link
        from another site (no signature headers, a Sec-Fetch-Site of its own): (its URL, the requests the cache got
        since)."""
        asked = []
        url = self.serve(header_cache(app, asked))
        browser = {name: value for name, value in load("data/doctor.json")["page_request"].items()
                   if not name.startswith("signature")}
        browser["sec-fetch-site"] = "cross-site"
        with urllib.request.urlopen(urllib.request.Request(url, headers=browser)) as first_view:
            first_view.read()
        asked.clear()
        return url, asked

    def assertEarlier(self, checks, entry):
        ok, info = self.line(checks, "doctor_live_token")
        self.assertEqual(ok, doctor_lines.WARN, info)
        self.assertIn(": ".join(CACHE_HEADER), info)
        for name in IN_TOKEN:
            self.assertIs(self.line(checks, name)[0], True, name)
        option = load("data/doctor.json")["page_cache"]["no_store"]["wordpress"]
        self.assertEqual(info, wording.text(entry, seen=cache_named(), option=option))

    def test_an_earlier_doctor_runs_token_it_kept_warns_too(self):
        asked = []
        url = self.serve(header_cache(self.mounted(), asked))
        self.checks(url, framework="wordpress")  # the earlier run, whose view fills the cache
        asked.clear()
        self.assertEarlier(self.checks(url, framework="wordpress"), "doctor_live_token_earlier")
        self.assertEqual(len(asked), 2, "the page as it is, then once more past the cache")

    def test_each_run_sends_a_signature_agent_of_its_own_that_the_middleware_keeps_whole(self):
        edge = load("data/edge.json")
        one, two = (doctor_live.request_headers()[edge["headers"]["signature_agent"]] for _ in range(2))
        self.assertNotEqual(one, two)
        self.assertLessEqual(len(one), edge["cut"]["signature_agent"])

    def test_a_visitors_token_it_kept_warns_and_the_lines_come_from_an_uncached_copy(self):
        url, asked = self.filled(self.mounted())
        self.assertEarlier(self.checks(url, framework="wordpress"), "doctor_live_token_earlier")
        self.assertEqual(len(asked), 2, "the page as it is, then once more past the cache")

    def test_an_hour_old_token_it_kept_is_no_clock_problem(self):
        visited = [time.time_ns() // (MS_PER_S * MS_PER_S) - HOUR_MS]  # the visitor's view, an hour ago
        url, _ = self.filled(self.mounted(now=lambda: visited.pop() if visited else now_ms()))
        self.assertEarlier(self.checks(url, framework="wordpress"), "doctor_live_token_earlier")

    def test_on_a_computer_that_names_a_server_the_server_checks_the_token(self):
        config.save_user(path_prefix="/cake")
        self.page = page("Brew Bean", site_setup.snippet(config.load_cfg()))
        url, _ = self.filled(self.mounted())
        self.assertEarlier(self.checks(url, framework="wordpress"), "doctor_live_token_earlier_server")

    def test_a_token_that_fails_past_the_cache_too_fails_as_before(self):
        url, asked = self.filled(self.mounted(secret=OTHER_SECRET))
        ok, info = self.line(self.checks(url, framework="wordpress"), "doctor_live_token")
        self.assertIs(ok, False, info)
        self.assertIn(wording.text("doctor_live_token_bad", launcher=paths.launcher()), info)
        self.assertEqual(len(asked), 2, asked)


def now_ms():
    return time.time_ns() // (MS_PER_S * MS_PER_S)


class NoFrameworkKnown(Cached):
    """doctor --url where it knows no site folder and no framework setting, as on a server: doctor.site_checks. Each
    test's page loads cake.js from where the route's visitors' browsers reach AgentCake, so Page loading cake.js
    passes."""

    def on_route(self, **settings):
        """These settings, and the site's page with the cake.js line that setup gives on that route."""
        config.save_user(**settings)
        self.page = page("Brew Bean", site_setup.snippet(config.load_cfg()))

    def site_lines(self, url):
        lines = {name: (ok, info) for name, ok, info in doctor.site_checks(config.load_cfg(), None, url)}
        self.assertIs(self.line(lines, "doctor_live_script")[0], True, self.line(lines, "doctor_live_script")[1])
        return lines

    def assertCachedLine(self, line, entry):
        """line is the WARN that a page cache served the page, naming the cache and the no-store option in general."""
        self.assertEqual(line[0], doctor_lines.WARN, line[1])
        option = wording.text("doctor_live_no_store_any")
        self.assertEqual(line[1], wording.text(entry, seen=cache_named(), option=option))

    def test_on_the_server_a_token_past_the_cache_warns_that_a_cache_served_the_page(self):
        self.on_route(public_listen="0.0.0.0:8080", path_prefix="/cake", public_url="")
        url, asked = self.cached(self.mounted())
        lines = self.site_lines(url)
        self.assertCachedLine(self.line(lines, "doctor_live_token"), "doctor_live_token_cached")
        for name in IN_TOKEN:
            self.assertIs(self.line(lines, name)[0], True, name)
        self.assertEqual(len(asked), 2, asked)

    def test_on_a_computer_naming_a_server_the_token_there_is_the_servers_to_check(self):
        self.on_route(public_url="https://cake.brewbean.example", path_prefix="/cake")
        url, _ = self.cached(self.mounted(secret=OTHER_SECRET))
        lines = self.site_lines(url)
        self.assertCachedLine(self.line(lines, "doctor_live_token"), "doctor_live_token_cached_server")
        for name in IN_TOKEN:
            self.assertEqual(self.line(lines, name)[0], doctor_lines.SKIP, name)

    def test_no_token_past_the_cache_either_is_a_skip_that_says_doctor_cannot_tell(self):
        """Not the SKIP of a site without the middleware: doctor does not know that here, and says how to tell it."""
        url, asked = self.cached(html_app(self.page))
        ok, info = self.line(self.site_lines(url), "doctor_live_token")
        self.assertEqual(ok, doctor_lines.SKIP, info)
        self.assertNotEqual(info, wording.text("doctor_live_token_optional"))
        self.assertEqual(info, wording.text("doctor_live_token_unknown", launcher=paths.launcher()))
        self.assertEqual(len(asked), 2, asked)

    def test_with_the_framework_saved_no_token_anywhere_is_the_fail_of_a_missing_middleware(self):
        """Where step 4 has the framework saved on the server, a WordPress site that lost its secret fails there."""
        self.on_route(public_listen="0.0.0.0:8080", path_prefix="/cake", public_url="", framework="wordpress")
        url, _ = self.cached(html_app(self.page))
        ok, info = self.line(self.site_lines(url), "doctor_live_token")
        self.assertIs(ok, False, info)

    def test_with_a_site_folder_whose_framework_doctor_cannot_tell_the_saved_one_counts(self):
        """So that saving the framework, as the SKIP above says, changes the line where site_dir is a folder doctor
        knows no framework of."""
        folder = tempfile.mkdtemp(prefix="cake-test-site-")
        self.addCleanup(shutil.rmtree, folder, True)
        with open(os.path.join(folder, "README.md"), "w", encoding="utf-8") as f:
            f.write("A website.\n")
        self.on_route(framework="wordpress")
        url, _ = self.cached(html_app(self.page))
        lines = {name: (ok, info) for name, ok, info in doctor.site_checks(config.load_cfg(), folder, url)}
        ok, info = self.line(lines, "doctor_live_token")
        self.assertIs(ok, False, info)


if __name__ == "__main__":
    unittest.main()
