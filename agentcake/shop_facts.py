"""What the orders report (api/orders.py) reads of each tab session, kept in the shop_tabs table: its page views, each
with the shop's page it was and what happened on it.

A page view is PostHog's $pageview (web_time.page_history: each page load and each new path within it; a change of the
query string alone is none). Each keeps:
    t, path        when it began, and its location.pathname; an order page's path is not kept (None): its address
                   names the order, and a path may hold the order's number (/checkout/order-received/7421/)
    step           the shop's page it was (shop_pages.page_type over the settings: product, cart, checkout, order) or
                   None
    address        a view of the order page: the digest (shop_dom.digest) of its address, the path and the query string
                   of the first batch its page sent while it was shown (batches.url: cake.js sends the address it is
                   on; the batches of a page in the order cake.js numbered them), else, for the first view of a tab
                   without batches (cake 0.3.4's), of the tab's own address, else of the path alone (a single-page
                   app's page left before cake.js's next upload, a few seconds); else None. A batch sent in the
                   millisecond the next view began in may still be its (page records keep whole milliseconds, batches
                   their fractions: the path tells). A session places one order for each different address
                   (api/orders.py), so a reload or a second look at one order page is no second order
    captcha_t      when a captcha that asks something first showed on it (shop_dom.py), or None
    wall           1 when it is a sign-in page the visitor was sent to on the way (a login wall): a part of its path
                   is a sign-in word (data/shop.json sign_in: /login, /account/sign-in) and its query names a page of
                   the shop to come back to, as the browser would open it from there: by its path (?redirect=/checkout)
                   or by its web address on the shop's own host, its dot segments taken out (/checkout/../help is
                   /help); else 0
    price_t        the first view of an order page's address whose total differs from the last total the cart or the
                   checkout showed before it, since the tab's last order page (a second look at an order page compares
                   nothing and leaves the next order's comparison as it is): when it began to show that total
                   (shop_dom.py: digests of the amounts, never the amounts); else None
    base_t         with price_t, when the total it was compared with began to show: another order's first look after
                   it, in another tab, makes the comparison none (api/orders.py facts_of); else None
Only what pages showed and the addresses they were at are read, never what a visitor typed. A row keeps the revision of
the tab it was read at (its batch count, when its last upload came and when its replay was deleted to free room,
space.py) and a digest of the shop settings, of what is read (RULES), of the AgentCake version and of the Python that
read it, and is read again when either is no longer so: a tab that is still being recorded or whose replay is gone,
settings that name other pages, or a version that may read pages otherwise. A tab's address and start are read with its
revision, and a row is written only if its tab is still at that revision: a tab that changed meanwhile (an upload, a
deletion, a session made again under its id) is read again.

    fill(con, tabs, kinds, deadline=None) -> how many were left: tabs, the ids of tab sessions in the order to read
        them, those never read first; kinds, shop_pages.parts(); each tab whose row is missing or stale is read and
        stored, until time.monotonic() passes deadline (one is read even then: each call gets on). A tab whose records
        cannot all be read (a copy of the database without its chunk files: a file not there, or a chunk of its page
        records that fails its checks) gets no row and stays unread, to be read once they are back; a replay with a
        chunk that fails its checks is read up to there. A tab that fails to be read otherwise gets no row either,
        is named in one line of the log (no traceback) and is tried again by the next call; the others are read
    stored(con, tabs, kinds) -> ({tab id: [View]}, {tab ids without a row that is up to date}): reads only
    read(con, tab, url, start, kinds) -> [View] of one tab, from its streams and batches
"""
import json
import re
import sys
import time
from collections import defaultdict, namedtuple
from urllib.parse import parse_qsl, urlsplit

from agentcake import __version__, replay_chunks, shop_dom, shop_pages, store, streams, web_time
from agentcake.session_replay import STREAM
from agentcake.wording import error_line, text

SIGN_IN = shop_dom.SHOP["sign_in"]
TOTALS = ("cart", "checkout")  # the pages whose last total the order page's is compared with
ORDER = "order"
View = namedtuple("View", "t path step address captcha_t wall price_t base_t")
# A tab's revision: its batch count, when its last upload came (collect_store sets end_ms on every upload) and when
# its replay was deleted to free room (space.py), from the sessions row `s`
REVISION = ("(SELECT COUNT(*) FROM batches b WHERE b.session_id = s.id) || ' ' || IFNULL(s.end_ms, '') || ' ' || "
            "IFNULL(s.replay_freed_ms, '')")
WRITE = ("INSERT INTO shop_tabs(session_id, revision, shop, views) SELECT s.id, ?, ?, ? FROM sessions s WHERE s.id = ? "
         f"AND {REVISION} = ? ON CONFLICT(session_id) DO UPDATE SET revision = excluded.revision, "
         "shop = excluded.shop, views = excluded.views")
