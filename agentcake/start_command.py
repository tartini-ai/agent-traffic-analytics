"""`agentcake start`: cake in the background (daemon.py has `stop`, and running(), the health check behind
`status`).

start() says the cake is already running only when the AgentCake that answers on the local page's port keeps its data
in this $CAKE_HOME (its health names its folder: local_answers.here, as stop checks). It said so of any answer:
another CAKE_HOME's cake on that port, or a server an SSH tunnel brings to it, and started nothing; such an answer, or
one that names no folder, is named for what it is (start_other_folder), and nothing starts.

start() launches `python3 -I -X utf8 agentcake/__main__.py _serve` detached from the terminal (processes.py says how on
each system, and why in UTF-8 mode), logging to $CAKE_HOME/cake.log, writes its pid to $CAKE_HOME/cake.pid and waits up
to start_wait_s until that server answers on the local page: its health names its id, as another server that took the
port first (a second start at the same moment) is not the one started. The wait ends once the server started has ended,
unless another process holds the folder (owner.lock), for which it may have waited in vain: the other server.
start_wait_s is 60 seconds by default, as long as pg_ctl waits for PostgreSQL. It was 6, and start said the server did
not come up while a slow or busy disk only delayed it (GitHub's Windows machines, whose file system stalls now and then:
9.4 and 12.6 seconds). After data/start.json's slow_s (those 6 seconds) with no answer, or at the end of a shorter
wait, start checks once that it may connect to the local page at all (doctor.connect, as stop does): where it may not
(an AI tool's sandbox, a firewall), no answer can come, so start waits no longer and ends the server it started, which
would hold the data folder against the start the person runs next, in their own terminal, and says so, as stop and
delete do; else it says once that the server is taking longer than usual, as PostHog's own deployment says how long it
may wait. At the end of the wait a server that
still runs is still starting: start says so, with its address and the log, leaves it running and fails, as pg_ctl
tells "server did not start in time" from "could not start server"; one that has ended did not come up. Ctrl+C ends
the wait alone, as the server runs apart from the terminal, and start says how far it got. On Windows the
note that a server that could not leave the job of the program that ran start may end with that command comes before
the wait, flushed: an AI tool may end the command before a wait of a minute does.
When that other server answers as a current cake of this folder, it holds the folder, for which the server started
waits in vain (serve takes owner.lock before it listens): start ends its own, says the cake is already running, and
cake.pid names the other where it still names the one started. A cake.pid this account may not write ends the server
just started, which stop could not find, and start says why.
Before it starts the server, start asks for the data folder (owner.lock, locks.owner), which it lets go at once for the
server to take: held by another process for longer than owner_wait_s (a second cake of this folder on another port, a
deletion under way), it says which process has which folder and starts nothing, cake.pid as it was; when another
start's server took the folder meanwhile and answers by then, the cake is already running.
Started from the .pyz, the server is told the .pyz in $AGENTCAKE_PYZ, and from an installed wheel's command that
command in $AGENTCAKE_COMMAND, so the commands its pages name run (paths.launcher).
"""
import contextlib
import os
import subprocess
import time

from agentcake import daemon, local_answers, locks, paths, processes
from agentcake.config import base_url, ensure_cfg
from agentcake.datafiles import load
from agentcake.wording import text


def start():
    c = ensure_cfg()
    health = daemon.running(c)
    if health:  # something answers on the port already
        return _answering(c, health)
    try:
        with locks.owner():  # free, or let go within owner_wait_s (a server on its way out); let go at once: the
            pass  # server takes it next, and would wait for the start that started it
    except locks.Owned as owned:  # another cake of this folder on another port, or a deletion under way
        if daemon.running_here(c):  # another start's server took the folder while this one waited
            print(text("already_running", base=base_url(c))); return 0
        print(owned); return 1
    except OSError as error:  # not opened: another account's (a start run with sudo once), or a full disk
        print(text("start_owner_unopened", file=paths.tilde(paths.owner_lock_file()), error=error.strerror or error))
        return 1
    env = os.environ.copy()
    if paths.running_pyz():  # the server runs the unpacked copy; its pages name the .pyz all the same (paths.launcher)
        env[paths.PYZ_ENV] = paths.running_pyz()
    if paths.running_command():  # likewise an installed wheel's command, which the server's own argv does not name
        env[paths.COMMAND_ENV] = paths.running_command()
    with open(paths.log_file(), "ab") as log:  # the server writes to its own copy of the file, this process never
        p, in_job = processes.start_detached(processes.own_python(paths.MAIN_FILE, "_serve"), log, env)
    try:
        processes.write_pid(paths.pid_file(), p.pid)
    except OSError as error:  # this account may not write it (read-only, another user's), or the disk is full: no
        return _unwritten(c, p, error)  # server without it
    if in_job:  # it may end with the command that ran start, which an AI tool may end before the wait does: said now
        print(text("start_in_job", launcher=paths.launcher()), flush=True)
    began = time.monotonic()
    try:
        up, health, blocked = _wait(c, p, began)
    except KeyboardInterrupt:  # Ctrl+C reaches start alone: the server has a session or process group of its own
        print(_not_up(c, p, round(time.monotonic() - began))); return 1
    if not up and _this_folders(health):  # another start's server has the folder, which this one's waits for in vain
        _end(p, c)
        return _hand_over(c, p.pid, health["pid"])
    if blocked and p.poll() is None:  # nothing here can see it answer, and it would hold the folder against the start
        _end(p, c)  # the person runs next, in their own terminal: there it starts, or says the same
        daemon.forget_pid(p.pid)  # "Nothing was started": cake.pid names no server
        print(text("start_blocked", base=base_url(c), error=blocked.error, launcher=paths.launcher())); return 1
    print(text("started", pid=p.pid, base=base_url(c)) if up else _not_up(c, p, c["start_wait_s"]))
    _say_unreadable_replays()
    return 0 if up else 1


