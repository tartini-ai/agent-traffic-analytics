"""`agentcake doctor`'s token line on each route: agentcake/doctor_live.py's token_check.

    python3 -I -m unittest discover -s tests -p test_doctor_live_route.py -v      (from the AgentCake folder)

The site's server signs its tokens with the secret of the AgentCake that gets the visits, which checks them. On a
computer that names a server (the subdomain route, the same-site path: site_setup.names_a_server) that is the server,
whose secret this computer does not have: a token that this computer's secret does not read, or no secret here at
all, is left to the server (SKIP, saying how to check it there); a token that it does read was signed with this
computer's secret, which the server takes only if its own is the same (WARN, the lines after it checked as usual),
whatever this computer's clock says of its age, as the server's clock is the one that counts. A page cache in front of
the site is still named when the token past it is left to the server. On the server itself and on this computer alone
the line stays as it was (test_doctor_live.py).
"""
import os
import sys
import time
import unittest
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_doctor_live import CACHE_HEADER, HOUR_MS, OTHER_SECRET, PageChecks, page_cache  # noqa: E402  (its website)
import cake_edge  # noqa: E402  (on the path test_doctor_live gives it)
from agentcake import config, doctor_lines, doctor_live, site_setup, wording  # noqa: E402
from agentcake.units import MS_PER_S  # noqa: E402
from site_fixtures import page  # noqa: E402

SUBDOMAIN = "https://cake.brewbean.example"
# A computer that names a server, by route (never public_listen: that is the server's); the server itself.
NAMES_A_SERVER = {"same-site path": {"path_prefix": "/cake"},
                  "subdomain": {"path_prefix": "/cake", "public_url": SUBDOMAIN}}
SERVERS = {"server, same-site path": {"public_listen": "0.0.0.0:8080", "path_prefix": "/cake"},
           "server, subdomain": {"public_listen": "127.0.0.1:8080", "path_prefix": "/cake", "public_url": SUBDOMAIN}}
ROUTE_SETTINGS = ("public_url", "public_listen", "path_prefix")  # empty unless the route sets them
IN_TOKEN = ("doctor_live_sec_fetch", "doctor_live_signature")  # the lines that read the token


def with_server_timing(html, value):
    """A site's server that sends the page with this Server-Timing value."""
    def app(environ, start_response):
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8"), ("Server-Timing", value)])
        return [html.encode("utf-8")]
    return app


class Routes(PageChecks):
    def each(self, routes):
        """Each route's name, with its settings saved and the page loading cake.js from where the route says."""
        for route, values in routes.items():
            config.save_user(**dict(dict.fromkeys(ROUTE_SETTINGS, ""), **values))
            self.page = page("Brew Bean", site_setup.snippet(config.load_cfg()))
            yield route

    def token_line(self, checks):
        return self.line(checks, "doctor_live_token")

    def assertLine(self, checks, verdict, entry):
        """The token line has this verdict (its text said when it has not) and the words of this entry."""
        ok, info = self.token_line(checks)
        self.assertEqual(ok, verdict, info)
        self.assertEqual(info, wording.text(entry))


class ComputerThatNamesAServer(Routes):
    def test_a_token_the_servers_secret_signed_is_left_to_the_server(self):
        for route in self.each(NAMES_A_SERVER):
            with self.subTest(route):
                checks = self.checks(self.serve(self.mounted(secret=OTHER_SECRET)))
                self.assertLine(checks, doctor_lines.SKIP, "doctor_live_token_server")
                for name in IN_TOKEN:
                    self.assertEqual(self.line(checks, name)[0], doctor_lines.SKIP)

    def test_with_no_secret_on_this_computer_too(self):
        """Step 3 of setup --print --site runs no secret command on such a computer (site_setup.half_step). The site
        signs with the secret this computer had, so a secret still read here would make the line a WARN."""
        os.remove(os.path.join(self.home, "srv_secret"))
        for route in self.each(NAMES_A_SERVER):
            with self.subTest(route):
                checks = self.checks(self.serve(self.mounted(secret=self.secret)))
                self.assertLine(checks, doctor_lines.SKIP, "doctor_live_token_server")

    def test_a_token_this_computers_secret_signed_warns_and_the_lines_after_it_are_checked(self):
        for route in self.each(NAMES_A_SERVER):
            with self.subTest(route):
                checks = self.checks(self.serve(self.mounted()))
                self.assertLine(checks, doctor_lines.WARN, "doctor_live_token_this_computer")
                for name in IN_TOKEN:
                    self.assertIs(self.line(checks, name)[0], True)

    def test_a_token_this_computers_secret_signed_with_a_clock_an_hour_off_warns_all_the_same(self):
        an_hour_ago = time.time_ns() // (MS_PER_S * MS_PER_S) - HOUR_MS
        for route in self.each(NAMES_A_SERVER):
            with self.subTest(route):
                checks = self.checks(self.serve(self.mounted(now=lambda: an_hour_ago)))
                self.assertLine(checks, doctor_lines.WARN, "doctor_live_token_this_computer")
                for name in IN_TOKEN:
                    self.assertIs(self.line(checks, name)[0], True)

    def cached(self, app):
        """The site behind a page cache that a visitor's view has filled: (its URL, the requests the site got)."""
        asked = []
        url = self.serve(page_cache(app, asked))
        with urllib.request.urlopen(url) as first_view:
            first_view.read()
        asked.clear()
        return url, asked

    def test_past_a_page_cache_the_cache_is_named_and_the_token_left_to_the_server(self):
        for route in self.each(NAMES_A_SERVER):
            with self.subTest(route):
                url, asked = self.cached(self.mounted(secret=OTHER_SECRET))
                checks = self.checks(url, framework="wordpress")
                ok, info = self.token_line(checks)
                self.assertEqual(ok, doctor_lines.WARN, info)
                self.assertIn(": ".join(CACHE_HEADER), info)
                self.assertIn("doctor --url", info)
                self.assertEqual(len(asked), 2, "the page as it is, then once more past the cache")

    def test_past_a_page_cache_a_token_this_computers_secret_reads_names_the_cache_too(self):
        """The server checks the token with its own secret all the same (its doctor names a wrong one), so the line
        names the cache and its setting: a WARN about this computer's secret alone would hide the cache where both
        secrets are the same. This computer reads the token, so the lines after it are checked."""
        for route in self.each(NAMES_A_SERVER):
            with self.subTest(route):
                url, _ = self.cached(self.mounted())
                checks = self.checks(url, framework="wordpress")
                ok, info = self.token_line(checks)
                self.assertEqual(ok, doctor_lines.WARN, info)
                self.assertIn(": ".join(CACHE_HEADER), info)
                self.assertIn("Page caching (Settings > AgentCake)", info)
                self.assertIn("doctor --url", info)
                for name in IN_TOKEN:
                    self.assertIs(self.line(checks, name)[0], True)


