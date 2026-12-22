"""Guesses sent all at once, and requests no browser sends, sent to a real dashboard listener (dashboard_harness.py),
as raw bytes where the harness's own requests cannot carry them; what an answer says of the server; and slowing the
server down: the last rows of SECURITY.md's table of attacks (tests/test_dashboard_attacks.py has the others).

    python3 -I -m unittest discover -s tests -p test_dashboard_requests.py -v      (from the AgentCake folder)

Wrong passwords sent at once get no more hashes than either limit leaves. A path written another way, or another
method, never reaches the API's data without a login, and no file but the
compiled pages and the replay player's two is served. A body is framed by one Content-Length of digits within
public_max_body_bytes, else refused unread (400, 411 or 413) and never hashed. Host must come once (else 421), and an
X-Cake-Client-IP that does not come once counts as none. The Server header names the product only. A request with
many session cookies costs one lookup.
"""
import json
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from cake_server import START_TIMEOUT_S  # noqa: E402
from dashboard_harness import ADDRESS, COOKIE, EMAIL, HOST, PASSWORD, URL, Running  # noqa: E402
from agentcake import config, dashboard_logins, datafiles, store  # noqa: E402
from agentcake.api import login  # noqa: E402
from agentcake.wording import product  # noqa: E402

LOGIN = datafiles.load("data/login.json")
WRONG = "a wrong password, long enough"
OWN = (("Content-Type", "application/json"), ("Sec-Fetch-Site", "same-origin"), ("Origin", URL))


def request(method, path, headers=(), body=b"", host=(HOST,), address=(ADDRESS,)):
    """An HTTP/1.1 request as bytes: a Host line for each of host, an X-Cake-Client-IP line for each of address, then
    headers, (name, value) pairs, in that order, then body."""
    lines = [f"{method} {path} HTTP/1.1", *(f"Host: {name}" for name in host),
             *(f"X-Cake-Client-IP: {value}" for value in address), *(f"{name}: {value}" for name, value in headers)]
    return ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1") + body


def login_body(password):
    return json.dumps({"email": EMAIL, "password": password}).encode()


def login_request(password, framing=None, **given):
    """A log-in as the dashboard's own page sends it, its body framed by framing ((name, value) pairs; by default its
    Content-Length)."""
    body = login_body(password)
    return request("POST", "/api/login", OWN + (framing or (("Content-Length", str(len(body))),)), body, **given)


class Requests(unittest.TestCase):
    def setUp(self):
        self.running = Running(self)


class OddRequests(Requests):
    def test_no_spelling_of_an_api_path_nor_another_method_reaches_its_data_without_a_login(self):
        """The route table looks up the path urlsplit reads: a path written another way is another path (a 404, or a
        page, which holds no data), or the same one with its login; a HEAD is refused as a GET is, and a method with no
        answer of its own gets 501."""
        for path in ("/api/overview", "//api/overview", "/api//overview", "/api/overview/", "/api/./overview",
                     "/x/../api/overview", "/%61pi/overview", "/api%2Foverview", "/API/overview", "/api/overview?x=1",
                     "//x/api/overview", "https://agentcake.example.com/api/overview",
                     "http://evil.example/api/overview"):
            with self.subTest(path=path):
                answer = self.running.get(path)
                self.assertFalse(answer.status == 200 and isinstance(answer.body, dict), (answer.status, answer.body))
        for method, status in (("HEAD", 401), ("PUT", 501), ("DELETE", 501), ("PATCH", 501), ("TRACE", 501)):
            with self.subTest(method=method):
                self.assertEqual(self.running.send(method, "/api/overview").status, status)

    def test_no_file_but_the_pages_and_the_players_two_is_served(self):
        """A path is read as a file of the compiled pages only where its real path stays in their folder (a path
        written another way that stays there is that page's file, which holds no data). Stop, health and the rest of
        /api are behind the login, and 404 after it (tests/test_dashboard_server.py)."""
        for path in ("/cake.js", "/c.js", "/static/cake.js", "/static/../cake.js", "/static/%2e%2e/cake.js",
                     "/assets/../../etc/hosts", "/assets/..%2f..%2fetc%2fhosts", "/..%2f..%2fetc%2fhosts",
                     "/assets/%2e%2e%2f%2e%2e%2fetc%2fhosts", "/collect", "/edge", "/healthz"):
            with self.subTest(path=path):
                self.assertEqual(self.running.get(path).status, 404)

    @unittest.skipIf(os.name == "nt", "a symbolic link needs a privilege on Windows")
    def test_a_link_in_the_pages_folder_to_a_file_outside_it_is_not_served(self):
        outside = os.path.join(self.running.home, "outside.js")
        with open(outside, "w", encoding="utf-8") as f:
            f.write("outside()")
        os.symlink(outside, os.path.join(os.environ["CAKE_WEB_DIR"], "assets", "leak.js"))
        self.assertEqual(self.running.get("/assets/leak.js").status, 404)
        self.assertEqual(self.running.get("/assets/app-1a2b.js").status, 200)

    def test_a_nul_in_a_page_path_is_404_and_no_error(self):
        for path in ("/%00", "/assets/%00.js", "/static/%00"):
            with self.subTest(path=path):
                self.assertEqual(self.running.get(path).status, 404)

    def test_no_answer_names_the_python_it_runs_on(self):
        """The Server header is the product's name, on the views' answers and on http.server's own (501) alike."""
        for method, path in (("GET", "/"), ("GET", "/api/overview"), ("GET", "/api/login"), ("GET", "/no-such-page"),
                             ("PUT", "/api/settings")):
            with self.subTest(method=method, path=path):
                self.assertEqual(self.running.send(method, path).headers.get_all("Server"), [product()["name"]])


