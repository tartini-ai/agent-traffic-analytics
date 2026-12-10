"""A session of more than one tab, as its page shows it (GET /api/session/<id>).

A session spans its browser's tabs (tabs.py). Each tab session is judged on its own, and the page shows each tab as
PostHog's replay shows each window of a recording. Beside what a session of one tab has (session.py), the answer has:
    tabs         each tab session in the order it opened, as session.seen() reads it on the session's clock: its id (its
                 replay's ?tab=), its tab number, when its recording starts and ends, its own verdict, agent and how
                 sure, its own summary and reasons, its own track (who acted when, its hand-offs) and its replay
    follow       which tab the replay shows at each moment while it follows the visitor: PostHog's segmenter
                 (segmenter.py) over each tab's activity (activity.times: the pages opened and the visitor's input) and
                 the first and last moment its replay holds
    verdict_tab  the tab the verdict rests on: of the tabs whose own verdict is the session's, the surest (one with
                 enough evidence before one on thin evidence, which counts for nothing beside it; then the highest
                 percent; the first of equals); the page's summary, layers and percent are its
    named_tab    the tab an address from before sessions spanned tabs named, when it is one of these: the page opens
                 with it picked
The rest is read over all its tabs, from one reading of who acted when (_turns()). Each action's actor is its tab's as
the session counts the tab (actions.told_by, as the session list's share reads it): in a session that is no Script
bot's, a Script bot's actions are no one's; beside an agent's tab a tab on limited evidence counts only by its human
runs long enough to count (actions.counting), when its verdict found one, and the rest of it is no one's. A turn is an
actor's actions, as All actions gives them (a run of pointer moves only is none, as its judge marks no hand-off to it);
a Human + agent tab begins with the actor its judge hands off from first and changes actor only where its judge marked a
hand-off (a verdict kept before: where its actions change actor), as its page of one tab tells it. The title tells the
turns in time order (session_title.title: who is in it is the verdict's, so a side that took no turn is "with … in the
browser"), each "then" in it a hand-off the timeline marks: a tab's own change of actor at its judge's moment, any other
where the next actor takes the turn; the shares and the actions are the same actions'. The timeline holds every tab's
runs; the pages, the actions and the server half are every tab's in time order, each with its tab's number (the server
half's network is the first tab's that has one); replay is the first tab's, with the session's clock (epoch_ms).

    detail(con, summary, parts, named) -> SessionDetail   summary: the session's row (rows.py); parts: tabs.parts()
"""
import bisect
import json
from collections import namedtuple

from agentcake import activity, streams
from agentcake.api import actions, answers, replay, segmenter, server_half, session_title, tabs, visits
from agentcake.api import session as one_tab
from agentcake.api.segmenter import Event
from agentcake.session_replay import STREAM

RAW = "raw"  # the stream cake.js's raw input records are kept in (upload.RECORD_FIELDS)
HUMAN_AGENT, UNSURE, HUMAN, AGENT = "human_agent", "unsure", "human", "agent"
TAB_REPLAY = ("start_ms", "start_url", "chunks", "missing")  # a tab's own part of a replay's info (web: TabReplay)
# One turn of the session (_turns()): from t, who acted (human or agent), its agent ((name, identity): _agent_of(); None
# for a human's), the index of the tab it began in, its hand-off on the timeline ({"at_ms", "to"}; None for the first)
# and whether that hand-off is its tab's own judge's.
Turn = namedtuple("Turn", "t who agent tab mark own")
# One step towards the turns (_turns()): from t, a run that holds an action (action False) or an action (True), in the
# tab of that index, whose, until when (a run's end, an action's own moment) and whether it begins at its tab's own
# judge's moment.
Step = namedtuple("Step", "t action tab who end own")


