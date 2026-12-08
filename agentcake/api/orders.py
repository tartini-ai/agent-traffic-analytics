"""GET /api/orders?range=24h|7d|30d|all: the shop's orders by agent, its funnel, and what stood in sessions' way.

The shop's pages are what the settings shop_product_paths, shop_cart_paths, shop_checkout_paths and shop_order_paths
name (shop_pages.py: a page whose path holds one of a setting's parts is that page). The order page is the goal, as
PostHog 1.0 counts an action defined by a URL ($current_url LIKE '%url%') and a funnel's last step: a session that
opens it placed an order, one for each different address of it (shop_facts.py: a reload or a second look at one order
page is no second order). The range's Agent and Human sessions are counted (bots are left out, as on the rest of the
dashboard), each over its tabs with page views (web_time.py: a tab whose session went on after 30 minutes without a new
page has none of its own; what it shows was its earlier session's). Without an order page set, nothing is counted.

    set_up    whether an order page is set; without one the other keys hold no numbers
    steps     the shop's pages that are set, in the funnel's order: product, cart, checkout, order (always last)
    unread    how many of the range's sessions are left out of every number because a tab of theirs was not read yet
              (data/shop.json fill_ms: a request reads for that long; the next one goes on), or its page views are not
              known yet (web.fill describes the tabs that came before cake.js sent page records, so many a request)
    totals    {"agent", "human"}: Orders of the sessions of each verdict: {"sessions", "ordered", "orders",
              "conversion"}: the sessions, those that placed an order, their orders, and ordered / sessions (null
              without sessions)
    agents    the Agent sessions by agent as the pages call it (as /api/web's agents: a session two agents acted in
              counts for each), the agent's fields (visits.agent_fields) and its Orders; most orders first, then most
              sessions, then the label
    funnel    [{"step", "agent", "human"}], a step of steps each: {"reached", "median_ms", "stopped", "stopped_at"}.
              A session's furthest step is the last of the steps that a page view of any of its tabs was: reached, the
              sessions whose furthest step is this one or a later one (so each step holds the next); median_ms, how
              long after its first page view a session first got this far (a view of this step or a later one), the
              median over the sessions that reached it (null: none did); stopped, the sessions whose furthest step is
              this one that placed no order;
              stopped_at, the pages they viewed last, {"path", "sessions"}, most first, then the path, at most
              stop_paths
    blockers  [{"kind", "agent", "human", "moments"}] for login_wall, captcha and price_changed (shop_facts.py: a
              sign-in page the shop sent the visitor to, a captcha that asked something, an order page whose total
              differs from the last one the cart or the checkout showed): the sessions of each verdict that met it,
              and where the replay shows it: {"session", "tab", "at_ms", "verdict"} and the session's agent
              (visits.session_agent_fields), its first time in each session (for a changed total, when the order page
              began to show it), the latest first, at most moments_shown; tab is the tab's number, at_ms the time on
              the session's clock (tabs.py)
"""
import statistics
import time
from collections import Counter, defaultdict, namedtuple

from agentcake import config, judging, shop_dom, shop_facts, shop_pages, timezone
from agentcake.api import answers, periods, tabs, visits, web
from agentcake.api.visits import AGENT_VERDICT, VERDICT
from agentcake.units import MS_PER_S

SHOP = shop_dom.SHOP
BLOCKERS = ("login_wall", "captcha", "price_changed")  # protocol: the contract's blocker kinds (orders.schema.json)
Facts = namedtuple("Facts", "orders furthest first_t reached_t last_path met")


@answers.view
def view(request):
    range_key = answers.choice(request, "range", periods.range_keys())
    c = config.load_cfg()
    kinds = shop_pages.parts(c)
    if shop_pages.STEPS[-1] not in kinds:
        return answers.ok(empty())
    judging.catch_up()
    start = periods.window(range_key, periods.now_ms(), timezone.chosen(c))[0]
    scope = visits.Scope().between(start).where(f"{VERDICT} IN (?, ?)", *web.COUNTED)
    deadline = time.monotonic() + SHOP["fill_ms"] / MS_PER_S
    con = visits.connect()
    try:
        web.fill(con, scope)  # the page views of tab sessions recorded before cake.js sent page records
        shop_facts.fill(con, [tab for _, tab in _tabs(con, scope)], kinds, deadline)
        with visits.snapshot(con):
            return answers.ok(report(con, scope, kinds))
    finally:
        con.close()


