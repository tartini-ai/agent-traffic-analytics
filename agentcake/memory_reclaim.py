"""What `agentcake serve` frees before its watch restarts it for memory (liveness.py): the soft step before the hard
one.

    reclaim(memory) -> dict|None   free what serve can, and keep the record: at_ms, before_bytes, after_bytes,
                                   limit_bytes, took_ms. None when memory() cannot say serve's memory before and after
    last() -> dict|None            this process's last record (/api/health's memory.reclaim), None before the first

memory() gives serve's own memory and the most it may hold, in bytes, as liveness.Watch reads them; liveness.py writes
each record in the log. A reclaim:
  - forgets the cache that grows with traffic and is worked out again when it is needed: the browser and system names
    of User-Agents (web_device.forget). The other caches hold what the package's own files give, which does not grow,
    or the Web Bot Auth results of signed sessions (collect.py), which the later uploads of those sessions need;
  - collects Python's garbage (gc.collect), which also empties Python's lists of free objects;
  - has glibc's malloc give the free memory it holds back to the system (process_memory.trim: malloc_trim(0), on Linux
    with glibc only).
It frees little. Measured on Debian 13 after load, a reclaim freed about 6 to 12 MB, at most 2% of a 600 MB limit,
nearly all of it malloc's, in 6 to 39 ms, and serve took it again as it worked. Most of the memory that serve holds but
does not use is in Python's own blocks of small objects, which Python gives back only once every object in a block is
freed; and near the limit, most of serve's memory is in use (judging a long session takes memory in proportion to its
records). So the restart at restart_share is what keeps serve within its limit: a reclaim only spares a restart when
serve is just over it.
"""
import gc
import time

from agentcake import process_memory, web_device
from agentcake.storage_config import now_ms
from agentcake.units import MS_PER_S

_last = []  # the record of this process's last reclaim (last())


def reclaim(memory):
    before, most = memory()
    began = time.monotonic()
    web_device.forget()
    gc.collect()
    process_memory.trim()
    took_ms = round((time.monotonic() - began) * MS_PER_S)
    after, _ = memory()
    if None in (before, after, most):  # /proc could not be read (at the limit of open files): nothing to record
        return None
    _last[:] = [{"at_ms": now_ms(), "before_bytes": before, "after_bytes": after, "limit_bytes": most,
                 "took_ms": took_ms}]
    return _last[0]


def last():
    return _last[0] if _last else None
