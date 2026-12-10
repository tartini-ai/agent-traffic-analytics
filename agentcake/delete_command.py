"""`agentcake delete --session <id> | --visitor <session id> [--dry-run]`.

A session is one visit, every tab of one browser, and goes whole. --session takes an id read off the dashboard,
--visitor an id as a site read it in the visitor's browser (a consent banner can read `cake_sid`, the tab's session,
or `cake_bsid`, the browser's, before it calls window.cake.stop() and hand it to the site's server); either deletes
every tab session of the visit it names (delete.py). Either can be given several times.

run(ids, dry_run) deletes them where it is safe (delete.py says what goes): in this process when no cake runs on this
data folder, else by asking the running cake (POST /api/delete on the local page's own address, which only this computer
can reach: daemon.ask), so that one process writes the database and the chunk files; the request names the id of the
process whose health was checked, and another process (another folder's cake that took the port since) refuses it and
deletes nothing (api/deletion.py). An answer of this folder that is neither a cake's naming its id nor an AgentCake's
from before 0.6.5 (which names none and is asked as before) stops it too (local_answers.known): asked without an id, a
cake that took the port since would delete. It names the command that finds the program on the port, to stop it. A pid
file naming a live process (processes.alive) that does not answer as cake stops it: that cake might be on another port,
and two writers would damage the chunk files; where no connection to the local page is allowed at all (an AI tool's
sandbox, a firewall, or no route: doctor.connect's BLOCKED), it says what to do in each case instead (delete_blocked),
as stop does. --dry-run only reads, so it runs here either way, unless the database an older cake made must first be set
up, which writes it (store.db()): while an AgentCake from before 0.6.5 runs on this folder (it takes no owner.lock, and
still writes that database), the dry run says to stop it first, and looks at nothing. A pid file naming a live process
that does not answer stops it too, with the run's own words: that process may be such an AgentCake, one this command
cannot reach (blocked, on another port, still starting).
The exit code is 0 when something was deleted (or would be), or an earlier run's deletion of an id was finished (or
would be: delete.py, its rows were gone already); 1 when nothing was recorded under any id, the running cake refused or
gave an answer it cannot check, an older cake runs during a dry run, another process owns the data folder (locks.owner),
or traces may be left (the database file could not be rewritten, or a reader kept its write-ahead log). The running
cake's own error (500 and up: api/deletion.py answers 500 for an error after the rows' commit too), or its answer lost
or cut short on the way back, may follow a deletion done in part: delete says so, and that a second run finishes it
once the problem the error names is fixed (a file in use stops it again), or a minute later after a timeout (the cake
may still be deleting), where a refusal (below 500) or a request that never went out whole (urllib's URLError) deleted
nothing, and a second run asks again (the cake that answers then, or none); where the cake asked still answers after
its refusal, that refusal holds (replay data that does not match its table), and delete says so (an AgentCake from
before 0.6.5 names no id: while one still answers). A deletion in
this process that stops at a file it cannot change says which file, and that a second run finishes what is left
(delete.py): another program is using it (on Windows, a file another program has open: a virus scan, a backup or sync
tool, an editor; on any system, the database while another program writes to it), on Windows one whose opening was
refused without Windows' own code, in use or read-only (open() goes through the C runtime, which gives both errno EACCES
and drops that code), or the system's own words for anything else (SQLite's, with the database's name, for a database
damaged on the disk too). Settings that cannot be read stop it before anything is deleted, in the error's own words,
which name the file (on Windows, open() refuses a file another program holds as it refuses any file, EACCES). A dry run
stopped by a file says so in the error's words, as a look that changed nothing, and names one another program is using,
as a run does (PREVIEW); a backup it could not read is said to be unchecked; only the preview is in its try, so an
answer that cannot be printed is not said to be a check that failed. A file VACUUM could not rewrite is said with what
to do by SQLite's code (delete_rows.rewrite): it was in use (by another program, or by another deletion in the same
server), the disk had no room for VACUUM's copy, or the error's own words; only a full disk asks for disk space.
A database SQLite itself finds damaged, or no database at all, says how to go on in both: no run deletes from it. So
does the running cake's own error that gives SQLite's words for one (api/deletion.py answers them as they are).
"""
import errno
import re
import sqlite3
import urllib.error
from http import HTTPStatus

