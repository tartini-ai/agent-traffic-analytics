"""A line in a site's own log format is read as the web server wrote it, or not at all.

    python3 -I -m unittest discover -s tests -p test_log_random_formats.py -v      (from the AgentCake folder)

Random formats (agentcake/log_templates.py, log_patterns.py), and in each random lines a server would write: the
visitor's own texts hold the format's separators, quotes, times, statuses and addresses, escaped as nginx (in each of
its three ways) or Apache escapes them. In others a visitor forges the rest of a line, with another address. The seed is
fixed, so every run reads the same lines; misread() and misattributed() take another seed and more formats.
"""
import os
import random
import sys
import time
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
import long_input  # noqa: E402
from agentcake import log_formats, log_patterns, log_templates  # noqa: E402
from agentcake.log_templates import MARKED_QUERY, PROTOCOL  # noqa: E402

SEED, FORMATS, LINES = 69, 400, 6
TIME = "20/Dec/2026:04:16:42 +0000"
FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:146.0) Gecko/20100101 Firefox/146.0"
BETWEEN = (" ", " ", " ", '" "', '" "', '"', ' "', '" ', " - ", " | ", "|", ",", '","', "\t", " [", "] ", "] [", ":",
           ";", "; ", "/", " x=", ' y="', "\t", "] \"", " (", ") ", "=")
THROUGHOUT = (" ", '" "', "|", " | ", "\t", ",", '","')  # one separator for the whole format, as most have
PIECES = (" ", " ", " ", "a", "b c", "Mozilla/5.0", "200", " 200 ", " 404 ", "192.0.2.5", " 192.0.2.5 ", f" [{TIME}] ",
          TIME, "|", " | ", ",", ";", "; ", "[", "]", "] [", '"', '" "', '""', "\\", "\t", "-", " - ", "/", "?", ":",
          "http://x/", "GET / HTTP/1.1", "x=", ' y="', "1797740202.500", "\u00e9", "\u00a0", "(", ")", "=", "\\x22",
          "shop.example", "35", "0.002", "HTTP/1.1")
# What a visitor fills in, and what the server does: some of its values, or (words) also any word without a space
VISITORS = ("http_user_agent", "http_referer", "remote_user", "http_x_forwarded_for", "http_accept_language",
            "upstream_addr", "sent_http_content_type", "http_signature", "request", "uri", "http_cookie")
SERVERS = {
    "remote_addr": ("192.0.2.1", "2001:db8::7", "fe80::1%en0", "::ffff:192.0.2.9"),
    "realip_remote_addr": ("198.51.100.9", "2001:db8::9"), "time_local": (TIME,), "msec": ("1797740202.500",),
    "time_iso8601": ("2026-12-20T04:16:42+00:00",), "status": ("200", "404", "000"),
    "body_bytes_sent": ("0", "35", "249497"), "request_time": ("0.002", "-1"), "server_port": ("443", "8080", ""),
    "request_method": ("GET", "POST", "M-SEARCH"), "scheme": ("http", "https"), "request_id": ("0a1b2c",),
    "server_protocol": ("HTTP/1.1", "HTTP/2.0", "HTTP/1.1 "), "server_name": ("shop.example",)}
WORDS = {"http_host": ("shop.example", "shop.example:8080", "[2001:db8::1]:80", "-"),
         "host": ("shop.example", "[2001:db8::1]"), "args": ("-", "a=1", "u=https://x/?y"),
         "request_uri": ("/", "/a?b=1", "/a|b", "/http://x/", "/a:80/x", "?b=1", "-", "*")}
# What may stand right after another variable, with nothing between them
BEHIND = {"uri": {"is_args}${args": ("-", "?a=1", "?u=https://x/?y"), "is_args}${args_for_log": ("", "?a=1", "?a=b c"),
                  "query_suffix": ("", "?a=*** -")},
          "server_protocol": {"http3": ("", "h3")}}
JOINED = {name: values for behind in BEHIND.values() for name, values in behind.items()}
SENT = {*VISITORS, *WORDS, "request_method", "server_protocol"}  # what a visitor writes, if need be against HTTP
FORGED = "198.51.100.7"
ESCAPES = ("default", "apache", "json", "none")
SERVED, OLDEST, REFUSED = "served", "HTTP/0.9, without headers", "its request line refused"


