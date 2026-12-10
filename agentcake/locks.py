"""One process at a time: an exclusive lock on a file, shared by every process on the computer, on Linux, macOS and
Windows.

    exclusive(path, wait) -> context manager: True while this process holds the lock of the file path (made when it is
                             missing; its folder must be there). With wait false it is False at once when another holds
                             it; with wait true it waits until the other one lets go
    owner(wait_s=None, until=None) -> context manager, True: this process owns the data folder (paths.home(), made
                             when missing) while inside: it holds the folder's owner.lock (paths.owner_lock_file()), its
                             process id written in it after the first byte. Taken once per process: inside, owner() goes
                             on at once, in any thread. Another process's hold is waited for, a try every lock_poll_s
                             for up to wait_s (None: data/files.json owner_wait_s), and then raises Owned; until(), when
                             given, is asked after each try, and once it is true owner() goes on owning nothing, False
                             (what this process was to do, the owner has done: store.db()'s set-up)
    Owned                    owner()'s refusal: .folder, and .pid, the holder's process id as its lock file gives it
                             (None when it gives none); str() is the sentence a command prints (data/copy.en.json)
    WINDOWS                  which branch runs: os.name == "nt" (tests set it, with a stand-in for msvcrt, to run the
                             Windows branch on any system)

On Linux and macOS the lock is flock() on the open file. fcntl is imported there only: Windows has no fcntl, and an
import at the top made every module that imports this one fail there. On Windows the standard library's lock is
msvcrt.locking(), and the lock is on the file's first byte, as filelock 3.16.1 locks its lock files there
(src/filelock/_windows.py, MIT; only the approach is taken). msvcrt.locking() locks from the file's current position,
so the position is set to the start first. Its own waiting mode gives up after ten tries one second apart; to wait, the
non-blocking lock is tried again every lock_poll_s (data/files.json) until it is held. Both locks belong to the open
file: a second open of the same file, in the same process too, does not get the lock while the first holds it, and
closing the file, or the process ending, lets go.

A lock file this user may not write (another user's: root running `agentcake lists update` on the data folder) is
opened to read. flock() needs no write access, and Windows' LockFile, behind msvcrt.locking(), takes a file open to
read or to write. One that cannot be made (a folder this user may not write) raises the folder's refusal.

One process at a time owns a data folder: serve holds its owner.lock from start to end, and a command that writes
cake.db or the replay chunks in its own process holds it while it does (delete.py, migrate.py), as does one that sets
a database up (store.db(): a new one, or one an older cake made). The commands that only read (doctor, the log
report, session-counts, eval, dry runs) do not take it, nor do the name lists and the settings,
which have locks of their own, nor the update program serve starts, which writes neither. The holder's process id goes
after the first byte, the byte Windows locks, which another process cannot read there: written once the lock is held
and taken out before it is let go (a process that ends without letting go leaves it for the next holder to write
over; one that may not write the file leaves none). Unlike exclusive(), owner() waits, but not for ever: the holder
may be on its way out, as when stop has just said the server stopped and Windows lets go of a dead process's lock a
little later. Python opens files so that a program a process starts does not get them (PEP 446), so the update
program serve starts does not keep the folder once serve is gone.
"""
import contextlib
import os
import threading
from time import monotonic, sleep

from agentcake import paths
from agentcake.datafiles import load

WINDOWS = os.name == "nt"
LOCKED_BYTES = 1  # the file's first byte, from the start
_OWNED = {}  # data folder -> [its owner.lock, opened and locked; how many holds of this process are in it]
_OWNED_LOCK = threading.Lock()


class Owned(RuntimeError):
    """Another process owns the data folder: .folder, and .pid, that process's id (None when its lock file gives
    none)."""

    def __init__(self, folder, pid):
        super().__init__(folder, pid)
        self.folder, self.pid = folder, pid

    def __str__(self):
        from agentcake import wording  # here: the settings import this module, and print nothing

        entry = "data_folder_in_use" if self.pid is not None else "data_folder_in_use_unknown"
        return wording.text(entry, pid=self.pid, folder=paths.tilde(self.folder), launcher=paths.launcher())


