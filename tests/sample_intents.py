"""The likely intents in the local pages' hand-made samples (web/src/data/fixtures), as AgentCake finds them
(agentcake/intent.py), so the dev, screenshot, visual and test servers show what the API would.

    python3 -I tests/sample_intents.py            writes them into the samples
    python3 -I tests/sample_intents.py --check    says what differs and writes nothing (tests/test_sample_intents.py)

Run it again whenever a session page sample changes: scripts/tab-sample.mjs and scripts/idle-sample.mjs write theirs
without one.

- A session page sample (session.json, session/<id>.json): intent.decide over its Pages visited and All actions under
  the sample settings (settings.json), read as the API reads a session (visit_intent.facts): every page with its tab and
  time, every action but a page's opening with its kind, who, page and tab. The samples word some actions their own
  way (Fill, Select, Tick, Press: words the API doesn't use), so KINDS gives the kind of each first word. The intent
  goes last in the answer and after share in its session, where the API puts them.
- A list row (sessions.json results, overview.json latest_agent): its session page sample's intent; a row without one
  takes it from ROWS, the pages and actions such a session would have had, which match its row (pages, how long, who
  acted when and their share of the actions).
- intent_counts (sessions.json): COUNTS, how many of the list's sessions have each intent. Its rows are among them, they
  add up to the list's sessions, and only Agent and Bot sessions are Quick visits or Collecting content (intent.json
  agents_and_bots).
sessions.json and overview.json are laid out by hand: a row's intent goes on its share line and nothing else moves. The
others are JSON with two spaces, and are written so.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from agentcake import intent, shop_pages  # noqa: E402

FIXTURES = os.path.join(ROOT, "web", "src", "data", "fixtures")
LIST, OVERVIEW, SETTINGS, DETAIL = "sessions.json", "overview.json", "settings.json", "session.json"
# the kind of action each first word of a sample's "what" stands for; None: a page's opening (the intent leaves it out)
KINDS = {"Open": None, "Click": "click", "Tick": "click", "Type": "type", "Fill": "type", "Select": "type",
         "Scroll": "scroll", "Key": "key", "Press": "key"}
# how many of the list's 151 sessions have each intent (81 Human, 48 Agent, 22 Bot)
COUNTS = {"shopping": 29, "quick_visit": 13, "collecting": 19, "comparing": 13, "login": 8, "browsing": 69}
# A list row without a session page sample: its pages in order, each (path, how long it was open in ms, its actions as
# (kind, who, how many), spread evenly over the time it was open). They match the row: as many pages, as long, the
# same share of the actions and, for Human + agent, who acted when (its segments).
ROWS = {
    "a91e-07": [("/demo?q=linen", 14_000, [("type", "agent", 3), ("key", "agent", 1)]),
                ("/demo/product?id=linen-shirt", 31_000, [("scroll", "agent", 4), ("click", "agent", 3)]),
                ("/demo/product?id=oxford-shirt", 26_000, [("scroll", "agent", 3), ("click", "unsure", 1)]),
                ("/demo/product?id=linen-shirt", 18_000, [("click", "agent", 3)]),
                ("/demo/cart", 12_000, [("click", "agent", 2)]),
                ("/demo/checkout", 24_000, [("type", "agent", 4), ("click", "agent", 1)])],
    "c2d0-5b": [("/demo", 1_000, [])],
    "e4b8-22": [("/demo", 31_000, [("scroll", "human", 4), ("click", "human", 1)]),
                ("/demo?cat=Tops", 44_000, [("scroll", "human", 5), ("click", "human", 1)]),
                ("/demo/product?id=classic-tee", 52_000, [("scroll", "human", 4), ("click", "human", 3)]),
                ("/demo?cat=Shirts", 29_000, [("scroll", "human", 3), ("click", "human", 1)]),
                ("/demo/product?id=linen-shirt", 48_000, [("scroll", "human", 4), ("click", "unsure", 1)]),
                ("/demo?cat=Sale", 30_000, [("scroll", "human", 3), ("click", "human", 1)]),
                ("/demo", 24_000, [("scroll", "human", 2)])],
    "5a7d-3e": [("/demo?cat=Tops", 22_000, [("scroll", "human", 10), ("scroll", "agent", 7), ("click", "unsure", 15)])],
    "b06c-41": [("/demo?q=linen", 21_000, [("scroll", "agent", 1)]),
                ("/demo/product?id=linen-shirt", 28_000, [("scroll", "agent", 2)]),
                ("/demo?q=oxford", 19_000, [("scroll", "agent", 1)]),
                ("/demo/product?id=oxford-shirt", 30_000, [("scroll", "agent", 2)]),
                ("/demo?q=tee", 18_000, [("scroll", "unsure", 1)]),
                ("/demo/product?id=classic-tee", 27_000, [("scroll", "agent", 2)]),
                ("/demo/product?id=v-neck-tee", 26_000, [("scroll", "agent", 1)]),
                ("/demo?q=polo", 22_000, []),
                ("/demo/product?id=polo-shirt", 29_000, [("scroll", "agent", 1)])],
    "d3e1-8a": [("/demo", 3_000, [])],
    # segments: the agent to 1:30.6, the human to 2:37.04, the agent to 4:01.6, someone to 4:13.68, the human to the end
    "f8a2-6d": [("/demo?q=linen+shirt", 30_000, [("type", "agent", 4), ("key", "agent", 1), ("scroll", "agent", 1)]),
                ("/demo/product?id=linen-shirt", 30_000, [("scroll", "agent", 5), ("click", "agent", 3)]),
                ("/demo/product?id=oxford-shirt", 30_600, [("scroll", "agent", 4), ("click", "agent", 2)]),
                ("/demo?q=shirt", 29_400, [("type", "human", 5), ("key", "human", 1)]),
                ("/demo/product?id=classic-tee", 37_040, [("scroll", "human", 3), ("click", "human", 2)]),
                ("/demo/product?id=linen-shirt", 42_960, [("scroll", "agent", 3), ("click", "agent", 2)]),
                ("/demo/product?id=oxford-shirt", 41_600, [("scroll", "agent", 3), ("click", "agent", 1)]),
                ("/demo?cat=Shirts", 60_400, [("scroll", "unsure", 2), ("scroll", "human", 7), ("click", "human", 1)])],
    "90d4-7b": [("/demo", 21_000, [("scroll", "human", 2), ("click", "human", 1)]),
                ("/demo/login", 49_000, [("click", "human", 2), ("type", "human", 6), ("key", "human", 1)])],
}


def read(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as f:
        return f.read()


def kinds():
    """The sample settings' shop page kinds, as intent.decide reads the site's own (shop_pages.parts)."""
    return shop_pages.parts(json.loads(read(SETTINGS)))


def details():
    """{session id: (file name, its session page sample)} of every session page sample (the .json files: macOS's Finder
    leaves others); a session in two files is refused."""
    names = [DETAIL] + [f"session/{name}" for name in sorted(os.listdir(os.path.join(FIXTURES, "session")))
                        if name.endswith(".json")]
    out = {}
    for name in names:
        detail = json.loads(read(name))
        session_id = detail["session"]["id"]
        if session_id in out:
            raise ValueError(f"session {session_id} has two page samples: {out[session_id][0]} and {name}")
        out[session_id] = (name, detail)
    return out


def detail_facts(detail):
    """(pages, actions) of a session page sample, as visit_intent.facts gives them: in session time."""
    pages = [{**page, "tab": page.get("tab"), "t": page["at_ms"]} for page in detail["pages"]]
    actions = []
    for action in detail["actions"]:
        word = action["what"].split(" ", 1)[0]
        if word not in KINDS:
            raise ValueError(f"{detail['session']['id']}: an action whose kind is unknown here: {action['what']!r}")
        if KINDS[word]:
            actions.append({"at_ms": action["at_ms"], "kind": KINDS[word], "who": action["who"],
                            "path": action["page"], "tab": action.get("tab"), "t": action["at_ms"]})
    return sorted(pages, key=lambda page: page["t"]), sorted(actions, key=lambda action: action["t"])


def row_facts(spec):
    """(pages, actions) of a ROWS entry."""
    pages, actions, at = [], [], 0
    for path, stay, done in spec:
        pages.append({"path": path, "at_ms": at, "duration_ms": stay, "tab": None, "t": at})
        spread = [(kind, who) for kind, who, n in done for _ in range(n)]
        for i, (kind, who) in enumerate(spread):
            when = at + (i + 1) * stay // (len(spread) + 1)
            actions.append({"at_ms": when, "kind": kind, "who": who, "path": path, "tab": None, "t": when})
        at += stay
    return pages, sorted(actions, key=lambda action: action["t"])


def share(actions):
    """Each actor's share of the actions in whole percents adding up to 100 (api/actions.py share)."""
    counts = {who: sum(action["who"] == who for action in actions) for who in ("human", "agent", "unsure")}
    if not actions:
        return dict.fromkeys(counts, 0)
    exact = {who: n * 100 / len(actions) for who, n in counts.items()}
    whole = {who: int(value) for who, value in exact.items()}
    for who in sorted(exact, key=lambda w: whole[w] - exact[w])[:100 - sum(whole.values())]:
        whole[who] += 1
    return whole


