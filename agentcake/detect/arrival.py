"""How the pointer arrives at what it presses: a hand slows down into its target, a path generator that traces its
curve at an even or rising pace arrives at full speed. The model's session-level check fast_arrivals (model.py)
reads it, with raw input and a mouse only.

    judge(events, params, own_part=True) -> {"movements", "fast", "share", "holds", "span"} or None
    end_shares(events, params) -> [(start_ms, press_ms, end_share)] for each aimed movement
    own_end_shares(events, params) -> [end share or None] of each one's own part after the press before it
    aimed_paths(events, params) -> (press_ms, [(t, x, y), ...]) for each aimed movement, one at a time
    place(record) -> (x, y) of a pointer record, or None when it names no place in numbers
    mouse_click_times(events) -> the times of the mouse's clicks, in order
    click_after(press_ms, presses, click_times) -> the time of the click a press made, else the press's
(approach_speed.py reads the last four too.)

An aimed movement is the pointer's path before a mouse button goes down: its moves back to the first pause of join_ms
or more, the last move at most press_within_ms before the press, at least min_samples moves and min_px from where it
starts to where it ends; a press with no new move since the last one adds nothing. A path can reach back across earlier
presses, so a movement arrives fast only when its own part after the press before it is an aimed movement that arrives
fast too: one fast approach followed by quick presses with tiny moves in between is one fast arrival, not several. The
movements counted and the stretch the check covers stay those of the whole paths, so this can only take fast arrivals
away (the owner's O2 (b), 0.6.5; judge(..., own_part=False) reads the whole paths alone, as before, for model.py's
loose_reading()). Its end share: the path is put on
a grid of grid_ms (the samples' positions interpolated, so a 15 ms sampler and a 25 ms one compare), and the mean
step over its last end_part of steps is divided by its largest step; a path of fewer than min_steps steps has none.
A hand that stops on a target slows down for its last part (the public human data sets' median movement ends at 7%
to 16% of its top speed); the movement arrives fast when its end share is at least fast_end_share. A session's
arrivals are evidence only with at least min_fast movements; the check holds when at least min_fast of them arrive
fast and they are at least fast_share_at_least of all (None, no evidence, with fewer movements: a short visit says
nothing).
One fast arrival says nothing (people make some), so the stretch the check covers is where the fast ones gather: the
run of consecutive movements that exceeds the check's own share the most (each fast one counts
1 - fast_share_at_least, each other one -fast_share_at_least, and the run is the one of largest sum, Kadane's scan),
from its first move to the click its last press made (the first click before the next press), so that click is in it.
A person's hand-off to a script gives the script's part; a script whose arrivals slow down now and then can leave
some of its own movements outside (measured: of the seven ghost-cursor sessions it names an agent, three are an Agent
and four a Human + agent).
Measured with agentcake eval and on the public human data sets: no person's session holds it, nor would at the next
looser value of either number (6 fast arrivals, or a share of 0.4).
"""
import bisect
import math

from agentcake.detect import clicks


def end_shares(events, params):
    """(first move, press, end share) of each aimed movement that has an end share, in time order."""
    return [(start, press, share) for start, press, share, _ in _arrivals(events, params)]


def own_end_shares(events, params):
    """For each movement end_shares() gives, in its order: the end share of its own part after the press before it, or
    None when that part is no aimed movement (fewer than min_samples moves, or less than min_px from start to end) or
    has no end share (fewer than min_steps steps on the grid, or no step that moved)."""
    return [own for _, _, _, own in _arrivals(events, params)]


def _arrivals(events, params):
    """(first move, press, end share, own end share) of each aimed movement that has an end share, in time order."""
    out = []
    for press, path, own in _paths(events, params):
        share = _aimed_share(path, params)
        if share is not None:
            out.append((_moments(path)[0][0], press, share, _aimed_share(own, params)))
    return out


def _aimed_share(path, params):
    """The end share of a path that is an aimed movement (min_samples moves, min_px from where it starts to where it
    ends, min_steps steps on the grid), else None."""
    if len(path) < params["min_samples"]:
        return None
    path = _moments(path)  # its distance as the grid reads it: where the pointer was at each moment
    if math.dist(path[0][1:], path[-1][1:]) < params["min_px"]:
        return None
    return _end_share(path, params)


def aimed_paths(events, params):
    """(press, path) of each aimed movement, in time order, one at a time (see the module docstring): the mouse moves
    dispatched before a press back to the first pause of join_ms or more, the last one at most press_within_ms before
    it; a press with no new move since the last one has none, and the moves are the press's own page view's (another
    page's places are another document's). A path is [(t, x, y), ...]; a move without a place has none."""
    for press, path, _ in _paths(events, params):
        yield press, path