UNREADABLE = (FileNotFoundError, replay_chunks.ChunkError)  # a chunk file not there; one that fails its checks
RULES = 9  # protocol: how read() reads a tab; one more whenever a tab would be read otherwise (its row is read again)
WEB = ("http", "https")  # the schemes of an address on the shop's host that a sign-in page sends back to


def settings_digest(kinds):
    """The digest a row is read with: the shop settings, RULES, the AgentCake version and the Python reading it (one
    Python's json can read records another cannot and leaves out: streams.stored_record)."""
    python = [sys.version_info.major, sys.version_info.minor, sys.get_int_max_str_digits()]
    return shop_dom.digest(json.dumps({"pages": {step: list(parts) for step, parts in kinds.items()},
                                       "rules": RULES, "version": __version__, "python": python}, sort_keys=True))


def _rows(con, ids, key):
    """({tab id: views JSON} of the rows up to date, {tab id: (its revision, address, start) now}, {tab ids that have
    a row})."""
    rows, current = {}, {}
    for part in store.parts(list(ids)):
        marks = ",".join("?" * len(part))
        current.update((tab, (revision, url, start)) for tab, revision, url, start in con.execute(
            f"SELECT s.id, {REVISION}, s.url, s.start_ms FROM sessions s WHERE s.id IN ({marks})", part))
        rows.update((tab, (revision, shop, views)) for tab, revision, shop, views in con.execute(
            f"SELECT session_id, revision, shop, views FROM shop_tabs WHERE session_id IN ({marks})", part))
    fresh = {tab: views for tab, (revision, shop, views) in rows.items()
             if shop == key and tab in current and revision == current[tab][0]}
    return fresh, current, set(rows)


def stored(con, tabs, kinds):
    fresh, _, _ = _rows(con, tabs, settings_digest(kinds))
    return ({tab: [View(*view) for view in json.loads(views)] for tab, views in fresh.items()},
            {tab for tab in tabs if tab not in fresh})


def fill(con, tabs, kinds, deadline=None):
    key = settings_digest(kinds)
    fresh, current, had_row = _rows(con, tabs, key)
    due = [tab for tab in tabs if tab not in fresh and tab in current]
    due.sort(key=lambda tab: tab in had_row)  # never read first: a tab still being recorded waits behind them
    rows, tried = [], 0
    for tab in due:
        if tried and deadline is not None and time.monotonic() > deadline:
            break
        tried += 1
        revision, url, start = current[tab]
        try:
            views = read(con, tab, url, start, kinds)
        except UNREADABLE:
            continue  # no row: it stays unread, and is tried again
        except Exception as error:  # a tab read wrongly must not stop the others or the request: it is tried again too
            print(text("orders_read_skipped", session=tab, error=error_line(error)), file=sys.stderr, flush=True)
            continue
        rows.append((revision, key, json.dumps(views, separators=(",", ":")), tab, revision))
    if rows:
        with store.LOCK:  # a deletion holds it too: a tab deleted or changed meanwhile gets no row
            con.executemany(WRITE, rows)
            con.commit()
    return len(due) - tried


def read(con, tab, url, start, kinds):
    history = web_time.page_history(con, tab, url, start, with_page=True)
    steps = [shop_pages.page_type(path, kinds) for _, path, _ in history]
    addresses = _addresses(web_time.batch_rows(con, tab), history, url)
    last_order = max((index for index, step in enumerate(steps) if step == ORDER), default=-1)
    wanted = [index for index, step in enumerate(steps[:last_order + 1]) if step in TOTALS + (ORDER,)]
    shown = shop_dom.read(_replay(con, tab), [t for t, _, _ in history], wanted, [page for _, _, page in history])
    host = _host(url)
    out, before, before_t, seen = [], None, None, set()
    for (t, path, _), step, (address_path, query), facts in zip(history, steps, addresses, shown):
        price_t = base_t = None
        address = shop_dom.digest(address_path + (f"?{query}" if query else "")) if step == ORDER else None
        if step in TOTALS and facts.last_total:
            before, before_t = facts.last_total, facts.last_t
        elif step == ORDER and address not in seen:  # a second look at an order: nothing compared, nothing used up
            if facts.last_total and before and facts.last_total != before:
                price_t, base_t = facts.last_t, before_t
            before = before_t = None
            seen.add(address)
        wall = int(_sign_in(path) and _names_step(query, kinds, host))
        out.append(View(t, None if step == ORDER else path, step, address, facts.captcha_t, wall, price_t, base_t))
    return out