def found(summary, pages, actions, parts):
    return intent.decide(pages, actions, summary["verdict"], summary["agent_turns"], parts,
                         length_ms=summary["duration_ms"])


def named(full):
    return full and {"key": full["key"], "label": full["label"]}


def with_intent(summary, value):
    """The session summary with its intent after share, where the API puts it (api/rows.py)."""
    out = {}
    for key, item in summary.items():
        if key != "intent":
            out[key] = item
        if key == "share":
            out["intent"] = value
    return out


def intents():
    """({session id: its intent as a row gives it}, {session page sample's file name: its whole intent}) of every
    session a sample shows."""
    parts, rows, full = kinds(), {}, {}
    for session_id, (name, detail) in details().items():
        full[name] = found(detail["session"], *detail_facts(detail), parts)
        rows[session_id] = named(full[name])
    for row in json.loads(read(LIST))["results"]:
        if row["id"] not in rows:
            if row["id"] not in ROWS:
                raise ValueError(f"{LIST}: row {row['id']} has no session page sample and no ROWS entry")
            rows[row["id"]] = named(found(row, *row_facts(ROWS[row["id"]]), parts))
    return rows, full


def expected():
    """{file name: its content with the intents}, every sample this writes."""
    rows, full = intents()
    out = {}
    for name, detail in details().values():
        body = {key: value for key, value in detail.items() if key != "intent"}
        body["session"] = with_intent(detail["session"], rows[detail["session"]["id"]])
        out[name] = json.dumps({**body, "intent": full[name]}, indent=2, ensure_ascii=False) + "\n"
    out[LIST] = written(read(LIST), json.loads(read(LIST))["results"], rows, COUNTS)
    out[OVERVIEW] = written(read(OVERVIEW), json.loads(read(OVERVIEW))["latest_agent"], rows, None)
    return out


