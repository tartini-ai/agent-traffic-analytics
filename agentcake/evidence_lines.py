"""Whether a log line's Web Bot Auth result is its page view's own (agentcake/evidence.py, owner list B4).

log_match.py keeps a line's result as its page view's own only when it matched the line to that page view by its page,
with that page's mark ("wba_own"); evidence.py keeps the result apart ("wba_elsewhere") unless the page view's first
URL still is that page: an upload that comes late can make another page the first. A line kept before 0.6.5 has no
mark and kept its result as its own whatever page it matched: it is its page view's own only when its path is the page
view's (its host was not kept).

    first_pages(con, session_id) -> {page view: (the path of its first URL, its page mark)}
    own_line(facts, path, mark) -> whether a line kept as its own is its page view's own now
"""
from agentcake import visit_batches
from agentcake.datafiles import sizes

WEB_BOT_AUTH_OWN = "wba_own"  # the mark of the page log_match.py matched the line to as its own (0.6.5)


def first_pages(con, session_id):
    """{page view: (the path of its first URL, its page mark)}, what log_match.py compares a line with ((None, None):
    no URL it can read, or one cut at its cap, whose path may be the start of a longer one)."""
    return {pv: ((parts.path or "/"), visit_batches.page_mark(parts)) if parts and whole else (None, None)
            for pv, (parts, whole) in visit_batches.first_urls(con, session_id).items()}


def own_line(facts, path, mark):
    """Whether a log line whose signature's result log_match.py kept as its own is its page view's own now: one it
    matched so since 0.6.5 while the page view's first URL is the page it matched (its mark: an upload that comes late
    can make another page the first); one kept before 0.6.5, which kept its result as its own whatever page it matched
    and no mark, when its path is its page view's (its host was not kept, so only its path can tell)."""
    if WEB_BOT_AUTH_OWN in facts:
        return mark is not None and facts[WEB_BOT_AUTH_OWN] == mark
    return _same_path(facts.get("path"), path)


def _same_path(kept, page):
    """Whether a log line's kept path is its page view's: not when it is as long as the cap log_match.py cuts it at
    (it may be the start of another)."""
    return isinstance(kept, str) and len(kept) < sizes()["max_chars"]["token_path"] and kept == page
