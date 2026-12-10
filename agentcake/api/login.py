"""The dashboard's login (the dashboard at a web address, option A, SERVER.md), on the dashboard listener only
(routes.DASHBOARD). One account: an email address, the login name as in PostHog, and a password (dashboard_password.py).

    GET  /api/login     {"logged_in": bool, "password_set": bool} (web/src/data/schema/login.schema.json): while no
                        account is set up, {"logged_in": false, "password_set": false}, with "registered" (whether this
                        data folder has registered: register.kept) and the registration's rules for the email address
                        and the company (register.rules), and the page asks for the account, with the registration
                        in the same form until the folder has registered; once one is set up, "reset" too: how to set
                        the password again on the server (password_commands), which the login page shows under its card
                        after its "Forgot password?" is pressed, as PostHog's; with a login, "email" too, the account's
                        (the settings page shows it); 403 while logging in is closed and this browser has no login
    POST /api/signup    {"email": "<text>", "password": "<text>"} (signup-payload.schema.json): the account, set up by
                        whoever opens the dashboard first, as PostHog's first sign-up: 200 {"logged_in": true} and a
                        new login in its cookie; 409 once one is set up, by this page or by the command, counted against
                        the address as a failed login attempt is; 429 while this address waits; 400 an email address
                        the registration's check refuses (register.email_ok), a password the command's rules refuse
                        (dashboard_password.problem, its sentence: the email address is one of its words), or a body
                        without both, none counted. The page sends the registration itself, after this, logged in
                        (api/registration.py)
    POST /api/login     {"email": "<text>", "password": "<text>"} (login-payload.schema.json): 200 {"logged_in": true}
                        and a new login in its cookie; 401 a wrong email address or a wrong password, one answer for
                        both, so that no answer says whether an address has the account; 429 while this address waits,
                        with Retry-After; 403 closed; 503 no account; 400 a body without both, neither counted nor
                        hashed. The password is hashed whatever the email address, so an answer's time does not say
                        which of the two was wrong
    POST /api/password  {"current": "<text>", "password": "<text>"} (password-payload.schema.json), with a login only
                        (routes.DASHBOARD): the settings page's "Change password". 200 {"logged_in": true}: the new
                        password set, every other browser's login ended and this browser's kept (Django's
                        update_session_auth_hash, which PostHog's change of password calls); 400 a wrong current
                        password (counted as a failed login attempt, with the same limits: a copied cookie guesses no
                        faster here), a new password the rules refuse (not counted), or a body without both; 429, 403
                        as for a login; 401 once the password was set again meanwhile, which ended this login too
    POST /api/logout    this browser's login ended: 200 {"logged_in": false}, and its cookie emptied; a login that
                        has ended already, or none, is answered the same, so a dead cookie goes too

and for the dashboard listener's checks (dashboard_server.py):

    password() -> Record | None          the password set (dashboard_password.current)
    logged_in(headers, now_ms) -> bool   whether the request carries a login that has not ended
    no_password() -> Response            503, with the address that sets one
    password_commands() -> str           the commands that set the password again on the server, in full, for each
                                         way of installing it (the answers here and doctor's lines name them)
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

The account is set up as a login is checked: once the limits let it, one at a time (HASHING), and looked for again
after the wait; checking that none is set and writing it are one write (BEGIN IMMEDIATE, dashboard_password.add), so
of two at once, or one beside the command in another process, only one sets it, and the other starts no login. Its
answers and its line in the log hold no password, no length of one and no hash.
"""
import threading
import time
from http import HTTPStatus

from agentcake import dashboard_logins, dashboard_password, ip_salt, login_limits, register, storage_config, store
from agentcake.api import answers
from agentcake.config import load_cfg
from agentcake.datafiles import load
from agentcake.netfacts import lb_headers
from agentcake.units import MS_PER_S, S_PER_MIN
from agentcake.wording import product, text

