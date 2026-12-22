"""`doctor`, opening a page of the user's website: page_checks(c, url, framework).

doctor asks for the page at url (site_url, or doctor --url) the way a browser opens a page typed into its address bar
(data/doctor.json page_request: Accept and Sec-Fetch-*), with the three Web Bot Auth headers added, holding values that
say they are a test, Signature-Agent's a run's own. Four lines: the page loads cake.js with this site key; its
response's Server-Timing carries a cake token that this AgentCake's secret signed, inside the time window tokens count
in (edge_token.read_token); the token holds the Sec-Fetch values doctor sent; and the signature headers doctor sent
reached the site's server. On a computer that names a server (site_setup.names_a_server) the server checks the tokens
with its own secret, which this computer does not have: a token this computer's secret does not read is left to the
server (a SKIP that says how to check it there), and one it reads is a WARN, as the server takes it only if both secrets
are the same (and judges its age by its own clock); past a page cache, the cache is named all the same. Anything in
front of the site's server that removes headers (a proxy, a CDN) shows as the headers that did not arrive. A static site
has no server half, so no token there is a SKIP. A first answer that is not the page (an error status, a redirect urllib
refused to follow) leaves the token unchecked, and doctor asks for nothing more. A page cache (a WordPress cache plugin,
a CDN's full-page cache) sends a stored page without a token: when a site whose server has the middleware answers
without one, doctor asks for the same page once more with a query parameter of its own and a random value
(data/doctor.json "page_cache"), an address no cache has stored, and a good token there makes the line a WARN that says
the page came from a cache (Cache Enabler on WordPress) instead of a FAIL that sends the owner after a middleware that
works. It asks where the page's redirects led (a canonical redirect drops the query string and would lead back to the
cached page), and an answer that a redirect took somewhere else says nothing of the page. A cache that keeps the site's
headers with the page (a CDN's full-page cache) sends the token of the request that filled it, stale or with a visitor's
headers in it: when the token or a line that reads it fails, the page is asked for past the cache as well, and a token
whose lines all check out there makes the line a WARN that a cache sent an earlier request's token, the uncached copy's
lines after it. So it does where it knows no site folder or framework (doctor --url on a server), as such a site may
have the middleware all the same: there no token past the cache either stays the SKIP of a site without a server half. A
refusal from here, or no route, is named. So is what is wrong with a certificate that Python's default check refuses
(out of date by this computer's clock, self-signed, not for the page's host name or IP address, from an authority Python
does not trust, against a rule of its strict check), which is never taken for a refusal. Only this command, and only
when told the address, opens the user's site. A page of a site whose framework adds the cake.js tag in the browser, as
Next.js's Pages Router does (data/frameworks.json script_in_browser), names no cake.js: the first line is a SKIP there
that says how to check it in a browser.
"""
import errno
import http.client
import secrets
import socket
import ssl
import urllib.error
import urllib.request
from collections import namedtuple
from datetime import timedelta
from http import HTTPStatus
from urllib.parse import urldefrag, urlsplit, urlunsplit

from agentcake import paths, site_origin
from agentcake.datafiles import load, sizes
from agentcake.doctor_lines import SKIP, WARN, bounded, said
from agentcake.doctor_net import user_agent
from agentcake.doctor_site import script_addresses
from agentcake.edge_secret import srv_secret
from agentcake.edge_token import read_token
from agentcake.page_script import loads_with_key
from agentcake.server_timing import timing_entries
from agentcake.site_setup import names_a_server
from agentcake.storage_config import now_ms
from agentcake.wording import text

# The token's Sec-Fetch fields (edge_token.request_facts): the header's role in data/edge.json, its key in the
# token's "sf", and the role of its length limit in edge.json's "cut".
SEC_FETCH = (("sec_fetch_site", "s", "sec_fetch"), ("sec_fetch_mode", "m", "sec_fetch"),
             ("sec_fetch_dest", "d", "sec_fetch"), ("sec_fetch_user", "u", "sec_fetch_user"))
