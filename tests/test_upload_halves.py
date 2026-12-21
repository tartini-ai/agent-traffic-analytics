"""An upload whose text holds half a character beyond U+FFFF (a lone surrogate: what JSON.stringify writes of one that
a script cut, or what any client sends) is kept, each such half as U+FFFD in what the tables keep, as a browser shows
it (upload.well_formed): SQLite keeps no lone surrogate, and before 0.6.9 the collector refused the whole upload, which
the server answered with 500, which cake.js sends again later. A browser's User-Agent and language are what a script
or an automated browser makes them. The records keep it as sent (upload.record_text).

    python3 -I -m unittest discover -s tests -p test_upload_halves.py -v      (from the AgentCake folder)
"""
import json
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import streams  # noqa: E402
from web_uploads import TAB, T0, WebCase, page_record  # noqa: E402
from web_uploads import upload as an_upload  # noqa: E402

HALF = "\ud83d"  # the first half of U+1F600, written as an escape (a file holds no lone surrogate)
SHOWN = "\ufffd"
SITE = "https://shop.example.com"


class Halves(WebCase):
    def value(self, sql):
        return self.one(sql, TAB)[0]

    def test_the_user_agent(self):
        self.post(an_upload(0, T0, ua=f"Mozilla/5.0 {HALF}"))
        self.assertEqual(f"Mozilla/5.0 {SHOWN}", self.value("SELECT ua FROM sessions WHERE id=?"))

    def test_the_page_s_address(self):  # with a page record without a path of its own: its view is the address's
        self.post(an_upload(0, T0, page={}, url=f"{SITE}/{HALF}?q={HALF}"))
        shown = f"{SITE}/{SHOWN}?q={SHOWN}"
        self.assertEqual(shown, self.value("SELECT url FROM sessions WHERE id=?"))
        self.assertEqual(shown, self.value("SELECT url FROM batches WHERE session_id=?"))
        self.assertEqual([(f"/{SHOWN}", 1)], self.rows("SELECT path, views FROM web_paths WHERE session_id=?", TAB))

    def test_why_it_was_sent(self):
        body = an_upload(0, T0)
        body["why"] = f"timer{HALF}"
        self.post(body)
        self.assertEqual(f"timer{SHOWN}", self.value("SELECT why FROM batches WHERE session_id=?"))

    def test_the_referring_domain_and_the_language_of_a_page_record(self):
        self.post(an_upload(0, T0, page={"rd": f"news{HALF}.example", "lang": f"en-{HALF}"}))
        self.assertEqual((f"news{SHOWN}.example", f"en-{SHOWN}"),
                         self.one("SELECT referring_domain, language FROM session_web WHERE session_id=?", TAB))

    def test_the_language_of_an_environment_record(self):
        self.post(an_upload(0, T0, env={"language": f"de-{HALF}", "tzOffset": -60}))
        self.assertEqual(f"de-{SHOWN}", self.value("SELECT language FROM session_web WHERE session_id=?"))

    def test_the_path_of_a_page_record_and_of_a_navigation_record(self):
        body = an_upload(0, T0)
        body["x"] = [dict(page_record(T0), p=f"/a{HALF}"), {"t": T0 + 5, "ty": "path", "p": f"/b{HALF}"}]
        self.post(body)
        self.assertEqual([(f"/a{SHOWN}", 1), (f"/b{SHOWN}", 1)],
                         self.rows("SELECT path, views FROM web_paths WHERE session_id=? ORDER BY path", TAB))

    def test_the_records_keep_it_as_sent(self):
        body = an_upload(0, T0, page={"rd": f"news{HALF}.example", "lang": f"en-{HALF}"})
        self.post(body)
        texts = [text for _, _, text in streams.read_events(self.con, TAB, ["env"])]
        self.assertEqual(body["x"], [json.loads(text) for text in texts])


if __name__ == "__main__":
    unittest.main()
