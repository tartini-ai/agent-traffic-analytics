"""The same records through cake.js (agentcake/static/src/util.js, run on its own in Node by
tests/browser/address_alike.mjs) and through the cleaning of the data that cake.js stored before 0.6.9 (own_address.py,
replay_rules.py, replay_mask.py): each comes out the same, with the secrets and the sign-ins of the pages' addresses
gone, however the record writes the address: with a path that isn't ASCII, decoded or not, with percent-encodings in
upper and lower case or encoded twice, with + and %20, with a host in punycode, a port or IPv6, with a name and a
password, with a part after #, with a % that encodes nothing, and in the frames of a stack trace. But for one thing,
that only cake.js knows: the name and the password that the page was opened with (document.URL's), which it takes out
wherever they are; cake.js 0.6.8 stored the page's address as location gives it, without them.

Skipped without node.
"""
import json
import os
import shutil
import subprocess
import unittest
from urllib.parse import quote, urlsplit

from agentcake import replay_rules
from agentcake.replay_mask import Masker
from agentcake.replay_rules import without_own

from . import harness

DRIVER = os.path.join(harness.HERE, "address_alike.mjs")
SITE = "https://shop.example"
SIGNED = "https://name:pw@shop.example"
SPACES = "\u0085\ufeff\u001c"  # each a space to Python or to JavaScript, not to both
JS_KEEPS = "!'()*"  # protocol: what encodeURIComponent leaves as it is but letters, digits and -_.~ (ECMA-262)
CASES = {
    "a path that isn't UTF-8, written decoded": dict(
        pages=[f"{SITE}/caf%E9?token=zqLATINzq"], text='{"text":"see https://shop.example/café?token=zqLATINzq"}',
        gone=["zqLATINzq"]),
    "a path with bytes that aren't UTF-8 next to those that are": dict(
        pages=[f"{SITE}/%E5%95%86%FF?token=zqMIXEDzq"],
        text='{"text":"see https://shop.example/商%FF?token=zqMIXEDzq"}', gone=["zqMIXEDzq"]),
    "a path in Chinese, with é and an emoji, written decoded": dict(
        pages=[f"{SITE}/%E5%95%86%E5%93%81/caf%C3%A9/%F0%9F%98%80?token=zqWORDSzq"],
        text='{"text":"https://shop.example/商品/café/😀?token=zqWORDSzq"}', gone=["zqWORDSzq"]),
    "a secret with an emoji in it, written decoded": dict(
        pages=[f"{SITE}/p?token=%F0%9F%98%80zqEMOJIzq"], text='{"text":"https://shop.example/p?token=😀zqEMOJIzq"}',
        gone=["zqEMOJIzq"]),
    "percent-encodings in upper and lower case": dict(
        pages=[f"{SITE}/caf%c3%A9?token=zqCASEzq"], text='{"src":"https://shop.example/caf%C3%a9?token=zqCASEzq"}',
        gone=["zqCASEzq"]),
    "an address encoded twice in another's": dict(
        pages=[f"{SITE}/p?token=zqTWICEzq"],
        text='{"src":"https://ads.example/p?u=https%253A%252F%252Fshop.example%252Fp%253Ftoken%253DzqTWICEzq&w=1"}',
        gone=["zqTWICEzq"], kept=["&w=1"]),
    "+ and %20": dict(
        pages=[f"{SITE}/my%20page?q=a+b&token=zqPLUSzq"],
        text='{"text":"see https://shop.example/my page?q=a+b&token=zqPLUSzq"}', gone=["zqPLUSzq"], kept=["q=a+b"]),
    "a host in punycode": dict(
        pages=["https://xn--bcher-kva.example/p?token=zqIDNzq"], doc="https://name:pw@xn--bcher-kva.example/p",
        text='{"src":"https://name:pw@xn--bcher-kva.example/p?token=zqIDNzq"}', gone=["zqIDNzq", ":pw@"]),
    "a port": dict(
        pages=["https://shop.example:8443/p?token=zqPORTzq"], doc="https://name:pw@shop.example:8443/p",
        text='{"src":"https://ads.example/p?u=https%3A%2F%2Fname%3Apw%40shop.example%3A8443%2Fp%3Ftoken%3DzqPORTzq"}',
        gone=["zqPORTzq", "pw%40"]),
    "IPv6": dict(
        pages=["http://[2001:db8::1]:8443/p?token=zqSIXzq"], doc="http://name:pw@[2001:db8::1]:8443/p",
        text='{"src":"http://name:pw@[2001:db8::1]:8443/p?token=zqSIXzq"}', gone=["zqSIXzq", ":pw@"]),
    "the part after #": dict(
        pages=[f"{SITE}/p?ref=mail#access_token=zqHASHzq"],
        text='{"src":"https://shop.example/p?ref=mail#access_token=zqHASHzq"}', gone=["zqHASHzq"]),
    "a % that encodes nothing": dict(
        pages=[f"{SITE}/50%/x?token=zqBROKENzq"], text='{"src":"https://shop.example/50%/x?token=zqBROKENzq"}',
        gone=["zqBROKENzq"]),
    "a space that ends an address to one of the two": dict(
        pages=[f"{SITE}/p?token=zqSPACEzq"],
        text='{"text":"' + " ".join(f"https://shop.example/p?token=zqSPACEzq{space}{after}"
                                    for space, after in zip(SPACES, "bcd")) + '"}',
        gone=["zqSPACEzq"], kept=[f"{space}{after}" for space, after in zip(SPACES, "bcd")]),
    "a sign-in whose hex is in lower case": dict(
        pages=[f"{SITE}/p"], doc=f"{SIGNED}/p",
        text='{"src":"https://ads.example/p?u=https%3a%2f%2fname%3apw%40shop.example%2fp"}', gone=["pw%40"]),
    "a sign-in written by escape()": dict(
        pages=[f"{SITE}/p"], doc=f"{SIGNED}/p",
        text='{"src":"https://ads.example/p?u=https%3A//name%3Apw@shop.example/p"}', gone=["pw@"]),
    "a sign-in encoded twice": dict(
        pages=[f"{SITE}/p"], doc=f"{SIGNED}/p",
        text='{"src":"https://ads.example/p?u=https%253A%252F%252Fname%253Apw%2540shop.example%252Fp"}',
        gone=["pw%25"]),
    "a sign-in with an @ and a / in its password, encoded once and twice": dict(
        pages=[f"{SITE}/p"], doc="https://name:p%40s%2Fs@shop.example/p",
        text='{"src":"https://ads.example/p?u=https%3A%2F%2Fname%3Ap%2540s%252Fs%40shop.example%2Fp&w=1",'
             '"srcset":"https://ads.example/p?u=https%253A%252F%252Fname%253Ap%252540s%25252Fs%2540shop.example 2x"}',
        gone=["p%2540s", "p%252540s"], kept=["&w=1", " 2x"]),
    "a sign-in before the host with its default port, the page's and another's, not before another port": dict(
        pages=[f"{SITE}/p"], doc=f"{SIGNED}/p",
        text='{"text":"https://name:pw@shop.example:443/y http://admin:zqPORTzq@shop.example:80/z '
             'https://admin:zqELSEzq@shop.example:8443/w","src":"https://ads.example/p?u=https%3A%2F%2Fadmin%3AzqENCzq'
             '%40shop.example%3A443%2Fp"}', gone=["name:pw", "zqPORTzq", "zqENCzq"],
        kept=["//shop.example:443/y", "//shop.example:80/z", "zqELSEzq@shop.example:8443/w", "F%2Fshop"]),
    "another sign-in before an IPv6 host that encodeURI wrote, and before a port that escape() wrote": dict(
        pages=["https://[2001:db8::1]:8443/p?token=zqV6zq"], doc="https://name:pw@[2001:db8::1]:8443/p?token=zqV6zq",
        text='{"text":"https://admin:zqELSEzq@%5B2001:db8::1%5D:8443/p?token=zqV6zq",'
             '"src":"https://ads.example/p?u=https%3A//admin:zqESCzq@%5B2001%3Adb8%3A%3A1%5D%3A8443/p%3Ftoken%3D'
             'zqV6zq"}',
        gone=["zqELSEzq", "zqESCzq", "zqV6zq"], kept=["https://%5B2001:db8::1%5D:8443/p?token=*"]),
    "a sign-in before the page's own port, not before none": dict(
        pages=["https://shop.example:8443/p"], doc="https://name:pw@shop.example:8443/p",
        text='{"text":"https://admin:zqPORTzq@shop.example:8443/z https://admin:zqELSEzq@shop.example/w"}',
        gone=["zqPORTzq"], kept=["//shop.example:8443/z", "zqELSEzq@shop.example/w"]),
    "the page's sign-in before another host and before its host in Unicode, that only cake.js knows": dict(
        pages=["https://xn--bcher-kva.example/p"], doc="https://name:pw@xn--bcher-kva.example/p", only_cake_js=True,
        text='{"text":"https://name:pw@cdn.example/x https://name:pw@bücher.example/z",'
             '"src":"https://ads.example/p?u=https%3A%2F%2Fname%3Apw%40cdn.example%2Fx"}',
        gone=["name:pw", "name%3Apw"], kept=["//cdn.example/x", "//bücher.example/z", "%2F%2Fcdn.example"]),
    "an address with its scheme and its host in capitals": dict(
        pages=[f"{SITE}/p?token=zqCAPSzq"],
        text='{"text":"see HTTPS://SHOP.EXAMPLE/p?token=zqCAPSzq b","title":"Https://Shop.Example/p?token=zqCAPSzq",'
             '"src":"https://ads.example/p?u=HTTPS%3A%2F%2FShop.Example%2Fp%3Ftoken%3DzqCAPSzq&w=1"}',
        gone=["zqCAPSzq"], kept=["HTTPS://SHOP.EXAMPLE/p?token=*", "Https://Shop.Example/p?token=*", "Example%2Fp%3F"]),
    "an address of the page with its default port written, not with another port": dict(
        pages=[f"{SITE}/p?token=zqPORTzq"],
        text='{"text":"see https://shop.example:443/p?token=zqPORTzq b https://shop.example:8443/p?token=zqPORTzq",'
             '"src":"https://ads.example/p?u=https%3A%2F%2Fshop.example%3A443%2Fp%3Ftoken%3DzqPORTzq&w=1"}',
        kept=["shop.example:443/p?token=*", "shop.example%3A443%2Fp%3Ftoken%3D*", "8443/p?token=zqPORTzq"]),
    "the page's address in a hook's selector and in another kind of environment record": dict(
        pages=[f"{SITE}/p?token=zqARGzq"], doc=f"{SIGNED}/p?token=zqARGzq", kind="record",
        text='{"t":1,"ty":"globals","globalsAtEnd":{},"hookHits":[{"fn":"querySelector","arg":"a[href=\\"'
             'https://shop.example/p?token=zqARGzq\\"]","t":9,"stack":"    at q (https://shop.example/c.js:1:2)"}]}',
        gone=["zqARGzq"], kept=['"stack":"    at q (https://shop.example/c.js:1:2)"']),
    "the page's address and a sign-in in a record of the botd kind": dict(
        pages=[f"{SITE}/p?token=zqBOTDzq"], doc=f"{SIGNED}/p?token=zqBOTDzq", kind="record",
        text='{"t":1,"ty":"botd","error":"at https://admin:zqSIGNzq@shop.example/p?token=zqBOTDzq"}',
        gone=["zqBOTDzq", "zqSIGNzq"], kept=['"error":"at https://shop.example/p?token=*']),
    "a sign-in before the host in capitals": dict(
        pages=[f"{SITE}/p"], doc=f"{SIGNED}/p", text='{"text":"https://name:pw@SHOP.EXAMPLE/p"}',
        gone=[":pw@"]),
    "another sign-in to the page's site": dict(
        pages=[f"{SITE}/p"], text='{"src":"https://admin:zqOTHERzq@shop.example/hook"}', gone=["zqOTHERzq"]),
    "another script's sign-in in a stack trace": dict(
        kind="stack", pages=[f"{SITE}/p"], doc=f"{SIGNED}/p",
        text="Error: x\n    at f (https://u:zqCDNzq@cdn.example/a.js:2:3)", gone=["zqCDNzq"]),
    "a secret in the address of a frame": dict(
        kind="stack", pages=[f"{SITE}/p?token=zqLINEzq"], doc=f"{SIGNED}/p?token=zqLINEzq",
        text=f"Error: x\n    at f ({SIGNED}/a.js?token=zqLINEzq:12:7)\n    at {SIGNED}/p?token=zqLINEzq:4:11",
        gone=["zqLINEzq", ":pw@"]),
    "what follows # in a frame from Firefox": dict(
        kind="stack", pages=[f"{SITE}/p?token=zqFOXzq#access_token=zqFRAGzq"], doc=f"{SIGNED}/p?token=zqFOXzq",
        text=f"f@{SIGNED}/p?token=zqFOXzq#access_token=zqFRAGzq:4:7", gone=["zqFOXzq", "zqFRAGzq", ":pw@"]),
    "frames between bars": dict(
        kind="stack", pages=[f"{SITE}/p?token=zqBARzq"],
        text=f"f@{SITE}/p?token=zqBARzq:4:7 | g@https://cdn.example/b.js?sig=zqSIGzq:1:2", gone=["zqBARzq", "zqSIGzq"]),
}


