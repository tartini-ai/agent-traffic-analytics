"""Weak signals: patterns agents show but humans show too, so each only adds a reason (layer "weak") and never
changes a verdict (a guessed pattern never makes a Bot or an Agent).

    facts(signals, requests, raw, settings=None, local=True) -> what the signals below read, for verdict.decide's
                                                                evidence["weak"]
    reasons(found, settings=None) -> [reason dicts]

  timezone-country   the browser's time zone, by any of its names, is not one the address's country uses (IANA's
                     zone.tab: timezones.json)
  language-country   the browser's languages name regions, none of them the address's country
  same-address       many sessions from one address (its salted hash) within a window
  header-order       a User-Agent that claims a browser, on requests whose header names come in an order that
                     browser does not send (local mode only: on a server every upload passes a front door, a CDN,
                     a load balancer or a reverse proxy, which sends the headers in its own order)
  display-change     the screen's colour depth or size changed within the session (Claude in Chrome's tab
                     reported 30 where its user's own window reported 24)
  window-jump        the window jumped across the screen while keeping its size
  rhythm             most steps come after a still pause (as when an AI looks at the page before it acts): "is
                     there time to think". Its other half, nearly every step right after the previous one,
                     was removed: humans step that way as often as agents do, so it only
                     wrote "like a script" into humans' replays
The keyboard and assistive-tool guard is the verdict's own (the reason behavior.assistive). The address's
country is the city database's for the visitor's address, looked up on a server (geoip.place, through
netfacts.look_up); in local mode, and on a server without the database, the first two have nothing to compare.
Thresholds and the header anchors: agentcake/data/verdict.json "weak". The first two are after bot-signal's
timezone-mismatch and accept-language-geo-mismatch (isTimezoneMismatch and isAcceptLanguageGeoMismatch in
src/server/timezone.ts, github.com/okasi/bot-signal 25a4e7b0159f, MIT): the ideas only, no code copied; the time zone is
compared with the zones the country uses, not by its offset.

signals: env_signals' dict; requests: the visit's request facts (oldest first); raw: the raw stream's records; local:
the uploads reached this computer's own listener straight from the browser (evidence.py: local mode).
"""
import itertools

from agentcake import datafiles
from agentcake.detect import segment
from agentcake.detect.shapes import distinct, is_measure, list_of, object_of
from agentcake.detect.verdict_text import reason
from agentcake.units import MS_PER_S, PERCENT, S_PER_HOUR

SETTINGS_FILE = "data/verdict.json"
TIMEZONES_FILE = "data/timezones.json"
LANGUAGE_SEPARATOR, QUALITY_SEPARATOR, SUBTAG_SEPARATOR = ",", ";", "-"  # protocol: Accept-Language (RFC 9110 12.5.4)
REGION_LENGTH = 2  # protocol: a BCP 47 region subtag of two letters (ISO 3166-1)
MOVE = "move"
GEO = "geo"
GEO_SIZE, GEO_POSITION = slice(2, 4), slice(4, 6)  # protocol: cake.js geo record g = [iw, ih, ow, oh, sx, sy, ...]


def facts(signals, requests, raw, settings=None, local=True):
    """What the weak signals read, from one session's signals, request facts and raw records (see the docstring)."""
    rule = (settings or datafiles.load(SETTINGS_FILE))["weak"]
    envs = [object_of(page.get("env")) for page in signals.get("pages") or []]
    headers = [dict((name.lower(), value) for name, value in fact.get("headers") or []) for fact in requests]
    return {"country": next((f["country"] for f in reversed(requests) if f.get("country")), None),
            "timezones": _distinct(env.get("tz") for env in envs if isinstance(env.get("tz"), str)),
            "languages": _distinct([tag for env in envs for tag in list_of(env.get("languages")) if isinstance(tag, str)]
                                   + [tag for h in headers for tag in _accepted(h.get("accept-language"))]),
            "user_agents": _distinct(h.get("user-agent") for h in headers),
            # a request whose order is not known (a web server log's page request) has no "names"
            "header_orders": [fact["names"] for fact in requests if fact.get("names")] if local else [],
            "color_depths": _distinct(depth for depth in (object_of(env.get("screen")).get("cd") for env in envs)
                                      if is_measure(depth)),
            "screens": _distinct(_size(env.get("screen")) for env in envs),
            "window_jump": _window_jump(raw),
            "steps": _steps(raw, rule["rhythm"]),
            "address_sessions": None}


