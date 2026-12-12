"""systemd's notify protocol, for `agentcake serve` under deploy/cake.service (Type=notify, WatchdogSec).

    notify(state) -> bool     send one state ("READY=1", "WATCHDOG=1", "STOPPING=1") to the socket systemd names in
                              $NOTIFY_SOCKET; False, and nothing sent, without one (a terminal, Docker, a unit of
                              Type=simple, Windows) or when the send fails
    watchdog_s() -> float|None  half of the watchdog interval systemd gives in $WATCHDOG_USEC, how often to send
                              WATCHDOG=1, as sd_watchdog_enabled() advises; None when systemd watches no process, or
                              watches another ($WATCHDOG_PID)

The protocol is a datagram of NAME=VALUE lines on an AF_UNIX socket (sd_notify(3), freedesktop.org; the approach, not
libsystemd's code): a path, or an abstract socket when it begins with "@". Python's standard library has no sd_notify,
and AgentCake depends on nothing else (README), so the dozen lines are here.
"""
import os
import socket

from agentcake.datafiles import load


def settings():
    return load("data/liveness.json")["systemd"]


def _address(name):
    """$NOTIFY_SOCKET's address: an abstract socket's name with a leading NUL in place of "@"."""
    return "\0" + name[1:] if name.startswith("@") else name


def notify(state):
    name = os.environ.get(settings()["socket_variable"])
    if not name or not hasattr(socket, "AF_UNIX"):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.connect(_address(name))
            sock.sendall(state.encode("utf-8"))
    except OSError:  # systemd went away, or the socket is not one: serve goes on, unwatched
        return False
    return True


def watchdog_s():
    names = settings()
    usec, pid = os.environ.get(names["watchdog_usec_variable"]), os.environ.get(names["watchdog_pid_variable"])
    if not usec or not usec.isdigit() or int(usec) <= 0:
        return None
    if pid and pid != str(os.getpid()):
        return None
    return int(usec) / names["usec_per_s"] * names["ping_share"]