def detail(con, summary, parts, named):
    epoch, length = tabs.clock(parts)
    shown = [_seen(con, part, epoch, length, summary["verdict"]) for part in parts]
    rests = _verdict_tab(parts, shown, summary["verdict"])
    acting = _acting(parts, summary["verdict"])
    turns = _turns(parts, shown, acting, epoch, length) if summary["verdict"] == AGENT else []
    crossed = {}  # the hand-offs no tab's judge marked, on the tab the new actor acts in
    for turn in turns:
        if turn.mark and not turn.own:
            crossed.setdefault(turn.tab, []).append(turn.mark)
    pages = _in_time([dict(page, tab=part.tab) for part, one in zip(parts, shown) for page in one.pages])
    body = {"session": dict(summary, duration_ms=length, pages=len(pages),
                            share=actions.share([action for one in shown for action in one.found])),
            "title": _title(con, summary, parts, shown, rests, turns),
            "summary": shown[rests].summary,
            "percent": shown[rests].percent,
            "timeline": {"duration_ms": length,
                         "segments": _in_time([segment for one in shown for segment in one.segments], "start_ms"),
                         "handoffs": [turn.mark for turn in turns if turn.mark]},
            "pages": pages,
            "layers": shown[rests].layers,
            "actions": _actions(parts, shown, epoch),
            "replay": shown[0].replay,
            "server": _server(parts, shown),
            "tabs": [_tab(part, one, epoch, length, crossed.get(index, []))
                     for index, (part, one) in enumerate(zip(parts, shown))],
            "follow": _follow(con, parts, epoch, length),
            "verdict_tab": parts[rests].id}
    if named in {part.id for part in parts}:
        body["named_tab"] = named
    return body


def _seen(con, part, epoch, length, verdict):
    """One tab as the page shows it (session.seen), its actions told as the session counts it (verdict: the
    session's)."""
    own = {"verdict": part.verdict, "agent_turns": part.turns, "evidence": part.evidence,
           "agent": visits.agent_of(part.verdict, part.detail)}
    end = one_tab.on_clock(tabs.end_of(part), epoch, length)
    return one_tab.seen(con, part.id, own, epoch, length, end, beside=verdict)


def _in_time(items, key="at_ms"):
    """In time order; of one moment, in the order given (the tabs' order)."""
    return sorted(items, key=lambda item: item[key])


def _verdict_tab(parts, shown, verdict):
    """The index of the tab the verdict rests on (see the module docstring)."""
    matching = [index for index, part in enumerate(parts) if part.verdict == verdict] or list(range(len(parts)))
    return max(matching, key=lambda index: (parts[index].evidence != one_tab.THIN, shown[index].percent or 0, -index))


def _acting(parts, verdict):
    """The indexes of the tabs whose runs tell who acted: a Script bot's only in a session of Script bots (a bot decides
    a session only when every tab is one, and one tab's story leaves its bot's runs out: session.seen)."""
    return {index for index, part in enumerate(parts) if part.verdict != one_tab.BOT or verdict == one_tab.BOT}


def _title(con, summary, parts, shown, rests, turns):
    """Who acted, in one line (session_title.title with the session's merged class: a session on thin evidence says why
    its tabs were): the session's turns (_turns()), each "then" one of the timeline's hand-offs. Each turn's agent is
    its tab's own (session_title.title's agents): a named agent is one agent in every tab, an unnamed one only within
    its tab; an Agent session is told by the agents that acted, when one did."""
    merged = con.execute("SELECT verdict_class FROM visits WHERE id=?", (summary["id"],)).fetchone()[0]
    acted = [turn.agent for turn in turns if turn.who == AGENT]
    lead = acted[0][0] if acted else summary["agent"] or next(
        (visits.who_of(part.verdict, part.detail) for part in parts if part.verdict == summary["verdict"]), None)
    return session_title.title(summary["verdict"], summary["agent_turns"], merged, lead,
                         [(turn.t, turn.t, turn.who) for turn in turns], summary["evidence"], why=shown[rests].why,
                         agent_acted=bool(acted), agents=[turn.agent for turn in turns])


def _agent_of(part):
    """(who, identity) of a tab's agent: its name; for an agent no name fits, what its evidence shows (visits.who_of)
    and its tab."""
    name = visits.agent_of(part.verdict, part.detail)
    return (name, name) if name else (visits.who_of(part.verdict, part.detail), part.tab)


