"""Log lines that are legal but rare: agentcake/log_formats.py reads what the web server wrote, as the standards allow.

    python3 -I -m unittest discover -s tests -p test_log_rare_lines.py -v      (from the AgentCake folder)

A request line is read as RFC 9112 3 lets a recipient read one: the method is a token (RFC 9110 5.6.2), the last word is
the protocol, and what stands between them, spaces and all, is the target, in any of its four forms. A user name may
hold spaces, quotes and brackets (RFC 7617). Each line here is one that a web server wrote (nginx 1.18.0 and 1.30.9,
Apache 2.4.66, Caddy 2.11.9), with the address replaced by one of the documentation ranges. A line that could be read
in two ways is not read, so that no visitor can write another host or time into the site's log.
"""
import json
import os
import sys
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from agentcake import log_formats  # noqa: E402
from agentcake.datafiles import load  # noqa: E402

SPEC = load("data/logs.json")
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0"
AT = "20/Dec/2026:04:16:42 +0000"  # 1797740202000
AT_MS = 1797740202000


def combined(request='GET / HTTP/1.1', user="-", ident="-", address="192.0.2.1", status=200, agent=FIREFOX, at=AT):
    return f'{address} {ident} {user} [{at}] "{request}" {status} 153 "-" "{agent}"'


def read(line, name="combined"):
    return log_formats.named(name).parse(line)


def request_of(line):
    record = read(line)
    return None if record is None else (record.method, record.target, record.protocol)


class RequestLines(unittest.TestCase):
    def check(self, cases):
        for request, expected in cases.items():
            with self.subTest(request=request):
                self.assertEqual(request_of(combined(request)), expected)

    def test_the_four_forms_of_a_target(self):
        """RFC 9112 3.2: origin, absolute, authority and asterisk form."""
        self.check({
            "GET /a?b=c HTTP/1.1": ("GET", "/a?b=c", "HTTP/1.1"),
            "GET http://shop.example/a?b=c HTTP/1.1": ("GET", "http://shop.example/a?b=c", "HTTP/1.1"),
            "GET HTTP://SHOP.EXAMPLE/a HTTP/1.1": ("GET", "HTTP://SHOP.EXAMPLE/a", "HTTP/1.1"),
            "CONNECT shop.example:443 HTTP/1.1": ("CONNECT", "shop.example:443", "HTTP/1.1"),
            "CONNECT [2001:db8::1]:443 HTTP/1.1": ("CONNECT", "[2001:db8::1]:443", "HTTP/1.1"),
            "OPTIONS * HTTP/1.1": ("OPTIONS", "*", "HTTP/1.1"),
            "PRI * HTTP/2.0": ("PRI", "*", "HTTP/2.0")})

    def test_every_version_of_http_and_a_request_without_one(self):
        self.check({f"GET / HTTP/{version}": ("GET", "/", f"HTTP/{version}")
                    for version in ("1.0", "1.1", "1.2", "2", "2.0", "3", "3.0")})
        self.check({"GET /": ("GET", "/", None),  # HTTP/0.9, as nginx logs it
                    "GET / http/1.1": ("GET", "/", "http/1.1")})  # Apache with HttpProtocolOptions Unsafe answers 200

    def test_a_method_is_any_token(self):
        """RFC 9110 9.1 and 5.6.2; methods are case-sensitive, so get is another method than GET."""
        self.check({"M-SEARCH * HTTP/1.1": ("M-SEARCH", "*", "HTTP/1.1"),
                    "VERSION-CONTROL /dav/x HTTP/1.1": ("VERSION-CONTROL", "/dav/x", "HTTP/1.1"),
                    "A!#$%&'*+-.^_`|~9z /token HTTP/1.1": ("A!#$%&'*+-.^_`|~9z", "/token", "HTTP/1.1"),
                    "123 /digits HTTP/1.1": ("123", "/digits", "HTTP/1.1"),
                    "get /lower HTTP/1.1": ("get", "/lower", "HTTP/1.1")})

    def test_spaces_between_and_after_the_words_as_nginx_serves_and_logs_them(self):
        """nginx answers a request line with more than one space between its words, or a space after the last, and logs
        it as it came; RFC 9112 3 lets a recipient take any run of SP, HTAB, VT, FF or CR as one."""
        self.check({"GET  /two-spaces  HTTP/1.1": ("GET", "/two-spaces", "HTTP/1.1"),
                    "GET /space-at-end HTTP/1.1 ": ("GET", "/space-at-end", "HTTP/1.1"),
                    "GET\\x09/tabs\\x09HTTP/1.1": ("GET", "/tabs", "HTTP/1.1"),
                    "GET /no-version ": ("GET", "/no-version", None)})

    def test_a_space_in_the_target_as_nginx_before_1_21_serves_it(self):
        """nginx 1.18 (Ubuntu 22.04) serves it; Apache logs the request it refused without its protocol."""
        self.check({"GET /a b?q=c d HTTP/1.1": ("GET", "/a b?q=c d", "HTTP/1.1"),
                    "GET /a b": ("GET", "/a b", None)})

    def test_a_character_that_is_no_ascii_space_is_part_of_the_target(self):
        self.check({"GET /a\\xC2\\xA0b HTTP/1.1": ("GET", "/a\u00a0b", "HTTP/1.1"),
                    "GET /a\\xE3\\x80\\x80b HTTP/1.1": ("GET", "/a\u3000b", "HTTP/1.1")})

    def test_what_is_no_request_line_keeps_the_record_without_one(self):
        """The line still has its time, address, status and User-Agent: it counts as another line, not as unreadable."""
        for request in ("", "-", "\\x16\\x03\\x01\\x00\\xC8", "\\x04\\x01\\x00P", "GET", "@@@ /x HTTP/1.1",
                        "GET/x HTTP/1.1", " "):
            with self.subTest(request=request):
                record = read(combined(request, status=400, agent="-"))
                self.assertIsNotNone(record)
                self.assertEqual((record.method, record.target, record.protocol), (None, None, None))
                self.assertEqual((record.ip, record.t_ms, record.status, record.headers), ("192.0.2.1", AT_MS, 400, {}))

    def test_the_same_request_lines_in_every_format_that_logs_one(self):
        nginx = '192.0.2.1 [1797740202.123] "{}" 200 https "shop.example" "UA"' + ' "-"' * 9 + ' sec_purpose="-"'
        apache = '192.0.2.1 [1797740202123] "{}" 200 "shop.example" "UA"' + ' "-"' * 9 + ' sec_purpose="-"'
        for name, line in (("nginx-agentcake-2", nginx), ("apache-agentcake-2", apache)):
            for request, expected in (("M-SEARCH * HTTP/1.1", ("M-SEARCH", "*", "HTTP/1.1")),
                                      ("GET  /two-spaces  HTTP/1.1 ", ("GET", "/two-spaces", "HTTP/1.1")),
                                      ("GET /a b HTTP/1.1", ("GET", "/a b", "HTTP/1.1"))):
                with self.subTest(format=name, request=request):
                    record = read(line.format(request), name)
                    self.assertEqual((record.method, record.target, record.protocol), expected)
                    self.assertEqual((record.host, record.headers), ("shop.example", {"user-agent": "UA"}))


