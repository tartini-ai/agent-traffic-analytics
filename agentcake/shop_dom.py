"""What a tab's replay showed on its page views: the order's total, and a captcha that asked something.

The replay is the tab's rrweb stream. A total is a price after a total's label ("Total" and the like: data/shop.json
total), in the label's own text or one of the next few, the last such label of the page naming it. It is followed in
the document the replay rebuilds (rrweb_dom.py) and read again whenever a label or a price is added, changed, moved or
taken away, or another text of a page that shows a label is added, moved, taken away or emptied (the next few texts
after a label are then other ones). A total of zero is what an empty cart shows (a mini-cart on the order page once
the order is placed), not an order's, and is passed over: a change of it reads the total again, as the price after it
may be the total then. Each page view asked for keeps the last total it showed and
when it began to show it, as a digest of the amount (shop.json digest_hex), never the amount itself: "US$20.00" and
"20.00 USD" are one total, and so are the digits of other scripts ("US$٢٠" is "US$20").

Only a view's own changes count. A page load starts a new document (rrweb's full snapshot, which cake.js takes just
after its page record): what that page shows is its own views', never an earlier page's, and a change of an earlier
document is never a later document's. An event belongs to the page view it was recorded on (cake.js's pv, kept with it):
to that page's document and to that page's views, so a page shown again from the back-forward cache after another page
has loaded (it records no new page view and takes no new snapshot, and its changes name the nodes of its own document,
which rrweb numbers from 1 on every page) changes nothing the tab shows then, nor does the last change of a page being
left that comes after the next page's record; an event of a page view the views do not know, or of none (an older
cake.js), is placed by its time alone. A single-page app takes its old page away before it records its next path and can
show the next page a little before that path (on the test shop: up to 9 ms), so what a tab shows from lead_ms before a
view's start on is that view's when that view is a new path of the same page (not the page shown again from the
back-forward cache after another page loaded), and a change before that is the earlier view's: a checkout that updates
its total just before the order page opens keeps that total. A view of the same page begins with the total the page
shows as it begins, as a summary the app keeps on the page from one path to the next shows it without a change; a view a
change made in those lead_ms begins with, it begins after it (a summary taken away just before the order page's path is
not the order page's), and the total it begins with is its own only when that change added or changed the total's label
or price (a heading changed just before the path leaves the total the page before showed). A total a view so takes from
the page before is dropped when it is taken away before the view shows one of its own (as the app takes the old page
away, in the same millisecond as the path or just after), and when the view begins after the replay's last event (a
replay cut short, or no longer kept: what the page showed then is not known); a total a view was seen to show stands,
the same amount its own label or price shows again included. A captcha counts when an event shows one (shop_captcha.py),
at the time of the first one in the view, and only on a page the tab shows then: a change of a page being left, or shown
again from the back-forward cache, is none of the views'. Rebuilding a tab's pages may take shop.json dom_work of work
and dom_nodes nodes (rrweb_dom.Dom's budget): a replay uploaded to be slow or big stops there, and what was read before
stands (a total being read as the work ran out is not); an order page it did not reach shows no total, so no change of
price. The events are read one at a time, never kept. The texts are the page's own: cake.js masks every input and the
text of editable elements, and records private elements empty (data/privacy.json).

    read(events, view_times, totals_for=(), pages=None) -> [Shown(last_total, last_t, captcha_t)], one per view
        events: (time, rrweb event text, page view or None), or (time, text) without one, oldest first; view_times:
        when each page view began, oldest first (events before the first view are the first view's); totals_for: the
        indexes of the views whose totals are read (the others' are None); pages: each view's page view (cake.js's pv:
        a view of another page view than the one before is a page load), or None for views of one page. The document
        is built only for those: from the full snapshot of the page the first of them is a view of to the start of the
        view after the last.
    price(text) -> (currency, amount) of a text that is a price, or None
    digest(text) -> what is kept of a total's amount ("66.15") or of an address
    total(dom) -> the digest of the total a document shows, or None
"""
import bisect
import hashlib
import json
import re
from collections import namedtuple

from agentcake import shop_captcha
from agentcake.datafiles import load
from agentcake.rrweb_dom import FULL_SNAPSHOT, INCREMENTAL, MUTATION, Dom

