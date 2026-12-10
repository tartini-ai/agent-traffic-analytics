"""The dashboard listener (dashboard_server.py): a third listener, for the dashboard at a web address (option A,
SERVER.md), which only Caddy on this server connects to.

    python3 -I -m unittest discover -s tests -p test_dashboard_server.py -v      (from the AgentCake folder)

It runs when dashboard_listen and dashboard_url are both set, on 127.0.0.1 or [::1]; with both empty (option B, the
default) it does not, and the password and every login are deleted; with one set it does not either, and says why.
Its route table (routes.DASHBOARD) is the local page's API but /api/stop and /api/health, plus the login: every route
but the pages' own files and the login itself answers 401 without a login, which a test made from the table checks, so
that a route added later without a login fails it. Without a password every API but the login and the sign-up answers
503 and names the page that sets one. Every answer carries the security headers, an error's and http.server's own too, and no CORS header.
"""
import json
import os
import socket
import sys
import threading
import unittest
from http.client import HTTPResponse
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_home import scratch  # noqa: E402
from cake_server import CakeServer, START_TIMEOUT_S, free_port, http  # noqa: E402
from dashboard_harness import ADDRESS, EMAIL, HOST, PASSWORD, URL, Running, set_cookie_attributes  # noqa: E402
from agentcake import (config, dashboard_logins, dashboard_password, dashboard_server, datafiles, edge_api,  # noqa: E402
                       routes, store)
from agentcake.api import answers, login  # noqa: E402
from agentcake.wording import product  # noqa: E402

OPEN = {("GET", "/api/login", False), ("POST", "/api/login", False), ("POST", "/api/logout", False),
        ("POST", "/api/signup", False), ("GET", "/", False), ("GET", "/static/", True), ("GET", "/", True)}  # logging in
# and out, setting the first password, and the pages' own files: index.html, the player's files, the built files
NEVER = (("POST", "/api/stop"), ("GET", "/api/health"), ("POST", routes.COLLECT), ("POST", edge_api.ROUTE),
         ("GET", "/cake.js"), ("GET", "/c.js"), ("GET", "/healthz"), ("GET", "/static/cake.js"),
         ("GET", "/static/rrweb-record.min.js"))
HEADERS = datafiles.load("data/login.json")["headers"]


def sample(route):
    """A path the route answers: its own, or one below its prefix."""
    return route.path + "x" if route.is_prefix else route.path


