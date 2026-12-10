"""A log line's signature kept apart, read both ways (owner list B4). Split from verdict.py, which judges each reading.

log_match.py keeps a log line's Web Bot Auth result apart when the line is not its page view's own request (matched by
its time alone, or to a page view of another path, host or scheme; evidence.py too when an upload that came late made
another page its page view's first): it may be another request's. When it is the visit's best
result (evidence.py "elsewhere"), the tab is judged twice: with the line kept apart, where it names and verifies
nothing and its signers (the one it claims, the one that signed) only disagree with the names the visit claims
(verdict_identity.py), and with the line counted as the visit's own, as before 0.6.5. The judge cannot tell which
reading is right, and when it is not very sure it does not judge an Agent. So the tab keeps the reading kept apart
only where it takes nothing from a human's side and adds nothing to an agent's, in the tab and in the visit its tabs
make (visit_verdict.merge: a tab beside an agent tab keeps the visit Human + agent by its human's side):
    - no agent's side the counted reading lacks (Agent, Human + agent);
    - every human's side the counted reading has (Human, Human + agent, a Human on limited evidence with a human's run
      long enough to count);
    - a Script bot stays one, and only an Agent becomes one (a visit of Script bots only is one);
    - both readings excluded or neither (rule 0 reads no signature, so they always are: a tab its visit does not count
      would leave the rest to decide it);
    - of one side, no surer: on an agent's (Agent, Human + agent) no surer that an agent acted, on a human's (Human,
      a Human on limited evidence) no less sure of the person (confidence.py), of a Script bot no surer of its name,
      by its percent or, where the percent stops at the clamp, its confidence (verdict.json levels);
    - no layer surer of an agent by its state (an Agent's, a Bot's or a behaviour layer's that saw both sides, which
      the pages show as Human + agent or as the verdict's own side: above unsure, unsure above the rest), each as the
      pages show it (a Human + agent's behaviour layer with hand-offs is Human + agent, whatever its state:
      api/reasons.py): a name layer that names where the counted one has no hit (a claim the line's contradicted,
      counted); a verification layer with a signature that does not verify where the counted one has none, or a name
      verified or refuted where it has none or one that does not verify: a check the line's signature kept the
      counted reading from, as a signature that does not verify checks no range unless it covers what a proxy may
      rewrite (verdict_identity.py); a behaviour layer that saw both sides where the counted one cannot tell (the
      class an Agent's counted, Human + agent kept apart);
    - of what the pages show (an Agent and a Human + agent show their agent alike, api.json; a Script bot its own),
      no one named where the counted reading names no one, nor the same surer (verified, then self-reported or
      unverifiable; certain, then likely): a product, or the operator whose agent range the visit came from, as the
      pages call it (verdict_text.agent_parts). Another name no surer is the visit's own, kept;
    - no claim the visit makes kept apart too (the name it gives, or one it outranks) that the counted reading unmasks
      where the reading kept apart does not, when the counted reading found it by the visit's own evidence: its
      address (a range, reverse DNS) or its own signature (the page's or the server's; the counted reading holds the
      line as the collector's). A name only the line claims, or one only the line unmasks, goes with it;
    - no name the counted reading verifies by the visit's own address (a range, reverse DNS) unmasked where the
      reading kept apart did not check that address (a signature of the visit's own that does not verify and covers
      nothing a proxy may rewrite checks none). A name the counted reading verifies by the line's signature alone
      goes with the line;
    - nothing that stands on the visit's own signature that a proxy may have broken (a name, or no check at all):
      its name is checked as one no signature covers (verdict_identity.py), and where neither reverse DNS nor a
      range verifies or refutes it (no address, local mode, a CDN's address, a name with no published range, no
      name) it stands on the signature alone, so a reading kept apart that rests on it is never kept, whatever the
      counted reading found. A name reverse DNS or a range verified or refuted rests on the visit's own address.
Else it keeps the counted reading, as before 0.6.5, its name included; except where the reading kept apart is an
Agent only because a name that drives its own cloud browser made a person's long run its agent's (verdict.json "mixed"
"handoff_only": Muse, Grok Bot; behavior.humanlike-cloud-agent): the counted reading would then show the line's
signer, verified, though the line may be another request's. There the visit is read again with the line kept apart and
without that rule (owner list item 5): Human + agent, named by the visit's own evidence only, kept by the rules above
against the counted reading, as a reading kept apart is. A reading that is a Bot known by name is
judged without the behaviour model, as before (verdict.py runs it when the counted reading needs it). Storage gives
one result of the visit's requests, the best, the first of equals (evidence.py): the visit's own ("collector") or a
line kept apart. Evidence that gives both cannot say which came first, so it is refused (ValueError).

    of(evidence) -> [evidence, ...]: as given; with a line kept apart, also with the line counted ("collector")
    counted_reading(evidence) -> the evidence as before 0.6.5: with a line kept apart, counted
    signers_apart(signatures) -> the signers a line kept apart names: the one it claims, then the one that signed
    chosen(kept, counted, again=None) -> the verdict the tab keeps of the two readings' (see above); again: a
        function giving the reading kept apart judged without the cloud browser's rule (called only where needed)
    without_cloud_rule(settings) -> verdict.json's settings without that rule
"""
from agentcake import datafiles
from agentcake.detect.verdict_text import agent_parts