def written(rng, name, request):
    """A value of the variable name, before the server escapes it, as real ones have them for such a request: only one
    without headers has no protocol. A header's has no space around it (RFC 9110 5.5)."""
    if request != SERVED and (name.startswith("http_") or name == "remote_user"):
        return "-"
    if request != SERVED and name == "server_protocol":
        return rng.choice(("-", "")) if request == REFUSED else "-"
    if request == REFUSED and name in (*WORDS, *JOINED, "request_method", "uri"):
        return "" if name in JOINED and "-" not in JOINED[name] else "-"
    if name in SERVERS or name in JOINED:
        return rng.choice(SERVERS.get(name) or JOINED[name])
    if name in WORDS:
        made_up = [piece for piece in rng.choices(PIECES, k=rng.randrange(1, 5)) if not set(piece) & set(" \t/")]
        return rng.choice(WORDS[name]) if rng.random() < 0.6 else (
            ("/" if name == "request_uri" else "") + ("".join(made_up) or "w"))
    text = rng.choice(("-", "curl/8.5.0", FIREFOX)) if rng.random() < 0.4 else "".join(
        rng.choices(PIECES, k=rng.randrange(0, 7)))
    if name == "request" and request != SERVED:
        text = text.strip().removesuffix("HTTP/1.1")  # read as the $server_protocol that has none, right after it
    return "/" + text if name == "uri" else text if name == "remote_user" else text.strip() or "-"


def escaped(value, escape):
    """value as the server's log has it: nginx writes \\x22 (ngx_http_log_escape), Apache and nginx's escape=json \\"
    (ap_escape_logitem, ngx_escape_json), escape=none the value itself; those two nothing where there is none."""
    if escape in ("json", "none") and value == "-":
        return ""
    if escape == "none":
        return value
    short = {'"': '\\"', "\\": "\\\\", "\t": "\\t"}
    if escape == "json":
        return "".join(short.get(character, character) for character in value)
    return "".join(chr(byte) if 32 <= byte <= 126 and chr(byte) not in '"\\'
                   else short.get(chr(byte), f"\\x{byte:02X}") if escape == "apache" else f"\\x{byte:02X}"
                   for byte in value.encode())


def a_format(rng):
    """(a format string of nginx, its variables in order)."""
    names = ["remote_addr", rng.choice(("time_local", "msec", "time_iso8601")), "status", "http_user_agent"]
    names += rng.choice((["request"], ["request_method", "request_uri"], ["request_method", "host", "request_uri"]))
    names += rng.choices((*VISITORS, *SERVERS, *WORDS), k=rng.randrange(0, 7))
    rng.shuffle(names)
    for before, behind in BEHIND.items():
        if before in names and rng.random() < 0.5:
            names.insert(names.index(before) + 1, rng.choice(list(behind)))
    if rng.random() < 0.5:
        one = rng.choice(THROUGHOUT)
        edge = '"' if '"' in one else ""
        texts = [edge, *[one] * (len(names) - 1), edge]
    else:
        texts = [rng.choice(("", "", '"', "[", "x ")), *(rng.choice(BETWEEN) for _ in names[1:]),
                 rng.choice(("", "", '"', "]", " ", "/"))]
        at = names.index("request_uri") if "request_uri" in names else 0
        if at and names[at - 1] in ("host", "http_host", "server_name") and rng.random() < 0.7:
            texts[at] = ""  # $host$request_uri: one address
    texts = ["" if name in JOINED else text for text, name in zip(texts, (*names, None))]
    return "".join(text + "${" + name + "}" for text, name in zip(texts, names)) + texts[-1], names


def misread(seed, formats):
    """(lines read, lines not read, the first values read otherwise than written)."""
    rng, read, unread, wrong = random.Random(seed), 0, 0, []
    for _ in range(formats):
        (given, names), escape = a_format(rng), rng.choice(ESCAPES)
        template = log_templates.nginx(given if escape in ("default", "apache") else as_directive(given, escape))
        reader, fields = log_patterns.Reader(template), template.fields
        for _ in range(LINES):
            request = rng.choices((SERVED, OLDEST, REFUSED), (8, 1, 1))[0]
            values = [written(rng, name, request) for name in names]
            for at, (name, behind) in enumerate(zip(names, names[1:])):
                if name == "uri" and behind in BEHIND["uri"] or name in ("host", "http_host"):
                    values[at] = values[at].replace("?", "")  # a path's %3F, decoded, is read as the query's; a host
                    #                                           has no ? (RFC 3986 3.2)
            values = [escaped(value, escape) for value in values]
            line = "".join(field.before + value for field, value in zip(fields, values, strict=True)) + template.tail
            found = reader.read(line)
            read, unread = read + (found is not None), unread + (found is None)
            wrong += [(escape, given, line, names[at], values[at], text) for at, text in (found or {}).items()
                      if text != values[at] and not (fields[at].role == PROTOCOL and text.strip() == values[at].strip())
                      and not (fields[at].role == MARKED_QUERY and {text, values[at]} == {"", "-"})]
    return read, unread, wrong[:5]