ONE_MINUTE = timedelta(minutes=1)
# Why a page does not open: no connection (OSError, urllib.error.URLError among them), an address that is no URL
# (ValueError, http.client.InvalidURL among them), or an answer that is not HTTP (http.client.HTTPException).
UNOPENED = (OSError, ValueError, http.client.HTTPException)
# One GET's answer: its status, the Server-Timing values joined, the page's text, the response's headers, and the
# address it came from (where the last redirect led, else the address asked for).
Page = namedtuple("Page", "status server_timing body headers address")
IN_TOKEN = ("doctor_live_sec_fetch", "doctor_live_signature")  # the lines that read the token
DEFAULT_PORTS = {"http": http.client.HTTP_PORT, "https": http.client.HTTPS_PORT}


def page_checks(c, url, framework):
    sent = request_headers()
    try:
        page = open_page(url, sent, c["http_timeout_s"])
    except PageNotOpened as failure:
        problem = why_not_opened(failure.error, failure.address)
        opened = (text("doctor_live_script"), False, text("doctor_live_problem", where=url, problem=problem))
        return [opened] + unchecked(text("doctor_live_not_checked"))
    if page.status != HTTPStatus.OK:  # an error page, or a redirect urllib refused to follow, is not the page
        return [script_check(c, url, page.status, page.body)] + unchecked(text("doctor_live_not_checked_page"))
    token = cake_token(page.server_timing)
    if token is None and not without_server_half(framework):
        lines = token_lines(past_the_cache(c, page, sent, framework), sent)
    else:
        lines = token_lines(token_check(c, token, framework), sent)
        if token and any(ok is False for _, ok, _ in lines) and srv_secret():  # a cache may have sent an earlier
            lines = earlier_token(c, page, sent, framework) or lines  # token, never "": without a secret none is read
    return [script_check(c, url, page.status, page.body, framework)] + lines


def token_lines(checked, sent):
    """The token's line and the lines that read the token, from (line, payload) as token_check gives them."""
    line, payload = checked
    if payload is None:
        return [line] + [(text(name), SKIP, text("doctor_live_not_checked")) for name in IN_TOKEN]
    return [line, sec_fetch_check(payload, sent), signature_check(payload, sent)]


def unchecked(why):
    """The token's line and the lines that read the token, all SKIPs that say why they were not checked."""
    return [(text(name), SKIP, why) for name in ("doctor_live_token", *IN_TOKEN)]


def request_headers():
    """A page typed into a browser's address bar, plus the Web Bot Auth headers, Signature-Agent with a random value of
    this run's own (data/doctor.json run_value_bytes), and doctor's own User-Agent."""
    doctor, headers = load("data/doctor.json"), load("data/edge.json")["headers"]
    sent = {**doctor["page_request"], headers["user_agent"]: user_agent()}
    agent, run = headers["signature_agent"], secrets.token_hex(doctor["run_value_bytes"])
    sent[agent] = sent[agent].format(run=run)
    return sent


class PageNotOpened(Exception):
    """A page that did not open: error says why (one of UNOPENED), address is where (the page's own address, or the
    one a redirect led to)."""

    def __init__(self, error, address):
        super().__init__(error, address)
        self.error, self.address = error, address


def open_page(url, headers, timeout):
    """The Page of one GET, its redirects followed; an HTTP error status is an answer too. No answer raises
    PageNotOpened."""
    try:
        request = urllib.request.Request(site_origin.url_as_sent(url), headers=headers)
    except ValueError as error:  # an address that is no URL
        raise PageNotOpened(error, url) from error
    try:
        try:
            response = urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            server_timing = response.headers.get_all(load("data/edge.json")["headers"]["server_timing"]) or []
            body = response.read().decode("utf-8", "replace")
            return Page(response.getcode(), ", ".join(server_timing), body, response.headers, response.geturl())
    except UNOPENED as error:
        raise PageNotOpened(error, last_address(request)) from error


def last_address(request):
    """The address urllib asked for last for request: where the last redirect led, else the request's own. urllib
    notes each address a redirect leads to, in order, in the first request's redirect_dict (its loop check)."""
    return next(reversed(getattr(request, "redirect_dict", None) or {}), request.full_url)


