"""The lab's 25 behaviour features of a segment, and their missing variant for recordings without raw input.

Part of the behaviour layer. Input: the events of a segment (segment.py) and of its whole session,
in the raw-event format of our lab's raw.js (rrweb_events.py rebuilds it from rrweb recordings). Output: a dict of
the 25 features in FEATURES order. A feature with nothing to measure is None ("no data"), never 0; the behaviour
model reads None as "no evidence".

Ported from our own code with the same definitions and the same arithmetic, so the numbers matched exactly when ported
(some definitions were narrowed since: below, and pointer_features.py): the behaviour lab's labcore.py (feats, FEATURES;
2026-11-11), and the missing variant from the PostHog study's phcore.py (blank_unobservable, 2026-11-12). One change in
how, not what: the lab rescanned the whole session for every click and every scroll; here those lookups use time indexes
built once per session (SessionIndex), so a long session costs O(n log n) instead of O(n^2). Parameters come from
agentcake/data/features.json ("features", "unobservable").

Four definitions were narrowed after other projects' rules, all MIT, ideas and
thresholds only, no code copied: moves_before_click reads only a mouse's clicks (bot-signal's isPointerClick,
github.com/okasi/bot-signal 25a4e7b0159f, src/behavioral/analysis.ts); input_no_keydown reads only typed text and no
touch session (agent-detector's insertWithoutKeys, github.com/doubleagent-so/agent-detector a523214c3b67,
src/behavior/features.ts); screen_eq_client needs two places (bot-signal's cdp-input-coordinate-leak);
scroll_no_wheel also takes a finger, a held button and a release as the input behind a scroll (agent-detector's
scroll drivers, src/behavior/scroll.ts and features.ts).

The features, by group:
- pointer path (trusted mousemoves): n_move, move_rate (per second), straightness (end-to-end distance / path
  length), speed_cv (spread of the speeds / their mean), jerk_any (1 if the speed ever jumps).
- clicks: moves_before_click (mousemoves with a place dispatched just before, those stamped the click's own
  millisecond too when they came first; only for clicks a mouse made, mouse_click(), that do not repeat
  the previous one in place, approached_clicks()), click_center_norm and click_center_px (distance from the centre of
  the clicked element: 0 in the middle, 1 on a corner; and in pixels), click_lt1px (share under a pixel),
  hover_before_click (a mouseover on the same element just before), down_up_ms (mousedown to click).
- pointer hardware (pointer_features.py): zero_movement_frac (movementX/Y both 0, not counting the moves a browser
  sends where a pointer rests while the page scrolls), screen_eq_client (screenX/Y equal clientX/Y, counted only
  when they are equal at screen_eq_min_positions different places in the session), pressure_zero_click
  (pointerdowns with pressure 0), screen_offset_jump (screen-minus-client offset changed between pointer events on a
  page, which a real mouse does not do while the window stays put).
- scroll and keys: wheel_n, scroll_no_wheel (scrolls with no wheel or key just before, no finger on the screen or
  button held down, no release just before, and not the page's own smooth scroll that goes on after one of those),
  keys_n, input_no_keydown
  (typed text with no keydown just before; only typed text, not a paste, an autofill, a drop or an input method's
  composition, and not in a session where a finger or a pen gave input), key_iv_cv (spread of
  the gaps between keydowns), key_burst (share of gaps too short for a hand); keys_n and both read the presses only,
  not a held key's repeats (rp), which come at the keyboard's own pace (cadence.py leaves them out too), and the two
  are measured only with a clock that can (cadence.fine_clock: Firefox's resistFingerprinting stamps keys alike).
- page state and timing: untrusted (device events a script dispatched, untrusted_events: a button, a key, the
  pointer, the wheel or a finger), no_focus (of the clicks, keys and typed text, no_focus_events: a person moves the
  pointer over and scrolls a window that is not active, but clicks and types only in one that is), hidden,
  pause_before_ms (wait since the previous segment ended).

no_focus, zero_movement_frac and screen_offset_jump were narrowed for 0.6.2 after a person who scrolled and hovered
the browser beside their editor was taken for an agent (agentcake/data/features.json says why and what was measured);
the lab's definitions read every event, and every move and press.

Events a script dispatched (isTrusted false) are the visitor's input only when an agent's script dispatched them, and
the page's own scripts dispatch them too: a carousel that turns its own page with element.click() while the visitor
sits still, a widget that sets a field. So every feature that reads the visitor's input (visitor_input(): the pointer's
path, approach and aim, the keys, the focus) leaves them out, and only those that imitate a device count, as untrusted:
pages do not fake their visitors' buttons, keys and pointer (agent-detector's drive.untrusted_events, which counts
untrusted pointer downs, keys and moves only, "page scripts and extensions can dispatch events during a human visit";
MIT, github.com/doubleagent-so/agent-detector a523214c3b67, src/behavior/features.ts, the idea only). Narrowed for
0.6.2; the lab counted every untrusted event and read them all.
"""
import bisect
import math
import statistics

