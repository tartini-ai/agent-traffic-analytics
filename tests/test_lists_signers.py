"""The bundled Web Bot Auth signers, read on this computer without any network.

    python3 -I -m unittest discover -s tests -v      (from the cake folder)

Signers resolve to names with their bundled Ed25519 keys; a rolling expiry is not bundled as a fixed one; keys are
kept per signer, as the verifier takes them; every stored directory response still verifies with the keys it carries
(draft -01 section 5.5.3), which for muse.ai are signatures Meta made itself; Meta's Muse resolves from
Signature-Agent "https://muse.ai" to its keys, and Parallel's Shap-User from "https://shap-user.parallel.ai"; a signer
that stopped signing keeps its keys and says so.
Split from test_lists.py.
"""
import base64, datetime, hashlib, json, os, sys, unittest, urllib.parse

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from agentcake.detect import ed25519, keydirectory, lists, lists_keys, sfv, webbotauth  # noqa: E402

BUNDLED = os.path.join(HERE, "agentcake", "data", "lists")
with open(os.path.join(BUNDLED, "sources.json"), encoding="utf-8") as f:
    SIGNERS = json.load(f)["signers"]
KEY_FIELDS, TOLERANCE = SIGNERS["key_fields"], SIGNERS["rolling_tolerance_s"]  # the fields of a key the build keeps
with open(os.path.join(BUNDLED, "signers.json"), encoding="utf-8") as f:
    DIRECTORIES = {host: signer["directory"] for host, signer in json.load(f)["signers"].items()}


class SignersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = lists.Lists.load(BUNDLED)

    def test_signers_resolve_to_names_with_ed25519_keys(self):
        for host, name in [("chatgpt.com", "chatgpt"), ("api.manus.im", "manus"), ("agent.bot.goog", "google-agent")]:
            with self.subTest(host=host):
                signer = self.snapshot.signer(host)
                self.assertEqual(signer["name"], name)
                self.assertTrue(signer["keys"])
                self.assertTrue(all(k["kty"] == "OKP" and k["crv"] == "Ed25519" and k["x"] for k in signer["keys"]))
                self.assertTrue(signer["keys_fetched_at"])

    def test_rolling_expiry_is_not_bundled_as_a_fixed_expiry(self):
        # chatgpt.com answers every fetch with "now plus seven days"; bundling that would end verification a week
        # after each release, so the key carries the rolling lifetime instead.
        key = self.snapshot.signer("chatgpt.com")["keys"][0]
        self.assertNotIn("exp", key)
        self.assertGreater(key["rolling_expiry_s"], 0)

    def test_key_directories_use_the_per_signer_format_the_verifier_takes(self):
        # Web Bot Auth draft -01 section 5.4: keys are looked up per signer, never by keyid alone.
        directories = self.snapshot.key_directories()
        self.assertEqual(set(directories), set(self.snapshot.signer_hosts()))
        self.assertTrue(all(isinstance(keys, list) and keys for keys in directories.values()))

    def test_signed_directory_responses_are_kept_for_checking_later(self):
        # Draft -01 section 5.5.3 and appendix B: bundled keys are tied to the signer only through the signed
        # directory response, so its signature, the signed headers and the body are stored as they arrived.
        response = self.snapshot.directory_response("chatgpt.com")
        self.assertIn('tag="http-message-signatures-directory"', response["headers"]["signature-input"])
        self.assertTrue(response["headers"]["signature"])
        self.assertEqual(json.loads(response["body"])["keys"][0]["x"],
                         self.snapshot.signer("chatgpt.com")["keys"][0]["x"])

    def test_muse_signs_as_muse_ai_with_the_keys_its_directory_names(self):
        # Meta's Muse signs with Signature-Agent "https://muse.ai" since 2026-11-07. Meta publishes no example
        # request, so the check is that the directory reads and its keyids line up: each bundled key's RFC 7638
        # thumbprint is the kid Meta gives it, and the keyids that signed the directory response are those keys.
        signer = self.snapshot.signer("muse.ai")
        self.assertEqual((signer["name"], signer["display"], signer["operator"], signer["kind"]),
                         ("muse", "Muse", "Meta", "cloud-agent"))
        thumbprints = {keydirectory.thumbprint(key) for key in signer["keys"]}
        self.assertEqual(thumbprints, {key["kid"] for key in signer["keys"]})
        signed_with = {member.params["keyid"] for member in self.directory_signatures("muse.ai")[0].values()}
        self.assertEqual(signed_with, thumbprints)
        settings = webbotauth.default_settings()
        directory = keydirectory.KeyDirectory(self.snapshot.key_directories(), settings)
        named = keydirectory.signer_identifier("https://muse.ai", settings)
        self.assertTrue(all(directory.find(named, keyid) for keyid in thumbprints))

    def test_parallels_shap_user_signs_as_shap_user_parallel_ai_with_the_keys_its_directory_names(self):
        # Parallel says Shap-User signs its requests with Web Bot Auth and publishes its keys at shap-user.parallel.ai
        # (parallel.ai/parallel-web-systems-bots, read 2026-12-05). As for Muse, the directory reads, each bundled key's
        # RFC 7638 thumbprint is the kid Parallel gives it, and the keyids that signed its response are those keys.
        host = "shap-user.parallel.ai"
        signer = self.snapshot.signer(host)
        self.assertEqual((signer["name"], signer["display"], signer["operator"], signer["kind"]),
                         ("shap-user", "Shap", "Parallel", "ai-assistant"))
        thumbprints = {keydirectory.thumbprint(key) for key in signer["keys"]}
        for key in signer["keys"]:
            self.assertEqual(keydirectory.thumbprint(key), key["kid"])
        inputs = self.directory_signatures(host)[0]
        self.assertEqual({member.params["keyid"] for member in inputs.values()}, thumbprints)
        self.assertTrue(all("content-digest" in {item.value for item in member.items} for member in inputs.values()))
        settings = webbotauth.default_settings()
        directory = keydirectory.KeyDirectory(self.snapshot.key_directories(), settings)
        named = keydirectory.signer_identifier("https://shap-user.parallel.ai", settings)
        self.assertTrue(all(directory.find(named, keyid) for keyid in thumbprints))

    def test_every_bundled_directory_response_verifies_with_the_keys_it_carries(self):
        # Draft -01 section 5.5.3: a directory signs its response with its own keys over "@authority";req: each
        # signature ties the key that made it to the host asked, and one that also covers content-digest ties the body,
        # with every key it lists. For muse.ai these are signatures Meta made itself.
        for host in self.snapshot.signer_hosts():
            with self.subTest(host=host):
                inputs, values = self.directory_signatures(host)
                self.assertEqual(set(inputs), set(values))  # no signature without its input, and no input without one
                response = self.snapshot.directory_response(host)
                url = urllib.parse.urlsplit(response["url"])  # the directory asked: https, the host alone (no port)
                self.assertEqual((url.scheme, url.netloc, response["url"]), ("https", host, DIRECTORIES[host]))
                self.assertEqual(DIRECTORIES[host], SIGNERS["directory"].format(host=host))  # the well-known path
                self.assert_keys_are_the_bodys(self.snapshot.signer(host)["keys"], response)
                bundled = self.snapshot.signer(host)["keys"]
                keys = {**{keydirectory.thumbprint(key): key for key in bundled},
                        **{key["kid"]: key for key in bundled if "kid" in key}}  # agent.bot.goog signs by kid
                self.assertTrue(inputs)
                if "content-digest" in response["headers"]:
                    digest = sfv.parse_dictionary(response["headers"]["content-digest"])["sha-256"].value
                    self.assertEqual(digest, hashlib.sha256(response["body"].encode("utf-8")).digest())
                for label, member in inputs.items():
                    # the host asked is covered (api.manus.im covers "@authority" without ;req), as a directory's
                    self.assertIn("@authority", {item.value for item in member.items}, label)
                    self.assertEqual(member.params.get("tag"), "http-message-signatures-directory", label)
                    x = keys[member.params["keyid"]]["x"]
                    public_key = base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
                    base = directory_signature_base(host, response["headers"], member)
                    self.assertTrue(ed25519.verify(public_key, base, values[label].value), label)

    def assert_keys_are_the_bodys(self, bundled, response):
        """The bundled keys are the Ed25519 keys the stored body lists (read here, not by the build), each once, with
        the fields the verifier reads; an expiry that rolls forward is kept as its lifetime, which must be what the
        body's exp was at the fetch."""
        published = [key for key in json.loads(response["body"])["keys"]
                     if key.get("kty") == "OKP" and key.get("crv") == "Ed25519"]
        self.assertEqual(sorted(key["x"] for key in bundled), sorted(key["x"] for key in published))
        fetched = datetime.datetime.fromisoformat(response["fetched_at"]).timestamp()
        unused = list(published)
        for key in bundled:  # each published record serves one bundled key, the one with its kid and x
            source = next((item for item in unused if (item["x"], item.get("kid")) == (key["x"], key.get("kid"))), None)
            self.assertIsNotNone(source, f"{key.get('kid')}: not in the body, or bundled twice")
            unused.remove(source)
            self.assertEqual({field: key.get(field) for field in KEY_FIELDS if field != "exp"},
                             {field: source.get(field) for field in KEY_FIELDS if field != "exp"})
            if "rolling_expiry_s" in key:
                self.assertNotIn("exp", key)
                self.assertLess(abs(source["exp"] - fetched - key["rolling_expiry_s"]), TOLERANCE)
            else:
                self.assertEqual(key.get("exp"), source.get("exp"))

    def test_every_signer_and_no_other_host_has_its_keys_and_its_stored_response(self):
        with open(os.path.join(BUNDLED, "keys.json"), encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual(set(stored["directories"]), set(DIRECTORIES))
        self.assertEqual(set(stored["responses"]), set(DIRECTORIES))

    def test_the_build_keeps_every_field_of_a_key_the_verifier_reads(self):
        # keydirectory.py: kty and crv choose the key, x is the key, kid finds it, nbf and exp bound its use; a record
        # goes through the build's own filter and is found by its published kid (fourth Codex review)
        reads = {"kty", "crv", "x", "kid", "nbf", "exp"}
        self.assertLessEqual(reads, set(KEY_FIELDS))
        x = self.snapshot.signer("agent.bot.goog")["keys"][0]["x"]
        published = {"kty": "OKP", "crv": "Ed25519", "x": x, "kid": "published-kid", "nbf": 1, "exp": 4102444800,
                     "use": "sig", "alg": "Ed25519"}
        [kept] = lists_keys.ed25519_keys(json.dumps({"keys": [published]}), KEY_FIELDS)
        self.assertEqual(kept, {field: published[field] for field in KEY_FIELDS if field in published})
        self.assertLessEqual(reads, set(kept))
        settings = webbotauth.default_settings()
        directory = keydirectory.KeyDirectory({"signer.example": [kept]}, settings)
        self.assertTrue(directory.find(keydirectory.signer_identifier("https://signer.example", settings),
                                       "published-kid"))

    def test_a_signer_that_stopped_signing_keeps_its_keys_and_says_so(self):
        # Published keys are still usable to verify signed requests. Reports of unsigned traffic do not revoke them.
        with open(os.path.join(BUNDLED, "signers.json"), encoding="utf-8") as f:
            signer = json.load(f)["signers"]["cursorusercontent.com"]
        self.assertEqual((signer["name"], signer["signing"]["state"]), ("grok-bot", "stopped"))
        self.assertTrue(signer["signing"]["since"] and signer["signing"]["note"])
        self.assertTrue(self.snapshot.signer("cursorusercontent.com")["keys"])

    def directory_signatures(self, host):
        headers = self.snapshot.directory_response(host)["headers"]
        return sfv.parse_dictionary(headers["signature-input"]), sfv.parse_dictionary(headers["signature"])

    def test_unknown_signer(self):
        self.assertIsNone(self.snapshot.signer("example.com"))
        self.assertIsNone(self.snapshot.directory_response("example.com"))


def directory_signature_base(host, headers, member):
    """The RFC 9421 signature base of a stored directory response: "@authority";req is the host that was asked, any
    other covered component is a stored response header (chatgpt.com covers content-digest)."""
    lines = [f"{sfv.serialize(item)}: {host}" if item.value == "@authority"
             else f'"{item.value}": {headers[item.value]}' for item in member.items]
    lines.append(f'"@signature-params": {sfv.serialize(member)}')
    return "\n".join(lines).encode("ascii")
