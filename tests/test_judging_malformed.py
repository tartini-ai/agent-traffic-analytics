"""Uploads whose records hold values of another shape than cake.js sends, through collect and the judge.

    python3 -I -m unittest discover -s tests -p test_judging_malformed.py -v      (from the AgentCake folder)

Collect keeps what an upload held (any object with a time), and cake.js copies what the browser reports, which a page's
own script or a browser extension can redefine (navigator.languages as a number, navigator.userAgent as an object).
Such a value is read as not recorded: collect keeps the batch, and the judge gives the session a verdict. A raw input
field of another type (visit_batches.raw_record: an event type that is no text, a place that is no number, half a
place) leaves the judge exactly where the record without it would; elsewhere each reader takes the value as missing,
while the environment rules, whose language already reads any value, see the record as it came.
"""
import copy
import http.client
import json
import math
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cake_home  # noqa: E402
from agentcake import collect, config, judging, store  # noqa: E402
from agentcake.responses import Request  # noqa: E402

KEY = "ck_malformed"
T0 = 1_794_500_000_000
CHROME = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 "
          "Safari/537.36")
CLASSES = ("human", "agent", "mixed", "not_sure", "too_little_data", "bot", "excluded")
REMOVE = object()


def pointer(t, kind, x, y, **extra):
    return {"t": t, "ty": kind, "tr": 1, "hf": 1, "vs": 1, "cx": x, "cy": y, "sx": x + 10, "sy": y + 80, "mx": 2,
            "my": 1, **extra}


def raw_records():
    """Moves, presses and clicks, keys and typing, a wheel and its scroll, the window's place, the page hidden and
    shown again: one record of every kind the judge reads."""
    out, t = [], T0 + 1000
    for n in range(6):
        for k in range(8):
            t += 17
            out.append(pointer(t, "mousemove", 100 + 20 * n + 3 * k, 300 - 4 * k + n))
        t += 60
        out.append(pointer(t, "pointerdown", 124 + 20 * n, 272 + n, pt="mouse", pr=0.5, d=1, b=1))
        out.append(pointer(t, "mousedown", 124 + 20 * n, 272 + n, d=1, b=1, s="#buy", r=[100, 260, 80, 30]))
        t += 90
        out.append(pointer(t, "mouseup", 124 + 20 * n, 272 + n, d=1))
        out.append(pointer(t, "click", 124 + 20 * n, 272 + n, d=1, pt="mouse", s="#buy", r=[100, 260, 80, 30]))
        out.append(pointer(t, "mouseover", 124 + 20 * n, 272 + n, s="#buy"))
    for k in range(9):
        t += 140 + 13 * (k % 3)
        out.append({"t": t, "ty": "keydown", "tr": 1, "hf": 1, "vs": 1, "kc": "letter", "ce": 0, "rp": 0})
        out.append({"t": t + 2, "ty": "input", "tr": 1, "hf": 1, "vs": 1, "it": "insertText", "ic": 0, "len": k + 1})
        out.append({"t": t + 70 + 9 * (k % 4), "ty": "keyup", "tr": 1, "hf": 1, "vs": 1, "kc": "letter"})
    t += 500
    out.append(pointer(t, "wheel", 300, 300, dx=0, dy=100, dm=0))
    out.append({"t": t + 30, "ty": "scroll", "tr": 1, "hf": 1, "vs": 1, "x": 0, "y": 100})
    out.append({"t": t + 40, "ty": "geo", "why": "poll", "hf": 1, "vs": 1, "g": [1440, 789, 1440, 900, 0, 25, 2, 1440,
                                                                                 900]})
    out.append({"t": t + 50, "ty": "visibility", "vs": 0, "hf": 0, "tr": 1})
    out.append({"t": t + 900, "ty": "visibility", "vs": 1, "hf": 1, "tr": 1})
    out.append(pointer(t + 950, "pointermove", 310, 310, pt="mouse", pr=0, co=2))
    return out