class SentAllAtOnce(Requests):
    """Each request passes the limits before it waits for the one hash. These tests hold the hash until every request
    has passed that first check, so all would hash: they are held to both limits again once their turn comes, with
    the password's record read again (api/login.py log_in)."""

    def at_once(self, addresses):
        """A wrong password from each address, all sent at once: their statuses, sorted."""
        statuses, first_checks, real = [], threading.Semaphore(0), login.LIMITS.wait_ms

        def checked(*args):
            first_checks.release()
            return real(*args)

        def guess(address):
            statuses.append(self.running.post("/api/login", {"email": EMAIL, "password": WRONG},
                                              {"X-Cake-Client-IP": address}).status)
        threads = [threading.Thread(target=guess, args=(address,)) for address in addresses]
        with mock.patch.object(login.LIMITS, "wait_ms", side_effect=checked):
            login.HASHING.acquire()
            try:
                for thread in threads:
                    thread.start()
                for _ in threads:  # each has passed its first check, and waits for the hash
                    self.assertTrue(first_checks.acquire(timeout=START_TIMEOUT_S))
            finally:
                login.HASHING.release()
            for thread in threads:
                thread.join(START_TIMEOUT_S)
        return sorted(statuses)

    def test_from_one_address_no_more_are_hashed_than_its_tries(self):
        tries = LOGIN["address_tries"]
        self.assertEqual(self.at_once([ADDRESS] * 2 * tries), [401] * tries + [429] * tries)
        self.assertEqual(self.running.hashes, tries)

    def test_from_many_addresses_no_more_are_hashed_than_the_tries_left_in_all(self):
        """One try is left before logging in closes: of ten sent at once from ten addresses, one is hashed, and the
        other nine find logging in closed."""
        con = store.db()
        self.addCleanup(con.close)
        with con:
            con.execute("UPDATE dashboard_password SET failures = ?", (LOGIN["total_tries"] - 1,))
        self.assertEqual(self.at_once([f"203.0.113.{number}" for number in range(10)]), [401] + [403] * 9)
        self.assertEqual(self.running.hashes, 1)


class BodyFraming(Requests):
    def test_a_request_framed_as_a_browser_frames_it_is_answered(self):
        """What the tests below change: this request, as raw bytes, logs in."""
        self.assertEqual(self.running.raw(login_request(PASSWORD)).status, 200)

    def test_a_length_that_is_not_one_number_of_digits_or_a_transfer_encoding_is_refused_unread(self):
        """server.py's body_length, the public listener's: a sign, a separator or a second Content-Length is 400,
        Transfer-Encoding 411 (a -1 read as a number would read to the end of the connection, past the limit)."""
        size = str(len(login_body(PASSWORD)))
        for framing, status in (((("Content-Length", "-1"),), 400), ((("Content-Length", "+" + size),), 400),
                                ((("Content-Length", "1_0"),), 400),
                                ((("Content-Length", size), ("Content-Length", size)), 400),
                                ((("Transfer-Encoding", "chunked"),), 411),
                                ((("Transfer-Encoding", "chunked"), ("Content-Length", size)), 411)):
            with self.subTest(framing=framing):
                self.assertEqual(self.running.raw(login_request(PASSWORD, framing)).status, status)
        self.assertEqual(self.running.hashes, 0)


class HeadersSentTwice(Requests):
    def test_two_host_headers_are_refused_whichever_comes_first(self):
        """RFC 9112 3.2: a request with more than one Host is refused. Caddy refuses one; a request that brings two
        did not come through it."""
        for hosts in ((HOST, HOST), (HOST, "evil.example"), ("evil.example", HOST)):
            with self.subTest(hosts=hosts):
                self.assertEqual(self.running.raw(request("GET", "/api/login", host=hosts)).status, 421)

    def test_an_address_sent_twice_shares_the_count_of_requests_without_one(self):
        """Caddy writes X-Cake-Client-IP once: two of them, whichever addresses they name, count as none."""
        for number in range(LOGIN["address_tries"]):
            answer = self.running.raw(login_request(WRONG, address=(f"192.0.2.{number}", f"198.51.100.{number}")))
            self.assertEqual(answer.status, 401)
        self.assertEqual(self.running.post("/api/login", {"email": EMAIL, "password": PASSWORD},
                                           {"X-Cake-Client-IP": None}).status, 429)


class SlowingTheServerDown(Requests):
    def test_a_request_with_many_session_cookies_costs_one_lookup(self):
        """Every value is read, as one may be planted by another subdomain (dashboard_logins.py), but no more than a
        browser keeps for one site: a request that brings more came from no browser, and costs no more than that many
        hashes and one query, before any login."""
        cookies = "; ".join(f"{COOKIE}=made-up-{number}" for number in range(1000))
        with mock.patch.object(dashboard_logins, "any_live", wraps=dashboard_logins.any_live) as any_live:
            answer = self.running.get("/api/overview", {"Cookie": cookies})
        self.assertEqual(answer.status, 401)
        self.assertEqual(any_live.call_count, 1)
        self.assertEqual(len(any_live.call_args.args[1]), LOGIN["cookie"]["most_values"])

    def test_a_body_over_the_limit_is_refused_unread_and_not_hashed(self):
        """The headers alone, no body after them: the answer comes at once, so the body is never waited for (the
        harness's timeout would end such a wait), and nothing is hashed."""
        too_large = config.load_cfg()["public_max_body_bytes"] + 1
        answer = self.running.raw(request("POST", "/api/login", OWN + (("Content-Length", str(too_large)),)))
        self.assertEqual(answer.status, 413)
        self.assertEqual(self.running.hashes, 0)


if __name__ == "__main__":
    unittest.main()