def _called(part):
    """A tab's agent as the session list's rows give one: its name, label, category, operator and form
    (visits.session_agent_fields)."""
    return visits.session_agent_fields(visits.called_of(part.verdict, part.detail))


def _turns(parts, shown, acting, epoch, length):
    """The session's turns in time order, [Turn]: each actor's actions in the acting tabs, as their runs and the actions
    no run holds give them (unsure ones skipped). A tab's own change of actor (_steps()) is its judge's, at its judge's
    moment. Another actor's run in another tab takes the turn at its start, and an action of an actor who has had no
    turn yet takes it at the action. An action of an actor who had a turn before, in another tab, while a run of the
    actor who has the turn goes on, is no hand-off: they acted side by side; once every run of that actor has ended, in
    whichever tab, it takes the turn back (a human's run in one tab can hold an agent's run in another, and the human's
    later actions begin no run). An action alone is no run: two tabs' actions at one moment, with no run going on, are
    two turns. Of one moment, runs come before actions, then the tabs' order. Each turn after the first is a hand-off to
    its actor (to an agent from another agent too: the title tells each turn)."""
    steps = []
    for index, one in enumerate(shown):
        if index in acting:
            steps += _steps(one, index, parts[index].turns == HUMAN_AGENT)
    turns, holder, tab, ends = [], None, None, {}  # who has the turn, in which tab; each actor's latest run end so far
    for step in sorted(steps, key=lambda step: (step.t, step.action, step.tab)):
        agent = _agent_of(parts[step.tab]) if step.who == AGENT else None
        actor = (step.who, agent and agent[1])
        if not step.action:
            ends[actor] = max(ends.get(actor, step.end), step.end)
        if actor == holder:
            tab = tab if step.action else step.tab
            continue
        had = any((turn.who, turn.agent and turn.agent[1]) == actor for turn in turns)
        if step.action and had and step.tab != tab and step.t <= ends.get(holder, step.t - 1):
            continue  # side by side
        mark = {"at_ms": one_tab.on_clock(step.t, epoch, length), "to": step.who} if turns else None
        turns.append(Turn(step.t, step.who, agent, step.tab, mark, step.own))
        holder, tab = actor, step.tab
    return turns


def _steps(one, index, mixed):
    """One tab's steps towards the turns ([Step]): the runs its actions are told by (one.told: actions.told_by) that
    hold an action (actions.held: the run All actions finds each in), and its actions, pages opened and unsure ones
    aside. A run without one (its actor only moved the pointer) is no turn, as its judge marks no hand-off to it, unless
    its judge marked one: a hand-off is the new actor's first action (detect/handoff.py), which can fall outside the new
    actor's stored run, whose edges are not its judge's. A Human + agent tab (mixed) is told as its page of one tab
    tells it (session_title.told(), with one.judged: its judge's hand-offs, a verdict's kept before from its actions'
    actors): its first turn is the run actions.first_turn gives, the runs before it no turn, nor their actions; a run
    whose actor differs from the tab's previous such run's is the tab's own change, at its judge's moment (to the
    fraction of a millisecond: after its previous turn began, at most at this run's end, as session_title.told() finds
    it), and a change its judge marked no hand-off for is no turn, nor are the run's actions; an action of it is a step
    only of the actor whose turn it then is (an action on the edge of two runs can be the run's before, as All actions
    finds it, at the moment its judge hands off to the next). Any other run begins at its start."""
    marks = sorted((handoff["t"], handoff["to"]) for handoff in one.judged or ())
    acted = [action for action in one.found if action.kind != actions.OPEN]
    times = [action.t for action in acted]
    holding = actions.held(one.told, times)
    first = actions.first_turn(one.told, times, one.judged) if mixed else None
    out, silent, before = [], set(), None  # before: the actor of the tab's latest turn, and when it began
    for number, (t_start, t_end, who) in enumerate(one.told):
        if who == UNSURE:
            continue
        if first is not None and number < first:
            silent.add(number)
            continue
        own = None
        if mixed and before is not None and who != before[0]:
            own = next((t for t, to in marks if to == who and before[1] < t <= t_end), None)
            if own is None:
                silent.add(number)
                continue
        if number not in holding and number != first and own is None:
            continue
        out.append(Step(t_start if own is None else own, False, index, who, t_end, own is not None))
        before = before if before and before[0] == who else (who, out[-1].t)
    told = sorted(out, key=lambda step: step.t)  # the tab's own turns, as its page of one tab tells them
    moments = [step.t for step in told]
    return out + [Step(action.t, True, index, action.who, action.t, False) for action in acted
                  if action.who in (HUMAN, AGENT) and actions.run_index(one.told, action.t) not in silent
                  and (not mixed or _whose(told, moments, action.t) == action.who)]