from agentcake import daemon, delete, local_answers, locks, paths, processes
from agentcake.config import base_url, load_cfg
from agentcake.datafiles import sizes
from agentcake.wording import text

FLAGS = ("--session", "--visitor")
DRY_RUN = "--dry-run"
IN_USE_WINDOWS = (32, 33)  # protocol: Windows system error codes ERROR_SHARING_VIOLATION, ERROR_LOCK_VIOLATION
IN_USE_SQLITE = (5, 6)  # protocol: SQLite's primary result codes SQLITE_BUSY, SQLITE_LOCKED
SQLITE_PRIMARY = 0xFF  # protocol: an extended result code is its primary code in the low 8 bits
DAMAGED_SQLITE = (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB)  # SQLite's codes: a damaged file, or no database
# protocol: SQLite's own words for those codes (sqlite3_errstr's, and a damaged schema's), as an error's words begin
DAMAGED_WORDS = re.compile(r"database disk image is malformed|file is not a database|malformed database schema \(")
PREVIEW = ("delete_preview_in_use", "delete_preview_error", None)  # what could_not_change() says of a dry run's file


class DeleteFailed(RuntimeError):
    """The running cake refused the request, or never got it whole: nothing was deleted."""


class DeleteRefused(DeleteFailed):
    """The process on the port answered with a refusal (below 500): nothing was deleted."""


class DeleteUnfinished(RuntimeError):
    """The running cake did not say that it finished: an error of its own, or its answer lost or cut short on the way
    back. Part may be deleted, and a second run finishes it (delete.py)."""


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
    try:
        c = load_cfg()
    except OSError as error:  # config.json, which another program may hold (files.read_text tried again)
        print(text("delete_preview_error" if dry_run else "delete_not_started_error", error=error))
        return 1
    answer = daemon.running(c)
    health = answer if local_answers.here(answer) else None  # the cake checked is the one asked below, by its id
    pid = _live_pid() if health is None else None
    if pid is not None:  # a live process that does not answer: the run stops here, and its dry run says so
        print(_not_asked(c, pid, answer))
        return 1
    if dry_run:
        if local_answers.older(health):  # it takes no owner.lock: a set-up here would change its database under it
            print(text("delete_dry_run_older", version=health["version"], launcher=paths.launcher()))
            return 1
        try:
            preview = delete.preview(ids)
        except locks.Owned as owned:  # the database had to be set up first, and another process owns the folder
            print(owned)
            return 1
        except (OSError, sqlite3.Error) as error:  # a file it could not read (a database damaged on the disk too)
            print(could_not_change(error, *PREVIEW))
            return 1
        return report(preview, dry_run=True)
    if health is not None and not local_answers.known(health):  # no cake this command can check: asked nothing
        print(text("delete_unchecked", port=c["port"], folder=paths.tilde(paths.home())))
        return 1
    if health is None:
        try:
            result = delete.delete_sessions(ids)
        except locks.Owned as owned:  # another process owns the data folder: nothing was changed
            print(owned)
            return 1
        except delete.WipeRefused as refused:
            print(text("delete_refused", error=refused))
            return 1
        except (OSError, sqlite3.Error) as error:  # a file it could not change (a database damaged on the disk too)
            print(could_not_change(error))
            return 1
        return report(result)  # a print that fails here (a terminal gone) is no file the deletion stopped at
    try:
        result = ask_running_cake(base_url(c), ids, c["delete_timeout_s"], health.get("pid"))
    except DeleteRefused as refused:  # the cake asked still answers: its refusal holds (another process's goes)
        since = daemon.running(c)  # a cake before 0.6.5 names no id: one that still answers here refuses again
        held = local_answers.answers_as(since, health["pid"]) if local_answers.current(health) else \
            local_answers.older(since)
        print(text("delete_refused_remote" if held else "delete_failed_remote", error=refused))
        return 1
    except DeleteFailed as failed:
        print(text("delete_failed_remote", error=failed))
        return 1
    except DeleteUnfinished as unfinished:  # SQLite's words for a damaged database: no second run finishes it
        damaged = DAMAGED_WORDS.match(str(unfinished))
        print(_damaged(unfinished) if damaged else text("delete_unfinished_remote", error=unfinished))
        return 1
    return report(result)


