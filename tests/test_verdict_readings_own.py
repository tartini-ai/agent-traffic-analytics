"""What the visit's own evidence found stays found, and no reading kept apart rests on a signature a proxy may have
broken (owner list B4, 0.6.5; Codex's sixth review of B4, #2 to #4, and its seventh, #4 and #5).

    python3 -I -m unittest discover -s tests -p test_verdict_readings_own.py -v      (from the repository root)

A signature that does not verify but covers what a proxy may rewrite had its name checked by neither reverse DNS nor
an address range (issue #34 of the public repository, its outside contributor's); since PR #38 it is checked as one no
signature covers. A reading kept apart that lets a name stand on such a signature, checked by neither, is never kept,
whatever the counted reading found and whether or not an address was there (#2). A name the visit claims
that the counted reading unmasks by the visit's own signature (the page's or the server's: the counted reading holds
the line as the collector's) stays unmasked, as one its own address refutes does (#3). And of each layer, what the page
shows: a behaviour layer that saw both sides reads as an agent's (Human + agent, or the verdict's own side where the
timeline has no hand-off: api/reasons.py), surer of an agent than one that cannot tell (#4).

Seventh review: a name the counted reading verifies by the visit's own address (its range, reverse DNS) is not
unmasked by a reading kept apart, whose signature that does not verify (covering nothing a proxy may rewrite) kept it
from that check (#4). And a
reading with hand-offs, the visit read again included (owner list item 5), has its behaviour layer shown as Human +
agent whatever its state, so it is ranked so (#5).
"""
import json
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]
from test_verdict_readings_strength import BAIDUSPIDER, GOOGLE_AGENT, PROXY_COVERS, brief, readings, visit  # noqa: E402
from verdict_cases import (CHROME_LINUX, CHROME_MAC, GOOGLEBOT, NOWHERE, S, T0, behavior, declared,  # noqa: E402
                           first_address, forged, run, verified)
from agentcake.api import reasons  # noqa: E402
from agentcake.detect import verdict, verdict_readings  # noqa: E402

CLOUDFLARE = "web-bot-auth.cloudflare-browser-rendering-085.workers.dev"  # Cloudflare Browser Run's signer
AGENTS_RANGE = "google-user-triggered-agents"


def ids(found):
    return [(item["id"], item.get("source")) for item in found["reasons"]]


