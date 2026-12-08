"""`agentcake delete --session <id> | --visitor <session id> [--dry-run]`.

A session is one visit, every tab of one browser, and goes whole. --session takes an id read off the dashboard,
--visitor an id as a site read it in the visitor's browser (a consent banner can read `cake_sid`, the tab's session,
or `cake_bsid`, the browser's, before it calls window.cake.stop() and hand it to the site's server); either deletes
every tab session of the visit it names (delete.py). Either can be given several times.

run(ids, dry_run) deletes them where it is safe (delete.py says what goes): in this process when no cake runs on this
data folder, else by asking the running cake (POST /api/delete on the local page's own address, which only this
computer can reach: daemon.ask), so that one process writes the database and the chunk files. A pid file naming a live
process (processes.alive) that does not answer as cake stops it: that cake might be on another port, and two writers
would damage the chunk files. --dry-run only reads, so it runs here either way, unless the database an older cake made
must first be set up, which writes it (store.db()). The exit code is 0 when something was deleted (or would be), 1
when nothing was recorded under any id, the running cake refused, another process owns the data folder (locks.owner),
or traces may be left (the database file could not be rewritten, or a reader kept its write-ahead log). A deletion in
this process that stops at a file it cannot change says which file, and that a second run finishes what is left
(delete.py): another program is using it (on Windows, a file another program has open: a virus scan, a backup or sync
tool, an editor; on any system, the database while another program writes to it), or the system's own words for
anything else.
"""
import sqlite3

from agentcake import daemon, delete, locks, paths, processes
from agentcake.config import base_url, load_cfg
from agentcake.datafiles import sizes
from agentcake.wording import text

FLAGS = ("--session", "--visitor")
DRY_RUN = "--dry-run"
IN_USE_WINDOWS = (32, 33)  # protocol: Windows system error codes ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
IN_USE_SQLITE = (5, 6)  # protocol: SQLite's primary result codes SQLITE_BUSY, SQLITE_LOCKED
SQLITE_PRIMARY = 0xFF  # protocol: an extended result code is its primary code in the low 8 bits


class DeleteFailed(RuntimeError):
    """The running cake answered with an error."""


def parse(args):
    """(ids, dry_run) from the arguments; ValueError with what to print when they are not a delete command."""
    ids, dry_run, rest = [], False, list(args)
    while rest:
        word = rest.pop(0)
        if word == DRY_RUN:
            dry_run = True
        elif word in FLAGS and rest:
            ids.append(rest.pop(0))
        else:
            raise ValueError(text("delete_usage"))
    bad = [i for i in ids if not delete.valid_id(i)]
    if bad:
        raise ValueError(text("delete_bad_id", id=bad[0], max=sizes()["max_chars"]["session_id"]))
    if not ids:
        raise ValueError(text("delete_usage"))
    return ids, dry_run


def run(ids, dry_run=False):
    c = load_cfg()
    here = daemon.running_here(c)  # the cake checked is the one asked below
    if dry_run:
        try:
            return report(delete.preview(ids), dry_run=True)
        except locks.Owned as owned:  # the database had to be set up first, and another process owns the folder
            print(owned)
            return 1
    if not here:
        pid = _live_pid()
        if pid is not None:
            print(text("delete_unsure_running", pid=pid, pid_file=paths.tilde(paths.pid_file()), port=c["port"]))
            return 1
        try:
            return report(delete.delete_sessions(ids))
        except locks.Owned as owned:  # another process owns the data folder: nothing was changed
            print(owned)
            return 1
        except delete.WipeRefused as refused:
            print(text("delete_refused", error=refused))
            return 1
        except (OSError, sqlite3.OperationalError) as error:  # a file it could not change: the deletion stopped there
            print(could_not_change(error))
            return 1
    try:
        return report(ask_running_cake(base_url(c), ids, c["delete_timeout_s"]))
    except DeleteFailed as failed:
        print(text("delete_failed_remote", error=failed))
        return 1


def could_not_change(error):
    """What to say when the deletion in this process stopped at a file: the file, when another program is using it
    (os.replace names the file it replaces second), else the error's own words."""
    if isinstance(error, sqlite3.Error):
        if (getattr(error, "sqlite_errorcode", 0) & SQLITE_PRIMARY) in IN_USE_SQLITE:
            return text("delete_file_in_use", file=paths.tilde(paths.db_file()))
        return text("delete_file_error", error=f"{paths.tilde(paths.db_file())}: {error}")
    file = error.filename2 or error.filename
    if file and getattr(error, "winerror", None) in IN_USE_WINDOWS:
        return text("delete_file_in_use", file=paths.tilde(file))
    return text("delete_file_error", error=error)


def ask_running_cake(base, ids, timeout):
    """The running cake's answer to POST /api/delete for these ids, sent as this computer's own page would send it."""
    try:
        return daemon.ask(base, "/api/delete", {"sessions": ids}, timeout)
    except daemon.ErrorAnswer as error:
        raise DeleteFailed(str(error)) from error
    except OSError as error:  # refused, reset, timed out
        raise DeleteFailed(str(error)) from error


def report(result, dry_run=False):
    """Print what was deleted (or would be); returns the exit code."""
    found = False
    for item in result["sessions"]:
        if item["found"]:
            found = True
            entry = "delete_would" if dry_run else "delete_done"
            print(text(entry, id=item["id"], rows=sum(item["rows"].values()), chunks=item["chunks"],
                       bytes=item["chunk_bytes"]))
        else:
            print(text("delete_nothing", id=item["id"]))
    backup_rows = sum(backup["rows"] for backup in result["backups"])
    if backup_rows:
        found = True
        print(text("delete_backups_would" if dry_run else "delete_backups", rows=backup_rows,
                   files=sum(1 for backup in result["backups"] if backup["rows"])))
    if result["log_lines"]:
        found = True
        print(text("delete_log_would" if dry_run else "delete_log", lines=result["log_lines"],
                   log=paths.tilde(paths.log_file())))
    reclaim = result.get("reclaim")
    if reclaim:
        print(text("delete_reclaim", deleted=reclaim["deleted"], compacted=reclaim["compacted"],
                   bytes=reclaim["freed_bytes"]))
    left = _traces_left(result)  # said even when nothing was found here: a run again finds nothing and still may fail
    return 0 if found and not left else 1


def _traces_left(result):
    """True (and why, printed) when a backup could not be cleaned, the database or a backup could not be rewritten or
    its write-ahead log emptied, or cake.log could not be rewritten."""
    left = False
    for name, outcome in [(paths.tilde(paths.db_file()), result.get("database"))] + \
                         [(backup["file"], backup) for backup in result["backups"]]:
        if outcome and outcome.get("cleaned") is False:
            print(text("delete_backup_failed", file=name, error=outcome["error"]))
            left = True
        elif outcome and outcome.get("error"):
            print(text("delete_not_rewritten", file=name, error=outcome["error"]))
            left = True
        elif outcome and not outcome.get("log_cleared", True):
            print(text("delete_wal_busy", file=name))
            left = True
    if result.get("log_error"):
        print(text("delete_log_failed", log=paths.tilde(paths.log_file()), error=result["log_error"]))
        left = True
    return left


def _live_pid():
    """The pid in $CAKE_HOME/cake.pid when that process is alive, else None."""
    try:
        pid = processes.read_pid(paths.pid_file())
    except (OSError, ValueError):
        return None
    return pid if processes.alive(pid) else None
