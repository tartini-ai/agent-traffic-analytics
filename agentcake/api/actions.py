"""'All actions' of a session (the session page lists it): the pages opened and what the visitor did, never what was typed.

An action is a page opened (cake.js's page record, kept per page view; the rrweb Meta event of a cake 0.3.x recording)
or one of the visitor's own actions in the raw stream, as data/actions.json defines them for the whole of AgentCake
(detect/visitor_actions.py: a click, a key or typed input, a wheel, a scroll the visitor's own input caused; a page
that scrolls itself makes none). Keys and typing on the same target and page by the same actor, each closer than
action_merge_ms to the one before, are one action, typing when they typed ("Type in #email"), else keys ("Press a key on
#search": cake.js never records which key); a wheel and the scrolling it causes on one page are one scroll, whichever
run the scrolling falls in (the browser reports a scroll after the wheel that caused it). An action has one actor, its
first input's: a key in another actor's run begins an action of its own, so a hand-off at a key begins one. A
recording without raw input (cake 0.3.x) gives the input rrweb kept (detect/rrweb_events.py), by the same definition.
Each action says what in words (api.en.json: "Click #add", "Type in #email"; cake.js keeps a field's length, never its
text, and no selector of a private field), who acted (the stored segment it falls in; outside every segment, `whole`:
the verdict of a Human or an Agent only session, else unsure) and on which page (pages.py: the page of its page view
open then, so a single-page app's new address shows). The list holds at most data/api.json max_actions, the earliest;
the pages section counts them all.

    recorded(con, session_id, runs, whole, views, opens=None) -> [Action]  every action, in time order, with who took
                                                                  it; a cake 0.3.x recording adds its pages' addresses
                                                                  to views (pages.views)
    listed(found, path_of, epoch) -> [contract Action]            "All actions": the first max_actions; path_of(action)
                                                                  is the address of the page it was taken on
    who_at(runs, whole) -> who(t)                                 who acted at a moment
    share(found) -> {human, agent, unsure}                        each actor's share of the actions, whole percents
    taken(con, session_id, verdict, turns, runs, views=None, opens=None, beside=None, evidence=None, detail=None)
                                                     -> [Action]  every action of one tab session, as its page finds
                                                                  them (a session's share counts all its tabs'
                                                                  together: rows.py), told_by() its session's verdict
    told_by(beside, own, detail, runs, counting=()) -> (runs, whole)   what one tab session's actions are told by
                                                                  (who_at) in a session whose verdict is beside: one
                                                                  reading for the session list and the session page
    counting(con, session_id) -> {t_start}                        a tab session's human runs that count (told_by())
    held(runs, times) -> {index}                                  the runs that hold an action (run_index())
    first_turn(runs, times, handoffs) -> index or None            the run a tab's first turn begins at
"""
import json
import math
from collections import namedtuple

from agentcake import streams
from agentcake.api import visits
from agentcake.api.answers import numbers, words
from agentcake.api import pages
from agentcake.api.pages import Address
from agentcake.detect import rrweb_events, visitor_actions
from agentcake.detect.verdict import load_settings
from agentcake.detect.verdict_runs import KEY_STEP_MS, long_runs
from agentcake.visit_verdict import HUMAN_RUN

RAW, REPLAY = "raw", "rrweb"
OPEN = "open"
TYPE, KEY, SCROLL = "type", "key", "scroll"  # data/actions.json's kinds that join their neighbours
KEYBOARD = (TYPE, KEY)  # keys and typing on one target are one action: typing when it typed
WHOLE_VERDICTS = ("human", "agent")  # a Human's or an Agent's input outside every segment is still theirs
AGENT, UNSURE, HUMAN_AGENT, HUMAN, BOT = "agent", "unsure", "human_agent", "human", "bot"
THIN = "thin"  # data/api.json evidence: a Human on limited evidence
TARGET = "s"  # protocol: the raw record's selector of its target (cake.js raw.js)
# One action: when (epoch ms on the events' clock), its kind (OPEN or data/actions.json's), its target's selector,
# its page view (cake.js's pv; a 0.3.x Meta event's href; None when it has none) and who took it.
Action = namedtuple("Action", "t kind target view who")


def share(found):
    """Each actor's share of the session's actions (the ones All actions lists, without the pages opened), whole
    percents that add up to 100; all 0 for a session with no action. The agent's is its own actions' alone, a half
    down (visits.whole_percents): an action moved between the person and unsure never moves it."""
    taken = [action.who for action in found if action.kind != OPEN]
    counts = [taken.count(who) for who in visits.WHO]
    return dict(zip(visits.WHO, visits.whole_percents(counts, alone=visits.WHO.index(AGENT))))


