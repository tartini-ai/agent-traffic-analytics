"""Running cake in the background: `start`, `stop`, and running(), the health check behind `status`.

start() launches `python3 -I -X utf8 agentcake/__main__.py _serve` detached from the terminal (processes.py says how on
each system, and why in UTF-8 mode), logging to $CAKE_HOME/cake.log, writes its pid to $CAKE_HOME/cake.pid and waits up
to start_wait_s until that server answers on the local page: its health names its id, as another server that took the
port first (a second start at the same moment) is not the one started. When that other server is this folder's and the
one started has ended, start says it is already running, and cake.pid names it where it still names the one started. On
Windows a server that could not leave the job of the program that ran start (an AI tool's sandbox) may end with that
command, and start says so.

stop() asks that process to end and returns once it has exited, waiting up to stop_wait_s (it used to say "stopped"
right after asking, while the server still ran for about half a second, so a start straight after could find the port
taken). A pid file whose process has ended (the computer restarted, the server crashed) is removed, only while it still
names that process: a start since may have written another, and another stop may have removed it. Windows does not
remove a file another process has open (a status reading it): the file is left, and the next stop finds that its process
has ended. A live process is asked only when the AgentCake answering on the local page keeps its data in this $CAKE_HOME
and has the pid file's id (its /api/health says both): after a restart the id may be another program's, which stop used
to end. One that does not answer so is left alone and reported, with how to see what it is, and its pid file is kept, as
it may be the server on another port. Where no connection to the local page is allowed at all (a sandbox, an AI tool's,
as doctor tells it from nothing listening), stop says to run it outside instead. An AgentCake of this folder from before
0.6.5 names no id in its health: on macOS and Linux its server gets SIGTERM once the command line of the process
cake.pid names is that of AgentCake's server (data/processes.json), as Debian's start-stop-daemon checks a process
before it signals it, and is left alone otherwise. On macOS and Linux stop asks with SIGTERM. On Windows os.kill ends a
process at once (TerminateProcess), with no cleanup, and would end whatever program has the id once the server has ended
and the id passed on. So there stop asks the server itself, as `jupyter server stop` does: POST /api/stop on the local
page's own address (api/stop.py), with that id, which the server checks again is its own. The server is held from before
it is checked until it has ended (processes.held), as Windows may give the id of an ended process to the next program it
starts; an answer that does not come, or comes cut short, is the server ending. A server that has not exited in time
keeps its pid file and is named for kill -9, or on Windows for taskkill when stop held it all along. One this user may
not open on Windows is not held (another user's, or an elevated one): its id may have passed to another program by then,
so stop says it cannot tell whether the server has exited, and names no id. A second stop is no way to wait longer: by
then the server's page is gone.

running() returns the /api/health answer of the server on the configured port, or None; running_here() says whether that
server keeps its data in this $CAKE_HOME, which `migrate`, `delete` and stop must know (they write the same files).
ask() posts to the running cake as this computer's own page does (`delete` asks it to delete that way). Both ask the
local page directly, never through a proxy (urllib takes HTTP_PROXY, and on Windows the system's proxy, for 127.0.0.1
too), and take a redirect as the answer, never as another address to ask: whatever listens on the port could send the
health check elsewhere, or turn the request into a GET (302). Started from the .pyz, the server is told the .pyz in
$AGENTCAKE_PYZ, and from an installed wheel's command that command in $AGENTCAKE_COMMAND, so the commands its pages name
run (paths.launcher).
"""
import http.client
import json
import os
import signal
import time
import urllib.error
import urllib.request
from http import HTTPStatus

from agentcake import paths, processes
from agentcake.api import stop as stop_api
from agentcake.config import base_url, ensure_cfg, load_cfg
from agentcake.datafiles import load
from agentcake.responses import JSON
from agentcake.wording import text

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is the answer (an HTTPError), as in register.py: never a second address to ask, nor one to read
    (urllib reads the address before redirect_request, and one no URL can have is a ValueError there)."""

    def http_error_302(self, req, fp, code, msg, headers):
        return None  # no handler takes it, so urllib raises HTTPError with its status

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302


DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)  # the local page itself


class ErrorAnswer(Exception):
    """The running cake answered with an error: .status, and its own words (or the status) as the message."""

    def __init__(self, status, said):
        super().__init__(said)
        self.status = status


def running(c=None):
    c = c or load_cfg()
    try:
        with DIRECT.open(base_url(c) + "/api/health", timeout=c["health_timeout_s"]) as r:
            return json.load(r)
    except Exception:
        return None


def running_here(c=None):
    """Whether a cake answers on the configured port (of c, the settings read once) with this data folder: another
    folder's cake is not this one, and neither is an answer that names no folder."""
    return _here(running(c))


