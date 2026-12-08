"""`agentcake doctor` on a server: each line it can print (agentcake/doctor_public.py, doctor_selfcheck.py) says one
problem, in at most 5 sentences and 54 words as printed, and a User-Agent that came changed is cut at data/doctor.json's
length.

    python3 -I -m unittest discover -s tests -p test_doctor_line_length.py -v      (from the AgentCake folder)

Every line is built here, without a server, in each form it can take. The self-check upload's: with no platform in
front, each platform of data/doctor.json, and the chains of them that real setups have (a CDN or a load balancer, then
a web server; a CDN, then a load balancer; CloudFront, then AWS's load balancer, then a web server); for each way the
three compared headers can come (Accept-Language as sent, removed or replaced; User-Agent as sent, removed, an HTTP
library's, CloudFront's own, or a long browser one; Host as sent or replaced), an answer cake.js sends the upload
again on, and the made-up X-Cake-JA4 taken as the visitor's, on the subdomain route and the same-site path; an upload
that arrived without an answer, each platform named by the headers it added to the request. The upload that never
arrived, for each status, and the one doctor could not send; the visitor address's, DNS record's, certificate's, this
AgentCake's, CORS's and recent visitors' lines in each of their failing forms, for each CDN of the bundled lists. A
sentence ends with a full stop before a space or the end; words are what spaces separate.
"""
import errno
import http.client
import ipaddress
import itertools
import os
import re
import shutil
import socket
import ssl
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from agentcake import doctor_platforms, doctor_public, doctor_selfcheck  # noqa: E402
from agentcake.address_check import CDN  # noqa: E402
from agentcake.detect import lists  # noqa: E402
from agentcake.doctor_net import Answer, Exchange  # noqa: E402
from agentcake.wording import text  # noqa: E402
from doctor_public_fixtures import FakeNet  # noqa: E402

DOMAIN, PREFIX, PUBLIC = "example.com", "/cake", "https://cake.example.com"
SUBDOMAIN = {"site_domain": DOMAIN, "path_prefix": PREFIX, "public_url": PUBLIC, "trust_lb": True, "site_key": "k",
             "public_listen": "127.0.0.1:8080"}
PATH = dict(SUBDOMAIN, public_url="")
ROUTES = ((SUBDOMAIN, False), (PATH, True))
MAX_SENTENCES, MAX_WORDS = 5, 54  # the rule for a line of doctor's, as printed
SERVERS = ("nginx", "Apache", "Caddy")  # the web servers, which sit behind the CDNs and load balancers
CDNS, BALANCERS = ("CloudFront", "Cloudflare"), ("Google Cloud load balancer", "AWS Application Load Balancer")
KEPT, REMOVED = None, ""  # a header's arrival: as sent, or not at all
WINDOWS = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 "
           "Safari/537.36")
MAC = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 "
       "Safari/605.1.15")
ANDROID = ("Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile "
           "Safari/537.36")
RELAY = "Relay/1 (US east 1. EU west 2. Pool A)"  # a User-Agent with full stops of its own (Codex review)
TABBED = "Relay/1 (U.S.\tEast)"  # a full stop before a tab (Codex review, B7 round 5)
WINSOCK = ConnectionResetError(errno.ECONNRESET, "An existing connection was forcibly closed by the remote host")
LANGUAGES = (KEPT, REMOVED, "de-DE,de;q=0.9", "en-US, en;q=0.9, de;q=0.8")
AGENTS = (KEPT, REMOVED, "Go-http-client/1.1", "Amazon CloudFront", WINDOWS, MAC, ANDROID, RELAY, TABBED)
HOSTS = (KEPT, "origin.example.com")
UNANSWERED = (TimeoutError("timed out"),  # errors after the upload went out
              http.client.RemoteDisconnected("Remote end closed connection without response"),
              ConnectionResetError(errno.ECONNRESET, "Connection reset by peer"),
              http.client.IncompleteRead(b"ok", 8), TimeoutError("The read operation timed out after 10 seconds "
                                                                 "while the server kept the connection open"))
