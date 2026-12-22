"""The ordered page-path report on the dashboard.

A visit advances through the chosen paths in time order, even when its views are in different tabs. Each step
counts the visit once, using the same eligible tabs and merged verdict as the dashboard's Paths table. The first step
counts every visit the Paths table counts at its path, also one whose records this Python can no longer read (an
AgentCake before 0.6.5 stored them with zstd; lzma, on a Python built without it); the later ones follow its page
history from a view of the first step, and the answer says how many of the first step's visits cannot be followed so
(unreadable: one of their tabs has page records in such a codec), so its conversions can be read for what they are.

A step's path is matched as the browser writes it (shop_pages.opened), and the answer names it as it was asked for:
/café, as the address bar shows it, is the /caf%C3%A9 a page view's path holds.
"""
from heapq import merge
from http import HTTPStatus
from itertools import groupby
from operator import itemgetter

from agentcake import config, judging, shop_pages, streams, timezone, web_time
from agentcake.api import answers, periods, visits, web

MIN_STEPS = 2  # protocol: the report compares at least two steps


@answers.view
def view(request):
    range_key = answers.choice(request, "range", periods.range_keys())
    steps = request.query.get("step", [])
    if len(steps) < MIN_STEPS or any(not step.startswith("/") or "?" in step or "#" in step for step in steps):
        return answers.error(HTTPStatus.BAD_REQUEST, "bad_funnel_steps")
    judging.catch_up()
    start = periods.window(range_key, periods.now_ms(), timezone.chosen(config.load_cfg()))[0]
    scope = visits.Scope().between(start)
    con = visits.connect()
    try:
        web.fill(con, scope)
        with visits.snapshot(con):
            return answers.ok(report(con, scope, steps))
    finally:
        con.close()


def report(con, scope, steps):
    """{"steps": counts by step and verdict, "unreadable": how many of the first step's visits cannot be followed}
    (see the module docstring); a view can advance the visit by at most one step."""
    counts = [{"path": path, **dict.fromkeys(web.COUNTED, 0)} for path in steps]
    paths = [shop_pages.opened(path) for path in steps]
    unreadable = 0
    candidates = web.visiting(scope, paths[0])
    for (_, verdict), tabs in groupby(_tabs(con, candidates), key=itemgetter(0, 1)):
        tabs = list(tabs)
        counts[0][verdict] += 1  # a view of the first step, as the Paths table counts it (see the module docstring)
        unreadable += any(streams.unreadable(con, tab, web_time.SIGNALS) for _, _, tab, _, _ in tabs)
        histories = [web_time.page_history(con, tab, url, start, skip_missing=True)  # what can be read: a copy too
                     for _, _, tab, url, start in tabs]
        step = 0
        for _, path in merge(*histories, key=itemgetter(0)):
            if path == paths[step]:
                if step:
                    counts[step][verdict] += 1
                step += 1
                if step == len(steps):
                    break
    return {"steps": counts, "unreadable": unreadable}


def _tabs(con, candidates):
    """Only read history for visits with a view of the first step, and tabs that have any counted page views.

    Page views at the same time follow the tabs' start times and IDs.
    """
    return con.execute(
        f"WITH candidates AS (SELECT v.id, v.alone, {visits.VERDICT} AS verdict "
        f"FROM {visits.SESSIONS} WHERE {candidates.sql()}) "
        f"SELECT v.id, v.verdict, ps.id, ps.url, ps.start_ms FROM candidates v {visits.TABS} "
        "WHERE EXISTS (SELECT 1 FROM web_paths p WHERE p.session_id = ps.id) ORDER BY v.id, ps.start_ms, ps.id",
        candidates.args)
