"""A stand-in for the Windows process calls of agentcake/processes.py (_winapi's OpenProcess, WaitForSingleObject and
CloseHandle), so that its Windows branch runs on macOS and Linux: tests/test_processes.py, test_daemon.py and
test_delete_command.py stand in paths.windows() with True and processes._windows_calls() with a Winapi.

    Winapi(states=None, denied=(), elevated=())

Each call answers as Windows does. Given states, {pid: RUNNING or ENDED}, the processes are those: an id not in it has
no process, and ENDED is a process that has exited while another program still holds a handle to it, so Windows keeps
it, signalled; end(pid) ends one, which stays ENDED while a handle to it is open, and else gives its id to another
program at once, as Windows may once nothing holds the ended process. Without states the processes are this
computer's own: one exists while os.kill(pid, 0) finds it, and a wait on it ends when it does, or after the
milliseconds asked (a test starts such processes from a launcher that exits, since an exited child of the test itself
stays visible until the test collects it). OpenProcess refuses an id with no process with ERROR_INVALID_PARAMETER, and
the processes in denied, while they exist, with ERROR_ACCESS_DENIED, as for another user's process. Those in elevated,
run as administrator while the test's terminal is not, it opens for a wait (SYNCHRONIZE) alone: Windows' integrity
check refuses a lower process the rights that change or end a higher one (PROCESS_TERMINATE among them), and may leave
it the wait. Every call is recorded, so a test sees what was asked, and whether each handle opened was closed.
"""
import errno
import os
import time

from agentcake import processes
from agentcake.units import MS_PER_S

RUNNING, ENDED = "running", "ended"
POLL_S = 0.01  # how often a wait on a real process looks whether it has ended
KILL = os.kill  # this computer's own call, kept before a test stands in os.kill to show that no signal is sent
SEEN_GONE = set()  # the ids exists() found no process for: a test's stand-in among them has ended, its id free


def windows_error(kind, code, winerror):
    """An OSError as _winapi raises it on Windows: winerror is Windows' own code, which OSError has only there."""
    error = kind(code, os.strerror(code))
    error.winerror = winerror
    return error


def exists(pid):
    """Whether this computer has a process with this id (os.kill's signal 0, as processes.alive asks elsewhere)."""
    try:
        KILL(pid, 0)
    except ProcessLookupError:
        SEEN_GONE.add(pid)
        return False
    except PermissionError:  # another user's
        return True
    return True


class Winapi:
    def __init__(self, states=None, denied=(), elevated=()):
        self.states, self.denied, self.elevated = states, set(denied), set(elevated)
        self.handles = {}  # each open handle: the id of its process
        self.opened, self.waits, self.closed = [], [], []  # (access, inherit, pid); (pid, ms); pid
        self.next_handle = 1  # any number will do: a handle is opaque

    def OpenProcess(self, access, inherit, pid):  # noqa: N802 (Windows' own name, as _winapi has it)
        self.opened.append((access, inherit, pid))
        if not (pid in self.states if self.states is not None else exists(pid)):
            raise windows_error(OSError, errno.EINVAL, processes.ERROR_INVALID_PARAMETER)
        if pid in self.denied or (pid in self.elevated and access & ~processes.SYNCHRONIZE):
            raise windows_error(PermissionError, errno.EACCES, processes.ERROR_ACCESS_DENIED)
        handle, self.next_handle = self.next_handle, self.next_handle + 1
        self.handles[handle] = pid
        return handle

    def WaitForSingleObject(self, handle, milliseconds):  # noqa: N802
        pid = self.handles[handle]  # a KeyError here is a wait on a handle closed or never opened
        self.waits.append((pid, milliseconds))
        if self.states is not None:
            return processes.WAIT_OBJECT_0 if self.states[pid] == ENDED else processes.WAIT_TIMEOUT
        deadline = time.monotonic() + milliseconds / MS_PER_S
        while exists(pid):
            if time.monotonic() >= deadline:
                return processes.WAIT_TIMEOUT
            time.sleep(POLL_S)
        return processes.WAIT_OBJECT_0

    def CloseHandle(self, handle):  # noqa: N802
        self.closed.append(self.handles.pop(handle))

    def end(self, pid):
        """Process pid of states exits: kept, signalled, while a handle to it is open; else its id is free, and here
        another program, which runs, has it at once."""
        self.states[pid] = ENDED if pid in self.handles.values() else RUNNING

    def all_closed(self):
        return not self.handles
