"""The dashboard's one account (the dashboard at a web address, option A, SERVER.md): an email address and a password,
the password kept as scrypt's hash. The email address is the login name, as in PostHog; there is one account and no
organization. The first one is set up on the dashboard's own page by whoever opens it first (api/login.py sign_up, as
PostHog's first sign-up); `agentcake dashboard password` (dashboard_command.py) on the server sets it again, its email
address too, and the settings page changes the password (api/login.py change_password).

    available() -> bool                  whether this Python has hashlib.scrypt: it needs Python built with OpenSSL
                                         (macOS's own /usr/bin/python3, built on LibreSSL, has none)
    problem(password, c, email) -> str | None   why a new password is refused, in the command's words; None when it
                                         is not
    made(password, now_ms, email) -> Record     a new record: scrypt's parameters from data/login.json, a salt of its
                                         own, and the email address as typed, spaces around it dropped
    matches(password, record) -> bool    whether password is the one the record was made from
    email_matches(email, record) -> bool whether email is the record's, compared in lower case (casefold), spaces around
                                         it dropped; never for a record without one (a 0.6.5 candidate's: no login
                                         opens it until the command sets the account again)
    same(password, other) -> bool        whether two entries are one password, as matches compares them (the command's
                                         second entry against its first)
    current(con) -> Record | None        the password set, with the wrong passwords in a row since (failures)
    add(con, record) -> bool             sets it only while none is set, inside the caller's BEGIN IMMEDIATE: whether
                                         it did (the page's sign-up)
    replace(con, record) -> int          sets it, ends every login and starts failures again from 0, committed; how
                                         many logins it ended: those still open at the record's set_ms (one past its
                                         days had ended already, and goes too)
    change(con, salt, record, tokens) -> int | None    the settings page's new password: as replace, but the logins of
                                         tokens (this browser's) stay; None, nothing written, when the record set is no
                                         longer the one with salt (set again meanwhile, which ended this login too)
    forget(con, now_ms)                  the password and every login gone, committed: option B again (server.py)

A password is hashed as UTF-8 after NFKC normalization (NIST SP 800-63B-4 asks for NFKC or NFKD): an é typed as one
character or as an e and its accent is the same password. Half of a UTF-16 pair, which JSON can carry ("\\ud800") and
UTF-8 cannot, is hashed as its three bytes (surrogatepass): such a password is a wrong one, never an error. The
parameters and the salt are kept with the hash, so a record made before data/login.json's parameters change still
matches, and hmac.compare_digest compares hashes in a time that does not depend on how much of them agrees. PostHog 1.0
kept Django's PBKDF2-SHA256; scrypt also takes memory (16 MiB with these parameters), which makes guessing on graphics
cards harder, and OWASP's password storage cheat sheet ranks it above PBKDF2. A new password follows NIST SP 800-63B-4:
at least min_chars characters (code points, not bytes; counted as typed and once normalized, and the shorter count must
reach it, as NFKC writes some characters as several: U+FDFA as 18), no rule on kinds of characters, none of a short
list of words from the context (refused_words: the product's name and command, the website's domain, the dashboard's
host name, the account's email address), compared as letters and digits in lower case so that "Agent-Cake" counts too,
and not one character repeated, as typed or once normalized (U+2474 typed 15 times is "(1)" 15 times). Only the whole
email address is a refused word: a short part of it, the "jo" before an @, would refuse many good passwords.

The record is the one row of the dashboard_password table (schema.sql), not a row of the settings table: a deletion
rewrites a deleted session's id wherever the settings' values name it (delete_rows.scrub_settings), and a visitor
chooses the id ("salt", "scrypt"). A record replaced or forgotten leaves the files too, as a replaced address salt does
(ip_salt.py): written with secure_delete on and committed, then the write-ahead log emptied into cake.db.
"""
import contextlib
import hashlib
import hmac
import secrets
import unicodedata
from collections import namedtuple
from urllib.parse import urlsplit

from agentcake import dashboard_logins, store
from agentcake.datafiles import load
from agentcake.storage_config import now_ms as clock_ms
from agentcake.wording import product, text

