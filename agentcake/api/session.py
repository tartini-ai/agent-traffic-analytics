"""GET /api/session/<id>: one session as its page shows it; GET …/replay?chunk=<n>[&tab=<id>]: replay.py.

Opening a session judges its tabs first when a verdict is stale or an older judge's (judging.on_open), as opening a
replay always did. The id is a session's or one of its tab sessions' (tabs.resolve: the address of a tab session from
before sessions spanned tabs opens the session it is in now); a session none of whose tabs counts (visits.py: a
self-check, another site's upload, a prefetch) is a 404, as is an id of none. A session of several tabs adds what
session_tabs.py says; a session of one tab is this SessionDetail, as it always was:
    session    the session as the lists show it (visits.page)
    title      who acted, in one line (api.en.json "title"): "A human, then Claude in Chrome, then the human again" from
               a Human + agent session's turns (session_title.told(): unsure runs and runs of pointer moves only
               skipped), "A human, with Claude in Chrome in the browser" for one whose agent took no part (no action of
               its own, no hand-off to it), "Claude in Chrome, with a human in the browser" for one whose human took no
               turn (the verdict's sides are the title's; each "then" is a hand-off the timeline marks), else "A human",
               the agent's name ("An unnamed agent" when no name fits), or for a Human session on thin evidence why it
               is thin (too few actions, a phone or tablet whatever its number of actions, or evidence that can't tell)
    percent    how sure cake is of the verdict, 1 to 99 (detect/confidence.py, calibrated: Human that a human acted,
               Agent that an agent did, Bot by how its name was checked; never under 50 for a Human, an Agent or a
               Human + agent: detect/verdict_sides.py); None for a Human session on thin evidence (no layer found
               anything that counts: the owner's rule of 2026-12-06), for a session judged before verdicts kept it,
               and for a phone or tablet shown as a Human (the behaviour model does not run there, so no layer measured
               how sure: the owner's rule of 2026-11-22; an Agent or a Bot on one keeps its percent). It is the page's
               one word on how sure the verdict is (one conclusion, one measure, as a bot score is one number): the
               percents the summary gives are the layers', each how sure that layer is of its own conclusion
    summary    what happened, who and why, in the page's words (summary()): who acted when, turn by turn (the
               timeline's runs, on its clock: a hand-off at the moment the timeline marks it), else the reason that
               decided the verdict (the first in its tone: data/api.json "summary"); then the layers that point to the
               verdict, each with its own percent as the layer shows it. A session without reasons (judged before
               0.4.0) gets its class's rule from judging.en.json
    timeline   who acted when over the whole recording, in ms from the session's first recorded event (epoch_ms, so
               the replay's events line up; tabs.clock): the stored segments, and for a Human + agent session
               the hand-offs the judge marked (detect/handoff.py: the new actor's first action), which judging.py
               keeps with the verdict, so the marks, the title, the summary and the reasons name the same moments; a
               verdict kept before that has them from the actions All actions lists: each change of actor among them,
               at the new actor's first action; its length
               reaches the last action, the last replay event or the last segment, whichever is later: the player's
               length, which the session's own duration_ms (the lists') is too
    pages      pages.py: the pages in the order they opened (entry page first, exit page last), on the timeline's clock;
               the session's own pages is how many there are, and its share each actor's share of the actions Every
               action lists (actions.share: the same actions Pages visited counts), so the page counts actions once
    layers     reasons.py, each reason's moments on the timeline's clock;  actions: actions.py;  replay: replay.py;
               server: server_half.py
    intent     its likely intent over all its tabs, with the reasons (visit_intent.fresh: kept on the session's row and
               computed again once what it rests on changed), a session of several tabs too; when it cannot be found,
               the one kept, as the list shows it (null: none); session.intent is the same one
"""
import json
from collections import namedtuple
from http import HTTPStatus
from urllib.parse import unquote

from agentcake import judging, timezone, visit_intent
from agentcake.api import actions, answers, pages, periods, reasons, replay, server_half, tabs, visits
from agentcake.api.session_title import called, title, told
from agentcake.config import load_cfg
from agentcake.detect import markers, verdict_text

PREFIX = "/api/session/"
REPLAY_SUFFIX = "/replay"
HUMAN_AGENT, HUMAN, BOT, THIN = "human_agent", "human", "bot", "thin"
AGENT = "agent"
TOUCH = "touch"  # behavior.run()'s reason for a phone or tablet