def written(text, rows, intents, counts):
    """A hand-laid-out sample with each row's intent on its share line (and intent_counts after the rows, where the
    API puts it: api/sessions.py)."""
    for row in rows:
        start = text.index(f'"id": "{row["id"]}"')
        line = re.compile(r'("share": \{[^{}]*\})(, "intent": (null|\{[^{}]*\}))?').search(text, start)
        value = json.dumps(intents[row["id"]], ensure_ascii=False).replace("{", "{ ").replace("}", " }")
        text = text[:line.start()] + f'{line.group(1)}, "intent": {value}' + text[line.end():]
    if counts is not None:
        value = json.dumps(counts).replace("{", "{ ").replace("}", " }")
        old = re.compile(r'\n  "intent_counts": \{[^{}]*\},').search(text)
        if old:
            text = text[:old.start()] + text[old.end():]
        end = text.index('\n  "next": ')
        text = text[:end] + f'\n  "intent_counts": {value},' + text[end:]
    return text


def once(pairs):
    """A JSON object whose keys are each given once (json.loads keeps a key's last value, so a stale one would win)."""
    keys = [key for key, _ in pairs]
    twice = sorted({key for key in keys if keys.count(key) > 1})
    if twice:
        raise ValueError(f"{', '.join(twice)} given twice")
    return dict(pairs)


