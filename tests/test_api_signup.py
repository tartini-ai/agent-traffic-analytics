"""The dashboard's account, set up in the browser (api/login.py sign_up), on the dashboard listener only.

    python3 -I -m unittest discover -s tests -p test_api_signup.py -v      (from the AgentCake folder)

As PostHog's first sign-up: while no account is set up, GET /api/login says so ({"logged_in": false, "password_set":
false}), with whether this data folder has registered and the registration's rules, and the page asks for one; POST
/api/signup {"email", "password"} sets it up and logs this browser in, once. The email address is held to the
registration's check (register.email_ok); the password's rules are the command's (dashboard_password.problem, the same
function), the email address among their words. The server sends no registration: the page does, after this. Once an
account is set up, by this page or by the command, every sign-up is refused (409) and counted against the address as a
failed login attempt is; the command still sets it again.
Checking that none is set and writing it are one write (BEGIN IMMEDIATE), so of two at once only one sets it, and one
that finds a password set meanwhile starts no login. It is guarded as the login is: the same origin and CSRF checks,
JSON only, the body's size limit, the security headers on every answer; never on the public listener or the local
page. The log and the answers never hold the password, its length or its hash, nor the email address.
"""
import hashlib
import os
import re
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from api_client import contract_problems  # noqa: E402
from dashboard_harness import (ADDRESS, EMAIL, PASSWORD, Running, set_cookie_attributes, set_cookie_value)  # noqa: E402
from agentcake import config, dashboard_password, datafiles, register, routes, store  # noqa: E402
from agentcake.api import answers, login  # noqa: E402
from agentcake.wording import product  # noqa: E402

LOGIN = datafiles.load("data/login.json")
HEADERS = LOGIN["headers"]
SIGNUP = "/api/signup"
NEW = "a quiet orchard after the rain"
OTHER = "another long phrase for the same page"
OTHER_ADDRESS = "198.51.100.23"
REAL_SCRYPT = hashlib.scrypt  # before a test's harness counts its calls
NUMBER = re.compile(r"(?<![0-9A-Za-z])[0-9]+(?![0-9A-Za-z])")  # a number standing alone, not digits of a hash


def entries(password=NEW, email=EMAIL):
    return {"email": email, "password": password}


def stored():
    con = store.db()
    try:
        return dashboard_password.current(con)
    finally:
        con.close()


def logins():
    con = store.db()
    try:
        return con.execute("SELECT COUNT(*) FROM dashboard_logins").fetchone()[0]
    finally:
        con.close()