@answers.view
def view(request):
    rest = request.path[len(PREFIX):]
    if rest.endswith(REPLAY_SUFFIX):
        return replay.chunk(request, unquote(rest[:-len(REPLAY_SUFFIX)]))
    return detail(unquote(rest))


def detail(address_id):
    """The session an address names (tabs.resolve: a session's id, or one of its tab sessions' ids from before a
    session spanned tabs), each of its tabs judged first when its verdict is stale."""
    found = _named(address_id)
    if found is None:
        return answers.error(HTTPStatus.NOT_FOUND, "no_session")
    visit_id, named, listed = found
    for part in listed:
        judging.on_open(part.id)
    con = visits.connect()
    try:
        with visits.snapshot(con):
            rows, _ = visits.page(con, visits.Scope().where("v.id = ?", visit_id), 1, periods.now_ms(),
                                  timezone.chosen(load_cfg()))
            listed = tabs.parts(con, [visit_id]).get(visit_id) if rows else None  # again: judging may have changed it
            if not listed:
                return answers.error(HTTPStatus.NOT_FOUND, "no_session")
            if len(listed) > 1:
                from agentcake.api import session_tabs  # it reads this module's seen()
                body = session_tabs.detail(con, rows[0], listed, named)
            else:
                body = _detail(con, listed[0], rows[0])
            body["intent"], pending = visit_intent.fresh(con, visit_id, rows[0]["verdict"], rows[0]["agent_turns"],
                                                         listed)
            body["session"]["intent"] = body["intent"] and {key: body["intent"][key] for key in ("key", "label")}
    finally:
        con.close()
    visit_intent.keep(pending)  # once the read is over: a write that waits for store.LOCK holds no reader open
    return answers.ok(body)


def _named(address_id):
    """(the session's id, the tab session the address named or None, its tabs) of an address, or None."""
    con = visits.connect()
    try:
        found = tabs.resolve(con, address_id)
        return None if found is None else (*found, tabs.parts(con, [found[0]]).get(found[0], []))
    finally:
        con.close()


def _detail(con, part, summary):
    """A session of one tab, as its page always showed it."""
    epoch, length = tabs.clock([part])
    one = seen(con, part.id, summary, epoch, length, length)
    return {"session": dict(summary, duration_ms=length, pages=len(one.pages), share=actions.share(one.found)),
            "title": one.title, "summary": one.summary, "percent": one.percent,
            "timeline": {"duration_ms": length, "segments": one.segments, "handoffs": one.handoffs},
            "pages": one.pages, "layers": one.layers, "actions": actions.listed(one.found, one.path_of, epoch),
            "replay": one.replay, "server": one.server}


# What the page shows of one tab session, on a session's clock (see seen()); judged: its judge's own hand-offs (epoch
# ms; a Human + agent verdict's kept before from its actions' actors; None: another kept before), as told() reads them.
Seen = namedtuple("Seen", "title summary percent segments handoffs pages layers found path_of replay server why "
                          "page_views judged told")


