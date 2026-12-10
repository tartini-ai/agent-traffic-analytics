"""`doctor` on a server, lines 5 and 6: the self-check upload, sent the way a visitor's browser sends one, and the
visitor address AgentCake saw for it. Moved from doctor_public.py as it was (0.6.5: that module had reached its
400-line limit); doctor_public.py calls it.

    send_self_check(c, health, net, url, origin) -> Upload, or None when AgentCake did not answer on 127.0.0.1, or
                                                    was busy (below)
    upload_lines(c, upload, path) -> the self-check's lines and the visitor address's line, [(name, verdict, info)]

The self-check never counts as a visit: it goes to collect on 127.0.0.1 first, where a visit may mark itself a test, and
its session keeps that mark (collect_store keeps is_test from a session's first upload); on the public listener no visit
can. That registration connects within http_timeout_s, as for any local page, and once connected waits for the answer up
to data/doctor.json's register_wait_s: an upload waits while a session is judged (store.LOCK), which on a small server
after an upgrade, when every session is judged anew, can take longer than http_timeout_s. The self-check upload reads
its answer for as long (connecting and the TLS handshake wait public_timeout_s): AgentCake answers it once the judgement
under way is over. Something in front may give up first (a 5xx), an answer may fail (none once the request went out),
and a relay may answer before it sends the upload on (a 2xx): if the upload has not arrived, doctor sends this
computer's AgentCake another self-check upload, of a session of its own, and once it is taken (AgentCake is no longer
busy), looks again. AgentCake busy (after a 5xx or none, it kept the self-check upload only after the answer came back,
by the order of cake.db's requests; or it did not take the other upload within register_wait_s): send_self_check is
None, as when it does not answer, and the lines say so, never that the route fails; a route that fails while
AgentCake is free still fails, after a local upload taken at once. What arrived is read from
cake.db's requests table, read-only; after an answer of success or none, for up to data/doctor.json's arrival_wait_s, as
a relay may answer before it sends the upload on. An upload that arrived is judged by its headers even when its answer
failed. A check that finds several problems (changed headers, an answer cake.js sends the upload again on, a made-up
X-Cake-JA4 taken) says each on a line of its own, under the check's name: each line is at most 5 sentences and 54 words
as doctor prints it (tests/test_doctor_line_length.py).
"""
import http.client
import json
import os
import sqlite3
import time
from collections import namedtuple
from http import HTTPStatus
from urllib.parse import urlsplit

from agentcake import doctor_platforms, netfacts, paths
from agentcake.address_check import CDN
from agentcake.config import base_url
from agentcake.datafiles import load, sizes
from agentcake.doctor_lines import SKIP, WARN, bounded, said, skipped
from agentcake.doctor_net import DEFAULT_PORTS, exchange, user_agent
from agentcake.doctor_platforms import fix_values
from agentcake.ping import selfcheck_upload
from agentcake.site_setup import COLLECT_PATH
from agentcake.wording import text

COMPARED = ("Accept-Language", "User-Agent", "Host")  # what platforms remove or replace, and the judging reads
# The header changes of a line are each a sentence of its own: each ends with its full stop.
BETWEEN_SENTENCES = " "
# The self-check's two lines: doctor_public.py skips both when a line they need failed.
UPLOAD_LINES = ("doctor_public_upload", "doctor_public_address")
Upload = namedtuple("Upload", "url sent exchange arrival")  # sent: lower-case names; arrival: collect's facts, or None


def send_self_check(c, health, net, url, origin):
    """The Upload of one self-check through url; None when AgentCake did not answer on 127.0.0.1 or did not take it
    there, where it is registered first (the module docstring)."""
    if not health:
        return None
    session_id, body = selfcheck_upload(c, origin)
    if not register(c, body):
        return None
    doctor = load("data/doctor.json")
    sent = dict(doctor["upload_request"], origin=origin, **{"user-agent": user_agent(),
                                                            made_up_header().lower(): made_up_value()})
    answer = exchange(net, url, "POST", sent, body, doctor["public_timeout_s"], cut_body=True,
                      read_s=doctor["register_wait_s"])
    answered = last_request()  # an upload request kept after it came after the answer
    arrival = awaited_arrival(session_id, answer)
    if arrival is None and (gave_up(answer) or may_follow(answer)):
        if not register(c, selfcheck_upload(c, origin)[1]):  # taken once the judgement under way is over
            return None
        arrival = awaited_arrival(session_id, answer, follows=True)
    if arrival is not None and gave_up(answer) and last_request(session_id) > answered:  # kept after the answer came
        return None
    return Upload(url, dict(sent, host=urlsplit(url).netloc), answer, arrival)


def gave_up(upload):
    """Whether the self-check upload got no answer of AgentCake's own, which a busy AgentCake explains: a 5xx from
    something in front, or none once the request went out (an error of the name, the connection or the TLS handshake
    comes before it)."""
    answer = upload.answer
    return upload.sent if answer is None else answer.status >= HTTPStatus.INTERNAL_SERVER_ERROR


