"""POST /api/stop: ends the running AgentCake as SIGTERM does (serve_stop.stop_serving), for `agentcake stop` on
Windows, where no signal can ask a process to end (daemon.py says why). `jupyter server stop` asks its server the same
way (POST /api/shutdown), and Syncthing has POST /rest/system/shutdown.

The body names the process to stop: {"pid": <id>}, the id in cake.pid. When it is this process's, the answer is
{"pid": <id>} (200) and serve() ends once it is out: its listeners, its upkeep and its update checks, as on SIGTERM
(serve_stop.stop_serving waits for the thread that answers). Another id
is refused (409) and nothing stops: the pid file names another process (the server it named has ended and its id
passed to another program, or another AgentCake answers on this port), and stop must never end a process its pid file
does not name. Only the local listener has this route (routes.py), and only this computer's own pages, or a program
on this computer such as `agentcake stop`, may post its JSON (answers.view, answers.json_object), as /api/delete.
"""
import os
import threading
from http import HTTPStatus

from agentcake.api import answers

ROUTE = "/api/stop"
_ENDS = []  # what ends serve() in this process, which serve() names (when_asked)


def when_asked(end):
    """end(answering): what ends serve(), once answering, the thread that answers the request, has sent its answer.
    Until serve() names it, nothing serves here to be stopped, and a request gets 503."""
    _ENDS[:] = [end]


@answers.view
def view(request):
    body = answers.json_object(request)
    pid = body.get("pid")
    if set(body) != {"pid"} or type(pid) is not int:  # true and 1.0 are no process id
        return answers.error(HTTPStatus.BAD_REQUEST, "stop_bad_body")
    if pid != os.getpid():
        return answers.error(HTTPStatus.CONFLICT, "stop_other_process", pid=os.getpid())
    if not _ENDS:
        return answers.error(HTTPStatus.SERVICE_UNAVAILABLE, "stop_not_serving")
    _ENDS[0](threading.current_thread())  # serve() ends once this thread has sent the answer below
    return answers.ok({"pid": pid})
