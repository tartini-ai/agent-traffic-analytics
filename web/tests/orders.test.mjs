// The dashboard's three shop cards in Chromium, against the built app and the sample /api/orders (DESIGN.md §6.1):
// Orders (Agent and Human orders, each agent, most orders first, opening its sessions; while sessions are still being
// read, how many, also before any is counted), Shop funnel (a row per page Settings names; the paths stopped sessions
// viewed last, each opening that verdict's sessions on that path, escaped; no table when no session opened the shop's
// pages) and Where agents get stuck (each blocker with its latest moments, each opening the session's replay at that
// moment, in that tab and the dashboard's range; Show all keeps the keyboard on the moments); before an order page is
// set, only the Orders card, with a link to Settings; a report that fails, inside the Orders card only; and the report
// asked for the dashboard's range, again when it changes.
// Usage: node --test tests/
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { after, before, test } from "node:test"
import { clock, integer, percent } from "../src/lib/format.ts"
import { RANGES, WORDS } from "../src/lib/words.ts"
import { openTab, sample, startApp } from "./app.mjs"

const WAIT_MS = 15000
const W = WORDS.orders
const judging = JSON.parse(readFileSync(new URL("../../agentcake/data/judging.en.json", import.meta.url), "utf8"))
const COUNTED = ["agent", "human"]
let app
before(async () => { app = await startApp() })
after(() => app?.close())

const orders = sample("orders"), setup = sample("setup")
const RECORDED = { ...setup, recorded: { sessions: 9, site: 9, agent: 4 } }
const NONE = { sessions: 0, ordered: 0, orders: 0, conversion: null }
/** What /api/orders answers before an order page is set (agentcake/api/orders.py empty()). */
const NOT_SET_UP = { set_up: false, steps: [], unread: 0, totals: { agent: NONE, human: NONE }, agents: [], funnel: [], blockers: [] }
const NOBODY = { reached: 0, median_ms: null, stopped: 0, stopped_at: [] }

/** ordersAnswer: /api/orders' answer (status: its HTTP status), by default the sample; query: the dashboard's address
 *  after its path. */
async function open({ ordersAnswer, status = 200, query = "" } = {}) {
  const tab = await openTab(app)
  await tab.page.route("**/api/setup", (route) => route.fulfill({ json: RECORDED }))
  if (ordersAnswer) await tab.page.route("**/api/orders**", (route) => route.fulfill({ status, json: ordersAnswer }))
  await tab.page.goto(app.url(`#/dashboard${query}`))
  await tab.page.getByRole("region", { name: W.title }).waitFor({ timeout: WAIT_MS })
  return tab
}

const card = (page, name) => page.getByRole("region", { name })
const text = async (locator) => (await locator.innerText()).replace(/\s+/g, " ")
const links = (locator, attribute) => locator.locator("a").evaluateAll((all, name) => all.map((a) => a.getAttribute(name)), attribute)
const sessionsOf = (verdict) => `${judging.verdicts[verdict].label} ${WORDS.sessions}`
const when = (m) => W.moment(integer(m.tab), clock(m.at_ms))
const momentHref = (m, range) => `#/sessions/${encodeURIComponent(m.session)}?${new URLSearchParams({ range, tab: String(m.tab), at: String(m.at_ms) })}`

test("the Orders card counts Agent and Human orders and lists each agent, most orders first, each opening its sessions", async () => {
  assert.deepEqual(orders.agents.map((a) => a.orders), orders.agents.map((a) => a.orders).sort((a, b) => b - a), "the sample's agents, most orders first")
  assert.equal(orders.unread, 0, "the sample has no session still being read")
  const tab = await open({ query: "?range=30d" })
  try {
    const orders_ = card(tab.page, W.title)
    await orders_.getByRole("table", { name: W.agents }).waitFor({ timeout: WAIT_MS })
    const stats = await orders_.locator('[data-slot="card"] [data-slot="card"]').evaluateAll((cards) =>
      cards.map((c) => c.innerText.replace(/\s+/g, " ").trim()))
    assert.deepEqual(stats, COUNTED.map((verdict) => {
      const t = orders.totals[verdict]
      const label = `${judging.verdicts[verdict].label} ${W.columns.orders.toLowerCase()}`
      return `${label} ${integer(t.orders)} ${W.ordered(integer(t.ordered), integer(t.sessions), `${percent(t.ordered, t.sessions)}%`)}`
    }))
    assert.deepEqual(await links(orders_.getByRole("table", { name: W.agents }), "href"),
      orders.agents.map((a) => `#/sessions?${new URLSearchParams({ filter: "agent", agent: a.label, range: "30d" })}`))
    const said = await text(orders_)
    assert.ok(said.includes(W.botsNote))
    assert.ok(!said.includes(W.unread("", false).trim()), "no note of sessions still being read")
  } finally { await tab.close() }
})