def misattributed(seed, formats):
    """(lines read, the first whose address is read otherwise than written): in each a visitor wrote the rest of
    another line, with another address, into a field before the address, and any text into half of the others."""
    rng, read, wrong = random.Random(seed), 0, []
    for _ in range(formats):
        (given, names), escape = a_format(rng), rng.choice(ESCAPES)
        own = log_formats.from_nginx(given if escape in ("default", "apache") else as_directive(given, escape))
        fields, sent = own.template.fields, [at for at, name in enumerate(names) if name in SENT]
        address = names.index("remote_addr")
        before, behind = [at for at in sent if at < address], [at for at in sent if at > address]
        for _ in range(LINES if before and behind else 0):
            values = {name: "".join(rng.choices(PIECES, k=rng.randrange(0, 5))) if name in SENT and rng.random() < 0.5
                      else written(rng, name, SERVED) for name in names}
            other = {name: written(rng, name, SERVED) for name in names} | {"remote_addr": FORGED}
            into, until = rng.choice(before), rng.choice(behind)  # the other line's last value holds this one's rest
            values[names[into]] = "x" + "".join(
                fields[at].before + other[names[at]] for at in range(into + 1, until + 1))
            line = "".join(field.before + escaped(values[name], escape)
                           for field, name in zip(fields, names, strict=True)) + own.template.tail
            record = own.parse(line)
            read += record is not None
            wrong += [(escape, given, line, record.ip)] if record and record.ip != values["remote_addr"] else []
    return read, wrong[:5]


def as_directive(given, escape):
    return f"log_format own escape={escape} '" + given.replace("\\", "\\\\").replace("'", "\\'") + "';"


class RandomFormats(unittest.TestCase):
    def test_no_value_is_read_otherwise_than_written(self):
        read, unread, wrong = misread(SEED, FORMATS)
        self.assertEqual(wrong, [], "(escape, format, line, variable, written, read)")
        self.assertGreater(read, 5 * unread, "most lines are read: only a line with two ways to split is not")

    def test_no_visitor_gives_a_line_another_address(self):
        read, wrong = misattributed(SEED, FORMATS)
        self.assertEqual(wrong, [], "(escape, format, line, the address read)")
        self.assertGreater(read, FORMATS // 10, "lines are read, where the server's escapes or quotes leave one way")

    def test_hostile_texts_are_read_or_refused_in_bounded_time_on_long_input(self):
        """Log lines hold what visitors send, so every separator of a format may come in a value, over and over."""
        quoted = log_formats.from_nginx('$remote_addr - $remote_user [$time_local] "$request" $status "$http_referer" '
                                        '"$http_user_agent" $request_length [$proxy_host] $upstream_addr $request_id')
        barred = log_formats.from_nginx("$remote_addr|$msec|$request|$status|$http_referer|$http_user_agent")
        for text in ("x ", " [", "\\x22 ", "\\", " ", "|", "|200|", f"[{TIME}] ", '" "', "] ", ", ", " - ", "a"):
            long = long_input.repeated(text, 200_000)
            for at in range(3):
                user, request, agent = (long if place == at else short
                                        for place, short in enumerate(("-", "GET / HTTP/1.1", "x")))
                for log_format, line in (
                        (quoted, f'192.0.2.1 - {user} [{TIME}] "{request}" 200 "-" "{agent}" 35 [a] 192.0.2.9:80 0a'),
                        (barred, f"192.0.2.1|1797740202.500|{request}|200|{user}|{agent}")):
                    started = time.process_time()
                    log_format.parse(line)
                    log_format.parse(line[:-1])
                    self.assertLess(time.process_time() - started, 2 * long_input.LONG_INPUT_S, (text, at, line[:60]))


if __name__ == "__main__":
    unittest.main()