SHOP = load("data/shop.json")
TOTAL = SHOP["total"]
LABELS = tuple(sorted(TOTAL["labels"], key=len, reverse=True))  # the longest first: "order total" before "total"
SEPARATORS = " ,.'  "  # protocol: between a price's thousands (a no-break or narrow no-break space too)
# A number as prices are written: groups of three after a separator, then cents (1,234.56, 1.234,56, 1 234,56);
# at most 15 digits before the cents.
NUMBER = rf"\d{{1,3}}(?:[{SEPARATORS}]\d{{3}}){{1,5}}(?:[.,]\d{{1,2}})?|\d{{1,15}}(?:[.,]\d{{1,2}})?"
CURRENCY = "|".join(sorted(map(re.escape, TOTAL["currency_symbols"] + TOTAL["currency_codes"]), key=len, reverse=True))
PRICE = re.compile(rf"(?P<before>{CURRENCY})?\s?(?P<number>{NUMBER})\s?(?P<after>{CURRENCY})?")
CENTS_DIGITS = 2  # protocol: a price's cents, as the digest writes them
ZERO = "0." + "0" * CENTS_DIGITS  # the amount price() gives a price of nothing
# protocol: how an rrweb event starts as collect.py stores it (streams.append: compact JSON in rrweb's key order)
FULL = f'{{"type":{FULL_SNAPSHOT},'
INCREMENTAL_START = f'{{"type":{INCREMENTAL},"data":{{"source":'
CHANGE = f'{INCREMENTAL_START}{MUTATION},'
Shown = namedtuple("Shown", "last_total last_t captcha_t")


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:SHOP["digest_hex"]]


def price(text):
    """The currency and amount a whole text is, ("$", "66.15"), or None: a number with a currency before it, after it
    or both ("$66.15 USD": "$ USD")."""
    found = PRICE.fullmatch(text.strip())
    if not found or not (found["before"] or found["after"]):
        return None
    written = re.sub(r"\d", lambda digit: str(int(digit[0])), found["number"])  # the digits of any script, as 0-9
    number = re.sub(f"[{SEPARATORS}]", "", written)
    cents = re.search(r"[.,](\d{1,2})$", written)
    whole = number[:-len(cents[1])] if cents else number
    currency = " ".join(part for part in (found["before"], found["after"]) if part)
    return currency, f"{whole.lstrip('0') or '0'}.{(cents[1] if cents else '').ljust(CENTS_DIGITS, '0')}"


def _label(text):
    """(whether a text is a total's label, alone or followed by its price, the price written in it or None)."""
    text = text.strip()
    for label in LABELS:
        if text[:len(label)].lower() != label:
            continue
        rest = text[len(label):].lstrip()
        rest = rest[1:].lstrip() if rest.startswith(":") else rest
        if not rest:
            return True, None
        shown = price(rest)
        if shown:
            return True, shown
    return False, None


def _shown_total(dom, labels):
    """The digest of the amount after the last of these label texts, in document order, that has one other than zero
    (or None), the ids of that label and of its price, and those of the labels whose price is zero and of those prices
    (a change of one may bring the next price in)."""
    best_key, best, ids, zeros = None, None, set(), set()
    for node_id in labels:
        text = dom.text(node_id)
        is_label, same_text = _label(text) if text is not None else (False, None)
        if not is_label:
            continue
        after = ((price(value), price_id) for price_id, value in dom.texts_after(node_id, TOTAL["within_texts"]))
        found = (same_text, node_id) if same_text else next(((shown, price_id) for shown, price_id in after if shown),
                                                            None)
        if not found:
            continue
        (_, shown), price_id = found
        if shown == ZERO:  # an empty cart's, not the order's
            zeros.update((node_id, price_id))
            continue
        key = dom.position(node_id)
        if best_key is None or key > best_key:
            best, best_key, ids = shown, key, {node_id, price_id}
    return (digest(best) if best is not None else None), ids, zeros


def total(dom):
    return _shown_total(dom, [node_id for node_id, text in dom.texts() if _label(text)[0]])[0]


def _change(text):
    """FULL_SNAPSHOT or MUTATION for the text of an rrweb event that changes the document, else None: read from the
    start of the text when it is stored as collect.py stores it (pointer moves and scrolls are most of a replay, and
    are never parsed), else from the parsed event."""
    if text.startswith(FULL):
        return FULL_SNAPSHOT
    if text.startswith(INCREMENTAL_START):
        return MUTATION if text.startswith(CHANGE) else None
    try:
        event = json.loads(text)
    except (ValueError, RecursionError):  # an upload is untrusted: nested deeper than json reads
        return None
    data = event.get("data") if isinstance(event, dict) else None
    if not isinstance(data, dict):
        return None
    if event.get("type") == FULL_SNAPSHOT:
        return FULL_SNAPSHOT
    return MUTATION if event.get("type") == INCREMENTAL and data.get("source") == MUTATION else None