class TheProxyGap(unittest.TestCase):
    """#2: the reading kept apart let a Script bot's name stand on a server token a proxy may have broken (made by
    hand). Since PR #38 the token's name is checked as one no signature covers, by reverse DNS and the published
    ranges; where neither checks it, the name still stands on the token, and that reading is never kept."""

    def test_beside_a_verified_line_kept_apart(self):
        """Googlebot from outside its ranges and a line kept apart that Cloudflare Browser Run's key verifies: counted,
        an Agent Cloudflare verifies; kept apart, the address refutes Googlebot, which rests on the visit's own
        address, not on the token: kept, it names no one the line alone named."""
        case = visit(verified(CLOUDFLARE), GOOGLEBOT, server=forged("other.example", covers=PROXY_COVERS))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "verification"), ("agent", 99, "cloudflare-browser-run", "verified"))
        self.assertEqual(brief(alone, "verification", "impersonating"), ("agent", 99, "impersonation", "googlebot"))
        self.assertLessEqual({("verify.signature-proxy", "server"), ("verify.ip-mismatch", "collector")},
                             set(ids(alone)))
        self.assertEqual(found, alone)

    def test_a_name_its_range_verifies_beside_a_verified_line_kept_apart(self):
        """Google-Agent from its agents' range with the same token and line: kept apart, the range verifies the name,
        which rests on the visit's own address, not on the token, and the reading kept apart is kept, the line's
        Cloudflare name going with the line (Claude's review of the narrowing, #2: a name the address verifies lifts
        the guard as one it refutes does)."""
        case = visit(verified(CLOUDFLARE), GOOGLE_AGENT, server=forged("other.example", covers=PROXY_COVERS),
                     address=first_address(AGENTS_RANGE))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "verification"), ("agent", 99, "cloudflare-browser-run", "verified"))
        self.assertEqual(brief(alone, "name", "verification"), ("agent", 99, "google-agent", "verified"))
        self.assertLessEqual({("verify.signature-proxy", "server"), ("verify.ip-range", "collector")}, set(ids(alone)))
        self.assertEqual(found, alone)

    def test_a_name_no_range_checks_beside_a_verified_line_kept_apart(self):
        """The same with Baiduspider, which publishes no range: kept apart, its name stands on the token, checked by
        neither reverse DNS nor a range, and the counted reading is kept. So too with no address, in local mode, and
        from an operator's agent range, the operator's infrastructure, which checks no name (verify.ip-agent-range;
        Claude's review of the narrowing, #1)."""
        checked = set(verdict_readings.ADDRESS_VERIFIES + verdict_readings.ADDRESS_REFUTES)
        for address, mode, why in ((NOWHERE, "server", None),
                                   (first_address(AGENTS_RANGE), "server", "verify.ip-agent-range"),
                                   (None, "server", "verify.no-address"), (None, "local", "verify.local")):
            case = dict(visit(verified(CLOUDFLARE), BAIDUSPIDER, server=forged("other.example", covers=PROXY_COVERS),
                              address=address), mode=mode)
            with self.subTest(address=address, mode=mode):
                counted, alone, found = readings(case)
                self.assertEqual(brief(counted, "name", "verification"),
                                 ("agent", 99, "cloudflare-browser-run", "verified"))
                self.assertEqual(brief(alone, "name", "verification"), ("bot", 90, "baiduspider", "self_reported"))
                self.assertIn(("verify.signature-proxy", "server"), ids(alone))
                self.assertEqual([item for item, _ in ids(alone) if item in checked or item == why],
                                 [why] if why else [])
                self.assertEqual(found, counted)

    def test_the_address_checks_the_signatures_name_only(self):
        """The guard reads a reading's address reasons whole, whatever name they checked: it holds as the verification
        layer checks the address for one name only, the one the signature names (its signer, else the User-Agent's
        claim; judge-065's review of the guard). Manus, which publishes no range, signs the token, and the User-Agent
        claims Googlebot from one of Google's ranges: kept apart, no address reason, and the counted reading is kept.
        A check of the User-Agent's claim beside the signer's would verify Googlebot by that range and fail here."""
        case = visit(verified(CLOUDFLARE), GOOGLEBOT, server=forged("api.manus.im", covers=PROXY_COVERS),
                     address=first_address("google-common-crawlers"))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "verification"), ("agent", 99, "cloudflare-browser-run", "verified"))
        self.assertIn(("verify.signature-proxy", "server"), ids(alone))
        checked = set(verdict_readings.ADDRESS_VERIFIES + verdict_readings.ADDRESS_REFUTES)
        self.assertEqual([item for item in ids(alone) if item[0] in checked], [])
        self.assertEqual(found, counted)

    def test_with_reverse_dns_and_no_address(self):
        """No address, and reverse DNS that says the visitor is not Googlebot (Opus's case of B4, #1, with that):
        counted, the line's signature unmasks Googlebot; kept apart, the token's name is checked by reverse DNS too,
        which unmasks it as well, and the reading kept apart is kept."""
        case = dict(visit(forged("agent.example"), GOOGLEBOT, server=forged("other.example", covers=PROXY_COVERS),
                          address=None), rdns={"name": "googlebot", "verified": False})
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "verification", "impersonating"), ("agent", 99, "impersonation", "googlebot"))
        self.assertEqual(brief(alone, "verification", "impersonating"), ("agent", 99, "impersonation", "googlebot"))
        self.assertIn(("verify.rdns-mismatch", "collector"), ids(alone))
        self.assertNotEqual(counted, alone)
        self.assertEqual(found, alone)


class TheVisitsOwnRefutation(unittest.TestCase):
    """#3: a refutation the visit's own signature found stays."""

    def test_by_its_server_token(self):
        """Googlebot, a line kept apart declaring ChatGPT and a server token that does not verify, by a signer no
        product lists (made by hand). Counted, and without the line, the token unmasks Googlebot; kept apart, the
        line's signer disagrees with Googlebot, no name is agreed and the refutation is lost."""
        case = visit(declared("chatgpt.com"), GOOGLEBOT, server=forged("other.example"))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "impersonating"), ("agent", 99, "googlebot"))
        self.assertIn(("verify.signature-forged", "server"), ids(counted))
        self.assertEqual(brief(alone, "impersonating"), ("agent", 99, None))
        self.assertEqual(found, counted)


class WhatThePageShows(unittest.TestCase):
    """#4: Instinct's trace, a line kept apart that does not verify, and a behaviour the model cannot tell: a person's
    15 pointer moves over 30 seconds, then an agent's 5 clicks, no hand-off."""

    def test_a_behaviour_layer_that_saw_both_sides(self):
        result = behavior("unsure", run("human", 0, 30, 15, 0.05, acts=0), run("agent", 31, 36, 5, 0.9))
        result["segments"] = ([{"who": "human", "p": 0.05, "act_t": T0 + 2 * k * S} for k in range(15)]
                              + [{"who": "agent", "p": 0.9, "act_t": T0 + (31 + k) * S} for k in range(5)])
        result["timeline"]["handoffs"] = []
        case = visit(forged("agent.example"), CHROME_MAC, result=result, hits=("env.product.instinct",))
        counted, alone, found = readings(case)
        self.assertEqual([brief(each, "name") for each in (counted, alone)],
                         [("agent", 99, "instinct"), ("mixed", 99, "instinct")])
        shown = [[(layer["state"], layer["percent"]) for layer in
                  reasons.layers(json.dumps(each["layers"]), json.dumps(each["reasons"]), None, False, "agent")
                  if layer["layer"] == "behavior"] for each in (counted, alone)]
        self.assertEqual(shown, [[("unknown", None)], [("agent", 99)]])
        self.assertEqual(found, counted)