def empty():
    return {"set_up": False, "steps": [], "unread": 0, "totals": {verdict: orders([]) for verdict in web.COUNTED},
            "agents": [], "funnel": [], "blockers": []}


def report(con, scope, kinds):
    steps = [step for step in shop_pages.STEPS if step in kinds]
    sessions = con.execute(f"SELECT v.id, {VERDICT} FROM {visits.SESSIONS} WHERE {scope.sql()} "
                           "ORDER BY v.start_ms DESC, v.id", scope.args).fetchall()
    tabs_of = defaultdict(list)
    for session_id, tab in _tabs(con, scope):
        tabs_of[session_id].append(tab)
    found, missing = shop_facts.stored(con, [tab for listed in tabs_of.values() for tab in listed], kinds)
    pending = _pending(con, scope)
    read = [(session_id, verdict) for session_id, verdict in sessions
            if session_id not in pending and not any(tab in missing for tab in tabs_of[session_id])]
    facts = {session_id: facts_of([(tab, view) for tab in tabs_of[session_id] for view in found[tab]], steps)
             for session_id, _ in read}
    by_verdict = {verdict: [facts[session_id] for session_id, of in read if of == verdict] for verdict in web.COUNTED}
    named = _agents(con, scope)
    return {"set_up": True, "steps": steps, "unread": len(sessions) - len(read),
            "totals": {verdict: orders(group) for verdict, group in by_verdict.items()},
            "agents": agents(named, facts),
            "funnel": [{"step": step, **{verdict: funnel_step(group, steps, index)
                                         for verdict, group in by_verdict.items()}}
                       for index, step in enumerate(steps)],
            "blockers": blockers(con, read, facts, named)}


def _tabs(con, scope):
    """(session id, tab id) of the scope's sessions' tabs with page views: the latest sessions first, each one's tabs
    as they opened."""
    return con.execute(
        f"SELECT v.id, ps.id FROM {visits.SESSIONS} {visits.TABS} WHERE {scope.sql()} AND "
        "EXISTS (SELECT 1 FROM web_paths p WHERE p.session_id = ps.id) ORDER BY v.start_ms DESC, v.id, ps.start_ms, "
        "ps.id", scope.args).fetchall()


def _pending(con, scope):
    """The scope's sessions with a tab whose page views web.fill has not described yet (it describes so many a
    request): until then the tab has none, which would count the session as one that got nowhere."""
    return {session_id for (session_id,) in con.execute(
        f"SELECT DISTINCT v.id FROM {visits.SESSIONS} {visits.TABS} WHERE {scope.sql()} AND pw.entry_t IS NULL",
        scope.args)}


def _agents(con, scope):
    """{session id: [Called]} of the Agent sessions: the agents their tabs name, one per label, named ones first."""
    found = defaultdict(dict)
    for session_id, label, detail in con.execute(
            f"SELECT v.id, {visits.TAB_LABEL}, a.verdict_detail FROM {visits.SESSIONS} {visits.NAMING_TABS} "
            f"WHERE {scope.sql()} AND {visits.IN_AGENT} ORDER BY v.id, a.start_ms, a.id", scope.args):
        found[session_id].setdefault(label, visits.called_of(AGENT_VERDICT, detail))
    return {session_id: sorted(called.values(), key=lambda one: one.name is None)
            for session_id, called in found.items()}


