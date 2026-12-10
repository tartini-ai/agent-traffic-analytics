"""Step 6 of a deletion (delete.py): the lines of cake.log that name the deleted ids go, the file rewritten in place
(scrub_log), as `agentcake start` points the running cake's output at that file in append mode; a dry run counts them
(lines_naming). One deletion rewrites the log at a time (LOG_LOCK): this step runs after store.LOCK is let go, and two
at once would each write back the lines the other removed. Only a log that is not there (or is a folder) has no lines:
one this process may not look at or open raises, its lines kept until the next run.
"""
import os
import threading

from agentcake import delete_rows as rows, files

LOG_LOCK = threading.Lock()  # one rewrite of the log at a time in this process (scrub_log)
NOT_THERE = (FileNotFoundError, IsADirectoryError)  # a log with no lines: not there, or a folder (os.path.isfile
# says False of a file it may not look at too; on Windows a folder raises PermissionError: _log_opened)


def scrub_log(path, ids):
    """Remove the lines of a log file that name any of ids, rewriting it in place; returns how many were removed. One
    rewrite at a time (LOG_LOCK). A line the running cake appends while this reads is kept (and checked); one it appends
    between the rewrite and the truncation would be lost, a window of microseconds. Only a log that is not there (or is
    a folder) has no lines: one this process may not look at or open raises, its lines kept until the next run."""
    pattern = rows.id_pattern(ids, bytes)
    with LOG_LOCK:
        f = _log_opened(path, "r+b")
        if f is None:
            return 0
        with files.naming(path), f:
            kept, removed = _without(f.read(), pattern)
            if not removed:
                return 0
            later, removed_later = _without(f.read(), pattern)
            f.seek(0)
            f.write(kept + later)
            f.truncate()
            f.flush()
            os.fsync(f.fileno())
    return removed + removed_later


def _without(data, pattern):
    """(data without the lines that match, how many lines that was)."""
    kept, removed = [], 0
    for line in data.splitlines(keepends=True):
        if pattern.search(line):
            removed += 1
        else:
            kept.append(line)
    return b"".join(kept), removed


def _log_opened(path, mode):
    """The log opened in mode; None when it has no lines: not there, or a folder. Windows refuses to open a folder
    with PermissionError, as it refuses a file another program holds: a refusal is taken for a folder only when
    os.path.isdir says so (it says False of a path this process may not look at, and that refusal is raised)."""
    try:
        return open(path, mode)
    except NOT_THERE:
        return None
    except PermissionError:
        if os.path.isdir(path):
            return None
        raise


def lines_naming(path, pattern):
    """How many lines of the log at path match pattern (bytes): the dry run's count; 0 when it has none."""
    f = _log_opened(path, "rb")
    if f is None:
        return 0
    with files.naming(path), f:
        return sum(1 for line in f if pattern.search(line))
