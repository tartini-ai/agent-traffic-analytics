"""The pages of a session in GET /api/session/<id> (agentcake/api/pages.py): in the order they opened, the first
the entry page and the last the exit page, each with when it opened, how long the visit stayed, its actions and who
took them.

    python3 -I -m unittest discover -s tests -p test_api_pages.py -v      (from the AgentCake folder)

Sessions are written into a scratch CAKE_HOME the way collect and judging.py leave them: cake.js's page and path
records in the signals stream, its raw input, a batch row per upload with the page's address then (batches.url), the
verdict's segments. A page view is a page; a single-page app's new path is a new page from its path record (or from
the first batch carrying a new address or query in older recordings); a session with nothing to go by has one page,
its own address. A page lasts until the next one opens, the last one until the session's end. Who acted on a page is
named as the session categories name it: a human, an agent only, both (human_agent), unknown; a page without actions
names nobody (None). A cake 0.3.x recording's pages are its rrweb Meta events. The counts hold every action, not only
the ones "All actions" lists. The fixed test library's recorded sessions answer the contract with pages that add up.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api_client import Client, contract_problems  # noqa: E402
import cake_home  # noqa: E402
from agentcake import config, judging, store, streams  # noqa: E402
from agentcake.datafiles import sizes  # noqa: E402
from agentcake.api import actions, answers  # noqa: E402

T0 = 1_794_600_000_000
SITE = "https://shop.example"
OPEN = "Open "


def page(path, at_ms, duration_ms, n_actions, who):
    return {"path": path, "at_ms": at_ms, "duration_ms": duration_ms, "actions": n_actions, "who": who}


class Recorded(unittest.TestCase):
    """Sessions written into a scratch CAKE_HOME and asked for through the local listener's view."""

    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key="ck_pages", disk_min_free_mb=0)
        self.con = store.db()
        self.addCleanup(self.con.close)
        self.client = Client()

    def record(self, sid, verdict_class, views=(), inputs=(), runs=(), last_ms=None, url=None, signals=()):
        """views: (pv, page record time or None, [(batch time, address)]); inputs: (time, raw type, pv);
        runs: (start, end, actor); signals: (time, env record dict, pv). The session's last action is last_ms."""
        times = [t for _, start, batches in views for t in [start] + [b for b, _ in batches] if t is not None]
        times += [t for t, _, _ in signals if t is not None]
        last = last_ms if last_ms is not None else max([t for t, _, _ in inputs] + times + [T0])
        for pv, start, batches in views:
            if start is not None:
                streams.append(self.con, sid, "env", [(start, {"t": start, "ty": "page", "n": 1}, pv)], last)
            for seq, (t, address) in enumerate(batches):
                recv = T0 if t is None else t
                self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, t, url, why, n_rrweb, n_raw, n_env) "
                                 "VALUES(?, ?, ?, ?, ?, ?, 'timer', 0, 0, 0)", (sid, pv, seq, recv, t, SITE + address))
        if signals:
            streams.append(self.con, sid, "env", list(signals), last)
        if inputs:
            streams.append(self.con, sid, "raw", [(t, {"t": t, "ty": ty, "s": "#target"}, pv) for t, ty, pv in inputs],
                           last)
        self.con.executemany("INSERT INTO segments(session_id, t_start, t_end, actor) VALUES(?, ?, ?, ?)",
                             [(sid, *run) for run in runs])
        self.con.execute("INSERT INTO sessions(id, start_ms, end_ms, url, origin, is_test, verdict_class, judged_ms, "
                         "first_action_ms, last_action_ms, model_version) VALUES(?, ?, ?, ?, 'site', 0, ?, ?, ?, ?, ?)",
                         (sid, T0, last, url and SITE + url, verdict_class, last, T0, last, judging.model_version()))
        self.con.commit()

    def detail(self, sid):
        answer = self.client.get(f"/api/session/{sid}")
        self.assertEqual(answer.status, 200, answer.body)
        self.assertEqual(contract_problems(answer.body, "session"), [])
        return answer.body

    def pages(self, sid):
        return self.detail(sid)["pages"]