class RouteTable(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def test_every_route_but_the_pages_and_the_login_answers_401_without_a_login(self):
        guarded = [route for route in routes.DASHBOARD if route.login]
        self.assertGreater(len(guarded), 10)
        for route in guarded:
            with self.subTest(method=route.method, path=route.path):
                self.assertIs(routes.route_for(routes.DASHBOARD, route.method, sample(route)), route)
                answer = (self.running.post(sample(route), {}) if route.method == "POST"
                          else self.running.get(sample(route)))
                self.assertEqual(answer.status, 401, answer.body)
                self.assertIsInstance(answer.body["error"], str)

    def test_only_the_pages_and_the_login_are_open(self):
        self.assertEqual({(r.method, r.path, r.is_prefix) for r in routes.DASHBOARD if not r.login}, OPEN)

    def test_every_api_of_the_local_page_but_stop_and_health_is_here(self):
        local = {(r.method, r.path, r.is_prefix) for r in routes.LOCAL if r.path.startswith("/api/")}
        local -= {("POST", "/api/stop", False), ("GET", "/api/health", False)}
        self.assertLessEqual(local, {(r.method, r.path, r.is_prefix) for r in routes.DASHBOARD if r.login})

    def test_stop_health_collect_edge_and_the_page_script_are_not_here_even_after_logging_in(self):
        cookie = self.running.cookie(self.running.log_in())
        for method, path in NEVER:
            with self.subTest(method=method, path=path):
                answer = self.running.post(path, {}, cookie) if method == "POST" else self.running.get(path, cookie)
                self.assertEqual(answer.status, 404, answer.body)

    def test_the_replay_players_files_are_here_without_a_login(self):
        for name in ("rrweb-player.umd.cjs", "rrweb-player.css"):
            self.assertEqual(self.running.get("/static/" + name).status, 200, name)

    def test_the_pages_load_without_a_login(self):
        self.assertEqual(self.running.get("/").status, 200)
        self.assertEqual(self.running.get("/assets/app-1a2b.js").status, 200)

    def test_after_logging_in_the_api_answers(self):
        cookie = self.running.cookie(self.running.log_in())
        for path in ("/api/overview", "/api/settings", "/api/setup", "/api/timezones", "/api/sessions"):
            self.assertEqual(self.running.get(path, cookie).status, 200, path)


class EndedWhileSent(unittest.TestCase):
    """A login the command ends (a password set again) while a request's body is still on its way acts no more: check
    4 runs again at the view, not only before the body is read, which can take up to the body's deadline."""

    def test_a_login_ended_while_its_body_comes_is_refused_at_the_view(self):
        running = Running(self)
        cookie = running.log_in()
        body = json.dumps({"timezone": "Asia/Tokyo"}).encode()
        head = (f"POST /api/settings HTTP/1.1\r\nHost: {HOST}\r\nX-Cake-Client-IP: {ADDRESS}\r\n"
                f"Content-Type: application/json\r\nSec-Fetch-Site: same-origin\r\n"
                f"Cookie: __Host-agentcake_session={cookie}\r\nContent-Length: {len(body)}\r\n\r\n").encode()
        with socket.create_connection(("127.0.0.1", running.port), timeout=START_TIMEOUT_S) as connection:
            connection.sendall(head + body[:-1])
            threading.Event().wait(0.5)  # the listener has run its checks and waits for the last byte
            running.set_password("a new phrase that ends every login")
            connection.sendall(body[-1:])
            response = HTTPResponse(connection)
            response.begin()
        self.assertEqual(response.status, 401)
        self.assertNotEqual(config.load_cfg().get("timezone"), "Asia/Tokyo")


class NoPassword(unittest.TestCase):
    def setUp(self):
        self.running = Running(self, password=None)

    def test_every_api_but_the_login_and_the_sign_up_answers_503_and_names_the_page_that_sets_one(self):
        for method, path in (("POST", "/api/login"), ("GET", "/api/overview"), ("POST", "/api/delete"),
                             ("GET", "/api/nothing")):
            with self.subTest(method=method, path=path):
                answer = (self.running.post(path, {"email": EMAIL, "password": PASSWORD}) if method == "POST"
                          else self.running.get(path))
                self.assertEqual(answer.status, 503, answer.body)
                self.assertIn("No dashboard account is set up", answer.body["error"])
                self.assertIn(URL, answer.body["error"])

    def test_the_login_says_no_account_is_set_up(self):
        answer = self.running.get("/api/login")
        self.assertEqual((answer.status, answer.body["logged_in"], answer.body["password_set"]), (200, False, False))

    def test_logging_out_gives_nothing_but_an_emptied_cookie(self):
        answer = self.running.post("/api/logout", {})
        self.assertEqual((answer.status, answer.body), (200, {"logged_in": False}))
        self.assertEqual(set_cookie_attributes(answer.headers)["max-age"], "0")
        self.assertEqual(self.running.hashes, 0)

    def test_no_password_is_hashed(self):
        self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})
        self.assertEqual(self.running.hashes, 0)

    def test_the_pages_still_load_to_say_so(self):
        self.assertEqual(self.running.get("/").status, 200)

    def test_a_password_set_meanwhile_takes_effect_at_once(self):
        self.running.set_password(PASSWORD)
        self.assertEqual(self.running.get("/api/login").body, {"logged_in": False, "password_set": True,
                                                               "reset": login._reset()})


