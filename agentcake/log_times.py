"""The time of a web server's access log line, in ms since the epoch (agentcake/log_formats.py, which reads the rest of
the line): from the roles data/logs.json gives a format's time fields (nginx's $msec, $time_local and $time_iso8601;
Apache's %t and %{sec}t, %{msec}t and %{usec}t, begin: or end: too), or from Caddy's JSON time. A time that cannot be
read is None, never an error: log lines hold visitors' addresses.

    line_ms(roles) -> ms or None     roles: {role: the logged text} of one line
    json_ms(value) -> ms or None     a JSON value in any of Caddy's time_formats that name a moment: a number of
                                     seconds, ms or ns (us too) since the epoch, told apart by its size, or text:
                                     ISO 8601 with its offset, or the Common Log Format's time (wall: no offset, none)
"""
import datetime
import decimal
import re

from agentcake.units import MS_PER_S

CLF_TIME = re.compile(r"([0-9]{2})/([A-Za-z]{3})/([0-9]{4}):([0-9]{2}):([0-9]{2}):([0-9]{2}) "
                      r"([+-])([0-9]{2})([0-9]{2})")
CLF_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")  # protocol: CLF
US_PER_MS = 1000  # protocol: 1 ms = 1000 microseconds
PER_SECOND = (1, 10 ** 3, 10 ** 6, 10 ** 9)  # protocol: the s, ms, us and ns in a second
MOST_S = 10 ** 11  # protocol: a time in seconds is less until the year 5138, one in ms has been more since 1973


def line_ms(roles):
    """A line's time from its time roles (seconds with a fraction, ms, seconds or microseconds since the epoch;
    the Common Log Format's time; ISO 8601 with its offset), None when none can be read."""
    try:
        if roles.get("time_s"):
            return int(decimal.Decimal(roles["time_s"]) * MS_PER_S)
        if roles.get("time_ms"):
            return int(roles["time_ms"])
        if roles.get("time_sec"):
            return int(roles["time_sec"]) * MS_PER_S
        if roles.get("time_us"):
            return int(roles["time_us"]) // US_PER_MS
        clf = roles.get("time_clf") or roles.get("time_clf_bracketed")
        if clf:
            return _clf_ms(clf)
        if roles.get("time_iso"):
            return _iso_ms(roles["time_iso"])
    except (ValueError, decimal.InvalidOperation):
        return None
    return None


def _clf_ms(value):
    found = CLF_TIME.fullmatch(value)
    if not found:
        return None
    day, month, year, hour, minute, second, sign, offset_hours, offset_minutes = found.groups()
    if month not in CLF_MONTHS:
        return None
    offset = datetime.timedelta(hours=int(offset_hours), minutes=int(offset_minutes))
    moment = datetime.datetime(int(year), CLF_MONTHS.index(month) + 1, int(day), int(hour), int(minute), int(second),
                               tzinfo=datetime.timezone(-offset if sign == "-" else offset))
    return int(moment.timestamp()) * MS_PER_S


def _iso_ms(value):
    moment = datetime.datetime.fromisoformat(value)
    return round(moment.timestamp() * MS_PER_S) if moment.tzinfo else None


def json_ms(value):
    if type(value) in (int, float):  # json.loads reads NaN and Infinity too, and a number of any length
        unit = next((unit for unit in PER_SECOND if 0 <= value < MOST_S * unit), None)
        return None if unit is None else round(value * MS_PER_S / unit)
    if isinstance(value, str):
        try:
            return _clf_ms(value) if CLF_TIME.fullmatch(value) else _iso_ms(value)
        except ValueError:
            return None
    return None