class PageViews(Recorded):
    def test_each_page_view_is_a_page_in_the_order_it_opened(self):
        self.record("shop", "human",
                    views=[("pv1", T0, [(T0 + 300, "/")]), ("pv2", T0 + 6_000, [(T0 + 6_300, "/item?id=7")]),
                           ("pv3", T0 + 15_000, [(T0 + 15_300, "/cart")])],
                    inputs=[(T0 + 1_000, "click", "pv1"), (T0 + 4_000, "click", "pv1"), (T0 + 9_000, "input", "pv2"),
                            (T0 + 17_000, "click", "pv3"), (T0 + 20_000, "wheel", "pv3")],
                    runs=[(T0, T0 + 20_000, "human")])
        pages = self.pages("shop")
        self.assertEqual(pages, [page("/", 0, 6_000, 2, "human"), page("/item?id=7", 6_000, 9_000, 1, "human"),
                                 page("/cart", 15_000, 5_000, 2, "human")])
        self.assertEqual((pages[0]["path"], pages[-1]["path"]), ("/", "/cart"), "entry page, exit page")

    def test_one_page_lasts_the_whole_session(self):
        self.record("one", "human", views=[("pv1", T0, [(T0 + 500, "/landing?ref=mail")])],
                    inputs=[(T0 + 2_000, "click", "pv1"), (T0 + 5_000, "click", "pv1"), (T0 + 8_000, "click", "pv1")])
        self.assertEqual(self.pages("one"), [page("/landing?ref=mail", 0, 8_000, 3, "human")])

    def test_a_visit_with_nothing_to_go_by_is_one_page_its_own_address(self):
        self.record("old", "human", last_ms=T0 + 4_000, url="/hello?ref=mail")
        self.assertEqual(self.pages("old"), [page("/hello?ref=mail", 0, 4_000, 0, None)])

    def test_a_page_view_whose_record_never_came_starts_at_its_first_action(self):
        self.record("lab", "agent", views=[("pv1", None, [(T0 + 3_000, "/form")]), ("pv2", None, [(T0 + 9_000, "/done")])],
                    inputs=[(T0 + 1_000, "click", "pv1"), (T0 + 2_500, "click", "pv1"), (T0 + 7_000, "click", "pv2")],
                    last_ms=T0 + 9_000)
        self.assertEqual(self.pages("lab"), [page("/form", 0, 6_000, 2, "agent"), page("/done", 6_000, 2_000, 1, "agent")])