def seen(con, session_id, own, epoch, length, end, beside=None):
    """What the page shows of one tab session on the clock of the session it is in (epoch, length): own is its own
    {"verdict", "agent_turns", "evidence", "agent"} (a session of one tab: the session's), end where its last page
    ends on that clock (its own end in a session of several tabs); beside: the verdict of the session it is one tab of
    (None: its own), which its actions are told by (actions.told_by: told, the runs that tell them)."""
    (verdict_class, reasons_json, layers_json, detail_json, net, freed, dropped) = con.execute(
        "SELECT verdict_class, reasons, layers, verdict_detail, net, replay_freed_ms, events_dropped FROM sessions "
        "WHERE id=?", (session_id,)).fetchone()
    runs = con.execute("SELECT t_start, t_end, actor FROM segments WHERE session_id=? ORDER BY t_start",
                       (session_id,)).fetchall()
    verdict, turns, evidence = own["verdict"], own["agent_turns"], own["evidence"]
    kept = reasons.stored(reasons_json)
    detail = json.loads(detail_json) if detail_json else {}
    told_runs, whole = actions.told_by(beside or verdict, own, detail_json, runs,
                                       actions.counting(con, session_id) if evidence == THIN else ())
    routes, opens, resumed = pages.signals(con, session_id)
    views = pages.views(con, session_id, routes)
    found = actions.recorded(con, session_id, told_runs, whole, views, opens)
    acted = sorted(act.t for act in found if act.kind != actions.OPEN)
    judged = detail.get("handoffs")  # the judge's own hand-offs, kept with its verdict; None: a verdict kept before
    if judged is None and turns == HUMAN_AGENT:  # each change of actor among the actions All actions lists
        sides = [(act.t, act.who) for act in found if act.kind != actions.OPEN and act.who in (HUMAN, AGENT)]
        judged = [{"t": t, "from": was, "to": who} for (_, was), (t, who) in zip(sides, sides[1:]) if who != was]
    agent_acted = _agent_took_part(found, judged)
    visit = pages.Visit(views, found, epoch)
    # the behavior layer reads Human + agent when the timeline has hand-offs; a Human + agent session without one (an
    # agent named by its browser, a human acting) shows what its behavior layer saw
    layers = reasons.layers(layers_json, reasons_json, epoch, turns == HUMAN_AGENT and bool(judged), verdict)
    who = own["agent"] or visits.who_of(verdict, detail_json)  # a name, else what the evidence shows (its parts)
    story = Story(epoch, runs if verdict != BOT else [], who, layers, judged, found)
    why = _behavior_why(layers_json)
    page_views = _page_loads(con, session_id, opens, views, resumed)
    return Seen(
        title=title(verdict, turns, verdict_class, who, runs, evidence, judged, why=why,
                    agent_acted=agent_acted, acted=acted),
        summary=verdict_summary(verdict, turns or evidence, detail.get("judging"), kept, story),
        percent=None if (verdict == HUMAN and why == TOUCH) else detail.get("percent"),
        segments=visits.relative(runs, epoch, length),
        handoffs=[{"at_ms": on_clock(handoff["t"], epoch, length), "to": handoff["to"]}
                  for handoff in judged or ()] if turns == HUMAN_AGENT else [],
        pages=visit.listed(end), layers=layers, found=found, path_of=visit.path_of,
        replay=replay.info(con, session_id, epoch, freed, dropped, load_cfg()),
        server=server_half.table(con, session_id, net, epoch, page_views), why=why, page_views=page_views,
        judged=judged, told=told_runs)


def on_clock(t, epoch, length):
    """A moment (epoch ms) on the session's clock: whole ms inside 0 … length."""
    return int(min(length, max(0, t - epoch)))


def _page_loads(con, session_id, opens, views, resumed):
    """The page loads a server could sign in one tab session: its page views with a page record, a first batch (cake.js
    numbers a page view's batches from its load, across sessions: seq 0 is sent in the session that loaded it) or a
    signed server half here, a page record the session did not keep too; without any of these, its page views but the
    ones it began on while they were open already, or one when nothing says (an older recording). A single-page app's
    routes make no page request, so the Server half table counts them nowhere."""
    loaded = {view for _, view in opens if view is not None} | server_half.signed(con, session_id)
    loaded |= {pv for (pv,) in con.execute("SELECT pv FROM batches WHERE session_id=? AND seq=0", (session_id,))}
    rest = [view for view in views if view is not None and view not in resumed]
    return len(loaded) or len(rest) or (0 if resumed else 1)


def _behavior_why(layers_json):
    """Why the verdict's behavior layer judged nothing (verdict.py's layers: "touch", "few_actions", ...), None when it
    judged or the verdict kept no layers."""
    kept = json.loads(layers_json) if layers_json else {}
    return (kept.get("behavior") or {}).get("why")


# What the summary tells beside the verdict: the recording's start (epoch ms), the stored runs (t_start, t_end, actor),
# the agent's name, else what its evidence shows (visits.who_of), the layers as the page shows them (reasons.layers),
# the judge's hand-offs (seen()'s judged) and the actions All actions lists (actions.recorded; None: not given).
Story = namedtuple("Story", "epoch runs agent layers handoffs acts", defaults=(None, None))


def verdict_summary(verdict, group, judging_class, kept, story=None):
    """What happened, who and why (see the module docstring); group: an Agent session's split, or thin for a Human
    session on thin evidence, which picks the reason and the rule before the verdict does. Without a story (or runs
    to tell), the deciding reason stands for who acted."""
    said = _turns_told(verdict, story, group) if story and group != THIN else None
    if said is None:
        chosen = _deciding(verdict, kept)
        if chosen is None:
            rules = answers.numbers()["summary"]
            return verdict_text.class_rule(judging_class or rules["classes"][group or verdict])
        said = verdict_text.words(chosen, story.epoch if story else None)[0]
    why = _pointing(verdict, story.layers) if story else None
    return f"{said} {why}" if why else said