def opened_without(text, doc):
    """text without the name and the password that the page was opened with (doc), wherever they are, as written and
    encoded once, as cake.js takes them out (C.unsigned)."""
    sign = "//" + urlsplit(doc).netloc.rpartition("@")[0] + "@"
    return text if sign == "//@" else text.replace(sign, "//").replace(quote(sign, safe=JS_KEEPS), quote("//", safe=""))


def cleaned(case):
    """The record as the cleaning of stored data keeps it, the page's address told by its Meta event and its uploads."""
    masker = Masker(addresses=case["pages"])
    meta = {"type": 4, "timestamp": 1, "data": {"href": case["pages"][-1], "width": 1, "height": 1}}
    masker.line(json.dumps(meta), [], "pv")
    if case["kind"] == "record":  # of the env stream
        return masker.signals(case["text"], "pv")
    if case["kind"] == "stack" and " | " in case["text"]:  # a hook's, as cake.js 0.6.8 joined its frames
        record = json.dumps({"t": 1, "ty": "globals", "hookHits": [{"fn": "querySelector", "stack": case["text"]}]})
        return json.loads(masker.signals(record, "pv"))["hookHits"][0]["stack"]
    if case["kind"] == "stack":
        record = json.dumps({"t": 1, "ty": "auto", "errorStack": case["text"]})
        return json.loads(masker.signals(record, "pv"))["errorStack"]
    return without_own(case["text"], masker._hosts_of("pv"), masker._own)[0]