def past_the_cache(c, page, sent, framework):
    """The token line of a page that came without a token from a site whose server has the middleware, or may have it (a
    framework doctor does not know): the page asked for once more at an address no page cache has stored, the one its
    redirects led to with doctor's query parameter added. Only an answer that opens there (HTTP 200, as script_check
    asks of the page) says anything of the page: an error page, even one the middleware signed, is a WARN that the
    server half was not checked, with its status, and so is an answer a redirect took elsewhere (a sign-in page, or the
    cached page again when the site drops the query string), with where it led. A good token there is a WARN (the first
    answer came from a cache, named by its header when it had one), with the token's payload for the lines after it; on
    a computer that names a server any token there is that WARN, which leaves the token to the server (with the payload
    when this computer's secret reads it: token_check); a token that is bad or stale there, or a cake entry without one,
    is that FAIL. No answer within http_timeout_s, or none at all (a connection reset, a refused certificate), is a WARN
    that the server half was not checked, with why. The WARN names the framework's no-store option, or the middleware's
    in general."""
    seen = cache_seen(page.headers, load("data/doctor.json")["page_cache"]["headers"])
    try:
        address, again = ask_again(c, page, sent)
    except PageNotOpened as failure:
        if timed_out(failure.error):  # a page the site's server makes itself can take longer than one a cache sends
            return (text("doctor_live_token"), WARN, text("doctor_live_token_cache_timeout", seen=seen,
                                                          seconds=c["http_timeout_s"], launcher=paths.launcher())), None
        reason = said(failure.error.reason if isinstance(failure.error, urllib.error.URLError) else failure.error)
        return (text("doctor_live_token"), WARN, text("doctor_live_token_cache_failed", seen=seen, error=reason)), None
    if moved(again, address):  # where a redirect led is not the page
        return (text("doctor_live_token"), WARN,
                text("doctor_live_token_cache_moved", seen=seen, address=again.address)), None
    if again.status != HTTPStatus.OK:  # an error page says nothing of the page, whatever its token
        return (text("doctor_live_token"), WARN,
                text("doctor_live_token_cache_status", seen=seen, status=again.status)), None
    token = cake_token(again.server_timing)
    if token is None:
        return token_check(c, None, framework)
    (name, ok, info), payload = token_check(c, token, framework)
    option = no_store_option(framework)
    if names_a_server(c) and ok is not False:  # the server checks a token with its own secret, read here or not
        return (name, WARN, text("doctor_live_token_cached_server", seen=seen, option=option)), payload
    if ok is not True:
        return (name, ok, info), payload
    return (name, WARN, text("doctor_live_token_cached", seen=seen, option=option)), payload


def earlier_token(c, page, sent, framework):
    """The lines of a token that did not check out (bad, stale, or with another request's Sec-Fetch values or signature
    headers) when the page asked for once more past any page cache has a token whose lines all check out: the first
    answer came from a cache that keeps the site's headers, Server-Timing among them, with the token of the request
    that filled it. That is a WARN, the uncached copy's lines after it; on a computer that names a server, one that
    leaves the token to the server, as past_the_cache does. Else None, and the first answer's lines stand: the second
    request did not open, was redirected or answered with an error, or its token fails too, or this computer cannot
    read it (one the server's secret signed), which shows nothing of where the first one came from."""
    try:
        address, again = ask_again(c, page, sent)
    except PageNotOpened:
        return None
    token = cake_token(again.server_timing)
    if moved(again, address) or again.status != HTTPStatus.OK or token is None:
        return None
    checked = token_check(c, token, framework)
    if checked[1] is None:  # no payload: a token this computer cannot read, or one that fails
        return None
    lines = token_lines(checked, sent)
    if lines[0][1] is False or any(ok is not True for _, ok, _ in lines[1:]):
        return None
    seen = cache_seen(page.headers, load("data/doctor.json")["page_cache"]["headers"])
    entry = "doctor_live_token_earlier_server" if names_a_server(c) else "doctor_live_token_earlier"
    return [(lines[0][0], WARN, text(entry, seen=seen, option=no_store_option(framework)))] + lines[1:]


def ask_again(c, page, sent):
    """(the address, its Page): the page asked for once more at an address no page cache has stored, the one its
    redirects led to with doctor's query parameter and a new random value added. No answer raises PageNotOpened."""
    cache = load("data/doctor.json")["page_cache"]
    address = with_parameter(page.address, cache["query"], secrets.token_hex(cache["value_bytes"]))
    return address, open_page(address, sent, c["http_timeout_s"])


def moved(again, address):
    """Whether a redirect took the request for address elsewhere: to another scheme, host, port, path or query. The
    host's letter case, the scheme's default port written out and the fragment do not make another address."""
    return address_key(again.address) != address_key(address)


