"""`agentcake doctor` on a server, the lines that need no server: agentcake/doctor_public.py and doctor_selfcheck.py
given an exchange's outcome or /api/health's answer (test_doctor_public.py runs the checks through a real `agentcake
serve`).

    python3 -I -m unittest discover -s tests -p test_doctor_public_lines.py -v      (from the AgentCake folder)

The certificate line from a handshake's error; the self-check's line when the upload arrived and the front door
answered with a status cake.js sends it again on, when its answer failed, and when its User-Agent came changed behind a
front door that keeps it (the code that forwards the upload is what to change); how long doctor looks for the upload in
cake.db after each kind of answer; the recent visitors' line from the protection net's state.
"""
import errno
import os
import re
import socket
import ssl
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from agentcake import config, doctor_lines, doctor_public, doctor_selfcheck  # noqa: E402
from agentcake.doctor_net import Answer, Exchange  # noqa: E402
from cake_server import PREFIX  # noqa: E402
from test_doctor_public import (BETWEEN_TWO_SENTENCES, NO_CDN, ORIGIN, PUBLIC_HOST, PUBLIC_URL, SITE_DOMAIN,  # noqa: E402
                                text)

USER_AGENT = "user-agent"  # as collect keeps a header's name


class Certificate(unittest.TestCase):
    """The 2nd line from an exchange's outcome, without a server."""
    VALUES = {"host": PUBLIC_HOST, "prefix": PREFIX}

    def line(self, error=None, root=PUBLIC_URL + PREFIX):
        answer = None if error else Answer(200, [], b"")
        return doctor_public.certificate_check(root, Exchange(answer, error, None), self.VALUES)[1:]

    def test_a_handshake_without_a_certificate_for_the_name_fails_with_its_reason(self):
        error = ssl.SSLError(1, "[SSL: TLSV1_ALERT_INTERNAL_ERROR] tlsv1 alert internal error")
        error.reason = "TLSV1_ALERT_INTERNAL_ERROR"
        self.assertEqual(self.line(error), (False, text("doctor_public_cert_bad", reason="TLSV1_ALERT_INTERNAL_ERROR",
                                                        hint=text("doctor_public_cert_hint", host=PUBLIC_HOST))))

    def test_nothing_answering_on_443_fails_and_says_so(self):
        refused = ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused")
        self.assertEqual(self.line(refused), (False, text(
            "doctor_public_cert_no_connection", host=PUBLIC_HOST, error="Connection refused",
            hint=text("doctor_public_cert_hint", host=PUBLIC_HOST))))

    def test_an_http_public_url_is_a_warning(self):
        root = "http://" + PUBLIC_HOST + PREFIX
        self.assertEqual(self.line(root=root), (doctor_lines.WARN, text("doctor_public_cert_http", url=root,
                                                                        host=PUBLIC_HOST)))