AGENT, MIXED, HUMAN, BOT, EXCLUDED = "agent", "mixed", "human", "bot", "excluded"
THIN = ("not_sure", "too_little_data")  # a Human on limited evidence (verdict.py)
ELSEWHERE, COLLECTOR = "elsewhere", "collector"  # evidence.py's keys: a line's result kept apart, the visit's own
SURER = (("verification", (("self_reported", "unverifiable"), ("verified",))),  # each from less sure to surer; any
         ("name_certainty", (("likely",), ("certain",))))  # other value (none; impersonation names none) the least
LEVELS = tuple(datafiles.load("data/verdict.json")["confidence"]["levels"])  # a verdict's confidence, surest first
LAYER_STATES = (("unsure",), ("agent", "bot", "mixed"))  # a layer's states (verdict.py _layers), from less sure of an
# agent to surer: unsure (a signature that does not verify, a soft trace, too little behaviour); an agent's or a bot's
# (a name, verified or refuted, a trace, behaviour), and a behaviour layer's that saw both sides (the pages show it as
# Human + agent, or as the verdict's own side where the timeline has no hand-off: api/reasons.py); any other (no hit,
# off, a human's) the least
ADDRESS_REFUTES = ("verify.ip-mismatch", "verify.rdns-mismatch")  # the visit's own address refutes a name it claims
ADDRESS_VERIFIES = ("verify.ip-range", "verify.rdns")  # and verifies one
FORGED = "verify.signature-forged"  # a signature that does not verify unmasks the name it is checked for
OWN_HALVES = ("page", "server")  # the visit's own signatures beside the collector's, the line's in the counted reading
UNCHECKED = "verify.signature-proxy"  # a signature a proxy may have broken: its name stands on it, unless the
# visit's own address verified or refuted it (ADDRESS_VERIFIES, ADDRESS_REFUTES)
CLOUD_RULE = "behavior.humanlike-cloud-agent"  # a person's long run made the agent's by a name driving its own cloud
BEHAVIOR, UNSEEN = "behavior", ("off", "no_hit")  # the layer the pages show as Human + agent with hand-offs, but these
VERIFIED = "verified"


def of(evidence):
    """The readings of one session's evidence (see the module docstring)."""
    signatures = evidence.get("signatures") or {}
    line = signatures.get(ELSEWHERE)
    if line is None:
        return [evidence]
    if signatures.get(COLLECTOR) is not None:
        raise ValueError("evidence gives one result of the visit's requests: its own or a line kept apart, not both")
    counted = {key: found for key, found in signatures.items() if key != ELSEWHERE}
    counted[COLLECTOR] = line
    return [evidence, dict(evidence, signatures=counted)]


def counted_reading(evidence):
    """The reading with the line counted: the evidence as before 0.6.5."""
    return of(evidence)[-1]


def signers_apart(signatures):
    """The signers a line kept apart names, each once: the one it claims (Signature-Agent), the one that signed."""
    line = (signatures or {}).get(ELSEWHERE)
    return [host for host in dict.fromkeys((line.claimed, line.signer)) if host] if line else []


def chosen(kept, counted, again=None):
    """The verdict the tab keeps: the reading kept apart unless it is more of an Agent's, or in place of one the cloud
    browser's rule made an Agent, the visit read again without the rule (again()), by the same rules (see the module
    docstring)."""
    found = _chosen(kept, counted)
    if again is not None and found is counted and kept["class"] == AGENT and any(
            reason.get("id") == CLOUD_RULE for reason in kept.get("reasons") or ()):
        return _chosen(again(), counted)
    return found


def without_cloud_rule(settings):
    """verdict.json's settings without the rule that gives a name driving its own cloud browser every human-looking
    run (verdict_runs.with_agent): no name is "handoff_only"."""
    return dict(settings, mixed=dict(settings["mixed"], handoff_only={}))


def _chosen(kept, counted):
    if counted["class"] == BOT and kept["class"] != BOT:  # a Script bot stays one
        return counted
    if kept["class"] == BOT and counted["class"] not in (BOT, AGENT):  # and only an Agent becomes one
        return counted
    if (counted["class"] == EXCLUDED) != (kept["class"] == EXCLUDED):
        return counted
    if _agent_side(kept) > _agent_side(counted) or _human_side(kept) < _human_side(counted):
        return counted
    if _surer(kept, counted) or _layers_more(kept, counted) or _names_more(kept, counted):
        return counted
    if _on_the_gap(kept) or _refutation_lost(kept, counted) or _verification_lost(kept, counted):
        return counted
    return kept


