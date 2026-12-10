"""A declared name checked by the visit's address, and the published range the address is in: the address half of
the verification layer (split from verdict_identity.py, whose docstring describes the whole layer).

A name holds when reverse DNS confirms it, or when the address is in a range its operator publishes for it
(ip_ranges.json "verifies"). Reverse DNS that says otherwise, or an address outside every range that could verify the
name, is an impersonation. Only self-reported: local mode (every visit comes from this computer), no address (also one
the address check found to be a CDN's: address_check.py), or a name no published range or reverse DNS speaks of.
Whatever the name, an address in an operator's published agent range is that operator's infrastructure, and one in a
bot range is reported.

    verify_name(entry, evidence, lists_, found, signed) -> the Identity's fields the check decides
    infrastructure(evidence, found) -> the same for a visit that declares no name

found is verdict_identity's collector of reasons and candidates (add, candidate).
"""
from agentcake.detect.verdict_text import reason

LOCAL_MODE = "local"
VERIFIED, SELF_REPORTED, IMPERSONATION = "verified", "self_reported", "impersonation"  # verdict_identity's statuses
AGENT, BOT = "agent", "bot"  # the published ranges' kinds (ip_ranges.json)


def verify_name(entry, evidence, lists_, found, signed):
    """Check a declared name against reverse DNS, then the ranges; signed: a signature said why it is self-reported."""
    rdns = evidence.get("rdns")
    if rdns and rdns.get("name") == entry["id"]:
        if rdns.get("verified"):
            found.add(reason("verify.rdns", "collector", entry["id"], name=entry["name"]))
            found.candidate(entry, "rdns", "rdns")
            return {"entry": entry, "status": VERIFIED, "via": "rdns", "evidence": ("rdns",)}
        found.add(reason("verify.rdns-mismatch", "collector", entry["id"], name=entry["name"]))
        return {"status": IMPERSONATION, "impersonating": entry, "evidence": ("impersonation",)}
    self_reported = {"entry": entry, "status": SELF_REPORTED, "evidence": ("declared",)}
    if evidence.get("mode") == LOCAL_MODE:
        found.add(reason("verify.local"))
        return self_reported
    network = evidence.get("network")
    if network is None:
        found.add(_no_address(evidence.get("address_check") or {}))
        return self_reported
    matched = next((item for item in _published_ranges(network) if entry["id"] in (item.get("verifies") or [])), None)
    if matched:
        found.add(reason("verify.ip-range", "collector", matched["range_id"], range=matched["range"],
                         operator=matched["operator"], name=entry["name"]))
        found.candidate(entry, "ip", "ip_range", range=matched["range_id"])
        return {"entry": entry, "status": VERIFIED, "via": "ip", "evidence": ("ip_range",)}
    infrastructure = _agent_range(network, found)  # an operator's agent range settles the infrastructure anyway
    publishers = [spec for spec in lists_.raw_ranges() if entry["id"] in spec.get("verifies", [])]
    if publishers:
        found.add(reason("verify.ip-mismatch", "collector", publishers[0]["id"], name=entry["name"],
                         operator=publishers[0].get("operator")))
        return _with_range({"status": IMPERSONATION, "impersonating": entry, "evidence": ("impersonation",)},
                           infrastructure)
    if not signed and not entry.get("browser"):  # which browser the page is open in is no claim to verify
        found.add(reason("verify.no-range", None, entry["id"], name=entry["name"]))
    return _with_range(self_reported, infrastructure)


def _no_address(checked):
    """Why there is no address to check a name against: none was read, or the one read is a CDN's (address_check.py
    found most of the latest sessions in a CDN's ranges, so the session is judged as if it had none)."""
    if checked.get("misconfigured"):
        return reason("verify.address-cdn", "collector", checked["cdn"], cdn=checked["cdn"],
                      sessions=checked["sessions"])
    return reason("verify.no-address")


def _with_range(result, infrastructure):
    """The result with the operator's agent range the address is in, when it is in one: certain infrastructure."""
    if not infrastructure:
        return result
    return dict(result, infrastructure=infrastructure, evidence=result["evidence"] + ("ip_range",))


def _published_ranges(network):
    """Every published agent or bot range holding the address (older stored rows hold only the top-level fields)."""
    if not network:
        return ()
    if network.get("ranges") is not None:
        return network["ranges"]
    return (network,) if (network.get("range_id") or network.get("range_kind") or network.get("verifies")) else ()


def _agent_range(network, found):
    """The published agent range holding the address as the operator's infrastructure, its reason listed; None when
    the address is in none."""
    matched = next((item for item in _published_ranges(network) if item.get("range_kind") == AGENT), None)
    if not matched:
        return None
    found.add(reason("verify.ip-agent-range", "collector", matched["range_id"], range=matched["range"],
                     operator=matched["operator"]))
    return {"operator": matched["operator"], "range": matched["range"], "range_id": matched["range_id"]}


def infrastructure(evidence, found):
    """Nothing declares a name: an address in an operator's published agent range is still its infrastructure."""
    network = evidence.get("network") or {}
    if evidence.get("mode") == LOCAL_MODE:
        found.add(reason("verify.local"))
        return {}
    infrastructure = _agent_range(network, found)
    if infrastructure:
        return {"infrastructure": infrastructure, "evidence": ("ip_range",)}
    bot = next((item for item in _published_ranges(network) if item.get("range_kind") == BOT), None)
    if bot:
        found.add(reason("verify.ip-bot-range", "collector", bot["range_id"], range=bot["range"],
                         operator=bot["operator"]))
    return {}