def address_key(url):
    """What says which page url is: its scheme, host (in lower case), port (the scheme's default where it has none),
    path and query. A port that is no number leaves the address as it is written."""
    parts = urlsplit(urldefrag(url).url)
    try:
        port = parts.port
    except ValueError:
        return url
    scheme = parts.scheme.lower()
    return scheme, (parts.hostname or "").lower(), port or DEFAULT_PORTS.get(scheme), parts.path or "/", parts.query


def no_store_option(framework):
    """The option of the framework's middleware that keeps pages out of caches, or the no-store option in general."""
    return (load("data/doctor.json")["page_cache"]["no_store"].get(middleware_of(framework).get("edge"))
            or text("doctor_live_no_store_any"))


def timed_out(error):
    """Whether a request ran out of time: while reading the answer (TimeoutError) or while connecting (urllib's
    URLError around one)."""
    return isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError)


def with_parameter(url, name, value):
    """url with name=value added to its query (doctor's own parameter: no page cache has that address stored)."""
    parts = urlsplit(url)
    query = "&".join(part for part in (parts.query, f"{name}={value}") if part)
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", query, parts.fragment))


def cache_seen(headers, names):
    """The first of names (headers page caches add) the answer has, as doctor_live_cache_seen writes it; else ""."""
    cap, words = sizes()["max_chars"]["header_value"], load("data/doctor.json")["shown_words"]
    for name in names:
        value = headers.get(name)
        if value:
            return text("doctor_live_cache_seen", header=name, value=bounded(value, words, cap))
    return ""


def why_not_opened(error, address):
    """Why a page did not open at address (the page's own, or where a redirect led). A certificate Python's default
    check refused is that certificate's problem (certificate_problem), named with the address's host. An errno of
    data/doctor.json's blocked_errors is no route there (no_route_errors) or a refusal from here (a sandbox, a firewall
    or security software); only the system's own errors count, as an ssl.SSLError carries the TLS library's code in
    errno (SSL_ERROR_SSL is 1: EPERM's number) and a socket.gaierror the resolver's. Each in the error's own words."""
    reason = error.reason if isinstance(error, urllib.error.URLError) else error
    if isinstance(reason, ssl.SSLCertVerificationError):
        return certificate_problem(reason, urlsplit(address).hostname)
    from_system = isinstance(reason, OSError) and not isinstance(reason, (ssl.SSLError, socket.gaierror))
    name, rules = from_system and errno.errorcode.get(reason.errno), load("data/doctor.json")
    refused = "doctor_live_no_route" if name in rules["no_route_errors"] else "doctor_live_blocked"
    return text(refused if name in rules["blocked_errors"] else "doctor_live_open_failed", error=said(reason))


def certificate_problem(error, host):
    """What is wrong with a certificate Python's check refused, by the check's code (verify_code, OpenSSL's
    X509_V_ERR_*) in data/doctor.json certificate_errors, for the OpenSSL Python runs on (OpenSSL 3 numbers its strict
    checks' codes differently from 1.1.1); a code not listed there in the check's own words (said)."""
    code, words = getattr(error, "verify_code", None), said(getattr(error, "verify_message", None) or error)
    for spec in load("data/doctor.json")["certificate_errors"]:
        if code in spec["codes"] and ssl.OPENSSL_VERSION_INFO[0] >= spec.get("openssl", 0):
            return text(spec["entry"], host=host, reason=words)
    return text("doctor_live_cert_other", host=host, reason=words)


def cake_token(server_timing):
    """The token cake.js sends with the page's visits: the description of the last cake entry that has one, as the
    browser reads Server-Timing (server_timing.timing_entries) and cake.js keeps it. "" when cake entries have none (a
    token emptied on its way, as the middleware always sends one with a token: never the absence of the middleware);
    None when there is no cake entry."""
    name, token = load("data/edge.json")["entry_name"], None
    for entry, description in timing_entries(server_timing):
        if entry == name:
            token = description or token or ""
    return token


def script_check(c, url, status, body, framework=None):
    opened = text("doctor_live_opened", url=url, status=status)
    if status != HTTPStatus.OK:
        return text("doctor_live_script"), False, text("doctor_live_problem", where=opened, problem=text("doctor_live_not_ok"))
    found = loads_with_key(body, script_addresses(c), c["site_key"]) if c.get("site_key") else False  # page_script.py
    if found:
        return text("doctor_live_script"), True, opened
    in_browser = found is None and (framework_spec(framework) or {}).get("script_in_browser")  # data/frameworks.json
    problem = text("doctor_live_problem", where=opened, problem=text(in_browser or "doctor_live_script_none"))
    return text("doctor_live_script"), SKIP if in_browser else False, problem


