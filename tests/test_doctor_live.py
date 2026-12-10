"""`agentcake doctor` opening a page of the user's website: agentcake/doctor_live.py.

    python3 -I -m unittest discover -s tests -p test_doctor_live.py -v      (from the AgentCake folder)

The website here is a WSGI app on a free port of 127.0.0.1, run by wsgiref, behind AgentCake's own Python middleware
(edge/python/cake_edge.py, the file a Flask or Django site copies) holding this scratch CAKE_HOME's secret. doctor asks
for the page the way a browser opens it and reads what came back: the page loads cake.js with this site key; the
response carries a token this AgentCake's secret signed, in its time window; the token holds the Sec-Fetch values and
the signature headers doctor sent. A middleware that is not mounted, a token signed with another secret or with a clock
far off, a proxy in front of the site that drops headers, a page without cake.js: each fails its own line and says why.
A page cache in front of the site (stored HTML, no Server-Timing, as Cache Enabler serves it) is a WARN, found by one
more request at an address no cache has stored, which carries a good token.
"""
import contextlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import wsgiref.simple_server
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "edge", "python"))
sys.path.insert(0, HERE)
import cake_edge  # noqa: E402  (the middleware file a site copies, loaded the way the site loads it)
from agentcake import config, doctor, doctor_lines, doctor_live, edge_secret, site_setup, wording  # noqa: E402
from agentcake.units import MS_PER_S  # noqa: E402
from cake_server import AGENTCAKE, POLL_S, free_port  # noqa: E402
from site_fixtures import make_site, page  # noqa: E402

SITE_KEY = "ck_doctorpage"
OTHER_SECRET = "another AgentCake's secret, long enough to sign with"
HOUR_MS = 3600 * MS_PER_S
SECRET_ENV = "CAKE_SERVER_TIMING_SECRET"
SOCKET_READ = 4096  # bytes: more than doctor's request
NAMES = ("doctor_live_script", "doctor_live_token", "doctor_live_sec_fetch", "doctor_live_signature")


class QuietHandler(wsgiref.simple_server.WSGIRequestHandler):
    def log_message(self, *args):
        pass


