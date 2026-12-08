"""The dashboard's login (the dashboard at a web address, option A, SERVER.md), on the dashboard listener only
(routes.DASHBOARD):

    GET  /api/login     {"logged_in": bool} (web/src/data/schema/login.schema.json); 503 while no password is set, and
                        403 while logging in is closed and this browser has no login
    POST /api/login     {"password": "<text>"} (login-payload.schema.json): 200 {"logged_in": true} and a new login in
                        its cookie; 401 a wrong password; 429 while this address waits, with Retry-After; 403 closed;
                        503 no password; 400 a body without a password, neither counted nor hashed
    POST /api/logout    this browser's login ended: 200 {"logged_in": false}, and its cookie emptied; a login that
                        has ended already, or none, is answered the same, so a dead cookie goes too

and for the dashboard listener's checks (dashboard_server.py):

    password() -> Record | None          the password set (dashboard_password.current)
    logged_in(headers, now_ms) -> bool   whether the request carries a login that has not ended
    no_password() -> Response            503, with the command that sets one
    started() -> bool                    at the listener's start: whether a password is set
    clock_ms()                           the time; the tests give their own

A password is checked only once the limits let it (dashboard_logins.closed for everyone, login_limits.py for the
address), and one at a time (HASHING): scrypt takes 16 MiB and about 0.6 s of processor each time, so a guesser cannot
take the server's processor, and a request that waited its turn is held to the limits again first. A wrong password
is counted, and a login started, only while the password it was checked against is still the one set: a password set
meanwhile (`agentcake dashboard password`, another process) ends every login, and one started against the old
password must not outlive it. A password set since the last request clears every address's count (LIMITS.follow): the
read and the follow are one step (READING), so a request that read the password before a change cannot follow it after
one that read the new one.

The address is X-Cake-Client-IP (data/lb_headers.json "ip"), which Caddy writes over whatever the browser sent; only
Caddy on this server can connect to the dashboard listener. A request without it, or with it more than once, did not
come from Caddy as it should, and all such requests share one count (login_limits.SHARED). X-Forwarded-For and the
like are never read. Each attempt is one line of the server's output (copy.en.json dashboard_login_log): the time in
UTC, the result and the first log_hash_hex digits of the address's salted hash, never the password, the cookie, the
address or the browser; a new password is one line too, with how many logins setting it ended.
"""
import threading
import time
from http import HTTPStatus

from agentcake import dashboard_logins, dashboard_password, ip_salt, login_limits, storage_config, store
from agentcake.api import answers
from agentcake.datafiles import load
from agentcake.netfacts import lb_headers
from agentcake.units import MS_PER_S, S_PER_MIN
from agentcake.wording import product, text

LIMITS = login_limits.AddressLimits()  # in memory: a restart starts the addresses' counts again, cake.db keeps the rest
HASHING = threading.Lock()
READING = threading.Lock()  # password(): one request at a time reads the password set and follows it
# The results an attempt's line names: a word each, for whoever reads or searches the log.
SUCCESS, WRONG, WAITS, CLOSED, NO_PASSWORD = "success", "wrong_password", "address_waits", "closed", "no_password"
PASSWORD_FIELD = "password"  # the one field of login-payload.schema.json
RETRY_AFTER, SET_COOKIE = "Retry-After", "Set-Cookie"  # protocol: RFC 9110 10.2.3 (seconds), RFC 6265 4.1


def settings():
    return load("data/login.json")


def clock_ms():
    return storage_config.now_ms()


def status(request):
    record = password()
    if record is None:
        return no_password()
    if logged_in(request.headers, clock_ms()):
        return answers.ok({"logged_in": True})
    if dashboard_logins.closed(record):
        return _closed()
    return answers.ok({"logged_in": False})


def log_in(request):
    sent = _sent_password(answers.json_object(request))
    key = _address_key(request.headers)
    record = password()
    refusal = _refusal(record, key)
    if refusal is not None:
        return refusal
    with HASHING:
        record = password()  # again: set again, or closed by another request's count, while this one waited
        refusal = _refusal(record, key)
        if refusal is not None:
            return refusal
        return _checked(dashboard_password.matches(sent, record), record, key)


def log_out(request):
    token = dashboard_logins.presented(request.headers)
    if token:
        store.locked(lambda con: dashboard_logins.end(con, token))
    answer = answers.ok({"logged_in": False})
    answer.headers[SET_COOKIE] = dashboard_logins.ended_cookie()
    return answer