LIMITS = login_limits.AddressLimits()  # in memory: a restart starts the addresses' counts again, cake.db keeps the rest
HASHING = threading.Lock()
READING = threading.Lock()  # password(): one request at a time reads the password set and follows it
# The results an attempt's line names: a word each, for whoever reads or searches the log.
SUCCESS, WRONG, WAITS, CLOSED, NO_PASSWORD = "success", "wrong_password", "address_waits", "closed", "no_password"
PASSWORD_SET, TAKEN = "password_set", "password_taken"  # a sign-up's: the account set up, or one set up already
CHANGED, WRONG_CURRENT = "password_changed", "wrong_current_password"  # the settings page's change of password
LOGIN_FIELDS = ("email", "password")  # login-payload.schema.json's and signup-payload.schema.json's
CHANGE_FIELDS = ("current", "password")  # password-payload.schema.json's: the password set, and the new one
RETRY_AFTER, SET_COOKIE = "Retry-After", "Set-Cookie"  # protocol: RFC 9110 10.2.3 (seconds), RFC 6265 4.1


def settings():
    return load("data/login.json")


def clock_ms():
    return storage_config.now_ms()


def status(request):
    record = password()
    if record is None:
        return answers.ok({"logged_in": False, "password_set": False, **_first_form()})
    if logged_in(request.headers, clock_ms()):
        return answers.ok({"logged_in": True, "password_set": True, "email": record.email or "", "reset": _reset()})
    if dashboard_logins.closed(record):
        return _closed()
    return answers.ok({"logged_in": False, "password_set": True, "reset": _reset()})


def sign_up(request):
    """The account, from the dashboard's own page (the module docstring)."""
    email, sent = _sent_entries(answers.json_object(request), LOGIN_FIELDS, "bad_signup")
    key = _address_key(request.headers)
    refusal = _sign_up_refusal(password(), key)
    if refusal is not None:
        return refusal
    email = email.strip()
    if not register.email_ok(email):
        return answers.error(HTTPStatus.BAD_REQUEST, "register_bad_email")
    problem = dashboard_password.problem(sent, load_cfg(), email)
    if problem:
        return answers.error_text(HTTPStatus.BAD_REQUEST, problem)
    with HASHING:
        refusal = _sign_up_refusal(password(), key)  # again: set, or this address waiting, while this one waited
        if refusal is not None:
            return refusal
        record = dashboard_password.made(sent, clock_ms(), email)
        now = clock_ms()
        token = store.locked(lambda con: _first(con, record, now))
    if token is None:  # set meanwhile by the command, or another process: that one stays
        return _taken(key, now)
    _log(PASSWORD_SET, key, now)
    password()  # the new password's line in the log, and every address's count cleared, as for the command's
    answer = answers.ok({"logged_in": True})
    answer.headers[SET_COOKIE] = dashboard_logins.set_cookie(token)
    return answer


def log_in(request):
    email, sent = _sent_entries(answers.json_object(request), LOGIN_FIELDS, "bad_password")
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
        right = dashboard_password.matches(sent, record)  # hashed first, whatever the email address
        return _checked(right and dashboard_password.email_matches(email, record), record, key)


def change_password(request):
    """The settings page's "Change password", with a login (the module docstring)."""
    current, sent = _sent_entries(answers.json_object(request), CHANGE_FIELDS, "bad_change")
    key = _address_key(request.headers)
    record = password()
    refusal = _refusal(record, key)
    if refusal is not None:
        return refusal
    problem = dashboard_password.problem(sent, load_cfg(), record.email)
    if problem:
        return answers.error_text(HTTPStatus.BAD_REQUEST, problem)
    with HASHING:
        record = password()  # again, as for a login
        refusal = _refusal(record, key)
        if refusal is not None:
            return refusal
        now = clock_ms()
        if not dashboard_password.matches(current, record):
            counted = store.locked(lambda con: _write(con, False, record.salt, now))
            if counted is None:  # set again meanwhile: this login ended with it
                return answers.error(HTTPStatus.UNAUTHORIZED, "log_in")
            LIMITS.failed(key, now)
            _log(WRONG_CURRENT, key, now)
            return answers.error(HTTPStatus.BAD_REQUEST, "wrong_current_password")
        new = dashboard_password.made(sent, now, record.email)
        tokens = dashboard_logins.presented(request.headers)  # this browser's login stays: a planted value keeps nothing
        ended = store.locked(lambda con: dashboard_password.change(con, record.salt, new, tokens))
    if ended is None:
        return answers.error(HTTPStatus.UNAUTHORIZED, "log_in")
    LIMITS.succeeded(key)
    _log(CHANGED, key, now)
    password()  # the new password's line in the log, with the logins it ended, and every address's count cleared
    return answers.ok({"logged_in": True})


