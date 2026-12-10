"""The JSON API the local pages read, one module per resource like PostHog 1.0's posthog/api/<resource>.py.

The compiled pages (web/dist, served by assets.py) hold no data: each asks for JSON under /api, in the shapes of the
contract in web/src/data/ (types.ts, schema/, fixtures/; the tests check every answer against schema/ with
tests/json_schema.py). Keys are snake_case, times inside a session are whole ms from its start, wall-clock times come
in words, and every answer a view gives that is not 2xx is {"error": "<a sentence the page can show>"} (the
listener's own refusals, a body it cannot frame or a view that failed, are a line of text: server.py). The local
listener (127.0.0.1) serves /api to this computer's own pages only (answers.local_only). With the dashboard at a web
address on (option A, SERVER.md), the dashboard listener serves the same routes but /api/stop and /api/health, behind
its login and its own checks instead (dashboard_server.py), and the login itself.

    overview.py     GET /api/overview?source=&range=                          the dashboard
    sessions.py     GET /api/sessions?verdict=&agent=&source=&range=&cursor=  the session list, one page at a time
    web.py          GET /api/web?range=&intent=                               the dashboard's web analytics
    funnel.py       GET /api/funnel?range=&step=                              the ordered page-path report
    session.py      GET /api/session/<id>                                     one session: verdict, timeline, reasons
                    GET /api/session/<id>/replay?chunk=<n>                    one chunk of its replay (replay.py)
    settings.py     GET and POST /api/settings
    timezones.py    GET /api/timezones                                        the time zones the settings page lists
    onboarding.py   GET /api/setup                                            the home page's ways to connect
    registration.py GET and POST /api/register                                the registration card
    health.py       GET /api/health (doctor, status), GET /healthz (the public listener's health check)
    deletion.py     POST /api/delete                                          a session, a visit's sessions or all data
    stop.py         POST /api/stop                                            `agentcake stop` on Windows
    login.py        GET and POST /api/login, POST /api/logout                 the dashboard at a web address only
    visits.py       which sessions count, the filters, and each session as the lists show it
    reasons.py, actions.py, replay.py, server_half.py    the parts of one session's answer
    coverage.py     the dashboard's words on what counts as a bot
    periods.py      the date ranges, and wall-clock times in words, in AgentCake's timezone (agentcake/timezone.py)
    answers.py      JSON answers, error bodies, and who may ask
"""