class Headers(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def answers(self):
        """One answer of each kind the listener gives."""
        running = self.running
        return {"page": running.get("/"), "built file": running.get("/assets/app-1a2b.js"),
                "api": running.get("/api/login"), "401": running.get("/api/overview"),
                "404": running.get("/nothing"), "421": running.get("/", {"Host": "cake.example.com"}),
                "415": running.post("/api/login", {}, {"Content-Type": "text/plain"}),
                "403": running.post("/api/login", {}, {"Sec-Fetch-Site": "cross-site"}),
                "501": running.send("PUT", "/api/settings"), "OPTIONS": running.send("OPTIONS", "/api/login"),
                "413": running.post("/api/login", {"email": EMAIL, "password": "x" * config.load_cfg()["public_max_body_bytes"]}),
                "429": self.waiting()}

    def waiting(self):
        for _ in range(datafiles.load("data/login.json")["address_tries"]):
            self.running.post("/api/login", {"email": EMAIL, "password": "not the password at all"})
        return self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})

    def test_every_answer_carries_the_security_headers(self):
        for kind, answer in self.answers().items():
            for name, value in HEADERS.items():
                self.assertEqual(answer.headers.get_all(name), [value], (kind, name))

    def test_every_answer_names_the_product_only_as_its_server(self):
        for kind, answer in self.answers().items():
            self.assertEqual(answer.headers.get_all("Server"), [product()["name"]], kind)

    def test_no_answer_carries_cors_headers(self):
        for kind, answer in self.answers().items():
            self.assertEqual([name for name in answer.headers if name.lower().startswith("access-control-")], [], kind)

    def test_an_answer_without_a_cache_control_of_its_own_is_no_store(self):
        for kind, answer in self.answers().items():
            if kind not in ("page", "built file"):
                self.assertEqual(answer.headers.get_all("Cache-Control"), ["no-store"], kind)

    def test_the_pages_keep_their_own_cache_control(self):
        web = datafiles.load("data/web.json")["cache"]
        self.assertEqual(self.running.get("/").headers.get_all("Cache-Control"), [web["page"]])
        self.assertEqual(self.running.get("/assets/app-1a2b.js").headers.get_all("Cache-Control"), [web["hashed"]])

    def test_an_answer_http_server_gives_itself_carries_them_too(self):
        with socket.create_connection(("127.0.0.1", self.running.port), timeout=START_TIMEOUT_S) as connection:
            connection.sendall(f"GET http://[ HTTP/1.1\r\nHost: {HOST}\r\n\r\n".encode())
            head = connection.makefile("rb").read().split(b"\r\n\r\n")[0].decode("latin-1")
        self.assertIn(" 400 ", head.splitlines()[0])
        for name, value in {**HEADERS, "Server": product()["name"]}.items():
            self.assertIn(f"{name}: {value}", head.splitlines())

    def test_a_view_that_fails_answers_500_with_them(self):
        with mock.patch.object(answers, "answered", side_effect=RuntimeError("a view failed")), \
                mock.patch("sys.stderr"):
            answer = self.running.get("/api/login")
        self.assertEqual(answer.status, 500)
        for name, value in HEADERS.items():
            self.assertEqual(answer.headers.get_all(name), [value], name)