class _Views:
    """Which view a moment, or an event of a page view, belongs to (see the module docstring). loads: whether each
    view begins a document of its own, a page load (another page view than the view before's)."""

    def __init__(self, view_times, pages):
        self.times = view_times
        self.loads = [index == 0 or (pages is not None and pages[index] != pages[index - 1])
                      for index in range(len(view_times))]
        self.pages = {}  # page view -> (when each of its views began, their indexes)
        for index, page in enumerate(pages if pages is not None else ()):
            if isinstance(page, str):
                times, indexes = self.pages.setdefault(page, ([], []))
                times.append(view_times[index])
                indexes.append(index)

    def at(self, moment):
        """The view a moment belongs to: the last begun by lead_ms after it, unless that one is a page load begun after
        it (a new document shows nothing of the one before)."""
        index = bisect.bisect_right(self.times, moment + SHOP["lead_ms"]) - 1
        while index > 0 and self.loads[index] and self.times[index] > moment:
            index -= 1
        return max(0, index)

    def of(self, moment, page):
        """The view an event of a page view belongs to: the last of that page view's begun by lead_ms after it (its
        first, before them), but none that a page load of it begins after the moment (the page shown again from the
        back-forward cache after another page loaded: the change is of the view the page shows at the moment), or None
        once a page load after that view has begun (the page shown again from the back-forward cache, or being left);
        by its moment alone for a page view the views do not know."""
        if not self.knows(page):
            return self.at(moment)
        times, indexes = self.pages[page]
        position = max(0, bisect.bisect_right(times, moment + SHOP["lead_ms"]) - 1)
        begun = bisect.bisect_right(times, moment)  # how many of its views have begun by the moment
        if begun and any(self.loads[indexes[later]] for later in range(begun, position + 1)):
            position = begun - 1
        index = indexes[position]
        after = index + 1
        return None if after < len(self.times) and self.loads[after] and self.times[after] <= moment else index

    def knows(self, page):
        return isinstance(page, str) and page in self.pages


def read(events, view_times, totals_for=(), pages=None):
    shown = [dict.fromkeys(Shown._fields) for _ in view_times]
    views = _Views(view_times, pages)
    wanted = sorted({index for index in totals_for if 0 <= index < len(view_times)})
    totals = _Totals(views, wanted, shown) if wanted else None
    last = None  # the time of the last event: a view begun after it takes no total from before (_Totals.unseen)
    for at, text, *page in events if shown else ():
        last, page = at, (page[0] if page else None)
        if shop_captcha.WORD in text:
            index = views.of(at, page)  # None: its page is not the one the tab shows then
            if index is not None and shown[index]["captcha_t"] is None and shop_captcha.shows(text):
                shown[index]["captcha_t"] = at
        if totals is not None and not totals.done:
            totals.event(at, text, page)
    if totals is not None:
        totals.finish()
        totals.unseen(last)
    return [Shown(**view) for view in shown]


