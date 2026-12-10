"""Rule 0 of verdict.py, exclusion: what of a session is no visit yet, and so what no layer reads.

A page requested as a prefetch or prerender (its request's Sec-Purpose) keeps its page half, but its server half is not
used; and so it is when the page itself says so (prerendered, or delivered from a prefetch: agentcake/evidence.py's
in_advance, given only to a page with server data, a token or a log line) and its request does not, as when a server in
front or a log filter deleted the header; and so it is when the page's own reports disagree on a prefetch (in_advance
"unsure"), under a reason that says they disagree. A page prerendered and never shown is left out; a session with no
page left
is no visit (verdict.py's "excluded"). Each such page gets a reason, and the environment hits keep only the pages that
count: a hit that held on such a page as well as on one that counts quotes the value it matched on the first one that
counts (env_rules.Hit's values), never a page left out.

    exclusion(pages, settings) -> (pages left out, pages whose server half is not used, reasons)
    usable_hits(hits, dropped, no_server) -> the environment hits that still hold on a page that counts

pages: the evidence's pages (verdict.py's docstring), whose indexes are env_signals' and so the hits'; settings:
data/verdict.json, whose exclude.sec_purpose lists the Sec-Purpose tokens of a request made in advance.
"""
import dataclasses

from agentcake.detect.interception import UNSURE
from agentcake.detect.verdict_text import reason

SERVER, PAGE = "server", "page"  # where a reason's evidence was read (verdict_text.py), and the half a hit reads


def _purpose(sec_purpose, settings):
    """The Sec-Purpose token that makes a page no visit yet ("prefetch;prerender" is a prerender), or None."""
    tokens = {token.strip().lower() for part in (sec_purpose or "").split(",") for token in part.split(";")}
    found = [token for token in settings["exclude"]["sec_purpose"] if token in tokens]
    return found[-1] if found else None


def exclusion(pages, settings):
    """(pages left out, pages whose server half is not used, reasons): page indexes, as the hits count them."""
    dropped, no_server, reasons = set(), set(), []
    for index, page in enumerate(pages):
        if page.get("prerendered") and page.get("shown") is False:
            dropped.add(index)
            reasons.append(reason("exclude.never-shown", PAGE, index, page=index + 1))
            continue
        purpose = _purpose(page.get("sp"), settings)
        if purpose:
            no_server.add(index)
            reasons.append(reason("exclude.prefetch", SERVER, page.get("sp"), page=index + 1, purpose=purpose))
        elif page.get("in_advance") in settings["exclude"]["sec_purpose"]:
            no_server.add(index)
            reasons.append(reason("exclude.prefetch-page", PAGE, page["in_advance"], page=index + 1,
                                  purpose=page["in_advance"]))
        elif page.get("in_advance") == UNSURE:
            no_server.add(index)
            reasons.append(reason("exclude.prefetch-unsure", PAGE, UNSURE, page=index + 1))
    return dropped, no_server, reasons


def usable_hits(hits, dropped, no_server):
    """The hits that still hold on a page that counts, each with the value it matched on the first of them: a hit
    without its pages' values held with its own on every page and keeps it; one whose values do not say which page
    matched what keeps its own while its first page counts, else quotes none. A session-wide hit holds on no page and
    stays; a page rule's hit on no page is none."""
    usable = []
    for hit in hits:
        if hit.pages is None:
            usable.append(hit)
            continue
        gone = dropped | (no_server if hit.half == SERVER else set())
        kept = [at for at, index in enumerate(hit.pages) if index not in gone]
        if kept and len(kept) == len(hit.pages):
            usable.append(hit)
        elif kept:
            values = hit.values if hit.values is not None and len(hit.values) == len(hit.pages) else None
            # a hit's own value is what it matched on its first page (env_rules): kept while that page counts
            value = values[kept[0]] if values else (hit.value if hit.values is None or kept[0] == 0 else None)
            usable.append(dataclasses.replace(hit, pages=tuple(hit.pages[at] for at in kept), value=value,
                                              values=tuple(values[at] for at in kept) if values else None))
    return usable
