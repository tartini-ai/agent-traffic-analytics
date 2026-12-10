// Tests for the fixture /api of the screenshot and dev servers: the same routes, filters and errors as the
// contract, and every answer fits its schema. Usage: node --test scripts/   (npm test)
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createServer } from "node:http"
import path from "node:path"
import { after, before, test } from "node:test"
import { CONTRACT } from "./check-schemas.mjs"
import { LIBRARY, fixtureApi } from "./fixture-api.mjs"
import { loadSchemas, validate } from "./json-schema.mjs"

const schemas = loadSchemas(CONTRACT.schemaDir)
let server, base
before(async () => {
  const api = fixtureApi()
  server = createServer((req, res) => api(req, res, () => { res.statusCode = 418; res.end() }))
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve))
  base = `http://127.0.0.1:${server.address().port}`
})
after(() => server.close())

async function call(url, init) {
  const res = await fetch(base + url, init)
  return { status: res.status, body: res.headers.get("content-type")?.includes("json") ? await res.json() : null }
}
const fits = (body, file) => assert.deepEqual(validate(body, schemas.get(file), file, schemas), [])
const post = (body, type = "application/json") => call("/api/settings", { method: "POST", headers: { "content-type": type }, body: JSON.stringify(body) })
const ids = (body) => body.results.map((s) => s.id)

test("every GET endpoint answers its sample, and each fits its schema", async () => {
  for (const [url, file] of [["/api/overview", "overview"], ["/api/sessions", "sessions"], ["/api/session/7f3a-c1", "session"],
    ["/api/session/2b9e-c4", "session"], ["/api/session/7f3a-c1/replay?chunk=0", "replay"], ["/api/session/6e0f-13/replay?chunk=4", "replay"],
    ["/api/settings", "settings"], ["/api/setup", "setup"], ["/api/health", "health"], ["/api/register", "register"]]) {
    const { status, body } = await call(url)
    assert.equal(status, 200, url)
    fits(body, `${file}.schema.json`)
  }
})

test("the samples' AgentCake has registered, so every page shows at once", async () => {
  const { body } = await call("/api/register")
  assert.equal(body.registered, true)
})

test("the samples answer as the local page, which has no login, so no page shows the login page", async () => {
  const { status } = await call("/api/login")
  assert.equal(status, 404)
})

test("the session list filters by verdict, split and agent like the real one", async () => {
  assert.deepEqual(ids((await call("/api/sessions?verdict=agent")).body), ["7f3a-c1", "a91e-07", "19fc-90", "b06c-41", "f8a2-6d", "6e0f-13", "4c2d-71"])
  assert.deepEqual(ids((await call("/api/sessions?turns=human_agent")).body), ["7f3a-c1", "f8a2-6d", "4c2d-71"])
  assert.deepEqual(ids((await call("/api/sessions?verdict=agent&turns=agent_only&agent=Grok%20Bot")).body), ["b06c-41"])
  assert.deepEqual(ids((await call("/api/sessions?verdict=bot")).body), ["c2d0-5b", "d3e1-8a"])
  assert.deepEqual(ids((await call("/api/sessions?agent=Muse")).body), ["a91e-07"])
  // a session two agents acted in, one in each of its tabs, is either agent's
  assert.deepEqual(ids((await call("/api/sessions?agent=Codex%20in-app%20browser")).body), ["6e0f-13", "4c2d-71"])
})

