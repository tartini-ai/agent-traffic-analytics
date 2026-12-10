"""The pages of a session in the order they opened (the replay page's pages section, under "Who acted, when": which
pages the session went to, the page it came in on and the page it left from).

PostHog's session list named each session's start point and end point, and its replay lists the session's events in
time order beside the player; this does the same for pages. A page opens when a page view begins: cake.js's page
record (the "Open" of actions.py), or an rrweb Meta event in a cake 0.3.x recording; a page view whose record never
arrived begins at its first action or its first batch, whichever came first. A single-page app changes the address
without a new page view: cake.js records a changed pathname as a path signal in the env stream (web_time.PATH) when it
sees it, at its next record or flush, timed at the raw input that showed it when that time fits the records before,
else at that moment, and also writes the page's address on every batch it sends (batches.url: path and query, never
the fragment), which enriches signal paths with query strings, captures query-only transitions, and provides the
fallback for older recordings without path signals. A session with nothing to go by (a cake 0.3.4 visit) has one page:
its own address, from its start.

A page lasts until the next one opens, the last one until the session's end (the timeline's length). Its actions are
the visitor's input on it (All actions without the "Open" rows): an action belongs to the page of its own page view
open at that moment (before the view's first page: that page); an action without a page view, to the page open at
that moment. Who acted on a page is named as the session categories are: a human only, an agent only, both a
human and an agent (Human + agent), or unknown when all its actions are; a page without actions names nobody (None:
the page shows a dash, as no one acted on it).

    signals(con, session_id) -> (routes, opens, resumed)   one pass over the env stream: routes for views(), page
                                                       opens for actions.py, and the page views the session began on
                                                       while they were open already (session.py's page loads)
    views(con, session_id, routes=None) -> {page view: [Address]}   each page view's address and its later ones, oldest
                                                       first; None: the session's own address (cake 0.3.4)
    Visit(views, found, epoch)                         found: actions.recorded()
        .path_of(action)                               the address of the page an action was taken on
        .listed(length) -> [SessionPage]               the answer's "pages", in the order they opened
"""
import math
from collections import namedtuple

from agentcake import addresses, streams, web_time
from agentcake.api import visits
from agentcake.datafiles import sizes

# An address of a page view: when cake.js first recorded or sent it (epoch ms on the events' clock; None when no
# signal or batch says) and its path and query.
Address = namedtuple("Address", "t path")
# A page: when it opened (epoch ms), its address, and its page view (cake.js's pv; a 0.3.x Meta event's href; None for
# the session's own address).
Page = namedtuple("Page", "t path view")
OPEN = "open"  # the kind of the action that opens a page (actions.py)
HUMAN, AGENT, UNSURE = "human", "agent", "unsure"  # who took an action (a segment's actor)
HUMAN_AGENT, UNKNOWN = "human_agent", "unknown"  # who acted on a page, as the session categories name it
ROOT = "/"  # protocol: the path of an address without one
# protocol: cake.js's record of a tab session that began on a page already open (session.js rotate(): idle, max, reset,
# another tab); a page load begins its session with its page record instead
RESUMED = web_time.SCRIPT["session"]["record"]


def signals(con, session_id):
    """(routes, opens, resumed) from one pass over the session's env stream: routes is {page view: [(t, ty, path)]}
    for page/path records with a non-empty path; opens is [(t, page view)] for page records with a timestamp; resumed
    is {page view} for the page views this tab session began on while they were open already (RESUMED records)."""
    routes, opens, resumed = {}, [], set()
    marks = (f'"{web_time.PAGE}"', f'"{web_time.PATH}"', f'"{RESUMED}"')
    for ts, _, text, pv in streams.readable_events(con, session_id, [web_time.SIGNALS], with_page=True):
        if not any(mark in text for mark in marks):
            continue
        record = streams.stored_record(text)
        ty = record.get("ty") if isinstance(record, dict) else None
        if ty == RESUMED:
            if pv is not None:
                resumed.add(pv)
            continue
        if ty == web_time.PAGE and record.get("t") is not None:
            opens.append((record["t"], pv))
        if pv is None or ty not in (web_time.PAGE, web_time.PATH):
            continue
        raw_path = record.get("p")
        if not isinstance(raw_path, str) or not raw_path:
            continue
        when = _signal_time(record.get("t"), ts)
        if when is not None:
            routes.setdefault(pv, []).append((when, ty, raw_path))
    return routes, opens, resumed


