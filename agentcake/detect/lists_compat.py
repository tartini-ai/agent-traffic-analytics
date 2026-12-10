"""Resolve retired product IDs in previously downloaded list snapshots, and the names that verdicts kept."""


def canonical_names(names, retired_ids):
    """Move the former entry's User-Agent patterns to the canonical entry when both exist."""
    entries = {entry["id"]: entry for entry in names}
    for retired_id, canonical_id in retired_ids.items():
        retired = entries.get(retired_id)
        canonical = entries.get(canonical_id)
        if retired is None or canonical is None:
            continue
        merged = dict(canonical, patterns=canonical["patterns"] + retired["patterns"],
                      sources=list(dict.fromkeys(canonical["sources"] + retired["sources"])))
        if "evidence" in retired:
            merged.setdefault("evidence", retired["evidence"])
        entries[canonical_id] = merged
        del entries[retired_id]
    return entries


def named_ids(entries):
    """{name: list id} of the names a stored verdict may hold: each entry's name, and for a name no entry has now, the
    text of the User-Agent pattern it is (a regular expression's aside): the name a verdict judged before its entry
    was renamed kept, as claude-agent was named after its token, Claude-Agent, until 0.6.5 named it Claude Duet. A name
    that several entries have, or several entries' patterns, stands for none."""
    found = {}
    for list_id, entry in entries.items():
        found.setdefault(entry["name"], set()).add(list_id)
    patterns = {}
    for list_id, entry in entries.items():
        for pattern in entry["patterns"]:
            if pattern["match"] != "regex" and pattern["text"] not in found:
                patterns.setdefault(pattern["text"], set()).add(list_id)
    return {name: ids.pop() for name, ids in {**found, **patterns}.items() if len(ids) == 1}