class _Totals:
    """The totals of the views asked for, from the events one at a time (read()): the document of the page the first
    of them is a view of is rebuilt from its full snapshot, each document after it from its own, up to the start of
    the view after the last. first and last: the views of the document being rebuilt; entered: the last of its views
    that has begun; page: its page view (None for an older cake.js's snapshot)."""

    def __init__(self, views, wanted, shown):
        self.views, self.wanted, self.shown = views, wanted, shown
        times, loads = views.times, views.loads
        self.asked = set(wanted)
        self.start = max(index for index in range(wanted[0] + 1) if loads[index])
        self.end = times[wanted[-1] + 1] if wanted[-1] + 1 < len(times) else None
        self.ends, last = [], len(times) - 1  # the last view of the document each view is in
        for index in reversed(range(len(times))):
            self.ends.append(last)
            last = index - 1 if loads[index] else last
        self.ends.reverse()
        self.dom = Dom(SHOP["dom_work"], SHOP["dom_nodes"])
        self.labels, self.used, self.supplied = set(), set(), set()  # supplied: the total's label and price
        self.carried = set()  # the views whose total is one the page showed as they began, none seen of their own
        self.first = self.last = self.entered = self.page = None
        self.done = False

    def event(self, at, text, page=None):
        if self.end is not None and at >= self.end:
            self.finish()
            return
        change = _change(text)
        if change is None:
            return
        index = self.views.of(at, page)
        if index is None:
            return  # its page is no longer the tab's: shown again from the back-forward cache, or being left
        lead = False
        if change == FULL_SNAPSHOT:
            if self.first is not None:
                self._enter(min(self.last, index - 1))  # the views of the page before that began without a change
            self.first = None
            if index < self.start:
                return  # a page before the first view asked for: not rebuilt
        elif self.first is None or not self._own(index, page):
            return
        else:
            index = min(max(index, self.first), self.last)
            lead = at < self.views.times[index]  # its next page, shown before its path: it begins as this is made
            self._enter(index - 1 if lead else index)
        if not self._apply(text) or self.done:
            return
        if change == FULL_SNAPSHOT:
            self.first, self.last, self.entered, self.page = index, self.ends[index], index, page
            self.labels, self.used, self.supplied = set(), set(), set()
        changed = self._changed()
        if lead:
            self._enter(index, at)
        if changed and index in self.asked:
            found = self._total()
            view = self.shown[index]
            if found and found != view["last_total"]:
                view["last_total"], view["last_t"] = found, at
                self.carried.discard(index)
            elif found and index in self.carried and self._fresh():  # the same amount, now its own label's or price's
                self.carried.discard(index)
            elif not found and index in self.carried and not self.done:  # what it took from the page before is gone
                view["last_total"] = view["last_t"] = None
                self.carried.discard(index)

    def finish(self):
        """The views of the document being rebuilt that began after its last change show what it shows then."""
        if self.first is not None and not self.done:
            self._enter(min(self.last, self.wanted[-1]))
        self.done = True

    def unseen(self, last):
        """A view begun after the replay's last event (last; None for none) keeps no total it took from the page before:
        what it showed is not known (the replay was cut short, or no longer kept)."""
        for index in self.carried:
            if last is None or self.views.times[index] > last:
                self.shown[index]["last_total"] = self.shown[index]["last_t"] = None

    def _own(self, index, page):
        """Whether a change of this page view, of the view at index, is the document's: of its page view and of its
        views (after another page view's own a page view's views are its again only from the back-forward cache, and
        that document was not rebuilt), or of an older cake.js's, placed by time alone."""
        if page is None or self.page is None:
            return True
        return page == self.page and (not self.views.knows(page) or index <= self.last)

    def _apply(self, text):
        """Apply an event to the document; whether it changed it. Past the work allowed nothing more is read."""
        try:
            event = json.loads(text)
        except (ValueError, RecursionError):  # an upload is untrusted: nested deeper than json reads
            return False
        applied = self.dom.apply(event)
        if self.dom.spent:
            self.done = True  # the event may be applied in part: no total is read from it
        return applied

    def _changed(self):
        """Whether the last event may have changed the total: a label or a price added, changed, moved or taken away,
        or, on a page that shows a label, another text added, moved, taken away or emptied (the next few texts after a
        label are read; another wording of a text keeps them as they are)."""
        dom = self.dom
        # the total's label or price taken away; looked up for what was taken away, not every label (a change's cost)
        changed = not (dom.removed.isdisjoint(self.labels) and dom.removed.isdisjoint(self.used))
        self.labels -= dom.removed
        for node_id in dom.touched:
            value = dom.text(node_id)
            if value is None:  # added, then taken away again with a node it was in
                continue
            if _label(value)[0]:
                self.labels.add(node_id)
                changed = True
            elif node_id in self.labels or node_id in self.used or price(value):
                self.labels.discard(node_id)
                changed = True
        return changed or bool(self.labels and (dom.placed or dom.removed))

    def _total(self):
        """The digest of the total the document shows, or None; None too, and nothing more read, past the work
        allowed (a walk cut short could find an earlier label's)."""
        dom = self.dom
        dom.work += len(self.labels)
        self.labels = {node_id for node_id in self.labels if dom.text(node_id) is not None}
        found, self.supplied, zeros = _shown_total(dom, self.labels)
        self.used = self.supplied | zeros
        if dom.spent:
            self.done = True
            return None
        return found

    def _enter(self, upto, at=None):
        """The views of the document after the last one entered, up to upto, begin (at at, when a change made just
        before its start begins it; else at their start): each asked for shows the total the document shows then, as
        its own when that change added or changed the total's label or price, else as one the page showed before it
        (carried; another change just before its start does not make it the view's own)."""
        if upto <= self.entered:
            return
        begun = self.wanted[bisect.bisect_right(self.wanted, self.entered):bisect.bisect_right(self.wanted, upto)]
        self.entered = upto
        if begun and self.labels:
            found = self._total()
            own = at is not None and self._fresh()
            for index in begun if found else ():
                if self.shown[index]["last_total"] is None:
                    self.shown[index]["last_total"] = found
                    self.shown[index]["last_t"] = at if own else self.views.times[index]
                    if not own:  # taken from the page before
                        self.carried.add(index)

    def _fresh(self):
        """Whether the last event added or changed the label or the price of the total _total() last found."""
        return not self.supplied.isdisjoint(self.dom.touched)
