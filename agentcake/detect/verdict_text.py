"""The words of a verdict: each reason's layer, evidence grade, tone, facts and words, and what each class means.

Reasons come from agentcake/data/reasons.json, the meaning of each class (the dashboard's "how cake judges")
from agentcake/data/judging.en.json; both ship with the release and are read once per process. A reason keeps the
facts it was given, and is put into words each time it is shown (words()): a session judged before the wording
changed reads in today's words (the words are display, the facts are what is kept). Its words are two: text, a
sentence that says what it means, and detail, what was seen (the technical evidence), None when it has none. An
environment rule's hit is worded by the rule (its title and detail in env_rules.json; a detail's {found} says the
names the hit held with, such as the automation globals a page had), a Web Bot Auth result by
webbotauth.json, an agent product's indicator by agent_markers.json. A reason kept before facts were kept gets its
facts back from its own text (reasons_past.py), else keeps the text it was given.

    reason(reason_id, source=None, value=None, **facts)
        -> {"id", "layer", "source", "value", "grade", "tone", "facts", "text", "detail"}
    env_reason(hit, table=None) -> the same for an env_rules.Hit, with its "strength" and "pages"
    words(kept, origin=None) -> (text, detail): a kept reason in today's words; its moments on the replay's clock
                       when origin (the replay's start) is given
    reasons(), judging() -> reasons.json and judging.en.json as dicts
    class_rule(name) -> how a class of verdict.py is decided (judging.en.json "classes"), {name} the product's name
    agent_parts(found) -> LabelParts(name, operator, form) of what the pages call a verdict's agent or bot
    agent_label(found) -> that label, from what the verdict keeps: its parts joined

Facts are plain values (they are kept as JSON). A few name a phrase instead of holding words, and are put into words
with it:
    half              a half ("page", "collector", "server"), or a list of them: reasons.json "halves", joined
    method, other_method   how a name was found: reasons.json "methods"
    basis             what made the behaviour model judge an agent (a list): reasons.json "behavior_basis", each
                      filled in from the facts and joined; the segments' majority ("rules") with kinds, the kinds
                      of agent evidence it saw (reasons.json "behavior_kinds", joined)
    kind              the one kind of behaviour evidence an uncorroborated session showed (a rule's kind,
                      behavior_model.json): reasons.json "behavior_kinds"
    signals           crawler-like patterns (a list): reasons.json "crawler_signals", filled in from pages and every_s
                      (a gap in seconds, said as reasons.json "durations")
    marker            an agent product's mark, with from_ms and to_ms (from the visit's start; to_ms None: still
                      there at the end): {marker} its text and {marker_detail} its detail (agent_markers.json)
    until_ms          until when an indicator decided who acted, before its tail (timeline.py), in ms from the
                      visit's start: {until} said as the player writes a moment
    at                a hand-off's moment, in whole seconds from the visit's start: said as the player writes a moment
                      (markers.clock, "0:47")

A reason that quotes a request header (QUOTED: rule 0's Sec-Purpose) keeps it whole in its value, and words() quotes
it from there: "prefetch;prerender", not the token that made the page a prerender (a session judged before it was
quoted reads the same).
A reason that says a moment (MOMENTS: a hand-off, an indicator's span) also keeps it in its value, in epoch ms on the
events' clock. Given the replay's start (origin: the session's first recorded event, from which the player, the
timeline and every list of the session page count), words() says those moments from it, so that a reason and the
timeline beside it name the same moment the same way (PostHog's replay counts its player, its list and its events
from the recording's start); without one, from the visit's start the facts keep.
    signature         a Web Bot Auth result (webbotauth.as_facts()): {signature} its reason and {signature_detail}
                      its detail (webbotauth.json)

source is where the evidence was read: "page" (cake.js in the visitor's page), "collector" (cake's own collect
endpoint, which also sees the visitor's address) or "server" (the site's server half), or None for a conclusion.
tone is how the interface marks a reason: "agent", "human" or "none" (a fact for neither).
"""
import math
import string
from collections import namedtuple