from agentcake import datafiles
from agentcake.detect import cadence, pointer_features, segment
from agentcake.detect.clicks import TOUCH_OR_PEN, mouse_click, repeats_in_place
from agentcake.units import MS_PER_S

FEATURES =("n_move", "move_rate", "moves_before_click", "click_center_norm", "click_center_px", "straightness",
            "speed_cv", "jerk_any", "zero_movement_frac", "screen_eq_client", "wheel_n", "scroll_no_wheel",
            "keys_n", "input_no_keydown", "key_iv_cv", "untrusted", "no_focus", "hidden", "hover_before_click",
            "down_up_ms", "pause_before_ms", "key_burst", "click_lt1px", "pressure_zero_click", "screen_offset_jump")

CORNER = math.hypot(1, 1)  # distance from the centre of a box to a corner, in half-sides
SCRIPTED = segment.SCRIPTED
visitor_events = segment.visitor_events  # the model's input and the visitor's actions (segment.py)
FINE_CLOCK_MS = datafiles.load("data/behavior_model.json")["cadence"]["fine_clock_ms"]
TOUCH_EVENTS = frozenset({"touchstart", "touchend"})
FINGER = "touch"  # protocol: a pointer event's pointerType for a finger
PRESSES = frozenset({"mousedown", "pointerdown", "touchstart"})  # a button or a finger goes down
RELEASES = frozenset({"mouseup", "pointerup", "touchend"})  # and comes up again


def session_features(events, raw_input=True, params=None):
    """Cut a session into action segments (segment.actions) and measure each one.

    events: the session's events, any order (sorted here by time, as the lab's reader did).
    raw_input: False when the events were rebuilt from an rrweb recording only (rrweb_events.py). rrweb records no
        keys, no wheel, no screen position and no movementX/Y, so the features built on them are then "no data"
        (blank_unobservable), not 0: read as-is, every scroll would look wheel-less and all typing key-less.
    params: the whole features.json (default: the packaged one).
    Returns the segments of segment.actions(), each with its "features".
    """
    p = params or segment.load_params()
    events = sorted(events, key=lambda e: e["t"])
    index = SessionIndex(events, p["features"])
    segs = segment.actions(events, p["segments"])
    prev_end = None
    for seg in segs:
        values = _features(seg["events"], index, prev_end, p["features"])
        seg["features"] = values if raw_input else blank_unobservable(values, p["unobservable"]["features"])
        prev_end = seg["end"]
    return segs


def segment_features(seg_events, session_events=None, prev_end=None, params=None):
    """The 25 features of one segment.

    session_events: the whole session (time order), where lookups before a click or a scroll may reach; default:
    the segment alone. prev_end: end time of the previous segment, for pause_before_ms. params: the "features"
    section of features.json (default: the packaged one).
    """
    p = params or segment.load_params()["features"]
    return _features(seg_events, SessionIndex(session_events or seg_events, p), prev_end, p)


def mouse_clicks(events, params=None):
    """The session's clicks a mouse made (mouse_click()), in time order. params: the "features" section of
    features.json (default: the packaged one)."""
    return SessionIndex(events, params or segment.load_params()["features"]).mouse_clicks


def approached_clicks(events, params=None):
    """The session's mouse clicks that show an approach of their own, in time order: mouse_clicks() without the ones
    that repeat the previous click in place (SessionIndex.in_place). params as for mouse_clicks()."""
    index = SessionIndex(events, params or segment.load_params()["features"])
    return [c for c in index.mouse_clicks if id(c) not in index.in_place]


def visitor_input(events):
    """The events of the visitor's own devices, in their order: the events without the ones a script dispatched
    (isTrusted false: the page's own scripts' or an agent's), which show no hand, no aim and no focused window. An event
    that does not say (a recording without isTrusted) stays."""
    return [e for e in events if e.get("tr") != SCRIPTED]


def blank_unobservable(features, names=None):
    """A copy of features with the named ones set to None (missing, not false).

    names default to the "unobservable" list of features.json: the 8 features an rrweb-only recording cannot
    measure (the model's missing-data variant). The thresholds of the model stay as they are.
    """
    blank = dict(features)
    for name in names if names is not None else segment.load_params()["unobservable"]["features"]:
        blank[name] = None
    return blank