class Website:
    """A WSGI app served on a free port of 127.0.0.1 in a thread, until close()."""

    def __init__(self, app):
        self.server = wsgiref.simple_server.make_server("127.0.0.1", 0, app, handler_class=QuietHandler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": POLL_S}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def html_app(html):
    def app(environ, start_response):
        start_response("200 OK", [("Content-Type", "text/html; charset=utf-8")])
        return [html.encode("utf-8")]
    return app


def proxy_dropping(app, *names):
    """What reaches the site's server when a proxy in front of it removes these request headers."""
    dropped = {"HTTP_" + name.upper().replace("-", "_") for name in names}

    def proxy(environ, start_response):
        return app({key: value for key, value in environ.items() if key not in dropped}, start_response)
    return proxy


class PageChecks(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cake-test-")
        self.addCleanup(shutil.rmtree, self.home, True)
        self.env = {"CAKE_HOME": self.home, "CAKE_PORT": str(free_port())}
        patched = mock.patch.dict(os.environ, self.env)
        patched.start()
        self.addCleanup(patched.stop)
        with open(os.path.join(self.home, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"site_key": SITE_KEY}, f)
        edge_secret.create_secret()
        self.secret = edge_secret.srv_secret()
        self.page = page("Brew Bean", site_setup.snippet(config.load_cfg()))

    def serve(self, app):
        site = Website(app)
        self.addCleanup(site.close)
        return site.url

    def mounted(self, html=None, secret=None, **options):
        return cake_edge.CakeEdgeWSGI(html_app(html or self.page), secret=secret or self.secret, **options)

    def checks(self, url, framework="flask"):
        return {name: (ok, info) for name, ok, info in doctor_live.page_checks(config.load_cfg(), url, framework)}

    def line(self, checks, name):
        return checks[wording.text(name)]


class Connected(PageChecks):
    def test_a_page_behind_the_middleware_passes_every_line(self):
        checks = self.checks(self.serve(self.mounted()))
        for name in NAMES:
            ok, info = self.line(checks, name)
            self.assertIs(ok, True, f"{name}: {info}")

    def test_doctor_url_on_the_command_line(self):
        url = self.serve(self.mounted())
        out = subprocess.run(AGENTCAKE + ["doctor", "--url", url], env=dict(os.environ, **self.env),
                             capture_output=True, text=True, encoding="utf-8", timeout=60)
        for name in NAMES:
            self.assertIn(f"[PASS] {wording.text(name)}: ", out.stdout)

    def test_site_url_from_the_settings(self):
        url = self.serve(self.mounted())
        config.save_user(site_url=url)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.doctor()
        self.assertIn(f"[PASS] {wording.text('doctor_live_token')}: ", out.getvalue())


class Broken(PageChecks):
    def test_no_middleware_means_no_token_and_says_why(self):
        checks = self.checks(self.serve(html_app(self.page)))
        self.assertEqual(self.line(checks, "doctor_live_token"), (False, wording.text("doctor_live_token_none", env=SECRET_ENV)))
        self.assertEqual(self.line(checks, "doctor_live_sec_fetch")[0], doctor_lines.SKIP)

    def test_a_token_signed_with_another_secret_is_named(self):
        checks = self.checks(self.serve(self.mounted(secret=OTHER_SECRET)))
        ok, info = self.line(checks, "doctor_live_token")
        self.assertIs(ok, False)
        self.assertIn(wording.text("doctor_live_token_bad", launcher=doctor_live.paths.launcher()), info)

    def test_a_token_from_a_clock_an_hour_behind_is_stale(self):
        an_hour_ago = time.time_ns() // (MS_PER_S * MS_PER_S) - HOUR_MS
        checks = self.checks(self.serve(self.mounted(now=lambda: an_hour_ago)))
        ok, info = self.line(checks, "doctor_live_token")
        self.assertIs(ok, False)
        self.assertIn(wording.text("doctor_live_token_stale", minutes=60), info)

    def test_a_proxy_dropping_sec_fetch_is_named(self):
        url = self.serve(proxy_dropping(self.mounted(), "sec-fetch-site", "sec-fetch-user"))
        ok, info = self.line(self.checks(url), "doctor_live_sec_fetch")
        self.assertIs(ok, False)
        self.assertEqual(info, wording.text("doctor_live_lost", headers="Sec-Fetch-Site, Sec-Fetch-User"))

    def test_a_proxy_dropping_the_signature_headers_is_named(self):
        url = self.serve(proxy_dropping(self.mounted(), "signature", "signature-input", "signature-agent"))
        checks = self.checks(url)
        ok, info = self.line(checks, "doctor_live_signature")
        self.assertIs(ok, False)
        self.assertEqual(info, wording.text("doctor_live_lost", headers="Signature-Agent, Signature, Signature-Input"))
        self.assertIs(self.line(checks, "doctor_live_sec_fetch")[0], True)

    def test_a_page_without_cake_js_is_named(self):
        url = self.serve(self.mounted(html=page("Brew Bean", "")))
        ok, info = self.line(self.checks(url), "doctor_live_script")
        self.assertIs(ok, False)
        self.assertIn(wording.text("doctor_live_script_none"), info)

    def test_this_agentcake_without_a_secret_says_to_make_one(self):
        url = self.serve(self.mounted())
        os.remove(os.path.join(self.home, "srv_secret"))
        ok, info = self.line(self.checks(url), "doctor_live_token")
        self.assertIs(ok, False)
        self.assertEqual(info, wording.text("doctor_live_no_secret", launcher=doctor_live.paths.launcher()))

    def test_a_page_nobody_answers_says_it_could_not_be_opened(self):
        url = f"http://127.0.0.1:{free_port()}/"
        ok, info = self.line(self.checks(url), "doctor_live_script")
        self.assertIs(ok, False)
        self.assertIn(url, info)
        self.assertEqual(self.line(self.checks(url), "doctor_live_token")[0], doctor_lines.SKIP)

    def test_an_address_that_is_no_url_is_said_not_to_open(self):
        for url in ("localhost:3000", "http://127.0.0.1:notaport/"):
            with self.subTest(url=url):
                ok, info = self.line(self.checks(url), "doctor_live_script")
                self.assertIs(ok, False)
                self.assertIn(url, info)

    def test_a_port_that_does_not_speak_http_is_said_not_to_open(self):
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        self.addCleanup(listener.close)

        def answer_garbage():
            connection, _ = listener.accept()
            with connection:
                connection.recv(SOCKET_READ)
                connection.sendall(b"not http at all\r\n\r\n")
        threading.Thread(target=answer_garbage, daemon=True).start()
        ok, info = self.line(self.checks(f"http://127.0.0.1:{listener.getsockname()[1]}/"), "doctor_live_script")
        self.assertIs(ok, False)


CACHE_HEADER = ("X-Cache-Handler", "cache-enabler-engine")  # what Cache Enabler adds to a page it serves


def page_cache(app, asked):
    """A page cache in front of the site, the way Cache Enabler and most WordPress page cache plugins work (tried in
    Cache Enabler 1.8.17 on WordPress 7.1.5): the first view of a page goes through to the site and only its
    HTML is stored; every later view gets the stored HTML with the cache's own header and none of the site's, so no
    Server-Timing. A URL with a query string goes through to the site and is not stored. Every request's path and
    query is noted in asked."""
    stored = {}

    def cache(environ, start_response):
        path, query = environ.get("PATH_INFO") or "/", environ.get("QUERY_STRING", "")
        asked.append((path, query))
        if query:
            return app(environ, start_response)
        if path in stored:
            start_response("200 OK", [("Content-Type", "text/html; charset=UTF-8"), CACHE_HEADER])
            return [stored[path]]
        stored[path] = b"".join(app(environ, start_response))
        return [stored[path]]
    return cache


class PageCache(PageChecks):
    def cached(self, app):
        """The site behind a page cache that a visitor's view has filled: (its URL, the requests the cache got)."""
        asked = []
        url = self.serve(page_cache(app, asked))
        with urllib.request.urlopen(url) as first_view:
            first_view.read()
        asked.clear()
        return url, asked

    def test_a_page_a_page_cache_served_warns_instead_of_failing(self):
        """The middleware is mounted and has the secret: the page doctor got came from the page cache. Saying "not
        mounted, or no secret" would send the owner after a problem they do not have."""
        url, _ = self.cached(self.mounted())
        checks = self.checks(url, framework="wordpress")
        ok, info = self.line(checks, "doctor_live_token")
        self.assertEqual(ok, doctor_lines.WARN, info)
        self.assertNotEqual(info, wording.text("doctor_live_token_none", env=SECRET_ENV))
        self.assertIn(": ".join(CACHE_HEADER), info)
        self.assertIs(self.line(checks, "doctor_live_sec_fetch")[0], True, "read from the token past the cache")

    def test_one_more_get_with_a_new_random_value_each_run(self):
        url, asked = self.cached(self.mounted())
        self.checks(url, framework="wordpress")
        self.checks(url, framework="wordpress")
        self.assertEqual([query for _, query in asked][::2], ["", ""], "each run: the page as it is first")
        extra = [dict([query.split("=")]) for _, query in asked[1::2]]
        self.assertEqual(len(asked), 4, asked)
        self.assertEqual([list(e) for e in extra], [["agentcake-doctor"], ["agentcake-doctor"]])
        self.assertNotEqual(extra[0]["agentcake-doctor"], extra[1]["agentcake-doctor"])

    def test_a_page_with_its_token_is_asked_for_once(self):
        asked = []
        url = self.serve(page_cache(self.mounted(), asked))  # nothing stored yet: the site answers
        self.assertIs(self.line(self.checks(url), "doctor_live_token")[0], True)
        self.assertEqual(asked, [("/", "")])

    def test_no_token_past_the_cache_either_still_fails_and_says_why(self):
        url, asked = self.cached(html_app(self.page))
        self.assertEqual(self.line(self.checks(url), "doctor_live_token"),
                         (False, wording.text("doctor_live_token_none", env=SECRET_ENV)))
        self.assertEqual(len(asked), 2, asked)

    def test_a_static_site_is_not_asked_twice(self):
        url, asked = self.cached(html_app(self.page))
        self.assertEqual(self.line(self.checks(url, framework="static"), "doctor_live_token")[0], doctor_lines.SKIP)
        self.assertEqual(len(asked), 1, asked)

    def test_past_the_cache_the_site_too_slow_says_so_instead_of_not_mounted(self):
        """A site's server that makes a page slower than doctor waits (Playground under load took 5 to 11 s):
        the server half was not checked, which is a WARN of its own, not "the middleware is not mounted". Both ways a
        request times out, while reading the answer and while connecting (urllib wraps that one in URLError)."""
        url, _ = self.cached(self.mounted())
        real_urlopen, query = urllib.request.urlopen, doctor_live.load("data/doctor.json")["page_cache"]["query"]
        for failure in (TimeoutError("timed out"), urllib.error.URLError(TimeoutError("timed out"))):
            def slow_past_the_cache(request, timeout=None):
                if query in request.full_url:
                    raise failure
                return real_urlopen(request, timeout=timeout)
            with self.subTest(failure=repr(failure)), \
                    mock.patch("urllib.request.urlopen", side_effect=slow_past_the_cache):
                checks = self.checks(url, framework="wordpress")
                ok, info = self.line(checks, "doctor_live_token")
                self.assertEqual(ok, doctor_lines.WARN, info)
                self.assertIn(f"{config.load_cfg()['http_timeout_s']} s", info)
                self.assertIn(": ".join(CACHE_HEADER), info)
                self.assertEqual(self.line(checks, "doctor_live_sec_fetch")[0], doctor_lines.SKIP)


class StaticSite(PageChecks):
    def test_a_static_site_without_a_token_skips_the_server_half(self):
        checks = self.checks(self.serve(html_app(self.page)), framework="static")
        self.assertIs(self.line(checks, "doctor_live_script")[0], True)
        self.assertEqual(self.line(checks, "doctor_live_token"), (doctor_lines.SKIP, wording.text("doctor_live_token_optional")))

    def test_the_folder_decides_the_framework(self):
        folder = tempfile.mkdtemp(prefix="cake-test-site-")
        self.addCleanup(shutil.rmtree, folder, True)
        make_site("static", folder, site_setup.snippet(config.load_cfg()))
        url = self.serve(html_app(self.page))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = doctor.doctor(folder, url)
        self.assertIn(f"[SKIP] {wording.text('doctor_live_token')}: ", out.getvalue())
        self.assertNotIn(f"[FAIL] {wording.text('doctor_live_token')}", out.getvalue())
        self.assertEqual(code, 1)  # no AgentCake runs in this test: its own lines fail


class SameSitePath(PageChecks):
    """Server mode on the same-site path (public_listen + path_prefix, no public_url): the WordPress plugin prints a
    full URL on site_domain (site_setup.plugin_address), which Page loading cake.js accepts with and without www."""
    DOMAIN = "brewbean.example"

    def setUp(self):
        super().setUp()
        config.save_user(public_listen="0.0.0.0:8080", path_prefix="/cake", site_domain=self.DOMAIN, public_url="")

    def page_with(self, src):
        return page("Brew Bean", f'<script src="{src}" data-site="{SITE_KEY}" defer></script>')

    def test_wordpress_plugin_address_passes_live_and_doctor_checks(self):
        c = config.load_cfg()
        address = site_setup.plugin_address(c)
        self.assertEqual(address, f"https://{self.DOMAIN}/cake")
        folder = tempfile.mkdtemp(prefix="cake-test-site-")
        self.addCleanup(shutil.rmtree, folder, True)
        make_site("wordpress", folder, None, mounted=True)
        config.save_user(site_dir=folder)
        url = self.serve(self.mounted(html=self.page_with(f"{address}/cake.js")))
        checks = self.checks(url, framework="wordpress")
        for name in NAMES:
            ok, info = self.line(checks, name)
            self.assertIs(ok, True, f"{name}: {info}")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            doctor.doctor(folder, url)
        lines = out.getvalue().splitlines()
        site = lines[lines.index(wording.text("doctor_site_header")) + 1:]
        self.assertIn(f"[PASS] {wording.text('doctor_live_script')}: ", "\n".join(site))
        self.assertFalse([line for line in site if line.startswith("[FAIL]")], "\n".join(lines))

    def test_own_domain_with_and_without_www_passes(self):
        cases = (
            (self.DOMAIN, (f"https://www.{self.DOMAIN}/cake/cake.js",)),
            ("www." + self.DOMAIN, (f"https://www.{self.DOMAIN}/cake/cake.js", f"https://{self.DOMAIN}/cake/cake.js")),
        )
        for domain, srcs in cases:
            config.save_user(site_domain=domain)
            for src in srcs:
                with self.subTest(domain=domain, src=src):
                    url = self.serve(self.mounted(html=self.page_with(src)))
                    ok, info = self.line(self.checks(url, framework="wordpress"), "doctor_live_script")
                    self.assertIs(ok, True, info)

    def test_mixed_case_plugin_address_and_empty_prefix_pass(self):
        for domain, prefix in (("BrewBean.Example", "/cake"), ("WWW.BrewBean.Example", "/cake"), (self.DOMAIN, "")):
            config.save_user(site_domain=domain, path_prefix=prefix)
            address = site_setup.plugin_address(config.load_cfg())
            self.assertEqual(address, f"https://{domain}{prefix}")
            with self.subTest(domain=domain, prefix=prefix):
                url = self.serve(self.mounted(html=self.page_with(f"{address}/cake.js")))
                ok, info = self.line(self.checks(url, framework="wordpress"), "doctor_live_script")
                self.assertIs(ok, True, info)

    def test_other_origins_and_loopback_fail(self):
        for src in (f"https://stats.{self.DOMAIN}/cake/cake.js", "https://other.example/cake/cake.js",
                    f"{config.base_url()}/cake.js"):
            with self.subTest(src=src):
                url = self.serve(self.mounted(html=self.page_with(src)))
                self.assertIs(self.line(self.checks(url, framework="wordpress"), "doctor_live_script")[0], False)


if __name__ == "__main__":
    unittest.main()
