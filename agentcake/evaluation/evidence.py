"""One session's evidence for the verdict step (agentcake.detect.verdict), built from what each data set recorded.

    from_signals(signals, raw=None, rrweb=None, mode="local", network=None) -> evidence
        env_signals' dict (from_lab or from_cake) and the session's events: every layer that data can feed, and the
        indicator spans (markers.turn_spans) the behaviour timeline gives to the agent
    behaviour_only(events, raw_input, touch=False, session_start=None) -> evidence
        a recording with events only (PostHog's): no environment, no names; behaviour as the model judges it
    named_only(user_agent) -> evidence    nothing but a User-Agent, on this computer (threshold A7)
    keep(evidence, halves=None, layers=None) -> evidence
        the evidence some halves (page, collector, server) or some judging layers would have had alone
    with_behaviour(evidence, raw, rrweb) -> evidence     the behaviour layer's result added (store.py's sessions)

Each builder runs the behaviour layer once (behavior.run, as verdict.judge does) and stores its result, so keep() can
take evidence away without judging the events again. keep() leaves out what a half did not read: the page half is
cake.js (its environment signals, its User-Agent, the behaviour of its events); the collector half is the collect
endpoint (its requests' headers and signatures, a log line's kept apart too, the network facts and the earlier visits
of that network); the server half is the site's server (the page request's headers, signature and Sec-Purpose). An
environment rule holds only where every half it reads is kept (rule_halves: a rule may read the page's own facts
beside its half's, as the referrer rule does). Nothing here judges: verdict.decide() does, on what these return.
"""
import dataclasses
import functools

from agentcake import evidence as stored_evidence
from agentcake.detect import (behavior, env_rules, interception, markers, model, predicate, touch_device, verdict,
                               verdict_identity, verdict_readings, weak)
from agentcake.detect.shapes import object_of

PAGE, COLLECTOR, SERVER = "page", "collector", "server"
# where in env_signals' dict each half's own facts are: the page request's under a page's nav, the upload requests'
# under collect; every other signal is the page's own
SIGNAL_HALVES = {"nav": SERVER, "collect": COLLECTOR}
# a signal that compares two halves reads both: whether the uploads' User-Agent is the page's (env_signals._collect)
COMPARED = {"collect.ua_as_page": {COLLECTOR, PAGE}}
REPORTED = "in_advance"  # a page entry's own report that it was requested in advance (_page): the page half's
# what the server half keeps as it reads alone, without the page reports that leave it out (from_signals, keep)
SERVER_ALONE = "server_alone"


def from_signals(signals, raw=None, rrweb=None, mode="local", network=None, visits=(), signatures=None,
                 touch=False, page_times=None):
    """page_times: when each of the signals' page views began (ms), in their order; default: page_starts(raw). A phone
    or a tablet is one as the server reads it (agentcake/evidence.py): its environment records say so (touch_device),
    with whether they fit a real one."""
    times = list(page_times if page_times is not None else page_starts(raw or []))
    pages = [dict(_page(page), **({"t": times[i]} if i < len(times) else {}))
             for i, page in enumerate(signals.get("pages") or [])]
    settings = verdict.load_settings()
    left_out, no_server, _ = verdict.exclusion(pages, settings)  # rule 0, as the server reads names
    claims = verdict_identity.claims_from_signals(signals, left_out, no_server)
    evidence = {"mode": mode, "pages": pages,
                "user_agents": claims["user_agents"], "platform": claims["platform"],
                "signatures": _signatures_kept(signatures, no_server), "network": network, "rdns": None,
                "env": env_rules.evaluate(signals), "marks": markers.turn_spans(signals),
                "touch": touch or touch_device.claimed(signals.get("pages")),
                "touch_fits": touch_device.fits(signals.get("pages")),
                "touch_failed": touch_device.failed_checks(signals.get("pages")),
                "visits": list(visits),
                "weak": weak.facts(signals, (), raw or [])}  # no collect-request facts: a lab or recorder session
    unreported = [_unreported(page) for page in pages]
    if unreported != pages:  # for keep() without the page half, which holds those reports
        _, alone, _ = verdict.exclusion(unreported, settings)
        evidence[SERVER_ALONE] = {
            "user_agents": verdict_identity.claims_from_signals(signals, left_out, alone)["user_agents"].get(SERVER),
            "signatures": _signatures_kept(signatures, alone).get(SERVER)}
    return with_behaviour(evidence, raw, rrweb)


def _signatures_kept(signatures, no_server):
    """The signatures by half, without the server half's when rule 0 leaves a page's server half out: which page's
    request carried it is not kept (a recording's own server signature), so it goes with any."""
    return {half: value for half, value in (signatures or {}).items() if not (half == SERVER and no_server)}


def _unreported(page):
    return {key: value for key, value in page.items() if key != REPORTED}


def behaviour_only(events, raw_input, touch=False, session_start=None):
    """A session that recorded nothing but its events: the behaviour layer alone (env None: not recorded).

    The model is called as the behaviour tables call it (model.judge_session on the events as they are), which gives
    too little data for a phone, a tablet or too few action segments exactly as behavior.run() does.
    """
    result = model.judge_session(events, raw_input=raw_input, touch=touch, session_start=session_start)
    return {"mode": "local", "pages": [], "user_agents": {}, "platform": None, "signatures": {}, "network": None,
            "rdns": None, "env": None, "touch": touch, "visits": [], "behavior": result,
            "assistive": behavior.assistive_signs(events) if raw_input else None}


