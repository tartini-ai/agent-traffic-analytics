"""Web server access log formats: each described by the web server's own format string, compiled into a parser.

    named(name) -> LogFormat              a format data/logs.json names: the recommended ones, the ones they replace,
                                          combined, Caddy's JSON
    from_nginx(text) -> LogFormat         a site's own nginx log_format (the string, or the directive pasted whole)
    from_apache(text) -> LogFormat        a site's own Apache LogFormat (the string, or the directive pasted whole)
    detect(lines) -> LogFormat or None    the named format most of a log's first lines are in
    related(log_format) -> [LogFormat]    the named formats it replaces or is replaced by: one log can hold both
    logged_headers(name, missing) -> [name] or None   what an import that sent no list of them logged (before 0.6.5)

LogFormat.parse(line) gives a LogRecord or None: the time (epoch ms, log_times.py), the client's address, method,
request target, protocol, status, Host, scheme and every logged request header (lower-case name -> value). The Host is
the header as sent (nginx's $http_host, Apache's %{Host}i), the @authority a signature covers; the name the server gives
the host (nginx's $host, Apache's %V) only when a line has no header. nginx reads a variable's name in any case, and so
does from_nginx. nginx's and Apache's escapes (\\xHH, \\", \\\\, \\n...) and nginx's escape=json are undone, and their
"-" for an empty value is no value; a byte that is no UTF-8 stays itself (surrogateescape), as headers may hold any. A
line that is not in the format is None, never an error that repeats it: log lines hold visitors' addresses. A request
line is read as RFC 9112 3 lets a recipient read one (request_line()); one that cannot be read leaves a record without a
method, target and protocol, which is no page request. A path logged with its escapes undone ($uri, %U) is written with
them again, as a page's address has them. LogFormat.missing() lists the recommended fields (data/logs.json
"recommended") the format does not log, and LogFormat.headers_sent() the headers `logs import` sends (data/logs.json
"send_headers") that it logs, which the import tells AgentCake. A format string without what matching a line to a visit
needs (time, address, request, status, User-Agent) raises FormatError naming what it lacks.

Describing a format by the server's own format string and compiling that into a parser is the idea GoAccess uses
(github.com/allinurl/goaccess, MIT); no GoAccess code is used, this is written anew. log_templates.py reads the string
as its server does, and log_patterns.py makes the patterns of its lines.
"""
import functools
import ipaddress
import json
import re
from dataclasses import dataclass, field, replace
from typing import Optional
from urllib.parse import quote

from agentcake import log_templates
from agentcake.datafiles import load
from agentcake.edge_token import request_path
from agentcake.log_patterns import ONE_FORM, Reader
from agentcake.log_templates import HOST, MARKED_QUERY, PATH, PROTOCOL, QUERY, SERVER_NAME, TARGET
from agentcake.log_times import json_ms, line_ms
from agentcake.wording import text

