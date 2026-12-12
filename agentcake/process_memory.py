"""The memory `agentcake serve` holds, against the most it may hold, on Linux: what liveness.py watches and
/api/health reports.

    anon_bytes() -> int|None     this process's own data, in memory or in swap: /proc/self/status RssAnon plus VmSwap
                                 (at the limit, the kernel moves it to swap where the server has any, and RssAnon alone
                                 would then stay low while the process grows); None off Linux
    limit_bytes() -> int|None    the most it may hold: the least of its cgroup's memory limits (cgroup v2 memory.max
                                 along its path up to the root; v1 memory.limit_in_bytes) and the machine's memory;
                                 None where it cannot be read (off Linux)
    settle() -> (bool, bool)     at serve's start: no_huge_pages() and fewer_arenas(), whether each was done
    no_huge_pages() -> bool      turn transparent huge pages off for this process and the processes it starts
                                 (prctl PR_SET_THP_DISABLE); whether that was done
    fewer_arenas() -> bool       let glibc's malloc keep arena_max arenas at most (mallopt M_ARENA_MAX), as
                                 MALLOC_ARENA_MAX does; whether that was done (False: another C library, or not Linux)
    trim() -> bool|None          have glibc's malloc give the free memory it holds back to the system (malloc_trim(0));
                                 whether it gave any; None where there is no glibc (another C library, or not Linux)

Huge pages: with /sys/kernel/mm/transparent_hugepage/enabled at "always" (Debian 13's cloud kernel has it so), the
kernel backs a program's memory with 2 MB pages, and khugepaged turns any 2 MB of address space with one page in use
into a whole 2 MB page (max_ptes_none 511, the default). Python's heap is many small objects with free space between
them, so such a page can hold far more than the objects in it. Redis turns them off for its own process the same way
(its disable-thp setting), and Redis's documentation asks for them off. In an hour's test of serve under load, they
made no difference to its memory. The flag is the process's, kept by the processes it starts (prctl(2), Linux 3.15
and later).

Arenas: glibc's malloc gives threads arenas of their own, up to 8 per CPU, and each keeps the memory freed in it for
later. serve answers each connection in a thread of its own, so the freed memory of many arenas adds up: in an hour's
test under load, malloc held 10.5 MB with 2 arenas and 17.6 MB with 16. Python runs one thread at a time (the GIL),
so more arenas buy it next to no speed; 2 is the value Heroku's guide on glibc's memory gives (MALLOC_ARENA_MAX=2),
set here so that it holds however serve is started.
"""
import ctypes
import os
import sys

from agentcake.datafiles import load


CGROUP_FIELDS = 3  # protocol: /proc/self/cgroup's lines are hierarchy-ID:controller-list:cgroup-path (cgroups(7))


def settings():
    return load("data/liveness.json")["linux"]


def _linux():
    return sys.platform.startswith("linux")


def anon_bytes():
    if not _linux():
        return None
    names = settings()
    wanted, found = (names["anon_field"], names["swap_field"]), {}
    try:
        with open(names["status_file"], encoding="ascii") as status:
            for line in status:
                if line.startswith(wanted):
                    name, value, *_ = line.split()
                    found[name] = int(value) * names["status_unit_bytes"]
    except (OSError, ValueError):  # no /proc (a sandbox), or a line of another shape
        return None
    if names["anon_field"] not in found:  # a kernel without the field
        return None
    return found[names["anon_field"]] + found.get(names["swap_field"], 0)  # no VmSwap: a kernel without swap


def limit_bytes():
    if not _linux():
        return None
    limits = [limit for limit in (_cgroup_limit(), _machine_bytes()) if limit]
    return min(limits) if limits else None


def _machine_bytes():
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (OSError, ValueError):
        return None


def _cgroup_limit():
    """The least memory limit of this process's cgroup and those above it, or None when none is set or readable."""
    names = settings()
    root = names["cgroup_root"]
    try:
        with open(names["cgroup_file"], encoding="utf-8") as f:
            lines = [fields for fields in (line.rstrip("\n").split(":", CGROUP_FIELDS - 1) for line in f)
                     if len(fields) == CGROUP_FIELDS]
    except OSError:
        return None
    if os.path.exists(os.path.join(root, names["v2_marker"])):
        paths = [path for hierarchy, _, path in lines if hierarchy == "0"]
        return _least(root, paths[0], names["v2_limit"]) if paths else None
    for _, controllers, path in lines:
        if names["v1_controller"] in controllers.split(","):
            return _least(os.path.join(root, names["v1_controller"]), path, names["v1_limit"])
    return None


def _least(mount, path, file_name):
    """The least limit in file_name along path, from the process's own cgroup up to the mount. In a container the
    mount is the container's own cgroup and the path names it as the host sees it: the mount's own file counts then."""
    found, parts = [], [part for part in path.split("/") if part]
    for depth in range(len(parts), -1, -1):
        value = _read_limit(os.path.join(mount, *parts[:depth], file_name))
        if value is not None:
            found.append(value)
    return min(found) if found else None


def _read_limit(path):
    try:
        with open(path, encoding="ascii") as f:
            value = f.read().strip()
    except OSError:
        return None
    return int(value) if value.isdigit() else None  # "max" (v2): no limit there


def settle():
    return no_huge_pages(), fewer_arenas()


def no_huge_pages():
    if not _linux():
        return False
    try:
        return _libc().prctl(settings()["thp_disable"], 1, 0, 0, 0) == 0
    except (OSError, AttributeError):  # no prctl to call: a C library without it
        return False


def fewer_arenas():
    if not _linux():
        return False
    names = settings()
    try:
        return _libc().mallopt(names["arena_max_option"], names["arena_max"]) == 1
    except (OSError, AttributeError):  # musl and other C libraries have no such option
        return False


def trim():
    """malloc keeps what a program frees for its next requests, and gives back to the system only the free memory at
    the top of its heap; malloc_trim(0) gives back every free whole page, wherever it is in the heap (glibc 2.8 and
    later, all arenas)."""
    if not _linux():
        return None
    try:
        malloc_trim = _libc().malloc_trim
    except (OSError, AttributeError):  # musl and other C libraries have no malloc_trim
        return None
    malloc_trim.argtypes = [ctypes.c_size_t]
    return malloc_trim(0) == 1


def _libc():
    return ctypes.CDLL(None, use_errno=True)
