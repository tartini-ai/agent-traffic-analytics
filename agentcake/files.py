"""Replacing, deleting and reading AgentCake's own files where another process may have them open.

On Windows, a file that another process has open cannot be replaced or deleted. Python opens files without
FILE_SHARE_DELETE (cpython#59449), so os.replace and os.remove fail with PermissionError while another process has the
file open: a thread that reads config.json, the replay page reading a chunk file, or a virus scanner reading a file
just written. Such a hold lasts moments. pip tries os.replace again every 0.25 s for up to 1 s (pip 26.3,
src/pip/_internal/utils/filesystem.py, MIT; only the approach is taken), and replace(), remove() and remove_tree() do
the same on Windows, with the times of data/files.json "busy_retry_s": the last wait is cut to the time left, and
the last try follows it (a late wake-up makes it late). A file that stays busy raises the last error.
A file being replaced is held for that moment too: a read of config.json while a save replaces it was refused
(PermissionError) on Windows, so read_text() tries again the same way.
On Linux and macOS an open file is no obstacle, and these functions are os.replace, os.remove, shutil.rmtree and a
plain read.
The error of a write, a flush or an fsync names no file by itself (No space left on device): naming(path) gives it the
file, wherever AgentCake writes one of its data folder, so that what a command prints, or cake.log, says which file.

    replace(src, dst)                  os.replace, tried again while Windows says a file is in use
    remove(path)                       os.remove, likewise
    remove_tree(path)                  shutil.rmtree, likewise
    read_text(path) -> str             the file's text (UTF-8), likewise
    removed_now(path, remove=None) -> True once remove(path) is done (None: os.remove); False, without waiting, when
                                       Windows says another process has it open, for work that must not wait (the
                                       night work holds store.LOCK) and tries again at its next round
    naming(path)                       context manager: a system error raised inside that names no file names path
    WINDOWS                            whether the Windows behaviour applies: os.name == "nt" (tests set it to run the
                                       Windows branch on any system)
"""
import contextlib
import os
import shutil
from time import monotonic, sleep

from agentcake.datafiles import load

WINDOWS = os.name == "nt"


def replace(src, dst):
    _retrying(os.replace, src, dst)


def remove(path):
    _retrying(os.remove, path)


def remove_tree(path):
    _retrying(shutil.rmtree, path)


def read_text(path):
    return _retrying(_read_text, path)


def _read_text(path):
    with naming(path), open(path, encoding="utf-8") as f:  # a read that fails once open names no file by itself
        return f.read()


@contextlib.contextmanager
def naming(path):
    try:
        yield
    except OSError as error:
        name(error, path)
        raise


def name(error, path):
    """error, naming path when it names no file yet: only a system error with an errno (one without would print
    "[Errno None] None"). For a write in a loop too hot for naming()'s context manager."""
    if error.filename is None and error.errno is not None:
        error.filename = path
    return error


def removed_now(path, remove=None):
    try:
        (remove or os.remove)(path)
    except PermissionError:
        if not WINDOWS:  # elsewhere it is a real refusal, never a reader that will let go
            raise
        return False
    return True


def _retrying(action, *args):
    """What action(*args) returns. On Windows, a PermissionError is tried again every "every" seconds, the last time
    when "for" seconds have passed, and then raised."""
    if not WINDOWS:
        return action(*args)
    retry = load("data/files.json")["busy_retry_s"]
    give_up_at = monotonic() + retry["for"]
    while True:
        try:
            return action(*args)
        except PermissionError:
            left = give_up_at - monotonic()
            if left <= 0:
                raise
        sleep(min(retry["every"], left))