class AnswerAfterArrival(unittest.TestCase):
    """The upload reached AgentCake as sent, and the front door answered: a status cake.js sends the upload again on
    (a proxy that gave up waiting, 504) fails the line, since every visit is then sent over and over; 204, and the 200
    some proxies make of it, pass."""
    C = {"site_domain": SITE_DOMAIN, "path_prefix": PREFIX, "public_url": PUBLIC_URL, "trust_lb": True}
    URL = f"{PUBLIC_URL}{PREFIX}/collect"

    def upload_line(self, *args, **kwargs):
        return self.upload_lines(*args, **kwargs)[0]

    def upload_lines(self, status, removed=(), replaced=None, agent="agentcake-doctor/test",
                     front=(("Server", "Caddy"),), error=None, path=False, **arrived):
        """The self-check's lines; sent with User-Agent agent, without the headers removed, with replaced's values, and
        answered with the headers of what is in front (front), or not answered (error); on the subdomain route, or the
        same-site path (path)."""
        sent = {"accept-language": "en-x-doctor", "user-agent": agent, "host": PUBLIC_HOST, "origin": ORIGIN}
        came = [name for name in sent if name not in removed]
        values = dict(sent, **(replaced or {}))
        arrival = dict({"headers": [[name, values[name]] for name in came], "names": came, "ip_hash": "0"}, **arrived)
        answer = Exchange(None, error, None) if error else Exchange(Answer(status, list(front), b""), None, None)
        made = doctor_selfcheck.Upload(self.URL, sent, answer, arrival)
        return doctor_selfcheck.upload_lines(self.C, made, path=path)

    def test_an_answer_cake_js_sends_again_on_fails_the_line(self):
        verdict, info = self.upload_line(504)[1:]
        self.assertIs(verdict, False)
        self.assertEqual(info, text("doctor_public_upload_retried", url=self.URL, status=504,
                                    through=text("doctor_public_through", platforms="Caddy")))

    def test_several_problems_are_lines_of_their_own_with_no_semicolon_between_sentences(self):
        """A changed header, an answer cake.js sends again on and a made-up JA4: each problem on a line of its own
        (test_doctor_line_length.py has the lines word for word)."""
        lines = self.upload_lines(504, removed=("accept-language",), ja4=doctor_selfcheck.made_up_value())
        self.assertEqual([check for check, _, _ in lines], [text("doctor_public_upload")] * 3 + [
            text("doctor_public_address")])
        for _, verdict, info in lines[:3]:
            self.assertIs(verdict, False)
            self.assertTrue(info.endswith("."), info)
            self.assertNotRegex(info, BETWEEN_TWO_SENTENCES)

    def test_a_user_agent_that_came_changed_names_the_code_that_forwards_the_upload(self):
        """Caddy's change is for the Host. A User-Agent that came changed, whatever came in its place or none, names the
        code that sends the upload on; one that came as sent (here a test sent Go's) keeps Caddy's change."""
        values, through = {"host": PUBLIC_HOST, "prefix": PREFIX}, text("doctor_public_through", platforms="Caddy")
        own_code, library = text("doctor_public_fix_own_code", **values), "Go-http-client/1.1"
        for agent in (library, "ShopRelay/1.0"):
            replaced = text("doctor_public_replaced", header="User-Agent", value=agent)
            self.assertEqual(self.upload_line(204, replaced={"user-agent": agent})[2], text(
                "doctor_public_upload_changed", changes=replaced, through=through, fix=own_code))
        self.assertEqual(self.upload_line(204, removed=("user-agent",))[2], text(
            "doctor_public_upload_changed", changes=text("doctor_public_removed", header="User-Agent"), through=through,
            fix=own_code))
        replaced_host = text("doctor_public_replaced", header="Host", value="origin.example.com")
        self.assertEqual(self.upload_line(204, replaced={"host": "origin.example.com"}, agent=library)[2], text(
            "doctor_public_upload_changed", changes=replaced_host, through=through,
            fix=text("doctor_public_fix_caddy", **values)))

    def test_a_user_agent_that_came_twice_with_another_value_came_changed(self):
        """collect keeps both fields of a header that came twice, and the judging reads the first in one place (the
        environment rules) and the last in another (the comparison with the page's token). So a field other than the
        one sent is a change in either order, and names the code that forwards the upload; the same value twice is
        none."""
        own_code = text("doctor_public_fix_own_code", host=PUBLIC_HOST, prefix=PREFIX)
        sent, library = "agentcake-doctor/test", "Go-http-client/1.1"
        for first, last in ((library, sent), (sent, library), (sent, sent)):
            agents = [[USER_AGENT, first], [USER_AGENT, last]]
            info = self.upload_line(204, replaced={"host": "origin.example.com"},
                                    headers=[["host", "origin.example.com"], *agents])[2]
            with self.subTest(first=first, last=last):
                self.assertEqual(own_code in info, library in (first, last))
                self.assertEqual(text("doctor_public_replaced", header="User-Agent", value=library) in info,
                                 library in (first, last))

    def test_two_user_agents_behind_cloudfront_name_the_relay_whichever_came_first(self):
        """Behind CloudFront, one User-Agent field is CloudFront's own name and the other an HTTP library's: something
        besides CloudFront sends the upload on, so the line names the library's and the code or proxy to change, in
        either order of the two fields."""
        own_code = text("doctor_public_fix_own_code", host=PUBLIC_HOST, prefix=PREFIX)
        library = "Go-http-client/1.1"
        for agents in (("Amazon CloudFront", library), (library, "Amazon CloudFront")):
            headers = [["accept-language", "en-x-doctor"], ["host", PUBLIC_HOST]] + [[USER_AGENT, a] for a in agents]
            info = self.upload_line(204, front=(("X-Amz-Cf-Id", "x"),), headers=headers)[2]
            with self.subTest(first=agents[0]):
                self.assertTrue(info.endswith(own_code), info)
                self.assertIn(text("doctor_public_replaced", header="User-Agent", value=library), info)

    def test_the_reminder_names_the_user_agent_and_accept_language_and_not_the_host(self):
        """A request to another host may need a Host of its own; what forwards the upload may be code or a proxy."""
        own_code = text("doctor_public_fix_own_code", host=PUBLIC_HOST, prefix=PREFIX)
        for header in ("User-Agent", "Accept-Language", f"{PREFIX}/collect", "code", "proxy"):
            self.assertIn(header, own_code)
        self.assertNotIn("Host", own_code)
        # what to do with them: pass them on as they came, not remove or set them
        self.assertRegex(own_code, r"pass on the browser's User-Agent and Accept-Language unchanged")

    def test_a_line_that_names_the_code_that_forwards_is_at_most_5_sentences_and_54_words_printed(self):
        """All three headers changed behind a platform that has a change of its own (nginx, Vercel, Azure Front Door),
        as an HTTP library's request changes them: the longest line that names the code, as doctor prints it."""
        own_code = text("doctor_public_fix_own_code", host=PUBLIC_HOST, prefix=PREFIX)
        for front, agent in (([("Server", "nginx")], "Go-http-client/1.1"),
                             ([("X-Vercel-Id", "x")], "Vercel Edge Functions"),
                             ([("X-Azure-Ref", "x")], "Python/3.12 aiohttp/3.9.5")):
            check, verdict, info = self.upload_line(204, removed=("accept-language",), front=front,
                                                    replaced={USER_AGENT: agent, "host": "origin.example.com"})
            printed = text("doctor_line", verdict=text("doctor_fail"), check=check, info=info)
            with self.subTest(front=front):
                self.assertIs(verdict, False)
                self.assertTrue(info.endswith(own_code), info)
                self.assertLessEqual(len(re.findall(r"\.(?:\s|$)", printed)), 5, printed)
                self.assertLessEqual(len(printed.split()), 54, printed)

    def test_an_upload_that_arrived_without_an_answer_names_its_changes_and_the_failed_answer(self):
        """A relay that sends the upload on and then times out: the arrival still names the changed User-Agent and the
        code to change, and a line of its own says the answer failed, after which cake.js sends every upload again."""
        lines = self.upload_lines(None, replaced={USER_AGENT: "Go-http-client/1.1"}, error=TimeoutError("timed out"))
        self.assertEqual([check for check, _, _ in lines], [text("doctor_public_upload")] * 2 + [
            text("doctor_public_address")])
        self.assertEqual([info for _, _, info in lines[:2]], [
            text("doctor_public_upload_changed", through="", fix=text("doctor_public_fix_own_code", host=PUBLIC_HOST,
                                                                      prefix=PREFIX),
                 changes=text("doctor_public_replaced", header="User-Agent", value="Go-http-client/1.1")),
            text("doctor_public_upload_unanswered", url=self.URL, through="", error="timed out")])
        self.assertEqual([verdict for _, verdict, _ in lines[:2]], [False, False])

    def test_cloudflares_change_names_the_headers_to_keep_and_leaves_x_cake_ja4_to_be_cleared(self):
        """Behind Cloudflare, a Worker sends the upload on the site's own path with its own Host and lets a visitor's
        X-Cake-JA4 through. One line says which headers the Worker passes on unchanged, the three compared; the other
        says to clear X-Cake-JA4. A Worker told to pass on every header unchanged would contradict the second."""
        ja4 = doctor_selfcheck.made_up_header()
        lines = self.upload_lines(204, replaced={"host": "origin.example.com"}, front=(("CF-Ray", "x"),), path=True,
                                  ja4=doctor_selfcheck.made_up_value())
        fix = text("doctor_public_fix_cloudflare", host=PUBLIC_HOST, prefix=PREFIX)
        self.assertTrue(lines[0][2].endswith(fix), lines[0][2])
        for header in doctor_selfcheck.COMPARED:
            self.assertIn(header, fix)
        self.assertNotIn(ja4, fix)
        self.assertNotRegex(fix, r"(?i)\b(?:all|every|the request's) headers\b")
        self.assertRegex(fix, r"pass on Accept-Language, User-Agent, and Host unchanged")
        self.assertIn(ja4, lines[1][2])
        self.assertIn(f"overwrites or clears {ja4}", lines[1][2])

    def test_an_upload_not_received_in_time_names_both_causes(self):
        """A success (204, 200, 202) or a gateway timeout (504), which doctor waits after, and no upload within
        arrival_wait_s: the address may lead to another server, or what forwards the upload sends it on later than
        doctor waited. The line says both, and how long doctor waited; the address line says what doctor saw, not that
        the upload never reached AgentCake (Codex review, B7 round 5, item 3)."""
        sent = {"accept-language": "en-x-doctor", "user-agent": "agentcake-doctor/test", "host": PUBLIC_HOST,
                "origin": ORIGIN}
        seconds = doctor_public.load("data/doctor.json")["arrival_wait_s"]
        for status in (204, 200, 202, 504):
            answer = Exchange(Answer(status, [("Server", "Caddy")], b""), None, None)
            upload, address = doctor_selfcheck.upload_lines(self.C, doctor_selfcheck.Upload(self.URL, sent, answer,
                                                                                            None), path=False)
            with self.subTest(status=status):
                for said in (f"within {seconds} seconds", "different server", "later"):
                    self.assertIn(said, upload[2])
                self.assertEqual(address[1], doctor_lines.SKIP)
                self.assertNotIn("didn't reach", address[2])

    def test_a_host_collect_kept_cut_short_came_as_sent(self):
        """A 200-character host name with its port: collect keeps the first 200 characters of a Host
        (data/netfacts.json), the name alone. That is the Host sent, cut as collect cuts it, so it came as sent; another
        name did not."""
        name = ".".join(("a" * 63, "b" * 63, "c" * 60, "example", "com"))
        self.assertEqual(len(name), 200)
        self.assertTrue(doctor_selfcheck.same_value("host", name + ":8443", name, "https"))
        self.assertFalse(doctor_selfcheck.same_value("host", name + ":8443", name[:-1] + "x", "https"))

    def test_a_made_up_ja4_taken_behind_cloudfront_names_cloudfronts_policy(self):
        """Behind CloudFront, doctor's made-up X-Cake-JA4 reached AgentCake and was taken: CloudFront's policy forwards
        what a visitor sends there (AllViewer does), so the change is CloudFront's, on either route."""
        fix = text("doctor_public_made_up_fix_cloudfront", header=doctor_selfcheck.made_up_header(), host=PUBLIC_HOST,
                   prefix=PREFIX)
        for path in (False, True):
            lines = self.upload_lines(204, front=(("X-Amz-Cf-Id", "x"),), path=path,
                                      ja4=doctor_selfcheck.made_up_value())
            with self.subTest(path=path):
                self.assertTrue(lines[0][2].endswith(fix), lines[0][2])

    def test_204_and_200_pass(self):
        for status in (204, 200):
            self.assertIs(self.upload_line(status)[1], True, status)