SPEC = load("data/logs.json")
REQUIRED = ("time", "ip", "request", "status", "user-agent")  # what matching a line to a visit reads
TIME_ROLES = {"time_s", "time_ms", "time_sec", "time_us", "time_clf", "time_clf_bracketed", "time_iso"}
TOKEN = re.compile(r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+")  # protocol: a method (RFC 9110 9.1, tchar in 5.6.2: M-SEARCH)
VERSION = re.compile(r"HTTP/[0-9.]+", re.IGNORECASE)  # protocol: HTTP-version (RFC 9112 2.3); Apache can take http/1.1
SPACES = " \t\v\f\r"  # protocol: what may part a request line's words (RFC 9112 3)
# protocol: the marks browsers send as they are in a path (the URL standard's path percent-encode set leaves | so too,
# which Chromium writes as %7C); a %, a ?, a # and a \ in a path with its escapes undone were escapes
DECODED = "!$&'()*+,-./:;=@[]_~"
ESCAPE = re.compile(r"\\(?:x([0-9A-Fa-f]{2})|u([0-9A-Fa-f]{4})|(.))", re.S)
ESCAPED_CHARACTERS = {'"': b'"', "\\": b"\\", "/": b"/", "n": b"\n", "r": b"\r", "t": b"\t", "b": b"\b", "f": b"\f",
                      "v": b"\v"}  # nginx escape=json and Apache's ap_escape_logitem
HEX = 16  # protocol: \xHH and \uHHHH are hexadecimal


class FormatError(ValueError):
    """A format string without a field that matching needs; lacking: those fields' names."""

    def __init__(self, lacking):
        self.lacking = list(lacking)
        super().__init__(text("logs_format_lacks", fields=", ".join(self.lacking)))


@dataclass(frozen=True)
class LogRecord:
    t_ms: int
    ip: str
    method: Optional[str]
    target: Optional[str]
    protocol: Optional[str]
    status: Optional[int]
    host: Optional[str]
    scheme: Optional[str]
    headers: dict = field(default_factory=dict)

    @property
    def path(self):
        """The target's path as sent, without its query (an absolute-form target loses its scheme and host), the way
        the site middleware reads a page request's target."""
        return None if self.target is None else request_path(self.target)


class LogFormat:
    """name, the web server it is of, and which recommended fields it logs (all_headers: every request header)."""

    def __init__(self, name, server, logged, all_headers=False):
        self.name, self.server, self.logged, self.all_headers = name, server, frozenset(logged), all_headers

    def parse(self, line):
        raise NotImplementedError

    def missing(self):
        return [name for name in SPEC["recommended"]["fields"]
                if name not in self.logged and not (self.all_headers and name != "host")]

    def headers_sent(self):
        """The send_headers this format logs, in that list's order: a request that sent none of one has it missing."""
        return [name for name in SPEC["send_headers"]["names"] if self.all_headers or name in self.logged]


class TemplateFormat(LogFormat):
    """A format string's lines (template: log_templates.Template); logged: the headers (or host) it logs on every line,
    not one whose fields are all for some statuses only, as Apache's %!200{...}i is, so that a line without it says
    nothing about it."""

    def __init__(self, name, server, template):
        super().__init__(name, server, {each.header or HOST for each in template.fields if each.every_line
                                        and (each.header or each.role in (HOST, SERVER_NAME))})
        _require(template)
        self.template, self.reader, self.addresses = template, Reader(template), _address_reader(template)

    def parse(self, line):
        line = line.rstrip("\r\n")
        values = self.reader.read(line)
        if values is None or self.addresses and self.addresses.read(line) is None:
            return None
        return _record(self.template, values)


class JsonFormat(LogFormat):
    """A JSON access log (Caddy's): where each field is, as dotted paths into one line's object."""

    def __init__(self, name, spec):
        super().__init__(name, spec["server"], {"host"}, all_headers=True)
        self.paths, self.schemes = spec["json"], spec["schemes"]

    def parse(self, line):
        if len(line) > SPEC["max_line_chars"] or not line.lstrip().startswith("{"):
            return None
        try:
            entry = json.loads(line)
        except (ValueError, RecursionError):  # RecursionError: nested deeper than json reads
            return None
        if not isinstance(entry, dict):
            return None
        get = functools.partial(_dig, entry)
        ip = next((ip for ip in (_address(get(path)) for path in self.paths["ip"]) if ip), None)
        status = get(self.paths["status"])
        t_ms = json_ms(get(self.paths["time"]))
        if ip is None or t_ms is None or type(status) is not int:
            return None
        listed = get(self.paths["headers"])
        headers = {str(name).lower(): ", ".join(v for v in ([values] if isinstance(values, str) else values)
                                                if isinstance(v, str))
                   for name, values in (listed.items() if isinstance(listed, dict) else ())
                   if isinstance(values, (list, str))}  # a list of values (Caddy's); one written as a string, read
        return LogRecord(t_ms, ip, _text(get(self.paths["method"])), _text(get(self.paths["target"])),
                         _text(get(self.paths["protocol"])), status, _text(get(self.paths["host"])),
                         self.schemes["tls" if get(self.paths["tls"]) else "plain"],
                         {name: value for name, value in headers.items() if value})


@functools.lru_cache(maxsize=None)
def named(name):
    spec = SPEC["formats"][name]  # KeyError: no such format
    if "json" in spec:
        return JsonFormat(name, spec)
    if "apache_template" in spec:  # both servers' format: Apache's has an identity (%l) where nginx writes -
        return TemplateFormat(name, spec["server"], log_templates.apache(spec["apache_template"]))
    return TemplateFormat(name, spec["server"], getattr(log_templates, spec["server"])(spec["template"]))


def logged_headers(format_name, missing=None):
    """What an import that sent no list of them (fields.logged: AgentCake before 0.6.5) logged of the send_headers,
    for its envelopes and the rows kept from them: a named format's own, or the recommended fields a site's own
    format did not report missing; never the headers such an import did not send (unsent_by_earlier_imports), which
    stay unknown. None when a site's own or an unknown format came with no missing-fields list."""
    unsent = SPEC["send_headers"]["unsent_by_earlier_imports"]
    if format_name in SPEC["formats"]:
        return [name for name in named(format_name).headers_sent() if name not in unsent]
    if isinstance(missing, list):
        lacking = {name.lower() for name in missing if isinstance(name, str)}
        return [name for name in SPEC["send_headers"]["names"]
                if name in SPEC["recommended"]["fields"] and name not in lacking and name not in unsent]
    return None


def related(log_format):
    """The named formats a log in this one may also hold lines of: the format it replaces and the one replacing it
    (data/logs.json "replaces"). A site changes its web server's format in place, so the log holds lines of both
    until it is rotated. [] for a site's own format."""
    formats = SPEC["formats"]
    if log_format.name not in formats:
        return []
    names = [name for name, spec in formats.items() if spec.get("replaces") == log_format.name]
    replaced = formats[log_format.name].get("replaces")
    return [named(name) for name in names + ([replaced] if replaced else [])]


def detect(lines):
    sample = [line for line in lines if line.strip()][:SPEC["detect"]["sample_lines"]]
    best, best_count = None, 0
    for name in SPEC["detect"]["order"]:
        count = sum(1 for line in sample if named(name).parse(line) is not None)
        if count > best_count:
            best, best_count = named(name), count
    return best


def from_nginx(given):
    return TemplateFormat(SPEC["custom"]["nginx"], "nginx", log_templates.nginx(given))


def from_apache(given):
    return TemplateFormat(SPEC["custom"]["apache"], "apache", log_templates.apache(given))


def _require(template):
    roles = {each.role for each in template.fields}
    have = {"time": bool(roles & TIME_ROLES), "ip": "ip" in roles, "status": "status" in roles,
            "request": "request" in roles or ("method" in roles and bool(roles & {TARGET, PATH})),
            "user-agent": any(each.header == "user-agent" for each in template.fields)}
    lacking = [name for name in REQUIRED if not have[name]]
    if lacking:
        raise FormatError(lacking)


def _address_reader(template):
    """For a format with a visitor's text before the address, a reader of the address alone, to which all that a
    visitor sends is any text; None for another format. A visitor can write a whole line into that text, with an address
    of its choice. The true line is another way to read it, and it is refused; but one that holds what its field never
    does (a Host with a space in it, as nginx logs it with a 400) would leave the visitor's as the only way."""
    def theirs(each):  # the server writes a field of one form, all but the protocol
        return each.kind is None and (each.role not in ONE_FORM or each.role == PROTOCOL)

    address = [each.role for each in template.fields].index("ip")
    if not any(map(theirs, template.fields[:address])):
        return None
    fields = [replace(each, role=None, header=None, kind=None if theirs(each) else each.kind or each.role)
              for each in template.fields]
    fields[address] = template.fields[address]
    return Reader(replace(template, fields=tuple(fields)))


# ---------------------------------------------------------------- reading a line's values
def _record(template, values):
    roles, headers, hosts = {}, {}, {HOST: [], SERVER_NAME: []}
    for index, raw in values.items():
        each = template.fields[index]
        value = None if raw in SPEC["empty_values"] else unescape(raw) if template.escaped else raw
        if each.header:
            if value is not None:
                headers[each.header] = value
        elif each.role in hosts:
            hosts[each.role] += [] if value is None else [value]
        elif each.role and roles.get(each.role) is None:
            roles[each.role] = value
    host = next(iter(hosts[HOST] + hosts[SERVER_NAME]), None)  # the first header, else the server's name
    ip, t_ms, status = roles.get("ip"), line_ms(roles), roles.get("status")
    if ip is None or not _is_address(ip) or t_ms is None:
        return None
    method, target, protocol = _request(roles)
    return LogRecord(t_ms, ip, method, target, protocol, int(status) if status else None, host, roles.get("scheme"),
                     headers)


def _request(roles):
    """(method, target, protocol) from the request line, or from its parts."""
    if roles.get("request"):
        return request_line(roles["request"])
    target, path = roles.get(TARGET), roles.get(PATH)
    if target is None and path:
        query = roles.get(MARKED_QUERY) or (f"?{roles[QUERY]}" if roles.get(QUERY) else "")
        target = quote(path, safe=DECODED, errors="surrogateescape") + query
    return roles.get("method"), target, (roles.get(PROTOCOL) or "").strip(SPACES) or None


def request_line(line):
    """(method, target, protocol) of a logged request line, each None where there is none: the words parted by any run
    of spaces (RFC 9112 3: SP, HTAB, VT, FF or CR), those around the line ignored; the method a token, the last word
    the protocol when it names a version of HTTP, and all between them the target, whichever of its four forms it has
    and whatever is in it (nginx before 1.21 serves one with spaces). Three None when no method begins it: a TLS
    handshake, or another protocol's first bytes."""
    line = line.strip(SPACES)
    method = TOKEN.match(line)
    rest = line[method.end():] if method else ""
    target = rest.lstrip(SPACES)
    if not target or rest == target:
        return None, None, None
    last = max(target.rfind(space) for space in SPACES)
    protocol = target[last + 1:] if last >= 0 and VERSION.fullmatch(target, last + 1) else None
    return method.group(), target[:last].rstrip(SPACES) if protocol else target, protocol


def unescape(value):
    """nginx's \\xHH (each byte of the UTF-8), Apache's \\" \\\\ \\n \\t \\xhh, and nginx escape=json's \\uHHHH."""
    if "\\" not in value:
        return value
    out, at = bytearray(), 0
    for found in ESCAPE.finditer(value):
        out += value[at:found.start()].encode("utf-8", "surrogateescape")
        byte, code, character = found.groups()
        if byte is not None:
            out.append(int(byte, HEX))
        elif code is not None:
            out += chr(int(code, HEX)).encode("utf-8", "surrogatepass")
        else:
            out += ESCAPED_CHARACTERS.get(character, ("\\" + character).encode("utf-8", "surrogateescape"))
        at = found.end()
    out += value[at:].encode("utf-8", "surrogateescape")
    return out.decode("utf-8", "surrogateescape")


def as_bytes(value):
    """The bytes a web server logged, of a record's text: a byte that is no UTF-8 is a surrogate in it (unescape). Half
    a character, which JSON can hold and no server writes, as the bytes UTF-8 would give it."""
    try:
        return value.encode("utf-8", "surrogateescape")
    except UnicodeEncodeError:
        return value.encode("utf-8", "surrogatepass")


def _dig(entry, dotted):
    for key in dotted.split("."):
        entry = entry.get(key) if isinstance(entry, dict) else None
    return entry


def _text(value):
    return value if isinstance(value, str) and value else None


def _address(value):
    """The address in a JSON value, alone or with a port (Caddy before 2.5: request.remote_addr); None for none."""
    if not isinstance(value, str) or _is_address(value):
        return value if isinstance(value, str) else None
    host, colon, port = value.rpartition(":")
    host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    return host if colon and port.isdigit() and _is_address(host) else None


def _is_address(value):
    try:
        ipaddress.ip_address(value)
    except ValueError:  # its message holds the value: dropped here
        return False
    return True