class FirstPassword(unittest.TestCase):
    def setUp(self):
        self.running = Running(self, password=None)

    def test_without_an_account_get_login_says_none_is_set_up_with_the_registrations_rules(self):
        answer = self.running.get("/api/login")
        rules = register.rules()
        self.assertEqual((answer.status, answer.body), (200, {
            "logged_in": False, "password_set": False, "registered": False, "email_pattern": rules["email_pattern"],
            "email_max_chars": rules["email_max_chars"], "company_max_chars": rules["company_max_chars"]}))
        self.assertEqual(contract_problems(answer.body, "login"), [])

    def test_it_says_whether_this_data_folder_has_registered(self):
        """Registered already (at the local page, or here before): the page asks for the account only."""
        store.locked(lambda con: register.keep(con, '{"email": "someone@example.org"}', 1))
        body = self.running.get("/api/login").body
        self.assertIs(body["registered"], True)
        self.assertNotIn("someone@example.org", repr(body))  # never what was sent: anyone may open the page first

    def test_the_first_password_sets_it_and_logs_this_browser_in(self):
        answer = self.running.post(SIGNUP, entries())
        self.assertEqual((answer.status, answer.body), (200, {"logged_in": True}))
        self.assertEqual(contract_problems(entries(), "signup-payload"), [])
        self.assertRegex(set_cookie_value(answer.headers), r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual(set_cookie_attributes(answer.headers), {
            "max-age": str(LOGIN["session_days"] * 86_400), "path": "/", "secure": "", "httponly": "",
            "samesite": "Lax"})
        cookie = self.running.cookie(set_cookie_value(answer.headers))
        self.assertEqual(self.running.get("/api/login", cookie).body, {"logged_in": True, "password_set": True,
                                                                       "email": EMAIL, "reset": login._reset()})
        self.assertEqual(self.running.get("/api/overview", cookie).status, 200)
        self.assertEqual(self.running.get("/api/register", cookie).status, 200)  # then registering, as on the local page
        self.assertTrue(dashboard_password.matches(NEW, stored()))
        self.assertEqual(stored().email, EMAIL)
        self.assertIsNone(store.locked(register.kept))  # the server sent nothing: the page sends the registration
        self.assertIn("result=password_set", self.running.log())
        self.assertIn("dashboard password set", self.running.log())

    def test_the_password_set_here_logs_in_from_another_browser(self):
        self.assertEqual(self.running.post(SIGNUP, entries()).status, 200)
        self.running.log_in(NEW, OTHER_ADDRESS)
        self.assertEqual(self.running.get("/api/login").body, {"logged_in": False, "password_set": True,
                                                               "reset": login._reset()})

    def test_a_second_password_is_refused_and_the_first_stays(self):
        self.assertEqual(self.running.post(SIGNUP, entries()).status, 200)
        answer = self.running.post(SIGNUP, entries(OTHER), {"X-Cake-Client-IP": OTHER_ADDRESS})
        self.assertEqual(answer.status, 409, answer.body)
        self.assertIsInstance(answer.body["error"], str)
        self.assertIsNone(answer.headers.get("Set-Cookie"))
        self.assertTrue(dashboard_password.matches(NEW, stored()))
        self.assertEqual(logins(), 1)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": OTHER}).status, 401)
        self.assertIn("result=password_taken", self.running.log())

    def test_once_the_command_set_one_the_page_sets_none_and_hashes_nothing(self):
        self.running.set_password(PASSWORD)
        self.assertEqual(self.running.post(SIGNUP, entries()).status, 409)
        self.assertEqual(self.running.hashes, 0)
        self.assertTrue(dashboard_password.matches(PASSWORD, stored()))

    def test_the_command_sets_a_password_set_here_again_and_ends_its_login(self):
        cookie = self.running.cookie(set_cookie_value(self.running.post(SIGNUP, entries()).headers))
        self.assertEqual(self.running.set_password(PASSWORD), 1)
        self.assertEqual(self.running.get("/api/overview", cookie).status, 401)
        self.running.log_in(PASSWORD)

    def test_the_409_says_how_to_log_in_or_set_it_again_on_the_server(self):
        self.running.set_password(PASSWORD)
        said = self.running.post(SIGNUP, entries()).body["error"]
        command = product()["command"]
        self.assertIn(f"docker compose exec {command} python3 -I -m {command} dashboard password", said)
        self.assertIn(f"/opt/cake/app/{command}/__main__.py dashboard password", said)


class Rules(unittest.TestCase):
    def setUp(self):
        self.running = Running(self, password=None)

    def test_the_commands_rules_refuse_it_with_the_commands_sentence(self):
        c = config.load_cfg()
        for password in ("violet tractor", "a" * 20, f"my {product()['name']} dashboard pass",
                         "the shop.example.com password", "agentcake.example.com is mine"):
            with self.subTest(password=password):
                answer = self.running.post(SIGNUP, entries(password))
                self.assertEqual(answer.status, 400, answer.body)
                self.assertEqual(answer.body["error"], dashboard_password.problem(password, c, EMAIL))
        self.assertIsNone(stored())
        self.assertEqual(self.running.hashes, 0)

    def test_a_password_that_holds_the_email_address_is_refused(self):
        for password in (f"{EMAIL}-river-lantern", "Owner Example Com river lantern"):
            with self.subTest(password=password):
                answer = self.running.post(SIGNUP, entries(password))
                self.assertEqual((answer.status, answer.body["error"]),
                                 (400, "The password can't contain your email address."))
        self.assertIsNone(stored())

    def test_an_email_address_the_registration_refuses_is_refused_not_counted_not_hashed(self):
        for email in ("owner", "owner@example", "owner@@example.com", "a" * 250 + "@example.com", " "):
            with self.subTest(email=email):
                answer = self.running.post(SIGNUP, entries(email=email))
                self.assertEqual(answer.status, 400, answer.body)
                self.assertEqual(answer.body["error"], answers.words()["errors"]["register_bad_email"])
        self.assertEqual(self.running.hashes, 0)
        self.assertIsNone(stored())
        self.assertEqual(self.running.post(SIGNUP, entries()).status, 200)

    def test_the_email_address_is_kept_without_the_spaces_around_it(self):
        self.assertEqual(self.running.post(SIGNUP, entries(email=f"  {EMAIL} ")).status, 200)
        self.assertEqual(stored().email, EMAIL)

    def test_it_asks_the_commands_own_function(self):
        with mock.patch.object(dashboard_password, "problem", return_value="The rule of the command.") as problem:
            answer = self.running.post(SIGNUP, entries())
        self.assertEqual((answer.status, answer.body), (400, {"error": "The rule of the command."}))
        problem.assert_called_once()
        self.assertEqual((problem.call_args.args[0], problem.call_args.args[2]), (NEW, EMAIL))

    def test_the_password_is_compared_after_nfkc_as_the_command_compares_it(self):
        answer = self.running.post(SIGNUP, entries("cafe\u0301 au lait in the morning"))
        self.assertEqual(answer.status, 200, answer.body)
        self.running.log_in("caf\u00e9 au lait in the morning", OTHER_ADDRESS)

    def test_a_body_without_an_email_address_and_a_password_is_400_not_counted_not_hashed(self):
        for body in (b"[]", b"{}", b'{"password": "a quiet orchard after the rain"}',
                     b'{"email": "owner@example.com", "password": 7}', b'{"email": "", "password": ""}',
                     b'{"email": null, "password": "a quiet orchard after the rain"}',
                     b'{"password": "a quiet orchard after the rain", "again": "a quiet orchard after the rain"}',
                     b"not json"):
            with self.subTest(body=body):
                answer = self.running.send("POST", SIGNUP, body, {
                    "Content-Type": "application/json", "Sec-Fetch-Site": "same-origin"})
                self.assertEqual(answer.status, 400, answer.body)
        self.assertEqual(self.running.hashes, 0)
        self.assertIsNone(stored())
        self.assertEqual(self.running.post(SIGNUP, entries()).status, 200)

    def test_refused_entries_are_not_counted_against_the_address(self):
        for _ in range(LOGIN["address_tries"] * 2):
            self.assertEqual(self.running.post(SIGNUP, entries("too short")).status, 400)
        self.assertEqual(self.running.post(SIGNUP, entries()).status, 200)


class AtOnce(unittest.TestCase):
    def setUp(self):
        self.running = Running(self, password=None)

    def test_of_many_at_once_only_one_sets_it(self):
        count, results = 8, {}
        start = threading.Barrier(count)

        def sign_up(n):
            start.wait()
            results[n] = self.running.post(SIGNUP, entries(f"{NEW} number {n}"),
                                           {"X-Cake-Client-IP": f"203.0.113.{n + 10}"})
        threads = [threading.Thread(target=sign_up, args=(n,)) for n in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        statuses = sorted(answer.status for answer in results.values())
        self.assertEqual(statuses, [200] + [409] * (count - 1), statuses)
        won = [n for n, answer in results.items() if answer.status == 200][0]
        self.assertTrue(dashboard_password.matches(f"{NEW} number {won}", stored()))
        self.assertEqual(logins(), 1)
        self.assertEqual(self.running.log().count("result=password_set"), 1)

    def test_a_password_set_while_this_one_is_hashed_wins_and_no_login_starts(self):
        """The command (another process) sets a password after the page's check and before its write: the write finds
        it, so nothing is replaced and no login starts."""
        calls = []

        def scrypt(*args, **kwargs):
            if not calls:
                calls.append(True)
                self.running.set_password(PASSWORD)
            return REAL_SCRYPT(*args, **kwargs)
        self.running.calls.side_effect = scrypt
        answer = self.running.post(SIGNUP, entries())
        self.assertEqual(answer.status, 409, answer.body)
        self.assertIsNone(answer.headers.get("Set-Cookie"))
        self.assertTrue(dashboard_password.matches(PASSWORD, stored()))
        self.assertEqual(logins(), 0)

    def test_the_write_sets_one_only_while_none_is_set_even_from_another_connection(self):
        """Two writers outside this process's lock (the command, a second process): the second waits for the first's
        commit, then finds its password and sets none."""
        first = store.db()
        self.addCleanup(first.close)
        made = [dashboard_password.made(NEW, 1, EMAIL), dashboard_password.made(OTHER, 2, EMAIL)]
        first.execute("BEGIN IMMEDIATE")
        self.assertTrue(dashboard_password.add(first, made[0]))
        result = []

        def second():
            con = store.db()  # a connection of its own, as another process has
            try:
                con.execute("BEGIN IMMEDIATE")
                result.append(dashboard_password.add(con, made[1]))
                con.commit()
            finally:
                con.close()
        thread = threading.Thread(target=second)
        thread.start()
        thread.join(0.3)
        self.assertTrue(thread.is_alive())  # waiting for the first's write to end
        first.commit()
        thread.join()
        self.assertEqual(result, [False])
        self.assertTrue(dashboard_password.matches(NEW, stored()))


class Limits(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)

    def test_sign_ups_after_a_password_is_set_count_against_the_address(self):
        for _ in range(LOGIN["address_tries"]):
            self.assertEqual(self.running.post(SIGNUP, entries()).status, 409)
        answer = self.running.post(SIGNUP, entries())
        self.assertEqual(answer.status, 429, answer.body)
        self.assertEqual(answer.headers["Retry-After"], str(LOGIN["address_wait_minutes"] * 60))
        login_answer = self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD})
        self.assertEqual(login_answer.status, 429)  # one count with logins
        self.running.log_in(PASSWORD, OTHER_ADDRESS)
        self.assertIn("result=address_waits", self.running.log())

    def test_an_address_that_waits_after_wrong_passwords_waits_here_too(self):
        for _ in range(LOGIN["address_tries"]):
            self.running.post("/api/login", {"email": EMAIL, "password": "not the password at all"})
        self.assertEqual(self.running.post(SIGNUP, entries()).status, 429)

    def test_a_refused_sign_up_does_not_close_logging_in_for_everyone(self):
        for n in range(LOGIN["address_tries"] * 3):
            self.running.post(SIGNUP, entries(), {"X-Cake-Client-IP": f"203.0.113.{n + 10}"})
        self.assertEqual(stored().failures, 0)


