"""Which runs of the behaviour timeline count as one side of a Human + agent session (class mixed), and the reasons
for the runs too short to count. Split from verdict.py, which decides the class (rule 5) with them.

    long_runs(runs, who, rule) -> the runs of who that count
    both_sides(runs, says_agent, rule) -> whether behaviour shows both sides of a Human + agent session
    with_agent(runs, handoffs, says_agent, named, rule, reasons) -> the class of a session with agent evidence
    takeover_reading(result, says_agent, named, assistive, rule) -> (the behaviour reading with_agent() classes the
                     session by, whether it says an agent acted)
    short_reasons(runs, cls, rule) -> one behavior.short-run reason per run of the other side that does not count
    segments(runs, cls) -> the segments a verdict keeps: the runs with "who" as the class decides it
    shares(segments) -> the verdict's shares: of the segments' steps, each side's
    agent_acted(runs), unacted_reasons(runs, rule) -> whether behaviour alone may make an Agent, and why not

runs: timeline.build()'s runs ({"who", "start", "end", "n", "acts", ...}: n steps, acts of them clicks or inputs);
rule: agentcake/data/verdict.json "mixed". A human's run counts with at least min_actions steps over at least
min_span_s seconds (a hand needs time: lab session cic-03's 12 "human" actions in 0.66 s were Claude in Chrome
typing). An agent's counts with at least min_actions clicks or inputs of its own, however fast (actions the session
page lists under All actions, so a Human + agent session that behaviour alone decided shows its agent acting). Its
scrolling and pointer movement alone, however much evidence they carry, never make an agent's part: a person must not
be taken for an agent, and missing an agent is the safer side (a person scrolling and hovering the browser beside
their editor was shown as Human + agent with an agent share of 0%). A name that drives its own cloud browser (rule
"handoff_only": Muse, Grok Bot) leaves a human nothing to act on but the agent's live view, so there Human + agent
needs both sides and a hand-off between them; human-looking actions alone are the agent's own. Where a session-level
check of the behaviour model no longer counts as it did (model.py "loose": a teleport needs a seen jump, a fast arrival
a press's own part, owner list O1 and O2), the steps it gave the agent are judged on their own evidence, which can take
away the agent's part and the hand-off that made such a session's person a person (judge-audit-group-b's review: Muse
from Human + agent to Agent). So there the reading the checks gave before is kept when it shows the takeover and the
session's own reading does not (takeover_reading): taking agent evidence away never makes an Agent of it.
"""
from agentcake.detect.verdict_text import reason
from agentcake.units import MS_PER_S

HUMAN, AGENT, MIXED, UNSURE = "human", "agent", "mixed", "unsure"
NOT_SURE = "not_sure"  # the class of a Human on thin evidence
PAGE = "page"
KEY_STEP_MS = 1  # protocol: the segments table keeps a segment's start in whole milliseconds and keys it by its start


def long_runs(runs, who, rule):
    """The runs of `who` that count as one side of a Human + agent session (see the module docstring)."""
    if who == AGENT:
        return [r for r in runs if r["who"] == AGENT and counted(r) >= rule["min_actions"]]
    return [r for r in runs if r["who"] == who and r["n"] >= rule["min_actions"]
            and (r["end"] - r["start"]) / MS_PER_S >= rule["min_span_s"]]


def both_sides(runs, says_agent, rule):
    """A long enough human run and an agent's part: what behaviour must show for Human + agent."""
    return bool(long_runs(runs, HUMAN, rule)) and (says_agent or bool(long_runs(runs, AGENT, rule)))


def with_agent(runs, handoffs, says_agent, named, rule, reasons):
    """The class of a session with agent evidence (verdict.py rule 5): Mixed with a long enough human run; where the
    name it rests on drives its own cloud browser (rule "handoff_only"), only with an agent's part and a hand-off too,
    else Agent, with the reason appended to reasons."""
    if not long_runs(runs, HUMAN, rule):
        return AGENT
    if not (named and named["id"] in rule.get("handoff_only", {})) or (handoffs and both_sides(runs, says_agent, rule)):
        return MIXED
    reasons.append(reason("behavior.humanlike-cloud-agent", PAGE, named["id"], name=named["name"]))
    return AGENT


