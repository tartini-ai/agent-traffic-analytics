"""What the pages call an agent whose list entry was renamed after a verdict kept its name. A stored verdict keeps the
name its agent had when it was judged, not its list entry (judging.py DETAIL), so a tab judged before its entry was
renamed keeps the old name (claude-agent: Claude-Agent until 0.6.5, Claude Duet since). Wherever the pages count or
pick agents, such a name is the entry's name now (lists.Lists.named), so the tabs of both names are one agent, counted
by its label as every agent is (two entries of one name, as Claude Code, are one too: the pages show one name); the
session page's tabs keep the name each was judged with. When the lists cannot be read, every name stays as it was kept.

    now(called) -> Called      called with the name of the entry its kept name stands for now, and the label that
                               name gives: rows.names, orders._agents and agents
    alike(label) -> [name]     the names that pick the agent a label names (visits.Scope.agent): the label, and each
                               name the pages call by the same name now (lists.Lists.alike)
    agents(con, scope)         [(Called, sessions)] of the Agent sessions as visits.agents counts them, with a name
                               kept from before its list entry was renamed called by the entry's name now, each
                               session once: the overview's agents_seen and the session list's agent_names
"""
from agentcake.detect import lists
from agentcake.detect.verdict_text import agent_label


def now(called):
    known = _lists()
    entry = known.named(called.name) if known is not None and called.name else None
    if entry is None or entry["name"] == called.name:
        return called
    return called._replace(name=entry["name"], label=agent_label({"display_name": entry["name"], "form": called.form}))


def alike(label):
    known = _lists()
    return known.alike(label) if known is not None else [label]


def agents(con, scope):
    from agentcake.api import visits  # it imports this module (visits.Scope.agent): imported when first needed
    named = {}
    for called, n in visits.agents(con, scope):
        current = now(called)
        named.setdefault(current.label, (current, []))[1].append((called.label, n))
    found = []
    for current, kept in named.values():
        labels = tuple(label for label, _ in kept)
        found.append((current, kept[0][1] if len(labels) == 1 else con.execute(  # a session with a tab of each, once
            f"SELECT COUNT(DISTINCT v.id) FROM {visits.SESSIONS} {visits.NAMING_TABS} WHERE {scope.sql()} AND "
            f"{visits.IN_AGENT} AND {visits.TAB_LABEL} IN ({', '.join('?' * len(labels))})",
            scope.args + labels).fetchone()[0]))
    return sorted(found, key=lambda one: (-one[1], one[0].label))


def _lists():
    """The lists in use, or None when they cannot be read."""
    try:
        return lists.current()
    except lists.ListsError:
        return None