class SinglePageApp(Recorded):
    def test_a_new_address_is_a_new_page_from_the_first_batch_that_carries_it(self):
        self.record("spa", "human",
                    views=[("pv1", T0, [(T0 + 2_000, "/app"), (T0 + 4_000, "/app"), (T0 + 6_000, "/app/cart"),
                                        (T0 + 8_000, "/app/cart"), (T0 + 10_000, "/app?tab=2")])],
                    inputs=[(T0 + 1_000, "click", "pv1"), (T0 + 5_000, "click", "pv1"), (T0 + 7_000, "click", "pv1"),
                            (T0 + 9_000, "click", "pv1"), (T0 + 11_000, "click", "pv1")],
                    last_ms=T0 + 12_000)
        body = self.detail("spa")
        self.assertEqual(body["pages"], [page("/app", 0, 6_000, 2, "human"), page("/app/cart", 6_000, 4_000, 2, "human"),
                                         page("/app?tab=2", 10_000, 2_000, 1, "human")])
        listed = {action["at_ms"]: action for action in body["actions"]}
        self.assertEqual(listed[0]["what"], OPEN + "/app")
        self.assertEqual([listed[ms]["page"] for ms in (5_000, 7_000, 11_000)], ["/app", "/app/cart", "/app?tab=2"],
                         "every action names the page it was taken on")

    def test_multiple_spa_paths_in_one_batch_keep_every_route_and_attribute_clicks(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0 + 1_000, {"t": T0 + 1_000, "ty": "path", "p": "/pricing"}, "pv1"),
                   (T0 + 2_000, {"t": T0 + 2_000, "ty": "path", "p": "/signup"}, "pv1"),
                   (T0 + 3_000, {"t": T0 + 3_000, "ty": "path", "p": "/checkout"}, "pv1"),
                   (T0 + 4_000, {"t": T0 + 4_000, "ty": "path", "p": "/pricing"}, "pv1")]
        inputs = [(T0 + 500, "click", "pv1"), (T0 + 1_500, "click", "pv1"), (T0 + 2_500, "click", "pv1"),
                  (T0 + 3_500, "click", "pv1"), (T0 + 4_200, "click", "pv1")]
        self.record("spa-one-batch", "human", views=[("pv1", None, [(T0 + 4_500, "/pricing")])],
                    inputs=inputs, signals=signals, last_ms=T0 + 4_500)
        body = self.detail("spa-one-batch")
        self.assertEqual(body["session"]["pages"], 5)
        self.assertEqual(body["pages"], [page("/", 0, 1_000, 1, "human"),
                                         page("/pricing", 1_000, 1_000, 1, "human"),
                                         page("/signup", 2_000, 1_000, 1, "human"),
                                         page("/checkout", 3_000, 1_000, 1, "human"),
                                         page("/pricing", 4_000, 500, 1, "human")])
        clicks = [a for a in body["actions"] if not a["what"].startswith(OPEN)]
        self.assertEqual([a["page"] for a in clicks], ["/", "/pricing", "/signup", "/checkout", "/pricing"])
        self.assertEqual(body["actions"][0]["what"], OPEN + "/")

    def test_returning_to_previous_route_within_one_batch_keeps_the_round_trip(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0 + 1_000, {"t": T0 + 1_000, "ty": "path", "p": "/pricing"}, "pv1"),
                   (T0 + 2_000, {"t": T0 + 2_000, "ty": "path", "p": "/"}, "pv1")]
        self.record("spa-return", "human",
                    views=[("pv1", None, [(T0 + 500, "/"), (T0 + 2_500, "/")])],
                    inputs=[(T0 + 200, "click", "pv1"), (T0 + 1_500, "click", "pv1"), (T0 + 2_200, "click", "pv1")],
                    signals=signals, last_ms=T0 + 2_500)
        body = self.detail("spa-return")
        self.assertEqual(body["pages"], [page("/", 0, 1_000, 1, "human"),
                                         page("/pricing", 1_000, 1_000, 1, "human"),
                                         page("/", 2_000, 500, 1, "human")])
        clicks = [a for a in body["actions"] if not a["what"].startswith(OPEN)]
        self.assertEqual([a["page"] for a in clicks], ["/", "/pricing", "/"])

    def test_spa_path_enriches_query_without_duplicating_and_keeps_query_only_changes(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0 + 2_000, {"t": T0 + 2_000, "ty": "path", "p": "/item"}, "pv1")]
        self.record("spa-query", "human",
                    views=[("pv1", None, [(T0 + 500, "/"), (T0 + 2_500, "/item?id=7"), (T0 + 5_000, "/item?id=8")])],
                    inputs=[(T0 + 1_000, "click", "pv1"), (T0 + 2_200, "click", "pv1"), (T0 + 5_500, "click", "pv1")],
                    signals=signals, last_ms=T0 + 5_500)
        body = self.detail("spa-query")
        self.assertEqual(body["pages"], [page("/", 0, 2_000, 1, "human"),
                                         page("/item?id=7", 2_000, 3_000, 1, "human"),
                                         page("/item?id=8", 5_000, 500, 1, "human")])
        clicks = [a for a in body["actions"] if not a["what"].startswith(OPEN)]
        self.assertEqual([a["page"] for a in clicks], ["/", "/item?id=7", "/item?id=8"])

    def test_fast_spa_redirect_before_first_batch_preserves_landing_and_query(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0 + 20, {"t": T0 + 20, "ty": "path", "p": "/login"}, "pv1")]
        self.record("spa-redirect", "human",
                    views=[("pv1", None, [(T0 + 50, "/login?next=/")])],
                    inputs=[(T0 + 100, "click", "pv1")], signals=signals, last_ms=T0 + 100)
        body = self.detail("spa-redirect")
        self.assertEqual(body["pages"], [page("/", 0, 20, 0, None), page("/login?next=/", 20, 80, 1, "human")])
        self.assertEqual(body["actions"][0]["what"], OPEN + "/")
        self.assertEqual(body["actions"][1]["page"], "/login?next=/")

    def test_sub_millisecond_float_timestamps_separate_actions_across_route_change(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0 + 2_000.8, {"t": T0 + 2_000.8, "ty": "path", "p": "/pricing"}, "pv1")]
        self.record("spa-float", "human",
                    views=[("pv1", None, [(T0 + 500, "/")])],
                    inputs=[(T0 + 2_000.2, "click", "pv1"), (T0 + 2_000.8, "click", "pv1")],
                    signals=signals, last_ms=T0 + 3_000)
        body = self.detail("spa-float")
        self.assertEqual([(p["path"], p["actions"]) for p in body["pages"]], [("/", 1), ("/pricing", 1)])
        clicks = [a for a in body["actions"] if not a["what"].startswith(OPEN)]
        self.assertEqual([a["page"] for a in clicks], ["/", "/pricing"])

    def test_exact_timestamp_tie_keeps_open_on_initial_page_and_actions_on_new_route(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0, {"t": T0, "ty": "path", "p": "/dashboard"}, "pv1")]
        self.record("spa-tie", "human",
                    views=[("pv1", None, [(T0 + 500, "/dashboard")])],
                    inputs=[(T0 + 1_000, "click", "pv1")], signals=signals, last_ms=T0 + 1_000)
        body = self.detail("spa-tie")
        self.assertEqual(body["pages"], [page("/", 0, 0, 0, None), page("/dashboard", 0, 1_000, 1, "human")])
        self.assertEqual(body["actions"][0]["what"], OPEN + "/")
        self.assertEqual(body["actions"][0]["page"], "/")
        self.assertEqual(body["actions"][1]["page"], "/dashboard")

    def test_scroll_and_keyboard_actions_do_not_merge_across_spa_route_change(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0 + 1_200, {"t": T0 + 1_200, "ty": "path", "p": "/pricing"}, "pv1"),
                   (T0 + 3_200, {"t": T0 + 3_200, "ty": "path", "p": "/signup"}, "pv1")]
        inputs = [(T0 + 1_000, "wheel", "pv1"), (T0 + 1_400, "wheel", "pv1"),
                  (T0 + 3_000, "keydown", "pv1"), (T0 + 3_400, "input", "pv1")]
        self.record("spa-merge", "human", views=[("pv1", None, [(T0 + 4_000, "/signup")])],
                    inputs=inputs, signals=signals, last_ms=T0 + 4_000)
        body = self.detail("spa-merge")
        self.assertEqual([(p["path"], p["actions"]) for p in body["pages"]], [("/", 1), ("/pricing", 2), ("/signup", 1)])
        taken = [(a["at_ms"], a["page"]) for a in body["actions"] if not a["what"].startswith(OPEN)]
        self.assertEqual(taken, [(1_000, "/"), (1_400, "/pricing"), (3_000, "/pricing"), (3_400, "/signup")])

    def test_duplicate_paths_delayed_path_after_batch_and_untimed_first_batch(self):
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                   (T0 + 1_000, {"t": T0 + 1_000, "ty": "path", "p": "/a"}, "pv1"),
                   (T0 + 1_500, {"t": T0 + 1_500, "ty": "path", "p": "/a"}, "pv1"),
                   (T0 + 2_600, {"t": T0 + 2_600, "ty": "path", "p": "/pricing"}, "pv1")]
        self.record("spa-dedup", "human", views=[("pv1", None, [(T0 + 2_500, "/pricing")])],
                    signals=signals, last_ms=T0 + 3_000)
        self.assertEqual([(p["path"], p["at_ms"]) for p in self.pages("spa-dedup")],
                         [("/", 0), ("/a", 1_000), ("/pricing", 2_500)])
        self.record("untimed-legacy", "human",
                    views=[("pv1", None, [(None, "/legacy?x=1"), (T0 + 2_000, "/legacy/next")])],
                    inputs=[(T0 + 500, "click", "pv1")], last_ms=T0 + 3_000)
        self.assertEqual([p["path"] for p in self.pages("untimed-legacy")], ["/legacy?x=1", "/legacy/next"])
        self.record("untimed-signal", "human", views=[("pv1", None, [(None, "/home?ref=mail")])],
                    signals=[(T0, {"t": T0, "ty": "page", "n": 1, "p": "/home"}, "pv1")],
                    inputs=[(T0 + 500, "click", "pv1")], last_ms=T0 + 1_000)
        self.assertEqual([p["path"] for p in self.pages("untimed-signal")], ["/home?ref=mail"])

    def test_continuation_session_with_rrweb_meta_does_not_duplicate_pages(self):
        streams.append(self.con, "cont", "rrweb",
                       [(T0, {"type": 4, "timestamp": T0, "data": {"href": SITE + "/pricing"}})], T0 + 1_000)
        signals = [(T0, {"t": T0, "ty": "session", "why": "idle"}, "pv1"),
                   (T0 + 500, {"t": T0 + 500, "ty": "path", "p": "/pricing"}, "pv1")]
        self.record("cont", "human", views=[("pv1", None, [(T0 + 1_000, "/pricing")])],
                    signals=signals, last_ms=T0 + 1_000)
        body = self.detail("cont")
        self.assertEqual([p["path"] for p in body["pages"]], ["/pricing"])
        self.assertEqual(body["session"]["pages"], 1)
        listed = self.client.get("/api/sessions", range="all")
        self.assertEqual(listed.status, 200, listed.body)
        row = next(r for r in listed.body["results"] if r["id"] == "cont")
        self.assertEqual(row["pages"], 1)

    def test_double_slash_path_and_invalid_batch_url_keep_true_routes(self):
        self.record("dbl-slash", "human", views=[("pv1", None, [(T0 + 500, "//pricing")])],
                    signals=[(T0, {"t": T0, "ty": "path", "p": "//pricing"}, "pv1")], last_ms=T0 + 1_000)
        self.assertEqual([p["path"] for p in self.pages("dbl-slash")], ["//pricing"])
        self.record("bad-url", "human",
                    signals=[(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1")], last_ms=T0 + 1_000)
        self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, t, url, why, n_rrweb, n_raw, n_env) "
                         "VALUES('bad-url', 'pv1', 0, ?, ?, 'https://[', 'timer', 0, 0, 0)", (T0 + 500, T0 + 500))
        self.con.commit()
        body = self.detail("bad-url")
        self.assertEqual(body["pages"][0]["path"], "/")
        self.assertEqual(body["actions"][0]["what"], OPEN + "/")

    def test_an_empty_batch_address_is_the_root_as_a_sessions_own_address_is(self):
        self.record("empty-url", "human", views=[("pv1", T0, [])], inputs=[(T0 + 200, "click", "pv1")],
                    last_ms=T0 + 1_000)
        self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, t, url, why, n_rrweb, n_raw, n_env) "
                         "VALUES('empty-url', 'pv1', 0, ?, ?, '', 'timer', 0, 0, 0)", (T0 + 100, T0 + 100))
        self.con.commit()
        body = self.detail("empty-url")
        self.assertEqual(body["pages"], [page("/", 0, 1_000, 1, "human")])
        self.assertEqual(body["actions"][0]["what"], OPEN + "/")

    def test_a_pathname_longer_than_a_batch_address_holds_stays_one_page(self):
        long_path = "/p/" + "a" * 600  # the page record keeps it whole; the collector cuts a batch's u to its cap
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": long_path}, "pv1")]
        self.record("long-path", "human", inputs=[(T0 + 200, "click", "pv1"), (T0 + 900, "click", "pv1")],
                    signals=signals, last_ms=T0 + 1_000)
        cut = (SITE + long_path)[:sizes()["max_chars"]["url"]]
        self.con.executemany("INSERT INTO batches(session_id, pv, seq, recv_ms, t, url, why, n_rrweb, n_raw, n_env) "
                             "VALUES('long-path', 'pv1', ?, ?, ?, ?, 'timer', 0, 0, 0)",
                             [(0, T0 + 500, T0 + 500, cut), (1, T0 + 950, T0 + 950, cut)])
        self.con.commit()
        body = self.detail("long-path")
        self.assertEqual(body["pages"], [page(long_path, 0, 1_000, 2, "human")])
        self.assertEqual({action["page"] for action in body["actions"]}, {long_path})

    def test_a_batch_address_cut_in_its_query_is_its_own_page(self):
        """A "?" in a cut address shows its pathname is whole: a new pathname, not the open page's cut short."""
        cut = (SITE + "/products?q=" + "a" * 600)[:sizes()["max_chars"]["url"]]
        self.record("cut-query", "human", views=[("pv1", None, [(T0, "/products/42")])],
                    inputs=[(T0 + 200, "click", "pv1"), (T0 + 1_200, "click", "pv1")], last_ms=T0 + 2_000)
        self.con.execute("INSERT INTO batches(session_id, pv, seq, recv_ms, t, url, why, n_rrweb, n_raw, n_env) "
                         "VALUES('cut-query', 'pv1', 1, ?, ?, ?, 'timer', 0, 0, 0)", (T0 + 1_000, T0 + 1_000, cut))
        self.con.commit()
        self.assertEqual([(p["path"], p["actions"]) for p in self.pages("cut-query")],
                         [("/products/42", 1), (cut[len(SITE):], 1)])

    def test_a_route_one_clock_step_after_the_click_that_opened_it_keeps_the_click_on_its_page(self):
        """As cake.js records a click whose handler changes the path in the same tick of a coarse clock: the path
        record and the batch that carries the new address one step (0.1 ms) after the click."""
        step = T0 + 1_000.1
        signals = [(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"), (step, {"t": step, "ty": "path", "p": "/app"}, "pv1")]
        self.record("tick", "human", views=[("pv1", None, [(step, "/app")])], inputs=[(T0 + 1_000, "click", "pv1")],
                    signals=signals, last_ms=T0 + 2_000)
        self.assertEqual([(p["path"], p["actions"]) for p in self.pages("tick")], [("/", 1), ("/app", 0)])

    def test_encoded_paths_query_changes_bool_time_and_untimed_first_batch_ordering(self):
        self.record("enc", "human", views=[("pv1", None, [(T0 + 500, "/demo/order%2Fdetails?from=cart")])],
                    signals=[(T0, {"t": T0, "ty": "page", "n": 1, "p": "/demo/order%2Fdetails"}, "pv1")],
                    last_ms=T0 + 1_000)
        self.assertEqual([p["path"] for p in self.pages("enc")], ["/demo/order%2Fdetails?from=cart"])

        self.record("drop-q", "human", views=[("pv1", None, [(T0 + 500, "/item?id=7"), (T0 + 2_000, "/item")])],
                    signals=[(T0, {"t": T0, "ty": "page", "n": 1, "p": "/item"}, "pv1")], last_ms=T0 + 3_000)
        self.assertEqual([p["path"] for p in self.pages("drop-q")], ["/item?id=7", "/item"])

        self.record("bare-q", "human", views=[("pv1", None, [(T0 + 500, "/app"), (T0 + 2_000, "/app?tab=2")])],
                    signals=[(T0, {"t": T0, "ty": "page", "n": 1, "p": "/app"}, "pv1")], last_ms=T0 + 3_000)
        self.assertEqual([p["path"] for p in self.pages("bare-q")], ["/app", "/app?tab=2"])

        self.record("bool-t", "human", views=[("pv1", None, [(T0 + 2_000, "/next")])],
                    signals=[(T0, {"t": T0, "ty": "page", "n": 1, "p": "/"}, "pv1"),
                             (T0 + 1_500, {"t": True, "ty": "path", "p": "/next"}, "pv1")], last_ms=T0 + 2_000)
        self.assertEqual([(p["path"], p["at_ms"]) for p in self.pages("bool-t")], [("/", 0), ("/next", 1_500)])

        self.record("untimed-q2", "human", views=[("pv1", None, [(None, "/a?x=1"), (T0 + 2_000, "/a?x=2")])],
                    signals=[(T0, {"t": T0, "ty": "page", "n": 1, "p": "/a"}, "pv1")], last_ms=T0 + 3_000)
        self.assertEqual([p["path"] for p in self.pages("untimed-q2")], ["/a?x=1", "/a?x=2"])

        self.record("untimed-cont", "human", views=[("pv1", None, [(None, "/a")])],
                    signals=[(T0 + 2_000, {"t": T0 + 2_000, "ty": "path", "p": "/b"}, "pv1")],
                    inputs=[(T0 + 500, "click", "pv1")], last_ms=T0 + 3_000)
        self.assertEqual([p["path"] for p in self.pages("untimed-cont")], ["/a", "/b"])


class WhoActed(Recorded):
    def test_a_page_without_actions_names_nobody(self):
        self.record("browsing", "agent", views=[("pv1", T0, [(T0 + 200, "/search")]),
                                                ("pv2", T0 + 3_000, [(T0 + 3_200, "/item")])],
                    inputs=[(T0 + 4_000, "click", "pv2"), (T0 + 5_000, "click", "pv2")])
        self.assertEqual(self.pages("browsing"), [page("/search", 0, 3_000, 0, None),
                                                  page("/item", 3_000, 2_000, 2, "agent")])

    def test_a_human_agent_sessions_pages_say_who_acted_on_each(self):
        self.record("turns", "mixed",
                    views=[("pv1", T0, [(T0 + 100, "/a")]), ("pv2", T0 + 8_000, [(T0 + 8_100, "/b")]),
                           ("pv3", T0 + 16_000, [(T0 + 16_100, "/c")]), ("pv4", T0 + 26_000, [(T0 + 26_100, "/d")])],
                    inputs=[(T0 + 2_000, "click", "pv1"), (T0 + 5_000, "click", "pv1"), (T0 + 9_000, "click", "pv2"),
                            (T0 + 12_000, "click", "pv2"), (T0 + 14_000, "click", "pv2"), (T0 + 17_000, "click", "pv3"),
                            (T0 + 20_000, "click", "pv3"), (T0 + 27_000, "click", "pv4")],
                    runs=[(T0, T0 + 9_500, "human"), (T0 + 11_000, T0 + 21_000, "agent")])
        self.assertEqual(self.pages("turns"), [page("/a", 0, 8_000, 2, "human"), page("/b", 8_000, 8_000, 3, "human_agent"),
                                               page("/c", 16_000, 10_000, 2, "agent"),
                                               page("/d", 26_000, 1_000, 1, "unknown")])


class Recordings(Recorded):
    def test_a_cake_03_recordings_pages_are_its_meta_events(self):
        rrweb = [{"type": 4, "timestamp": T0, "data": {"href": SITE + "/demo"}},
                 {"type": 3, "timestamp": T0 + 2_000, "data": {"source": 2, "type": 2, "id": 7, "x": 5, "y": 5}},
                 {"type": 4, "timestamp": T0 + 5_000, "data": {"href": SITE + "/demo/cart"}},
                 {"type": 3, "timestamp": T0 + 7_000, "data": {"source": 2, "type": 2, "id": 9, "x": 5, "y": 5}}]
        streams.append(self.con, "old-replay", "rrweb", [(event["timestamp"], event) for event in rrweb], T0 + 7_000)
        self.record("old-replay", "human", last_ms=T0 + 7_000)
        self.assertEqual(self.pages("old-replay"), [page("/demo", 0, 5_000, 1, "human"),
                                                    page("/demo/cart", 5_000, 2_000, 1, "human")])

    def test_the_counts_hold_every_action_not_only_the_ones_listed(self):
        self.record("long", "human", views=[("pv1", T0, [(T0 + 100, "/")])],
                    inputs=[(T0 + 2_000 * n, "click", "pv1") for n in range(1, 6)])
        few = dict(answers.numbers(), max_actions=2)
        with mock.patch.object(actions, "numbers", lambda: few):
            body = self.detail("long")
        self.assertEqual(len(body["actions"]), 2)
        self.assertEqual(body["pages"][0]["actions"], 5)


if __name__ == "__main__":
    unittest.main()