def signal_records():
    return [{"t": T0, "ty": "page", "n": 1, "nav": "navigate", "prerendering": False, "vis": "visible", "hf": 1,
             "rd": "www.example.org", "utm": {"utm_source": "news"}, "ck": ["gclid"], "lang": "en-US", "tzo": 480},
            {"t": T0 + 10, "ty": "env", "env": {
                "webdriver": False, "userAgent": CHROME, "vendor": "Google Inc.", "platform": "MacIntel",
                "uaData": {"brands": [{"brand": "Google Chrome", "version": "157"}], "mobile": False,
                           "platform": "macOS"},
                "languages": ["en-US", "en"], "language": "en-US", "maxTouchPoints": 0, "tz": "America/Los_Angeles",
                "tzOffset": 480, "screen": {"w": 1440, "h": 900, "cd": 30},
                "window": {"iw": 1440, "ih": 789, "ow": 1440, "oh": 900}, "dpr": 2, "anyPointer": ["fine"]}},
            {"t": T0 + 20, "ty": "auto", "globalsAtLoad": {"selenium_cdc": [], "playwright_globals": []},
             "errorStack": "Error\n    at main (https://shop.example/x.js:1:2)", "docInterception": {}},
            {"t": T0 + 30, "ty": "cdp", "runtimeEnableLeak": {"rounds": 3, "nameGetterCount": 0, "console": "frame"}},
            {"t": T0 + 40, "ty": "probes", "nativeTampering": {"tampered": []}, "workerConsistency": {}},
            {"t": T0 + 50, "ty": "botd", "result": {"bot": False}, "detections": {}},
            {"t": T0 + 60, "ty": "botscent", "why": "start", "type": "human", "agent": None, "reasons": [],
             "probes": {}, "ver": "1.2.0"},
            {"t": T0 + 70, "ty": "frames", "iframeSharesRealm": False, "ipcFlooding": {"applied": 200}},
            {"t": T0 + 80, "ty": "markers", "why": "start", "list": "1", "every_ms": 250},
            {"t": T0 + 99000, "ty": "globals", "globalsAtEnd": {}, "hookHits": [
                {"fn": "querySelector", "pptr": False, "utilityScript": False, "puppeteerEval": False, "stack": ""}]}]


def rrweb_events():
    return [{"type": 4, "timestamp": T0 + 5, "data": {"href": "https://shop.example/x", "width": 1440, "height": 789}},
            {"type": 3, "timestamp": T0 + 1100, "data": {"source": 1, "positions": [
                {"x": 120, "y": 290, "id": 5, "timeOffset": -20}, {"x": 124, "y": 280, "id": 5, "timeOffset": 0}]}},
            {"type": 3, "timestamp": T0 + 1200, "data": {"source": 2, "type": 2, "id": 5, "x": 124, "y": 272,
                                                         "pointerType": 0}},
            {"type": 3, "timestamp": T0 + 1300, "data": {"source": 3, "id": 1, "x": 0, "y": 100}},
            {"type": 3, "timestamp": T0 + 1400, "data": {"source": 4, "width": 1440, "height": 700}},
            {"type": 3, "timestamp": T0 + 1500, "data": {"source": 5, "text": "***", "id": 7}}]


def changed(records, index, path, value):
    """A deep copy of records with the value at path (keys and list indexes) of records[index] set, or removed."""
    out = copy.deepcopy(records)
    node = out[index]
    for key in path[:-1]:
        node = node[key]
    if value is REMOVE:
        node.pop(path[-1])
    else:
        node[path[-1]] = value
    return out


def first(records, kind):
    return next(i for i, record in enumerate(records) if record.get("ty") == kind or record.get("type") == kind)


