"""How GET /api/orders (agentcake/api/orders.py) reads tab sessions into shop_tabs (agentcake/shop_facts.py): once,
and again when a tab grows, changes or loses its replay, when the settings or what is read change; for so long a
request, never-read tabs first; a tab that cannot be read stays unread, and one that fails otherwise is logged too.

    python3 -I -m unittest discover -s tests -p test_api_orders_reading.py -v      (from the AgentCake folder)
"""
import contextlib
import io
import unittest
from unittest import mock

from order_uploads import SECOND_MS, SHOWN_MS, STORE, TABS, OrdersCase, snapshot
from web_uploads import MINUTE_MS, T0, upload
from agentcake import config, replay_chunks, shop_dom, shop_facts, shop_pages, streams, web_time
from agentcake.api import orders, web


class Reading(OrdersCase):
    def test_a_tab_is_read_once_and_again_when_it_grows_or_the_settings_change(self):
        self.tab(TABS[0], ["/product/rose", "/cart"])
        with mock.patch.object(shop_facts, "read", wraps=shop_facts.read) as read:
            self.assertEqual(self.get()["funnel"][1]["agent"]["reached"], 1)
            self.assertEqual(self.get()["funnel"][1]["agent"]["reached"], 1)
            self.assertEqual(read.call_count, 1, "the second answer comes from shop_tabs")
            body = upload(0, T0 + 2 * MINUTE_MS, tab=TABS[0], pv=f"{399:032x}", url=STORE + "/checkout/success",
                          page={})
            body["bs"], body["x"][0]["p"] = TABS[0], "/checkout/success"
            self.post(body)
            self.judged(TABS[0], "agent")
            self.assertEqual(self.get()["totals"]["agent"]["orders"], 1)
            self.assertEqual(read.call_count, 2, "a new batch: read again")
            config.save_user(shop_cart_paths="/basket")
            self.assertEqual(self.get()["funnel"][1]["agent"]["reached"], 1, "the order page is a later step")
            self.assertEqual(read.call_count, 3, "other settings: read again")
            with mock.patch.object(shop_facts, "RULES", shop_facts.RULES + 1):
                self.get()
            self.assertEqual(read.call_count, 4, "read otherwise: read again")

    def test_a_request_reads_for_a_while_and_counts_the_rest_unread(self):
        for tab in TABS[:3]:
            self.tab(tab, ["/checkout/success?order=1"])
        with mock.patch.dict(shop_dom.SHOP, {"fill_ms": -1}):  # past its time at once: one tab a request
            self.assertEqual([(body["unread"], body["totals"]["agent"]["sessions"])
                              for body in (self.get() for _ in range(4))], [(2, 1), (1, 2), (0, 3), (0, 3)])

    def test_a_session_deleted_while_its_tab_is_read_gets_no_row(self):
        self.tab(TABS[0], ["/checkout/success?order=1"])

        read = shop_facts.read

        def deleted_meanwhile(con, tab, *rest):
            views = read(con, tab, *rest)
            con.execute("DELETE FROM sessions WHERE id=?", (tab,))
            return views

        with mock.patch.object(shop_facts, "read", side_effect=deleted_meanwhile):
            self.assertEqual(shop_facts.fill(self.con, [TABS[0]], shop_pages.parts(config.load_cfg())), 0)
        self.assertEqual(self.one("SELECT COUNT(*) FROM shop_tabs")[0], 0)

    def test_a_tab_that_changed_while_it_was_read_gets_no_row_and_is_read_again(self):
        """An upload meanwhile, or a session deleted and made again under its id: what was read is not that tab."""
        self.tab(TABS[0], ["/checkout/success?order=1"])
        read = shop_facts.read

        def changed_meanwhile(con, tab, *rest):
            views = read(con, tab, *rest)
            self.bump(tab)
            return views

        with mock.patch.object(shop_facts, "read", side_effect=changed_meanwhile):
            self.assertEqual(self.get()["unread"], 1)
        self.assertEqual(self.one("SELECT COUNT(*) FROM shop_tabs")[0], 0)
        self.assertEqual(self.get()["totals"]["agent"]["orders"], 1)

    def test_a_tab_is_read_with_the_address_and_start_of_its_revision(self):
        """A session deleted and made again under its id between listing the tabs and reading them: the address and
        start read are those of the revision the row is written at."""
        self.tab(TABS[0], ["/checkout/success?order=1"])
        start = self.one("SELECT start_ms FROM sessions WHERE id=?", TABS[0])[0]
        listed = orders._tabs

        def made_again(con, scope):
            found = listed(con, scope)
            con.execute("UPDATE sessions SET url=?, start_ms=start_ms + 1, end_ms=end_ms + 1 WHERE id=?",
                        (STORE + "/checkout/success?order=2", TABS[0]))
            con.commit()
            return found

        with mock.patch.object(orders, "_tabs", side_effect=made_again), \
                mock.patch.object(shop_facts, "read", wraps=shop_facts.read) as read:
            self.get()
        self.assertEqual(read.call_args.args[2:4], (STORE + "/checkout/success?order=2", start + 1))

    def test_a_tab_whose_replay_file_is_not_there_stays_unread_until_it_is(self):
        """A copy of the database without its replay files: the tab is not read until they are back."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$50.00", "captcha": True}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "$50.00"})])

        def not_there(*args, **keywords):
            raise FileNotFoundError("a replay file not there")
            yield  # a generator, as streams.stored_lines is: the snapshot opens its files on the first line

        with mock.patch.object(streams, "stored_lines", side_effect=not_there):
            body = self.get()
        self.assertEqual((body["unread"], body["totals"]["agent"]["sessions"]), (1, 0))
        self.assertEqual(self.one("SELECT COUNT(*) FROM shop_tabs")[0], 0)
        body = self.get()
        self.assertEqual((body["unread"], body["blockers"][1]["agent"]), (0, 1))

    def test_a_tab_whose_replay_was_deleted_is_read_again(self):
        self.tab(TABS[0], ["/checkout/success?order=1"])
        with mock.patch.object(shop_facts, "read", wraps=shop_facts.read) as read:
            self.get()
            self.con.execute("UPDATE sessions SET replay_freed_ms = end_ms WHERE id=?", (TABS[0],))
            self.con.commit()
            self.get()
            self.assertEqual(read.call_count, 2)

    def test_tabs_never_read_come_before_those_read_before(self):
        for tab in TABS[:2]:
            self.tab(tab, ["/checkout/success?order=1"])
        self.get()
        self.bump(TABS[0])  # still being recorded
        self.tab(TABS[2], ["/checkout/success?order=2"])
        with mock.patch.dict(shop_dom.SHOP, {"fill_ms": -1}), \
                mock.patch.object(shop_facts, "read", wraps=shop_facts.read) as read:
            self.get()
        self.assertEqual([call.args[1] for call in read.call_args_list], [TABS[2]])

    def test_a_tab_whose_records_cannot_be_read_stays_unread(self):
        for tab in TABS[:2]:
            self.tab(tab, ["/checkout/success?order=1"])
        page_history = web_time.page_history
        for error in (FileNotFoundError("a chunk file not there"), replay_chunks.ChunkError("a chunk that fails")):
            with self.subTest(error=type(error).__name__):

                def broken(con, tab, *rest, **keywords):
                    if tab == TABS[0]:
                        raise error
                    return page_history(con, tab, *rest, **keywords)

                with mock.patch.object(web_time, "page_history", side_effect=broken):
                    body = self.get()
                self.assertEqual((body["unread"], body["totals"]["agent"]["sessions"]), (1, 1))

    def test_a_tab_that_fails_to_be_read_otherwise_is_left_for_later(self):
        """Any other error reading one tab (a value of a shape it does not take): the request answers with the other
        tabs, and the tab gets no row, is named in one line of the log (no traceback) and is read once it can be."""
        for tab in TABS[:2]:
            self.tab(tab, ["/checkout/success?order=1"])
        read = shop_facts.read

        def failing(con, tab, *rest):
            if tab == TABS[0]:
                raise TypeError("a value\nof another shape")  # on two lines: the log still gets one
            return read(con, tab, *rest)

        log = io.StringIO()
        with mock.patch.object(shop_facts, "read", side_effect=failing), contextlib.redirect_stderr(log):
            body = self.get()
        self.assertEqual((body["unread"], body["totals"]["agent"]["orders"]), (1, 1))
        self.assertEqual(self.one("SELECT COUNT(*) FROM shop_tabs WHERE session_id=?", TABS[0])[0], 0)
        lines = log.getvalue().splitlines()
        self.assertEqual(len(lines), 1, log.getvalue())
        self.assertIn(TABS[0], lines[0])
        self.assertIn("TypeError: a value of another shape", lines[0])
        self.assertNotIn("Traceback", log.getvalue())
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            body = self.get()
        self.assertEqual((body["unread"], body["totals"]["agent"]["orders"], log.getvalue()), (0, 2, ""))

    def test_a_replay_cut_short_is_read_up_to_there(self):
        """The order page's snapshot is past the broken chunk: the order counts, and no change of price is made."""
        self.tab(TABS[0], [(0, "/checkout", {"total": "$86.40"}),
                           (MINUTE_MS, "/checkout/success?order=1", {"total": "$96.39"})])
        stored_lines = streams.stored_lines

        def cut_short(*args, **keywords):
            lines = stored_lines(*args, **keywords)
            yield next(lines)
            raise replay_chunks.ChunkError("a chunk that fails its checks")

        with mock.patch.object(streams, "stored_lines", side_effect=cut_short):
            body = self.get()
        self.assertEqual((body["unread"], body["totals"]["agent"]["orders"]), (0, 1))
        self.assertEqual(body["blockers"][2]["agent"], 0)

    def test_a_view_begun_after_a_replay_cut_short_shows_no_total(self):
        """A single-page app: the cart shows $20, its next page $30, and then takes that summary away before the order
        page. The chunk after the $30 fails its checks, so what the order page showed is not known: it is compared
        with nothing (it used to keep the $30, a change of price that never was). Read whole, no change either."""
        single_page_app(self, [[snapshot(T0 + SHOWN_MS, total="$20.00")],
                               [change(T0 + MINUTE_MS + SHOWN_MS, texts=[{"id": 14, "value": "$30.00"}])],
                               [change(T0 + 2 * MINUTE_MS - SECOND_MS, removes=[{"parentId": 4, "id": 10}])]])
        stored_lines = streams.stored_lines

        def cut_short(*args, **keywords):
            lines = stored_lines(*args, **keywords)
            yield next(lines)
            yield next(lines)
            raise replay_chunks.ChunkError("a chunk that fails its checks")

        with mock.patch.object(streams, "stored_lines", side_effect=cut_short):
            body = self.get()
        self.assertEqual((body["totals"]["agent"]["orders"], body["blockers"][2]["agent"]), (1, 0))
        self.bump(TABS[0])
        self.assertEqual(self.get()["blockers"][2]["agent"], 0)

    def test_a_page_record_whose_path_is_not_text_is_named_by_its_page_views_address(self):
        """An upload is untrusted: a page record's p that is a list names no path, so its page view's first batch names
        it, as for a record without one, and the order counts."""
        self.tab(TABS[0], ["/product/rose"])
        body = upload(0, T0 + MINUTE_MS, tab=TABS[0], pv=f"{302:032x}", url=STORE + "/checkout/success?order=1",
                      page={})
        body["x"][0]["p"] = ["/checkout/success"]
        self.post(body)
        self.judged(TABS[0], "agent")
        self.assertEqual(self.get()["totals"]["agent"]["orders"], 1)

    def test_a_view_begun_after_the_replays_last_event_takes_no_total_from_before(self):
        """The replay stops being kept (a session's cap on events, or room for replays) while page records go on: the
        order page, begun after the last event kept, takes no total from the page before ($30): no change of price."""
        single_page_app(self, [[snapshot(T0 + SHOWN_MS, total="$20.00")],
                                [change(T0 + MINUTE_MS + SHOWN_MS, texts=[{"id": 14, "value": "$30.00"}])], []])
        body = self.get()
        self.assertEqual((body["totals"]["agent"]["orders"], body["blockers"][2]["agent"]), (1, 0))

    def test_a_total_seen_before_its_page_record_stands_when_the_replay_is_cut_after_it(self):
        """The order page's snapshot comes 2 ms before its page record (two clocks), and the chunk after it fails its
        checks: the order page was seen to show $25 after a checkout of $20, a change of price."""
        for seq, (path, total, seen) in enumerate((("/checkout", "$20.00", T0 + SHOWN_MS),
                                                  ("/checkout/success?order=1", "$25.00", T0 + MINUTE_MS - 2))):
            body = upload(0, T0 + seq * MINUTE_MS, tab=TABS[0], pv=f"{301 + seq:032x}", url=STORE + path, page={})
            body["x"][0]["p"], body["e"] = path.split("?")[0], [snapshot(seen, total=total)]
            self.post(body)
        self.judged(TABS[0], "agent")
        stored_lines = streams.stored_lines

        def cut_short(*args, **keywords):
            lines = stored_lines(*args, **keywords)
            yield next(lines)
            yield next(lines)
            raise replay_chunks.ChunkError("a chunk that fails its checks")

        with mock.patch.object(streams, "stored_lines", side_effect=cut_short):
            self.assertEqual(self.get()["blockers"][2]["agent"], 1)

    def test_sessions_whose_page_views_are_not_known_yet_are_unread(self):
        """web.fill describes so many tabs a request: one it has not reached yet has no page views to count."""
        self.tab(TABS[0], ["/checkout/success?order=1"])
        self.tab(TABS[1], ["/product/rose"])
        self.get()
        self.con.execute("UPDATE session_web SET entry_t = NULL WHERE session_id=?", (TABS[1],))
        self.con.execute("DELETE FROM web_paths WHERE session_id=?", (TABS[1],))
        self.con.commit()
        with mock.patch.object(web, "fill"):
            body = self.get()
        self.assertEqual((body["unread"], body["totals"]["agent"]["sessions"]), (1, 1))


def single_page_app(case, events):
    """One page view of a single-page app: the cart, a product page and the order page, a minute apart, each with these
    replay events; judged an Agent's."""
    pv = f"{301:032x}"
    for seq, (path, shown) in enumerate(zip(("/cart", "/product/rose", "/checkout/success?order=1"), events)):
        t = T0 + seq * MINUTE_MS
        body = upload(seq, t, tab=TABS[0], pv=pv, url=STORE + path, page={} if seq == 0 else None)
        body["x"] = body["x"] or [{"t": t, "ty": web_time.PATH}]
        body["x"][0]["p"], body["e"] = path.split("?")[0], shown
        case.post(body)
    case.judged(TABS[0], "agent")


def change(at, texts=(), removes=()):
    """An rrweb mutation event: texts changed, nodes taken away."""
    return {"type": 3, "data": {"source": 0, "texts": list(texts), "attributes": [], "removes": list(removes),
                                "adds": []}, "timestamp": at}


if __name__ == "__main__":
    unittest.main()