def _paths(events, params):
    """(press, path, own) for each aimed_paths() path: own, its moves dispatched after the press before it."""
    events = sorted(events, key=lambda e: e["t"])  # a moment's events stay in the order they came
    placed = [(index, (e["t"], *at)) for index, e in enumerate(events)
              if e.get("ty") == "mousemove" and (at := place(e)) is not None]
    came, moves = [index for index, _ in placed], [move for _, move in placed]
    pages = [events[index].get("pg") for index in came]
    presses = [(e["t"], index) for index, e in enumerate(events) if e.get("ty") == "mousedown"]
    j, last_used, previous = 0, None, -1
    for press, pressed in presses:
        while j < len(moves) and came[j] < pressed:  # the moves dispatched before the press
            j += 1
        end, page = j - 1, events[pressed].get("pg")
        after, previous = previous, pressed  # the press before this one
        if end < 0 or end == last_used or press - moves[end][0] > params["press_within_ms"] or pages[end] != page:
            continue
        last_used = end
        start = end
        while start > 0 and moves[start][0] - moves[start - 1][0] < params["join_ms"] and pages[start - 1] == page:
            start -= 1
        yield press, moves[start:end + 1], [move for k, move in enumerate(moves[start:end + 1], start)
                                             if came[k] > after]


def place(record):
    """(x, y) of a pointer record that names its place with two numbers a float holds, else None (anything may post to
    collect)."""
    at = (record.get("cx"), record.get("cy"))
    return at if all(_coordinate(v) for v in at) else None


def _coordinate(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an integer too large for a float
        return False


def judge(events, params, own_part=True):
    """The session's arrivals (see the module docstring): how many aimed movements, how many arrive fast (the whole path
    and, with own_part, its own part after the press before it), their share, whether the check holds, and the stretch
    where the whole paths' fast arrivals gather [from, to]; None with fewer than min_fast."""
    found = _arrivals(events, params)
    if len(found) < params["min_fast"]:
        return None
    least = params["fast_end_share"]
    whole = [share >= least for _, _, share, _ in found]  # as the paths read back across earlier presses
    fast = [was and (not own_part or own is not None and own >= least) for was, (_, _, _, own) in zip(whole, found)]
    share = sum(fast) / len(found)
    first, last = _densest(whole, 1 - params["fast_share_at_least"], -params["fast_share_at_least"])
    presses = sorted(e["t"] for e in events if e.get("ty") == "mousedown")
    return {"movements": len(found), "fast": sum(fast), "share": share,
            "holds": sum(fast) >= params["min_fast"] and share >= params["fast_share_at_least"],
            "span": [found[first][0], click_after(found[last][1], presses, mouse_click_times(events))]}


def _densest(fast, fast_weight, slow_weight):
    """(first, last) index of the maximum-sum run of consecutive movements, a fast one weighing fast_weight and any
    other slow_weight (Kadane's scan, starting anew only after a part of negative sum: of runs with the same sum, the
    last to end and the longest, so a slower movement between fast ones is in it)."""
    best, best_at, total, start = None, (0, 0), 0.0, 0
    for i, is_fast in enumerate(fast):
        if total < 0:
            total, start = 0.0, i
        total += fast_weight if is_fast else slow_weight
        if best is None or total >= best:
            best, best_at = total, (start, i)
    return best_at


def mouse_click_times(events):
    """The times of the clicks a mouse made, in order (clicks.mouse_click(): not the keyboard's, a finger's or a
    pen's): what click_after() pairs a press with."""
    return sorted(e["t"] for e in events if e.get("ty") == "click" and clicks.mouse_click(e))


def click_after(press, presses, click_times):
    """The time of the click a press made: the first click from the press on, before the next press (the press's own
    time when it made none, as a drag does)."""
    after = bisect.bisect_right(presses, press)
    next_press = presses[after] if after < len(presses) else math.inf
    i = bisect.bisect_left(click_times, press)
    return click_times[i] if i < len(click_times) and click_times[i] < next_press else press


def _end_share(path, params):
    grid = _on_grid(path, params["grid_ms"])
    steps = [math.dist(a, b) for a, b in zip(grid, grid[1:])]
    if len(steps) < params["min_steps"] or max(steps) <= 0:
        return None
    last = steps[-max(1, int(len(steps) * params["end_part"])):]
    return sum(last) / len(last) / max(steps)


def _moments(path):
    """The path with one place a millisecond: of moves stamped one millisecond, the last dispatched is where the
    pointer was then."""
    return [move for k, move in enumerate(path) if k + 1 == len(path) or path[k + 1][0] != move[0]]


def _on_grid(path, grid_ms):
    """The path's positions every grid_ms from its first move to its last, linearly interpolated (_moments())."""
    path = _moments(path)
    if len(path) <= 1:  # one moment only: no grid (_end_share reads too few steps)
        return []
    out, i, n = [], 0, 0
    t0, t1 = path[0][0], path[-1][0]
    while t0 + n * grid_ms <= t1:
        t = t0 + n * grid_ms
        while i + 1 < len(path) - 1 and path[i + 1][0] < t:  # stop at the last pair of samples
            i += 1
        (ta, xa, ya), (tb, xb, yb) = path[i], path[i + 1]
        f = 0.0 if tb == ta else min(max((t - ta) / (tb - ta), 0.0), 1.0)
        out.append((xa + f * (xb - xa), ya + f * (yb - ya)))
        n += 1
    return out