class Malformed(unittest.TestCase):
    def setUp(self):
        cake_home.scratch(self.addCleanup)
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key=KEY, disk_min_free_mb=0)
        self.con = store.db()
        self.addCleanup(self.con.close)
        self.sessions = 0

    def judged(self, r=None, x=None, e=None, legacy=False, headers=()):
        """Post one page view's upload (r, x, e default to the records above) as a new session, with these request
        headers, and judge it."""
        self.sessions += 1
        sid = f"{self.sessions:032x}"
        body = {"v": 1, "k": KEY, "s": sid, "pv": sid[::-1], "seq": 0, "t": T0, "u": "https://shop.example/x",
                "why": "start", "ua": CHROME, "wd": False, "vid": sid[1:] + "v", "e": rrweb_events() if e is None else e,
                "r": raw_records() if r is None else r, "x": signal_records() if x is None else x}
        if legacy:  # cake 0.3.4's script: no version, no page view, rrweb only
            body = {"k": KEY, "s": sid, "u": body["u"], "ua": CHROME, "wd": False, "e": body["e"]}
        sent = http.client.HTTPMessage()
        for name, value in headers:
            sent[name] = value
        answer = collect.from_local(Request("/collect", {}, sent, json.dumps(body).encode()))
        self.assertEqual(answer.status, 204)
        verdict = judging.rejudge(self.con, sid, now_ms=T0 + 10 ** 7)
        self.con.commit()  # the next upload writes too
        self.assertIn(verdict["class"], CLASSES)
        json.dumps(verdict, allow_nan=False)  # the pages read it as JSON
        return verdict

    def test_a_raw_field_of_another_type_leaves_the_judge_where_the_record_without_it_would(self):
        records = raw_records()
        cases = [("mousemove", ("ty",), []), ("click", ("pt",), ["mouse"]), ("pointerdown", ("pt",), {}),
                 ("click", ("s",), ["#buy"]), ("mouseover", ("s",), {"id": "buy"}), ("mousedown", ("cx",), ""),
                 ("click", ("cx",), "124"), ("click", ("r",), True), ("click", ("r",), "x"),
                 ("click", ("r", 2), None), ("click", ("d",), "x"), ("mousemove", ("mx",), math.inf),
                 ("keydown", ("kc",), ["letter"]), ("input", ("ic",), {}), ("pointerdown", ("pr",), math.nan),
                 ("mousemove", ("cx",), "x")]
        for kind, path, value in cases:
            with self.subTest(kind=kind, path=path, value=value):
                index = first(records, kind)
                field = path[0]
                self.assertEqual(self.judged(r=changed(records, index, path, value)),
                                 self.judged(r=changed(records, index, (field,), REMOVE)))

    def test_half_a_place_is_no_place(self):
        records = raw_records()
        for kind, gone, other in (("click", "cy", "cx"), ("mousedown", "cy", "cx"), ("mousemove", "my", "mx"),
                                  ("mousedown", "sy", "sx")):
            with self.subTest(kind=kind, gone=gone):
                index = first(records, kind)
                both = changed(changed(records, index, (gone,), REMOVE), index, (other,), REMOVE)
                self.assertEqual(self.judged(r=changed(records, index, (gone,), REMOVE)), self.judged(r=both))
                self.assertEqual(self.judged(r=changed(records, index, (gone,), None)), self.judged(r=both))

    def test_signal_records_of_another_shape_never_stop_the_judge(self):
        signals = signal_records()
        cases = [("page", ("ty",), []), ("page", ("n",), "first"), ("env", ("env",), True),
                 ("env", ("env", "userAgent"), {"ua": 1}), ("env", ("env", "platform"), ["MacIntel"]),
                 ("env", ("env", "languages"), 5), ("env", ("env", "languages"), [1, None]),
                 ("env", ("env", "tz"), ["UTC"]), ("env", ("env", "platform"), math.inf), ("env", ("env", "screen"), True), ("env", ("env", "screen", "h"), REMOVE),
                 ("env", ("env", "uaData"), True), ("auto", ("globalsAtLoad",), True),
                 ("auto", ("globalsAtLoad", "selenium_cdc"), 1), ("globals", ("hookHits",), "x"),
                 ("globals", ("hookHits", 0), None), ("probes", ("nativeTampering",), "x"),
                 ("botscent", ("reasons",), True), ("cdp", ("runtimeEnableLeak", "rounds"), "many"),
                 ("cdp", ("runtimeEnableLeak", "nameGetterCount"), 10 ** 400)]
        browser = (("User-Agent", CHROME), ("Accept-Language", "en-US,en"), ("Sec-Fetch-Mode", "cors"))
        baseline = self.judged()
        for kind, path, value in cases:
            for headers in ((), browser):  # with a browser's headers too: the uploads' User-Agent is compared
                with self.subTest(kind=kind, path=path, value=value, headers=bool(headers)):
                    verdict = self.judged(x=changed(signals, first(signals, kind), path, value), headers=headers)
                    self.assertEqual(verdict["class"], baseline["class"])

    def test_a_window_place_no_number_holds_is_no_place(self):
        """Two geometry records of one window size, the second at an infinite place: no jump is read, and no reason
        holds a number JSON cannot write."""
        records = raw_records()
        geo = records[first(records, "geo")]
        moved = dict(geo, t=geo["t"] + 1, g=geo["g"][:4] + [math.inf] + geo["g"][5:])
        self.assertEqual(self.judged(r=records + [moved]), self.judged(r=records))

    def test_numbers_too_large_for_their_differences_are_not_recorded(self):
        """Places a JavaScript number cannot count in whole pixels (beyond 2**53): a move at -10**308 next to one at
        10**308, whose distance no float holds, and a window that jumps between -1e308 and 1e308 on the screen. They
        leave the judge where the records without them would."""
        records = raw_records()
        index = first(records, "mousemove")
        far = changed(changed(records, index, ("cx",), -10 ** 308), index + 1, ("cx",), 10 ** 308)
        none = changed(changed(records, index, ("cx",), REMOVE), index + 1, ("cx",), REMOVE)
        self.assertEqual(self.judged(r=far), self.judged(r=none))
        geo = records[first(records, "geo")]
        windows = [dict(geo, t=geo["t"] + k + 1, g=geo["g"][:4] + [x] + geo["g"][5:]) for k, x in enumerate((-1e308,
                                                                                                             1e308))]
        self.assertEqual(self.judged(r=records + windows), self.judged(r=records))

    def test_a_window_whose_outer_height_is_no_number_has_no_outer_change(self):
        records = raw_records()
        geo = records[first(records, "geo")]
        resized = dict(geo, t=geo["t"] + 1, g=[geo["g"][0], geo["g"][1] - 56, geo["g"][2], "unknown"] + geo["g"][4:])
        self.judged(r=records + [resized])

    def test_a_second_page_whose_number_is_no_number_is_ordered_by_its_time(self):
        second = [dict(record, t=record["t"] + 1) for record in signal_records()[:2]]
        self.judged(x=signal_records() + changed(second, 0, ("n",), "2"))

    def test_rrweb_events_of_another_shape_never_stop_the_judge(self):
        events = rrweb_events()
        cases = [(4, ("data",), True), (3, ("data",), ["x"]), (3, ("data", "positions"), True),
                 (3, ("data", "positions", 0), None), (3, ("data", "positions", 0, "x"), math.nan),
                 (3, ("data", "positions", 0, "timeOffset"), "x"), (3, ("data", "positions", 0, "timeOffset"), 2 ** 64),
                 (3, ("data", "source"), [1])]
        interaction = 2
        cases += [(interaction, ("data", "type"), [2]), (interaction, ("data", "pointerType"), {}),
                  (interaction, ("data", "x"), math.inf)]
        for at, path, value in cases:
            index = at if at == interaction else first(events, at)
            for legacy in (False, True):
                with self.subTest(at=at, path=path, value=value, legacy=legacy):
                    self.judged(e=changed(events, index, path, value), legacy=legacy)

    def test_collect_keeps_a_page_record_and_an_environment_record_of_another_shape(self):
        signals = signal_records()
        for kind, path, value in (("page", ("rd",), True), ("page", ("rd",), ["a.example"]), ("page", ("ck",), 7),
                                  ("page", ("tzo",), 2 ** 64), ("env", ("env",), "x"),
                                  ("env", ("env", "uaData"), [1]), ("env", ("env", "vendor"), {}),
                                  ("env", ("env", "tzOffset"), 2 ** 70)):
            with self.subTest(kind=kind, path=path, value=value):
                self.judged(x=changed(signals, first(signals, kind), path, value))


if __name__ == "__main__":
    unittest.main()
