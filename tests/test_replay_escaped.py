"""A record that a cake.js before 0.6.9 sent with half of an emoji in a text, as a text cut short in the middle of one
keeps it, is stored with every character beyond ASCII escaped (upload.record_text): such a text can't be stored as
UTF-8. cake.js since 0.6.9 takes the page's secrets and the sign-ins out of each record as JSON.stringify writes it,
each character as it is (C.push), and the cleaning of stored data reads such a record so too: agentcake/replay_mask.py.

    python3 -I -m unittest discover -s tests -p test_replay_escaped.py -v      (from the AgentCake folder)
"""
import os
import sys
import unittest
from urllib.parse import quote

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(TESTS), TESTS]

from agentcake import upload  # noqa: E402
from agentcake.replay_mask import Masker  # noqa: E402
from test_replay_mask import element, snapshot, word  # noqa: E402
from test_replay_own_address import HIDDEN, SECRET, SITE, environment, own  # noqa: E402

CUT = "\ud83d"  # the first half of an emoji (U+1F600 in UTF-16), as a text cut short after it keeps it
ADDRESS = own(SECRET, "/商品/café")  # the page's, with a path beyond ASCII, as a page writes it decoded
TOLD = quote(ADDRESS, safe=":/?&=()")  # the same, as the uploads tell it: percent-encoded
SIGNED = SITE.replace("://", "://名前:pw@")  # a name beyond ASCII in front of the page's host
STYLE = '"_cssText":"'  # protocol: where rrweb keeps a style element's rules


def records(text):
    """An environment record and a replay event that hold text, and in another text the half of an emoji."""
    hits = [{"fn": "fetch", "arg": text, "t": 9}, {"fn": "querySelector", "arg": f"more{CUT}", "t": 9}]
    return (environment("globals", globalsAtEnd={}, hookHits=hits),
            snapshot(element(2, "p", {}, [word(3, text)]), element(4, "p", {}, [word(5, f"more{CUT}")])))


class Escaped(unittest.TestCase):
    """What cake.js 0.6.9 takes out of such a record, the cleaning takes out of it as stored."""

    def kept(self, record, refs=()):
        """(the stored text of the record as the cleaning keeps it, how many places changed)"""
        text, masker = upload.record_text(record), Masker(addresses=[TOLD])
        self.assertTrue(text.isascii(), "stored with every character beyond ASCII escaped")
        kept = masker.signals(text, "pv") if "ty" in record else masker.line(text, list(refs), "pv")[0]
        return kept, masker.places

    def test_the_secrets_go_from_the_page_s_address_written_decoded(self):
        for record, wanted in zip(records(f"see {ADDRESS} now"), records(f"see {ADDRESS.replace(SECRET, HIDDEN)} now")):
            with self.subTest(kind=record.get("ty", "replay")):
                self.assertEqual((upload.record_text(wanted), 1), self.kept(record))

    def test_so_do_a_name_and_a_password_written_decoded(self):
        for record, wanted in zip(records(f"see {SIGNED}/商品/ now"), records(f"see {SITE}/商品/ now")):
            with self.subTest(kind=record.get("ty", "replay")):
                self.assertEqual((upload.record_text(wanted), 1), self.kept(record))

    def test_one_with_nothing_to_take_out_stays_as_it_is(self):
        for record in records(f"see {SITE}/商品/café?lang=en now"):
            with self.subTest(kind=record.get("ty", "replay")):
                self.assertEqual((upload.record_text(record), 0), self.kept(record))

    def test_a_stylesheet_stored_apart_keeps_its_place(self):
        """The place where a stylesheet stood (streams.py) is told again in the text that is kept."""
        record = snapshot(element(2, "style", {"_cssText": ""}), element(3, "p", {}, [word(4, f"{ADDRESS} {CUT}")]))
        text = upload.record_text(record)
        at = text.index(STYLE) + len(STYLE)
        kept, refs = Masker(addresses=[TOLD]).line(text, [[at, "sheet"]], "pv")
        self.assertNotIn(SECRET, kept)
        [[position, digest]] = refs
        self.assertEqual((STYLE, "sheet"), (kept[position - len(STYLE):position], digest))


if __name__ == "__main__":
    unittest.main()