def named_only(user_agent):
    """Threshold A7: a local session whose only evidence is its User-Agent (on every half that reads one)."""
    return {"mode": "local", "pages": [], "user_agents": {PAGE: [user_agent], COLLECTOR: [user_agent],
                                                          SERVER: [user_agent]},
            "platform": None, "signatures": {}, "network": None, "rdns": None, "env": None, "touch": False,
            "visits": [], "behavior": None, "assistive": None}


def keep(evidence, halves=None, layers=None):
    """The evidence with only the given halves, or only the given judging layers (None keeps everything)."""
    out = dict(evidence)
    if halves is not None:
        halves = set(halves)
        user_agents, signatures = dict(evidence.get("user_agents") or {}), dict(evidence.get("signatures") or {})
        alone = evidence.get(SERVER_ALONE) if PAGE not in halves else None
        if alone is not None:  # without the page half its reports are not known: the server half reads as alone
            user_agents[SERVER] = alone["user_agents"] or []
            signatures.update({SERVER: alone["signatures"]} if alone["signatures"] is not None else {})
        out["user_agents"] = {h: v for h, v in user_agents.items() if h in halves}
        out["signatures"] = {h: v for h, v in signatures.items()  # a line kept apart: the collector half's
                             if h in halves or (h == verdict_readings.ELSEWHERE and COLLECTOR in halves)}
        if PAGE not in halves:
            out.update(platform=None, behavior=None, assistive=None)
            out["pages"] = [_unreported(page) for page in evidence.get("pages") or []]
        if COLLECTOR not in halves:
            out.update(network=None, rdns=None, visits=[])
        if SERVER not in halves:
            out["pages"] = [{k: v for k, v in page.items() if k != "sp"} for page in out.get("pages") or []]
        out["env"] = _env_from(evidence.get("env"), lambda hit: rule_halves(hit.rule) <= halves)
    if layers is not None:
        layers = set(layers)
        if "name" not in layers:
            out.update(user_agents={}, platform=None)
        if "verify" not in layers:
            out.update(signatures={}, network=None, rdns=None)
        if "environment" not in layers:
            out["env"] = _env_from(evidence.get("env"), lambda hit: False)
        if "behavior" not in layers:
            out.update(behavior=None, assistive=None)
    return out


def with_behaviour(evidence, raw, rrweb):
    """The evidence with the behaviour layer's result, as verdict.judge runs it (not for a known Bot), kept on the
    evidence so the tables can judge it again with parts taken away."""
    needed, _ = verdict.needs_behavior(evidence)
    result = behavior.run(raw=raw, rrweb=rrweb, touch=evidence["touch"], turns=evidence.get("marks") or ()) \
        if needed and (raw or rrweb or evidence["touch"]) else None  # a phone is said to be one with no events too
    assistive = behavior.assistive_signs(raw) if raw else None
    return dict(evidence, behavior=result, assistive=assistive)


@functools.lru_cache(maxsize=None)
def rule_halves(rule_id):
    """The halves an environment rule reads: its own, and the half of each signal its match and report read (both of
    a signal that compares two halves)."""
    rule = env_rules.load_rules().rule(rule_id)
    read = predicate.paths(rule.match) + list(rule.report)
    return frozenset({rule.half}.union(*(COMPARED.get(path, {SIGNAL_HALVES.get(path.split(".")[0], PAGE)})
                                         for path in read)))


def _env_from(env, wanted):
    """An EnvResult with only the wanted hits (None stays None: not recorded)."""
    if env is None:
        return None
    return dataclasses.replace(env, hits=tuple(hit for hit in env.hits if wanted(hit)))


def page_starts(raw):
    """When each page view began, read from raw events tagged with their page: the first event of each run of
    events on one page (a page opened twice is two runs). The crawler check reads only these times."""
    starts, current = [], object()
    for event in raw:
        if event.get("pg") != current:
            current = event.get("pg")
            starts.append(event["t"])
    return starts


def _page(page):
    """verdict's page entry: the server half's Sec-Purpose of the page request, when the signals have it; and, for a
    page with a server half, its own report that a prefetch delivered it, or that its reports disagree on that (their
    merged report's mark, interception.settled), which rule 0 reads after the request's Sec-Purpose, as for a stored
    session (agentcake/evidence.py's in_advance; a recording keeps no prerender)."""
    headers = (page.get("nav") or {}).get("headers") or {}
    purpose = headers.get("sec-purpose")
    entry = {"sp": purpose} if purpose else {}
    auto = object_of(page.get("auto"))
    if page.get("nav") is not None:
        if object_of(auto.get(interception.FIELD)).get("deliveryType") == interception.PREFETCH_DELIVERY:
            entry[REPORTED] = stored_evidence.PREFETCH_PURPOSE
        elif auto.get(interception.DISPUTED) is True:
            entry[REPORTED] = interception.UNSURE
    return entry