class Guards(unittest.TestCase):
    def setUp(self):
        self.running = Running(self, password=None)

    def test_a_sign_up_another_site_or_the_websites_pages_send_is_refused(self):
        for headers in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"},
                        {"Sec-Fetch-Site": "none"}, {"Sec-Fetch-Site": None, "Origin": "https://shop.example.com"},
                        {"Sec-Fetch-Site": None, "Origin": None}):
            with self.subTest(headers=headers):
                self.assertEqual(self.running.post(SIGNUP, entries(), headers).status, 403)
        self.assertIsNone(stored())
        self.assertEqual(self.running.hashes, 0)

    def test_a_browser_without_fetch_metadata_signs_up_from_the_dashboards_own_origin(self):
        self.assertEqual(self.running.post(SIGNUP, entries(), {"Sec-Fetch-Site": None}).status, 200)

    def test_only_json_is_taken(self):
        for kind in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
            with self.subTest(kind=kind):
                self.assertEqual(self.running.post(SIGNUP, entries(), {"Content-Type": kind}).status, 415)
        self.assertIsNone(stored())

    def test_a_body_over_the_limit_is_refused_unread(self):
        size = config.load_cfg()["public_max_body_bytes"]
        self.assertEqual(self.running.post(SIGNUP, entries("x" * size)).status, 413)
        self.assertIsNone(stored())

    def test_another_host_is_refused(self):
        self.assertEqual(self.running.post(SIGNUP, entries(), {"Host": "shop.example.com"}).status, 421)
        self.assertIsNone(stored())

    def test_every_answer_carries_the_security_headers(self):
        kinds = {"400": self.running.post(SIGNUP, entries("short")),
                 "403": self.running.post(SIGNUP, entries(), {"Sec-Fetch-Site": "cross-site"}),
                 "415": self.running.post(SIGNUP, entries(), {"Content-Type": "text/plain"}),
                 "200": self.running.post(SIGNUP, entries()),
                 "409": self.running.post(SIGNUP, entries())}
        for kind, answer in kinds.items():
            for name, value in {**HEADERS, "Cache-Control": LOGIN["cache_control"]}.items():
                self.assertEqual(answer.headers.get_all(name), [value], (kind, name))
            self.assertEqual([name for name in answer.headers if name.lower().startswith("access-control-")], [])