def _say_unreadable_replays():
    """What doctor says of stored replays this Python cannot read (doctor.unreadable_words): zstd ones an AgentCake
    before 0.6.5 stored, or lzma ones on a Python built without lzma. doctor is imported here: it imports much that
    start needs no more."""
    from agentcake.doctor import unreadable_words
    words, unreadable = unreadable_words()
    if unreadable:
        print(words)


def _wait(c, p, began):
    """Waits up to start_wait_s from began for the server this start started, p, to answer as itself: (up, the last
    health answer, the doctor.Reach that ended the wait where connections to the local page are blocked here, else
    None). The wait ends once another current cake of this folder answers, or once p has ended, unless another process
    holds the folder (daemon.held_elsewhere), for which p may have waited in vain. Once data/start.json's slow_s has
    passed with no answer, or at the end of a shorter wait, start checks once that it may connect at all (_blocked):
    where it may not, no answer can come, and the wait ends; else it says that the server is slow to start, flushed, as
    the program that ran start may read no further (an AI tool that ends a command after a time of its own)."""
    health, told, slow_s = None, False, load("data/start.json")["slow_s"]
    while time.monotonic() - began < c["start_wait_s"]:
        time.sleep(c["start_poll_s"])
        health = daemon.running(c)
        if local_answers.answers_as(health, p.pid):
            return True, health, None
        if _this_folders(health) or (p.poll() is not None and not daemon.held_elsewhere()):
            return False, health, None
        if not told and time.monotonic() - began >= slow_s:
            told, blocked = True, daemon.blocked(c)
            if blocked:
                return False, health, blocked
            if p.poll() is None:  # not of one that has ended, waiting for another process that holds the folder
                print(text("start_slow", seconds=c["start_wait_s"]), flush=True)
    return False, health, (None if told else daemon.blocked(c))


def _not_up(c, p, seconds):
    """What start says of its server that did not answer as itself after seconds: it still runs at the end of the wait,
    or when Ctrl+C ended it, still starting (a slow or busy disk, a big database to set up), and status shows when it
    is up, as pg_ctl says "server did not start in time"; or it has ended, and its log says why, as pg_ctl says "could
    not start server". start fails both ways: it has not seen the server answer."""
    if p.poll() is None:
        return text("start_still_starting", pid=p.pid, seconds=seconds, base=base_url(c),
                    launcher=paths.launcher(), log=paths.log_file())
    return text("did_not_start", log=paths.log_file())


def _this_folders(health):
    """Whether a health answer is that of a current cake of this folder (one that names its id, and so has taken
    owner.lock before it listened)."""
    return local_answers.here(health) and local_answers.current(health)


def _unwritten(c, p, error):
    """cake.pid could not be written: the server just started, p, ends, as stop could not find it, and start says
    why."""
    _end(p, c)
    print(text("start_pid_unwritten", file=paths.tilde(paths.pid_file()), error=error.strerror or error)); return 1


def _end(p, c):
    """Ends the server this start started, p (this process started it, so its id is still its own), while it is still
    coming up or waiting for the folder: terminate (on Windows TerminateProcess, which ends it where it is), then kill
    once stop_wait_s has passed."""
    p.terminate()
    try:
        p.wait(c["stop_wait_s"])
    except subprocess.TimeoutExpired:  # slow to end after SIGTERM: it would run on without cake.pid
        p.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(c["stop_wait_s"])


def _answering(c, health):
    """What start says of the AgentCake that answers on its port before it starts one: this folder's is running;
    another folder's (another CAKE_HOME's, a server an SSH tunnel brings here), or one that names none, is not."""
    if local_answers.here(health):
        print(text("already_running", base=base_url(c))); return 0
    print(text("start_other_folder", port=c["port"], folder=paths.tilde(paths.home()), launcher=paths.launcher()))
    return 1


def _hand_over(c, ours, theirs):
    """Two starts at once: cake.pid names the server that runs, where it still names this start's, which ended. Where
    that cannot be written, start says which id to write, and fails: stop would find no server there."""
    try:
        named = processes.read_pid(paths.pid_file())
    except (OSError, ValueError):  # gone, or written since: a stop or another start has it in hand
        named = None
    if named == ours:
        try:
            processes.write_pid(paths.pid_file(), theirs)
        except OSError as error:  # a full disk, say: the file still names the server that ended
            print(text("start_pid_not_handed_over", base=base_url(c), pid=theirs, file=paths.tilde(paths.pid_file()),
                       error=error.strerror or error)); return 1
    print(text("already_running", base=base_url(c))); return 0
