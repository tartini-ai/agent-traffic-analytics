"""Time zones as the tests make them, and this computer's.

zone(name) is the zone as the setting makes it (agentcake/timezone.py chosen: on a computer without a timezone database,
Windows, from the copy AgentCake brings), except that a name the database doesn't know raises. The setting would follow
this computer then, and a test would go on in this computer's zone without a word.

AgentCake reads this computer's zone from the C library: time.localtime, and periods' conversions of None
(datetime.fromtimestamp with no zone, time.mktime). A test can set the C library's zone only where Python has
time.tzset (Unix); Windows' C runtime takes it from Windows' settings. So computer_in(case, name) makes this computer's
zone up, the same on every system, for tests about what AgentCake does with it; timezone_set(name) sets the C
library's, for the tests of AgentCake's reading of it, which skip where Python has no time.tzset (TZSET, NO_TZSET).
"""
import contextlib
import datetime
import os
import time
import zoneinfo
from unittest import mock

from agentcake import timezone
from agentcake.api import periods

TZSET = hasattr(time, "tzset")
NO_TZSET = ("this computer's zone is set by time.tzset, which only Unix's Python has "
            "(Windows' C runtime reads Windows' settings)")


def zone(name):
    """The zone name names (a ZoneInfo, or datetime.timezone.utc for UTC); ZoneInfoNotFoundError when the timezone
    database doesn't know it."""
    if not timezone.known(name):
        raise zoneinfo.ZoneInfoNotFoundError(f"No time zone found with key {name}")
    return timezone.chosen({"timezone": name})


def localtime_in(kept):
    """time.localtime of a computer whose C library keeps the zone kept (a ZoneInfo, or datetime.timezone.utc)."""
    def localtime(s=None):
        moment = datetime.datetime.fromtimestamp(time.time() if s is None else s, kept)
        return time.struct_time((*moment.timetuple()[:8], int(bool(moment.dst())), moment.tzname(),
                                 int(moment.utcoffset().total_seconds())))
    return localtime


def computer_in(case, name):
    """This computer in the zone named name for the rest of the test case, made up as AgentCake reads it: $TZ names
    it, the C library's clock keeps it (time.localtime), and periods' conversions of this computer's times are its."""
    kept = zone(name)
    clock, moment = periods._clock, periods._moment
    case.enterContext(mock.patch.dict(os.environ, {"TZ": name}))
    case.enterContext(mock.patch.object(time, "localtime", localtime_in(kept)))
    case.enterContext(mock.patch.object(periods, "_clock", lambda ms, z: clock(ms, kept if z is None else z)))
    case.enterContext(mock.patch.object(periods, "_moment", lambda c, z: moment(c, kept if z is None else z)))


@contextlib.contextmanager
def timezone_set(name):
    """This computer's zone set to name meanwhile ($TZ, then time.tzset); afterwards $TZ as it was, then time.tzset
    again, in that order, also when the test fails meanwhile."""
    try:
        with mock.patch.dict(os.environ, {"TZ": name}):
            time.tzset()
            yield
    finally:
        time.tzset()
