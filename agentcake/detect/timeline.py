"""Who did each action of a session, the human and agent shares by action, and the hand-offs.

Part of the behaviour layer. Input: a session's events in the raw-event format (segment.py; rrweb_events.py
rebuilds it from rrweb recordings), each a dict with "t" (ms) and "ty"; mousemoves carry "cx", "cy". Output of
build(events): {"actions", "evidence", "runs", "shares", "handoffs", "marks", "checks"}:
- actions: [{"kind": "click" | "input", "t", "first", "start", "features", "p", "who"}], in time order. t is when
  the action happened (for typing, its last input); first is its own first event (the click, the first input);
  start is where the activity leading up to it began: the input events since the previous action, back to the last
  pause longer than approach_pause_ms (first when there is none). p is the smoothed chance that an agent did it;
  who is "agent", "human" or "unsure" by the labels' band.
- runs: consecutive actions with the same who, [{"who", "start", "end", "n", "acts", "p"}]: start is when the run's
  actor began, end its last action's t, n its steps, acts those that are clicks or inputs (not the evidence below),
  p their mean p. A human (or unsure) run begins where its first step's activity began; one that a bound's step
  (below) begins, no later than its first other step's (the timeline orders a step by its last moment, so a later
  step's activity can begin first), where it began while the bound counted: a bound's step that joins it at its
  front never makes it shorter. An agent run begins with its first action's own first event: the judge calls an
  action an agent's when nothing led up to it (no approach, a jump to the target), so the activity before it belongs
  to whoever acted before.
- evidence: the scored stretches that are not actions (see build()), with their p and who.
- shares: {"human", "agent", "unsure"}, each a share of the actions (all "unsure" when there is none).
- handoffs: [{"t", "from", "to", "after"}]: where a decided run follows a run of the other actor (unsure runs, and
  runs with no action of their own, in between are skipped). t is where the new actor first acted, its first
  action: a click, a key or typed input, or a wheel (visitor_actions.py, data/actions.json; moving the pointer is
  none), after the end of the previous actor's run ("after"). The steps between the two runs that the smoothing
  could not decide go to the side their own scores make likeliest, so t is not pushed to the first step the smoothing
  decided (handoff.py).
- marks: the turn spans build() was given (see below), [{"marker", "from", "to", ...}], with "held_to" where the
  indicator decided only up to then (its tail, below).
- checks: the stretches of the behaviour model's session-level checks build() was given, [{"check", "from", "to"}].
- bounds: the stretches build() was given as bounds (below), in the same form.

An agent product's indicator (markers.turn_spans: cake.js's watch, or the recorder's check) says when its agent was
working. build(..., turns=spans) gives every step inside a span to the agent whatever its score (who "agent", p 1,
"marker": the span's mark): the product said so at that moment, which no reading of the input can. The steps outside
are judged by the model as before, but smoothed apart in the stretches between the spans, so that the agent's lit
actions do not pull the actions next to them its way: once an indicator goes off, what follows is judged on its own
evidence (an indicator's absence is no evidence of a human: other agents draw none). Whatever the page saw while the
indicator was lit is the agent's, so an agent run that begins inside a span begins at the first input after the
indicator lit (the agent may scroll or move for a while before its first click), and a span in which the page saw
input but no action becomes one step of the agent's ("turn", at that first input; evidence, not an action, so the
shares do not count it). The exception is an indicator's tail: it stays lit after the agent's last action while the
agent checks its work and writes its answer, so a lit indicator says the agent holds the tab, not that it made each
input. When a span ended with its mark going away while the page view went on (went_off) and the visitor acted after
it before any indicator lit again, its last indicator_tail ms (behavior_model.json, per product: the shortest gap
measured between the agent's last action and its indicator going off) are not given to the agent: the steps there are
judged on their own evidence, smoothed with the steps that follow, as outside any span (_held), so a human who took
over before the indicator went off is found by what they did. Hand-offs stay where the runs change sides, at the new
side's first action, which is what threshold A5 measures against; the indicator's own moment is seconds away from it
(it lights while the agent takes its first screenshot and thinks, and goes off when the agent's turn is over, seconds
after its last action), so a hand-off next to a span carries that moment beside it: "marker": {"id", "t"}, when the
indicator lit (to the agent) or went off (from the agent).

The behaviour model's session-level checks (model.py: the typing rhythm, the pointer's move rate, teleport clicks) read
the session as a whole, so no action's own score shows them; each says which stretch its evidence covers, and build(...,
checks=spans) gives the steps inside that stretch to the agent the same way ("check": the check's name instead of a
marker). They are not an indicator: they make no marks, no "turn" step and no lit or off moment. A check that no longer
counts where it did (model.py: a stretch the checks gave before a teleport needed a seen jump and a fast arrival a
press's own part, owner list O1 and O2) is handed over as a bound, build(..., bounds=spans): the smoothing is still cut
at its edges, and its steps are judged on their own evidence, smoothed among themselves, never given to the agent (a
step inside a span or a counted check too stays the agent's, see _by_turn()). So every step outside it is smoothed with
the same neighbours as when it counted, and the check going away only takes the agent's steps away: without the edges,
the steps on both sides would be smoothed as one group across it, and the agent's steps on one side could pull a
person's on the other its way (an earlier human run smoothed away made a session go from Human to Agent).

The method is cake 0.3.4's per-action judge (its cake.py: rr_actions, p_agent, hmm_smooth; kept as
tests/judge_0_3_4.py, which tests/test_timeline.py checks this module against), which our study of PostHog replays found the
most accurate on real mixed replays. It is read from the raw-event format
instead of rrweb, with the same arithmetic: on the same input it gives 0.3.4's numbers, quirks included (an input
merged into the previous one moves that action's time, not the start of the next pause). Two changes, both to stop
a missing signal from deciding (the missing-data variant): an action with no pointer position before it
gets no pointer evidence (no_pointer_no_evidence; false gives 0.3.4's scores), and scrolls and pointer movement,
which 0.3.4 never scored, enter the smoothing as evidence when they carry some (build()'s evidence), so a stretch
with no click or typing can still show who was there. Added here as well: each action's first event and approach
start, the runs' start and mean p, and the hand-offs. smooth() and label() are shared with the session verdict
(model.py). Parameters: agentcake/data/behavior_model.json ("timeline"; "min_actions" for model.py). A click no
mouse made gets no pointer evidence either (after bot-signal's isPointerClick, MIT,
github.com/okasi/bot-signal 25a4e7b0159f; no code copied).
"""
import bisect
import math