def reasons(found, settings=None):
    """The weak reasons these facts give; [] for None (nothing recorded)."""
    if not found:
        return []
    rule = (settings or datafiles.load(SETTINGS_FILE))["weak"]
    out = []
    country, listed = found.get("country"), datafiles.load(TIMEZONES_FILE)
    for tz in found.get("timezones") or []:
        users = listed["zones"].get(tz) or listed["other_names"].get(tz)
        if country and users and country not in users:
            out.append(reason("weak.timezone-country", "page", tz, tz=tz, country=country))
    regions = _distinct(_region(tag) for tag in found.get("languages") or [])
    if country and regions and country not in regions:
        out.append(reason("weak.language-country", "page", regions, languages=", ".join(found["languages"]),
                          country=country))
    same = found.get("address_sessions")
    if same is not None and same >= rule["same_address"]["min_sessions"]:
        out.append(reason("weak.same-address", "collector", same, n=same,
                          hours=round(rule["same_address"]["window_s"] / S_PER_HOUR)))
    out += _header_order(found, rule["header_order"])
    if len(found.get("color_depths") or []) > 1 or len(found.get("screens") or []) > 1:
        out.append(reason("weak.display-change", "page", found.get("color_depths"),
                          depths=", ".join(map(str, found.get("color_depths") or [])),
                          sizes=", ".join(found.get("screens") or [])))
    jump = found.get("window_jump")
    if jump is not None and jump >= rule["window_jump"]["min_px"]:
        out.append(reason("weak.window-jump", "page", jump, px=round(jump)))
    out += _rhythm(found.get("steps"), rule["rhythm"])
    return out


def _distinct(values):
    return distinct(value for value in values if value not in (None, ""))


def _accepted(header):
    """The language tags of an Accept-Language value, without their weights."""
    return [part.split(QUALITY_SEPARATOR)[0].strip() for part in (header or "").split(LANGUAGE_SEPARATOR)
            if part.strip()]


def _region(tag):
    """The country a language tag names, or None: its region subtag stands before its extensions, each begun by a
    single letter or digit (BCP 47 2.1: de-DE-u-co-phonebk is Germany's, in a phone book's order)."""
    parts = itertools.takewhile(lambda part: len(part) > 1, str(tag).split(SUBTAG_SEPARATOR))
    regions = [p.upper() for p in list(parts)[1:] if len(p) == REGION_LENGTH and p.isalpha()]
    return regions[0] if regions else None


def _size(screen):
    screen = object_of(screen)  # a size of two numbers, else none
    return f"{screen['w']}x{screen['h']}" if is_measure(screen.get("w")) and is_measure(screen.get("h")) else None


def window_geometry(record):
    """(size, place) of one of cake.js's geometry records, each a tuple of numbers; None for any other record, or one
    whose size or place is not numbers a JavaScript number holds as whole pixels (shapes.is_measure: the server keeps
    what a browser uploaded, and a jump between two places must be a number too)."""
    g = record.get("g") if record.get("ty") == GEO else None
    if not isinstance(g, list) or len(g) < GEO_POSITION.stop:
        return None
    size, place = tuple(g[GEO_SIZE]), tuple(g[GEO_POSITION])
    numbers = all(map(is_measure, size + place))
    return (size, place) if numbers else None


def _window_jump(raw):
    """The largest move of the window's position between two geo records with the same window size, in px."""
    jumps, previous = [], None
    for record in raw or []:
        geometry = window_geometry(record)
        if geometry is None:
            continue
        if previous and previous[0] == geometry[0]:
            (x0, y0), (x1, y1) = previous[1], geometry[1]
            jumps.append(max(abs(x1 - x0), abs(y1 - y0)))
        previous = geometry
    return max(jumps) if jumps else None


def _steps(raw, rule):
    """{"n", "still"}: steps (actions that are not pointer moves) and the share that came after a still pause (no
    input at all for still_ms)."""
    segments = segment.actions(segment.visitor_events(sorted(raw or [], key=lambda record: record["t"])))
    pairs = [(prev, seg) for prev, seg in zip(segments, segments[1:]) if seg["kind"] != MOVE]
    if not pairs:
        return {"n": 0, "still": None}
    idle = [seg["start"] - prev["end"] for prev, seg in pairs]
    return {"n": len(pairs), "still": sum(gap >= rule["still_ms"] for gap in idle) / len(pairs)}


def _header_order(found, rule):
    claims = any(rule["browser_token"] in (ua or "") for ua in found.get("user_agents") or [])
    if not claims:
        return []
    for names in found.get("header_orders") or []:
        if rule["first"] not in names or (rule["before"] in names
                                          and names.index(rule["before"]) < names.index(rule["first"])):
            return [reason("weak.header-order", "collector", names[:rule["shown"]], browser=rule["browser"],
                           order=", ".join(names[:rule["shown"]]))]
    return []


def _rhythm(steps, rule):
    if not steps or steps["n"] < rule["min_steps"]:
        return []
    if steps["still"] >= rule["still_share"]:
        return [reason("weak.rhythm-pauses", "page", steps["still"], pct=round(steps["still"] * PERCENT),
                       seconds=round(rule["still_ms"] / MS_PER_S))]
    return []