def _whose(told, moments, t):
    """The actor whose turn it is at t in a tab's own turns (told, in time order; moments, their moments), None before
    the first."""
    index = bisect.bisect_right(moments, t) - 1
    return told[index].who if index >= 0 else None


def _actions(parts, shown, epoch):
    """Every action of every tab, in time order, the first max_actions of them."""
    listed = [dict(action, tab=part.tab) for part, one in zip(parts, shown)
              for action in actions.listed(one.found, one.path_of, epoch)]
    return _in_time(listed)[:answers.numbers()["max_actions"]]


def _server(parts, shown):
    """The server half of every tab: its rows in time order, each with its tab's number, and the note over them all."""
    rows = _in_time([dict(row, tab=part.tab) for part, one in zip(parts, shown) for row in one.server["pages"]])
    return {"pages": rows, "network": next((one.server["network"] for one in shown if one.server["network"]), None),
            "note": server_half.note(len(rows), sum(one.page_views for one in shown))}


def _tab(part, one, epoch, length, crossed):
    return {"id": part.id, "tab": part.tab, "start_ms": one_tab.on_clock(part.epoch, epoch, length),
            "end_ms": one_tab.on_clock(tabs.end_of(part), epoch, length), "verdict": part.verdict,
            "evidence": part.evidence, "agent_turns": part.turns, **_called(part),
            "certainty": visits.certainty_of(part.verdict, part.detail), "percent": one.percent,
            "summary": one.summary, "layers": one.layers, "segments": one.segments,
            "handoffs": _in_time(one.handoffs + crossed),
            "replay": {key: one.replay[key] for key in TAB_REPLAY}}


def _follow(con, parts, epoch, length):
    """[FollowStretch]: the segmenter's schedule over the tabs' activity, on the session's clock (see the module
    docstring); a stretch no tab's events cover stays with the tab before it (segmenter.schedule), the first tab when
    none came before."""
    events = []
    for part in parts:
        held = replay.windows(con, part.id)
        if held:  # the first and the last moment its replay holds: its first page, and its recording's end
            (_, first, _), (_, _, last) = held[0], held[-1]
            events += [Event(first, part.id, True), Event(last, part.id, False)]
        events += [Event(t, part.id, True) for t in _activity(con, part.id)]
    stretches = segmenter.schedule(segmenter.segments(events, epoch, epoch + length))
    return [{"tab": tab or parts[0].id, "start_ms": one_tab.on_clock(start, epoch, length),
             "end_ms": one_tab.on_clock(end, epoch, length)}
            for tab, start, end in stretches]


def _activity(con, session_id):
    """activity.times() of one tab session: its page starts and its visitor's input (rrweb's for a 0.3.x recording),
    without what this Python cannot read (streams.unreadable)."""
    def read(stream):
        return (json.loads(text) for _, _, text in streams.read_events(con, session_id, [stream], skip_unreadable=True))
    raw = [record for record in read(RAW) if actions.raw_type(record) is not None]  # another type is no input
    rrweb = [] if raw else list(read(STREAM))  # without any input record, rrweb's input counts
    return activity.times(raw, rrweb, activity.page_starts(con, session_id, skip_unreadable=True))