def _not_asked(c, pid, answer):
    """Why delete changes nothing while process pid, which cake.pid names, runs and no cake of this folder answers
    (answer: the health answer on the port, or None): where the cake that answers has its id but another folder
    (local_answers.elsewhere), that folder and the pid file to delete, while owner.lock is free (held by another
    process, the cake may be this folder's by another name, as daemon._not_checked says: that process is named); where
    no connection to the local page is allowed at all (doctor.connect's
    BLOCKED), what to do in each case; else the process may be another program by now, or a cake on another port, and
    on Windows one this account may not open is looked at and ended in a terminal run as administrator, which is given
    the pid file in full: its ~ may be another account's."""
    pid_file = paths.tilde(paths.pid_file())
    if local_answers.elsewhere(answer, pid):
        held = daemon.held_elsewhere()
        if held:
            return str(held)
        return text("delete_other_folder", pid=pid, pid_file=pid_file, other=paths.tilde(local_answers.folder(answer)),
                    folder=paths.tilde(paths.home()))
    if answer is None:
        from agentcake.doctor import BLOCKED, connect  # only once the page did not answer
        refused = connect(c)
        if refused and refused.problem == BLOCKED:
            return text("delete_blocked", pid=pid, base=base_url(c), error=refused.error)
    if processes.denied(pid):
        return text("delete_unsure_denied", pid=pid, pid_file=paths.pid_file(), port=c["port"])
    return text("delete_unsure_running", pid=pid, pid_file=pid_file, port=c["port"])


def could_not_change(error, in_use="delete_file_in_use", other="delete_file_error", denied="delete_file_denied"):
    """What to say when the deletion in this process stopped at a file: the file, when another program is using it
    (os.replace names the file it replaces second), or on Windows may be using it (denied: the module docstring), for
    a database SQLite finds damaged how to go on, else the error's own words. in_use and other say it of a dry run
    (PREVIEW), which changed nothing; it has no denied, whose step finishes a deletion: the error's own words say it."""
    if isinstance(error, sqlite3.Error):
        code = getattr(error, "sqlite_errorcode", 0) & SQLITE_PRIMARY  # an error Python's sqlite3 made itself has none
        if code in IN_USE_SQLITE:
            return text(in_use, file=paths.tilde(paths.db_file()))
        if code in DAMAGED_SQLITE:
            return _damaged(error)
        return text(other, error=f"{paths.tilde(paths.db_file())}: {error}")
    file, code = error.filename2 or error.filename, getattr(error, "winerror", None)
    if file and code in IN_USE_WINDOWS:
        return text(in_use, file=paths.tilde(file))
    if denied and file and code is None and error.errno == errno.EACCES and paths.windows():  # the C runtime's open()
        return text(denied, file=paths.tilde(file))
    return text(other, error=error)


def _damaged(error):
    """What to say of a database SQLite finds damaged, or no database at all (DAMAGED_SQLITE): no run deletes from
    it, so a copy from a backup goes in its place, or the data folder goes, with all its data. The cake is stopped and
    the write-ahead log beside the file, with its index, deleted first: SQLite would write that log into the copy."""
    return text("delete_db_damaged", db=paths.tilde(paths.db_file()), error=error, folder=paths.tilde(paths.home()),
                launcher=paths.launcher())