class Dns(unittest.TestCase):
    """A name with no record says to add one; a resolver that cannot answer for now (EAI_AGAIN) does not, as the
    record may well exist."""
    VALUES = {"host": PUBLIC_HOST, "prefix": PREFIX}

    @staticmethod
    def failing(error):
        class Failing:
            @staticmethod
            def resolve(host, port):
                raise error
        return Failing

    def line(self, error):
        return doctor_public.dns_check(self.failing(error), PUBLIC_HOST, 443, self.VALUES)[0]

    def test_a_resolver_that_cannot_answer_says_so_and_not_to_add_a_record(self):
        """EAI_AGAIN (for now) and EAI_FAIL (a failure the resolver can't recover from) say nothing of the record
        (Codex review, B7 round 5, item 16)."""
        for code, message in ((socket.EAI_AGAIN, "Temporary failure in name resolution"),
                              (socket.EAI_FAIL, "Non-recoverable failure in name resolution")):
            name, verdict, info = self.line(socket.gaierror(code, message))
            with self.subTest(message=message):
                self.assertIs(verdict, False)
                self.assertEqual(info, text("doctor_public_dns_again", host=PUBLIC_HOST, error=message))
                self.assertNotIn("Add an A record", info)

    def test_the_lines_after_a_lookup_that_failed_for_now_do_not_say_the_record_is_missing(self):
        """The certificate, this AgentCake, CORS and the self-check's lines wait on the lookup: their reason says the
        lookup failed, not that the record is missing (Codex review, B7 round 5, item 16)."""
        error = socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")
        lines = doctor_public.subdomain_checks(AnswerAfterArrival.C, {"ok": True}, self.failing(error))
        self.assertEqual(len(lines), 1 + len(doctor_public.AFTER_DNS))
        for name, verdict, info in lines[1:]:
            with self.subTest(line=name):
                self.assertEqual((verdict, info), (doctor_lines.SKIP, text("doctor_public_why_dns_again")))

    def test_a_name_without_a_record_says_to_add_one(self):
        message = "nodename nor servname provided, or not known"
        info = self.line(socket.gaierror(socket.EAI_NONAME, message))[2]
        self.assertEqual(info, text("doctor_public_dns_none", host=PUBLIC_HOST, error=message))


