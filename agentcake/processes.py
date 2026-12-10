"""How AgentCake starts its own processes and watches them by their id, on Windows as on macOS and Linux.

    own_python(*arguments) -> the command line of this Python, isolated and in UTF-8 mode
    start_detached(command, log, env) -> (process, in_job): the background server (start_command.py), its output in log
    child_options() -> the subprocess options of the monthly update's own process (updates.check)
    alive(pid) -> whether a process has this id
    wait_exit(pid, wait_s, poll_s) -> whether the process has ended within wait_s seconds
    held(pid) -> a context in which, on Windows, the process keeps its id even once it has ended (daemon.stop)
    read_pid(path) -> the id a pid file holds: one process's, else ValueError (os.kill reads 0 and negative ids as
                      process groups: -1 is every process this user may signal); written by hand too, with a byte
                      order mark (stop_pid_invalid asks for it there: Windows PowerShell 5.1's > writes UTF-16 with
                      one, Notepad can write UTF-8 with one)
    write_pid(path, pid) -> the id as all the file holds, or OSError with the file as it was: written beside it in a
                            file of this process's own (two starts at once each write it), flushed to the disk, where a
                            full disk refuses it, then put in its place (files.replace); the staged file goes however
                            the write ends (an error, Ctrl-C). Written in place, a write that failed left it empty or
                            naming a server that had ended, and stop found no server
    serves(pid) -> macOS and Linux: whether the process runs AgentCake's server, by its command line, or None when
                   that cannot be read (data/processes.json says how; daemon.stop asks it)

own_python: -I imports nothing from the current folder or PYTHON* variables (agentcake/__main__.py finds the package
itself), and UTF-8 mode (-X utf8, which -I leaves on: PEP 540) writes the process's output in UTF-8. Without it,
Windows writes the output to a file or a pipe in the locale's code page (cp1252, cp936), which cannot hold a path or an
address in another script: a server that printed one to cake.log stopped with UnicodeEncodeError.

start_detached: on macOS and Linux the server gets a session of its own (start_new_session), so that closing the
terminal or a Ctrl+C there does not reach it. Windows ignores start_new_session, so there it gets three creation flags
(Microsoft, "Process Creation Flags"): CREATE_NEW_PROCESS_GROUP, so that a Ctrl+C in the terminal does not reach it;
CREATE_NO_WINDOW, a console of its own that nobody sees, so that closing the terminal does not end it and the
processes it starts open no window; CREATE_BREAKAWAY_FROM_JOB, out of the job object the command may run in (Codex
on Windows ends every process of its job when the command ends). Windows refuses to start a process out of a job that
does not allow it (ERROR_ACCESS_DENIED): the server is then started in the job, and in_job says so. In a venv,
Windows' python.exe is a launcher that starts the base Python as its own child and waits for it (CPython bpo-35797),
so the process started, and the id in cake.pid, would be the launcher's: as multiprocessing does there, the base
Python is started itself, told the venv's python.exe in __PYVENV_LAUNCHER__.

child_options: the update's own process runs in a process group of its own (updates.py says why). On Windows it
starts at the lowest priority class, IDLE_PRIORITY_CLASS, since there is no nice value to lower once it runs
(os.setpriority), and with no window; stdin=DEVNULL has subprocess hand it serve's own stdout and stderr, which a
process with a console of its own would not otherwise write to.

alive and wait_exit: elsewhere signal 0 says whether a process exists (os.kill(pid, 0)). On Windows os.kill(pid, 0)
sends a Ctrl+C instead (signal 0 is CTRL_C_EVENT there), so a handle of the process is opened and waited for
(OpenProcess, WaitForSingleObject), as psutil does: an id no process has is ERROR_INVALID_PARAMETER, and a process
this user may not open (ERROR_ACCESS_DENIED: another user's, or an elevated one) exists. Where it may not open the
process, wait_exit looks every poll_s seconds until no process has the id. An ended process keeps its id while a
handle to it is open, and once none is, Windows may give the id to the next program it starts: held(pid) keeps a
handle open from before stop asks the server to end until stop has seen it end, so that alive and wait_exit ask about
that process all along (OpenProcess opens an ended process that is held, and its wait answers at once). denied(pid)
asks for the right to end the process (PROCESS_TERMINATE, which taskkill /F needs), not for a wait: Windows refuses it
for another user's process, and its integrity check for one run as administrator from a terminal that is not, which
may still open that one for a wait. The calls are _winapi's, with which subprocess makes the same calls, imported only
on Windows. Every Windows branch asks paths.windows(), so the tests run them anywhere.
"""
import codecs
import contextlib
import os
import subprocess
import sys
import time