class SessionIndex:
    """Time-sorted lookups into a whole session's input from the visitor's own devices (visitor_input()), built once and
    shared by all of its segments."""

    def __init__(self, events, params):
        events = visitor_input(sorted(events, key=lambda e: e["t"]))
        self.events, self.params = events, params
        self.order = {id(e): i for i, e in enumerate(events)}  # dispatch order: a moment's events as they came
        self.move_keys = [(e["t"], self.order[id(e)]) for e in events if e.get("ty") == "mousemove"
                          and e.get("cx") is not None]  # the moves with a place, in dispatch order
        presses = [e for e in events if e.get("ty") == "pointerdown"]
        self.press_times, self.press_types = [e["t"] for e in presses], [e.get("pt") for e in presses]
        self.mouse_clicks = [e for e in events if e.get("ty") == "click" and self.mouse_click(e)]
        # the mouse clicks that repeat the one before them in place show no approach or aim of their own
        self.in_place = repeats_in_place([c for c in self.mouse_clicks if c.get("cx") is not None],
                                         [e for e in events if e.get("ty") == "mousemove" and e.get("cx") is not None],
                                         params["double_click_box_px"], self.order)
        # a clock that measures key rhythm (cadence.py's guard): two events of a page under fine_clock_ms apart
        self.fine_clock = cadence.fine_clock(events, FINE_CLOCK_MS)
        # a finger or a pen gave input somewhere in the session (agent-detector's touchInput)
        self.touch_input = any(e.get("ty") in TOUCH_EVENTS or e.get("pt") in TOUCH_OR_PEN for e in events)
        self.pointer = pointer_features.PointerIndex(events, params)
        self.down_times = _times(events, {"mousedown"})
        self.keydown_times = _times(events, {"keydown"})
        self.wheel_or_key_times = _times(events, {"wheel", "keydown"})
        # Each wheel or key event "covers" scrolls until this time; computed like the lab (t + window) so the
        # comparison at the edge of the window comes out the same.
        self.wheel_or_key_ends = [t + params["wheel_after_ms"] for t in self.wheel_or_key_times]
        # What else scrolls a page without a wheel (agent-detector's scroll drivers, MIT): a finger on the screen or a
        # button held on the scrollbar, and the fling or the last drag step right after its release (cake.js records
        # no touchmove, so a touch is read from its touchstart to its touchend).
        self.held_starts, self.held_ends = _held_presses(events)
        self.release_times = _times(events, RELEASES)
        self.release_ends = [t + params["wheel_after_ms"] for t in self.release_times]
        self.smooth_scrolls = self._smooth(_times(events, {"scroll"}))
        self.hover_times = {}  # target selector -> times of mouseovers on it
        for e in events:
            if e.get("ty") == "mouseover":
                self.hover_times.setdefault(e.get("s"), []).append(e["t"])

    def moves_before(self, click, window_ms):
        """Mousemoves with a place dispatched before the click and at most window_ms before it (a move stamped the
        click's millisecond counts when it came first: a coarse clock stamps a hand's last moves and its click
        alike)."""
        end, start = (click["t"], self.order.get(id(click), -1)), (click["t"] - window_ms, -1)
        return bisect.bisect_left(self.move_keys, end) - bisect.bisect_left(self.move_keys, start)

    def hovered(self, selector, start, end):
        """Whether the element `selector` had a mouseover with start <= t <= end."""
        times = self.hover_times.get(selector, [])
        return bisect.bisect_right(times, end) > bisect.bisect_left(times, start)

    def last_down(self, start, end):
        """Time of the last mousedown with start <= t <= end, or None."""
        i = bisect.bisect_right(self.down_times, end)
        return self.down_times[i - 1] if i and self.down_times[i - 1] >= start else None

    def mouse_click(self, click):
        """mouse_click() with the pointer type of the last pointerdown at most down_ms before the click."""
        i = bisect.bisect_right(self.press_times, click["t"])
        recent = i and click["t"] - self.press_times[i - 1] <= self.params["down_ms"]
        return mouse_click(click, self.press_types[i - 1] if recent else None)

    def wheel_or_key_before(self, t):
        """Whether a wheel or keydown event came at most wheel_after_ms before t (or at t)."""
        first_covering = bisect.bisect_left(self.wheel_or_key_ends, t)
        return first_covering < bisect.bisect_right(self.wheel_or_key_times, t)

    def scroll_input_before(self, t):
        """Whether something other than a script moved the page at t: a wheel or a key just before, a finger or a
        button held down, a release just before (all "just before" is wheel_after_ms), or its smooth scroll after."""
        return self._input_behind(t) or t in self.smooth_scrolls

    def _input_behind(self, t):
        if self.wheel_or_key_before(t):
            return True
        i = bisect.bisect_right(self.held_starts, t)
        if i and t <= self.held_ends[i - 1]:
            return True
        first_covering = bisect.bisect_left(self.release_ends, t)
        return first_covering < bisect.bisect_right(self.release_times, t)

    def _smooth(self, times):
        """The scrolls a page made by itself after the input behind one (a link to a place on it, a key or a fling
        scrolls it smoothly, a scroll a frame): each at most smooth_scroll_gap_ms after the scroll before it, and at
        most smooth_scroll_ms after the last scroll that had input behind it (_input_behind). Their times."""
        found, origin, prev = set(), None, None
        for t in times:
            if self._input_behind(t):
                origin = t
            elif (origin is not None and t - prev <= self.params["smooth_scroll_gap_ms"]
                  and t - origin <= self.params["smooth_scroll_ms"]):
                found.add(t)
            else:
                origin = None
            prev = t
        return found

    def keydown_before(self, t):
        """Whether a keydown came at most keydown_before_ms before t (or at t)."""
        i = bisect.bisect_right(self.keydown_times, t)
        return bool(i) and t - self.keydown_times[i - 1] <= self.params["keydown_before_ms"]