def facts_of(views, steps):
    """Facts of a session from its tabs' (tab id, View): its orders, its furthest step (an index of steps, or -1), when
    its first page view came, when it first viewed each step, the path of its last page view, and {blocker: (time, tab
    id)} of the first time it met each. A change of price is an order's first look's, in whichever of its tabs it came
    (a tab compares only its own pages: shop_facts.py), so a second look at an order in another tab changes nothing; and
    none when another tab first looks at an order, at any time, after the total it was compared with showed: two orders
    whose confirmations each opened in the other's tab compared each with the other's total, whichever tab came first. A
    real change in a session that orders in two tabs can so go unseen; a confirmation of another tab's order opened in a
    tab whose own total differed, with nothing after it, still reads as a change. Each tab's latest first look is found
    in one pass, and the newest one of another tab decides for each view (linear: an upload decides how many orders a
    tab holds)."""
    views = sorted(views, key=lambda item: item[1].t)
    order_step = shop_pages.STEPS[-1]
    latest, first_seen = {}, set()  # each tab's latest first look at an order
    for tab, view in views:
        if view.step == order_step and view.address not in first_seen:
            first_seen.add(view.address)
            latest[tab] = view.t
    newest = sorted(latest.items(), key=lambda item: item[1], reverse=True)
    furthest, reached, met, looked = -1, {}, {}, set()
    for tab, view in views:
        if view.step in steps:
            furthest = max(furthest, steps.index(view.step))
            reached.setdefault(view.step, view.t)
        again = view.step == order_step and view.address in looked
        looked.add(view.address)
        crossed = view.price_t is not None and view.base_t is not None and _ordered_after(newest, tab, view.base_t)
        for kind, at in (("login_wall", view.t if view.wall else None), ("captcha", view.captcha_t),
                         ("price_changed", None if again or crossed else view.price_t)):
            if at is not None and (kind not in met or at < met[kind][0]):
                met[kind] = (at, tab)
    addresses = {view.address for _, view in views if view.step == order_step}
    return Facts(len(addresses), furthest, views[0][1].t if views else None, reached,
                 views[-1][1].path if views else None, met)


def _ordered_after(newest, tab, t):
    """Whether a tab other than tab first looked at an order after t; newest: (tab, its latest first look) of every
    tab, the latest first, so another tab's is the first or the second."""
    other = next((look for other_tab, look in newest if other_tab != tab), None)
    return other is not None and other > t


def orders(group):
    ordered = sum(1 for facts in group if facts.orders)
    return {"sessions": len(group), "ordered": ordered, "orders": sum(facts.orders for facts in group),
            "conversion": ordered / len(group) if group else None}


def agents(named, facts):
    by_label, called = defaultdict(list), {}
    for session_id, listed in named.items():
        if session_id in facts:
            for one in listed:
                by_label[one.label].append(facts[session_id])
                called[one.label] = one
    rows = [{**visits.agent_fields(called[label]), **orders(group)} for label, group in by_label.items()]
    return sorted(rows, key=lambda row: (-row["orders"], -row["sessions"], row["label"]))


def funnel_step(group, steps, index):
    reached = [facts for facts in group if facts.furthest >= index]
    stopped = [facts for facts in group if facts.furthest == index and not facts.orders]
    times = [max(0, min(facts.reached_t[step] for step in steps[index:] if step in facts.reached_t) - facts.first_t)
             for facts in reached]
    paths = Counter(facts.last_path for facts in stopped if facts.last_path)
    return {"reached": len(reached), "median_ms": round(statistics.median(times)) if times else None,
            "stopped": len(stopped),
            "stopped_at": [{"path": path, "sessions": n} for path, n in
                           sorted(paths.items(), key=lambda item: (-item[1], item[0]))[:SHOP["stop_paths"]]]}


def blockers(con, read, facts, named):
    verdict_of = dict(read)
    out = []
    moments = {kind: sorted(((facts[session_id].met[kind], session_id) for session_id in facts
                             if kind in facts[session_id].met), reverse=True) for kind in BLOCKERS}
    shown = {kind: listed[:SHOP["moments_shown"]] for kind, listed in moments.items()}
    parts = tabs.parts(con, sorted({session_id for listed in shown.values() for _, session_id in listed}))
    for kind in BLOCKERS:
        counts = Counter(verdict_of[session_id] for _, session_id in moments[kind])
        out.append({"kind": kind, **{verdict: counts[verdict] for verdict in web.COUNTED},
                    "moments": [moment for moment in (_moment(parts.get(session_id), session_id, at, tab,
                                                              verdict_of[session_id], named.get(session_id))
                                                      for (at, tab), session_id in shown[kind]) if moment]})
    return out


def _moment(listed, session_id, at, tab, verdict, called):
    part = next((part for part in listed or () if part.id == tab), None)
    if part is None:
        return None
    epoch, length = tabs.clock(listed)
    return {"session": session_id, "tab": part.tab, "at_ms": int(min(length, max(0, round(at - epoch)))),
            "verdict": verdict, **visits.session_agent_fields(called[0] if called else None)}