def awaited_arrival(session_id, upload, clock=time.monotonic, pause=time.sleep, follows=None):
    """The facts collect kept of the self-check upload, or None. While the upload may still be on its way
    (may_follow(upload), its exchange; follows: in place of it), cake.db is read again every data/doctor.json
    arrival_poll_s until arrival_wait_s have passed, and no longer. clock and pause: time's, or a test's."""
    doctor = load("data/doctor.json")
    deadline = clock() + (doctor["arrival_wait_s"] if (may_follow(upload) if follows is None else follows) else 0)
    while True:
        arrived = arrivals(session_id)[1:]  # the first is the registration
        left = deadline - clock()
        if arrived or left <= 0:
            return arrived[-1] if arrived else None
        pause(min(doctor["arrival_poll_s"], left))


def may_follow(upload):
    """Whether the upload may still reach AgentCake after its exchange: after a success (2xx), as a relay may answer
    before it sends the upload on; after a gateway timeout, a proxy that gave up waiting while AgentCake may still be
    writing it; after no answer once the request went out, as what forwards it may still be at it. Any other answer
    is what something in front made for AgentCake; an error of the name, the connection or the TLS handshake comes
    before the request goes out (the exchange's sent says which, not the error's class)."""
    answer = upload.answer
    if answer is None:
        return upload.sent
    return (HTTPStatus.OK <= answer.status < HTTPStatus.MULTIPLE_CHOICES  # protocol: HTTP's 2xx
            or answer.status == HTTPStatus.GATEWAY_TIMEOUT)


def register(c, body):
    """Whether this computer's AgentCake took the self-check's registration (the module docstring): connected within
    http_timeout_s, answered 204 within register_wait_s. Plain HTTP to 127.0.0.1: no proxy."""
    local = urlsplit(base_url(c))
    connection = http.client.HTTPConnection(local.hostname, local.port, timeout=c["http_timeout_s"])
    try:
        connection.connect()
        connection.sock.settimeout(load("data/doctor.json")["register_wait_s"])
        connection.request("POST", COLLECT_PATH, body, {"User-Agent": user_agent()})
        return connection.getresponse().status == HTTPStatus.NO_CONTENT
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def arrivals(session_id):
    """The facts collect kept of each upload request of the session, oldest first (cake.db, read-only)."""
    return [json.loads(facts) for (facts,) in _requests(session_id, "facts")]


def last_request(session_id=None):
    """The rowid of the last upload request collect kept (of the session), 0 for none: one kept later has a greater
    one (SQLite gives a new row the largest rowid plus one, and collect answers only once it committed)."""
    kept = _requests(session_id, "MAX(rowid)", where="" if session_id is None else "session_id=?")
    return (kept[0][0] if kept else None) or 0


def _requests(session_id, column, where="session_id=?"):
    database = paths.db_file()
    if not os.path.exists(database):
        return []
    con = sqlite3.connect(paths.sqlite_uri(database, "mode=ro"), uri=True)
    try:
        return con.execute(f"SELECT {column} FROM requests {'WHERE ' + where if where else ''} ORDER BY rowid",
                           (session_id,) if where else ()).fetchall()
    finally:
        con.close()


def made_up_header():
    return netfacts.lb_headers()["ja4"]


def made_up_value():
    return load("data/doctor.json")["made_up_ja4"]


def upload_lines(c, upload, path):
    """The self-check's lines and the visitor address's line."""
    name = text("doctor_public_upload")
    if upload is None:
        return skipped(UPLOAD_LINES, text("doctor_public_why_local"))
    values = fix_values(c, upload.url)
    answer, not_arrived = upload.exchange.answer, skipped(("doctor_public_address",), text("doctor_public_why_upload"))
    if answer is None and upload.arrival is None:
        return [(name, False, text("doctor_public_upload_failed", url=upload.url,
                                   error=said(upload.exchange.error)))] + not_arrived
    found = doctor_platforms.identify(answer.headers if answer else [], (upload.arrival or {}).get("names", ()))
    through = text("doctor_public_through", platforms=doctor_platforms.names(found)) if found else ""
    if upload.arrival is None and may_follow(upload.exchange):  # doctor waited: late, or another server
        return [(name, False, text("doctor_public_upload_lost", url=upload.url, status=answer.status, through=through,
                                   seconds=load("data/doctor.json")["arrival_wait_s"], **values))] + not_arrived
    if upload.arrival is None:  # something in front answered for AgentCake: its path rule, or a platform's own refusal
        fix = doctor_platforms.status_fix(found, answer.status, **values)
        return [(name, False, text("doctor_public_upload_status", url=upload.url, status=answer.status,
                                   through=through, fix=fix))] + not_arrived
    return arrival_checks(c, upload, found, through, path, values) + [
        address_check(c, upload.arrival, found, path, values)]