test("the Shop funnel has a row per page, and a page where sessions stopped opens that verdict's sessions on that path", async () => {
  const tab = await open()
  try {
    const funnel = card(tab.page, W.funnelTitle)
    const table = funnel.getByRole("table", { name: W.funnelTitle })
    await table.waitFor({ timeout: WAIT_MS })
    const rows = await table.getByRole("rowheader").allInnerTexts()
    assert.deepEqual(rows.map((r) => r.trim()), orders.funnel.map((step) => W.steps[step.step]))
    const stopped = orders.funnel.flatMap((step) => COUNTED.flatMap((verdict) =>
      step[verdict].stopped_at.slice(0, 3).map(({ path }) => ({ path, verdict }))))
    assert.ok(stopped.length > 0, "the sample has sessions that stopped")
    assert.deepEqual(await links(table, "href"), stopped.map(({ path, verdict }) => `#/sessions?${new URLSearchParams({ path, range: "7d", filter: verdict })}`))
    assert.deepEqual(await links(table, "aria-label"), stopped.map(({ path, verdict }) => W.watchPath(sessionsOf(verdict), path)))
    assert.ok((await text(funnel)).includes(W.denominator))
  } finally { await tab.close() }
})

test("Where agents get stuck lists each blocker with its latest moments, each opening the session's replay at that moment, in that tab", async () => {
  const tab = await open({ query: "?range=30d" })
  try {
    const stuck = card(tab.page, W.blockersTitle)
    const table = stuck.getByRole("table", { name: W.blockersTitle })
    await table.waitFor({ timeout: WAIT_MS })
    const said = await text(stuck)
    for (const blocker of orders.blockers) assert.ok(said.includes(W.kinds[blocker.kind]), blocker.kind)
    const moments = orders.blockers.flatMap((b) => b.moments.slice(0, 5))
    assert.ok(moments.some((m) => m.verdict === "human") && moments.some((m) => m.verdict === "agent"), "the sample has both")
    // in the dashboard's range, so that the replay's back link returns to the sessions of that range
    assert.deepEqual(await links(table, "href"), moments.map((m) => momentHref(m, "30d")))
    // each name holds the text the link shows (WCAG 2.5.3)
    assert.deepEqual(await links(table, "aria-label"), moments.map((m) => W.watchMoment(m.verdict === "agent" ? m.agent_label : W.human, when(m))))
    for (const m of moments) assert.ok(said.includes(when(m)), `moment ${m.session}`)
  } finally { await tab.close() }
})

test("Show all lists every moment of a blocker and keeps the keyboard on the first one it brought in", async () => {
  const first = orders.blockers[0]
  const many = Array.from({ length: 7 }, (_, i) => ({ ...first.moments[0], session: `s-${i}`, at_ms: 1000 * (i + 1) }))
  const tab = await open({ ordersAnswer: { ...orders, blockers: [{ ...first, moments: many }, ...orders.blockers.slice(1)] } })
  try {
    const list = card(tab.page, W.blockersTitle).getByRole("list", { name: W.kinds[first.kind] })
    await list.waitFor({ timeout: WAIT_MS })
    assert.equal(await list.getByRole("link").count(), 5)
    await card(tab.page, W.blockersTitle).getByRole("button", { name: W.showAll(integer(many.length)) }).focus()
    await tab.page.keyboard.press("Enter")
    await list.getByRole("link").nth(many.length - 1).waitFor({ timeout: WAIT_MS })
    assert.equal(await list.getByRole("link").count(), many.length)
    assert.equal(await tab.page.evaluate(() => document.activeElement?.getAttribute("href")), momentHref(many[5], "7d"))
  } finally { await tab.close() }
})