ALGORITHM = "scrypt"  # protocol: the key derivation hashlib.scrypt computes (RFC 7914)
NORMAL_FORM = "NFKC"  # protocol: a normalization NIST SP 800-63B-4 names for a password before it is hashed
ENCODING = "utf-8"  # protocol: the bytes a password is hashed as
SURROGATES = "surrogatepass"  # protocol: Python's error handler that writes a lone surrogate as its 3 bytes
# OpenSSL refuses a scrypt that needs more memory than maxmem, and counts 128·r·(N + p + 2) bytes (RFC 7914's blocks:
# p of them and N + 2 more): hashlib is allowed data/login.json's maxmem_times that.
SCRYPT_BLOCK_BYTES, SCRYPT_EXTRA_BLOCKS = 128, 2  # protocol: scrypt's block of 128·r bytes, and its 2 working blocks

Record = namedtuple("Record", "algorithm n r p salt hash set_ms logins_ended failures email", defaults=(0, 0, None))
EMAIL_WORD = "email"  # the refused word data/login.json writes {email}: said as "your email address", not as typed


def settings():
    """data/login.json: the parameters, the rules and the numbers of the dashboard's login."""
    return load("data/login.json")


def available():
    return hasattr(hashlib, "scrypt")


def problem(password, c, email):
    """Why password cannot be the dashboard password, as a sentence the command prints, or None. c: the settings,
    for the website's domain and the dashboard's host name; email: the account's email address (None: none yet)."""
    rules = settings()
    if len(password) > rules["max_chars"]:  # refused as typed: nothing else reads it
        return text("dashboard_password_long", max=f"{rules['max_chars']:,}")
    typed, password = password, _normal(password)
    if min(len(typed), len(password)) < rules["min_chars"]:
        return text("dashboard_password_short", min=rules["min_chars"])
    if len(set(typed)) == 1 or len(set(password)) == 1:
        return text("dashboard_password_one_character")
    kept = _letters(password)
    for key, word in _context_words(c, email):
        if _letters(word) and _letters(word) in kept:
            return text("dashboard_password_email") if key == EMAIL_WORD else text("dashboard_password_word", word=word)
    return None


def made(password, now_ms, email):
    params = settings()["scrypt"]
    salt = secrets.token_bytes(params["salt_bytes"])
    digest = _scrypt(password, salt, params["n"], params["r"], params["p"], params["hash_bytes"])
    return Record(ALGORITHM, params["n"], params["r"], params["p"], salt.hex(), digest.hex(), now_ms, email=email.strip())


def matches(password, record):
    """Whether password is the record's, hashed with the record's own parameters and salt; one longer than a password
    may be (max_chars) is not, and is not read."""
    if record.algorithm != ALGORITHM or len(password) > settings()["max_chars"]:
        return False
    expected = bytes.fromhex(record.hash)
    digest = _scrypt(password, bytes.fromhex(record.salt), record.n, record.r, record.p, len(expected))
    return hmac.compare_digest(digest, expected)


def email_matches(email, record):
    """Whether email is the record's email address. In a time that does not depend on how much of them agrees, as
    the hash is compared: the password is hashed either way (api/login.py), so an answer's time says nothing of which
    of the two was wrong."""
    if not record.email:
        return False
    return hmac.compare_digest(_email(email).encode(ENCODING, SURROGATES), _email(record.email).encode(ENCODING, SURROGATES))


def same(password, other):
    return _normal(password) == _normal(other)


def current(con):
    row = con.execute(f"SELECT {', '.join(Record._fields)} FROM dashboard_password").fetchone()
    return Record(*row) if row else None


def replace(con, record):
    """Set record as the password: every login ends, and the wrong passwords counted start again from 0. Returns how
    many logins it ended, those still open at record.set_ms, which the record keeps for the server's log
    (api/login.py). They are counted as they are deleted, in the one write that sets the password (its first DELETE
    begins it, and no other connection writes until it is committed): a login the server starts meanwhile is counted,
    or is never started, as the password it was checked against is gone by then (api/login.py _write)."""
    with _for_good(con, record.set_ms):
        con.execute("DELETE FROM dashboard_logins WHERE expires_ms <= ?", (record.set_ms,))  # ended already: uncounted
        ended = con.execute("DELETE FROM dashboard_logins").rowcount
        values = record._replace(logins_ended=ended, failures=0)
        con.execute(f"INSERT OR REPLACE INTO dashboard_password(id, {', '.join(Record._fields)}) "
                    f"VALUES (1, {', '.join('?' * len(Record._fields))})", values)
    return ended