from agentcake import files, paths
from agentcake.datafiles import load
from agentcake.units import MS_PER_S

# Windows' own values (Microsoft: Process Creation Flags, Process Security and Access Rights, WaitForSingleObject,
# System Error Codes); subprocess and _winapi have them only on Windows.
CREATE_NEW_PROCESS_GROUP = 0x00000200  # protocol: a Windows process creation flag
CREATE_BREAKAWAY_FROM_JOB = 0x01000000  # protocol: a Windows process creation flag
CREATE_NO_WINDOW = 0x08000000  # protocol: a Windows process creation flag
IDLE_PRIORITY_CLASS = 0x00000040  # protocol: a Windows process creation flag, the lowest priority class
SYNCHRONIZE = 0x00100000  # protocol: the access right a wait on a process needs
PROCESS_TERMINATE = 0x0001  # protocol: the access right TerminateProcess (taskkill /F) needs
WAIT_OBJECT_0, WAIT_TIMEOUT = 0x0, 0x102  # protocol: WaitForSingleObject's answers: ended, still running
WAIT_MAX_MS = 0xFFFFFFFE  # protocol: WaitForSingleObject's longest finite wait (0xFFFFFFFF waits for ever)
ERROR_ACCESS_DENIED, ERROR_INVALID_PARAMETER = 5, 87  # protocol: Windows system error codes
PID_MAX = 2 ** 31 - 1  # protocol: the largest process id (pid_t, a signed 32-bit integer; os.kill refuses more)


def own_python(*arguments):
    return [sys.executable, "-I", "-X", "utf8", *arguments]


def start_detached(command, log, env):
    options = {"stdin": subprocess.DEVNULL, "stdout": log, "stderr": log, "env": env}
    if not paths.windows():
        return subprocess.Popen(command, start_new_session=True, **options), False
    command, options["env"] = _past_the_venv_launcher(command, env)
    detached = CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    try:
        return subprocess.Popen(command, creationflags=detached | CREATE_BREAKAWAY_FROM_JOB, **options), False
    except PermissionError as error:
        if getattr(error, "winerror", None) != ERROR_ACCESS_DENIED:  # a sharing violation is a PermissionError too
            raise
        return subprocess.Popen(command, creationflags=detached, **options), True  # a job that may not be left


def child_options():
    if paths.windows():
        return {"creationflags": IDLE_PRIORITY_CLASS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW,
                "stdin": subprocess.DEVNULL}
    return {"process_group": 0}  # Windows ignores it


def alive(pid):
    if not _one_process(pid):
        return False
    if paths.windows():
        try:
            return not _ended(pid, 0)
        except PermissionError:  # this user may not open it: it exists
            return True
    try:
        os.kill(pid, 0)  # signal 0: no signal, only whether the process exists
    except ProcessLookupError:
        return False
    except PermissionError:  # it exists, run by another user
        return True
    return True


def wait_exit(pid, wait_s, poll_s):
    if not _one_process(pid):
        return True
    wait_s = min(wait_s, WAIT_MAX_MS / MS_PER_S)  # Windows' longest finite wait; and a deadline a float can hold
    deadline = time.monotonic() + wait_s
    if paths.windows():
        try:
            return _ended(pid, min(round(wait_s * MS_PER_S), WAIT_MAX_MS))
        except PermissionError:  # this user may not open it: looked at until no process has the id
            pass
    while alive(pid):
        left = deadline - time.monotonic()
        if left <= 0:
            return False
        time.sleep(min(poll_s, left))
    return True


@contextlib.contextmanager
def held(pid):
    """Windows: a handle of process pid kept open meanwhile, so that its id stays its own; yields whether it holds it
    (never elsewhere, nor where no process has the id or this user may not open it)."""
    handle = None
    if paths.windows() and _one_process(pid):
        try:
            handle = _windows_calls().OpenProcess(SYNCHRONIZE, False, pid)
        except OSError as error:  # no process has the id, or this user may not open it: alive and wait_exit say which
            if getattr(error, "winerror", None) not in (ERROR_INVALID_PARAMETER, ERROR_ACCESS_DENIED):
                raise
    try:
        yield handle is not None
    finally:
        if handle is not None:
            _windows_calls().CloseHandle(handle)