class Cors(unittest.TestCase):
    """Browsers on the website read the upload's answer only with one Access-Control-Allow-Origin field holding the
    website's origin or "*", trimmed of HTTP's own spaces only (the Fetch standard): several fields, or several origins
    in one, are none. cake.js sends a simple request (text/plain), with no preflight, so the preflight's answer is a
    WARN of its own, and a successful one is any 2xx. Without an answer to the upload, what browsers read of it is not
    known (Codex review, B7 rounds 4 and 5)."""
    ORIGIN_ = "https://" + SITE_DOMAIN
    SENT = {"origin": "https://" + SITE_DOMAIN}
    ALLOWED = Answer(204, [("Access-Control-Allow-Origin", "https://" + SITE_DOMAIN)], b"")

    def lines(self, preflight, upload_headers, arrival=None):
        upload = doctor_selfcheck.Upload("u", self.SENT, Exchange(Answer(204, upload_headers, b""), None, None),
                                         arrival)
        return doctor_public.cors_checks(self.ORIGIN_, Exchange(preflight, None, None), upload)

    def test_a_preflight_refused_is_a_warning_when_the_upload_answer_allows_the_website(self):
        lines = self.lines(Answer(405, [], b""), [("Access-Control-Allow-Origin", self.ORIGIN_)])
        self.assertEqual([verdict for _, verdict, _ in lines], [doctor_lines.WARN])
        self.assertNotIn("sent again", lines[0][2])
        self.assertNotIn("still arrive", lines[0][2])

    def test_a_successful_preflight_is_any_2xx(self):
        for status in (204, 200):
            preflight = Answer(status, [("Access-Control-Allow-Origin", self.ORIGIN_)], b"")
            lines = self.lines(preflight, [("Access-Control-Allow-Origin", self.ORIGIN_)])
            with self.subTest(status=status):
                self.assertEqual([verdict for _, verdict, _ in lines], [True])
                self.assertIn(f"HTTP {status}", lines[0][2])

    def test_without_an_answer_to_the_upload_cors_is_not_checked(self):
        """The upload timed out, or AgentCake on this computer did not take it: a good preflight is no pass. An upload
        never sent is skipped for the reason the self-check's lines give (Codex review, B7 round 6, item 4)."""
        unanswered = doctor_selfcheck.Upload("u", self.SENT, Exchange(None, TimeoutError("timed out"), None), None)
        for upload, why in ((unanswered, "doctor_public_why_cors"), (None, "doctor_public_why_local")):
            lines = doctor_public.cors_checks(self.ORIGIN_, Exchange(self.ALLOWED, None, None), upload)
            with self.subTest(upload=upload):
                self.assertEqual(lines, [(text("doctor_public_cors"), doctor_lines.SKIP,
                                          text("doctor_public_not_checked", why=text(why)))])

    def test_two_allow_origin_fields_on_the_upload_answer_fail(self):
        """Counted by the origins they hold (Codex review, B7 round 6, item 5)."""
        cases = (([self.ORIGIN_, "*"], 2), (["https://a.example,https://b.example", "https://c.example"], 3))
        for values, count in cases:
            lines = self.lines(self.ALLOWED, [("Access-Control-Allow-Origin", value) for value in values])
            with self.subTest(values=values):
                self.assertEqual([verdict for _, verdict, _ in lines], [False])
                self.assertIn(text("doctor_public_cors_several", count=count), lines[0][2])

    def test_a_long_field_is_cut_at_its_length(self):
        """One field of 120 origins joined by commas is a single word: data/doctor.json's length for it cuts it (Codex
        review, B7 round 6, item 5)."""
        value = ",".join(f"https://site{n}.example.com" for n in range(120))
        length = doctor_public.load("data/doctor.json")["shown_chars"]["Access-Control-Allow-Origin"]
        info = self.lines(self.ALLOWED, [("Access-Control-Allow-Origin", value)])[0][2]
        self.assertIn(text("doctor_public_cors_upload", allow=text("doctor_public_cut", value=value[:length])), info)

    def test_a_field_browsers_refuse_fails_and_is_shown_as_it_came(self):
        """Several origins in one field, an empty member after a comma, a no-break space Fetch does not trim."""
        for value in (self.ORIGIN_ + ", https://www.example.com", self.ORIGIN_ + ",", "*\u00a0"):
            lines = self.lines(self.ALLOWED, [("Access-Control-Allow-Origin", value)])
            with self.subTest(value=value):
                self.assertEqual([verdict for _, verdict, _ in lines], [False])
                self.assertIn(text("doctor_public_cors_upload", allow=value), lines[0][2])

    def test_an_origin_header_removed_on_the_way_is_named(self):
        """The upload reached AgentCake without its Origin header, so AgentCake allowed no origin in its answer: the
        line says what removed it, not that a server changed the answer's header."""
        arrival = {"names": ["user-agent", "accept-language", "host"], "headers": []}
        lines = self.lines(self.ALLOWED, [], arrival=arrival)
        self.assertEqual(lines, [(text("doctor_public_cors"), False,
                                  text("doctor_public_cors_origin_removed", origin=self.ORIGIN_))])

    def test_one_allow_origin_with_the_website_or_any_passes(self):
        for value in (self.ORIGIN_, "*", " * "):
            self.assertEqual([v for _, v, _ in self.lines(self.ALLOWED, [("Access-Control-Allow-Origin", value)])],
                             [True])