# OpenSSL 3.6's words for a certificate not valid yet (Codex review), and the code Python gives it
DATES = ssl.SSLCertVerificationError(1, "certificate verify failed")
DATES.verify_message, DATES.verify_code, DATES.reason = (
    "certificate is not yet valid or the system clock is incorrect", 9, "CERTIFICATE_VERIFY_FAILED")
VERDICTS = {True: "doctor_pass", False: "doctor_fail", "warn": "doctor_warn", "skip": "doctor_skip"}
HOME = None


def setUpModule():
    global HOME
    HOME = tempfile.mkdtemp(prefix="cake-test-")  # the bundled lists are read for this CAKE_HOME, never ~/.cake
    environment = mock.patch.dict(os.environ, {"CAKE_HOME": HOME})
    environment.start()
    unittest.addModuleCleanup(environment.stop)
    unittest.addModuleCleanup(shutil.rmtree, HOME, True)


def printed(check, verdict, info):
    return text("doctor_line", verdict=text(VERDICTS[verdict]), check=check, info=info)


def sentences(line):
    return len(re.findall(r"\.(?:\s|$)", line))


def fronts():
    """{what is in front: the answer headers that make doctor_platforms.identify() find it}."""
    one = {platform["name"]: [(platform["match"][0]["header"], "x " + platform["match"][0].get("contains", ""))]
           for platform in doctor_platforms.platforms()}
    edges = [name for name in one if name not in SERVERS + BALANCERS]
    chains = ([(edge, server) for edge in one if edge not in SERVERS for server in SERVERS]
              + [(edge, balancer) for edge in edges for balancer in BALANCERS]
              + [(edge, balancer, server) for edge in edges for balancer in BALANCERS for server in SERVERS]
              + [(first, second, balancer, server) for first, second in (CDNS, CDNS[::-1])  # two CDNs (B7 round 5)
                 for balancer in BALANCERS for server in SERVERS])
    joined = {", ".join(chain): [header for name in chain for header in one[name]] for chain in chains}
    return dict({"nothing": []}, **one, **joined)


def upload(path, status=204, front=(), language=KEPT, agent=KEPT, host=KEPT, ja4=False, arrived=True, names=()):
    url = (doctor_public.SITE_ORIGIN.format(domain=DOMAIN) if path else PUBLIC) + PREFIX + "/collect"
    sent = {"accept-language": "en-x-doctor", "user-agent": "agentcake-doctor/0.0.0", "origin": "https://" + DOMAIN,
            "host": doctor_public.urlsplit(url).netloc}
    arriving = (("accept-language", language), ("user-agent", agent), ("host", host), ("origin", KEPT))
    came = [[name, sent[name] if value is KEPT else value] for name, value in arriving if value != REMOVED]
    arrival = {"headers": came, "names": [name for name, _ in came] + list(names), "ip_hash": "0"}
    if ja4:
        arrival["ja4"] = doctor_selfcheck.made_up_value()[:doctor_selfcheck.sizes()["max_chars"]["ja4"]]
    exchange = Exchange(Answer(status, list(front), b""), None, None)
    return doctor_selfcheck.Upload(url, sent, exchange, arrival if arrived else None)


def cdn_addresses():
    """{label: an address in that CDN's first range} for each CDN of the bundled lists."""
    return {spec["label"]: str(ipaddress.ip_network(spec["v4"][0]).network_address + 1)
            for spec in lists.current().raw_ranges() if spec["kind"] == "cdn"}