def _agent_side(verdict):
    return verdict["class"] in (AGENT, MIXED)


def _human_side(verdict):
    return verdict["class"] in (HUMAN, MIXED) or (verdict["class"] in THIN and bool(verdict.get("human_run")))


def _side(verdict):
    """Whose chance a verdict's percent is: an agent's (Agent, Human + agent), a person's (shown as a Human), else
    its class's own (a Script bot's name)."""
    return AGENT if _agent_side(verdict) else HUMAN if verdict["class"] in (HUMAN,) + THIN else verdict["class"]


def _surer(kept, counted):
    """Of one side, the reading kept apart surer that an agent acted, less sure of the person or surer of a Script
    bot's name: by its percent, or by its confidence where the percent stops at the clamp."""
    side = _side(kept)
    if side != _side(counted):
        return False
    return any(mine is not None and theirs is not None and (mine < theirs if side == HUMAN else mine > theirs)
               for mine, theirs in ((kept.get("percent"), counted.get("percent")), (_sure(kept), _sure(counted))))


def _sure(verdict):
    """How sure a verdict's confidence is, the higher the surer; None when it is none of the levels."""
    level = verdict.get("confidence")
    return len(LEVELS) - LEVELS.index(level) if level in LEVELS else None


def _layers_more(kept, counted):
    """A layer of the reading kept apart whose state is surer of an agent than the counted reading's (see the module
    docstring)."""
    theirs = counted.get("layers") or {}
    return any(_level(LAYER_STATES, _shown_state(kept, name, layer)) >
               _level(LAYER_STATES, _shown_state(counted, name, theirs.get(name)))
               for name, layer in (kept.get("layers") or {}).items())


def _shown_state(verdict, name, layer):
    """A layer's state as the pages rank it: a Human + agent's behaviour layer with hand-offs (verdict.py keeps them
    for a Human + agent only) as one that saw both sides, the pages' Human + agent (api/session.py, api/reasons.py),
    unless it is off or found nothing; any other as it is kept."""
    state = (layer or {}).get("state")
    if name == BEHAVIOR and verdict["class"] == MIXED and verdict.get("handoffs") and state not in (None,) + UNSEEN:
        return MIXED
    return state


def _names_more(kept, counted):
    """Of what the pages show, the reading kept apart naming someone where the counted reading names no one, or surer
    than it does."""
    if _shown(kept) is None or _shown(kept) != _shown(counted) or not _who(kept):
        return False
    return not _who(counted) or any(
        _level(levels, kept.get(field)) > _level(levels, counted.get(field)) for field, levels in SURER)


def _on_the_gap(kept):
    """The reading kept apart resting on the visit's own signature that a proxy may have broken: its name, or no
    name, checked by neither reverse DNS nor a range (see the module docstring)."""
    found = {reason.get("id") for reason in kept.get("reasons") or ()}
    return UNCHECKED in found and not found & set(ADDRESS_VERIFIES + ADDRESS_REFUTES)


def _refutation_lost(kept, counted):
    """The counted reading unmasking a name the visit claims kept apart too, the name the reading kept apart gives or
    a candidate it outranks, where the reading kept apart does not, by the visit's own address or signature (see the
    module docstring)."""
    name = counted.get("impersonating")
    claimed = {kept.get("name")} | {each.get("name") for each in kept.get("candidates") or ()}
    if not name or name not in claimed or kept.get("impersonating") == name:
        return False
    return any(found.get("id") in ADDRESS_REFUTES or (found.get("id") == FORGED and found.get("source") in OWN_HALVES)
               for found in counted.get("reasons") or ())


def _verification_lost(kept, counted):
    """The reading kept apart unmasking a name the counted reading verifies by the visit's own address (see the
    module docstring)."""
    name = kept.get("impersonating")
    if not name or counted.get("name") != name or counted.get("verification") != VERIFIED:
        return False
    return any(found.get("id") in ADDRESS_VERIFIES for found in counted.get("reasons") or ())


def _shown(verdict):
    """What the pages show of a verdict's agent or bot (api.json "verdicts"): an agent's (Agent, Human + agent), a
    Script bot's, else None."""
    return AGENT if _agent_side(verdict) else BOT if verdict["class"] == BOT else None


def _who(verdict):
    """Whom the pages name: the product, else the operator whose agent range the visit came from (None: Unnamed)."""
    parts = agent_parts(verdict)
    return parts.name or parts.operator


def _level(levels, value):
    """How sure value is among levels (from less sure to surer): 0 for none of them."""
    return next((index for index, level in enumerate(levels, 1) if value in level), 0)
