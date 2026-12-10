"""Who acted in a session, in one line and turn by turn: the title of GET /api/session/<id> (session.py) and of a
session of several tabs (session_tabs.py), and the turns the title and the summary tell.

    title(verdict, turns, verdict_class, agent, runs, evidence=None, handoffs=None, why=None, agent_acted=True,
          agents=None, acted=None) -> the title (api.en.json "title"), as session.py's docstring says it
    told(runs, handoffs=None, agents=None, acted=None) -> [{"who", "start", "end", "agent"}]: the turns told
    called(agent, words, later=False) -> an agent in a title's or a summary's words
"""
from agentcake.api import actions, answers
from agentcake.detect import verdict_text

HUMAN_AGENT, UNSURE, HUMAN, AGENT = "human_agent", "unsure", "human", "agent"
TOO_LITTLE, TOUCH = "too_little_data", "touch"  # verdict.py's class, and behavior.run()'s reason for a phone or tablet


def title(verdict, turns, verdict_class, agent, runs, evidence=None, handoffs=None, why=None, agent_acted=True,
          agents=None, acted=None):
    """Who acted, in one line; turns: an Agent session's split (visits.TURNS), agent: as visits.who_of() gives it (its
    name, its label's parts when no name fits, or None: Unnamed), evidence: thin for a Human session cake could not
    tell, whose title says why; handoffs: the judge's own, when it kept them (told()); why: why the behavior layer
    judged nothing (session.py's _behavior_why()), which tells a phone or tablet, whatever its number of actions, from
    too few actions; agent_acted: whether the agent took part as the page tells it (session.py's _agent_took_part()). A
    Human + agent session whose agent took no part (a name, a signature or a trace says whose browser it is, and a human
    acted in it) has the agent in the browser. agents: who each run's agent is, parallel to runs, (name or None,
    identity), when the runs come from tabs whose agents may differ (a session of several tabs): each agent's turn is
    told by its own name, an unnamed agent's as an unnamed agent, never by another agent's, and an Agent session that
    more than one agent acted in is told turn by turn too; without it every agent run is the agent's. acted: the times
    of the actions (told()). Who is in the title is the verdict's, each "then" a hand-off: a side of a Human + agent
    session with no turn told (a human who only moved the pointer or has no run, an agent no hand-off began a turn of)
    is in the browser beside the other's turns."""
    words = answers.words()["title"]
    told_turns = told(runs, handoffs, agents, acted)
    several = len({turn["agent"] for turn in told_turns if turn["who"] == AGENT}) > 1
    if turns == HUMAN_AGENT or (turns and several):
        sides = {turn["who"] for turn in told_turns}
        if turns == HUMAN_AGENT and (not agent_acted or sides == {HUMAN}):
            return _with(agent, words)
        if told_turns:
            said = _turns([(turn["who"], turn["agent"]) for turn in told_turns], agent, words)
            return words["with_human"].format(agent=said) if turns == HUMAN_AGENT and HUMAN not in sides else said
    if evidence:
        if verdict_class != TOO_LITTLE:
            return words["unsure"]
        return words[TOUCH] if why == TOUCH else words[TOO_LITTLE]
    if verdict == HUMAN:
        return words["human"]
    if agent:
        return called(agent, words)
    return words["unnamed"] if turns else words["unsure"]


def called(agent, words, later=False):
    """An agent in a title's or a summary's words: its name (a str); without one (verdict_text.LabelParts), the
    operator's agent ("OpenAI's agent", or what else the evidence shows there: "OpenAI's cloud browser"), else an
    unnamed one with what its evidence shows ("An unnamed automated browser"); None: an unnamed agent. later: inside
    the line."""
    if isinstance(agent, str):
        return words["agent"].format(agent=agent)
    kinds = verdict_text.judging()["names"]["kinds"]
    if agent and agent.operator:
        if agent.form:
            return words["operator_form"].format(operator=agent.operator, form=kinds[agent.form]["label"].lower())
        return words["operator"].format(operator=agent.operator)
    if agent:
        kind = kinds[agent.form]["label"].lower()
        return words["unnamed_kind_later" if later else "unnamed_kind"].format(kind=kind)
    return words["unnamed_later" if later else "unnamed"]


def _with(agent, words):
    """A Human + agent session whose agent took no part: a human, with the agent the title names, or with what the
    evidence shows of one no name fits."""
    if isinstance(agent, str) or (agent and agent.operator):
        return words["with_agent"].format(agent=called(agent, words, later=True))
    return words["with_kind"].format(agent=called(agent, words, later=True)) if agent else words["with_unnamed"]


def _turns(order, agent, words):
    """The title of turns in order, each (actor, its agent: (name, identity) or None for the session's own agent):
    an agent is told by its own name, and "again" only when that very agent acted before."""
    said, seen = None, set()
    for who, of in order:
        name, identity = of if of is not None else (agent, who)
        if who == HUMAN:
            part = words["human"] if said is None else words["human_again" if HUMAN in seen else "human_later"]
            identity = HUMAN
        elif isinstance(name, str):
            part = words["agent_again" if identity in seen else "agent"].format(agent=name)
        else:
            part = words["unnamed_again"] if identity in seen else called(name, words, later=said is not None)
        seen.add(identity)
        said = part if said is None else words["then"].format(before=said, after=part)
    return said


def told(runs, handoffs=None, agents=None, acted=None):
    """The turns the title and the summary tell, [{"who", "start", "end", "agent"}], from the stored runs (t_start,
    t_end, actor): unsure runs skipped, one actor's runs in a row joined (an agent's only with the same agent's: agents,
    parallel to runs, says whose each run is, as title() takes it; None: one agent's). With the judge's own hand-offs
    (handoffs, which it keeps with its verdict), a turn is told only where a hand-off began it, from that hand-off's
    moment, the one the timeline marks and the reasons name (the new actor's first action, detect/handoff.py); a turn
    no hand-off began (its actor only moved the pointer) is left out, and so is a first one: the judge marks no hand-off
    from a run without an action (acted: the times of the actions All actions lists), so the first turn told is the run
    actions.first_turn gives: of the actor the first hand-off is from, else the first run that holds an action (the run
    All actions finds it in, which gives it its actor), when one does. Without them (a verdict of one actor kept before
    its judge kept them) every turn is told from its run's start."""
    if handoffs is not None and acted is not None:
        first = actions.first_turn(runs, acted, handoffs) or 0
        runs, agents = runs[first:], agents[first:] if agents else agents
    turns = []
    for index, (t_start, t_end, who) in enumerate(runs):
        if who == UNSURE:
            continue
        of = agents[index] if agents and who == AGENT else None
        if turns and turns[-1]["who"] == who and turns[-1]["agent"] == of:
            turns[-1]["end"] = t_end
        else:
            turns.append({"who": who, "start": t_start, "end": t_end, "agent": of})
    if handoffs is None or not turns:
        return turns
    out = [turns[0]]
    for turn in turns[1:]:
        if turn["who"] == out[-1]["who"] and turn["agent"] == out[-1]["agent"]:
            out[-1]["end"] = turn["end"]
            continue
        began = next((h["t"] for h in handoffs
                      if h["to"] == turn["who"] and out[-1]["start"] < h["t"] <= turn["end"]), None)
        if began is not None:
            out.append({"who": turn["who"], "start": began, "end": turn["end"], "agent": turn["agent"]})
    return out