def _features(ev, index, prev_end, p):
    own = visitor_input(ev)
    values = {}
    values.update(_path_features(ev, p))
    values.update(_click_features(own, index, p))
    values.update(pointer_features.measure(own, index.pointer, p))
    values.update(_scroll_and_key_features(own, index, p))
    values.update(_page_state_features(ev, own, p))
    values["pause_before_ms"] = (ev[0]["t"] - prev_end) if (prev_end is not None and ev) else None
    return {name: values[name] for name in FEATURES}


def _path_features(ev, p):
    moves = [e for e in ev if e["ty"] == "mousemove" and e.get("tr") and e.get("cx") is not None]  # with a place
    seconds = max(p["min_duration_s"], (ev[-1]["t"] - ev[0]["t"]) / MS_PER_S) if ev else p["min_duration_s"]
    values = {"n_move": len(moves), "move_rate": len(moves) / seconds,
              "straightness": None, "speed_cv": None, "jerk_any": None}
    if len(moves) < p["min_path_moves"]:
        return values
    steps = list(zip(moves, moves[1:]))
    path = sum(_distance(a, b) for a, b in steps)
    values["straightness"] = _distance(moves[0], moves[-1]) / path if path > 0 else None
    speeds = [speed for a, b in steps if b["t"] - a["t"] > 0  # a speed no float holds is not measured
              for speed in [_distance(a, b) / (b["t"] - a["t"])] if math.isfinite(speed)]
    if len(speeds) >= p["cv_min_speeds"] and statistics.mean(speeds) > 0:
        values["speed_cv"] = statistics.pstdev(speeds) / statistics.mean(speeds)
    jumps = (abs(b - a) > p["jerk_speed_step"] for a, b in zip(speeds, speeds[1:]))
    values["jerk_any"] = 1 if len(speeds) >= p["jerk_min_speeds"] and any(jumps) else 0
    return values


def _click_features(ev, index, p):
    moves_before, centre_norm, centre_px, hovered, held = [], [], [], [], []
    for c in (e for e in ev if e["ty"] == "click"):
        if index.mouse_click(c) and id(c) not in index.in_place:  # the pointer on the spot already: no approach
            moves_before.append(index.moves_before(c, p["before_click_ms"]))
        offset = _offset_from_centre(c)
        if offset is not None:
            centre_px.append(offset[0])
            centre_norm.append(offset[1])
        hovered.append(1 if index.hovered(c.get("s"), c["t"] - p["hover_ms"], c["t"]) else 0)
        down = index.last_down(c["t"] - p["down_ms"], c["t"])
        if down is not None:
            held.append(c["t"] - down)
    return {"moves_before_click": _mean(moves_before), "click_center_norm": _mean(centre_norm),
            "click_center_px": _mean(centre_px), "hover_before_click": _mean(hovered), "down_up_ms": _mean(held),
            "click_lt1px": _share(centre_px, lambda px: px < p["click_lt_px"])}


