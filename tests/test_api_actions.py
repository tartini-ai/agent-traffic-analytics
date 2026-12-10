"""The "All actions" list of GET /api/session/<id> and each actor's share of it (agentcake/api/actions.py), on the
actions agentcake/data/actions.json defines for the whole of AgentCake (detect/visitor_actions.py).

    python3 -I -m unittest discover -s tests -p test_api_actions.py -v      (from the AgentCake folder)

Sessions are written into a scratch CAKE_HOME as collect leaves them (cake.js's raw records and its page record). Keys
and typing on one field are one action, keys with no typing on a target another; a wheel and the scrolling it causes
are one scroll; a scroll the page made by itself is none, nor a touch of its own; a double click is its two clicks.
"""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api_client import contract_problems  # noqa: E402
from test_api_pages import Recorded, SITE, T0, page  # noqa: E402
from agentcake import streams  # noqa: E402
from agentcake.api import actions, session  # noqa: E402

PV = "pv1"


def rec(t, ty, **fields):
    """A made-up raw record at t ms after T0 (cake.js's field names)."""
    return {"t": t, "ty": ty, **fields}


class EveryAction(Recorded):
    def raw(self, sid, records):
        """A session of one page view holding these raw records ({"t" from T0, "ty", ...}), judged a human's."""
        stamped = [dict(record, t=T0 + record["t"]) for record in records]
        last = max(record["t"] for record in stamped)
        streams.append(self.con, sid, "env", [(T0, rec(T0, "page", n=1), PV)], last)
        streams.append(self.con, sid, "raw", [(record["t"], record, PV) for record in stamped], last)
        self.record(sid, "human", runs=[(T0, last, "human")], last_ms=last)
        return [action["what"] for action in self.detail(sid)["actions"] if not action["what"].startswith("Open ")]

    def test_keys_and_typing_on_one_field_are_one_action(self):
        typed = []
        for k in range(5):
            typed += [rec(1000 + 150 * k, "keydown", kc="letter", s="#email"),
                      rec(1005 + 150 * k, "input", len=k + 1, s="#email")]
        self.assertEqual(self.raw("typed", typed), ["Type in #email"])

    def test_a_key_with_no_typing_is_an_action_of_its_own_that_names_no_key(self):
        records = [rec(1000, "keydown", kc="enter", s="#search"),
                   rec(4000, "keydown", kc="tab", s="#email"),
                   rec(4005, "keydown", kc="tab", s="#email")]
        self.assertEqual(self.raw("keys", records), ["Key press on #search", "Key press on #email"])

    def test_a_wheel_and_the_scrolling_it_causes_are_one_scroll(self):
        records = [rec(1000, "wheel", dy=120, s="#main"), rec(1040, "scroll", y=120),
                   rec(1100, "wheel", dy=120, s="#main"), rec(1150, "scroll", y=240),
                   rec(1300, "scroll", y=300)]
        self.assertEqual(self.raw("wheeled", records), ["Scroll"])

    def test_a_scroll_the_page_made_by_itself_is_no_action_and_no_share(self):
        records = [rec(1000, "click", s="#buy"), rec(5000, "scroll", y=0),
                   rec(5100, "scroll", y=300)]
        self.assertEqual(self.raw("restored", records), ["Click #buy"])
        self.assertEqual(self.detail("restored")["session"]["share"], {"human": 100, "agent": 0, "unsure": 0})

    def test_a_double_click_is_its_two_clicks_and_a_touch_no_action_of_its_own(self):
        records = [rec(1000, "click", s="#size"), rec(1150, "click", s="#size"),
                   rec(1160, "dblclick", s="#size"), rec(3000, "touchstart"),
                   rec(3080, "touchend")]
        self.assertEqual(self.raw("clicked", records), ["Click #size", "Click #size"])