def ask_running_cake(base, ids, timeout, pid=None):
    """The running cake's answer to POST /api/delete for these ids, sent as this computer's own page would send it,
    with the id of the process asked (its health's; a cake before 0.6.5 names none). DeleteFailed when nothing can
    have been deleted, DeleteUnfinished when part may have been (the module docstring)."""
    body = {"sessions": ids, **({"pid": pid} if type(pid) is int else {})}
    try:
        return daemon.ask(base, "/api/delete", body, timeout)
    except daemon.ErrorAnswer as error:
        if error.status >= HTTPStatus.INTERNAL_SERVER_ERROR:  # it stopped on the way, maybe after the rows' commit
            raise DeleteUnfinished(str(error)) from error
        raise DeleteRefused(str(error)) from error
    except urllib.error.URLError as error:  # never sent whole (refused, reset or timed out as it went): none begun
        raise DeleteFailed(str(error)) from error
    except OSError as error:  # its answer lost or cut short on the way back (timed out, reset): it may have deleted
        raise DeleteUnfinished(str(error)) from error


def report(result, dry_run=False):
    """Print what was deleted (or would be); returns the exit code."""
    found, finished = False, dict.fromkeys(result.get("finished") or ())  # earlier runs' deletions this one finished
    said = "delete_finish_would" if dry_run else "delete_finished"
    for item in result["sessions"]:
        if item["found"]:
            found = True
            entry = "delete_would" if dry_run else "delete_done"
            print(text(entry, id=item["id"], rows=sum(item["rows"].values()), chunks=item["chunks"],
                       bytes=item["chunk_bytes"]))
        elif item["id"] in finished:
            found = True
            print(text(said, id=item["id"]))
        else:
            print(text("delete_nothing", id=item["id"]))
    reported = {item["id"] for item in result["sessions"]}
    for sid in finished:
        if sid not in reported:  # a visit's id, its tab sessions reported under their own (one that came since)
            found = True
            print(text(said, id=sid))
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
    left = _traces_left(result, dry_run)  # said even when nothing was found here: a run again finds nothing and still
    return 0 if found and not left else 1  # may fail


def _traces_left(result, dry_run=False):
    """True (and why, printed) when a backup could not be cleaned, the database or a backup could not be rewritten or
    its write-ahead log emptied, or cake.log could not be rewritten; for a dry run, when a backup could not be read
    to check it."""
    left = False
    if dry_run:
        for backup in result["backups"]:
            if backup.get("error"):
                print(text("delete_preview_backup_failed", file=backup["file"], error=backup["error"]))
                left = True
        return left
    for name, outcome in [(paths.tilde(paths.db_file()), result.get("database"))] + \
                         [(backup["file"], backup) for backup in result["backups"]]:
        if outcome and outcome.get("cleaned") is False:
            print(text("delete_backup_failed", file=name, error=outcome["error"]))
            left = True
        elif outcome and outcome.get("error"):
            print(text(_not_rewritten(outcome.get("error_code")), file=name, error=outcome["error"]))
            left = True
        elif outcome and not outcome.get("log_cleared", True):
            print(_log_kept(name, outcome))
            left = True
    if result.get("log_error"):
        print(text("delete_log_failed", log=paths.tilde(paths.log_file()), error=result["log_error"]))
        left = True
    return left


def _log_kept(name, outcome):
    """What is said of a write-ahead log the checkpoint did not empty: a reader kept it (the checkpoint said busy, or
    failed busy or locked), else the checkpoint's error in its own words (a disk error)."""
    error, code = outcome.get("wal_error"), outcome.get("wal_error_code")
    if error and ((code or 0) & SQLITE_PRIMARY) not in IN_USE_SQLITE:
        return text("delete_wal_failed", file=name, error=error)
    return text("delete_wal_busy", file=name)


def _not_rewritten(code):
    """What is said of a file VACUUM could not rewrite, by SQLite's result code (None from a cake that gave none): in
    use, no room on the disk for VACUUM's copy, or the error's own words."""
    primary = (code or 0) & SQLITE_PRIMARY
    if primary in IN_USE_SQLITE:
        return "delete_not_rewritten_in_use"
    return "delete_not_rewritten" if primary == sqlite3.SQLITE_FULL else "delete_not_rewritten_error"


def _live_pid():
    """The pid in $CAKE_HOME/cake.pid when that process is alive, else None."""
    try:
        pid = processes.read_pid(paths.pid_file())
    except (OSError, ValueError):
        return None
    return pid if processes.alive(pid) else None