class UserNames(unittest.TestCase):
    """nginx logs the user name of any Authorization: Basic header, also where no login is asked for; Apache one that
    logged in. RFC 7617 2: a user name holds anything but a colon and control characters."""

    def test_a_user_name_with_spaces_quotes_brackets_or_other_letters(self):
        for user in ("john doe", "john \\x22jd\\x22 doe", 'john \\"jd\\" doe', "a [b] c", "jos\\xC3\\xA9 \\xC3\\xB1",
                     "a [12/Nov/2026", "x - y", "user ", " user", "a [20/Dec/2026:04:16:42 +0000] b", '""'):
            with self.subTest(user=user):
                record = read(combined("GET /private/ HTTP/1.1", user=user))
                self.assertIsNotNone(record)
                self.assertEqual((record.ip, record.t_ms, record.target, record.status, record.headers["user-agent"]),
                                 ("192.0.2.1", AT_MS, "/private/", 200, FIREFOX))

    def test_an_identity_before_the_user_name(self):
        """Apache's %l with mod_ident (RFC 1413): nginx always writes a - there."""
        for ident, user in (("alice", "-"), ("alice", "john doe"), ("UNIX user", "-")):
            with self.subTest(ident=ident, user=user):
                record = read(combined("GET /x HTTP/1.1", ident=ident, user=user))
                self.assertEqual((record.ip, record.t_ms, record.target), ("192.0.2.1", AT_MS, "/x"))

    def test_the_format_is_still_detected_in_a_log_of_logged_in_users(self):
        self.assertEqual(log_formats.detect([combined(user="john doe")] * 3).name, "combined")

    def test_a_user_name_cannot_write_a_request_of_its_own(self):
        """A quote in a value is escaped, so nothing a visitor sends ends a field: the request read is the one the
        server logged, at the time the server logged it."""
        forged = 'x [01/Jan/2020:00:00:00 +0000] \\x22GET /forged HTTP/1.1\\x22 200 1 \\x22-\\x22 \\x22UA\\x22'
        record = read(combined("GET /real HTTP/1.1", user=forged))
        self.assertEqual((record.t_ms, record.target, record.headers["user-agent"]), (AT_MS, "/real", FIREFOX))