def log_out(request):
    tokens = dashboard_logins.presented(request.headers)  # each: one may be a value another subdomain planted
    if tokens:
        store.locked(lambda con: [dashboard_logins.end(con, token) for token in tokens])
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
    tokens = dashboard_logins.presented(headers)  # any: a value another subdomain planted may come first
    if not tokens:
        return False
    con = store.db()
    try:
        return dashboard_logins.any_live(con, tokens, now_ms)
    finally:
        con.close()


def no_password():
    return answers.error(HTTPStatus.SERVICE_UNAVAILABLE, "no_password", url=load_cfg()["dashboard_url"])


def _sent_entries(body, fields, entry):
    """The values of fields in a request's body, each a text that is not empty; else 400 with entry's sentence."""
    values = [body.get(field) for field in fields]
    if not all(isinstance(value, str) and value for value in values):
        raise answers.Refused(answers.error(HTTPStatus.BAD_REQUEST, entry))
    return values


def _first_form():
    """What the page asks for the account with: whether this data folder has registered (until it has, the
    registration is in the same form), and the registration's rules for what is typed (register.rules)."""
    con = store.db()
    try:
        registered = register.kept(con) is not None
    finally:
        con.close()
    rules = register.rules()
    return {"registered": registered, **{key: rules[key] for key in ("email_pattern", "email_max_chars", "company_max_chars")}}


def _sign_up_refusal(record, key):
    """The answer to a sign-up the limits do not let through, or that comes once a password is set (counted), logged;
    None when it may set one."""
    now = clock_ms()
    wait_ms = LIMITS.wait_ms(key, now)
    if wait_ms:
        _log(WAITS, key, now)
        return _waits(wait_ms)
    if record is not None:
        return _taken(key, now)
    return None


def _taken(key, now):
    LIMITS.failed(key, now)
    _log(TAKEN, key, now)
    return answers.error(HTTPStatus.CONFLICT, "password_taken", commands=password_commands())


def _first(con, record, now):
    """The account's first login, its cookie value; None when one is set up already (nothing written).
    BEGIN IMMEDIATE: no other connection sets one between dashboard_password.add's look and the commit."""
    con.execute("BEGIN IMMEDIATE")
    if not dashboard_password.add(con, record):
        return None
    return dashboard_logins.start(con, now)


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
    return answers.error(HTTPStatus.FORBIDDEN, "login_closed", tries=settings()["total_tries"],
                         commands=password_commands())


def _waits(wait_ms):
    one, more = answers.words()["login"]["minutes"]
    minutes = -(-wait_ms // (S_PER_MIN * MS_PER_S))  # whole minutes, rounded up: never "0 minutes"
    answer = answers.error(HTTPStatus.TOO_MANY_REQUESTS, "address_waits",
                           wait=one if minutes == 1 else more.format(n=minutes))
    answer.headers[RETRY_AFTER] = str(-(-wait_ms // MS_PER_S))
    return answer


def password_commands():
    """How to set the password again on the server, for each way of installing it (SERVER.md), each command in full:
    the answers here and doctor's lines say it (with Docker Compose, the bare command exists only inside the container,
    not in the server's terminal)."""
    words, command = answers.words()["login"], product()["command"]
    return words["commands"].format(docker=words["docker"].format(command=command),
                                    systemd=words["systemd"].format(command=command))


def _reset():
    """The login page's line under its card, after "Forgot password?": forgot it, or someone else set it up first."""
    return answers.words()["login"]["reset"].format(commands=password_commands())


def _log(result, key, now_ms):
    print(text("dashboard_login_log", time=_utc(now_ms), result=result, address=login_limits.log_name(key)), flush=True)


def _utc(ms):
    return time.strftime(settings()["log_time"], time.gmtime(ms / MS_PER_S))