def token_check(c, token, framework):
    """(the token's line, its payload when this computer's secret reads it, else None). On a computer that names a
    server, the server's secret and clock are the ones that count: what this computer's secret does not read is the
    server's to check (SKIP); what it reads, the server takes only if both secrets are the same (WARN), whatever its
    age by this computer's clock. A cake entry without a token fails on every route, as no secret reads it. No token
    is a missing middleware where the framework has one, and where doctor does not know the framework (doctor --url on
    a server without the framework setting) a SKIP that says how to tell it."""
    name = text("doctor_live_token")
    if token is None:
        if framework_spec(framework) is None:
            return (name, SKIP, text("doctor_live_token_unknown", launcher=paths.launcher())), None
        if not has_server_half(framework):
            return (name, SKIP, text("doctor_live_token_optional")), None
        return (name, False, text("doctor_live_token_none", env=load("data/frameworks.json")["secret_env"])), None
    if not token:  # a cake entry without a token, which no secret reads, on any route
        return (name, False, text("doctor_live_token_empty")), None
    secret, now = srv_secret(), now_ms()
    result, payload = read_token(secret, token, now, c) if secret else (None, None)
    if names_a_server(c):
        if result in (None, "bad"):
            return (name, SKIP, text("doctor_live_token_server")), None
        return (name, WARN, text("doctor_live_token_this_computer")), payload
    if not secret:
        return (name, False, text("doctor_live_no_secret", launcher=paths.launcher())), None
    if result == "bad":
        return (name, False, text("doctor_live_token_bad", launcher=paths.launcher())), None
    off = timedelta(milliseconds=abs(now - payload["t"]))
    if result == "stale":
        return (name, False, text("doctor_live_token_stale", minutes=round(off / ONE_MINUTE))), None
    return (name, True, text("doctor_live_token_ok", age=round(off.total_seconds()))), payload


def framework_spec(framework):
    """The framework's entry in data/frameworks.json; None for one doctor does not know."""
    return next((f for f in load("data/frameworks.json")["frameworks"] if f["name"] == framework), None)


def middleware_of(framework):
    """The framework's middleware entry in data/frameworks.json ({} for a framework without one, or unknown)."""
    return (framework_spec(framework) or {}).get("middleware") or {}


def has_server_half(framework):
    return bool(middleware_of(framework))


def without_server_half(framework):
    """Whether doctor knows the site has no server half (a static site): of a framework it does not know, as where it
    knows no site folder (doctor --url on a server), it does not."""
    spec = framework_spec(framework)
    return spec is not None and not spec.get("middleware")


def sec_fetch_check(payload, sent):
    edge = load("data/edge.json")
    values = payload.get("sf") or {}
    roles = [(edge["headers"][role], key, edge["cut"][cut]) for role, key, cut in SEC_FETCH]
    lost = [display(header) for header, key, length in roles if values.get(key) != sent[header][:length]]
    if lost:
        return text("doctor_live_sec_fetch"), False, text("doctor_live_lost", headers=", ".join(lost))
    return text("doctor_live_sec_fetch"), True, text("doctor_live_arrived",
                                                    headers=", ".join(display(header) for header, _, _ in roles))


def signature_check(payload, sent):
    edge = load("data/edge.json")
    headers, signature = edge["headers"], payload.get("sg") or {}
    agent = sent[headers["signature_agent"]][:edge["cut"]["signature_agent"]]
    arrived = {headers["signature_agent"]: signature.get("a") == agent, headers["signature"]: signature.get("s") is True,
               headers["signature_input"]: signature.get("i") is True}
    lost = [display(header) for header, came in arrived.items() if not came]
    if lost:
        return text("doctor_live_signature"), False, text("doctor_live_lost", headers=", ".join(lost))
    return text("doctor_live_signature"), True, text("doctor_live_arrived", headers=", ".join(map(display, arrived)))


def display(header):
    """A header name the way people write it: sec-fetch-site -> Sec-Fetch-Site."""
    return "-".join(part.capitalize() for part in header.split("-"))