def denied(pid):
    """Windows: whether process pid runs and this user may not end it (another account's, or one run as administrator
    from a terminal that is not), so that this user's look shows no command line and taskkill is refused; False
    elsewhere."""
    if not (paths.windows() and _one_process(pid)):
        return False
    calls = _windows_calls()
    try:
        handle = calls.OpenProcess(PROCESS_TERMINATE, False, pid)
    except PermissionError:
        return True
    except OSError:  # no process has the id (ERROR_INVALID_PARAMETER): nothing this user is refused
        return False
    calls.CloseHandle(handle)
    return False


def read_pid(path):
    with open(path, "rb") as f:
        raw = f.read()
    utf16 = raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))  # its mark tells "utf-16" which order
    written = raw.decode("utf-16" if utf16 else "utf-8-sig").strip()  # UnicodeDecodeError is a ValueError
    pid = int(written)
    if not _one_process(pid):
        raise ValueError(written)
    return pid


def write_pid(path, pid):
    staged = f"{path}.{os.getpid()}.tmp"
    try:
        with files.naming(path), open(staged, "w", encoding="utf-8") as f:  # a full disk's error names the file
            f.write(str(pid))
            f.flush()
            os.fsync(f.fileno())
        files.replace(staged, path)  # on Windows, tried again while stop or status reads it
    except BaseException:  # an error, or Ctrl-C between the write and the swap
        with contextlib.suppress(OSError):  # gone, or never made
            os.remove(staged)
        raise


def serves(pid):
    """macOS and Linux: whether process pid runs AgentCake's server as every release since 0.5 started it, by its
    command line (data/processes.json); None when that cannot be read: no process has the id, this user may not see it,
    it has no arguments (an ended process not collected yet, a program its exec is still loading, a kernel thread),
    there is no ps, or ps took too long. From /proc where the system has it, which keeps the arguments apart: the last
    is the command and the one before it the script, so that one argument holding both (a shell's -c) is no server's.
    Else from ps, whose one line ends with both, a space between."""
    if paths.windows() or not _one_process(pid):
        return None
    how = load("data/processes.json")
    if os.path.exists(how["proc_cmdline"].format(pid="self")):
        try:
            with open(how["proc_cmdline"].format(pid=pid), "rb") as f:
                given = f.read()  # each argument ended by a NUL byte
        except OSError:
            return None
        if not given:
            return None
        ends = [os.fsencode(part) for part in how["server_ends_with"]]  # the script's ending, then the command
        last = given.removesuffix(b"\0").split(b"\0")[-len(ends):]
        return len(last) == len(ends) and last[0].endswith(ends[0]) and last[1:] == ends[1:]
    try:
        done = subprocess.run([part.format(pid=pid) for part in how["ps"]], capture_output=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, timeout=how["ps_timeout_s"])
    except (OSError, subprocess.SubprocessError):  # no ps, or one that took too long (subprocess has ended it)
        return None
    line = done.stdout.removesuffix("\n") if done.returncode == 0 else ""
    return line.endswith(" ".join(how["server_ends_with"])) if line else None


def _past_the_venv_launcher(command, env):
    """Windows: command and env, with this Python's base executable for a venv's python.exe (the module docstring)."""
    base = getattr(sys, "_base_executable", None) or sys.executable
    if command[0] != sys.executable or os.path.normcase(base) == os.path.normcase(sys.executable):
        return command, env
    return [base, *command[1:]], dict(env, __PYVENV_LAUNCHER__=sys.executable)


def _one_process(pid):
    return 0 < pid <= PID_MAX


def _ended(pid, wait_ms):
    """Windows: whether process pid has ended, or no process has the id, within wait_ms; PermissionError when this user
    may not open it."""
    calls = _windows_calls()
    try:
        handle = calls.OpenProcess(SYNCHRONIZE, False, pid)
    except OSError as error:
        if getattr(error, "winerror", None) == ERROR_INVALID_PARAMETER:
            return True
        raise
    try:
        return calls.WaitForSingleObject(handle, wait_ms) == WAIT_OBJECT_0
    finally:
        calls.CloseHandle(handle)


def _windows_calls():
    import _winapi  # Windows only

    return _winapi
