"""The side a verdict is shown on: its class and its percent never say opposite things (verdict.py rule 9, the user's
rule of 2026-12-06).

    shown(decided) -> the verdict as it is shown; decided(side) is the verdict with its percents (confidence.py), its
                      class the one the rules found (side None) or the side given
    recast(side, reasons) -> the reasons of a class the chances gave instead of the rules'

The percent is the chance of the side the class names (confidence.py). The chances can put a session on the other
side of what the rules found; it is then shown on the side they give, as long as that side is not an agent's (the
user's rule of 2026-11-13: what is not very sure is not an Agent):
- an Agent or a Human + agent whose agent's chance is under 50%, a human's behaviour outweighing what an agent left, is
  a Human, with the chance of a human; what the rules found stays in the reasons, beside behavior.outweighs;
- a Human whose own chance is under 50%, its behaviour's conclusion and the chance it scored pointing opposite ways,
  has no evidence that counts: a Human on limited evidence (not_sure), which shows no percent (behavior.both-ways).
A side given is decided again with that class, so that its name, segments, hand-offs and reasons are its own. Its
behaviour is read as the rules' class read it (the agent's part of an Agent's or a Human + agent's: confidence.py
read_as), so that a Human from an agent's side is as sure of the person as that side was unsure (100 less its
percent), and its behaviour layer is on the human's side; a Human whose chances are then under 50% goes on to limited
evidence. Under 50% is the percent shown: at 50 the two sides are even, and the class stays.
"""
from agentcake.detect.verdict_text import reason
from agentcake.units import PERCENT

HUMAN, AGENT, MIXED, NOT_SURE = "human", "agent", "mixed", "not_sure"
HALF = PERCENT // 2  # protocol: a percent under half says the other side is likelier
ON_THE_SIDE = {AGENT: HUMAN, MIXED: HUMAN, HUMAN: NOT_SURE}  # the side the chances give: never an agent's
STEPS = len(set(ON_THE_SIDE.values()))  # an agent's side to a Human, then a Human to limited evidence
SAYS = {HUMAN: "behavior.outweighs", NOT_SURE: "behavior.both-ways"}  # why, in the behaviour layer
RULED = ("behavior.overruled", "behavior.humanlike-cloud-agent")  # they say why it is an Agent: not on another side


def shown(decided):
    result = decided(None)
    for _ in range(STEPS):
        side = _side(result)
        if side is None:
            break
        result = decided(side)
    return result


def recast(side, reasons):
    """The reasons of a class the chances gave instead of the rules', less those that say why it is an agent's, with
    the one that says why it is on this side."""
    return [r for r in reasons if r["id"] not in RULED] + [reason(SAYS[side])]


def _side(result):
    percent = result.get("percent")
    return ON_THE_SIDE.get(result["class"]) if percent is not None and percent < HALF else None
