"""A session's likely intent: one of six (data/intent.json "names"), the one the first rule that holds gives (its
"order", each rule's intent in "intents"), with the reasons.

The rules read what the session page lists under Pages visited and All actions, never what was typed or searched for:
    Shopping            it opened the cart, checkout or the order confirmation page
    Quick visit         an Agent or a Script bot (agents_and_bots) that opened at most quick_visit_pages pages (none
                        counts too), stayed under quick_visit_stay_s and took at most quick_visit_actions actions
                        besides opening its page
    Collecting content  an Agent or a Script bot that opened collecting_pages different addresses or more, its pages
                        open for a median under collecting_median_stay_s, without typing (before Comparing products: a
                        crawler that searched once is collecting)
    Comparing products  an address has a search key in its query (search_keys: only the keys' names are read), or it
                        opened product_pages different product pages or more
    Login               it typed on a sign-in page
    Browsing            it used a page: one action of the used kinds (a click, a scroll, a key or typing) is enough
    Collecting content  an Agent or a Script bot that used no page and opened more than quick_visit_pages pages, or
                        stayed quick_visit_stay_s or more on its one page
    Browsing            anything else: a Human session, or one judged Not sure, skips the agents' and bots' rules
A page's type comes from its path (what comes before the first ? or #: a login wall's /login?redirect=/checkout is no
checkout, and //checkout is a path like any other; a full address no parser takes, which Pages visited keeps as it
came, loses its scheme, host and sign-in too), by the shop's page settings (shop_pages.page_type: the longest part names
the page); a kind the settings leave out is guessed from data/intent.json's common addresses, and so are sign-in pages,
which have no setting. A reason that rests on a guessed page type comes with a note that says so (guessed): a step it
names, or the next one, which it says was not reached. A reason names a page by its path, never its query or fragment
(an order number, a sign-in token); a search is read from the names of its query's keys, never their values.
One page is one page view, as the session list counts a session's pages. The stay is the session's length, as the list
gives it (length_ms; without one, its pages' times added up). The reasons say what the session did; in a Human + agent
session every actor that took a step is named (each actor that opened a shop page, its searches and product pages
counted on their own, everyone who typed on a sign-in page; someone nobody can tell apart only for a step, a search or a
product page no actor took): a page's actor is that of the last action at or before it opened in its own tab (the click
that led there); for a tab's first page, else of the last one before it in any tab (the click that opened the tab);
else of the first action after it, in its tab first; else nobody can tell. Times are compared unrounded where they are
known (t), so an action a moment after a page opened, in the same millisecond, did not open it. For typing, whoever
typed.

    load_rules() -> data/intent.json
    keys() -> the six intents' keys, in the order their first rules are tried
    named(key) -> {"key", "label"} of a kept intent, as the session list shows it; None for none
    decide(pages, actions, verdict, turns, parts, rules=None, length_ms=None) -> {"key", "label",
        "reasons": [{"text"}], "guessed"}
        pages: [{"path" (the address: path and query), "at_ms", "duration_ms", "tab", "t"}] in time order; actions:
        the visitor's actions besides opening pages, [{"at_ms", "kind" (data/actions.json's), "who", "path" (the
        address of its page), "tab", "t"}] in time order, on the pages' clock (tab: any value that tells a session's
        tabs apart, none is one tab; t: the same moment unrounded, when it is known); verdict and turns: the session's
        (visits.VERDICTS, visits.TURNS or None); parts: shop_pages.parts(settings); length_ms: how long the session
        lasted
"""
import bisect
import statistics
from urllib.parse import unquote_plus

from agentcake import datafiles, shop_pages
from agentcake.units import MS_PER_S

RULES_FILE = "data/intent.json"
PRODUCT, LOGIN = "product", "login"
TYPE = "type"  # data/actions.json's kind of typed input
HUMAN_AGENT, UNSURE = "human_agent", "unsure"
ACTORS = ("agent", "human")  # who took an action (api/pages.py: a segment's actor); "unsure" is someone nobody can tell


def load_rules():
    return datafiles.load(RULES_FILE)


def keys():
    rules = load_rules()
    return tuple(dict.fromkeys(rules["intents"][rule] for rule in rules["order"]))


def named(key):
    return {"key": key, "label": load_rules()["names"].get(key, key)} if key else None


def decide(pages, actions, verdict, turns, parts, rules=None, length_ms=None):
    rules = rules or load_rules()
    seen = _Seen(pages, actions, turns, _kinds(parts, rules), rules, length_ms)
    machines = rules["agents_and_bots"]
    for rule in rules["order"]:
        if rule in machines["rules"] and verdict not in machines["verdicts"]:
            continue
        reasons = getattr(seen, rule)()
        if reasons is not None:
            key = rules["intents"][rule]
            return {"key": key, "label": rules["names"][key], "reasons": [{"text": text} for text in reasons],
                    "guessed": seen.guessed}
    raise ValueError(f"{RULES_FILE}: no rule holds; its order must end with one that always does")