class NotElsewhere(unittest.TestCase):
    def test_it_is_on_the_dashboard_listener_only(self):
        self.assertIsNone(routes.route_for(routes.PUBLIC, "POST", SIGNUP))
        self.assertIs(routes.resolve(routes.LOCAL, "POST", SIGNUP), answers.no_route)
        route = routes.route_for(routes.DASHBOARD, "POST", SIGNUP)
        self.assertIsNotNone(route)
        self.assertFalse(route.login)


class Secrets(unittest.TestCase):
    """Neither the log nor an answer holds the password, its length or its hash (nor its salt)."""

    def setUp(self):
        self.running = Running(self, password=None)

    def assert_holds_none(self, text, password):
        record = stored()
        for secret in (password, record.hash, record.salt):
            self.assertNotIn(secret, text)
        self.assertNotIn(str(len(password)), NUMBER.findall(text))

    def test_a_sign_up_and_a_refused_one_say_nothing_of_the_password(self):
        password, other = "a phrase of exactly forty-three characters!", OTHER + " and more"
        self.assertEqual((len(password), len(other)), (43, 46))
        set_answer = self.running.post(SIGNUP, entries(password))
        self.assertEqual(set_answer.status, 200)
        taken = self.running.post(SIGNUP, entries(other), {"X-Cake-Client-IP": OTHER_ADDRESS})
        self.assertEqual(taken.status, 409)
        log = self.running.log() + self.running.errors()
        self.assertIn("result=password_set", log)
        self.assertIn("result=password_taken", log)
        self.assert_holds_none(log, password)
        self.assert_holds_none(log, other)
        for answer in (set_answer, taken):
            shown = str(answer.body) + "".join(f"{name}: {value}\n" for name, value in answer.headers.items()
                                               if name.lower() not in ("set-cookie", "content-length", "date"))
            self.assert_holds_none(shown, password)
            self.assert_holds_none(shown, other)
        for line in log.splitlines():
            self.assertNotIn(ADDRESS, line)
            self.assertNotIn(OTHER_ADDRESS, line)
            self.assertNotIn(EMAIL, line)


if __name__ == "__main__":
    unittest.main()