class AddressAlike(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("node"):
            raise unittest.SkipTest("needs node")
        cls.cases = [dict({"kind": "text", "doc": case["pages"][0], "gone": [], "kept": []}, **case, name=name)
                     for name, case in CASES.items()]
        sent = json.dumps([{key: case[key] for key in ("pages", "doc", "kind", "text")} for case in cls.cases])
        out = subprocess.run(["node", DRIVER], input=sent, check=True, capture_output=True, text=True, encoding="utf-8",
                             timeout=60).stdout
        cls.uploaded = json.loads(out)

    def test_each_record_comes_out_the_same_without_the_secrets(self):
        for case, uploaded in zip(self.cases, self.uploaded):
            with self.subTest(case["name"]):
                kept = cleaned(case)
                if case.get("only_cake_js"):  # 0.6.8 stored the page's address as location gives it, without them
                    self.assertNotEqual(uploaded, kept)
                    kept = cleaned(dict(case, text=opened_without(case["text"], case["doc"])))
                self.assertEqual(uploaded, kept)
                for secret in case["gone"]:
                    self.assertIn(secret, case["text"])
                    self.assertNotIn(secret, kept)
                for each in case["kept"]:
                    self.assertIn(each, kept)

    def test_a_text_is_masked_by_as_many_stars_as_cake_js_masks_it(self):
        texts = ["😀 a\u0085b\u001cc", "\ufeffé\u3000\U0001f600x", "\ud83d"]
        script = ("const texts = JSON.parse(require('fs').readFileSync(0, 'utf8')); console.log(JSON.stringify("
                  "texts.map((text) => ['*'.repeat(text.length), text.replace(/\\S/g, '*')])))")  # privacy.js
        out = subprocess.run(["node", "-e", script], input=json.dumps(texts), check=True, capture_output=True,
                             text=True, encoding="utf-8", timeout=60).stdout
        for text, (whole, words) in zip(texts, json.loads(out)):
            with self.subTest(text=text):
                self.assertEqual(whole, replay_rules.stars(text))
                self.assertEqual(words, replay_rules._words(text))


if __name__ == "__main__":
    unittest.main()