def taken(con, session_id, verdict, turns, runs, views=None, opens=None, beside=None, evidence=None, detail=None):
    """recorded() of one tab session, found as its page finds them (the session list's share is the page's): verdict
    and turns, its own verdict and agent_turns; runs, its stored segments (t_start, t_end, actor); beside, the verdict
    of the session it is in (None: its own), evidence and detail its own (told_by())."""
    runs, whole = told_by(beside or verdict, {"verdict": verdict, "agent_turns": turns, "evidence": evidence}, detail,
                          runs, counting(con, session_id) if evidence == THIN else ())
    if views is None:
        routes, opens, _ = pages.signals(con, session_id)
        views = pages.views(con, session_id, routes)
    return recorded(con, session_id, runs, whole, views, opens)


def told_by(beside, own, detail, runs, counting=()):
    """(runs, whole): what one tab session's actions are told by (who_at()) in a session whose verdict is beside; own
    is the tab's {"verdict", "agent_turns", "evidence"}, detail its stored verdict (JSON text), runs its stored
    segments, counting the starts of its human runs long enough to count (counting(): read for a tab on limited
    evidence). As a session of one tab tells them (whole: its verdict, None for a Human + agent tab, whose input outside
    every run is unsure), but where its session counts it otherwise (visit_verdict.merge): in a session that is no
    Script bot's, a Script bot decides nothing, so its actions are no one's, whatever its runs say (in a session of
    Script bots each tab tells its actions as it alone does); beside an agent's tab, a tab on limited evidence counts
    only by a human's run that counted (its verdict's human_run), so the actions in its human runs long enough to count
    are the person's when its verdict found one, and every other one is no one's."""
    if own["verdict"] == BOT and beside != BOT:
        return [], None
    if beside == AGENT and own["evidence"] == THIN:
        counted = bool(detail and json.loads(detail).get(HUMAN_RUN))
        return ([run for run in runs if run[-1] == HUMAN and run[0] in counting] if counted else []), None
    return runs, (None if own["agent_turns"] == HUMAN_AGENT else own["verdict"])


def counting(con, session_id):
    """The starts of a tab session's stored human runs long enough to count as one side of a Human + agent session, as
    its judge counts its timeline's runs (detect/verdict_runs.py long_runs: n_actions steps over at least min_span_s).
    A stored run begins where its timeline run did, unless that one began before an earlier run ended: it then begins
    where they ended (verdict_runs.segments: stored runs never overlap), and its stored span says nothing of its
    judge's, so its steps alone decide."""
    rule, out, ended = load_settings()["mixed"], set(), None
    stored = con.execute("SELECT t_start, t_end, actor, n_actions FROM segments WHERE session_id=? ORDER BY t_start",
                         (session_id,)).fetchall()
    for t_start, t_end, who, n in stored:
        run = {"who": who, "start": t_start, "end": t_end, "n": n or 0}
        moved = ended is not None and t_start <= ended + KEY_STEP_MS  # where earlier runs ended: maybe not its judge's
        if long_runs([dict(run, start=-math.inf) if moved else run], HUMAN, rule):
            out.add(t_start)
        ended = t_end if ended is None else max(ended, t_end)
    return out


def recorded(con, session_id, runs, whole, views, opens=None):
    """Every action of the session, oldest first, input merged as the module docstring says, with who took it."""
    found = _raw_actions(con, session_id) + _page_opens(con, session_id, opens)
    if not found:
        found = _replay_actions(con, session_id, views, opens=not any(view is not None for view in views))
    merged, who = [], who_at(runs, whole)
    for t, kind, target, view in sorted(found, key=lambda action: action[0]):
        last, actor = (merged[-1] if merged else None), who(t)
        if (last and last["view"] == view and (last["who"] == actor or kind not in KEYBOARD)
                and t - last["until"] <= numbers()["action_merge_ms"]
                and _joins(last, kind, target) and _same_page(views, view, last["until"], t)):
            last["until"] = t
            last["kind"] = TYPE if TYPE in (kind, last["kind"]) else last["kind"]
            continue
        merged.append({"t": t, "until": t, "kind": kind, "target": target, "view": view, "who": actor})
    return [Action(action["t"], action["kind"], action["target"], action["view"], action["who"]) for action in merged]


def listed(found, path_of, epoch):
    """The first max_actions of found as "All actions" lists them: when (ms from epoch), who, what, which page."""
    return [{"at_ms": max(0, round(action.t - epoch)), "who": action.who, "what": _what(action, path_of),
             "page": path_of(action)} for action in found[:numbers()["max_actions"]]]


def who_at(runs, whole):
    """who(t): the actor of the stored segment a moment falls in; outside every segment, whole: the verdict of a Human or
    an Agent only session (None for a Human + agent session), else unsure."""
    fallback = whole if whole in WHOLE_VERDICTS else UNSURE

    def who(t):
        run = run_at(runs, t)
        return run[-1] if run else fallback
    return who


def raw_type(record):
    """A raw record's type when it is text, as cake.js sends it; None for any other value (a client other than cake.js:
    the collector keeps any record with a time, and the judge's input leaves such a type out too)."""
    ty = record.get("ty")
    return ty if isinstance(ty, str) else None


def run_at(runs, t):
    """The stored segment (t_start, t_end, actor) a moment falls in, ends included; None when it falls in none."""
    index = run_index(runs, t)
    return None if index is None else runs[index]


