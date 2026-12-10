"""The rows of deleted sessions, the same way in the database and in each of its backups (delete.py,
delete_backups.py).

    row_counts(con, sid) -> {table: rows}      a session's rows in every table that holds any (sessions included)
    delete_plain(con, sid, skip=())            delete them, but in the tables of `skip`
    visit_rows(con, ids, visits, delete=True)  delete (or count) the visits rows of these visits or tab sessions
    scrub_settings(con, ids, now_ms)           in `agentcake migrate`'s record, the one setting that names sessions,
                                               an entry naming one of ids becomes DELETED_MARK
    rewrite(con) -> {vacuumed, log_cleared, error, error_code, wal_error, wal_error_code}
                                               VACUUM, then empty the write-ahead log
    kept(con, ids) -> [(id, tabs, visits)]     the deletions a database still keeps (schema.sql "deletions") that name
                                               any of these ids, as a tab session or a visit (or, in a record an
                                               AgentCake older than 0.6.5 made, as the id it was asked by)
    kept_ids(con) -> [id]                      a tab session each of them took, oldest first
    named(ids, visits), id_pattern(ids, kind), has_table(con, name)

A table that keeps a session's rows names its column session_id (store.SESSION_TABLES), so a table a later version adds
is deleted from without a change here; a backup made by an older version has fewer tables and columns, and each step
looks at what the file has.
"""
import json
import re
import sqlite3

from agentcake import store

DELETED_MARK = "deleted"  # what an entry naming a deleted session becomes in migrate's record (scrub_settings)
KEPT = "deletions"  # schema.sql: what a deletion took, until every backup and cake.log have lost it too


def row_counts(con, sid):
    """{table: rows} of one session in every table that holds any (sessions included); {} when there are none."""
    counts = {table: con.execute(f"SELECT COUNT(*) FROM {table} WHERE session_id=?", (sid,)).fetchone()[0]
              for (table,) in con.execute(store.SESSION_TABLES).fetchall()}
    if has_table(con, "sessions"):
        counts["sessions"] = con.execute("SELECT COUNT(*) FROM sessions WHERE id=?", (sid,)).fetchone()[0]
    return {table: n for table, n in counts.items() if n}


def delete_plain(con, sid, skip=()):
    """Delete one session's rows by key from every table that has them but `skip` (in a backup, whose chunk rows only
    point at the live files: every table it has)."""
    for (table,) in con.execute(store.SESSION_TABLES).fetchall():
        if table not in skip:
            con.execute(f"DELETE FROM {table} WHERE session_id=?", (sid,))
    if has_table(con, "sessions"):
        con.execute("DELETE FROM sessions WHERE id=?", (sid,))


def visit_rows(con, ids, visits, delete=True):
    """Delete (or with delete=False only count) the visits rows of a database that are these visits, or that are named
    after one of these tab sessions (a backup made before a late upload joined two visits). 0 without a visits table."""
    if not has_table(con, "visits"):
        return 0
    count = 0
    for part in store.parts(named(ids, visits)):
        where = f"id IN ({','.join('?' * len(part))})"
        count += con.execute(f"SELECT COUNT(*) FROM visits WHERE {where}", part).fetchone()[0]
        if delete:
            con.execute(f"DELETE FROM visits WHERE {where}", part)
    return count


def named(ids, visits):
    """The tab sessions' ids, then the visits' (a browser session id names a visit and no tab session)."""
    return list(dict.fromkeys(list(ids) + list(visits)))


def scrub_settings(con, ids, now_ms):
    """In `agentcake migrate`'s record, the one setting that names sessions ("failed": a "<session id>: <why>" for each
    session it could not copy), each entry whose session is one of ids, compared whole, becomes DELETED_MARK. No other
    setting holds a session id, and none is touched: an id is the visitor's to pick (letters and digits, up to 40), so
    replacing it as a word wherever it showed changed any setting a visitor named (a session called "salt", deleted,
    took the address salt's own field name, and every upload with an address failed until the next salt)."""
    if not has_table(con, "settings"):
        return
    row = con.execute("SELECT value FROM settings WHERE key=?", (store.MIGRATION,)).fetchone()
    try:
        record = json.loads(row[0]) if row else None
    except ValueError:  # not the record migrate writes: nothing in it is read as a session's
        return
    failed = record.get("failed") if isinstance(record, dict) else None
    if not isinstance(failed, list):
        return
    wanted = set(ids)
    kept = [DELETED_MARK if isinstance(entry, str) and entry.partition(store.MIGRATION_SEPARATOR)[0] in wanted
            else entry for entry in failed]
    if kept != failed:
        con.execute("UPDATE settings SET value=?, updated_ms=? WHERE key=?",
                    (json.dumps(dict(record, failed=kept)), now_ms, store.MIGRATION))


def rewrite(con):
    """{vacuumed, log_cleared, error, error_code, wal_error, wal_error_code}. A failed VACUUM (no room on the disk for
    the copy, another connection writing the file, a damaged page anywhere in it) leaves the rows deleted and says why,
    with SQLite's result code (None without one), by which `agentcake delete` says what to do; running the deletion
    again tries again. A checkpoint that fails (another connection's lock, a disk error) leaves the log not emptied,
    with its own words and code in wal_error and wal_error_code (None when it ran), and what VACUUM said stays. A
    ProgrammingError (a closed connection) is a bug, not the file's: it is raised."""
    error = code = wal_error = wal_code = None
    try:
        con.execute("VACUUM")
    except sqlite3.ProgrammingError:
        raise
    except sqlite3.DatabaseError as e:  # OperationalError (busy, locked, full) and a damaged file's DatabaseError
        error, code = str(e), getattr(e, "sqlite_errorcode", None)
    try:
        busy = con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
    except sqlite3.ProgrammingError:
        raise
    except sqlite3.DatabaseError as e:  # a reader's lock (busy, locked), or the file's own error
        busy, wal_error, wal_code = True, str(e), getattr(e, "sqlite_errorcode", None)
    return {"vacuumed": error is None, "log_cleared": not busy, "error": error, "error_code": code,
            "wal_error": wal_error, "wal_error_code": wal_code}


def kept(con, ids):
    """[(id, tabs, visits)] of the deletions this database keeps that name any of ids; [] without the table."""
    if not has_table(con, KEPT):
        return []
    asked, found = set(ids), []
    for record_id, tabs, visits in con.execute(f"SELECT id, tabs, visits FROM {KEPT} ORDER BY created_ms, id"):
        tabs, visits = json.loads(tabs), json.loads(visits)
        if asked & ({record_id} | set(tabs) | set(visits)):
            found.append((record_id, tabs, visits))
    return found


def kept_ids(con):
    """A tab session each deletion this database still keeps took, oldest first: deleting it again finishes that
    deletion (its record's own id is random); [] without the table."""
    if not has_table(con, KEPT):
        return []
    return [json.loads(tabs)[0] for (tabs,) in con.execute(f"SELECT tabs FROM {KEPT} ORDER BY created_ms, id")]


def id_pattern(ids, kind):
    """Any of the ids as a whole word (not inside a longer id), as a str or a bytes pattern."""
    alternatives = "|".join(map(re.escape, ids))
    pattern = f"(?<![A-Za-z0-9])(?:{alternatives})(?![A-Za-z0-9])"
    return re.compile(pattern.encode() if kind is bytes else pattern)


def has_table(con, name):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None