def upload_lines():
    for (c, path), (name, front) in itertools.product(ROUTES, fronts().items()):
        for language, agent, host in itertools.product(LANGUAGES, AGENTS, HOSTS):
            yield from doctor_selfcheck.upload_lines(c, upload(path, front=front, language=language, agent=agent,
                                                            host=host), path)
        yield from doctor_selfcheck.upload_lines(c, upload(path, 504, front, ja4=True), path)
        for status in (204, 403, 404, 405, 413, 502, 503, 504):
            yield from doctor_selfcheck.upload_lines(c, upload(path, status, front, arrived=False), path)
        for error in UNANSWERED:
            made = upload(path, language=REMOVED, agent=AGENTS[2], host=HOSTS[1], ja4=True, names=dict(front))
            yield from doctor_selfcheck.upload_lines(c, made._replace(exchange=Exchange(None, error, None)), path)
    failed = Exchange(None, ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"), None)
    yield from doctor_selfcheck.upload_lines(SUBDOMAIN, upload(False, arrived=False)._replace(exchange=failed), False)


def other_lines():
    for (c, path), (label, _), (name, front) in itertools.product(ROUTES, cdn_addresses().items(), fronts().items()):
        values = doctor_public.fix_values(c, PUBLIC if not path else "https://" + DOMAIN)
        found = doctor_platforms.identify(front)
        for settings in (c, dict(c, trust_lb=False), dict(c, proxy_hops=2)):
            values = doctor_public.fix_values(settings, PUBLIC if not path else "https://" + DOMAIN)
            yield doctor_selfcheck.address_check(settings, {"ip_hash": "0", "ip_class": CDN, CDN: label}, found, path,
                                              values)
            yield doctor_selfcheck.address_check(settings, {}, found, path, values)
    values = doctor_public.fix_values(SUBDOMAIN, PUBLIC)
    many = [f"{prefix}{number}" for prefix in ("192.0.2.", "198.51.100.") for number in range(1, 26)][:49]
    yield doctor_public.dns_check(FakeNet(None, {"cake.example.com": many}, {}), "cake.example.com", 443, values)[0]
    for address in cdn_addresses().values():
        yield doctor_public.dns_check(FakeNet(None, {"cake.example.com": [address]}, {}), "cake.example.com", 443,
                                      values)[0]
    for message in ("nodename nor servname provided, or not known", "Name or service not known"):
        class NoRecord:
            @staticmethod
            def resolve(host, port, message=message):
                raise socket.gaierror(socket.EAI_NONAME, message)
        yield doctor_public.dns_check(NoRecord, "cake.example.com", 443, values)[0]
        dotted = doctor_public.fix_values(dict(SUBDOMAIN, public_url="https://cake.example.com."),
                                          "https://cake.example.com.")  # an absolute name, as public_url accepts it
        yield doctor_public.dns_check(NoRecord, "cake.example.com.", 443, dotted)[0]
    mismatch = ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")
    mismatch.verify_message = "Hostname mismatch, certificate is not valid for 'cake.example.com'."
    mismatch.reason = "CERTIFICATE_VERIFY_FAILED"
    alert = ssl.SSLError(1, "[SSL: TLSV1_ALERT_INTERNAL_ERROR] tlsv1 alert internal error")
    alert.reason = "TLSV1_ALERT_INTERNAL_ERROR"
    for error in (mismatch, alert, DATES, WINSOCK, ConnectionRefusedError(errno.ECONNREFUSED, "Connection refused"),
                  OSError(errno.EHOSTUNREACH, "No route to host"), TimeoutError("timed out")):
        yield doctor_public.certificate_check(PUBLIC + PREFIX, Exchange(None, error, None), values)
    plain = Exchange(Answer(200, [], b""), None, None)
    yield doctor_public.certificate_check("http://cake.example.com" + PREFIX, plain, values)
    for status in (502, 503, 404, 200):
        yield doctor_public.this_check(SUBDOMAIN, PUBLIC + PREFIX + "/cake.js", Answer(status, [], b""), values)
    other = [("Access-Control-Allow-Origin", "https://other.example.net")]
    eight = [("Access-Control-Allow-Origin", " ".join(f"https://site{n}.example.com" for n in range(8)))]
    joined = [("Access-Control-Allow-Origin", ",".join(f"https://site{n}.example.com" for n in range(120)))]
    for front in (other, eight, joined, other + [("Access-Control-Allow-Origin", "*")]):
        for preflight in (Answer(403, front, b""), Answer(204, front, b""), None):
            made = upload(False, front=front)
            yield from doctor_public.cors_checks("https://" + DOMAIN, Exchange(preflight, None, None), made)
    no_origin = upload(False)
    no_origin.arrival["names"].remove("origin")
    unanswered = no_origin._replace(exchange=Exchange(None, TimeoutError("timed out"), None), arrival=None)
    for made in (no_origin, unanswered, None):  # None: never sent
        yield from doctor_public.cors_checks("https://" + DOMAIN, Exchange(Answer(204, other, b""), None, None), made)
    for c in (SUBDOMAIN, PATH):
        for state in ({"sessions": 98765, "cdn": 12345, "misconfigured": True}, None, {"sessions": 0}):
            yield doctor_public.visitors_check(c, {doctor_public.ADDRESS_CHECK: state} if state is not None else {})


class EveryLine(unittest.TestCase):
    def test_every_line_is_at_most_5_sentences_and_54_words_as_printed(self):
        over, seen = [], 0
        for check, verdict, info in itertools.chain(upload_lines(), other_lines()):
            seen += 1
            line = printed(check, verdict, info)
            if sentences(line) > MAX_SENTENCES or len(line.split()) > MAX_WORDS:
                over.append(f"{sentences(line)}/{len(line.split())} {line}")
        self.assertGreater(seen, 5000)
        self.assertEqual(sorted(set(over))[:8], [], f"{len(set(over))} lines over the rule")


class OneProblemALine(unittest.TestCase):
    def test_each_problem_of_the_self_check_is_a_line_of_its_own(self):
        """Headers that came changed, an answer cake.js sends the upload again on, a made-up X-Cake-JA4 taken."""
        made = upload(False, 504, [("Server", "Caddy")], language=REMOVED, ja4=True)
        lines = doctor_selfcheck.upload_lines(SUBDOMAIN, made, False)
        through, ja4 = text("doctor_public_through", platforms="Caddy"), "X-Cake-JA4"
        self.assertEqual(lines[:3], [(text("doctor_public_upload"), False, info) for info in (
            text("doctor_public_upload_changed", changes=text("doctor_public_removed", header="Accept-Language"),
                 through=through, fix=text("doctor_public_fix_language", host="cake.example.com", prefix=PREFIX)),
            text("doctor_public_upload_retried", url=made.url, status=504, through=through),
            text("doctor_public_made_up", header=ja4, fix=text("doctor_public_made_up_fix", header=ja4)))])
        self.assertEqual(lines[3][0], text("doctor_public_address"))

    def test_cors_says_each_answer_that_does_not_allow_the_website_on_a_line_of_its_own(self):
        none, origin, name = text("doctor_public_cors_none"), "https://" + DOMAIN, text("doctor_public_cors")
        lines = doctor_public.cors_checks(origin, Exchange(Answer(404, [], b""), None, None), upload(False))
        options = text("doctor_public_cors_options", status=404, allow=none)
        self.assertEqual(lines, [(name, "warn", text("doctor_public_cors_preflight", problem=options)),
                                 (name, False, text("doctor_public_cors_bad", origin=origin,
                                                    problem=text("doctor_public_cors_upload", allow=none)))])

    def test_the_cloudfront_line_with_all_three_headers_changed_is_at_most_5_sentences(self):
        made = upload(True, front=[("X-Amz-Cf-Id", "x")], language=REMOVED, agent="Amazon CloudFront",
                      host="origin.example.com")
        check, verdict, info = doctor_selfcheck.upload_lines(PATH, made, True)[0]
        self.assertTrue(info.endswith(text("doctor_public_fix_cloudfront", host=DOMAIN, prefix=PREFIX)), info)
        self.assertLessEqual(sentences(printed(check, verdict, info)), MAX_SENTENCES)


    def test_a_chain_is_named_in_full_when_that_takes_fewer_words(self):
        """Codex review, B7 round 6, item 8: CloudFront, Azure Front Door, Fly.io and nginx, with all three headers
        changed: "and 2 more" in place of the last two names took a word more, and the line 55 words."""
        front = [("X-Amz-Cf-Id", "x"), ("X-Azure-Ref", "x"), ("Fly-Request-Id", "x"), ("Server", "nginx")]
        for c, path in ROUTES:
            made = upload(path, front=front, language=LANGUAGES[3], agent="Amazon CloudFront", host="origin.example")
            for check, verdict, info in doctor_selfcheck.upload_lines(c, made, path):
                with self.subTest(path=path, check=check):
                    self.assertLessEqual(len(printed(check, verdict, info).split()), MAX_WORDS, info)


class LongValues(unittest.TestCase):
    def changed(self, agent):
        made = upload(False, front=[("Server", "nginx")], agent=agent)
        return doctor_selfcheck.upload_lines(SUBDOMAIN, made, False)[0][2]

    def test_a_long_user_agent_is_cut_at_doctor_jsons_length_and_words_and_ends_with_an_ellipsis(self):
        """Cut at shown_chars (40), then at shown_words (3): what is left is the start of the value, then "…"."""
        doctor = doctor_selfcheck.load("data/doctor.json")
        kept = " ".join(MAC[:doctor["shown_chars"]["User-Agent"]].split()[:doctor["shown_words"]])
        cut = text("doctor_public_cut", value=kept)
        self.assertIn(text("doctor_public_replaced", header="User-Agent", value=cut), self.changed(MAC))
        self.assertNotIn("Mac OS X", self.changed(MAC))
        whole = "a" * doctor["shown_chars"]["User-Agent"]  # at the limit, in one word: shown whole
        self.assertIn(text("doctor_public_replaced", header="User-Agent", value=whole), self.changed(whole))

    def test_the_lengths_come_from_the_data_file(self):
        real = doctor_selfcheck.load
        for limits, kept in (({"shown_chars": {"User-Agent": 11}}, "Mozilla/5.0"),
                             ({"shown_words": 1}, "Mozilla/5.0")):
            data = dict(real("data/doctor.json"), **limits)
            with mock.patch.object(doctor_selfcheck, "load",
                                   lambda name, data=data: data if name == "data/doctor.json" else real(name)):
                info = self.changed(MAC)
            with self.subTest(limits=limits):
                self.assertIn(text("doctor_public_replaced", header="User-Agent",
                                   value=text("doctor_public_cut", value=kept)), info)

    def test_a_value_with_full_stops_of_its_own_is_cut_before_the_first(self):
        """A User-Agent such as "Relay/1 (US east 1. EU west 2. Pool A)": a sentence of its own would count as one of
        the line's, so the value is printed up to its first full stop, and to data/doctor.json's shown_words."""
        info = self.changed(RELAY)
        self.assertIn(text("doctor_public_replaced", header="User-Agent",
                           value=text("doctor_public_cut", value="Relay/1 (US east")), info)
        self.assertNotIn("EU west", info)

    def test_a_certificate_outside_its_dates_says_to_check_the_clock(self):
        """Not valid yet, or expired (OpenSSL's 9 and 10): the clock, then the renewal, not the DNS record or ports."""
        info = doctor_public.certificate_check(PUBLIC + PREFIX, Exchange(None, DATES, None),
                                               doctor_public.fix_values(SUBDOMAIN, PUBLIC))[2]
        self.assertIn(text("doctor_public_cert_dates_hint", host="cake.example.com"), info)
        self.assertNotIn("ports 80 and 443", info)
        self.assertNotIn("renew the certificate in time", info)  # nothing says Caddy's renewal failed (B7 round 5)

    def test_many_addresses_are_named_three_and_counted(self):
        many = [f"192.0.2.{number}" for number in range(1, 50)]
        info = doctor_public.dns_check(FakeNet(None, {"cake.example.com": many}, {}), "cake.example.com", 443,
                                       doctor_public.fix_values(SUBDOMAIN, PUBLIC))[0][2]
        shown = doctor_public.load("data/doctor.json")["shown_addresses"]
        self.assertEqual(info, text("doctor_public_dns_info", host="cake.example.com", addresses=text(
            "doctor_public_dns_more", addresses=", ".join(many[:shown]), count=len(many) - shown)))

    def test_a_certificate_error_ending_with_a_full_stop_gets_no_second_one(self):
        mismatch = ssl.SSLCertVerificationError(1, "certificate verify failed")
        mismatch.verify_message, mismatch.reason = "Hostname mismatch, certificate is not valid for 'x'.", "x"
        info = doctor_public.certificate_check(PUBLIC + PREFIX, Exchange(None, mismatch, None),
                                               doctor_public.fix_values(SUBDOMAIN, PUBLIC))[2]
        self.assertTrue(info.startswith("Hostname mismatch, certificate is not valid for 'x'. "), info)


if __name__ == "__main__":
    unittest.main()