class RecentVisitors(unittest.TestCase):
    """The 7th line reads the protection net's state that /api/health gives."""

    def line(self, health, public_url=PUBLIC_URL):
        c = dict(config.DEFAULTS, public_url=public_url, site_domain=SITE_DOMAIN, path_prefix=PREFIX)
        return doctor_public.visitors_check(c, health)

    def test_most_sessions_from_a_cdn_fail_with_the_routes_change(self):
        state = {"sessions": 25, "cdn": 22, "misconfigured": True}
        self.assertEqual(self.line({"address_check": state}), (text("doctor_public_visitors"), False, text(
            "doctor_public_visitors_cdn", cdn=22, sessions=25,
            fix=text("doctor_public_fix_address", host=PUBLIC_HOST, prefix=PREFIX))))
        self.assertIn(text("doctor_public_fix_address_path", host=SITE_DOMAIN, prefix=PREFIX),
                      self.line({"address_check": state}, public_url="")[2])

    def test_a_few_from_a_cdn_pass(self):
        state = {"sessions": 25, "cdn": 2, "misconfigured": False}
        self.assertEqual(self.line({"address_check": state})[1:],
                         (True, text("doctor_public_visitors_info", cdn=2, sessions=25)))

    def test_no_sessions_yet_pass(self):
        self.assertEqual(self.line({"address_check": NO_CDN})[1:], (True, text("doctor_public_visitors_none")))

    def test_an_agentcake_that_does_not_report_it_or_does_not_answer_is_skipped(self):
        self.assertEqual(self.line({"ok": True})[1:], (doctor_lines.SKIP, text("doctor_public_visitors_unknown")))
        self.assertEqual(self.line(None)[1:], (doctor_lines.SKIP, text(
            "doctor_public_not_checked", why=text("doctor_public_why_down"))))


if __name__ == "__main__":
    unittest.main()
