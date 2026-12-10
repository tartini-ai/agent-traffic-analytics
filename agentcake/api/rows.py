"""Each session as the lists show it (SessionSummary in web/src/data/types.ts): the session list's rows, the
dashboard's latest Agent sessions and the summary at the top of a session's page.

A session is a visit and its tabs (tabs.py); visits.py's docstring says what a row holds. A session of one tab is the
row its tab session always was, key for key. A session of more than one tab is read over all of them: its length runs
from the first recorded event of any tab to the latest end of any (tabs.clock), its pages and its actions are all its
tabs', each tab's actions told as its page tells them (actions.taken, told_by the session's verdict: one reading for
the list's share and the page's), and instead of segments it has tabs: each tab
session in the order it opened, with its tab's number and who acted when in it on the session's clock (the row draws
them on one line and counts its tabs by number: a tab recorded in two parts, with the visit's other tabs quiet between
them, is two stretches, so the row shortens the quiet time between them as the session page does). Its agent is named
by its tabs whose own verdict is the session's (an Agent session's agent tabs, a Script bot session's bots): the first
named one, else the first of the others; agent_label says what the pages call it (visits.called_of: the name, or what
the evidence shows: "Unnamed · Automated browser", "OpenAI") and agent_category, without a name, the kind of agent the
evidence shows; agent_operator and agent_form are the label's other parts (visits.session_agent_fields), so the pages
never take a label apart. agents lists them all, each with its label, category, operator and form, named ones first
in the order of their tabs, when there are more than one.

    summaries(con, rows, now, zone) -> [SessionSummary]   rows: visits.Row of each session, in their order
    runs(con, ids) -> {tab session id: [(t_start, t_end, actor)]}   the stored segments of tab sessions, oldest first
    names(parts, verdict) -> [(Called, certainty)]        the agents a session's tabs name, one per label: named ones
                                                          first, in the order of their tabs, then the unnamed ones
    tracks(parts, stored, epoch, length) -> [TabTrack]    each tab session's stretch, tab and runs, on the session's
                                                          clock
"""
from agentcake import intent
from agentcake.api import agent_entries, periods, tabs, visits

VERIFIED = "verified"  # data/api.json certainty: a name checked by a signature or a published address range


def summaries(con, rows, now, zone):
    from agentcake.api import actions, pages  # they read visits.py, which imports this module when first needed
    found = tabs.parts(con, [row.id for row in rows])
    ids = [part.id for listed in found.values() for part in listed]
    stored = runs(con, ids)
    out = []
    for row in rows:
        listed = found[row.id]
        epoch, length = tabs.clock(listed)
        taken, count = [], 0
        for part in listed:
            views, part_actions = tab_actions(con, part, stored, row.verdict)
            taken.extend(part_actions)
            count += len(pages.Visit(views, part_actions, part.epoch).pages)
        named = names(listed, row.verdict)
        lead, certainty = named[0] if named else (None, None)
        summary = {"id": row.id, "verdict": row.verdict, "evidence": row.evidence, "agent_turns": row.turns,
                   **visits.session_agent_fields(lead), "certainty": certainty,
                   "when": periods.when(row.start_ms, now, zone),
                   "duration_ms": length,
                   "pages": count,
                   "share": actions.share(taken),
                   "intent": intent.named(row.intent)}
        if len(listed) == 1 and stored.get(listed[0].id):
            summary["segments"] = visits.relative(stored[listed[0].id], epoch, length)
        if row.origin == visits.DEMO_SHOP:
            summary["demo_shop"] = True
        if len(listed) > 1:
            summary["tabs"] = tracks(listed, stored, epoch, length)
        if len(named) > 1:
            summary["agents"] = [{**visits.agent_fields(called), "certainty": sure} for called, sure in named]
        out.append(summary)
    return out


def names(listed, verdict):
    """The agents the parts name (see the module docstring), one per label, a name kept from before its list entry was
    renamed called by the entry's name now (agent_entries.now); a name read verified in any of its tabs is verified."""
    found = {}
    for part in listed:
        if part.verdict == verdict and verdict in visits.NAMED_VERDICTS:
            called = agent_entries.now(visits.called_of(part.verdict, part.detail))
            sure = visits.certainty_of(part.verdict, part.detail)
            if called.label not in found or sure == VERIFIED:
                found[called.label] = (called, sure)
    told = list(found.values())
    return [one for one in told if one[0].name is not None] + [one for one in told if one[0].name is None]


def tracks(listed, stored, epoch, length):
    """[{"tab", "start_ms", "end_ms", "segments"}]: each tab session in the order it opened (a tab recorded in two parts
    is two, with one tab number, as the session page's tabs are), from its first recorded event to its end, with its
    runs, on the session's clock (0 … length)."""
    return [{"tab": part.tab, "start_ms": int(min(max(0, part.epoch - epoch), length)),
             "end_ms": int(min(length, tabs.end_of(part) - epoch)),
             "segments": visits.relative(stored.get(part.id, []), epoch, length)} for part in listed]


def tab_actions(con, part, stored, verdict):
    """(page views, actions) of one tab session as the list's share and the page read them: its actions told by the
    session's verdict (actions.taken); stored: runs() of the session's tabs."""
    from agentcake.api import actions, pages
    routes, opens, _ = pages.signals(con, part.id)
    views = pages.views(con, part.id, routes)
    return views, actions.taken(con, part.id, part.verdict, part.turns, stored.get(part.id, []), views, opens,
                                beside=verdict, evidence=part.evidence, detail=part.detail)


def runs(con, ids):
    out = {}
    if ids:
        for session_id, t_start, t_end, actor in con.execute(f"SELECT session_id, t_start, t_end, actor FROM segments "
                                                             f"WHERE session_id IN ({_in(ids)}) ORDER BY session_id, "
                                                             "t_start", ids):
            out.setdefault(session_id, []).append((t_start, t_end, actor))
    return out


def _in(ids):
    return ",".join("?" * len(ids))
