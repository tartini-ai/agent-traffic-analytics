"""Tab sessions web.fill cannot describe as it is (agentcake/web_props.fill, through api/web.fill): an environment
record of another shape than cake.js sends, a chunk file that is not there, a chunk that fails its checks. GET /api/web
(and the overview, a funnel and the sessions on a path, which fill in tabs first too) answers all the same and the
other tabs are described; a tab that cannot be is left as it was, what was written of it undone, named in one line of
the log (no traceback), and described once it can be.

    python3 -I -m unittest discover -s tests -p test_api_web_fill.py -v

Two tabs of a shop, each its own session, recorded as cake.js records them and then made tabs web.fill has not
described (session_web.entry_t NULL, as a tab of an older cake.js, or one whose first page record was never read).
"""
import contextlib
import io
import os
import unittest
from unittest import mock

import visit_rows
from api_client import Client, contract_problems
from web_uploads import MINUTE_MS, T0, WebCase, upload
from agentcake import replay_chunks, streams, web_props

STORE = "https://shop.example.com"
TABS = tuple(f"{n:032x}" for n in range(1, 5))


class Undescribed(WebCase):
    def tab(self, tab, pages, verdict="agent", visit=None, start=T0):
        """A tab session of page loads, a minute apart: pages, addresses after the store's origin."""
        for n, address in enumerate(pages):
            body = upload(0, start + n * MINUTE_MS, tab=tab, pv=f"{n + 301:032x}", url=STORE + address, page={})
            body["bs"] = visit or tab
            body["x"][0]["p"] = address.split("?")[0]
            self.post(body)
        self.judged(tab, verdict)

    def judged(self, tab, verdict):
        self.con.execute("UPDATE sessions SET verdict_class=?, judged_ms=end_ms + 1 WHERE id=?", (verdict, tab))
        visit_rows.refreshed(self.con)

    def session_of(self, tab):
        return self.one("SELECT visit_id FROM session_web WHERE session_id=?", tab)[0]

    def setUp(self):
        super().setUp()
        for tab in TABS[:2]:
            self.tab(tab, ["/product/rose", "/checkout/success?order=1"])

    def undescribed(self, seal=False):
        """Both tabs not described yet; with seal, all their records in chunk files."""
        for tab in TABS[:2]:
            if seal:
                streams.seal(self.con, force=True, session_id=tab)
            self.con.execute("UPDATE session_web SET entry_t = NULL WHERE session_id=?", (tab,))
        self.con.commit()

    def described(self):
        return [self.one("SELECT entry_t IS NOT NULL FROM session_web WHERE session_id=?", tab)[0] for tab in TABS[:2]]

    def web_answers(self):
        """GET /api/web, a whole answer of its contract; the log lines it wrote."""
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            web = Client().get("/api/web", range="all")
        self.assertEqual((web.status, contract_problems(web.body, "web")), (200, []))
        return log.getvalue()

    def others_answer(self):
        """The other pages that fill in tabs first (api/web.fill): the overview, a funnel, the sessions on a path; the
        log lines they wrote."""
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            answers = [(Client().get("/api/overview", range="all"), "overview"),
                       (Client().get("/api/funnel", step=("/product/rose", "/checkout/success"), range="all"), "funnel"),
                       (Client().send("GET", "/api/sessions", b"", {}, {"path": "/product/rose", "range": "all"}),
                        "sessions")]  # send(): get() names its endpoint argument path
        for answer, contract in answers:
            self.assertEqual((answer.status, contract_problems(answer.body, contract)), (200, []), contract)
        return log.getvalue()

    def logged_once(self, log, error):
        lines = log.splitlines()
        self.assertEqual(len(lines), 1, log)  # one request tries the tab once
        self.assertIn(TABS[0], lines[0])
        self.assertIn(error, lines[0])
        self.assertNotIn("Traceback", log)

    def test_an_environment_record_of_another_shape_is_taken_as_not_sent(self):
        t = T0 + 2 * MINUTE_MS
        body = upload(1, t, tab=TABS[0], pv=f"{302:032x}", url=STORE + "/checkout/success?order=1")
        body["x"] = [{"t": t, "ty": "env", "env": [1]}]
        self.post(body)
        self.judged(TABS[0], "agent")  # judged again after its last upload
        self.undescribed()
        self.assertEqual(self.others_answer(), "")
        self.assertEqual(self.described(), [1, 1])
        self.undescribed()
        log = self.web_answers()
        self.assertEqual(self.described(), [1, 1])
        self.assertEqual(log, "")

    def test_a_tab_whose_chunk_file_is_not_there_is_left_for_later(self):
        """As in a copy of the database without its chunk files: the tab's chunks name files that are not there."""
        self.undescribed(seal=True)
        self.con.execute("UPDATE chunks SET file = 'not-there/' || file WHERE session_id=?", (TABS[0],))
        self.con.commit()
        self.assertFalse(os.path.exists(os.path.join(replay_chunks.replay_dir(), "not-there")))
        for _ in range(2):  # each request tries the tab again, and says so
            self.logged_once(self.web_answers(), "FileNotFoundError")
        self.assertEqual(self.described(), [0, 1])
        self.con.execute("UPDATE chunks SET file = substr(file, length('not-there/') + 1) WHERE session_id=?",
                         (TABS[0],))
        self.con.commit()
        self.assertEqual((self.web_answers(), self.described()), ("", [1, 1]))

    def test_a_tab_whose_chunk_fails_its_checks_is_left_for_later(self):
        self.undescribed(seal=True)
        file, offset = self.one("SELECT file, byte_offset FROM chunks WHERE session_id=? AND stream='env'", TABS[0])
        with open(os.path.join(replay_chunks.replay_dir(), file), "r+b") as broken:
            broken.seek(offset)
            broken.write(b"\0" * len(replay_chunks.MAGIC))
        for _ in range(2):  # each request tries the tab again, and says so
            self.logged_once(self.web_answers(), "ChunkError")
        self.assertEqual(self.described(), [0, 1])

    def test_the_other_pages_answer_for_a_tab_whose_chunk_file_is_not_there_or_fails_its_checks(self):
        """The overview (its latest agent sessions), a funnel and the sessions on a path read a tab's records too, past
        web.fill: in a copy of the database without its chunk files, or with a chunk that fails its checks, each of
        them failed for the whole page. They answer from what can be read, and web.fill names the tab once a page."""
        self.undescribed(seal=True)
        self.con.execute("UPDATE chunks SET file = 'not-there/' || file WHERE session_id=?", (TABS[0],))
        self.con.commit()
        log = self.others_answer()
        self.assertEqual((len(log.splitlines()), "Traceback" in log), (3, False), log)
        self.con.execute("UPDATE chunks SET file = substr(file, length('not-there/') + 1) WHERE session_id=?",
                         (TABS[0],))
        file, offset = self.one("SELECT file, byte_offset FROM chunks WHERE session_id=? AND stream='env'", TABS[0])
        self.con.commit()
        with open(os.path.join(replay_chunks.replay_dir(), file), "r+b") as broken:
            broken.seek(offset)
            broken.write(b"\0" * len(replay_chunks.MAGIC))
        log = self.others_answer()
        self.assertEqual((len(log.splitlines()), "Traceback" in log), (3, False), log)

    def test_records_this_python_cannot_read_are_left_out(self):
        """A copy of a database another Python wrote (3.14 read on 3.11, say) can hold records this one's json cannot
        read: nested deeper than it reads, or with a number of more digits than it reads (refused on the way in here,
        so only such a copy holds them). The pages that read a tab's records answer from the others, the shown time of
        tabs that overlap too, and web.fill describes the tab from them, instead of failing a page or the tab again on
        every request."""
        t, deep, many = T0 + 2 * MINUTE_MS, 1_000_000, "9" * 5000
        self.tab(TABS[2], ["/product/rose", "/cart"], visit=TABS[2])
        self.tab(TABS[3], ["/product/tulip", "/cart"], visit=TABS[2], start=T0 + MINUTE_MS // 2)
        streams.append(self.con, TABS[0], "env", [
            (t, '{"ty":"page","p":"/product/rose","t":%d,"n":%s}' % (t, many), f"{301:032x}"),
            (t + 1, '{"ty":"page","p":"/product/rose","t":%d,"n":%s%s}' % (t + 1, "[" * deep, "]" * deep),
             f"{301:032x}")])
        streams.append(self.con, TABS[2], "raw", [(t, '{"ty":"visibility","t":%d,"vs":%s}' % (t, many), f"{301:032x}")])
        self.undescribed()
        self.assertEqual(self.others_answer(), "")
        self.assertEqual((self.web_answers(), self.described()), ("", [1, 1]))

    def test_a_session_whose_tabs_overlap_answers_from_what_can_be_read(self):
        """GET /api/web follows when a session of tabs that overlap was shown from their records (web_time.
        session_active): a chunk file not there is left out, and a chunk that fails its checks ends the records read
        there; the page answers."""
        self.tab(TABS[2], ["/product/rose", "/cart"], visit=TABS[2])
        self.tab(TABS[3], ["/product/tulip", "/cart"], visit=TABS[2], start=T0 + MINUTE_MS // 2)
        self.assertEqual(self.session_of(TABS[2]), self.session_of(TABS[3]), "one session of two tabs that overlap")
        for tab in TABS[2:4]:
            streams.seal(self.con, force=True, session_id=tab)
        self.con.execute("UPDATE chunks SET file = 'not-there/' || file WHERE session_id=? AND stream='env'",
                         (TABS[2],))
        self.con.commit()
        self.assertEqual(self.web_answers(), "")
        self.con.execute("UPDATE chunks SET file = substr(file, length('not-there/') + 1) WHERE session_id=?",
                         (TABS[2],))
        self.con.commit()
        file, offset = self.one("SELECT file, byte_offset FROM chunks WHERE session_id=? AND stream='env'", TABS[2])
        with open(os.path.join(replay_chunks.replay_dir(), file), "r+b") as broken:
            broken.seek(offset)
            broken.write(b"\0" * len(replay_chunks.MAGIC))
        self.assertEqual(self.web_answers(), "")

    def test_what_was_written_of_a_tab_that_fails_is_undone(self):
        """A tab that fails once its page views and times are written: they are undone, and the other tab's stay."""
        self.undescribed()
        self.con.execute("UPDATE session_web SET first_t = NULL, last_t = NULL")
        self.con.execute("DELETE FROM web_paths")
        self.con.commit()
        row = self.rows("SELECT * FROM session_web WHERE session_id=?", TABS[0])
        place = web_props._place  # noqa: SLF001  (the step before the entry: page views and times are written)

        def failing(con, session, facts):
            if session == TABS[0]:
                raise ValueError("a value\n  it cannot take")  # on two lines: the log still gets one
            return place(con, session, facts)

        with mock.patch.object(web_props, "_place", side_effect=failing):
            log = self.web_answers()
        self.assertEqual(self.rows("SELECT * FROM session_web WHERE session_id=?", TABS[0]), row)
        self.assertEqual([self.one("SELECT COUNT(*) FROM web_paths WHERE session_id=?", tab)[0] for tab in TABS[:2]],
                         [0, 2])
        self.assertEqual(self.described(), [0, 1])
        self.logged_once(log, "ValueError: a value it cannot take")


if __name__ == "__main__":
    unittest.main()