class ReplayFallbackAndSignals(Recorded):
    def test_rrweb_only_session_with_page_views_keeps_actions_without_duplicating_pages(self):
        rrweb = [{"type": 4, "timestamp": T0, "data": {"href": SITE + "/pricing"}},
                 {"type": 3, "timestamp": T0 + 1_000, "data": {"source": 2, "type": 2, "id": 7, "x": 5, "y": 5}},
                 {"type": 3, "timestamp": T0 + 2_500, "data": {"source": 2, "type": 2, "id": 9, "x": 8, "y": 8}}]
        streams.append(self.con, "rrweb-pv", "rrweb", [(e["timestamp"], e) for e in rrweb], T0 + 3_000)
        self.record("rrweb-pv", "human", views=[(PV, None, [(T0 + 500, "/pricing")])], last_ms=T0 + 3_000)
        body = self.detail("rrweb-pv")
        self.assertEqual(body["session"]["pages"], 1)
        self.assertEqual(body["session"]["share"], {"human": 100, "agent": 0, "unsure": 0})
        self.assertEqual(body["pages"], [page("/pricing", 500, 2_500, 2, "human")])
        self.assertEqual([(a["at_ms"], a["what"], a["page"]) for a in body["actions"]],
                         [(1_000, "Click", "/pricing"), (2_500, "Click", "/pricing")])
        listed = self.client.get("/api/sessions", range="all")
        self.assertEqual(listed.status, 200, listed.body)
        row = next(r for r in listed.body["results"] if r["id"] == "rrweb-pv")
        self.assertEqual(row["pages"], 1)
        self.assertEqual(row["share"], {"human": 100, "agent": 0, "unsure": 0})

    def test_idle_continuation_with_rrweb_only_input_keeps_actions_across_spa_routes(self):
        rrweb = [{"type": 4, "timestamp": T0, "data": {"href": SITE + "/pricing"}},
                 {"type": 3, "timestamp": T0 + 1_000, "data": {"source": 2, "type": 2, "id": 7, "x": 5, "y": 5}},
                 {"type": 3, "timestamp": T0 + 3_500, "data": {"source": 2, "type": 2, "id": 9, "x": 8, "y": 8}}]
        streams.append(self.con, "idle-rrweb", "rrweb", [(e["timestamp"], e) for e in rrweb], T0 + 4_000)
        signals = [(T0, {"t": T0, "ty": "session", "why": "idle"}, PV),
                   (T0, {"t": T0, "ty": "path", "p": "/pricing"}, PV),
                   (T0 + 3_000, {"t": T0 + 3_000, "ty": "path", "p": "/checkout"}, PV)]
        self.record("idle-rrweb", "human", views=[(PV, None, [(T0 + 4_000, "/checkout")])],
                    signals=signals, last_ms=T0 + 4_000)
        body = self.detail("idle-rrweb")
        self.assertEqual(body["session"]["pages"], 2)
        self.assertEqual(body["session"]["share"], {"human": 100, "agent": 0, "unsure": 0})
        self.assertEqual(body["pages"], [page("/pricing", 0, 3_000, 1, "human"),
                                         page("/checkout", 3_000, 1_000, 1, "human")])
        self.assertEqual([(a["at_ms"], a["page"]) for a in body["actions"]], [(1_000, "/pricing"), (3_500, "/checkout")])
        listed = self.client.get("/api/sessions", range="all")
        self.assertEqual(listed.status, 200, listed.body)
        row = next(r for r in listed.body["results"] if r["id"] == "idle-rrweb")
        self.assertEqual(row["pages"], 2)
        self.assertEqual(row["share"], {"human": 100, "agent": 0, "unsure": 0})

    def test_idle_continuation_typing_from_the_replay_does_not_merge_across_a_route(self):
        """Typing only the replay kept (a private field's keys never reach the raw stream) has no page view of its
        own: a route between two keystrokes still ends the first typing action."""
        rrweb = [{"type": 4, "timestamp": T0, "data": {"href": SITE + "/search"}},
                 {"type": 3, "timestamp": T0 + 900, "data": {"source": 5, "id": 7, "text": "*", "userTriggered": True}},
                 {"type": 3, "timestamp": T0 + 1_100, "data": {"source": 5, "id": 7, "text": "**", "userTriggered": True}}]
        streams.append(self.con, "idle-typing", "rrweb", [(e["timestamp"], e) for e in rrweb], T0 + 2_000)
        signals = [(T0, {"t": T0, "ty": "session", "why": "idle"}, PV),
                   (T0, {"t": T0, "ty": "path", "p": "/search"}, PV),
                   (T0 + 1_000, {"t": T0 + 1_000, "ty": "path", "p": "/checkout"}, PV)]
        self.record("idle-typing", "human", views=[(PV, None, [(T0 + 2_000, "/checkout")])],
                    signals=signals, last_ms=T0 + 2_000)
        body = self.detail("idle-typing")
        self.assertEqual(body["pages"], [page("/search", 0, 1_000, 1, "human"),
                                         page("/checkout", 1_000, 1_000, 1, "human")])
        self.assertEqual([(a["at_ms"], a["page"]) for a in body["actions"]], [(900, "/search"), (1_100, "/checkout")])

    def test_replay_typing_around_a_pages_first_batch_is_one_action(self):
        """The page's first known address (its first batch) starts the only page: input before it is on that page too,
        so two keystrokes around it are one typing action."""
        rrweb = [{"type": 4, "timestamp": T0, "data": {"href": SITE + "/search"}},
                 {"type": 3, "timestamp": T0 + 900, "data": {"source": 5, "id": 7, "text": "*", "userTriggered": True}},
                 {"type": 3, "timestamp": T0 + 1_100, "data": {"source": 5, "id": 7, "text": "**", "userTriggered": True}}]
        streams.append(self.con, "first-batch", "rrweb", [(e["timestamp"], e) for e in rrweb], T0 + 2_000)
        self.record("first-batch", "human", views=[(PV, None, [(T0 + 1_000, "/search")])], last_ms=T0 + 2_000)
        self.assertEqual([(a["at_ms"], a["page"]) for a in self.detail("first-batch")["actions"]], [(900, "/search")])

    def test_a_raw_record_whose_type_is_not_text_is_no_action(self):
        """A client other than cake.js can send a raw record whose ty is a list; the collector keeps any record with a
        time, and the judge's input leaves such a type out. The page and the list open, without it."""
        self.record("odd-type", "human", views=[(PV, T0, [])], inputs=[(T0 + 200, "click", PV)], last_ms=T0 + 1_000)
        streams.append(self.con, "odd-type", "raw", [(T0 + 500, {"t": T0 + 500, "ty": ["click"], "s": "#odd"}, PV)],
                       T0 + 1_000)
        self.con.commit()
        body = self.detail("odd-type")
        self.assertEqual([a["what"] for a in body["actions"]], ["Open /", "Click #target"])
        listed = self.client.get("/api/sessions", range="all")
        self.assertEqual(listed.status, 200, listed.body)

    def test_a_meta_event_whose_href_is_not_text_names_no_address(self):
        """A client other than cake.js can send a 0.3.x replay whose Meta event's href is a list, a number or an object
        (the collector keeps any event with a time): it is taken as no href, as a page record's path of another shape
        is none (pages.signals). The session list, the overview and the session page answer, the click listed."""
        hrefs = {"no-href": None, "list-href": [SITE + "/pricing"], "number-href": 5, "object-href": {"a": 1}}
        for sid, href in hrefs.items():
            meta = {"href": href} if href is not None else {}
            rrweb = [{"type": 4, "timestamp": T0, "data": meta},
                     {"type": 3, "timestamp": T0 + 1_000, "data": {"source": 2, "type": 2, "id": 7, "x": 5, "y": 5}}]
            streams.append(self.con, sid, "rrweb", [(e["timestamp"], e) for e in rrweb], T0 + 3_000)
            self.record(sid, "agent", last_ms=T0 + 3_000)
        for path, contract in (("/api/sessions", "sessions"), ("/api/overview", "overview")):
            answer = self.client.get(path, range="all")
            self.assertEqual((answer.status, contract_problems(answer.body, contract)), (200, []), path)
        rows = self.client.get("/api/sessions", range="all").body["results"]
        listed = {row["id"]: (row["pages"], row["share"]) for row in rows}
        expected = [(0, "Open /"), (1_000, "Click")]
        for sid in hrefs:
            with self.subTest(sid):
                self.assertEqual([(a["at_ms"], a["what"]) for a in self.detail(sid)["actions"]], expected)
                self.assertEqual(listed[sid], listed["no-href"])

    def test_an_event_json_cannot_read_here_is_left_out(self):
        """A replay event nested deeper than this Python's json reads (3.11 reads about 1,000 levels; a newer Python
        that stored it reads more) is left out: the session list answers, with the session's other actions."""
        rrweb = [{"type": 4, "timestamp": T0, "data": {"href": SITE + "/"}},
                 {"type": 3, "timestamp": T0 + 1_000, "data": {"source": 2, "type": 2, "id": 7, "x": 5, "y": 5}},
                 {"type": 3, "timestamp": T0 + 2_000, "data": {"source": 2, "type": 2, "id": 8, "x": 6, "y": 6}}]
        streams.append(self.con, "deep", "rrweb", [(e["timestamp"], e) for e in rrweb], T0 + 3_000)
        self.record("deep", "agent", last_ms=T0 + 3_000)
        unread, loads = json.dumps(rrweb[2], separators=(",", ":")), json.loads

        def shallow(text, *args, **keywords):
            if text == unread:
                raise RecursionError("maximum recursion depth exceeded while decoding a JSON array")
            return loads(text, *args, **keywords)

        with mock.patch.object(json, "loads", side_effect=shallow):
            listed = self.client.get("/api/sessions", range="all")
            shown = self.detail("deep")
        self.assertEqual((listed.status, contract_problems(listed.body, "sessions")), (200, []))
        self.assertEqual([(a["at_ms"], a["what"]) for a in shown["actions"]], [(0, "Open /"), (1_000, "Click")])

    def test_env_stream_is_read_once_per_tab_session(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, PV),
                   (T0 + 1_000, {"t": T0 + 1_000, "ty": "path", "p": "/pricing"}, PV)]
        self.record("once", "human", views=[(PV, None, [(T0 + 1_500, "/pricing")])],
                    inputs=[(T0 + 500, "click", PV), (T0 + 1_200, "click", PV)],
                    signals=signals, last_ms=T0 + 2_000)

        def env_reads(call):
            with mock.patch.object(streams, "read_events", wraps=streams.read_events) as spy:
                call()
            return sum(1 for c in spy.call_args_list if c.args[2] == ["env"])

        own = {"verdict": "human", "agent_turns": None, "evidence": None, "agent": None}
        self.assertEqual(env_reads(lambda: session.seen(self.con, "once", own, T0, 2_000, 2_000)), 1)
        self.assertEqual(env_reads(lambda: self.client.get("/api/sessions", range="all")), 1)
        self.assertEqual(env_reads(lambda: actions.taken(self.con, "once", "human", None, [])), 1)


class TheAgentsShare(unittest.TestCase):
    """The agent's share is its own actions' alone: an action moved between the person and unsure never moves it (a
    keypress outside a Human + agent tab's runs is unsure, the person's when the tab is a Human), and a half rounds down
    (Codex's review of owner list B4: 13% for the agent's one action of eight)."""

    @staticmethod
    def found(human, agent, unsure):
        whos = ["human"] * human + ["agent"] * agent + ["unsure"] * unsure
        return [actions.Action(T0 + t, "click", "#b", None, who) for t, who in enumerate(whos)]

    def test_one_action_of_eight_is_twelve_percent_whoever_took_the_rest(self):
        self.assertEqual(actions.share(self.found(3, 1, 4)), {"human": 38, "agent": 12, "unsure": 50})
        self.assertEqual(actions.share(self.found(4, 1, 3)), {"human": 50, "agent": 12, "unsure": 38})

    def test_a_page_opened_is_no_action(self):
        opened = actions.Action(T0, actions.OPEN, None, None, "agent")
        self.assertEqual(actions.share([opened] + self.found(1, 0, 0)), {"human": 100, "agent": 0, "unsure": 0})


if __name__ == "__main__":
    unittest.main()
