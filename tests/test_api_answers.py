"""agentcake/api/answers.py: who may ask /api, JSON bodies, and the error body every refusal carries.

    python3 -I -m unittest discover -s tests -p test_api_answers.py -v      (from the AgentCake folder)

Only this computer's own pages may ask: a Host that names another site (a DNS rebinding page) or an Origin that is
not the page's own is refused 403, even for a GET; the local page reached through a tunnel on another port is still
itself. A POST must be JSON (415) holding one object (400). A query value that is not one of the choices, and an
address under /api that no view answers, are refused with the contract's error body.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from api_client import Client, contract_problems, strict_json  # noqa: E402
from agentcake import config, streams, store  # noqa: E402
from agentcake.api import answers  # noqa: E402


class Asking(unittest.TestCase):
    def setUp(self):
        os.environ["CAKE_HOME"] = tempfile.mkdtemp(prefix="cake-test-")
        os.environ.pop("CAKE_PORT", None)
        config.save_user(site_key="ck_answers", disk_min_free_mb=0)
        self.port = config.load_cfg()["port"]

    def error(self, answer, status):
        self.assertEqual(answer.status, status, answer.body)
        self.assertEqual(contract_problems(answer.body, "error"), [])
        return answer.body["error"]

    def test_the_local_page_may_ask_by_either_name(self):
        for host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}"):
            self.assertEqual(Client(host).get("/api/health").status, 200, host)

    def test_a_site_whose_name_points_at_this_computer_is_refused(self):
        self.assertIn("at 127.0.0.1 or localhost", self.error(Client("evil.example:7878").get("/api/health"), 403))
        self.error(Client().get("/api/sessions", headers={"Host": None}), 403)

    def test_another_origin_is_refused_even_for_a_get(self):
        answer = Client().get("/api/health", headers={"Origin": "https://evil.example"})
        self.error(answer, 403)
        same = Client().get("/api/health", headers={"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(same.status, 200)

    def test_the_page_through_a_tunnel_on_another_port_is_still_itself(self):
        tunnel = Client("127.0.0.1:17999")
        self.assertEqual(tunnel.get("/api/health", headers={"Origin": "http://127.0.0.1:17999"}).status, 200)
        self.error(tunnel.get("/api/health", headers={"Origin": f"http://127.0.0.1:{self.port}"}), 403)

    def test_a_post_must_be_one_json_object(self):
        client = Client()
        self.assertIn("application/json", self.error(client.post("/api/settings", b"auto_free=1",
                                                                 content_type="application/x-www-form-urlencoded"), 415))
        self.error(client.post("/api/settings", b"[1, 2]"), 400)
        self.error(client.post("/api/settings", b"{not json"), 400)
        deep = 1_000_000  # levels: deeper than json reads in any thread (json raises RecursionError, not ValueError)
        self.error(client.post("/api/settings", b"[" * deep + b"]" * deep), 400)

    def test_a_value_that_is_not_a_choice_names_the_choices(self):
        said = self.error(Client().get("/api/overview", range="year"), 400)
        self.assertEqual(said, "range must be one of the following values: 24h, 7d, 30d, all.")

    def test_today_is_no_range_any_more(self):
        """An old bookmark's range=today: the pages open on their default range instead, the API refuses it."""
        for path in ("/api/overview", "/api/web", "/api/sessions"):
            said = self.error(Client().get(path, range="today"), 400)
            self.assertEqual(said, "range must be one of the following values: 24h, 7d, 30d, all.", path)

    def test_a_lone_surrogate_goes_out_as_its_escape(self):
        """A stored record keeps half of a cut emoji as JSON's escape (upload.record_text), and an answer may give it
        back (a 0.3.x replay's href, on the session page): UTF-8 cannot write it, so the answer writes the escape, which
        JSON.parse reads as the same text. An error that names it, too."""
        for answer in (answers.ok({"href": "https://shop.example.com/\ud800", "name": "Café"}),
                       answers.error_text(400, "no setting \udc80")):
            with self.subTest(body=answer.body[:30]):
                written = answer.body.encode("utf-8")
                self.assertEqual(strict_json(written.decode("utf-8")), strict_json(answer.body))
        self.assertIn("Café", answers.ok({"name": "Café"}).body, "other text is written as it is")

    def test_a_number_json_cannot_hold_goes_out_as_null(self):
        """As JSON.stringify writes it: Python's json reads 1e400 as infinity, and a browser's JSON.parse refuses the
        Infinity that Python would write back."""
        value = {"events": [{"data": {"x": float("inf"), "y": [float("-inf"), float("nan"), 1.5], "n": 2}}]}
        self.assertEqual(strict_json(answers.ok(value).body),
                         {"events": [{"data": {"x": None, "y": [None, None, 1.5], "n": 2}}]})

    def test_a_number_json_cannot_hold_deep_in_a_value_goes_out_as_null_too(self):
        """The walk has no recursion limit of its own (Python's json reads a record deeper than Python's recursion
        limit on 3.12 and later); an answer that deep still goes out, as deep as the encoder writes."""
        def nested(depth):
            value = [float("inf")]
            for _ in range(depth):
                value = [value]
            return value

        walked = answers._finite(nested(1_500))
        for _ in range(1_500):
            walked = walked[0]
        self.assertEqual(walked, [None])
        written = strict_json(answers.ok({"deep": nested(200)}).body)["deep"]
        for _ in range(200):
            written = written[0]
        self.assertEqual(written, [None])

    def test_a_value_that_holds_itself_is_refused_not_walked_for_ever(self):
        looped = [float("inf")]
        looped.append(looped)
        with self.assertRaises(ValueError):
            answers.ok(looped)

    def test_a_replay_event_holding_1e400_still_reads_as_json(self):
        """A replay event that a client other than cake.js sent with 1e400 in it (JSON.stringify writes null)."""
        con = store.db()
        self.addCleanup(con.close)
        t0 = 1_794_600_000_000
        con.execute("INSERT INTO sessions(id, start_ms, end_ms, url, origin, is_test, first_action_ms, last_action_ms) "
                    "VALUES('big', ?, ?, 'https://shop.example/', 'site', 0, ?, ?)", (t0, t0 + 1_000, t0, t0 + 1_000))
        events = [{"type": 4, "timestamp": t0, "data": {"href": "https://shop.example/", "width": 1280, "height": 720}},
                  {"type": 3, "timestamp": t0 + 500, "data": {"source": 1, "positions": [{"x": float("inf"), "y": 1,
                                                                                         "id": 1, "timeOffset": 0}]}}]
        streams.append(con, "big", "rrweb", [(event["timestamp"], event) for event in events], t0 + 1_000)
        con.commit()
        answer = Client().get("/api/session/big/replay", chunk="0")
        self.assertEqual(answer.status, 200, answer.body)
        self.assertIsNone(answer.body["events"][1]["data"]["positions"][0]["x"])

    def test_an_address_no_view_answers_is_a_json_404(self):
        self.assertIn("/api/nothing", self.error(Client().get("/api/nothing"), 404))
        self.error(Client().post("/api/nothing", {}), 404)


if __name__ == "__main__":
    unittest.main()