def problems():
    """What the samples say otherwise than the code finds: [line], none when they agree."""
    out = []
    for name, text in expected().items():
        if read(name) != text:
            out.append(f"{name}: its intents are not what the code finds (python3 -I tests/sample_intents.py)")
    rows = intents()[0]
    for name in (LIST, OVERVIEW):
        try:
            shown = json.loads(read(name), object_pairs_hook=once)
        except ValueError as error:
            out.append(f"{name}: {error}")
            shown = json.loads(read(name))
        for row in shown["results" if name == LIST else "latest_agent"]:
            if row.get("intent") != rows[row["id"]]:
                out.append(f"{name}: row {row['id']} shows {row.get('intent')}, but the code finds {rows[row['id']]}")
    listed = json.loads(read(LIST))
    if listed.get("intent_counts") != COUNTS:
        out.append(f"{LIST}: intent_counts is {listed.get('intent_counts')}, not COUNTS {COUNTS}")
    machine = set(intent.load_rules()["agents_and_bots"]["verdicts"])
    only = {intent.load_rules()["intents"][rule] for rule in intent.load_rules()["agents_and_bots"]["rules"]}
    if sum(COUNTS.values()) != listed["counts"]["all"]:
        out.append(f"COUNTS add up to {sum(COUNTS.values())}, not the list's {listed['counts']['all']} sessions")
    if sum(COUNTS[key] for key in only) > sum(listed["counts"][verdict] for verdict in machine):
        out.append(f"COUNTS give {', '.join(sorted(only))} to more sessions than the list's Agent and Bot ones")
    for key in COUNTS:
        having = [row["id"] for row in listed["results"] if (rows[row["id"]] or {}).get("key") == key]
        if len(having) > COUNTS[key]:
            out.append(f"COUNTS[{key!r}] is {COUNTS[key]}, but the list's rows have {len(having)}")
    for row in listed["results"]:
        if row["id"] in ROWS:
            pages, actions = row_facts(ROWS[row["id"]])
            stays = sum(page["duration_ms"] for page in pages)
            if (len(pages), stays, share(actions)) != (row["pages"], row["duration_ms"], row["share"]):
                out.append(f"ROWS[{row['id']!r}]: {len(pages)} pages, {stays} ms and share {share(actions)}, but "
                           f"its row has {row['pages']}, {row['duration_ms']} and {row['share']}")
            for action in actions:
                acting = [part["who"] for part in row.get("segments", [])
                          if part["start_ms"] <= action["at_ms"] < part["end_ms"]]
                if acting and acting != [action["who"]]:
                    out.append(f"ROWS[{row['id']!r}]: {action['who']} acts at {action['at_ms']} ms, when its row's "
                               f"segments say {acting[0]}")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="say what differs and write nothing")
    check = parser.parse_args(argv).check
    if check:
        found_problems = problems()
        print("\n".join(found_problems) or "the samples' intents are what the code finds")
        return 1 if found_problems else 0
    for name, text in expected().items():
        with open(os.path.join(FIXTURES, name), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"wrote {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