def arrival_checks(c, upload, found, through, path, values):
    """The self-check's line when the upload arrived, or a line for each problem."""
    changed = changed_headers(upload.sent, upload.arrival, urlsplit(upload.url).scheme)
    changes = [text("doctor_public_removed", header=name) if value is None
               else text("doctor_public_replaced", header=name, value=shown(name, value)) for name, value in changed]
    fix = doctor_platforms.headers_fix(found, dict(changed), path=path, **values)
    problems = [text("doctor_public_upload_changed", changes=BETWEEN_SENTENCES.join(changes), through=through,
                     fix=fix)] if changes else []
    answer = upload.exchange.answer
    if answer is None:  # AgentCake kept it, but its answer failed: cake.js keeps the batch and sends it again
        problems.append(text("doctor_public_upload_unanswered", url=upload.url, through=through,
                             error=said(upload.exchange.error)))
    elif sent_again(answer.status):  # AgentCake kept it, but something in front answered for it (gave up waiting)
        problems.append(text("doctor_public_upload_retried", url=upload.url, status=answer.status, through=through))
    if c.get("trust_lb") and upload.arrival.get("ja4") == made_up_value()[:sizes()["max_chars"]["ja4"]]:
        fix = doctor_platforms.made_up_fix(found, path, header=made_up_header(), **values)
        problems.append(text("doctor_public_made_up", header=made_up_header(), fix=fix))
    if problems:
        return [(text("doctor_public_upload"), False, problem) for problem in problems]
    return [(text("doctor_public_upload"), True, text("doctor_public_upload_info", url=upload.url,
                                                      origin=upload.sent["origin"], through=through))]


def shown(name, value):
    """What came in place of a header, as the line says it: within data/doctor.json's shown_chars for that header and
    shown_words (doctor_lines.bounded)."""
    doctor = load("data/doctor.json")
    return bounded(value, doctor["shown_words"], doctor["shown_chars"].get(name))


def sent_again(status):
    """Whether cake.js sends an upload again after an answer with this status (data/cakejs.json retry_statuses)."""
    return status in load("data/cakejs.json")["script"]["batch"]["retry_statuses"]


def changed_headers(sent, arrival, scheme):
    """Each of COMPARED that did not reach AgentCake as sent: (its name, what came instead, or None when removed);
    [] when all came as sent. A header that came twice came changed when one of its fields is not what was sent: the
    judging reads the first field in one place (env_signals) and the last in another (collect_store, the comparison
    with the page's token). Of several fields not as sent, the one named is one no platform sends in place of the
    browser's (doctor_platforms.own_values), when there is one."""
    came = {}
    for name, value in arrival.get("headers", ()):
        came.setdefault(name.lower(), []).append(value)
    changed = []
    for name in COMPARED:
        values = came.get(name.lower(), [])
        others = [value for value in values if not same_value(name.lower(), sent[name.lower()], value, scheme)]
        if not values or others:  # of several such fields, one no platform sends of its own, so order says nothing
            own = doctor_platforms.own_values(name)
            changed.append((name, next((value for value in others if value not in own), others[0] if others else None)))
    return changed


def same_value(name, sent, came, scheme):
    """Whether a header came as it was sent: as collect keeps it (cut, data/netfacts.json); Host also by name and port,
    and a Host that collect kept cut short came as sent when it is the one sent, cut as collect cuts it."""
    limit = load("data/netfacts.json")["keep_values"].get(name)
    kept = sent[:sizes()["max_chars"][limit]] if limit else sent
    if name == "host":
        return came == kept or host_and_port(sent, scheme) == host_and_port(came, scheme)
    return came == kept


def host_and_port(value, scheme):
    try:
        parts = urlsplit("//" + value)
        return (parts.hostname or "").rstrip("."), parts.port or DEFAULT_PORTS[scheme]
    except ValueError:  # a port that is no number
        return value, None


def address_check(c, arrival, found, path, values):
    name = text("doctor_public_address")
    if not c.get("trust_lb"):
        if path:
            return name, SKIP, text("doctor_public_address_off_path")
        return name, WARN, text("doctor_public_address_off", launcher=paths.launcher())
    if "ip_hash" not in arrival:  # collect hashes an address only when one came (collect_store.py)
        key = (doctor_platforms.HOPS_ADDRESS_FIX if values.get("hops")  # the header is not what is read then
               else "doctor_public_address_none_fix_path" if path else "doctor_public_address_none_fix")
        fix = text(key, **values)
        return name, WARN, text("doctor_public_address_none", fix=fix)
    kind = arrival.get("ip_class")
    if kind == CDN:
        platform = doctor_platforms.by_range(arrival.get(CDN))
        fix = doctor_platforms.address_fix([platform] if platform else found, path, **values)
        return name, False, text("doctor_public_address_cdn", cdn=arrival.get(CDN), fix=fix)
    label = arrival.get(kind) if kind else None
    kind_words = text("doctor_public_address_cloud", label=label) if label else text("doctor_public_address_unlisted")
    return name, True, text("doctor_public_address_info", kind=kind_words)