test("the session list keeps the sessions of one likely intent and counts each intent under the other filters, like the real one", async () => {
  const shopping = (await call("/api/sessions?intent=shopping")).body
  fits(shopping, "sessions.schema.json")
  assert.deepEqual(ids(shopping), ["7f3a-c1", "a91e-07", "2b9e-c4", "6e0f-13", "4c2d-71"])
  // the counts and agent names are those of its sessions; how many each intent has is the whole list's
  assert.deepEqual([shopping.counts, shopping.total], [{ all: 5, human: 1, agent: 4, bot: 0, agent_only: 2, human_agent: 2, thin: 0 }, 5])
  assert.deepEqual(shopping.agent_names, ["Claude in Chrome", "Muse · Cloud browser", "Codex in-app browser"])
  const whole = (await call("/api/sessions")).body
  assert.deepEqual(shopping.intent_counts, whole.intent_counts)
  assert.deepEqual(ids((await call("/api/sessions?intent=comparing&verdict=agent")).body), ["19fc-90", "b06c-41", "f8a2-6d"])
  assert.deepEqual(ids((await call("/api/sessions?intent=login&verdict=agent")).body), [])
  // another filter narrows the list: each intent is counted on the sessions that filter keeps, whatever the intent
  for (const url of ["/api/sessions?verdict=bot", "/api/sessions?verdict=bot&intent=shopping"]) {
    const { body } = await call(url)
    fits(body, "sessions.schema.json")
    assert.deepEqual(body.intent_counts, { shopping: 0, quick_visit: 1, collecting: 1, comparing: 0, login: 0, browsing: 0 }, url)
  }
})

test("Top agents counts only the Agent sessions of one likely intent, each agent of a session once, from the sample rows", async () => {
  const list = (await call("/api/sessions")).body
  const whole = (await call("/api/web")).body
  const shopping = (await call("/api/web?intent=shopping")).body
  fits(shopping, "web.schema.json")
  // the rows carry each session's pages, and no visitor ID or active time
  const pages = (...ids) => ids.reduce((n, id) => n + list.results.find((s) => s.id === id).pages, 0)
  assert.deepEqual(shopping.agents.map((a) => [a.label, a.sessions, a.visitors, a.page_views, a.active_ms, a.pages_per_session]), [
    ["Claude in Chrome", 2, null, pages("7f3a-c1", "4c2d-71"), null, pages("7f3a-c1", "4c2d-71") / 2],
    ["Codex in-app browser", 2, null, pages("6e0f-13", "4c2d-71"), null, pages("6e0f-13", "4c2d-71") / 2],
    ["Muse · Cloud browser", 1, null, pages("a91e-07"), null, pages("a91e-07")]])
  assert.deepEqual({ ...shopping, agents: whole.agents }, whole, "the rest of the answer is the sample's")
  assert.deepEqual((await call("/api/web?intent=login")).body.agents, [])
  // as the API names each agent of a session once (agentcake/api/rows.py names), no sample row names one twice
  for (const s of list.results) if (s.agents) assert.equal(new Set(s.agents.map((a) => a.label)).size, s.agents.length, s.id)
  // no intent has more of an agent's sessions or page views than the whole range has
  for (const key of Object.keys(list.intent_counts)) {
    for (const agent of (await call(`/api/web?intent=${key}`)).body.agents) {
      const all = whole.agents.find((a) => a.label === agent.label)
      assert.ok(all && agent.sessions <= all.sessions && agent.page_views <= all.page_views, `${key}: ${agent.label}`)
    }
  }
  // the dashboard's own answer takes no intent
  assert.deepEqual((await call("/api/overview?intent=shopping")).body, (await call("/api/overview")).body)
})

test("a session of two tabs answers each tab's replay chunks by ?tab=, and no tab of another session", async () => {
  const { body: detail } = await call("/api/session/4c2d-71")
  for (const tab of detail.tabs) {
    for (const [n, span] of tab.replay.chunks.entries()) {
      const { status, body } = await call(`/api/session/4c2d-71/replay?chunk=${n}&tab=${tab.id}`)
      assert.equal(status, 200, `${tab.id} chunk ${n}`)
      assert.deepEqual([body.start_ms, body.end_ms], [span.start_ms, span.end_ms], `${tab.id} chunk ${n}`)
    }
  }
  assert.equal((await call("/api/session/4c2d-71/replay?chunk=0&tab=6e0f-13")).status, 404)
})