@contextlib.contextmanager
def exclusive(path, wait):
    with _open(path) as handle:
        if not _lock(handle, wait):
            yield False
            return
        try:
            yield True
        finally:
            _unlock(handle)


@contextlib.contextmanager
def owner(wait_s=None, until=None):
    folder = paths.home()
    with _OWNED_LOCK:
        held = _OWNED.get(folder)
        if held is None:
            handle = _take_owner(folder, wait_s, until)
            if handle is not None:
                held = _OWNED[folder] = [handle, 0]
        if held is not None:
            held[1] += 1
    if held is None:  # until() came true while another process owned the folder: nothing is held
        yield False
        return
    try:
        yield True
    finally:
        with _OWNED_LOCK:
            held[1] -= 1
            if not held[1]:
                del _OWNED[folder]
                _let_owner_go(held[0])


def _take_owner(folder, wait_s, until=None):
    """owner.lock of folder, opened and locked, with this process's id in it; None once until() is true while another
    process holds it; Owned once another process has held it for wait_s seconds."""
    paths.make_home()
    path = paths.owner_lock_file()
    handle = _open(path)
    try:
        give_up_at = monotonic() + (load("data/files.json")["owner_wait_s"] if wait_s is None else wait_s)
        while not _lock(handle, wait=False):
            if until is not None and until():
                handle.close()
                return None
            left = give_up_at - monotonic()
            if left <= 0:
                raise Owned(folder, _owner_pid(path))
            sleep(min(load("data/files.json")["lock_poll_s"], left))
    except BaseException:
        handle.close()
        raise
    _name_owner(handle, f"{os.getpid()}\n")
    return handle


def _let_owner_go(handle):
    try:
        _name_owner(handle, "")
        _unlock(handle)
    finally:
        handle.close()


def _name_owner(handle, line):
    """owner.lock holds line after its first byte. A file this process may not write keeps what it holds; one whose
    write fails (a full disk) keeps no part of the line, and nothing is left in a buffer for its close to fail on: the
    file is opened unbuffered (_open)."""
    try:
        handle.truncate(LOCKED_BYTES)  # opened to append: the line goes after it
        data = line.encode()
        if handle.write(data) != len(data):  # cut short: no part of a process id stays
            handle.truncate(LOCKED_BYTES)
    except OSError:
        pass


def _owner_pid(path):
    """The process id owner.lock gives after its first byte, or None."""
    try:
        with open(path, "rb") as f:
            f.seek(LOCKED_BYTES)  # the byte Windows locks cannot be read from another process
            word = f.readline().strip()
    except OSError:
        return None
    return int(word) if word.isdigit() else None


def _open(path):
    try:
        return open(path, "ab", buffering=0)  # made when missing, never emptied; unbuffered (_name_owner)
    except PermissionError as refusal:
        try:
            return open(path, "rb")
        except FileNotFoundError:  # it could not be made: the folder's refusal says why, not the file missing
            raise refusal from None


def _lock(handle, wait):
    """Whether handle now holds the lock; with wait true, once the other holder lets go."""
    if WINDOWS:
        return _lock_windows(handle, wait)
    import fcntl

    try:
        fcntl.flock(handle, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _lock_windows(handle, wait):
    import msvcrt

    while True:
        os.lseek(handle.fileno(), 0, os.SEEK_SET)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, LOCKED_BYTES)
            return True
        except PermissionError:  # EACCES: another open file holds the byte
            if not wait:
                return False
        sleep(load("data/files.json")["lock_poll_s"])


def _unlock(handle):
    if WINDOWS:
        import msvcrt

        os.lseek(handle.fileno(), 0, os.SEEK_SET)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, LOCKED_BYTES)
        return
    import fcntl

    fcntl.flock(handle, fcntl.LOCK_UN)