def views(con, session_id, routes=None):
    """{page view: [Address]}: each page view's opening address and every later route change (env page/path signals
    merged with batches.url for query strings and legacy recordings), oldest first; None: the session's own address."""
    signal_routes = signals(con, session_id)[0] if routes is None else routes
    batches = _batch_routes(con, session_id)
    seen = dict.fromkeys((*batches, *signal_routes))
    out = {pv: _merge_view(signal_routes.get(pv, ()), batches.get(pv, ())) for pv in seen if pv is not None}
    url = con.execute("SELECT url FROM sessions WHERE id=?", (session_id,)).fetchone()[0]
    out[None] = [Address(None, visits.page_path(url) if url else ROOT)]
    return out


def _signal_time(raw_t, chunk_ts):
    """Exact record timestamp (preserving sub-millisecond floats) when valid and finite, else chunk timestamp."""
    if isinstance(raw_t, (int, float)) and not isinstance(raw_t, bool) and math.isfinite(raw_t):
        return raw_t
    return chunk_ts


def _batch_routes(con, session_id):
    """{page view: [(t, url)]} from batches with a URL, in the order cake.js numbered them."""
    out = {}
    for pv, t, url in con.execute("SELECT pv, t, url FROM batches WHERE session_id=? AND url IS NOT NULL "
                                  "ORDER BY pv, seq", (session_id,)):
        if pv is not None:
            out.setdefault(pv, []).append((t, url))
    return out


def _norm_signal(raw):
    """(full path and query, bare pathname) for a signal's pathname without urlsplit."""
    no_frag = raw.split("#", 1)[0]
    base = no_frag.split("?", 1)[0] or ROOT
    return no_frag or ROOT, base


def _norm_batch(raw):
    """(full path and query, bare pathname) for a batch's URL, as visits.page_path() reads a session's: an empty one is
    the root; invalid URLs stay literal."""
    if not raw:
        return ROOT, ROOT
    parts = addresses.split(raw)
    if parts is None:
        return raw, raw
    base = parts.path or ROOT
    return base + ("?" + parts.query if parts.query else ""), base


def _merge_view(signals, batches):
    """Merge one page view's env page/path signals and batch URLs into oldest-first Addresses. A batch URL as long as
    the collector keeps one (sizes.json max_chars.url) and without a query may have been cut inside its pathname: it
    stands for the page open then when that page's pathname begins with its own."""
    cap = sizes()["max_chars"]["url"]
    entries, untimed_enrich, batch_slice = [], None, batches
    if batches and batches[0][0] is None:
        full0, base0 = _norm_batch(batches[0][1])
        batch_slice = batches[1:]
        if not signals:
            entries.append({"t": None, "path": full0, "base": base0, "confirmed": True})
        else:
            _, first_ty, first_raw = min(
                (((t, ty != web_time.PAGE, order), ty, raw) for order, (t, ty, raw) in enumerate(signals)),
                key=lambda item: item[0],
            )
            if first_ty == web_time.PAGE and _norm_signal(first_raw)[1] == base0:
                untimed_enrich = (full0, base0)
            elif first_ty != web_time.PAGE:
                entries.append({"t": None, "path": full0, "base": base0, "confirmed": True})
    events = []
    for order, (t, ty, raw) in enumerate(signals):
        full, base = _norm_signal(raw)
        events.append(((t, ty != web_time.PAGE, False, order), ty, full, base, False))
    for index, (t, raw) in enumerate(batch_slice):
        if t is not None:
            full, base = _norm_batch(raw)
            events.append(((t, True, True, index), None, full, base, len(raw) >= cap and "?" not in raw))
    for (t, _, _, _), ty, full, base, cut in sorted(events, key=lambda item: item[0]):
        if ty is not None:
            if not entries or entries[-1]["base"] != base:
                entries.append({"t": t, "path": full, "base": base, "confirmed": False})
                if (untimed_enrich is not None and ty == web_time.PAGE and len(entries) == 1
                        and entries[0]["base"] == untimed_enrich[1]):
                    entries[0]["path"], entries[0]["confirmed"], untimed_enrich = untimed_enrich[0], True, None
        elif not entries:
            entries.append({"t": t, "path": full, "base": base, "confirmed": True})
        elif cut and entries[-1]["base"] != base and entries[-1]["base"].startswith(base):
            entries[-1]["confirmed"] = True  # the open page, its address cut short
        elif not entries[-1]["confirmed"] and entries[-1]["base"] == base:
            entries[-1]["path"], entries[-1]["confirmed"] = full, True
        elif entries[-1]["path"] != full:
            entries.append({"t": t, "path": full, "base": base, "confirmed": True})
    return [Address(entry["t"], entry["path"]) for entry in entries]


