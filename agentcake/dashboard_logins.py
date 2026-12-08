"""Logins to the dashboard at a web address (option A, SERVER.md), their cookie, and the wrong passwords in a row.

    start(con, now_ms) -> token          a new login: token_bytes of random data, which its cookie holds; cake.db keeps
                                         only the SHA-256 of it, with when the login began and when it ends
    live(con, token, now_ms) -> bool     whether token is a login that has not ended
    end(con, token)                      logging out: that login is gone
    set_cookie(token) / ended_cookie()   the Set-Cookie value of a new login, and the one that ends it in the browser
    presented(headers) -> token | None   the value of the dashboard's cookie a request carries (the first, if more)
    failures(con) / failed(con)          the wrong passwords in a row from anywhere, and one more (the new count)
    succeeded(con)                       a login: the count starts again from 0
    closed(record) -> bool               total_tries reached: logging in is closed until a password is set again

A login lasts session_days (data/login.json) and is never extended, and logging out deletes it: PostHog 1.0's Django
sessions (two weeks, not renewed on use, deleted at logout; setting a password ends all of them, as
dashboard_password.replace does). Each login is a new value, never one a browser brought, so no one can hand the
browser a value of their own and wait for it to log in (session fixation). Only the hash is stored, so the database or a
backup gives no login that works. The cookie is __Host-agentcake_session: Secure, HttpOnly, SameSite=Lax, Path=/ and no
Domain; with the __Host- prefix a browser keeps it for this host name only, and no other subdomain of the site can set
it or write over it (OWASP's session management cheat sheet). Lax, not Strict: a link to the dashboard in an e-mail
opens it logged in, and another site still cannot send a POST that carries it.

The wrong passwords in a row are the failures column of the password's row (dashboard_password.py), with no address:
a restart keeps them, and setting a password starts them again from 0. At total_tries logging in is closed (NIST SP
800-63B-4 limits wrong passwords in a row to 100); the logins already made go on until they end. Each function works
inside the caller's transaction, and the caller commits.
"""
import hashlib
import secrets

from agentcake.datafiles import load
from agentcake.units import MS_PER_DAY, MS_PER_S

COOKIE_HEADER = "Cookie"  # protocol: where a browser sends its cookies (RFC 6265 5.4)
PAIRS, NAME_VALUE = ";", "="  # protocol: a Cookie header's separators (RFC 6265 4.2.1)
ENDED_AGE = 0  # protocol: Max-Age=0 makes a browser drop the cookie at once (RFC 6265 5.2.2)


def settings():
    return load("data/login.json")


def start(con, now_ms):
    """A new login, the logins that have ended deleted first; returns the value its cookie holds."""
    con.execute("DELETE FROM dashboard_logins WHERE expires_ms <= ?", (now_ms,))
    token = secrets.token_urlsafe(settings()["token_bytes"])
    con.execute("INSERT INTO dashboard_logins(hash, created_ms, expires_ms) VALUES (?, ?, ?)",
                (_digest(token), now_ms, now_ms + settings()["session_days"] * MS_PER_DAY))
    return token


def live(con, token, now_ms):
    if not token:
        return False
    row = con.execute("SELECT 1 FROM dashboard_logins WHERE hash = ? AND expires_ms > ?",
                      (_digest(token), now_ms)).fetchone()
    return row is not None


def end(con, token):
    if token:
        con.execute("DELETE FROM dashboard_logins WHERE hash = ?", (_digest(token),))


def set_cookie(token):
    return _cookie(token, settings()["session_days"] * MS_PER_DAY // MS_PER_S)


def ended_cookie():
    return _cookie("", ENDED_AGE)


def presented(headers):
    """The first value of the dashboard's cookie in the Cookie headers of a request, or None: a pair must be exactly
    name=value (spaces around it only), and another cookie's name, however alike, is not read. A browser keeps one
    cookie of this name for this host (the __Host- prefix: Path=/ and no Domain), so a request that brings more came
    from no browser; each value looked up costs a hash and a query, before any login, so only the first is."""
    name = settings()["cookie"]["name"]
    for line in headers.get_all(COOKIE_HEADER) or []:
        for pair in line.split(PAIRS):
            pair_name, separator, value = pair.strip().partition(NAME_VALUE)
            if separator and pair_name == name and value:
                return value
    return None


def failures(con):
    row = con.execute("SELECT failures FROM dashboard_password").fetchone()
    return row[0] if row else 0


def failed(con):
    """One more wrong password: the new count (0 when no password is set, which no request can get wrong)."""
    con.execute("UPDATE dashboard_password SET failures = failures + 1")
    return failures(con)


def succeeded(con):
    con.execute("UPDATE dashboard_password SET failures = 0")


def closed(record):
    """Whether logging in is closed for the password record (dashboard_password.current)."""
    return record is not None and record.failures >= settings()["total_tries"]


def _cookie(value, max_age_s):
    cookie = settings()["cookie"]
    return f"{cookie['name']}={value}; Max-Age={max_age_s}; {cookie['attributes']}"


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()
