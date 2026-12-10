"""POST /api/delete: deletes in this process (delete.py) and answers what was deleted, as delete.delete_sessions()
returns it. {"visit": "<id>"} is the replay page's Delete session: exactly the visit that id names (a visit's id, or
one of its tab sessions'), every tab session of it. {"sessions": ["<id>", ...]} deletes each visit an id names, with
the sessions the collector cut from a tab id (`agentcake delete` uses it while cake runs). {"all": true} is the settings
page's "Delete all data" (after its Dialog): every session in the database, each as thoroughly as one, and every
deletion the database still keeps (one a backup or cake.log stopped: pressing Delete again finishes it, even with no
session left); with none of either it answers {"sessions": []}. A backup or cake.log that could not be cleaned is in
the answer (200: the database is done), and running the same deletion again finishes it; a folder of replay files that
could not be listed stops it with that error alone (500), the database, backups and log done all the same. `agentcake delete` adds the
id of the process whose health it checked ({"sessions": [...], "pid": <id>}): another process's id is refused (409)
and nothing is deleted, as another folder's cake may have taken the port since that check (the pages send no pid, and
a release before 0.6.5 ignores one). A pid that is no whole number is refused (400). The public listener never has it
(routes.py). On the local listener only this computer's own pages, or a program on this computer such as
`agentcake delete` (no Origin), may post its JSON (answers.local_only, answers.json_object); on the dashboard at a
web address only its own page, logged in (dashboard_server.py).
"""
import os
import sqlite3
from http import HTTPStatus

from agentcake import delete, delete_rows, store
from agentcake.api import answers
from agentcake.wording import text


@answers.view
def view(request):
    body = answers.json_object(request)
    asked = _asked(body)
    if asked is None:
        return answers.error_text(HTTPStatus.BAD_REQUEST, text("delete_api_bad_body"))
    if body.get("pid", os.getpid()) != os.getpid():  # the process `agentcake delete` checked is another
        return answers.error(HTTPStatus.CONFLICT, "delete_other_process", pid=os.getpid())
    ids, exact = asked
    if not ids:
        return answers.ok({"sessions": []})
    try:
        result = delete.delete_sessions(ids, exact=exact)
    except delete.WipeRefused as e:
        return answers.error_text(HTTPStatus.CONFLICT, str(e))
    except (OSError, sqlite3.Error) as e:
        return answers.error_text(HTTPStatus.INTERNAL_SERVER_ERROR, str(e))
    return answers.ok(result)


def _asked(body):
    """(ids, exact) a body names: one visit, its list (with the pid of the process asked, or none), or every session's
    for {"all": true}; None for anything else."""
    if "visit" in body:
        return ([body["visit"]], True) if set(body) == {"visit"} and delete.valid_id(body["visit"]) else None
    if "all" in body:  # true itself: 1 and 1.0 equal True in Python, and {"all": 1} is no request a page sends
        return (_every_session(), False) if set(body) == {"all"} and body["all"] is True else None
    if "pid" in body and type(body["pid"]) is not int:  # true and 1.0 are no process id
        return None
    ids = body.get("sessions")
    return (ids, False) if isinstance(ids, list) and ids and all(delete.valid_id(i) for i in ids) else None


def _every_session():
    """Every session's id, oldest first, then a tab session each deletion the database still keeps took (deleting it
    again finishes that deletion: delete_rows.kept_ids)."""
    con = store.db()
    try:
        ids = [sid for (sid,) in con.execute("SELECT id FROM sessions ORDER BY start_ms")]
        return [sid for sid in dict.fromkeys(ids + delete_rows.kept_ids(con)) if delete.valid_id(sid)]
    finally:
        con.close()