class Visit:
    """The pages of one session and the page each of its actions was taken on."""

    def __init__(self, views, found, epoch):
        self.found, self.epoch = found, epoch
        self.pages = _opened(views, found) or [Page(epoch, views[None][0].path, None)]
        self._of_view = {}
        for index, opened in enumerate(self.pages):
            self._of_view.setdefault(opened.view, []).append(index)

    def page_of(self, action):
        """The index of the page an action was taken on (see the module docstring)."""
        indexes = self._of_view.get(action.view) or range(len(self.pages))
        if action.kind == OPEN:
            return next((index for index in indexes if self.pages[index].t == action.t), indexes[0])
        found = indexes[0]
        for index in indexes:
            if self.pages[index].t <= action.t:
                found = index
        return found

    def path_of(self, action):
        return self.pages[self.page_of(action)].path

    def listed(self, length):
        """The answer's pages: path, when it opened and how long the visit stayed (ms inside 0 … length), its actions
        and who acted on it."""
        taken = [[] for _ in self.pages]
        for action in self.found:
            if action.kind != OPEN:
                taken[self.page_of(action)].append(action.who)
        opened = [min(length, max(0, round(page.t - self.epoch))) for page in self.pages]
        ends = opened[1:] + [length]
        return [{"path": page.path, "at_ms": at, "duration_ms": max(0, end - at), "actions": len(who), "who": named(who)}
                for page, at, end, who in zip(self.pages, opened, ends, taken)]


def named(actors):
    """Who acted, named as the session categories name it: both a human and an agent, human_agent; else whichever
    of them did; else unknown; None when nobody acted."""
    found = set(actors)
    if not found:
        return None
    if HUMAN in found and AGENT in found:
        return HUMAN_AGENT
    return next((who for who in (AGENT, HUMAN) if who in found), UNKNOWN)


def _opened(views, found):
    """The pages in the order they opened: one per Open action, one for each page view that has an address but no
    Open (from its first action or batch), and one for each later address of a page view."""
    pages = [Page(action.t, (views.get(action.view) or views[None])[0].path, action.view)
             for action in found if action.kind == OPEN]
    with_open = {action.view for action in found if action.kind == OPEN}
    first_action = {}
    for action in found:  # found is in time order
        first_action.setdefault(action.view, action.t)
    for view, history in views.items():
        if view is None:
            continue
        begun = [t for t in (first_action.get(view), history[0].t) if t is not None]
        if view not in with_open and begun:
            pages.append(Page(min(begun), history[0].path, view))
        pages += [Page(address.t, address.path, view) for address in history[1:]]
    return sorted(pages, key=lambda opened: opened.t)
