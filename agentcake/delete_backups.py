"""Step 5 of deleting (delete.py): the same rows from each backup `agentcake migrate` or the upgrade to visits made
(backups/), the stylesheets no chunk of it refers to any more, and the file rewritten the same way.

    files(cfg) -> [path]                         every entry of backups/ but a folder, by name; none when there is
                                                 no backups/; OSError when it cannot be listed
    reports(ids, visits, cfg, dry_run=False, now_ms=None) -> [report]
                                                 one per SQLite database among them, in that order

A report is {file, rows} for a dry run; else {file, rows, cleaned, vacuumed, log_cleared, error} (and, once cleaned,
rows.rewrite's codes and the checkpoint's error). One backup that
cannot be cleaned (locked by another program, unreadable, a disk error) does not stop the others: it keeps its rows,
its report has cleaned False and the error, and running the deletion again tries again (delete.py keeps what the
deletion took until then, as the ids may name nothing in the database any more). A file there that cannot even be
opened to see whether it is a database is reported the same way: it may be a backup that still holds the rows; so is
an entry that cannot even be looked at (backups/ without search permission), and backups/ itself, as "backups", when
it cannot be listed or even looked at (a link into a folder this user may not go through): only a backups/ that is not
there is none. rows counts the rows of these tab sessions and the visits rows of these visits
(delete_rows.visit_rows). A backup made while a deletion was kept holds that record too: it goes with the rows.
"""
import os
import sqlite3

from agentcake import delete_rows as rows, paths, styles
from agentcake.config import load_cfg

SQLITE_MAGIC = b"SQLite format 3\x00"  # protocol: the first 16 bytes of every SQLite 3 database file


def files(cfg):
    folder = os.path.join(paths.home(), cfg["backup_dir"])
    try:
        names = sorted(os.listdir(folder))
    except (FileNotFoundError, NotADirectoryError):  # no backups/: os.path.isdir would say so of one out of reach too
        return []
    return [path for path in (os.path.join(folder, name) for name in names)
            if not os.path.isdir(path)]  # one that can't be looked at may be a backup: reports() tries to open it


def reports(ids, visits, cfg, dry_run=False, now_ms=None):
    try:
        listed = files(cfg)
    except OSError as error:  # backups/ can't be read: any backup in it may still hold the rows
        return [_failed(os.path.join(paths.home(), cfg["backup_dir"]), error, dry_run)]
    found = []
    for path in listed:
        try:
            if _is_database(path):
                found.append(_clean(path, ids, visits, dry_run, now_ms))
        except (sqlite3.Error, OSError) as error:  # this backup keeps its rows until the deletion runs again
            found.append(_failed(path, error, dry_run))
    return found


def _failed(path, error, dry_run):
    failed = {"file": _relative(path), "rows": 0, "error": str(error)}
    return failed if dry_run else {**failed, "cleaned": False, "vacuumed": False, "log_cleared": False}


def _clean(path, ids, visits, dry_run, now_ms):
    """Count this backup's rows of the deletion and, unless previewing, delete them and rewrite the file."""
    con = sqlite3.connect(path, timeout=load_cfg()["db_timeout_s"])
    try:
        if not dry_run:
            con.execute("PRAGMA secure_delete=ON")
            con.execute("BEGIN IMMEDIATE")
        count = sum(sum(rows.row_counts(con, sid).values()) for sid in ids)
        report = {"file": _relative(path), "rows": count + rows.visit_rows(con, ids, visits, delete=not dry_run)}
        if dry_run:
            return report
        for sid in ids:
            rows.delete_plain(con, sid)
        if rows.has_table(con, "styles") and rows.has_table(con, "chunks"):
            styles.gc_styles(con)  # a stylesheet is kept once for every visit that showed it: drop the orphans
        every_id = rows.named(ids, visits)
        rows.scrub_settings(con, every_id, now_ms)
        for record_id, _, _ in rows.kept(con, every_id):
            con.execute(f"DELETE FROM {rows.KEPT} WHERE id=?", (record_id,))
        con.commit()
        return {**report, "cleaned": True, **rows.rewrite(con)}
    finally:
        con.close()


def _is_database(path):
    with open(path, "rb") as f:
        return f.read(len(SQLITE_MAGIC)) == SQLITE_MAGIC


def _relative(path):
    return os.path.relpath(path, paths.home()).replace(os.sep, "/")
