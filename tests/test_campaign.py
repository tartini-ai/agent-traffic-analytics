"""Campaign values without the secrets that cake.js recognizes by the parameter's name, as cake.js sends them since
0.6.9 (static/src/source.js): agentcake/campaign.py, for the collector, which copies them into session_web as any page
sends them (web_props.py), and for the cleaning of stored data, which masks them in each stored record (replay_mask.py).
The addresses are those of tests/fixtures/campaign_queries.json, which tests/browser/test_source_fields_logic.py runs
through cake.js; here their values are decoded and cut as cake.js before 0.6.9 sent them.

    python3 -I -m unittest discover -s tests -p test_campaign.py -v      (from the AgentCake folder)
"""
import json
import os
import sys
import unittest
from urllib.parse import parse_qsl, urlsplit

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import campaign, upload, web_props  # noqa: E402
from agentcake.addresses import UTF16  # noqa: E402
from agentcake.replay_mask import Masker  # noqa: E402
from web_uploads import TAB, T0, WebCase, page_record  # noqa: E402
from web_uploads import upload as an_upload  # noqa: E402

with open(os.path.join(TESTS, "fixtures", "campaign_queries.json"), encoding="utf-8") as fixture:
    QUERIES = json.load(fixture)["queries"]
SECRET = "zqTOKENzq"  # what stands for a secret in them
NAMES = web_props.SOURCE["campaign"]
LANDING = "https://shop.example/landing"


def sent_before(query):
    """{name: value} of an address's campaign values as cake.js before 0.6.9 sent them: decoded as URLSearchParams
    decodes them, the first of each name, cut to 200 units of UTF-16; an empty one left out."""
    found = {}
    for name, value in parse_qsl(urlsplit(LANDING + query).query, keep_blank_values=True):
        found.setdefault(name, value)
    return {name: _cut(value) for name, value in found.items() if name in NAMES and value}


def _cut(value):
    units = web_props.SOURCE["max_chars"] * 2  # protocol: 2 bytes a unit of UTF-16, as String.slice counts them
    return value.encode(UTF16, "surrogatepass")[:units].decode(UTF16, "surrogatepass")


def copied(value):
    """A value as session_web keeps it: as this version's cake.js sends it, half a character beyond U+FFFF (where
    cake.js cut it) as U+FFFD."""
    return campaign.as_sent(value).encode(UTF16, "surrogatepass").decode(UTF16, "replace")


class Rule(unittest.TestCase):
    def test_no_value_keeps_a_secret_that_its_parameters_name_tells(self):
        for query in QUERIES:
            with self.subTest(query=query):
                self.assertNotIn(SECRET, json.dumps({name: campaign.as_sent(value)
                                                     for name, value in sent_before(query).items()}))

    def test_masking_what_is_masked_changes_nothing(self):
        for query in QUERIES:
            for value in sent_before(query).values():
                self.assertEqual(campaign.as_sent(value), campaign.as_sent(campaign.as_sent(value)), query)

    def test_a_secret_is_masked_as_it_stands_in_the_value_each_character_one_star(self):
        stars = "*" * len(SECRET)
        for value, kept in ((f"token={SECRET}", f"token={stars}"),
                            (f"https://other.example/?token={SECRET}+ab", f"https://other.example/?token={stars}***"),
                            (f"token=\U0001f600{SECRET}", f"token=**{stars}"),
                            ("newsletter", "newsletter")):
            self.assertEqual(kept, campaign.as_sent(value), value)

    def test_the_last_address_has_no_secret_and_keeps_its_values(self):
        values = sent_before(QUERIES[-1])
        self.assertEqual(values, {name: campaign.as_sent(value) for name, value in values.items()})


class Collector(WebCase):
    """A page that still runs an earlier cake.js sends the values as they were; session_web gets them as this version's
    cake.js sends them."""

    def copied(self, tab):
        row = self.one(f"SELECT {', '.join(NAMES)} FROM session_web WHERE session_id=?", tab)
        return {name: value for name, value in zip(NAMES, row) if value is not None}

    def test_each_value_of_a_page_record_is_copied_as_this_version_sends_it(self):
        for number, query in enumerate(QUERIES):
            tab = f"{number:032x}"
            with self.subTest(query=query):
                self.post(an_upload(0, T0, tab=tab, page={"utm": sent_before(query)}))
                self.assertEqual({name: copied(value) for name, value in sent_before(query).items()}, self.copied(tab))

    def test_half_a_character_where_cake_js_cut_a_value_is_copied_as_u_fffd(self):
        """Since cake.js 0.4.2 such a value had the collector refuse the whole upload: SQLite keeps no lone
        surrogate."""
        value = "x" * (web_props.SOURCE["max_chars"] - 1) + "\ud83d"
        self.post(an_upload(0, T0, page={"utm": {"utm_term": value}}))
        self.assertEqual({"utm_term": value[:-1] + "\ufffd"}, self.copied(TAB))
        self.assertEqual((1,), self.one("SELECT COUNT(*) FROM batches WHERE session_id=?", TAB))

    def test_so_is_each_value_of_the_record_that_begins_a_session(self):
        body = an_upload(0, T0)
        body["x"] = [page_record(T0, utm={"utm_content": f"https://other.example/?token={SECRET}"}, kind="session")]
        self.post(body)
        self.assertEqual({"utm_content": "https://other.example/?token=" + "*" * len(SECRET)},
                         self.copied(body["s"]))

    def test_and_each_value_that_an_older_session_takes_from_its_landing_address(self):
        """A session recorded before cake.js sent its source, its address stored as that AgentCake kept it."""
        address = f"{LANDING}?utm_source=mail&utm_content=https%3A%2F%2Fother.example%2F%3Ftoken%3D{SECRET}"
        body = an_upload(0, T0, url=address)
        body["x"] = [{"t": T0, "ty": "page", "n": 1, "ref": ""}]
        self.post(body)
        self.con.execute("UPDATE sessions SET url=?", (address,))
        self.con.execute("DELETE FROM session_web")
        web_props.fill(self.con, [body["s"]])
        self.assertEqual({"utm_source": "mail", "utm_content": "https://other.example/?token=" + "*" * len(SECRET)},
                         self.copied(body["s"]))


class Stored(unittest.TestCase):
    """The cleaning of stored data masks each value of a stored page or session record."""

    def kept(self, record):
        masker = Masker(addresses=[LANDING])
        return json.loads(masker.signals(upload.record_text(record), "pv")), masker.places

    def test_each_value_of_a_stored_record_is_masked_as_this_version_sends_it(self):
        for kind in ("page", "session"):
            for query in QUERIES:
                with self.subTest(kind=kind, query=query):
                    values = sent_before(query)
                    record, _ = self.kept(page_record(T0, utm=values, kind=kind))
                    self.assertEqual({name: campaign.as_sent(value) for name, value in values.items()}, record["utm"])

    def test_it_counts_each_value_it_masked_and_leaves_the_rest_of_the_record(self):
        values = {"utm_source": "mail", "utm_content": f"token={SECRET}", "utm_term": f"a sid={SECRET}"}
        record, places = self.kept(page_record(T0, utm=values))
        self.assertEqual(2, places)
        self.assertEqual(page_record(T0, utm={name: campaign.as_sent(value) for name, value in values.items()}),
                         record)


if __name__ == "__main__":
    unittest.main()