def path_of(address):
    """An address's path: what comes before its first ? or #, without the scheme, host and sign-in of a full address."""
    path = address.split("#", 1)[0].split("?", 1)[0]
    if path.startswith("/"):
        return path
    _, scheme, rest = path.partition("://")
    _, _, after_host = rest.partition("/")
    return "/" + after_host if scheme else path


def _query_keys(address):
    """The names of an address's query keys, decoded and lowercase; their values are never read."""
    _, _, query = address.split("#", 1)[0].partition("?")
    return {unquote_plus(pair.partition("=")[0]).lower() for pair in query.split("&") if pair}


def _kinds(parts, rules):
    """({kind: (part, ...)} for the shop's pages: the settings' parts, else the guesses; {the kinds guessed})."""
    guessed = {step for step in shop_pages.STEPS if not parts.get(step)}
    found = {step: tuple(rules["guesses"][step] if step in guessed else parts[step]) for step in shop_pages.STEPS}
    return found, guessed


class _Seen:
    """What one session's pages and actions show, read once for every rule."""

    def __init__(self, pages, actions, turns, kinds, rules, length_ms):
        self.pages, self.actions, self.rules = pages, actions, rules
        self.words, self.limits = rules["words"], rules["thresholds"]
        self.kinds, self.guessed_kinds = kinds
        self.guessed = False
        self.paths = [path_of(page["path"]) for page in pages]
        self.types = [shop_pages.page_type(path, self.kinds) for path in self.paths]
        self.addresses = list(dict.fromkeys(page["path"] for page in pages))
        self.by_who = turns == HUMAN_AGENT
        self.used = [action for action in actions if action["kind"] in rules["used"]]
        self.stay = sum(page["duration_ms"] for page in pages) if length_ms is None else length_ms
        self.tabs, self.anywhere = {}, ([], [])  # {tab: ([when], [who])} of the actions, and all of them, in time order
        for action in sorted(actions, key=_when):
            for times, actors in (self.tabs.setdefault(action.get("tab"), ([], [])), self.anywhere):
                times.append(_when(action))
                actors.append(action["who"])
        firsts = {}
        for index, page in enumerate(pages):
            firsts.setdefault(page.get("tab"), index)
        self.firsts = set(firsts.values())  # each tab's first page

    def shopping(self):
        steps = self.rules["steps"]
        reached = [step for step in steps if step in self.types]
        if not reached:
            return None
        relied = set(reached[-1:] if not self.by_who else reached) | set(steps[steps.index(reached[-1]) + 1:][:1])
        notes = self._guess_note(relied & self.guessed_kinds)  # the steps named and the next, said not reached
        if not self.by_who:
            return [self.words["steps"][reached[-1]].format(path=self._first(reached[-1]))] + notes
        taken = [(step, who, index) for step in reached for who, index in self._by_opener(
            [index for index, kind in enumerate(self.types) if kind == step]).items()]
        texts = [self.words["steps_by_last" if n == len(taken) - 1 else "steps_by"][step].format(
            who=self._who(who), path=self.paths[index]) for n, (step, who, index) in enumerate(taken)]
        return texts + notes

    def quick_visit(self):
        limits = self.limits
        if (len(self.pages) > limits["quick_visit_pages"] or self.stay >= limits["quick_visit_stay_s"] * MS_PER_S
                or len(self.actions) > limits["quick_visit_actions"]):
            return None
        if not self.actions:
            return [self._idle()]
        if len(self.pages) != 1:
            return [self._used()]
        count = len(self.actions)
        return [self._plural(self.words["one_page_action"], count).format(count=count, duration=self._duration(
            self.stay))]

    def collecting_many(self):
        stays = [page["duration_ms"] for page in self.pages]
        if (not stays or len(self.addresses) < self.limits["collecting_pages"] or self._typed()
                or statistics.median(stays) >= self.limits["collecting_median_stay_s"] * MS_PER_S):
            return None
        median = statistics.median(stays)
        many = self.words["many_pages"]
        text = many["under_one"] if median < MS_PER_S else many["seconds"]
        return [text.format(pages=len(self.addresses), duration=self._duration(median))]

    def comparing(self):
        keys = set(self.rules["search_keys"])
        searches = [i for i, page in enumerate(self.pages) if keys & _query_keys(page["path"])]
        products = [i for i, kind in enumerate(self.types) if kind == PRODUCT]
        enough = len({self.paths[i] for i in products}) >= self.limits["product_pages"]
        if not searches and not enough:
            return None
        texts = self._counted(searches, lambda i: self.pages[i]["path"], "searched", "searched_by")
        if enough:
            texts += self._counted(products, lambda i: self.paths[i], "products", "products_by") + self._guess_note(
                {PRODUCT} & self.guessed_kinds)
        return texts

    def login(self):
        typed = [action for action in self.actions if action["kind"] == TYPE and self._sign_in(action.get("path"))]
        if not typed:
            return None
        self.guessed = True
        if not self.by_who:
            return [self.words["login"].format(path=path_of(typed[0]["path"])), self.words["guessed"][LOGIN]]
        first = {}
        for action in typed:
            first.setdefault(action["who"], action)
        return [self.words["login_by"].format(who=self._who(who), path=path_of(action["path"]))
                for who, action in _named(first).items()] + [self.words["guessed"][LOGIN]]

    def browsing(self):
        return [self._used()] if self.used else None

    def collecting_rest(self):
        if self.used:
            return None
        if len(self.pages) > self.limits["quick_visit_pages"] or (
                self.pages and self.stay >= self.limits["quick_visit_stay_s"] * MS_PER_S):
            return [self._idle()]
        return None

    def anything_else(self):
        return [self._used() if self.used else self._idle()]

    def _idle(self):
        """What a session that used no page did: no page, how long it stayed on its one page, or how many it opened."""
        if not self.pages:
            return self.words["no_page"]
        if len(self.pages) == 1:
            return self.words["one_page_idle"].format(duration=self._duration(self.stay))
        return self.words["pages_idle"].format(pages=len(self.pages))

    def _used(self):
        """How many pages a session that used them opened and how many actions it took."""
        size = "no_page" if not self.pages else "one_page" if len(self.pages) == 1 else "pages"
        count = len(self.actions)
        return self._plural(self.words["used"][size], count).format(count=count, pages=len(self.pages))

    def _first(self, step):
        return self.paths[self.types.index(step)]

    def _sign_in(self, address):
        return bool(address) and any(part in path_of(address) for part in self.rules["guesses"][LOGIN])

    def _typed(self):
        return any(action["kind"] == TYPE for action in self.actions)

    def _counted(self, indexes, key, plain, by_who):
        """The reasons that count distinct pages (by key): once for the session, or in a Human + agent one once per
        actor, each counting the pages it opened (someone nobody can tell apart, those no actor opened)."""
        if not indexes:
            return []
        if not self.by_who:
            count = len({key(index) for index in indexes})
            return [self._plural(self.words[plain], count).format(count=count)]
        opened = {}
        for index in indexes:
            opened.setdefault(self._opener(index), set()).add(key(index))
        if UNSURE in opened:
            opened[UNSURE] -= set().union(*(found for who, found in opened.items() if who in ACTORS))
        return [self._plural(self.words[by_who], len(found)).format(who=self._who(who), count=len(found))
                for who, found in opened.items() if found]

    def _by_opener(self, indexes):
        """{who: the index of the first of these pages they opened}, in the order each first opened one."""
        first = {}
        for index in indexes:
            first.setdefault(self._opener(index), index)
        return _named(first)

    def _opener(self, index):
        """Who opened a page: the last action at or before it opened in its tab, else, for a tab's first page, in any
        tab; else the first one after it in its tab, else in any; else nobody knows."""
        page = self.pages[index]
        own = self.tabs.get(page.get("tab"), ([], []))
        (own_before, own_after), (any_before, any_after) = (_around(times, actors, _when(page))
                                                            for times, actors in (own, self.anywhere))
        if index not in self.firsts:
            any_before = None  # a click in another tab opens no page in this one but its first
        return own_before or any_before or own_after or any_after or UNSURE

    def _who(self, who):
        said = self.words["who"]
        return said.get(who, said[UNSURE])

    def _guess_note(self, guessed):
        if not guessed:
            return []
        self.guessed = True
        return [self.words["guessed"]["shop"]]

    def _duration(self, ms):
        said, seconds = self.words["duration"], ms / MS_PER_S
        if seconds < 1:
            return said["under_one"]
        whole = round(seconds)
        return said["one"] if whole == 1 else said["other"].format(n=whole)

    @staticmethod
    def _plural(forms, count):
        return forms["one"] if count == 1 else forms["other"]


def _named(found):
    """{who: ...} without someone nobody can tell apart when an actor is named too: they add nothing to a step."""
    return {who: value for who, value in found.items() if who in ACTORS} or found


def _when(item):
    """When a page opened or an action was taken: unrounded when it is known (t), else its at_ms."""
    return item.get("t", item["at_ms"])


def _around(times, actors, at):
    """(who took the last action at or before `at`, who took the first after it), None where there is none."""
    before = bisect.bisect_right(times, at)
    return actors[before - 1] if before else None, actors[before] if before < len(actors) else None
