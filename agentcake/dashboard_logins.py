"""Logins to the dashboard at a web address (option A, SERVER.md), their cookie, and the wrong passwords in a row.

    start(con, now_ms) -> token          a new login: token_bytes of random data, which its cookie holds; cake.db keeps
                                         only the SHA-256 of it, with when the login began and when it ends
    live(con, token, now_ms) -> bool     whether token is a login that has not ended
    any_live(con, tokens, now_ms) -> bool    whether any of them is (presented's values: one may be planted)
    end(con, token)                      logging out: that login is gone
    end_others(con, tokens, now_ms) -> int   every login but those of tokens gone (a password changed in Settings:
                                         this browser stays logged in); how many that had not ended it ended
    set_cookie(token) / ended_cookie()   the Set-Cookie value of a new login, and the one that ends it in the browser
    presented(headers) -> [token]        every value of the dashboard's cookie a request carries, in order, each once
    failures(con) / failed(con)          the wrong passwords in a row from anywhere, and one more (the new count)
    succeeded(con)                       a login: the count starts again from 0
    closed(record) -> bool               total_tries reached: logging in is closed until a password is set again

A login lasts session_days (data/login.json) and is never extended, and logging out deletes it: PostHog 1.0's Django
sessions (two weeks, not renewed on use, deleted at logout; setting a password ends all of them, as
dashboard_password.replace does). Each login is a new value, never one a browser brought, so no one can hand the
browser a value of their own and wait for it to log in (session fixation). Only the hash is stored, so the database or a
backup gives no login that works. The cookie is __Host-agentcake_session: Secure, HttpOnly, SameSite=Lax, Path=/ and no
Domain; with the __Host- prefix a browser keeps it for this host name only, and no other subdomain of the site can set
it or write over it (OWASP's session management cheat sheet). An older browser still takes a nameless cookie that
another subdomain sets on the whole domain, "=__Host-agentcake_session=junk", and sends its value alone, which reads as
this cookie, before the real one when its path is longer: so every value a request carries is looked at, and a planted
one neither logs in (it is no login's) nor pushes the real login out; logging out ends each. Lax, not Strict: a link to the dashboard in an e-mail
opens it logged in, and another site still cannot send a POST that carries it.

The wrong passwords in a row are the failures column of the password's row (dashboard_password.py), with no address:
a restart keeps them, and setting a password starts them again from 0. At total_tries logging in is closed (NIST SP
800-63B-4 limits wrong passwords in a row to 100); the logins already made go on until they end. Each function works
inside the caller's transaction, and the caller commits.
"""
import hashlib
import secrets

from agentcake.datafiles import load
from agentcake.store import parts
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


def any_live(con, tokens, now_ms):
    """Whether any of tokens is a login that has not ended, asked in parts of what one statement takes."""
    digests = [_digest(token) for token in tokens if token]
    for part in parts(digests):
        row = con.execute(f"SELECT 1 FROM dashboard_logins WHERE hash IN ({', '.join('?' * len(part))}) "
                          "AND expires_ms > ? LIMIT 1", (*part, now_ms)).fetchone()
        if row is not None:
            return True
    return False


def end(con, token):
    if token:
        con.execute("DELETE FROM dashboard_logins WHERE hash = ?", (_digest(token),))


def end_others(con, tokens, now_ms):
    """Every login gone but the ones tokens are (a request's presented values: those that are no login's keep
    nothing). Returns how many of the logins it deleted had not ended at now_ms; those that had go too, uncounted."""
    con.execute("DELETE FROM dashboard_logins WHERE expires_ms <= ?", (now_ms,))
    kept = {_digest(token) for token in tokens if token}
    ended = 0
    for (digest,) in con.execute("SELECT hash FROM dashboard_logins").fetchall():
        if digest not in kept:
            ended += con.execute("DELETE FROM dashboard_logins WHERE hash = ?", (digest,)).rowcount
    return ended


def set_cookie(token):
    return _cookie(token, settings()["session_days"] * MS_PER_DAY // MS_PER_S)


def ended_cookie():
    return _cookie("", ENDED_AGE)


def presented(headers):
    """Every value of the dashboard's cookie in the Cookie headers of a request, in order, each once ([] for none): a
    pair must be exactly name=value (spaces around it only), and another cookie's name, however alike, is not read.
    All of them, not the first: one may be a nameless cookie another subdomain planted (the module docstring). Each is
    a hash and one lookup in parts (any_live), but no more than a browser keeps for one site (data/login.json's most_values): a request
    made to carry more costs no more."""
    cookie = settings()["cookie"]
    values = {}
    for line in headers.get_all(COOKIE_HEADER) or []:
        for pair in line.split(PAIRS):
            pair_name, separator, value = pair.strip().partition(NAME_VALUE)
            if separator and pair_name == cookie["name"] and value:
                values[value] = None
                if len(values) == cookie["most_values"]:
                    return list(values)
    return list(values)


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