def run_index(runs, t):
    """The index of the first of the runs a moment falls in, ends included (run_at()); None when it falls in none."""
    return next((index for index, run in enumerate(runs) if run[0] <= t <= run[1]), None)


def held(runs, times):
    """The indexes of the runs that hold an action: the run each of the actions' moments falls in (run_index()), the one
    whose actor who_at() gives the action."""
    return {index for index in (run_index(runs, t) for t in times) if index is not None}


def first_turn(runs, times, handoffs):
    """The index of the run a tab's first turn begins at (session_title.told(), session_tabs._steps()); None when no run
    holds an action. Its judge marks a hand-off from a run with an action before it (detect/handoff.py: an action whose
    moment its span holds, ends included, of the raw input, where a scroll a wheel caused has its own moment): with its
    judge's hand-offs, of the runs of the actor the first one is from, before it, the first that holds an action
    (held()), else the first whose span holds one, else the last (the scroll All actions joins to its wheel in the run
    before); else, or with none, the first run that holds an action."""
    holding = held(runs, times)
    if handoffs:
        mark = min(handoffs, key=lambda handoff: handoff["t"])
        own = [index for index, run in enumerate(runs) if run[-1] == mark.get("from") and run[0] < mark["t"]]
        found = next((index for index in own if index in holding), None)
        if found is None:
            found = next((index for index in own if any(runs[index][0] <= t <= runs[index][1] for t in times)), None)
        if found is None and own:
            found = own[-1]
        if found is not None:
            return found
    return next((index for index, run in enumerate(runs) if run[-1] != UNSURE and index in holding), None)


def _joins(last, kind, target):
    """Whether input of this kind on this target belongs to the action before it (both on one page, close enough):
    keys and typing on the same target, or scrolling (a wheel names the element under the pointer, the scroll it
    causes none)."""
    if kind in KEYBOARD and last["kind"] in KEYBOARD:
        return last["target"] == target
    return kind == SCROLL and last["kind"] == SCROLL


def _same_page(views, view, start, end):
    """Whether no new address opened between start and end: in this page view, or, for input without one (the
    replay's, in a session without raw input or page records), in any page view but at the first of them all, as
    pages.Visit places such input by its time alone (input before the first page is on it)."""
    if view is None:
        changes = sorted(address.t for key, history in views.items() if key is not None for address in history
                         if address.t is not None)[1:]
    else:
        changes = [address.t for address in views.get(view, ())[1:] if address.t is not None]
    return not any(start < t <= end for t in changes)


def _raw_actions(con, session_id):
    definition = visitor_actions.load()
    wanted = set(definition["kinds"]) | set(definition["caused_by"])  # the actions and the input a scroll needs
    records, views = [], {}
    for _, _, text, page in streams.readable_events(con, session_id, [RAW], with_page=True):
        if not any(name in text for name in wanted):
            continue
        record = _event(text)
        if record is not None and raw_type(record) in wanted and record.get("t") is not None:
            records.append(record)
            views[id(record)] = page
    return [(record["t"], kind, record.get(TARGET), views[id(record)])
            for record, kind in visitor_actions.found(records, definition)]


def _page_opens(con, session_id, opens=None):
    if opens is None:
        _, opens, _ = pages.signals(con, session_id)
    return [(t, OPEN, None, page) for t, page in opens]


def _replay_actions(con, session_id, views, opens=True):
    """The input (and, with opens=True, the pages) of a recording without raw input or page records, from its rrweb
    events; when opens is True (a cake 0.3.x recording with no page views of its own), adds each page's address to
    views, its href standing for its page view."""
    events = [event for event in (_event(text) for _, _, text in streams.readable_events(con, session_id, [REPLAY]))
              if event is not None]
    out = [(event["timestamp"], OPEN, None, _href(event["data"])) for event in events
           if opens and event.get("type") == rrweb_events.META and isinstance(event.get("data"), dict)]
    for href in {href for _, _, _, href in out if href}:
        views.setdefault(href, [Address(None, visits.page_path(href))])
    out += [(event["t"], kind, None, None)
            for event, kind in visitor_actions.found(rrweb_events.events_from_rrweb(events))]
    return out


def _event(text):
    """A stored record, or None for one this Python's json cannot read (streams.stored_record: nested deeper than it
    reads, 3.11 about 1,000 levels, or a number of more digits): it is left out, as an action of no kind."""
    return streams.stored_record(text)


def _href(data):
    """A Meta event's href when it is text, as rrweb records it; a value of another shape (an upload holds whatever was
    sent) is none, as a page record's path of another shape is (pages.signals)."""
    href = data.get("href")
    return href if isinstance(href, str) else None


def _what(action, path_of):
    said = words()["actions"]
    if action.kind == OPEN:
        return said["open"].format(page=path_of(action))
    if action.target and action.kind in said and "{target}" in said[action.kind]:
        return said[action.kind].format(target=action.target)
    return said.get(action.kind + "_plain", said[action.kind])
