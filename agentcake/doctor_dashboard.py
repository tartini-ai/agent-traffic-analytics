"""`doctor`'s lines on the dashboard. Option B, the default, opens it on this server's 127.0.0.1 only; option A opens
it at a web address too, with a password (SERVER.md, dashboard_server.py).

dashboard_checks(c, health, net) -> [(name, verdict, info)]; doctor.py prints them under dashboard_header(), after the
public lines, in server mode and wherever dashboard_listen or dashboard_url is set, but on a computer that names a
server (site_setup.names_a_server), whose server's own doctor checks its dashboard as it checks the public address
(shown()). health is /api/health's
answer (None when AgentCake did not answer on 127.0.0.1), net a doctor_net.Network.

  public address      in server mode, under both options: the address visitors' browsers reach AgentCake at (on the
                      subdomain route public_url and path_prefix, on the same-site path path_prefix on the site's
                      domain) answers 404 to / and /api/overview, so it never opens the dashboard;
  only on this server option B: one line, the dashboard opens on 127.0.0.1 only.
Option A, in the order of the design's table, a browser's and then the account's:
  settings            both set, each as `config set` saves it (config.refused: config.json written by hand skips its
                      checks, and the listener does not open then); one without the other fails;
  account             one is set up (cake.db, read without writing), else a WARN: the first person who opens
                      dashboard_url sets it up (api/login.py sign_up), so the owner opens it now; an error reading
                      cake.db is said as it is, never as no account (setting one ends every login); a password with
                      no email address (a 0.6.5 candidate's) is a FAIL: no login opens it until the command sets the
                      account again, whose commands it names;
  DNS record          dashboard_url's host resolves (doctor_public.dns_check; a CDN's address is no WARN here);
  HTTPS certificate   its page opens under Python's default certificate check (doctor_public.certificate_check);
  HTTP to HTTPS       http://<host>/ redirects to https://<host>, as Caddy does for an https site's name;
  login required      /api/overview without a login answers 401: Caddy sends the name to the dashboard listener, its
                      Host kept; while no password is set every request gets 503 (a SKIP);
  security headers    the page's answer and that one carry data/login.json's headers, and the API's no-store, each
                      once with its value: nothing in front removes or changes them;
  logging in          not closed by total_tries failed login attempts in a row (a FAIL that names the commands that set the
                      password again, in full, as the login page names them);
                      warn_failures or more in a row is a WARN.
A line that needs an earlier one is a SKIP when that one failed: every line after the settings; the certificate, HTTP
and the two after it when the name has no address; the last two when the page does not open over HTTPS or AgentCake
does not answer on 127.0.0.1 (the public address's line too then); the headers when the requests do not reach the
dashboard listener. doctor never logs in: it does not know the password, and should not.
"""
import os
import sqlite3
from http import HTTPStatus
from urllib.parse import urlsplit

from agentcake import config, dashboard_logins, dashboard_password, doctor_public, paths
from agentcake.api.login import password_commands
from agentcake.config import base_url
from agentcake.datafiles import load
from agentcake.doctor_lines import SKIP, WARN, bounded, said, skipped
from agentcake.doctor_net import DEFAULT_PORTS, HTTPS, exchange, header, user_agent
from agentcake.site_setup import cake_root, names_a_server, server_mode
from agentcake.wording import text

PAGE, API = "/", "/api/overview"  # the dashboard's page, and an answer of its API, as a browser asks for them
PASSWORD_TABLE = "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dashboard_password'"
HTTP = "http"
LOCATION, CACHE_CONTROL = "Location", "Cache-Control"
# protocol: HTTP's redirects (RFC 9110 15.4)
REDIRECTS = (HTTPStatus.MOVED_PERMANENTLY, HTTPStatus.FOUND, HTTPStatus.SEE_OTHER, HTTPStatus.TEMPORARY_REDIRECT,
             HTTPStatus.PERMANENT_REDIRECT)
# Option A's lines after each one that the next ones need, in the order they print.
AFTER_LOGIN = ("doctor_dashboard_headers",)
AFTER_HTTPS = ("doctor_dashboard_login",) + AFTER_LOGIN
AFTER_DNS = ("doctor_public_cert", "doctor_dashboard_http") + AFTER_HTTPS
AFTER_SETTINGS = ("doctor_dashboard_password", "doctor_public_dns") + AFTER_DNS + ("doctor_dashboard_closed",)