from agentcake import datafiles
from agentcake.detect import features as behaviour_features, segment, visitor_actions
from agentcake.detect.handoff import handoffs  # noqa: F401 (part of this module's interface)
from agentcake.units import MS_PER_S

PARAMS_FILE = "data/behavior_model.json"
WHO = ("human", "agent", "unsure")
CLICK = "click"
ACTION_KINDS = (CLICK, "input")
NO_POINTER_FEATURES = ("no_move_act", "straight")  # what an empty pointer window would otherwise count as evidence
TURN = "turn"  # a step of the agent's: input while its indicator was lit, with no action (see build())


def load_params():
    """All parameters of the behaviour model (agentcake/data/behavior_model.json), read once. Shared: copy before
    changing."""
    return datafiles.load(PARAMS_FILE)


def build(events, params=None, session_start=None, evidence=(), turns=(), checks=(), bounds=()):
    """The timeline of one session (see the module docstring).

    params: the whole behavior_model.json (default: the packaged one). session_start: when the session began
    (ms, like the events' t), from which the first action's pause is counted; default: its first event.
    evidence: scored stretches that are not actions (model.py: scrolls and pointer movement that carry evidence),
    each {"kind", "t", "first", "start", "score"}. They are smoothed in time order with the actions and shape the
    runs and hand-offs, but the shares count actions only. turns: the spans in which an agent product's indicator
    said its agent was working (markers.turn_spans), each {"marker", "from", "to"} in ms and "went_off" when its mark
    went away in sight (see the module docstring: the indicator's tail). checks: the stretches the
    behaviour model's session-level checks cover, each {"check", "from", "to"} in ms (see the module docstring).
    bounds: the stretches of checks that no longer count there, in the same form: edges of the smoothing only.
    """
    p = (params or load_params())["timeline"]
    acts = actions(events, params, session_start)
    for action in acts:
        action["score"] = p_agent(action["features"], params)
    spans = sorted(turns, key=lambda span: span["from"])
    checked = sorted((dict(check) for check in checks), key=lambda span: span["from"])
    bounded = sorted((dict(bound) for bound in bounds), key=lambda span: span["from"])
    inputs = sorted(e["t"] for e in events if e.get("ty") in segment.INPUT_TYPES) if spans else []
    acted = visitor_actions.times(events)
    held, marks = _held(spans, acted, p["indicator_tail"]["ms"])
    steps = acts + [dict(stretch) for stretch in evidence]
    steps = sorted(steps + _quiet_turns(held, steps, inputs), key=lambda step: step["t"])
    for span, group in _by_turn(steps, sorted(held + checked, key=lambda span: span["from"]), bounded):
        if span is not None:
            for step in group:
                step.update(p=1.0, who="agent", **{key: span[key] for key in ("marker", "check") if key in span})
            continue
        for step, probability in zip(group, smooth([step["score"] for step in group], p["hmm"])):
            step["p"] = probability
            step["who"] = label(probability, p["labels"])
    began = {}
    runs_ = runs(steps, spans, began, bounded)
    _start_lit_runs(runs_, inputs, began)
    return {"actions": [s for s in steps if s["kind"] in ACTION_KINDS],
            "evidence": [s for s in steps if s["kind"] not in ACTION_KINDS], "runs": runs_,
            "shares": shares([a["who"] for a in acts]), "handoffs": handoffs(runs_, steps, acted, p["logit_limit"]),
            "marks": marks, "checks": checked, "bounds": bounded}