test("the next page of the sample list is empty and last", async () => {
  const { body } = await call("/api/sessions?cursor=sample-page-2")
  assert.deepEqual([body.results, body.next], [[], null])
})

test("each sample session answers its own replay chunks, in order", async () => {
  for (const id of ["7f3a-c1", "6e0f-13", "19fc-90"]) {
    const { body: detail } = await call(`/api/session/${id}`)
    for (const [n, span] of detail.replay.chunks.entries()) {
      const { status, body } = await call(`/api/session/${id}/replay?chunk=${n}`)
      assert.equal(status, 200, `${id} chunk ${n}`)
      assert.deepEqual([body.chunk, body.start_ms, body.end_ms], [n, span.start_ms, span.end_ms], `${id} chunk ${n}`)
    }
  }
})

test("unknown sessions, chunks, filters and addresses get an error body", async () => {
  for (const [url, status] of [["/api/session/0000-00", 404], ["/api/session/7f3a-c1/replay?chunk=99", 404], ["/api/session/7f3a-c1/replay?chunk=x", 404],
    ["/api/session/2b9e-c4/replay?chunk=0", 404], ["/api/session/..%2Fsession/replay?chunk=0", 404], ["/api/sessions?verdict=robots", 400],
    ["/api/sessions?intent=robots", 400], ["/api/web?intent=robots", 400], ["/api/nothing", 404],
    // keys every object inherits are no intent either
    ["/api/sessions?intent=constructor", 400], ["/api/web?intent=toString", 400], ["/api/web?intent=__proto__", 400],
    ["/api/sessions?verdict=constructor", 400], ["/api/sessions?turns=hasOwnProperty", 400]]) {
    const answer = await call(url)
    assert.equal(answer.status, status, url)
    fits(answer.body, "error.schema.json")
  }
})

test("POST /api/settings changes only the given fields and keeps them", async () => {
  const saved = await post({ retention_days: 90, hook_dom: true, site_domain: "https://shop.example.org/" })
  assert.equal(saved.status, 200)
  fits(saved.body, "settings.schema.json")
  assert.deepEqual([saved.body.retention_days, saved.body.hook_dom, saved.body.site_domain], [90, true, "shop.example.org"])
  assert.equal((await call("/api/settings")).body.retention_days, 90)
})

test("POST /api/settings refuses what cake would refuse", async () => {
  for (const [body, type] of [[{ retention_days: 7 }, "application/json"], [{ budget_mb: 3 }, "application/json"], [{ theme: "dark" }, "application/json"],
    [{ auto_free: "yes" }, "application/json"], [{ auto_free: false }, "text/plain"], [{ layers: { verify: false } }, "application/json"]]) {
    const answer = await post(body, type)
    assert.equal(answer.status, 400, JSON.stringify(body) + " " + type)
    fits(answer.body, "error.schema.json")
  }
})

test("anything outside /api goes on to the next handler", async () => {
  assert.equal((await call("/index.html")).status, 418)
})

test("the library set answers cake's own answers on the fixed test library, and the plain samples for the rest", async () => {
  const api = fixtureApi({ set: LIBRARY })
  const library = createServer((req, res) => api(req, res, () => { res.statusCode = 418; res.end() }))
  await new Promise((resolve) => library.listen(0, "127.0.0.1", resolve))
  const get = async (url) => (await fetch(`http://127.0.0.1:${library.address().port}${url}`)).json()
  try {
    for (const [endpoint, file] of [["overview", "overview"], ["sessions", "sessions"], ["setup", "setup"]]) {
      const body = await get(`/api/${endpoint}`)
      fits(body, `${file}.schema.json`)
      assert.notDeepEqual(body, (await call(`/api/${endpoint}`)).body, `${endpoint}: not the plain sample`)
    }
    assert.deepEqual(await get("/api/settings"), JSON.parse(readFileSync(path.join(CONTRACT.fixtureDir, "settings.json"), "utf8")))
  } finally { library.close() }
})