test("a session id and a path the address escapes keep their characters in the links", async () => {
  const [step, ...rest] = orders.funnel, [blocker, ...others] = orders.blockers
  const odd = { ...blocker.moments[0], session: "a/b c", tab: 2, at_ms: 5000 }
  const path = "/p?q=1&r#x"
  const tab = await open({ ordersAnswer: { ...orders,
    funnel: [{ ...step, agent: { ...step.agent, stopped: 1, stopped_at: [{ path, sessions: 1 }] }, human: { ...step.human, stopped: 0, stopped_at: [] } }, ...rest],
    blockers: [{ ...blocker, moments: [odd] }, ...others] } })
  try {
    const funnel = card(tab.page, W.funnelTitle).getByRole("table", { name: W.funnelTitle })
    await funnel.waitFor({ timeout: WAIT_MS })
    assert.equal((await links(funnel, "href"))[0], `#/sessions?${new URLSearchParams({ path, range: "7d", filter: "agent" })}`)
    assert.equal((await links(card(tab.page, W.blockersTitle).getByRole("table", { name: W.blockersTitle }), "href"))[0],
      "#/sessions/a%2Fb%20c?range=7d&tab=2&at=5000")
  } finally { await tab.close() }
})

test("before an order page is set, only the Orders card shows, and it links to Settings", async () => {
  const tab = await open({ ordersAnswer: NOT_SET_UP })
  try {
    const orders_ = card(tab.page, W.title)
    await orders_.getByText(W.setUp).waitFor({ timeout: WAIT_MS })
    assert.equal(await orders_.getByRole("link", { name: W.openSettings }).getAttribute("href"), "#/settings")
    assert.equal(await card(tab.page, W.funnelTitle).count(), 0)
    assert.equal(await card(tab.page, W.blockersTitle).count(), 0)
  } finally { await tab.close() }
})

test("while sessions are still being read, the Orders card says how many", async () => {
  const tab = await open({ ordersAnswer: { ...orders, unread: 12 } })
  try {
    await card(tab.page, W.title).getByText(W.unread(integer(12), false)).waitFor({ timeout: WAIT_MS })
  } finally { await tab.close() }
})

test("before any session is counted, each card says there are none, and the Orders card how many are still being read", async () => {
  const tab = await open({ ordersAnswer: { ...orders, unread: 1, totals: { agent: NONE, human: NONE }, agents: [],
    funnel: orders.funnel.map((step) => ({ ...step, agent: NOBODY, human: NOBODY })),
    blockers: orders.blockers.map((b) => ({ ...b, agent: 0, human: 0, moments: [] })) } })
  try {
    await card(tab.page, W.title).getByText(W.unread(integer(1), true)).waitFor({ timeout: WAIT_MS })
    for (const name of [W.title, W.funnelTitle, W.blockersTitle]) assert.ok((await text(card(tab.page, name))).includes(W.none), name)
  } finally { await tab.close() }
})

test("when sessions opened none of the shop's pages, the Shop funnel says so instead of a table", async () => {
  const tab = await open({ ordersAnswer: { ...orders, funnel: orders.funnel.map((step) => ({ ...step, agent: NOBODY, human: NOBODY })) } })
  try {
    const funnel = card(tab.page, W.funnelTitle)
    await funnel.getByText(W.noneReached).waitFor({ timeout: WAIT_MS })
    assert.equal(await funnel.getByRole("table").count(), 0)
  } finally { await tab.close() }
})

test("a report that fails says so inside the Orders card, and the rest of the dashboard shows", async () => {
  const tab = await open({ ordersAnswer: { error: "The report failed." }, status: 500 })
  try {
    const orders_ = card(tab.page, W.title)
    await orders_.getByRole("alert").waitFor({ timeout: WAIT_MS })
    assert.ok((await text(orders_)).includes(`Unable to load ${W.loading}`))
    await card(tab.page, WORDS.funnel.title).waitFor({ timeout: WAIT_MS })
    assert.equal(await card(tab.page, W.funnelTitle).count(), 0)
  } finally { await tab.close() }
})

test("the report is asked for the dashboard's date range, and again when the range changes", async () => {
  const tab = await open({ query: "?range=24h" })
  try {
    await card(tab.page, W.funnelTitle).waitFor({ timeout: WAIT_MS })
    const asked = () => tab.requests.map((r) => new URL(r)).filter((u) => u.pathname.endsWith("/api/orders")).map((u) => u.searchParams.get("range"))
    assert.deepEqual(asked(), ["24h"])
    await tab.page.getByRole("combobox", { name: "Date range" }).click()
    const called = tab.page.waitForRequest((request) => {
      const url = new URL(request.url())
      return url.pathname === "/api/orders" && url.searchParams.get("range") === "30d"
    })
    await tab.page.getByRole("option", { name: RANGES["30d"] }).click()
    await called
  } finally { await tab.close() }
})