def _by_turn(steps, spans, bounds=()):
    """The steps in time order, cut into groups at every span's and bound's start and end: (span, its steps) for the
    steps inside a span, (None, steps) for those inside a bound and no span, and for each stretch between them. A step
    in overlapping stretches goes with the last to start, as while every bound counted; where that is a bound and a span
    holds it too, to the agent with that span's check but no marker: its run notes no indicator it did not then."""
    groups, current, key = [], [], None
    edges = sorted([(True, span) for span in spans] + [(False, bound) for bound in bounds],
                   key=lambda edge: edge[1]["from"])  # (gives its steps to the agent, the stretch)
    starts = [stretch["from"] for _, stretch in edges]
    for step in steps:
        index = bisect.bisect_right(starts, step["t"]) - 1
        holding = [i for i in range(index, -1, -1) if edges[i][1]["from"] <= step["t"] <= edges[i][1]["to"]]
        last = holding[0] if holding else None
        giving = next((i for i in holding if edges[i][0]), None) if last is not None and not edges[last][0] else None
        span = edges[last][1] if last is not None and edges[last][0] else None  # the span its steps go to, or None
        if giving is not None:  # a bound's step a span holds too: the agent's, with that span's check, never its marker
            span = {name: value for name, value in edges[giving][1].items() if name == "check"}
        step_key = ("between", index, None) if last is None else ("in" if giving is None else "held", last, span)
        if step_key != key and current:
            groups.append((key, current))
            current = []
        key = step_key
        current.append(step)
    if current:
        groups.append((key, current))
    return [(span, group) for (_, _, span), group in groups]