class ACakeEntryWithoutAToken(Routes):
    """The token is the one cake.js sends: the browser reads Server-Timing's entries and their parameters apart at the
    commas and semicolons outside quoted strings, and cake.js keeps the description of the last cake entry that has
    one. Cake entries without one (an empty desc, or none) are a token emptied on its way, as the middleware always
    sends one with a token: a FAIL in its own words on every route, behind a page cache too, as no secret reads it,
    never no token at all. Only no cake entry is a site without the middleware, which is optional where doctor knows
    no framework (doctor --url on a server)."""

    BROKEN = ('cake;desc=""', "cake", 'cake;dur=0;desc=""', 'cake;desc')

    def test_every_route_fails_it_in_its_own_words(self):
        for value in self.BROKEN:
            for route in self.each(dict(SERVERS, **NAMES_A_SERVER, **{"this computer alone": {}})):
                with self.subTest(value=value, route=route):
                    checks = self.checks(self.serve(with_server_timing(self.page, value)), framework="unknown")
                    self.assertLine(checks, False, "doctor_live_token_empty")

    def test_behind_a_page_cache_too(self):
        """A page cache whose copy has the cake entry without a token, where the site past the cache sends a valid
        one: still the entry's own FAIL, never the WARN that a cache sent an earlier request's token, which an entry
        emptied on its way is not (doctor_live.earlier_token)."""
        for route in self.each(dict(SERVERS, **NAMES_A_SERVER, **{"this computer alone": {}})):
            with self.subTest(route):
                site, html = self.mounted(), self.page.encode("utf-8")

                def cache(environ, start_response, site=site, html=html):
                    if environ.get("QUERY_STRING"):  # doctor's second request: past the cache, as page_cache does
                        return site(environ, start_response)
                    start_response("200 OK", [("Content-Type", "text/html; charset=utf-8"), ("Server-Timing", "cake"),
                                              CACHE_HEADER])
                    return [html]
                checks = self.checks(self.serve(cache), framework="unknown")
                self.assertLine(checks, False, "doctor_live_token_empty")

    def test_the_entry_is_read_apart_from_no_entry(self):
        for value, token in [*((value, "") for value in self.BROKEN), ('db;dur=3, cake;desc="c1.a.b"', "c1.a.b"),
                             ('db;desc="c1.a.b"', None), ("", None)]:
            with self.subTest(value):
                self.assertEqual(doctor_live.cake_token(value), token)

    def test_the_token_is_the_one_the_browser_gives_cake_js(self):
        for value, token in (('db;desc="tea, cake, coffee", cake;desc="c1.a.b"', "c1.a.b"),
                             ('cake;dur=1, cake;desc="c1.a.b"', "c1.a.b"), ('cake;desc="c1.a.b", cake', "c1.a.b"),
                             ('cake;desc="c1.old", cake;desc="c1.new"', "c1.new"), ("cake;desc=c1.a.b", "c1.a.b"),
                             ('cake ; DESC = "c1.a.b"', "c1.a.b"), ('cake;desc="c1.a.b";desc="c1.other"', "c1.a.b"),
                             (r'cake;desc="c1.a\"b"', 'c1.a"b'), ('db;desc="x;cake;desc=c1.a.b"', None)):
            with self.subTest(value):
                self.assertEqual(doctor_live.cake_token(value), token)

    def test_a_quoted_comma_in_the_sites_own_entry_leaves_the_token_whole(self):
        """The middleware keeps the site's own entries and puts its own last: a comma inside one of theirs is no new
        entry."""
        app = with_server_timing(self.page, 'db;desc="tea, cake, coffee"')
        checks = self.checks(self.serve(cake_edge.CakeEdgeWSGI(app, secret=self.secret)))
        self.assertIs(self.token_line(checks)[0], True, self.token_line(checks)[1])


class TheServerItselfAndThisComputerAlone(Routes):
    def test_a_token_another_secret_signed_still_fails_and_says_whose_it_needs(self):
        for route in self.each(dict(SERVERS, **{"this computer alone": {}})):
            with self.subTest(route):
                ok, info = self.token_line(self.checks(self.serve(self.mounted(secret=OTHER_SECRET))))
                self.assertIs(ok, False)
                self.assertIn(wording.text("doctor_live_token_bad", launcher=doctor_live.paths.launcher()), info)

    def test_a_token_its_own_secret_signed_passes(self):
        for route in self.each(dict(SERVERS, **{"this computer alone": {}})):
            with self.subTest(route):
                self.assertIs(self.token_line(self.checks(self.serve(self.mounted())))[0], True)


if __name__ == "__main__":
    unittest.main()