def behaviour_shown(found):
    """The behaviour layer as a session's page shows it (api/session.py: Human + agent with hand-offs)."""
    side = found["class"] if found["class"] in ("agent", "human") else None
    return [(layer["state"], layer["percent"]) for layer in
            reasons.layers(json.dumps(found["layers"]), json.dumps(found["reasons"]), None,
                           found["class"] == "mixed" and bool(found.get("handoffs")), side)
            if layer["layer"] == "behavior"]


class TheVisitsOwnVerification(unittest.TestCase):
    """Seventh review, #4: Google-Agent from its agents' range, a line kept apart that an unlisted signer's key
    verifies, and a server signature of another unlisted signer that does not verify (made by hand)."""

    def test_by_its_range(self):
        """Counted, the line's result is the visit's best and its address verifies Google-Agent; kept apart, the
        server signature, covering nothing a proxy may rewrite, unmasks Google-Agent by itself and checks no range."""
        case = visit(verified("signer.example"), GOOGLE_AGENT, address=first_address(AGENTS_RANGE),
                     server=forged("other.example", covers='"@authority"'))
        counted, alone, found = readings(case)
        self.assertEqual(brief(counted, "name", "verification"), ("agent", 99, "google-agent", "verified"))
        self.assertIn(("verify.ip-range", "collector"), ids(counted))
        self.assertEqual(brief(alone, "name", "impersonating"), ("agent", 99, None, "google-agent"))
        self.assertEqual(found, counted)

    def test_not_by_the_lines_signature_alone(self):
        """A name the counted reading verifies by the line's signature goes with the line (made by hand)."""
        kept = {"class": "agent", "percent": 99, "name": None, "impersonating": "google-agent", "layers": {},
                "reasons": [{"id": "verify.signature-forged", "source": "server"}]}
        counted = {"class": "agent", "percent": 99, "name": "google-agent", "verification": "verified",
                   "layers": {}, "reasons": [{"id": "verify.signature", "source": "collector"}]}
        self.assertIs(verdict_readings.chosen(kept, counted), kept)
        by_range = dict(counted, reasons=counted["reasons"] + [{"id": "verify.ip-range", "source": "collector"}])
        self.assertIs(verdict_readings.chosen(kept, by_range), by_range)


class WhatThePageShowsOfAReadingMadeAgain(unittest.TestCase):
    """Seventh review, #5: Chrome with Muse's trace from Google's agents' range, a forged ChatGPT line kept apart and a
    behaviour the model cannot tell: a person's 15 actions over 30 seconds, then an agent's click (made by hand)."""

    def case(self):
        result = behavior("unsure", run("human", 0, 30, 15, 0.05), run("agent", 31, 31, 1, 0.9))
        result["segments"] = ([{"who": "human", "p": 0.05, "act_t": T0 + 2 * k * S} for k in range(15)]
                              + [{"who": "agent", "p": 0.9, "act_t": T0 + 31 * S}])
        return visit(forged("chatgpt.com"), CHROME_LINUX, result=result, address=first_address(AGENTS_RANGE),
                     hits=("env.product.muse",))

    def test_its_hand_off(self):
        """Counted, Agent · Muse, the behaviour layer Unknown. Kept apart, Muse's rule made the person's run the
        agent's, so the visit is read again: Human + agent with a hand-off, whose behaviour layer the page shows as
        Human + agent 99% though its state is unsure, as the counted one's is: the counted reading stays."""
        made, real = [], verdict_readings.chosen

        def spy(kept, counted, again=None):
            made.append(again() if again else None)
            return real(kept, counted, again)

        with mock.patch.object(verdict_readings, "chosen", spy):
            found = verdict.decide(self.case())
        counted, _, _ = readings(self.case())
        [again] = made
        self.assertEqual(brief(again, "name", "human_run"), ("mixed", 99, "muse", True))
        self.assertEqual([layer["state"] for layer in (counted["layers"]["behavior"], again["layers"]["behavior"])],
                         ["unsure", "unsure"])
        self.assertEqual([behaviour_shown(each) for each in (counted, again)],
                         [[("unknown", None)], [("human_agent", 99)]])
        self.assertEqual(found, counted)

    def test_ranked_as_shown(self):
        """Hand-offs make a behaviour layer shown as Human + agent; without them it is ranked as before (made by
        hand)."""
        counted = {"class": "agent", "percent": 99, "name": "muse", "layers": {"behavior": {"state": "unsure"}},
                   "reasons": [], "handoffs": []}
        again = {"class": "mixed", "percent": 99, "name": "muse", "human_run": True, "reasons": [],
                 "layers": {"behavior": {"state": "unsure"}}, "handoffs": [{"t": T0 + 31 * S, "to": "agent"}]}
        self.assertIs(verdict_readings.chosen(again, counted), counted)
        no_hand_off = dict(again, handoffs=[])
        self.assertIs(verdict_readings.chosen(no_hand_off, counted), no_hand_off)


if __name__ == "__main__":
    unittest.main()