def shown(c):
    """Whether doctor prints the dashboard's lines (the module docstring)."""
    return server_mode(c) or (any(c.get(key) for key in config.DASHBOARD_SETTINGS) and not names_a_server(c))


def dashboard_header():
    return text("doctor_dashboard_header")


def dashboard_checks(c, health, net=None):
    net = net or doctor_public.Network()  # doctor_public's: where a test stands its own network in for both
    lines = [public_check(c, health, net)] if server_mode(c) else []
    if not any(c.get(key) for key in config.DASHBOARD_SETTINGS):
        return lines + [(text("doctor_dashboard_local"), True, text("doctor_dashboard_local_info", base=base_url(c)))]
    settings = settings_check(c)
    if settings[1] is not True:
        return lines + [settings] + skipped(AFTER_SETTINGS, text("doctor_dashboard_why_settings"))
    try:
        record, unread = stored_password(), None
    except sqlite3.Error as error:  # cake.db there and not read: the password is not known, so not said to be missing
        record, unread = None, error
    return lines + [settings, password_check(c, record, unread)] + web_checks(c, health, net, record) + \
        [closed_check(record, unread)]


def public_check(c, health, net):
    """The public address answers 404 to the dashboard's page and API (the module docstring)."""
    name, prefix = text("doctor_dashboard_public"), c.get("path_prefix") or ""
    if c.get("public_url"):
        root = cake_root(c)
        fix = text("doctor_dashboard_public_caddy", host=urlsplit(root).hostname, prefix=prefix)
    elif c.get("site_domain"):
        root = doctor_public.SITE_ORIGIN.format(domain=c["site_domain"]) + prefix
        fix = text("doctor_dashboard_public_path", prefix=prefix)
    else:
        return name, SKIP, doctor_public.no_site_domain()
    if not health:
        return name, SKIP, text("doctor_public_not_checked", why=text("doctor_public_why_down"))
    for url in (root + PAGE, root + API):
        answer = _get(net, url).answer
        if answer is None:
            return name, SKIP, text("doctor_public_not_checked", why=text("doctor_public_why_https"))
        if answer.status != HTTPStatus.NOT_FOUND:
            return name, False, text("doctor_dashboard_public_bad", url=url, status=answer.status, fix=fix)
    return name, True, text("doctor_dashboard_public_info", page=root + PAGE, api=root + API)


def settings_check(c):
    name = text("doctor_dashboard_settings")
    if not all(c.get(key) for key in config.DASHBOARD_SETTINGS):
        return name, False, text("dashboard_half_set")
    wrong = config.refused(c, config.DASHBOARD_SETTINGS)
    if wrong:
        value = bounded(c[wrong[0]], load("data/doctor.json")["shown_words"])
        return name, False, text("dashboard_invalid", key=wrong[0], value=value, rule=wrong[1])
    return name, True, text("doctor_dashboard_settings_info", listen=c["dashboard_listen"], url=c["dashboard_url"])


def stored_password():
    """The password set (a dashboard_password.Record, its failures too), read from cake.db without writing; None for
    none, as without cake.db or its dashboard_password table (one the server has not set up since 0.6.5). Any other
    error of SQLite (cake.db locked, or not readable by this user) is raised: password_check says it."""
    if not os.path.exists(paths.db_file()):
        return None
    con = sqlite3.connect(paths.sqlite_uri(paths.db_file(), "mode=ro"), uri=True)
    try:
        if con.execute(PASSWORD_TABLE).fetchone() is None:
            return None
        return dashboard_password.current(con)
    finally:
        con.close()


def password_check(c, record, unread=None):
    name = text("doctor_dashboard_password")
    if unread is not None:
        return name, False, text("doctor_dashboard_password_unread", error=said(unread))
    if record is None:  # the first person who opens dashboard_url sets it up (api/login.py sign_up): a WARN, to go now
        return name, WARN, text("doctor_dashboard_password_none", url=c["dashboard_url"])
    if not record.email:  # set by a 0.6.5 candidate, before the account had an email address: no login opens it
        return name, False, text("doctor_dashboard_password_no_email", commands=password_commands())
    return name, True, text("doctor_dashboard_password_info")