def _replay(con, tab):
    """(time, event text, page view) of the tab's replay, read up to a chunk that fails its checks: what came before is
    read, and a view begun after its last event takes no total from the page before (shop_dom.py), so a replay cut
    short makes no change of price after the cut. A file not there (a copy of the database without its replay files)
    leaves the whole tab unread (fill())."""
    try:
        for ts, text, _, page in streams.stored_lines(con, tab, STREAM, with_page=True):
            yield ts, text, page
    except replay_chunks.ChunkError:
        return


def _addresses(rows, history, url=None):
    """(path, query) of each (time, path, page view) view: those of the first batch of its page view, in the order
    cake.js numbered them, sent from its start until that page view's next view began, that was at its path; else,
    for the first view of a tab without batches (cake 0.3.4's), those of the tab's address url when it is at that path
    (a tab with batches has the address of the first that came, which may be a later view's); else its path and no
    query. Each page view's batches are walked once."""
    sent = defaultdict(list)
    for page, address, t in rows:
        if isinstance(address, str) and t is not None:
            sent[page].append((t, address))
    for batches in sent.values():
        batches.sort(key=lambda batch: batch[0])  # a stable sort: batches sent at one time stay in cake.js's order
    ends, following = [None] * len(history), {}
    for index in range(len(history) - 1, -1, -1):
        t, _, page = history[index]
        ends[index], following[page] = following.get(page), t
    out, at = [], defaultdict(int)
    for index, (t, path, page) in enumerate(history):
        batches, end = sent.get(page, ()), ends[index]
        while at[page] < len(batches) and batches[at[page]][0] < t:
            at[page] += 1
        found, scan = None, at[page]
        while found is None and scan < len(batches) and (end is None or int(batches[scan][0]) <= end):  # its ms
            parts = _split(batches[scan][1])
            if parts is not None and parts.path == path:
                found = (path, parts.query)
            scan += 1
        if found is None and index == 0 and not sent:
            parts = _split(url) if isinstance(url, str) else None
            found = (path, parts.query) if parts is not None and parts.path == path else None
        out.append(found or (path, ""))
    return out


def _split(address):
    try:
        return urlsplit(address)
    except ValueError:
        return None


def _host(url):
    """The host of a tab's address (lowercase), or None."""
    parts = _split(url) if isinstance(url, str) else None
    return parts.hostname if parts is not None else None


def _sign_in(path):
    """Whether a part of the path is a sign-in word (an extension after it allowed: /login.php)."""
    return any(part.rsplit(".", 1)[0] in SIGN_IN["words"] for part in path.lower().split("/") if part)


def _names_step(query, kinds, host):
    """Whether a value of the query string is a page of the shop to come back to (_return_path); a sign-in that sends
    the visitor on to another site is none."""
    for _, value in parse_qsl(query):
        path = _return_path(value, host)
        if path and shop_pages.page_type(path, kinds):
            return True
    return False


def _return_path(value, host):
    """The path a sign-in page's query value sends the visitor back to on the shop's host (host), as the browser opens
    it from that page: a path (/checkout), or a web address on that host, written whole or without its scheme
    (//shop.example/checkout); tabs and line breaks are dropped, a backslash is a slash and extra slashes before the
    host are none, as a browser reads them, and the path is written as the browser writes it (shop_pages.opened). Else
    None: another host, another scheme (file:), or not an address."""
    value = re.sub(r"[\t\n\r]", "", value.strip()).replace("\\", "/")
    if value.startswith("/") and not value.startswith("//"):
        parts = _split(value)
        return shop_pages.opened(_resolved(parts.path)) if parts is not None else None
    value = re.sub(r"^((?:https?:)?)/{2,}", lambda found: (found[1] or "https:") + "//", value, flags=re.IGNORECASE)
    parts = _split(value) if "://" in value else None
    if parts is None or parts.scheme.lower() not in WEB or host is None or parts.hostname != host or not _opens(parts):
        return None
    return shop_pages.opened(_resolved(parts.path))


def _opens(parts):
    """Whether a browser can open an address of these parts as to its port (none, or a number it takes)."""
    try:
        parts.port
    except ValueError:  # not a number, or out of range: the browser refuses the address
        return False
    return True


def _resolved(path):
    """A path with its dot segments taken out, as a browser opens it (the URL standard's path parsing: %2e is a dot)."""
    out, segments = [], path.split("/")[1:]
    for index, segment in enumerate(segments):
        kind = segment.lower().replace("%2e", ".")
        if kind == "..":
            out = out[:-1]
        elif kind != ".":
            out.append(segment)
            continue
        if index == len(segments) - 1:
            out.append("")  # /checkout/.. is /, a folder: its path ends with a slash
    return "/" + "/".join(out)