def _held(spans, action_times, tail_ms):
    """(the stretches the spans give to the agent, the spans with "held_to" where that ends early). A span gives all
    of itself, except the tail_ms of its product (indicator_tail "ms") before its end when it ended with its mark going
    away (went_off) and the visitor acted after it before any span lit again: the agent's last action comes that long
    before its indicator goes off at the least, so the steps there are judged on their own evidence. Leaving the page
    also takes the marks away, but the next page's light again before the agent acts there. A span left with nothing
    gives nothing. action_times: the session's actions (visitor_actions.times), in order."""
    held, marks, starts = [], [], [span["from"] for span in spans]
    for span in spans:
        tail, end = tail_ms.get(span.get("product")), span["to"]
        if tail is not None and span.get("went_off"):
            after = bisect.bisect_right(action_times, span["to"])
            relit = next((start for start in starts if start > span["to"]), None)
            if after < len(action_times) and (relit is None or action_times[after] < relit):
                end = span["to"] - tail
                span = dict(span, held_to=max(end, span["from"]))  # the cutoff it says: never before it lit
        marks.append(span)
        if end >= span["from"]:
            held.append(dict(span, to=end))
    return held, marks


def _quiet_turns(spans, steps, times):
    """A "turn" step at the first input inside each span that holds input but no step: the agent acted there (a move,
    a scroll) without a click or typing, which only the indicator shows. times: the input events' times, in order."""
    out = []
    for span in spans:
        if any(span["from"] <= step["t"] <= span["to"] for step in steps):
            continue
        first = bisect.bisect_left(times, span["from"])
        if first < len(times) and times[first] <= span["to"]:
            t = times[first]
            out.append({"kind": TURN, "t": t, "first": t, "start": t, "score": 1.0})
    return out


def _start_lit_runs(runs_, times, began):
    """An agent run that begins inside a turn span begins at the first input the page saw after the span began (it
    lit, or the page was shown again with it on), when that came before the run's first step: the agent's scrolls and
    moves are its own too. times: the input events' times, in order; began: runs()'s."""
    for run in runs_:
        start = began.get(id(run))
        if run["who"] != "agent" or start is None:
            continue
        first = bisect.bisect_left(times, start)
        if first < len(times) and times[first] < run["start"]:
            run["start"] = times[first]


def actions(events, params=None, session_start=None):
    """0.3.4's actions: each click, and each input burst (inputs less than input_merge_ms apart), with features.

    Returns [{"kind", "t", "start", "features"}]; features as in 0.3.4's rr_actions (see behavior_model.json), plus
    by_mouse: 0.0 for a click the keyboard, a finger or a pen made (clicks.mouse_click()), else 1.0, and in_place:
    1.0 for a mouse click that repeats the one before it in place (clicks.repeats_in_place()), else 0.0; p_agent()
    reads the pointer approach of neither. Only the visitor's own input counts (features.visitor_input()): the moves
    a page's scripts dispatch approach nothing.
    """
    p = (params or load_params())["timeline"]
    events = sorted(events, key=lambda e: e["t"])
    if session_start is None:
        session_start = events[0]["t"] if events else 0
    index = behaviour_features.SessionIndex(events, segment.load_params()["features"])
    by_mouse, in_place = {id(e) for e in index.mouse_clicks}, index.in_place
    moves = _Moves()
    acts, leading_up, t_prev = [], [], session_start
    for e in behaviour_features.visitor_input(events):
        kind = e.get("ty")
        if kind == "mousemove":
            moves.add(e)
        if kind == "input" and acts and acts[-1]["kind"] == "input" and e["t"] - acts[-1]["t"] < p["input_merge_ms"]:
            acts[-1]["t"] = e["t"]
            leading_up = []
        elif kind in ACTION_KINDS:
            made_by_mouse = kind != CLICK or id(e) in by_mouse
            acts.append({"kind": kind, "t": e["t"], "first": e["t"], "start": _activity_start(e["t"], leading_up, p),
                         "features": dict(_features(e["t"], t_prev, moves, p), by_mouse=float(made_by_mouse),
                                          in_place=float(id(e) in in_place))})
            t_prev, leading_up = e["t"], []
        elif kind in segment.INPUT_TYPES and not (kind in segment.MOVE_TYPES and e.get("cx") is None):
            leading_up.append(e["t"])  # a move without a place is no move (segment.actions)
    return acts