def takeover_reading(result, says_agent, named, assistive, rule):
    """(the behaviour reading with_agent() classes a session by, whether it says an agent acted): the result's own
    ({"verdict", "timeline": {"runs", "handoffs"}, ...}) and says_agent as given; for a name that drives its own cloud
    browser ("handoff_only"), where that shows no person's takeover (a long human run, an agent's part and a hand-off)
    and the reading its checks gave before (result "loose") shows one, that reading and its own verdict: the person's
    part it found is kept (see the module docstring)."""
    before = (result or {}).get("loose")
    if before is None or not (named and named["id"] in rule.get("handoff_only", {})):
        return result, says_agent
    if _taken_over(before, assistive, rule) and not _taken_over(result, assistive, rule):
        return before, before["verdict"] == AGENT and not assistive
    return result, says_agent


def _taken_over(reading, assistive, rule):
    """Whether a reading shows a person's takeover: what with_agent() asks of a "handoff_only" name for Mixed."""
    line = reading.get("timeline") or {}
    runs, says_agent = line.get("runs") or [], reading.get("verdict") == AGENT and not assistive
    return bool(long_runs(runs, HUMAN, rule) and line.get("handoffs")) and both_sides(runs, says_agent, rule)


def segments(runs, cls):
    """The runs with "who" as the class decides it: an Agent's or a Human's decided runs are all theirs ("model_who":
    the run's own); a Human on thin evidence (not_sure: the model's agent inference did not count, being one kind of
    evidence or an assistive tool's keyboard navigation, or nothing told) has no agent's: its agent runs are nobody's
    ("unsure"), as the class says. A run whose activity began before the run ahead of it ended (a typing burst, which
    the timeline orders by its last input, around a scroll) begins where that one ended: the segments never overlap.
    One that would begin where the segment before it did (a click's point run) begins KEY_STEP_MS later, since the
    segments table keys a segment by its start."""
    whole, out, ended = cls if cls in (AGENT, HUMAN) else None, [], None
    for r in runs:
        start = r["start"] if ended is None else max(r["start"], ended)
        if out and start <= out[-1]["start"]:
            start = out[-1]["start"] + KEY_STEP_MS
        who = UNSURE if cls == NOT_SURE and r["who"] == AGENT else r["who"]
        out.append({"who": whole if (whole and who != UNSURE) else who, "model_who": r["who"],
                    "start": start, "end": max(r["end"], start), "n": r["n"], "p": r["p"]})
        ended = r["end"] if ended is None else max(ended, r["end"])
    return out


def shares(segments):
    """Of the segments' steps (n), each side's share; no step at all is all unsure."""
    total = sum(s["n"] for s in segments)
    if not total:
        return {HUMAN: 0.0, AGENT: 0.0, UNSURE: 1.0}
    return {who: sum(s["n"] for s in segments if s["who"] == who) / total for who in (HUMAN, AGENT, UNSURE)}


def agent_acted(runs):
    """Whether behaviour alone may make an Agent: one of the agent's runs made a click or an input, or no timeline
    says otherwise (owner list O16 (b): scrolls and pointer moves alone make no agent's part, as beside a person's)."""
    return not runs or any(counted(run) for run in runs if run["who"] == AGENT)


def unacted_reasons(runs, rule):
    """A behavior.short-run reason for each of the agent's runs when none of them made a click or an input: why the
    model's agent verdict made no Agent (O16 (b))."""
    return [] if agent_acted(runs) else short_reasons([r for r in runs if r["who"] == AGENT], HUMAN, rule)


def counted(run):
    """What a run's length is counted in: an agent's clicks and inputs, a human's steps."""
    return run.get("acts", 0) if run["who"] == AGENT else run["n"]


def short_reasons(runs, cls, rule):
    """A behavior.short-run reason for each human or agent run of the side that is not the session's class (cls) and
    is too short to count: the side does not take part in the session."""
    short = [r for r in runs if r["who"] in (HUMAN, AGENT) and r["who"] != cls
             and r not in long_runs(runs, r["who"], rule)]
    return [reason("behavior.short-run", PAGE, counted(r), who=r["who"], n=counted(r),
                   span=round((r["end"] - r["start"]) / MS_PER_S, 1)) for r in short]