def _deciding(verdict, kept):
    """The reason that decided the verdict: the first in the verdict's tone, else the first of the fallback layer
    (data/api.json "summary"); None without one."""
    rules = answers.numbers()["summary"]
    tone = rules["tones"].get(verdict)
    return (next((r for r in kept if tone and r.get("tone") == tone), None)
            or next((r for r in kept if r.get("layer") == rules["fallback_layer"]), None))


def _turns_told(verdict, story, group=None):
    """Who acted when, turn by turn, on the timeline's clock: the first turn from its actor's first action to its last
    (_acted(): the times All actions lists), then each hand-off at the moment the timeline marks and the reasons name,
    the new actor's first action (told()): one time for each on the page; for a Human + agent session (group) whose
    agent took no part, the human's turns as one, as its title says. None when no human or agent run is there to
    tell."""
    acted = None if story.acts is None else sorted(act.t for act in story.acts if act.kind != actions.OPEN)
    turns = told(story.runs, story.handoffs, acted=acted)
    if group == HUMAN_AGENT and story.acts is not None and not _agent_took_part(story.acts, story.handoffs):
        humans = [turn for turn in turns if turn["who"] == HUMAN]
        turns = [dict(humans[0], end=humans[-1]["end"])] if humans else []
    if not turns or (verdict == HUMAN and any(turn["who"] != HUMAN for turn in turns)):
        return None
    turns = [_acted(turns, story.acts)] + turns[1:]
    words, seen = answers.words()["summary"], set()
    at = lambda t: markers.clock(max(0, t - story.epoch))  # noqa: E731  (a moment as the player writes it)
    said = []
    for turn in turns:
        who = _who(turn["who"], story.agent, turn["who"] in seen, words["who"])
        if not said:
            said.append(words["acted"].format(who=who, start=at(turn["start"]), end=at(turn["end"])))
        else:
            said.append(words["took_over_again" if turn["who"] in seen else "took_over"].format(who=who,
                                                                                               at=at(turn["start"])))
        seen.add(turn["who"])
    return " ".join(said)


def _acted(turns, acts):
    """The first turn from its actor's first action to its last before the next hand-off (acts: actions.recorded's, in
    time order): the times All actions gives that actor, every action when a whole-session verdict gave it them all,
    inside its runs or not. Without an action there, the run's own times. A later turn is told only by its start, the
    hand-off's moment, which told() gives."""
    first = turns[0]
    until = turns[1]["start"] if len(turns) > 1 else float("inf")
    times = [act.t for act in acts or () if act.who == first["who"] and act.t < until]
    return dict(first, start=times[0], end=times[-1]) if times else first


def _agent_took_part(acts, handoffs):
    """Whether the agent took part as the page tells it: one of the actions All actions lists (actions.recorded's,
    pages opened aside) is its, or the judge marked a hand-off to it (handoffs: seen()'s judged, None for a verdict of
    one actor kept before)."""
    return (any(act.who == AGENT and act.kind != actions.OPEN for act in acts)
            or any(handoff["to"] == AGENT for handoff in handoffs or ()))


def _who(actor, agent, again, words):
    if actor == HUMAN:
        return words["human_again" if again else "human"]
    if isinstance(agent, str):
        return words["agent"].format(agent=agent)
    return words["unnamed_again"] if again else called(agent, words)


def _pointing(verdict, layers):
    """The layers whose conclusion is the verdict's, each with the percent the layer shows (how sure it is of that
    conclusion); None when none does."""
    agreeing = answers.numbers()["summary"]["supports"].get(verdict) or ()
    words, names = answers.words()["summary"], verdict_text.judging()["layers"]
    leaning = [layer for layer in layers if layer.get("state") in agreeing and layer.get("percent") is not None]
    found = [words["supports" if n == 0 else "supports_too"].format(layer=names[layer["layer"]], percent=layer["percent"])
             for n, layer in enumerate(leaning)]
    if not found:
        return None
    listed = found[0] if len(found) == 1 else words["list"].format(items=", ".join(found[:-1]), last=found[-1])
    return words["pointing"].format(layers=listed)