def change(con, salt, record, tokens):
    """Set record as the password from the settings page: as replace, but the logins of tokens stay (this browser's:
    Django's update_session_auth_hash). Returns how many logins it ended; None, and nothing written, when the record set
    is no longer the one with salt, the password checked: set again meanwhile, which ended this browser's login too.
    BEGIN IMMEDIATE: no other connection sets one between this look and the commit."""
    with _for_good(con, record.set_ms):
        con.execute("BEGIN IMMEDIATE")
        now = current(con)
        if now is None or now.salt != salt:
            return None
        ended = dashboard_logins.end_others(con, tokens, record.set_ms)
        values = record._replace(logins_ended=ended, failures=0)
        con.execute(f"INSERT OR REPLACE INTO dashboard_password(id, {', '.join(Record._fields)}) "
                    f"VALUES (1, {', '.join('?' * len(Record._fields))})", values)
    return ended


def add(con, record):
    """Set record as the password only while none is set: whether it did. Inside the caller's transaction, which must
    have begun with BEGIN IMMEDIATE, so that no other connection (another request, the command, another process) sets
    one between this look and the caller's commit; a second one finds the first's and sets nothing. A login left
    without a password (none can be: forget and replace delete them all) is deleted with it, and counted as replace
    counts them."""
    if current(con) is not None:
        return False
    ended = con.execute("DELETE FROM dashboard_logins").rowcount
    con.execute(f"INSERT INTO dashboard_password(id, {', '.join(Record._fields)}) "
                f"VALUES (1, {', '.join('?' * len(Record._fields))})", record._replace(logins_ended=ended, failures=0))
    return True


def forget(con, now_ms=None):
    with _for_good(con, clock_ms() if now_ms is None else now_ms):
        con.execute("DELETE FROM dashboard_password")
        con.execute("DELETE FROM dashboard_logins")


@contextlib.contextmanager
def _for_good(con, now_ms):
    """The writes made inside, committed with secure_delete on (an old cell is zeroed, not only unlinked); then the
    write-ahead log emptied into cake.db, so that neither file keeps the old record (a reader still in the log stops
    that, and the next maintenance round empties it: store.empty_log). The connection's own secure_delete is put back."""
    secure_delete = con.execute("PRAGMA secure_delete").fetchone()[0]
    con.execute("PRAGMA secure_delete=ON")
    try:
        yield
        store.mark_checkpoint_due(con, now_ms)
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.execute(f"PRAGMA secure_delete={secure_delete}")
    store.empty_log(con)


def _scrypt(password, salt, n, r, p, length):
    maxmem = settings()["scrypt"]["maxmem_times"] * SCRYPT_BLOCK_BYTES * r * (n + p + SCRYPT_EXTRA_BLOCKS)
    return hashlib.scrypt(_normal(password).encode(ENCODING, SURROGATES), salt=salt, n=n, r=r, p=p, maxmem=maxmem,
                          dklen=length)


def _normal(password):
    return unicodedata.normalize(NORMAL_FORM, password)


def _email(email):
    return email.strip().casefold()


def _letters(words):
    """The letters and digits of words, in lower case: what a refused word is compared as."""
    return "".join(char for char in words.casefold() if char.isalnum())


def _context_words(c, email):
    """refused_words with this installation's values filled in, each with the name of its value ("email" for the
    account's address); a value not set gives an empty word, which no password holds."""
    values = dict(product(), site_domain=urlsplit("//" + (c.get("site_domain") or "")).hostname or "",
                  dashboard_host=urlsplit(c.get("dashboard_url") or "").hostname or "", email=(email or "").strip())
    return [(word.strip("{}"), word.format(**values)) for word in settings()["refused_words"]]