def password():
    """The password set, or None; a password other than the last one seen is logged, with how many logins it ended,
    and clears every address's count."""
    with READING:
        con = store.db()
        try:
            record = dashboard_password.current(con)
        finally:
            con.close()
        changed = LIMITS.follow(record.salt if record else None)
    if changed and record is not None:
        print(text("dashboard_password_log", time=_utc(record.set_ms), count=record.logins_ended), flush=True)
    return record


def started():
    """At the dashboard listener's start: the password set then is the one in use, not a new one; whether one is."""
    return password() is not None


def logged_in(headers, now_ms):
    token = dashboard_logins.presented(headers)
    if not token:
        return False
    con = store.db()
    try:
        return dashboard_logins.live(con, token, now_ms)
    finally:
        con.close()


def no_password():
    return answers.error(HTTPStatus.SERVICE_UNAVAILABLE, "no_password", commands=_commands())


def _sent_password(body):
    value = body.get(PASSWORD_FIELD)
    if not isinstance(value, str) or not value:
        raise answers.Refused(answers.error(HTTPStatus.BAD_REQUEST, "bad_password"))
    return value


def _refusal(record, key):
    """The answer to an attempt the limits do not let through, logged; None when the password may be checked."""
    now = clock_ms()
    if record is None:
        _log(NO_PASSWORD, key, now)
        return no_password()
    if dashboard_logins.closed(record):
        _log(CLOSED, key, now)
        return _closed()
    wait_ms = LIMITS.wait_ms(key, now)
    if wait_ms:
        _log(WAITS, key, now)
        return _waits(wait_ms)
    return None


def _checked(right, record, key):
    """The answer once the password was checked against record: counted, and a login started when it was right,
    unless the password changed meanwhile (then nothing is written, and it was not the password set)."""
    now = clock_ms()
    token = store.locked(lambda con: _write(con, right, record.salt, now))
    if right and token:
        LIMITS.succeeded(key)
        _log(SUCCESS, key, now)
        answer = answers.ok({"logged_in": True})
        answer.headers[SET_COOKIE] = dashboard_logins.set_cookie(token)
        return answer
    if token is not None:
        LIMITS.failed(key, now)
    _log(WRONG, key, now)
    return answers.error(HTTPStatus.UNAUTHORIZED, "wrong_password")


def _write(con, right, salt, now):
    """The new login's cookie value, "" for a wrong password counted, None when the password set is no longer the one
    with this salt. BEGIN IMMEDIATE: the password's row cannot change between this look and the commit."""
    con.execute("BEGIN IMMEDIATE")
    record = dashboard_password.current(con)
    if record is None or record.salt != salt:
        return None
    if not right:
        dashboard_logins.failed(con)
        return ""
    dashboard_logins.succeeded(con)
    return dashboard_logins.start(con, now)


def _address_key(headers):
    values = headers.get_all(lb_headers()["ip"]) or []
    if len(values) != 1:
        return login_limits.SHARED
    salt = store.locked(lambda con: ip_salt.current(con, clock_ms()))
    return login_limits.address_key(salt, values[0])


def _closed():
    return answers.error(HTTPStatus.FORBIDDEN, "login_closed", tries=settings()["total_tries"], commands=_commands())


def _waits(wait_ms):
    one, more = answers.words()["login"]["minutes"]
    minutes = -(-wait_ms // (S_PER_MIN * MS_PER_S))  # whole minutes, rounded up: never "0 minutes"
    answer = answers.error(HTTPStatus.TOO_MANY_REQUESTS, "address_waits",
                           wait=one if minutes == 1 else more.format(n=minutes))
    answer.headers[RETRY_AFTER] = str(-(-wait_ms // MS_PER_S))
    return answer


def _commands():
    """How to set the password on the server, for each way of installing it (SERVER.md)."""
    words, command = answers.words()["login"], product()["command"]
    return words["commands"].format(docker=words["docker"].format(command=command),
                                    systemd=words["systemd"].format(command=command))


def _log(result, key, now_ms):
    print(text("dashboard_login_log", time=_utc(now_ms), result=result, address=login_limits.log_name(key)), flush=True)


def _utc(ms):
    return time.strftime(settings()["log_time"], time.gmtime(ms / MS_PER_S))
