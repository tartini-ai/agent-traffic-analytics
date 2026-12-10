"""The URL tables of the three listeners, like PostHog 1.0's posthog/urls.py: which view answers which path.

LOCAL is the local page on 127.0.0.1: the compiled pages (/ and their files), the JSON API they read (/api),
cake.js, the replay player's files, collect and /edge (0.4.0 removed the demo shop that was served at /demo). PUBLIC is
server mode's public listener (paths below path_prefix): only the page script, collect, /edge and a health check; the
local page is never served there. /edge takes a web server's log records signed with the server half's secret
(edge_api.py) on both. DASHBOARD is the dashboard at a web address (option A, SERVER.md), the listener Caddy passes
https://agentcake.<domain> to (dashboard_server.py): the local page's API but /api/stop and /api/health, and the login
(api/login.py), each route marked with whether it needs a login, and the settings page's change of password (with a
login). Only logging in and out, setting up the account (api/login.py sign_up) and the pages' own files are open (logging out empties the cookie of a login that has ended too): the compiled pages, which hold no data and are open
source, and the replay player's files (assets.player_file); never collect, /edge or the page script. An /api route added to LOCAL is on DASHBOARD with a login by itself, and
tests/test_dashboard_server.py asks every route that needs one without one, and holds the open ones to that list.
route_for() and resolve() take the first route that matches, so the compiled pages' catch-all comes last; no match is
404.
"""
from collections import namedtuple

from agentcake import assets, collect, edge_api
from agentcake.api import (answers, deletion, funnel, health, login, onboarding, overview, registration, session,
                           sessions, settings, stop, timezones, web)

Route = namedtuple("Route", "method path view is_prefix")
DashboardRoute = namedtuple("DashboardRoute", "method path view is_prefix login")
COLLECT = "/collect"  # the only path another origin may post to: server.py answers it with CORS on both listeners
API = "/api/"  # where the JSON API the pages read begins (api/__init__.py)
HEALTH = "/api/health"  # not on DASHBOARD: it names the process and the data folder (api/health.py)


def path(method, p, view):
    return Route(method, p, view, False)


def prefix(method, p, view):
    """Every path that starts with p, e.g. /api/session/<session id>."""
    return Route(method, p, view, True)


LOCAL = [
    path("GET", "/", assets.local_pages),
    path("GET", "/api/overview", overview.view),
    path("GET", "/api/web", web.view),
    path("GET", "/api/funnel", funnel.view),
    path("GET", "/api/sessions", sessions.view),
    prefix("GET", "/api/session/", session.view),
    path("GET", "/api/settings", settings.view),
    path("POST", "/api/settings", settings.save),
    path("GET", "/api/timezones", timezones.view),
    path("GET", "/api/setup", onboarding.view),
    path("GET", HEALTH, health.view),
    path("POST", "/api/delete", deletion.view),  # never on PUBLIC
    path("POST", stop.ROUTE, stop.view),  # never on PUBLIC
    path("GET", "/api/register", registration.view),
    path("POST", "/api/register", registration.press),  # never on PUBLIC
    prefix("GET", API, answers.no_route),
    prefix("POST", API, answers.no_route),
    path("GET", "/c.js", assets.cake_js),
    path("GET", "/cake.js", assets.cake_js),
    prefix("GET", "/static/", assets.static_file),
    path("POST", COLLECT, collect.from_local),
    path("POST", edge_api.ROUTE, edge_api.receive),
    prefix("GET", "/", assets.web_file),
]

PUBLIC = [
    path("GET", "/healthz", health.healthz),
    path("GET", "/c.js", assets.cake_js),
    path("GET", "/cake.js", assets.cake_js),
    path("POST", COLLECT, collect.from_public),
    path("POST", edge_api.ROUTE, edge_api.receive),
]


def logged_in(route):
    """A dashboard route that answers only a request with a login (dashboard_server.py answers 401 first)."""
    return DashboardRoute(*route, True)


def open_to_all(route):
    """A dashboard route that answers without a login: the login itself, the account's sign-up, and the pages' own
    files."""
    return DashboardRoute(*route, False)


DASHBOARD = [
    open_to_all(path("GET", "/api/login", login.status)),
    open_to_all(path("POST", "/api/login", login.log_in)),
    open_to_all(path("POST", "/api/logout", login.log_out)),
    open_to_all(path("POST", "/api/signup", login.sign_up)),  # the account: never on LOCAL or PUBLIC
    logged_in(path("POST", "/api/password", login.change_password)),  # Settings' "Change password": DASHBOARD only
    *[logged_in(route) for route in LOCAL if route.path.startswith(API) and route.path not in (stop.ROUTE, HEALTH)],
    open_to_all(path("GET", "/", assets.local_pages)),
    open_to_all(prefix("GET", "/static/", assets.player_file)),
    open_to_all(prefix("GET", "/", assets.web_file)),
]


def route_for(routes, method, p):
    """The first route of the table for this method and path, or None (p is None for a path outside the public
    listener's prefix)."""
    if p is None:
        return None
    for r in routes:
        if r.method == method and (p.startswith(r.path) if r.is_prefix else p == r.path):
            return r
    return None


def resolve(routes, method, p):
    """The view for this method and path, or None."""
    r = route_for(routes, method, p)
    return r.view if r else None
