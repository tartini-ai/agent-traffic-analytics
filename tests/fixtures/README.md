# Test fixtures

Data the tests read: made-up data, and third-party data whose licence lets it be passed on.

| Folder or file | What it is |
|---|---|
| `env_rules/cases.json` | Hand-written hit and miss cases of every environment rule, on an ordinary Chrome with made-up values |
| `judge_0_3_4/model.json` | cake 0.3.4's hand-set model parameters, the reference `agentcake/detect/timeline.py` is checked against |
| `link_addresses.json` | Made-up addresses of links and pages as websites have them, with where a secret stands in each: the page script, the reading of uploads and the cleaning of what is stored already go through them |
| `motion_attestation/` | motion-attestation's 27 human captures (MIT, with their licence), regression data for the behaviour layer |
| `replay_0_6_8/typed-values.json` | What 0.6.8's page script recorded of a made-up page with made-up values typed into its fields: how the private text it kept looks in a replay, for the tests of the cleaning (`agentcake/replay_cleanup.py`) |

`tests/synthetic_sessions.py` writes made-up visits by rule for the tests that need a session with enough actions,
`tests/vectors/` holds the middleware's made-up test vectors and the published Web Bot Auth ones
(`tests/vectors/web-bot-auth/README.md`), and `web/src/data/fixtures/` the local pages' samples.

AgentCake's own recordings (the behaviour lab's sessions, real cake.js uploads of the demo shop) and the tests on
them stay with the maintainers and are not published; the model's parameters that come from them are
(`agentcake/data/`).
