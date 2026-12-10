"""Which of a session's soft environment traces count (rule 4 of verdict.py): a soft trace needs company.

    counted(soft, hard, says_agent, settings) -> [the soft hits that count], in the order of soft
    weighed(soft, hard, says_agent, settings) -> (counted(), [the soft hits only seen]), each in the order of soft

soft: the session's soft hits; hard: its hard hits (automation and spoofing that overrule, and the other hard traces);
says_agent: the behaviour model judged an agent and no assistive tool made that doubtful; settings: verdict.json.

A rule outside every family counts with another hit outside every family that is not weak, or with agent
behaviour; a family's hit is no company for it (the DevTools-protocol leak beside a Chromium-only brand list, say,
stays alone). The rules of one family (env_rules.json legend.families) are one kind of evidence however many of them
hold: they count with agent behaviour, or with a hit of a rule outside the family whose kind and id are not among
what the family's own collisions leave too (verdict.json families); a hit of another family counts only when that
family's collisions do not leave this one's hits either, so two families back each other or neither. The
rules for a computer passing as a phone or tablet are such a family: Chrome DevTools' device emulation and user-agent
switchers, which people use, make all of them hold and leave other spoofing traces and the DevTools-protocol leak. So
are the rules for a browser that draws in software or reports only the Chromium brand: a person's virtual machine
without a GPU running a Linux distribution's Chromium holds them at once, and DevTools adds the DevTools-protocol leak.
A family's hits never take company away from the other rules, so adding one can only add an Agent where a trace of
another kind stood beside it, and a session with no family hit is judged exactly as before.

Each kind counts as a whole or not at all, on its own terms: the rules outside every family together, each family's
together. So one kind can count while another beside it does not: two rules outside every family back each other,
while a family whose collisions leave both of them has no company in them. Only the hits that count are evidence;
whether any counts is what 0.6.4's yes or no was. Beside evidence that counts (a hard hit, or a soft hit that counts)
a soft hit that does not was only seen: verdict.py lists it in no side's tone. Where nothing counts, none was only
seen: the soft hits lean to an agent (the environment layer is unsure). A listed Bot's class is its list's, and
verdict.py weighs none of its traces: its reasons are as in 0.6.4.
"""


def counted(soft, hard, says_agent, settings):
    """The soft hits that count (see the module docstring), in the order of soft."""
    hits = list(soft) + list(hard)
    others = {found.rule for found in hits if not found.family}
    lone_ones_count = says_agent or len(others) > 1  # the rules outside every family, together
    families = settings["families"]
    backed = {family for family in {found.family for found in soft if found.family}
              if says_agent or any(_backs(families, family, [mine for mine in soft if mine.family == family], found)
                                   for found in hits if found.family != family)}
    return [found for found in soft if (found.family in backed if found.family else lone_ones_count)]


def weighed(soft, hard, says_agent, settings):
    """(the soft hits that count, those only seen), each in the order of soft (see the module docstring)."""
    counting = counted(soft, hard, says_agent, settings)
    return counting, ([found for found in soft if found not in counting] if hard or counting else [])


def _backs(families, family, own, found):
    """Whether a hit outside the family backs it: one the family's collisions do not leave too, and, from another
    family, only when that family's collisions do not leave this one's hits either (two families back each other or
    neither)."""
    if not _foreign(families[family], found):
        return False
    return found.family is None or any(_foreign(families[found.family], mine) for mine in own)


def _foreign(alike, found):
    return found.kind not in alike["kinds"] and found.rule not in alike["rules"]