from agentcake import datafiles
from agentcake.detect import env_rules, markers, predicate, webbotauth
from agentcake.units import MS_PER_S, S_PER_MIN
from agentcake.wording import product

REASONS_FILE = "data/reasons.json"
JUDGING_FILE = "data/judging.en.json"
ENV_LAYER = "environment"
WEAK = "weak"
AGENT_TONE, NO_TONE = "agent", "none"
PRODUCT_FACT = "product"
PRODUCT_NAME = "{name}"  # judging.en.json's placeholder for the product's name
RULES_BASIS, RULES_ONE, RULES_UNNAMED = "rules", "rules_one", "rules_unnamed"  # behavior_basis: kinds, one kind, none
# The facts that say a reason's moments, in the order its value keeps them (epoch ms on the events' clock, verdict.py)
MOMENTS = {"behavior.handoff": ("at",), "behavior.indicator": ("from_ms", "to_ms"),
           "behavior.indicator-tail": ("from_ms", "to_ms", "until_ms")}
QUOTED = {"exclude.prefetch": "sec_purpose"}  # reason id -> the fact its kept value is said as (a header it quotes)
SECONDS_FACTS = frozenset({"at"})  # moment facts kept in whole seconds from the visit's start (the others in ms)
INFRASTRUCTURE = "infrastructure"  # attribute.py's category of an operator's published agent range
LabelParts = namedtuple("LabelParts", "name operator form")  # what agent_label joins
FOUND = "{found}"  # in an environment rule's detail: the names its hit held with (_env_detail)


def reasons():
    return datafiles.load(REASONS_FILE)


def judging():
    return datafiles.load(JUDGING_FILE)


def class_rule(name):
    """The sentence on how a class is decided, with {name}, the product's name, filled in as the pages' build fills
    judging.en.json's words (web/vite.config.ts)."""
    return judging()["classes"][name]["how"].replace(PRODUCT_NAME, product()["name"])


def agent_parts(found):
    """LabelParts(name, operator, form) of what the pages call a verdict's agent or bot, from what the verdict keeps
    (judging.py DETAIL; {} when it kept nothing): its name; without one, the operator whose published agent range the
    visit came from; and the form written after either, or after Unnamed (a judging.en.json names.kinds key), else
    None. A named agent's form is the one the rule that named it gives, else the one its list entry's kind says, and
    only a product that comes in more than one form (names.forms) shows it; without a name, it is what the evidence
    shows: after an operator, the form its traces show; else the agent's category, when it is one of names.kinds."""
    names = judging()["names"]
    kinds, name = names["kinds"], found.get("display_name")
    if name:
        form = found.get("form") or names["forms"]["kinds"].get(found.get("kind"))
        return LabelParts(name, None, form if name in names["forms"]["products"] and form in kinds else None)
    operator = found.get("operator") if found.get("category") == INFRASTRUCTURE else None
    seen = found.get("form") if operator else found.get("category")
    return LabelParts(None, operator, seen if seen in kinds else None)


def agent_label(found):
    """What the pages call a verdict's agent or bot (agent_parts): its name, the operator or Unnamed, then its form:
    "Claude in Chrome", "Muse · Cloud browser", "OpenAI", "OpenAI · Cloud browser", "Unnamed · Automated browser"."""
    names = judging()["names"]
    parts = agent_parts(found)
    first = parts.name or parts.operator or names["unnamed"]["label"]
    return names["separator"].join((first, names["kinds"][parts.form]["label"])) if parts.form else first


class _Facts(dict):
    """The facts of a reason for str.format_map; a fact that is not known prints as the file's $missing text."""

    def __missing__(self, name):
        return reasons()["$missing"]


def _fill(template, facts):
    known = {name: value for name, value in facts.items() if value is not None}
    return template.format_map(_Facts({PRODUCT_FACT: product()["name"], **known}))


def _copied(value):
    """_plain(value), or None for one nested deeper than Python's recursion reaches (an upload may hold any JSON)."""
    try:
        return _plain(value)
    except RecursionError:
        return None