def p_agent(features, params=None):
    """0.3.4's logistic score of one action: the chance an agent did it, before smoothing.

    With no_pointer_no_evidence, an action with no pointer position in its window gets nothing from the two pointer
    features that would read the empty window as a jump (no_move_act) and as a straight path (straight): the
    pointer may not have moved at all, or a key made the click. An agent leaves one position, where it jumped to.
    The same goes for a click no mouse made (by_mouse 0): the browser's one move at a tapped spot
    is no jump; and for a click that repeats the one before it in place (in_place 1): the pointer rested on the spot,
    so its window holds at most the previous click's approach and the hand's jitter.
    """
    p = (params or load_params())["timeline"]
    no_pointer = (features["moves_before_act"] == 0 or not features.get("by_mouse", 1.0)
                  or features.get("in_place", 0.0))
    if p["no_pointer_no_evidence"] and no_pointer:
        features = {**features, **dict.fromkeys(NO_POINTER_FEATURES, 0.0)}
    z = p["bias"] + sum(weight * features[name] for name, weight in p["weights"].items())
    limit = p["logit_limit"]
    return 1 / (1 + math.exp(-max(-limit, min(limit, z))))


def smooth(scores, hmm):
    """Two-state hidden Markov smoothing of per-segment agent scores: the posterior chance of "agent" for each.

    hmm: {"switch", "prior", "temper", "clamp"}. Forward-backward with tempered emissions, normalised at every step
    (the lab's labcore.forward_backward; with clamp 0 and prior 0.5 it is 0.3.4's hmm_smooth).
    """
    n = len(scores)
    if not n:
        return []
    low, high = hmm["clamp"], 1 - hmm["clamp"]
    emit = [(max(low, min(high, s)) ** hmm["temper"], (1 - max(low, min(high, s))) ** hmm["temper"])
            for s in scores]  # (agent, human)
    stay, switch = 1 - hmm["switch"], hmm["switch"]
    forward = [_normalised((hmm["prior"] * emit[0][0], (1 - hmm["prior"]) * emit[0][1]))]
    for t in range(1, n):
        agent, human = forward[-1]
        forward.append(_normalised(((agent * stay + human * switch) * emit[t][0],
                                    (agent * switch + human * stay) * emit[t][1])))
    backward = [(1.0, 1.0)] * n
    for t in reversed(range(n - 1)):
        (e_agent, e_human), (b_agent, b_human) = emit[t + 1], backward[t + 1]
        backward[t] = _normalised((stay * e_agent * b_agent + switch * e_human * b_human,
                                   switch * e_agent * b_agent + stay * e_human * b_human))
    posteriors = []
    for (f_agent, f_human), (b_agent, b_human) in zip(forward, backward):
        both = f_agent * b_agent + f_human * b_human
        posteriors.append(f_agent * b_agent / both if both else 0.0)
    return posteriors


def label(probability, labels):
    """"agent" at or above labels["agent_min"], "human" at or below labels["human_max"], else "unsure"."""
    if probability >= labels["agent_min"]:
        return "agent"
    return "human" if probability <= labels["human_max"] else "unsure"