class Listening(unittest.TestCase):
    def setUp(self):
        scratch(self.addCleanup, "agentcake-dashboard-listen-")
        self.port = free_port()

    def listener(self, listen, url):
        config.save_user(dashboard_listen=listen, dashboard_url=url)
        with mock.patch("sys.stdout"):
            made = dashboard_server.listener(config.load_cfg())
        if made is not None:
            self.addCleanup(made.server_close)
        return made

    def test_it_binds_the_loopback_address_set(self):
        made = self.listener(f"127.0.0.1:{self.port}", URL)
        self.assertEqual(made.server_address, ("127.0.0.1", self.port))

    def test_it_binds_ipv6_loopback_too(self):
        try:
            with socket.socket(socket.AF_INET6) as probe:
                probe.bind(("::1", 0))
        except OSError:
            self.skipTest("this machine has no IPv6 loopback")
        made = self.listener(f"[::1]:{self.port}", URL)
        self.assertEqual(made.address_family, socket.AF_INET6)
        self.assertEqual(made.server_address[:2], ("::1", self.port))

    def test_an_address_it_cannot_listen_on_gives_none_and_one_line(self):
        """A port another listener holds (the local page's own, for one), or [::1] where IPv6 is off: no dashboard
        listener and one line naming the address and why, instead of an error that would stop AgentCake, which goes
        on taking visits."""
        with socket.socket() as taken:
            taken.bind(("127.0.0.1", 0))
            taken.listen()
            listen = f"127.0.0.1:{taken.getsockname()[1]}"
            with mock.patch("sys.stderr") as stderr:
                self.assertIsNone(self.listener(listen, URL))
        said = "".join(call.args[0] for call in stderr.write.call_args_list)
        self.assertIn(listen, said)
        self.assertEqual(said.count("\n"), 1)

    def test_without_both_settings_there_is_none_and_one_alone_is_named(self):
        for listen, url in ((f"127.0.0.1:{self.port}", ""), ("", URL)):
            with self.subTest(listen=listen, url=url), mock.patch("sys.stderr") as stderr:
                self.assertIsNone(self.listener(listen, url))
                said = "".join(call.args[0] for call in stderr.write.call_args_list)
                self.assertIn("dashboard_listen", said)
                self.assertIn("dashboard_url", said)

    def test_values_written_into_config_json_by_hand_are_held_to_config_sets_rules(self):
        """config.json edited by hand skips config set's checks: the listener holds both values to them all the same,
        so a dashboard_listen of 0.0.0.0 never puts the login page on the internet without HTTPS. It says which setting
        is wrong, and the password stays: option A is meant, only mistyped."""
        con = store.db()
        self.addCleanup(con.close)
        with mock.patch.dict(datafiles.load("data/login.json")["scrypt"], {"n": 2, "r": 1, "p": 1}):
            dashboard_password.replace(con, dashboard_password.made(PASSWORD, 1, EMAIL))
        right = dict(config.user_settings(), dashboard_listen=f"127.0.0.1:{self.port}", dashboard_url=URL)
        for key, value in (("dashboard_listen", f"0.0.0.0:{self.port}"), ("dashboard_listen", f"localhost:{self.port}"),
                           ("dashboard_listen", self.port), ("dashboard_url", "http://" + HOST),
                           ("dashboard_url", URL.upper()), ("dashboard_url", URL + "/")):
            with self.subTest(key=key, value=value), mock.patch("sys.stderr") as stderr, mock.patch("sys.stdout"):
                config.save_cfg(dict(right, **{key: value}))
                made = dashboard_server.listener(config.load_cfg())
                if made is not None:
                    self.addCleanup(made.server_close)
                self.assertIsNone(made)
                said = "".join(call.args[0] for call in stderr.write.call_args_list)
                self.assertIn(key, said)
                self.assertIsNotNone(dashboard_password.current(con))

    def test_turning_it_off_deletes_the_password_and_every_login(self):
        con = store.db()
        self.addCleanup(con.close)
        with mock.patch.dict(datafiles.load("data/login.json")["scrypt"], {"n": 2, "r": 1, "p": 1}):
            dashboard_password.replace(con, dashboard_password.made(PASSWORD, 1, EMAIL))
        dashboard_logins.start(con, 1)
        con.commit()
        self.assertIsNone(self.listener("", ""))
        self.assertIsNone(dashboard_password.current(con))
        self.assertEqual(con.execute("SELECT COUNT(*) FROM dashboard_logins").fetchone()[0], 0)

    def test_the_start_line_names_its_address_and_whether_a_password_is_set(self):
        config.save_user(dashboard_listen=f"127.0.0.1:{self.port}", dashboard_url=URL)
        with mock.patch("sys.stdout") as stdout:
            made = dashboard_server.listener(config.load_cfg())
        self.addCleanup(made.server_close)
        said = "".join(call.args[0] for call in stdout.write.call_args_list)
        self.assertIn(f"127.0.0.1:{self.port}", said)
        self.assertIn(URL, said)
        self.assertIn("password=none", said)


class Serve(unittest.TestCase):
    """`agentcake serve` starts the third listener beside the other two."""

    def test_serve_opens_the_dashboard_listener(self):
        port = free_port()
        server = CakeServer(trust_lb=True, settings=(("dashboard_listen", f"127.0.0.1:{port}"),
                                                     ("dashboard_url", URL)))
        self.addCleanup(server.remove)
        status, _, body = http(f"http://127.0.0.1:{port}/api/login", headers={"Host": HOST, "X-Cake-Client-IP": ADDRESS})
        self.assertEqual((status, json.loads(body)["password_set"]), (200, False))
        # the account is set up on the dashboard listener only: the local page and the public listener have no such
        # route, whatever the request carries
        sign_up = json.dumps({"email": EMAIL, "password": PASSWORD}).encode()
        for base, host in ((server.local, f"127.0.0.1:{server.local_port}"), (server.public, "cake.example.com")):
            with self.subTest(base=base):
                status, _, body = http(base + "/api/signup", sign_up, {
                    "Host": host, "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin",
                    "X-Cake-Client-IP": ADDRESS}, method="POST")
                self.assertEqual(status, 404, body)
        status, _, body = http(f"http://127.0.0.1:{port}/api/login", headers={"Host": HOST, "X-Cake-Client-IP": ADDRESS})
        self.assertIs(json.loads(body)["password_set"], False)
        self.assertIn(f"127.0.0.1:{port}", server.stop())

    def test_serve_without_the_settings_opens_no_third_listener(self):
        server = CakeServer(trust_lb=True)
        self.addCleanup(server.remove)
        self.assertNotIn("dashboard listener", server.stop())


if __name__ == "__main__":
    unittest.main()