def ask(base, route, payload, timeout):
    """The running cake's JSON answer to POST route with payload, sent as this computer's own page sends it;
    ErrorAnswer for an answer that is an error or a redirect, OSError when it could not be asked (refused, reset, timed
    out) or its answer was cut short: inside its body, or before a length that says so (urllib reads an empty body,
    which is no JSON)."""
    request = urllib.request.Request(base + route, data=json.dumps(payload).encode(), method="POST",
                                     headers={"Content-Type": JSON, "Origin": base, "Accept": JSON})
    try:
        with DIRECT.open(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise ErrorAnswer(error.code, _said(error) or f"HTTP {error.code}") from error
    except (http.client.HTTPException, ValueError) as error:  # IncompleteRead; a JSONDecodeError for one cut short
        raise ConnectionError(f"{type(error).__name__}: {error}") from error


def start():
    c = ensure_cfg()
    if running(c):
        print(text("already_running", base=base_url(c))); return 0
    env = os.environ.copy()
    if paths.running_pyz():  # the server runs the unpacked copy; its pages name the .pyz all the same (paths.launcher)
        env[paths.PYZ_ENV] = paths.running_pyz()
    if paths.running_command():  # likewise an installed wheel's command, which the server's own argv does not name
        env[paths.COMMAND_ENV] = paths.running_command()
    with open(paths.log_file(), "ab") as log:  # the server writes to its own copy of the file, this process never
        p, in_job = processes.start_detached(processes.own_python(paths.MAIN_FILE, "_serve"), log, env)
    with open(paths.pid_file(), "w", encoding="utf-8") as f:
        f.write(str(p.pid))
    deadline = time.monotonic() + c["start_wait_s"]
    up, health = False, None
    while not up and time.monotonic() < deadline:
        time.sleep(c["start_poll_s"])
        health = running(c)
        up = _answers_as(health, p.pid)
    if not up and _here(health) and type(health.get("pid")) is int and p.poll() is not None:
        return _hand_over(c, p.pid, health["pid"])  # another start's server listens, and this one's could not
    print(text("started", pid=p.pid, base=base_url(c)) if up else text("did_not_start", log=paths.log_file()))
    if in_job:  # it may end with the command that ran start, slow to come up or not
        print(text("start_in_job", launcher=paths.launcher()))
    return 0 if up else 1


def _hand_over(c, ours, theirs):
    """Two starts at once: cake.pid names the server that runs, where it still names this start's, which ended."""
    try:
        if processes.read_pid(paths.pid_file()) == ours:
            with open(paths.pid_file(), "w", encoding="utf-8") as f:
                f.write(str(theirs))
    except (OSError, ValueError):  # gone, or written since: a stop or another start has it in hand
        pass
    print(text("already_running", base=base_url(c))); return 0


def stop():
    c = load_cfg()
    try:
        pid = processes.read_pid(paths.pid_file())
    except FileNotFoundError:
        print(text("was_not_running")); return 0
    except (OSError, ValueError) as error:
        print(text("stop_pid_unreadable", file=paths.tilde(paths.pid_file()), error=error)); return 1
    with processes.held(pid) as held:  # on Windows only
        if not processes.alive(pid):  # it ended without stop (a restart, a crash); its id may be another program's
            return _was_not_running(pid)
        health = running(c)  # where the request goes too, on Windows: the settings are read once
        if _here(health) and "pid" not in health and not paths.windows():  # an AgentCake from before 0.6.5
            return _stop_older(c, pid, health)
        if not (_here(health) and _answers_as(health, pid)):
            print(_not_checked(c, pid, health)); return 1
        if not paths.windows():
            return _signal_to_stop(c, pid)
        return _ask_to_stop(c, pid, held)


def _stop_older(c, pid, health):
    """macOS and Linux: SIGTERM to the process cake.pid names once its command line is an older server's (the module
    docstring); else nothing is stopped, and stop says how to look."""
    command = processes.command_line(pid)
    if command is not None and command.endswith(load("data/processes.json")["older_server_ends_with"]):
        return _signal_to_stop(c, pid)
    print(text("stop_older_running", version=health.get("version"), port=c["port"], pid=pid)); return 1


def _signal_to_stop(c, pid):
    """macOS and Linux: SIGTERM to the server the pid file names."""
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:  # it ended since it answered
        return _was_not_running(pid)
    except PermissionError as error:  # a sandbox (an AI tool's) that forbids signals, or another user's server
        print(text("stop_not_allowed", pid=pid, error=error.strerror, launcher=paths.launcher())); return 1
    return _stopped(c, pid, held=False)


def _ask_to_stop(c, pid, held):
    """Windows: POST /api/stop with the pid file's id, which the server checks again is its own; held, whether stop
    holds the process (processes.held)."""
    try:
        ask(base_url(c), stop_api.ROUTE, {"pid": pid}, c["health_timeout_s"])
    except ErrorAnswer as refused:  # 409: the cake answering is another process than the pid file names
        conflict = refused.status == HTTPStatus.CONFLICT
        print(_unsure(c, pid) if conflict else text("stop_refused", pid=pid, error=refused)); return 1
    except OSError:  # no answer, or one cut short: the server, which has this id, is ending
        pass
    return _stopped(c, pid, held)


def _not_checked(c, pid, health):
    """Why stop leaves the live process pid alone: where no connection to the local page is allowed at all (a
    sandbox, an AI tool's, as doctor tells it from nothing listening), stop is to run elsewhere; else no cake of this
    folder with this id answers, and the process may be another program."""
    if health is None:
        from agentcake.doctor import BLOCKED, reach  # only once the page did not answer
        reached = reach(c)
        if reached.problem == BLOCKED:
            return text("stop_blocked", pid=pid, base=base_url(c), error=reached.error, launcher=paths.launcher())
    return _unsure(c, pid)


def _unsure(c, pid):
    """What stop says of a live process that the cake on the port does not name as its own."""
    return text("stop_unsure_running", pid=pid, pid_file=paths.tilde(paths.pid_file()), port=c["port"])


def _stopped(c, pid, held):
    """Once process pid, asked to stop, has exited: its pid file removed, and the exit code."""
    if not processes.wait_exit(pid, c["stop_wait_s"], c["stop_poll_s"]):
        print(_not_stopped(c, pid, held)); return 1
    _forget(pid)
    print(text("stopped")); return 0


def _not_stopped(c, pid, held):
    """What stop says of a server it has not seen exit in time (the module docstring says why on Windows)."""
    log = paths.tilde(paths.log_file())
    if paths.windows() and not held:  # its id may be another program's by now
        return text("stop_unconfirmed", log=log)
    return text("did_not_stop", pid=pid, seconds=c["stop_wait_s"], log=log)  # with taskkill on Windows


def _was_not_running(pid):
    _forget(pid)
    print(text("was_not_running")); return 0


def _forget(pid):
    """Removes cake.pid while it names pid: a start since may have written its own server's id, and another stop may
    have removed it already; one Windows will not remove is left (the module docstring)."""
    try:
        if processes.read_pid(paths.pid_file()) == pid:
            os.remove(paths.pid_file())
    except (OSError, ValueError):
        pass


def _answers_as(health, pid):
    """Whether a health answer is that of process pid: a whole number, as /api/stop takes it (true equals 1)."""
    return isinstance(health, dict) and type(health.get("pid")) is int and health["pid"] == pid


def _here(health):
    """Whether a health answer names this data folder: the same folder by any path or spelling (a link, another case
    where the disk ignores case)."""
    home = health.get("home") if isinstance(health, dict) else None
    if not (isinstance(home, str) and home):
        return False
    try:
        return os.path.samefile(home, paths.home())
    except (OSError, ValueError):  # a folder that is not there, or a name no path can have (a NUL)
        return False


def _said(error):
    """The words of an error answer's JSON body, or None: no body, one cut short, or not JSON."""
    try:
        with error:
            said = json.loads(error.read()).get("error")
    except (OSError, http.client.HTTPException, ValueError, AttributeError):
        return None
    return said if isinstance(said, str) else None