def _offset_from_centre(click):
    """(pixels, share of the way to a corner) from the centre of the clicked element's box [left, top, width, height]:
    the share measures each axis in its own half side (0 at the centre, 1 at a corner; the lab's measure, which its
    thresholds were fitted on), which is the share of the half-diagonal only on a square box.

    Only for mouse clicks (detail > 0; a click made with the keyboard has detail 0) on a box that has a size.
    """
    box = click.get("r")
    if not box or click.get("cx") is None or (click.get("d") or 0) <= 0:
        return None
    left, top, width, height = box
    half_width, half_height = _half(width), _half(height)
    if half_width <= 0 or half_height <= 0:  # no size, or one too small to halve (5e-324)
        return None
    dx, dy = click["cx"] - (left + half_width), click["cy"] - (top + half_height)
    return math.hypot(dx, dy), math.hypot(dx / half_width, dy / half_height) / CORNER


def _half(length):
    return length / 2  # protocol: geometry, half of a side


def _scroll_and_key_features(ev, index, p):
    wheels = [e for e in ev if e["ty"] == "wheel"]
    scrolls = [e for e in ev if e["ty"] == "scroll"]
    keydowns = [e for e in ev if e["ty"] == "keydown" and not e.get("rp")]  # a held key's repeats are no presses
    typed = [e for e in ev if e["ty"] == "input" and _typed(e, p)]
    gaps = [b["t"] - a["t"] for a, b in zip(keydowns, keydowns[1:])]
    key_iv_cv = key_burst = None
    if not index.fine_clock:  # a clock that stamps many keys alike measures no rhythm (cadence.py's fine_clock)
        gaps = []
    if len(keydowns) >= p["metronome_min_keys"] and gaps and statistics.mean(gaps) > 0:
        key_iv_cv = statistics.pstdev(gaps) / statistics.mean(gaps)
    if len(keydowns) >= p["burst_min_keys"] and gaps:
        key_burst = _share(gaps, lambda gap: gap < p["key_burst_ms"])
    return {"wheel_n": len(wheels) if (wheels or scrolls) else None,
            "scroll_no_wheel": _share(scrolls, lambda s: not index.scroll_input_before(s["t"])),
            "keys_n": len(keydowns) if (keydowns or typed) else None,
            "input_no_keydown": None if index.touch_input
            else _share(typed, lambda e: not index.keydown_before(e["t"])),
            "key_iv_cv": key_iv_cv, "key_burst": key_burst}


def _page_state_features(ev, own, p):
    """untrusted from all of the segment's events (ev), no_focus from the visitor's own (own: visitor_input(ev))."""
    acted = [e for e in own if e["ty"] in p["no_focus_events"] and (e["ty"] != "input" or _typed(e, p))]
    device = p["untrusted_events"]
    return {"untrusted": sum(1 for e in ev if e.get("tr") == SCRIPTED and e["ty"] in device),
            "no_focus": _share(acted, lambda e: e.get("hf") == 0),
            "hidden": _share(ev, lambda e: e.get("vs") == 0)}


def _typed(e, p):
    """Typed text: an input of typed_input_types that is not an input method's composition."""
    return e.get("it") in p["typed_input_types"] and not e.get("ic")


def _held_presses(events):
    """(starts, ends): when a button or a finger went down and came up again, in time order; a press that never comes
    up lasts to the end (inf). A mouse press brings a pointerdown and a mousedown, a touch a pointerdown and a
    touchstart: the first opens the press, the first release closes it, unless a finger is still on the screen (each
    touchstart puts one down; a touchend lifts the fingers whose touch pointerups came before it, one at the least,
    two fingers lifted together being one touchend): then the last finger's touchend does."""
    starts, ends, start, fingers, lifted = [], [], None, 0, 0
    for e in events:
        if e.get("ty") == "pointerup" and e.get("pt") == FINGER:
            lifted += 1
        if e.get("ty") in ("touchstart", "touchend"):
            fingers = fingers + 1 if e["ty"] == "touchstart" else max(0, fingers - max(1, lifted))
            lifted = 0 if e["ty"] == "touchend" else lifted
        if e.get("ty") in PRESSES and start is None:
            start = e["t"]
        elif e.get("ty") in RELEASES and start is not None and not fingers:
            starts.append(start)
            ends.append(e["t"])
            start = None
    if start is not None:
        starts.append(start)
        ends.append(math.inf)
    return starts, ends


def _times(events, types):
    return [e["t"] for e in events if e.get("ty") in types]


def _distance(a, b):
    return math.hypot(a["cx"] - b["cx"], a["cy"] - b["cy"])


def _mean(values):
    return statistics.mean(values) if values else None


def _share(items, test):
    """Share of items passing test, or None when there are none."""
    return sum(1 for x in items if test(x)) / len(items) if items else None