class Addresses(unittest.TestCase):
    def test_every_form_of_an_address_a_server_logs(self):
        """Apache writes a link-local client's zone (RFC 4007 11) since APR 1.7."""
        for address in ("192.0.2.1", "2001:db8::7", "::ffff:192.0.2.7", "fe80::1", "fe80::1%en0", "fe80::1%12"):
            with self.subTest(address=address):
                record = read(combined(address=address))
                self.assertEqual(None if record is None else record.ip, address)

    def test_what_is_no_address_is_not_read(self):
        """A host name (HostnameLookups On) or a Unix socket: no address to match a visit by."""
        for address in ("host.example", "unix:", "-", "192.0.2.999", "fe80::1%", "192.0.2.1%en0"):
            with self.subTest(address=address):
                self.assertIsNone(read(combined(address=address)))


class LongLines(unittest.TestCase):
    """nginx takes 32 KB of headers by default and Apache 8,190 bytes of each, and either writes a byte it escapes as
    four: a legal request's line is far longer than 16,384 characters, the cap up to 0.6.8."""

    def test_a_line_with_the_headers_the_servers_take(self):
        long = {"accept-language": "en-" + "a" * 6000, "sec-ch-ua": "b" * 6000, "signature-input": "c" * 6000}
        names = ("accept-language", "sec-fetch-site", "sec-fetch-mode", "sec-fetch-dest", "sec-fetch-user",
                 "sec-ch-ua", "signature-agent", "signature-input", "signature")
        quoted = " ".join(f'"{long.get(name, "-")}"' for name in names)
        headers = f'"shop.example" "{FIREFOX}" {quoted} sec_purpose="-"'
        nginx = f'192.0.2.1 [1797740206.780] "GET / HTTP/1.1" 200 http {headers}'
        apache = f'192.0.2.1 [1797740206780] "GET / HTTP/1.1" 200 {headers}'
        for name, line in (("nginx-agentcake-2", nginx), ("apache-agentcake-2", apache)):
            with self.subTest(format=name):
                self.assertGreater(len(line), 16384)
                record = read(line, name)
                self.assertEqual(None if record is None else record.headers, dict(long, **{"user-agent": FIREFOX}))

    def test_a_user_agent_of_escaped_bytes(self):
        """8,000 bytes of Chinese, each byte as \\\\xHH: 32,000 characters."""
        agent = "蛋" * 2600
        escaped = "".join(f"\\x{byte:02X}" for byte in agent.encode())
        record = read(combined(agent=escaped))
        self.assertEqual(None if record is None else record.headers["user-agent"], agent)

    def test_a_json_line_of_caddy(self):
        entry = {"ts": 1797740202.5, "status": 200, "request": {
            "client_ip": "192.0.2.1", "proto": "HTTP/2.0", "method": "GET", "host": "shop.example", "uri": "/",
            "headers": {"User-Agent": [FIREFOX], "Cookie": ["REDACTED"], "X-Long": ["x" * 60000]}}}
        record = read(json.dumps(entry), "caddy-json")
        self.assertEqual(None if record is None else record.headers["user-agent"], FIREFOX)

    def test_a_json_line_nested_deeper_than_json_reads_is_not_read(self):
        """json raises RecursionError for it, not ValueError (tests/test_edge_api.py)."""
        for opening in ('{"a":', '{"a":' + "["):
            self.assertIsNone(read(opening + "[" * (SPEC["max_line_chars"] - 9), "caddy-json"))

    def test_a_line_of_any_content_is_read_or_refused_in_time_proportional_to_its_length(self):
        """Log lines hold what visitors send. None of these may take more than a moment, read or not."""
        size = 200_000
        hostile = ["x " * (size // 2), " [" * (size // 2), '\\x22 ' * (size // 5), "\\" * size, " " * size,
                   f"[{AT}] " * (size // 29), "\\xC3" * (size // 4), "a" * size]
        started = time.process_time()
        for text in hostile:
            for line in (combined(user=text), combined(request=text), combined(agent=text), text,
                         combined(user=text)[:-1], combined(request=text) + " x", combined(agent=text) + '"'):
                for name in SPEC["formats"]:
                    read(line, name)
        self.assertLess(time.process_time() - started, 60)  # some 350 lines, 4 patterns: seconds on any computer


class CaddyTimes(unittest.TestCase):
    """Every time_format of Caddy's log encoders (caddyserver.com/docs/caddyfile/directives/log) that says the moment:
    1797740202.5 s is 2026-12-20 04:16:42.5 UTC."""

    def line(self, ts):
        return json.dumps({"ts": ts, "status": 200, "request": {"client_ip": "192.0.2.1", "method": "GET", "uri": "/",
                                                                "proto": "HTTP/1.1", "headers": {}}})

    def test_every_time_format_that_names_a_moment(self):
        for name, ts, expected in (
                ("unix_seconds_float", 1797740202.5, 1797740202500),
                ("unix_milli_float", 1797740202500.123, 1797740202500),
                ("microseconds, which none of Caddy's formats is", 1797740202500123, 1797740202500),
                ("unix_nano", 1797740202500123456, 1797740202500),
                ("iso8601", "2026-12-19T22:16:42.500-0600", 1797740202500),
                ("rfc3339", "2026-12-20T04:16:42Z", 1797740202000),
                ("rfc3339_nano", "2026-12-20T04:16:42.500123456Z", 1797740202500),
                ("common_log", "19/Dec/2026:22:16:42 -0600", 1797740202000)):
            with self.subTest(time_format=name):
                record = read(self.line(ts), "caddy-json")
                self.assertEqual(None if record is None else record.t_ms, expected)

    def test_a_time_without_its_offset_names_no_moment(self):
        """wall, wall_milli and wall_nano write the server's local time without saying which zone that is."""
        for ts in ("2026/12/20 04:16:42", "2026/12/20 04:16:42.500", "2026-12-20T04:16:42"):
            self.assertIsNone(read(self.line(ts), "caddy-json"), ts)

    def test_a_number_that_is_no_time_is_not_read(self):
        for ts in (-1, 10 ** 30, 1e300):
            self.assertIsNone(read(self.line(ts), "caddy-json"), ts)

    def test_an_address_with_its_port_as_caddy_before_2_5_logs_it(self):
        for written, address in (("192.0.2.1:51234", "192.0.2.1"), ("[2001:db8::7]:51234", "2001:db8::7")):
            entry = json.loads(self.line(1797740202.5))
            del entry["request"]["client_ip"]
            entry["request"]["remote_addr"] = written
            record = read(json.dumps(entry), "caddy-json")
            self.assertEqual(None if record is None else record.ip, address)


class CaddyValues(unittest.TestCase):
    """A JSON line whose values are of another kind than Caddy's is no line of Caddy's, or lacks that value."""

    def entry(self, **changed):
        request = {"client_ip": "192.0.2.1", "method": "GET", "uri": "/", "proto": "HTTP/1.1", "headers": {}}
        return json.dumps({"ts": 1797740202.5, "status": 200, "request": dict(request, **changed.pop("request", {})),
                           **changed})

    def test_a_status_that_is_no_whole_number(self):
        self.assertEqual(read(self.entry(), "caddy-json").status, 200)
        for status in ("200", 200.5, True, None, [200]):
            self.assertIsNone(read(self.entry(status=status), "caddy-json"), status)

    def test_a_header_s_values_that_are_no_text(self):
        headers = {"User-Agent": ["Bot", 5, None, "(two)"], "Accept": 7, "Referer": None, "Accept-Language": [["de"]]}
        record = read(self.entry(request={"headers": headers}), "caddy-json")
        self.assertEqual(record.headers, {"user-agent": "Bot, (two)"})


class HeaderBytes(unittest.TestCase):
    """A header's bytes beyond ASCII are opaque (RFC 9110 5.5, obs-text): none may be lost on the way."""

    def test_bytes_that_are_no_utf_8_are_kept_apart(self):
        latin, utf = (read(combined(agent="Bot caf" + last)).headers["user-agent"] for last in ("\\xE9", "\\xC3\\xA9"))
        self.assertEqual(utf, "Bot café")
        self.assertEqual(latin.encode("utf-8", "surrogateescape"), b"Bot caf\xe9")


if __name__ == "__main__":
    unittest.main()