def web_checks(c, health, net, record):
    """The DNS record to the security headers (the module docstring), each after the ones it needs."""
    url = c["dashboard_url"]
    host = urlsplit(url).hostname
    dns_line, addresses, _ = doctor_public.dns_check(net, host, DEFAULT_PORTS[HTTPS])
    if not addresses:
        return [dns_line] + skipped(AFTER_DNS, text("doctor_dashboard_why_dns", host=host))
    page = _get(net, url + PAGE)
    lines = [dns_line, doctor_public.certificate_check(url, page, {"host": host}), http_check(net, host)]
    if page.answer is None:
        return lines + skipped(AFTER_HTTPS, text("doctor_dashboard_why_https", url=url))
    if not health:
        return lines + skipped(AFTER_HTTPS, text("doctor_public_why_down"))
    api = _get(net, url + API)
    login = login_check(c, url + API, api, record)
    if login[1] is False:
        return lines + [login] + skipped(AFTER_LOGIN, text("doctor_dashboard_why_login", host=host))
    return lines + [login, headers_check(host, page.answer, api.answer)]


def http_check(net, host):
    """http://<host>/ redirects to https://<host> (any path there)."""
    name = text("doctor_dashboard_http")
    plain = _get(net, f"{HTTP}://{host}{PAGE}")
    if plain.answer is None:
        return name, False, text("doctor_dashboard_http_none", host=host, error=said(plain.error))
    if _to_https(plain.answer, host):
        return name, True, text("doctor_dashboard_http_info", host=host)
    return name, False, text("doctor_dashboard_http_bad", host=host, status=plain.answer.status)


def _to_https(answer, host):
    if answer.status not in REDIRECTS:
        return False
    try:
        target = urlsplit(header(answer, LOCATION) or "")
        return target.scheme == HTTPS and target.hostname == host
    except ValueError:  # a Location that is no URL, such as one with an unclosed [
        return False


def login_check(c, url, api, record):
    name, host, listen = text("doctor_dashboard_login"), urlsplit(url).hostname, c["dashboard_listen"]
    if api.answer is None:
        return name, False, text("doctor_dashboard_login_none", url=url, error=said(api.error), host=host,
                                 listen=listen)
    status = api.answer.status
    if status == HTTPStatus.UNAUTHORIZED:
        return name, True, text("doctor_dashboard_login_info", url=url)
    if status == HTTPStatus.SERVICE_UNAVAILABLE and record is None:  # the listener's answer while no password is set
        return name, SKIP, text("doctor_public_not_checked", why=text("doctor_dashboard_why_password"))
    return name, False, text("doctor_dashboard_login_bad", url=url, status=status, host=host, listen=listen)


def headers_check(host, page, api):
    """data/login.json's headers on both answers, and its cache_control on the API's, each once with its value."""
    name, rules = text("doctor_dashboard_headers"), load("data/login.json")
    wanted = [(answer, key, value) for answer in (page, api) for key, value in rules["headers"].items()]
    wanted.append((api, CACHE_CONTROL, rules["cache_control"]))
    wrong = [key for answer, key, value in wanted if _values(answer, key) != [value]]
    if wrong:
        return name, False, text("doctor_dashboard_headers_bad", headers=", ".join(dict.fromkeys(wrong)), host=host)
    return name, True, text("doctor_dashboard_headers_info", count=len(rules["headers"]) + 1)


def _values(answer, key):
    return [value.strip(doctor_public.HTTP_SPACE) for name, value in answer.headers if name.lower() == key.lower()]


def closed_check(record, unread=None):
    name, rules = text("doctor_dashboard_closed"), load("data/login.json")
    if unread is not None:
        return name, SKIP, text("doctor_public_not_checked", why=text("doctor_dashboard_why_unread"))
    if record is None:
        return name, SKIP, text("doctor_public_not_checked", why=text("doctor_dashboard_why_password"))
    if dashboard_logins.closed(record):
        return name, False, text("doctor_dashboard_closed_bad", count=record.failures, commands=password_commands())
    if record.failures >= rules["warn_failures"]:
        return name, WARN, text("doctor_dashboard_closed_warn", count=record.failures, total=rules["total_tries"])
    return name, True, text("doctor_dashboard_closed_info", count=record.failures)


def _get(net, url):
    timeout = load("data/doctor.json")["public_timeout_s"]
    return exchange(net, url, "GET", {"User-Agent": user_agent()}, timeout=timeout)