def runs(acts, spans=(), began=None, bounds=()):
    """Consecutive actions with the same who, as runs (see the module docstring; bounds: build()'s). A run that begins
    or ends with a step inside a turn span (spans: build()'s turns) notes when that span lit ("lit": only a span
    whose mark appeared in sight, came_on; another one began where its page was shown again) or went off ("off": only
    a span whose mark went away in sight, went_off; another one ended where its page was hidden or left). began, when
    given: {id(run): when the span its first step is in began}, whether it lit then or not (_start_lit_runs())."""
    out = []
    for action in acts:
        acted = int(action["kind"] in ACTION_KINDS)
        held = (any(bound["from"] <= action["t"] <= bound["to"] for bound in bounds), action["start"])
        if out and out[-1]["who"] == action["who"]:
            run = out[-1]
            run["end"], run["n"], run["_p"], run["_last"] = action["t"], run["n"] + 1, run["_p"] + [action["p"]], action
            run["acts"] += acted
            run["_held"].append(held)
        else:
            start = action["first"] if action["who"] == "agent" else action["start"]
            out.append({"who": action["who"], "start": start, "end": action["t"], "n": 1, "acts": acted,
                        "_p": [action["p"]], "_first": action, "_last": action, "_held": [held]})
    for run in out:
        values, held = run.pop("_p"), run.pop("_held")
        other = next((start for bound, start in held if not bound), None)  # its first step outside every bound's
        if held[0][0] and other is not None and run["who"] != "agent":  # a bound's step begins a person's run
            run["start"] = min(run["start"], other)
        run["p"] = sum(values) / len(values)
        for edge, moment, key in (("_first", "from", "lit"), ("_last", "to", "off")):
            step = run.pop(edge)
            span = next((s for s in spans if s["marker"] == step.get("marker") and s["from"] <= step["t"] <= s["to"]),
                        None) if "marker" in step else None
            if span is not None and key == "lit" and began is not None:
                began[id(run)] = span["from"]
            if span is not None and span.get("came_on" if key == "lit" else "went_off", key == "lit"):
                run[key] = {"id": span["marker"], "t": span[moment]}
    return out


def shares(labels):
    """Share of the actions per who; no action at all is all unsure."""
    if not labels:
        return {"human": 0.0, "agent": 0.0, "unsure": 1.0}
    return {who: labels.count(who) / len(labels) for who in WHO}


class _Moves:
    """The mousemoves seen so far, in time order, for windows that end at the current event."""

    def __init__(self):
        self.times, self.points = [], []

    def add(self, e):
        if e.get("cx") is None or e.get("cy") is None:  # a move without a place (visit_batches.raw_record) is none
            return
        self.times.append(e["t"])
        self.points.append((e["cx"], e["cy"]))

    def since(self, t_from):
        """Index of the first move at or after t_from."""
        return bisect.bisect_left(self.times, t_from)


def _features(t, t_prev, moves, p):
    """0.3.4's rr_actions' five features of an action at t, the previous one at t_prev (moves up to t seen)."""
    caps = p["caps"]
    window = moves.points[moves.since(t - p["window_ms"]):]
    path = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(window, window[1:]))
    chord = math.hypot(window[-1][0] - window[0][0], window[-1][1] - window[0][1]) if len(window) > 1 else 0
    span = max(p["min_span_s"], (t - t_prev) / MS_PER_S)
    moved = len(moves.times) - moves.since(t_prev)
    return {"moves_per_s": min(moved / span, caps["moves_per_s"]),
            "moves_before_act": min(len(window), caps["moves_before_act"]),
            "straight": chord / path if path > 0 and len(window) >= p["min_straight_moves"] else 1.0,
            "pause_s": min((t - t_prev) / MS_PER_S, caps["pause_s"]),
            "no_move_act": 1.0 if len(window) <= 1 else 0.0}


def _activity_start(first, earlier, p):
    """The first of the input events before an action (since the previous one) that lead up to it without a pause
    longer than approach_pause_ms; first when none does."""
    start = first
    for t_event in reversed(earlier):
        if start - t_event > p["approach_pause_ms"]:
            break
        start = t_event
    return start


def _normalised(pair):
    total = pair[0] + pair[1]
    return (pair[0] / total, pair[1] / total) if total else pair