def _plain(value):
    """A fact as JSON keeps it: tuples and lists as lists, dicts with str keys, numbers, text, true/false, null; a
    number JSON cannot hold (NaN, infinite: a recorded value an upload may carry) as null."""
    if isinstance(value, dict):
        return {str(key): _plain(inner) for key, inner in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = [_plain(inner) for inner in value]
        return sorted(items, key=str) if isinstance(value, (set, frozenset)) else items
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def reason(reason_id, source=None, value=None, **facts):
    """One reason of a verdict with its facts and their words; raises KeyError for an id reasons.json lacks."""
    entry = reasons()["reasons"][reason_id]
    kept = {"id": reason_id, "layer": entry["layer"], "source": source, "value": _copied(value),
            "grade": entry["grade"], "tone": entry["tone"], "facts": _copied(facts)}
    kept["text"], kept["detail"] = words(kept)
    return kept


def env_reason(hit, table=None):
    """The reason an environment rule's hit gives: the rule's id and words, read from the half that holds it."""
    rule = (table or env_rules.load_rules()).rule(hit.rule)
    value = _copied(hit.value)
    out = {"id": hit.rule, "layer": ENV_LAYER, "source": hit.half, "value": value, "grade": hit.grade,
           "tone": NO_TONE if hit.strength == WEAK else AGENT_TONE, "strength": hit.strength, "facts": {},
           "text": rule.title, "detail": _env_detail(rule, value)}
    if hit.pages is not None:
        out["pages"] = list(hit.pages)
    return out


def words(kept, origin=None):
    """(text, detail) of a kept reason in today's words. An environment rule's hit needs only its id; any other
    reason fills its facts into today's sentences for its id. A reason kept before facts were kept gets them back
    from its own text (reasons_past.py); one whose sentence needs no facts is worded at once; failing both, and for
    an id this release does not know, it keeps the words it was given. origin: the replay's start (epoch ms on the
    events' clock), from which a reason's moments are said (see the module docstring)."""
    reason_id = kept.get("id")
    entry = reasons()["reasons"].get(reason_id)
    if entry is None:
        rule = _env_rule(reason_id)
        return (rule.title, _env_detail(rule, kept.get("value"))) if rule else (kept.get("text"), kept.get("detail"))
    facts = kept.get("facts")
    if facts is None:
        from agentcake.detect import reasons_past  # it reads this module's tables: imported when first needed
        facts = reasons_past.facts(kept)
    if facts is None:
        if _needs_facts(entry):
            return kept.get("text"), kept.get("detail")
        facts = {}
    said = _phrases(_moments(reason_id, kept.get("value"), _quoted(reason_id, kept.get("value"), facts), origin))
    return _fill(entry["text"], said), (_fill(entry["detail"], said) if entry.get("detail") else None)


def _quoted(reason_id, value, facts):
    """facts with the header a reason quotes (QUOTED), from its kept value when that is text."""
    name = QUOTED.get(reason_id)
    return dict(facts, **{name: value}) if name and isinstance(value, str) and value else facts


def _moments(reason_id, value, facts, origin):
    """facts with each moment the reason says (MOMENTS) in ms: from origin, read off the value, when both are there;
    else from the visit's start, as the facts keep it."""
    names = MOMENTS.get(reason_id)
    if not names:
        return facts
    out = dict(facts)
    times = value if isinstance(value, (list, tuple)) else [value]
    for name, moment in zip(names, times):
        if origin is not None and isinstance(moment, (int, float)):
            out[name] = moment - origin
        elif name in SECONDS_FACTS and isinstance(facts.get(name), (int, float)):
            out[name] = facts[name] * MS_PER_S
    return out


def _env_detail(rule, value):
    """An environment rule's detail, with {found} (FOUND) said as the names its hit held with: the items of its value
    that the rule accepts now (a rule that reads a list item by item, "some"; a reason kept before may hold others,
    such as a site's own variable an older rule accepted); None, no detail, when no item is one."""
    if not rule.detail or FOUND not in rule.detail:
        return rule.detail
    where = rule.match.get("where") if "some" in rule.match else None
    names = [item for item in value if isinstance(item, str) and item and where is not None
             and predicate.check(where, item).state] if isinstance(value, list) else []
    return rule.detail.replace(FOUND, _joined(names)) if names else None


def _env_rule(rule_id):
    try:
        return env_rules.load_rules().rule(rule_id)
    except KeyError:
        return None


def _needs_facts(entry):
    names = {name for template in (entry["text"], entry.get("detail") or "")
             for _, name, _, _ in string.Formatter().parse(template) if name}
    return bool(names - {PRODUCT_FACT})


def _phrases(facts):
    """The facts with each one that names a phrase put into its words (see the module docstring)."""
    table, said = reasons(), dict(facts)
    if "half" in facts:
        said["half"] = halves_words(facts["half"])
    for key in ("method", "other_method"):
        if key in facts:
            said[key] = table["methods"].get(facts[key])
    if "basis" in facts:
        kinds = [table["behavior_kinds"].get(kind) for kind in facts.get("kinds") or ()]
        seen = {"kinds": _joined(kinds), "kinds_n": len([kind for kind in kinds if kind])}
        said["basis"] = _joined([_fill(table["behavior_basis"][_basis_phrase(name, seen)], {**facts, **seen})
                                 for name in facts["basis"] or () if name in table["behavior_basis"]])
    if "kind" in facts:
        said["kind"] = table["behavior_kinds"].get(facts["kind"])
    if "signals" in facts:
        every = {"pages": facts.get("pages"), "every": duration(facts.get("every_s"))}
        said["signals"] = _joined([_fill(table["crawler_signals"][key], every) for key in facts["signals"] or ()
                                   if key in table["crawler_signals"]])
    if "marker" in facts:
        for key, field in (("marker", "text"), ("marker_detail", "detail")):
            said[key] = markers.words(facts["marker"], facts.get("from_ms"), facts.get("to_ms"), field)
    if isinstance(facts.get("until_ms"), (int, float)):
        said["until"] = markers.clock(facts["until_ms"])  # until when an indicator decided (its tail: timeline.py)
    if "signature" in facts:
        said["signature"], said["signature_detail"] = webbotauth.words(facts["signature"] or {})
    if isinstance(facts.get("at"), (int, float)):
        said["at"] = markers.clock(facts["at"])  # a hand-off's moment, in ms by now (_moments)
    return said


def _basis_phrase(name, seen):
    """The phrase for one basis: the segments' majority ("rules") names the kinds of agent evidence the model saw, or,
    for a verdict kept before it kept them, says so without them (never as a share: the page counts actions once)."""
    if name != RULES_BASIS:
        return name
    return (RULES_ONE if seen["kinds_n"] == 1 else RULES_BASIS) if seen["kinds"] else RULES_UNNAMED


def _joined(words):
    """Words as a list: "a", "a and b", "a, b, and c" (the serial comma, as the interface writes lists); None for none."""
    found = [word for word in words if word]
    if len(found) <= 1:
        return found[0] if found else None
    head, last = found[:-1], found[-1]
    return f"{head[0]} and {last}" if len(head) == 1 else ", ".join(head) + ", and " + last


def halves_words(names):
    """One half or a list of them in words: "the page", "the page and the page request", "a, b, and c"."""
    return _joined([reasons()["halves"].get(name) for name in ([names] if isinstance(names, str) else names or ())])


def duration(seconds):
    """A gap as the reasons say it: whole minutes from a minute up, whole seconds below, the unit in the number's
    form ("1 minute", "5 minutes"); None when not known."""
    if seconds is None:
        return None
    units = reasons()["durations"]
    n, unit = (round(seconds / S_PER_MIN), "minute") if seconds >= S_PER_MIN else (round(seconds), "second")
    return units[unit if n == 1 else unit + "s"].format(n=n)
