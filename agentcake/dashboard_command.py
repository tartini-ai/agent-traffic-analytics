"""`agentcake dashboard password`: sets the account of the dashboard at a web address again (option A, SERVER.md), its
email address and its password. The account is first set up on the dashboard's own page by whoever opens it first
(api/login.py sign_up); this command is how the owner sets it again: a forgotten password, an account someone else set
up first, or logging in closed after total_tries.

    run(args) -> exit status     args: the words after `dashboard`, which must be exactly ["password"]

The site owner runs it on the server, in a terminal: with Docker Compose `docker compose exec agentcake python3 -I -m
agentcake dashboard password` in the release folder, with systemd `sudo -u cake env CAKE_HOME=/var/lib/cake python3 -I
/opt/cake/app/agentcake/__main__.py dashboard password`. It never asks for the old password, as Django's
changepassword, which PostHog 1.0's owner used, never does: whoever can run commands on the server is the owner. It
shows the account's email address and asks for one (Enter keeps it; a new one replaces it, so the owner takes back an
account someone else set up; with no account yet one must be typed, held to the registration's check,
register.email_ok). Then it asks for the new password twice without showing it (getpass): a terminal has no eye to
show what was typed, as the page has. The password comes from nowhere else: no argument and no environment variable,
so it stays out of the shell's history and the list of processes. Without a terminal (the input is not one) it refuses
before it asks anything, so nothing piped in is read (a coding agent gives the command; the owner types the
password); getpass's own warning that it cannot hide what is typed refuses too. The first entry is checked against
dashboard_password.problem (the email address is one of its words) before the second is asked for, and the second must
be the same password as the login compares one (dashboard_password.same: after NFKC, so an e with its accent pasted is
the one typed). It is refused until dashboard_listen and dashboard_url are both set as config set saves them, the two
settings the dashboard listener opens on (an account for a dashboard that never opens opens nothing; config.json
written by hand is held to config set's rules, as the listener holds it), giving the config set command of each one
not set, and only of those (one set already, dashboard_listen on [::1] for one, is not to be moved); and when this
Python's hashlib has no scrypt, which AgentCake's start does not need. A new email address here sends no
registration: the registration is the data folder's, sent once (register.py).

Setting it (dashboard_password.replace) ends every login, starts the failed login attempts counted again from 0, which
opens logging in again after total_tries, and takes effect at once: the dashboard listener reads the account on each
request, and logs the change. What it prints says each of these. The listener itself opens when AgentCake starts with
both settings, so its last line, a line of its own, says to restart AgentCake when they are newer than the run. What it
prints never holds the password.
"""
import getpass
import sys
import warnings

from agentcake import config, dashboard_password, register, store
from agentcake.config import load_cfg
from agentcake.storage_config import now_ms
from agentcake.wording import text

SUBCOMMAND = "password"
# copy.en.json: the config set command that sets each of config.DASHBOARD_SETTINGS, with an example value
SET_COMMANDS = {"dashboard_listen": "dashboard_set_listen", "dashboard_url": "dashboard_set_url"}
EXIT_USAGE = 2  # protocol: exit status of a command-line usage error (POSIX utilities, argparse), as cli.py's


def run(args):
    if list(args) != [SUBCOMMAND]:
        print(text("dashboard_usage"))
        return EXIT_USAGE
    c = load_cfg()
    unset = [key for key in config.DASHBOARD_SETTINGS if not c.get(key)]
    if unset:
        return _refused("dashboard_password_no_address", *(SET_COMMANDS[key] for key in unset))
    wrong = config.refused(c, config.DASHBOARD_SETTINGS)
    if wrong:
        print(text("dashboard_invalid", key=wrong[0], value=c[wrong[0]], rule=wrong[1]), file=sys.stderr)
        return _refused("dashboard_password_not_set")
    if not dashboard_password.available():
        return _refused("dashboard_password_no_scrypt")
    if not _terminal():  # before anything is asked: what a pipe holds stays unread
        return _refused("dashboard_password_no_terminal")
    try:
        email = _email(_account_email())
        if not register.email_ok(email):
            return _refused("dashboard_email_invalid", "dashboard_password_not_set")
        first = _ask("dashboard_password_prompt")
        problem = dashboard_password.problem(first, c, email)
        if problem:
            print(problem, file=sys.stderr)
            return _refused("dashboard_password_not_set")
        if not dashboard_password.same(_ask("dashboard_password_again"), first):
            return _refused("dashboard_password_mismatch")
    except getpass.GetPassWarning:
        return _refused("dashboard_password_no_terminal")
    except (EOFError, KeyboardInterrupt):  # Ctrl+D or Ctrl+C at a prompt
        print(file=sys.stderr)
        return _refused("dashboard_password_not_set")
    ended = _set(first, email)
    print(text("dashboard_account_set", email=email))
    print(text("dashboard_logins_ended", count=ended))
    print(text("dashboard_failures_reset"))
    print(text("dashboard_password_now", url=c["dashboard_url"]))
    print(text("dashboard_password_restart"))
    return 0


def _terminal():
    """Whether the person types into a terminal: the input is one (not a pipe, a file or nothing)."""
    return sys.stdin is not None and sys.stdin.isatty()


def _account_email():
    """The account's email address, said first; None when there is none yet (none set up, or set up by a 0.6.5
    candidate, before the account had one)."""
    con = store.db()
    try:
        record = dashboard_password.current(con)
    finally:
        con.close()
    email = record.email if record else None
    print(text("dashboard_account", email=email) if email else text("dashboard_account_none"))
    return email


def _email(kept):
    """The email address the person types, shown as typed, spaces around it dropped; Enter keeps kept, when there
    is one."""
    typed = input(text("dashboard_email_keep_prompt" if kept else "dashboard_email_prompt")).strip()
    return typed or kept or ""


def _ask(prompt):
    """What the person types after prompt, unseen; GetPassWarning when getpass cannot hide it (no terminal)."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(text(prompt))


def _set(password, email):
    con = store.db()
    try:
        return dashboard_password.replace(con, dashboard_password.made(password, now_ms(), email))
    finally:
        con.close()


def _refused(entry, *then):
    """entry's sentence, then each of then's on a line of its own (the commands to run), on stderr; exit status 1."""
    for line in (entry, *then):
        print(text(line), file=sys.stderr)
    return 1
