// The session page around the replay in Chromium, against the built app and the samples: an unnamed agent's header
// names it by what its evidence shows (Unnamed · Automated browser) with the one grey avatar, every reason layer is shown and one that is off says why, a replay
// deleted to make room says so while the verdict and timeline stay, a replay cut short says so and still plays, the
// server half has a row per page request, Pages visited names the entry and exit page, then each page in order (at
// 485 px without scrolling sideways), and the session's likely intent comes with its reasons beside the classification.
// Usage: node --test tests/
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { after, before, test } from "node:test"
import { WORDS } from "../src/lib/words.ts"
import { avatarLooks, openTab, sessionSample, startApp, unsureGrey } from "./app.mjs"

const judging = JSON.parse(readFileSync(new URL("../../agentcake/data/judging.en.json", import.meta.url), "utf8"))
/** What the API says of a likely intent (agentcake/data/intent.json): the note on a page type it guessed. */
const INTENT_WORDS = JSON.parse(readFileSync(new URL("../../agentcake/data/intent.json", import.meta.url), "utf8")).words
const MIXED = "7f3a-c1", FREED = "2b9e-c4", UNNAMED_AGENT = "19fc-90"
/** The server half's table: the first table outside Pages visited, which comes earlier on the page. */
const SERVER_HALF = "table:not([data-pages] *) >> nth=0"
const WAIT_MS = 15000
let app
before(async () => { app = await startApp() })
after(() => app?.close())

async function open(id, detail, width, style) {
  const tab = await openTab(app, { width, style })
  if (detail) await tab.page.route(`**/api/session/${id}`, (route) => route.fulfill({ json: detail }))
  await tab.page.goto(app.url(`#/sessions/${id}`))
  await tab.page.waitForSelector('[data-replay]:not([data-replay="loading"])', { timeout: WAIT_MS })
  return tab
}

test("an unnamed agent's header says what its evidence shows in its tag, with the one grey avatar, as a named agent's tag holds its avatar", async () => {
  const d = sessionSample(UNNAMED_AGENT)
  assert.ok(d.session.verdict === "agent" && !d.session.agent && d.session.agent_category === "automated", "the sample: no name, an automated browser")
  assert.equal(d.session.agent_label, [judging.names.unnamed.label, judging.names.kinds.automated.label].join(judging.names.separator))
  const tab = await open(UNNAMED_AGENT)
  try {
    const header = tab.page.locator("h1").locator("xpath=..")
    const tag = header.locator('[data-slot="badge"]').filter({ hasText: new RegExp(`^${d.session.agent_label}$`) })
    assert.equal(await tag.getAttribute("title"), null, "its sentence is in the tooltip, never the browser's own box")
    await tag.focus() // standing alone in the header, the tag takes focus, so its sentence opens from the keyboard too
    await tab.page.locator('[data-slot="tooltip-content"]').filter({ hasText: judging.names.kinds.automated.about }).waitFor({ timeout: WAIT_MS })
    const avatars = await avatarLooks(tag)
    assert.equal(avatars.length, 1)
    assert.equal(avatars[0].fill, await unsureGrey(tab.page), "the grey Bot and Unknown use")
  } finally { await tab.close() }
  const named = await open(MIXED)
  try {
    const avatars = await avatarLooks(named.page.locator("h1").locator("xpath=.."))
    assert.equal(avatars.length, 1, "the named agent's tag holds its avatar")
    assert.notEqual(avatars[0].fill, await unsureGrey(named.page), "a named agent is never grey")
  } finally { await named.close() }
})

test("all four layers are shown, and the layer that is off shows the reason cake gave", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED)
  try {
    assert.deepEqual(await tab.page.$$eval("[data-layer]", (els) => els.map((el) => el.dataset.layer)), ["name", "verify", "environment", "behavior"])
    const off = d.layers.find((layer) => layer.state === "off")
    const shown = tab.page.locator(`[data-layer="${off.layer}"]`)
    assert.equal(await shown.getAttribute("data-state"), "off")
    assert.match(await shown.innerText(), /Not used/)
    for (const reason of off.reasons) assert.ok((await shown.innerText()).includes(reason.text), reason.text)
  } finally { await tab.close() }
})

test("the verdict and each layer that judged say how sure cake is, bold on the highlighter; thin evidence is marked, with no percent", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED)
  try {
    const verdict = tab.page.locator("h1").locator("xpath=..").locator('[data-slot="badge"]').first()
    assert.equal((await verdict.innerText()).replace(/\s+/g, " "), `Agent · ${d.percent}%`)
    assert.equal(await verdict.locator("b.bg-highlight").innerText(), `${d.percent}%`)
    for (const layer of d.layers) {
      const badge = (await tab.page.locator(`[data-layer="${layer.layer}"] header`).innerText()).replace(/\s+/g, " ")
      if (layer.percent === null) assert.doesNotMatch(badge, /%/, layer.layer)
      else assert.ok(badge.endsWith(`· ${layer.percent}%`), `${layer.layer}: ${badge}`)
    }
  } finally { await tab.close() }
  const thin = await open(MIXED, { ...d, session: { ...d.session, verdict: "human", evidence: "thin", agent_turns: null, agent: null, certainty: null }, percent: null })
  try {
    const badges = thin.page.locator("h1").locator("xpath=..").locator('[data-slot="badge"]')
    assert.equal((await badges.first().innerText()).replace(/\s+/g, " ").trim(), "Human")
    assert.equal((await badges.nth(1).innerText()).trim(), "Limited evidence")
  } finally { await thin.close() }
})

/** The Likely intent card of a session page. */
const intentCard = (page) => page.locator('[data-slot="card"]').filter({ has: page.locator('[data-slot="card-title"]', { hasText: new RegExp(`^${WORDS.intent.name}$`) }) })

test("beside the classification the page gives the session's likely intent with its reasons, and no percent", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED)
  try {
    const card = intentCard(tab.page)
    await card.waitFor({ timeout: WAIT_MS })
    assert.equal(await card.count(), 1)
    assert.equal((await card.locator('[data-intent]').innerText()).trim(), d.intent.label)
    assert.deepEqual(await card.locator("li").allInnerTexts(), d.intent.reasons.map((r) => r.text))
    assert.doesNotMatch(await card.innerText(), /%/, "a likely intent has no percent")
    const titles = await tab.page.locator('[data-slot="card-title"]').allInnerTexts()
    assert.equal(titles.indexOf(WORDS.intent.name), titles.indexOf("Why this classification") - 1, "first in the classification's column")
  } finally { await tab.close() }
})

test("when a reason rests on a page type guessed from common addresses, the note that says so is small print under the reasons", async () => {
  const d = sessionSample(MIXED), note = INTENT_WORDS.guessed.shop
  const tab = await open(MIXED, { ...d, intent: { ...d.intent, reasons: [...d.intent.reasons, { text: note }], guessed: true } })
  try {
    const card = intentCard(tab.page)
    const small = card.locator("ul + p", { hasText: note })
    await small.waitFor({ timeout: WAIT_MS })
    assert.deepEqual(await card.locator("li").allInnerTexts(), d.intent.reasons.map((r) => r.text), "the note is no reason")
    const size = (locator) => locator.evaluate((el) => parseFloat(getComputedStyle(el).fontSize))
    assert.ok(await size(small) < await size(card.locator("li").first()), "the note is smaller than the reasons, after them")
  } finally { await tab.close() }
})

test("a session whose likely intent isn't worked out has no Likely intent card", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED, { ...d, intent: null, session: { ...d.session, intent: null } })
  try {
    await tab.page.getByText("Why this classification", { exact: true }).waitFor({ timeout: WAIT_MS })
    assert.equal(await intentCard(tab.page).count(), 0)
  } finally { await tab.close() }
})

test("a layer that is off with no reason given still says it didn't run", async () => {
  const d = sessionSample(MIXED)
  const layers = d.layers.map((layer) => (layer.state === "off" ? { ...layer, reasons: [] } : layer))
  const tab = await open(MIXED, { ...d, layers })
  try {
    const off = layers.find((layer) => layer.state === "off")
    assert.match(await tab.page.locator(`[data-layer="${off.layer}"]`).innerText(), /This layer wasn't used to classify this session\./)
  } finally { await tab.close() }
})

test("a replay deleted to make room says so, reads no chunk, and keeps the verdict, timeline and server half", async () => {
  const d = sessionSample(FREED), tab = await open(FREED)
  try {
    assert.equal(d.replay.missing, "freed")
    const stage = tab.page.locator("[data-replay]")
    assert.equal(await stage.getAttribute("data-replay"), "missing")
    assert.match(await stage.innerText(), /This replay was deleted to free up disk space\. You can still see the session's classification and timeline\./)
    assert.equal(tab.requests.filter((u) => u.includes("/replay?chunk=")).length, 0)
    assert.equal(await tab.page.locator("[data-segment]").count(), d.timeline.segments.length)
    assert.equal(await tab.page.locator("[data-layer]").count(), 4)
    assert.equal(await tab.page.locator("[role=slider]").count(), 0, "no position control without a replay")
    assert.equal(await tab.page.getByRole("button", { name: "Play" }).count(), 0)
    const rows = tab.page.locator(SERVER_HALF).locator("tbody tr")
    assert.equal(await rows.count(), d.server.pages.length)
  } finally { await tab.close() }
})

test("a replay this Python can't read says which Python reads it, reads no chunk, and keeps the verdict and timeline", async () => {
  const d = sessionSample(FREED), tab = await open(FREED, { ...d, replay: { ...d.replay, missing: "unreadable" } })
  try {
    const stage = tab.page.locator("[data-replay]")
    assert.equal(await stage.getAttribute("data-replay"), "missing")
    assert.match(await stage.innerText(), /An earlier version of AgentCake saved this replay in a format this Python installation can't read\. To watch it, run AgentCake with a Python 3\.14 or later that includes the compression\.zstd module\. You can still see the session's classification and timeline\./)
    assert.equal(tab.requests.filter((u) => u.includes("/replay?chunk=")).length, 0)
    assert.equal(await tab.page.locator("[data-segment]").count(), d.timeline.segments.length)
    assert.equal(await tab.page.getByRole("button", { name: "Play" }).count(), 0)
  } finally { await tab.close() }
})

test("a replay saved with lzma, on a Python built without it, says what reads it, reads no chunk, and keeps the timeline", async () => {
  const d = sessionSample(FREED), tab = await open(FREED, { ...d, replay: { ...d.replay, missing: "no_lzma" } })
  try {
    const stage = tab.page.locator("[data-replay]")
    assert.equal(await stage.getAttribute("data-replay"), "missing")
    assert.match(await stage.innerText(), /This replay was saved in a format this Python installation can't read, because it was built without the lzma module\. To watch it, run AgentCake with a Python that includes the lzma module\. You can still see the session's classification and timeline\./)
    assert.equal(tab.requests.filter((u) => u.includes("/replay?chunk=")).length, 0)
    assert.equal(await tab.page.locator("[data-segment]").count(), d.timeline.segments.length)
    assert.equal(await tab.page.getByRole("button", { name: "Play" }).count(), 0)
  } finally { await tab.close() }
})

test("a replay cut short while the disk was full says so and plays what is left", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED, { ...d, replay: { ...d.replay, missing: "dropped" } })
  try {
    await tab.page.waitForSelector('[data-replay="ready"]', { timeout: WAIT_MS })
    assert.ok(await tab.page.getByText("Part of this replay wasn't saved because the disk space limit was reached at the time.").isVisible())
  } finally { await tab.close() }
})

test("the server half has one row per page request: when, which page, its Sec-Fetch values", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED)
  try {
    const table = tab.page.locator(SERVER_HALF)
    assert.match(await table.locator("thead").innerText(), /Same network as cake\.js/)
    const rows = await table.locator("tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.querySelectorAll("td")].map((td) => td.innerText)))
    assert.deepEqual(rows.map((cells) => cells[1]), d.server.pages.map((p) => p.path))
    assert.deepEqual(rows.map((cells) => cells[2]), d.server.pages.map((p) => [p.fetch.site, p.fetch.mode, p.fetch.dest, p.fetch.user].map((v) => v ?? "—").join(" · ")))
  } finally { await tab.close() }
})

test("a session without server-half rows says why, in cake's words", async () => {
  const d = sessionSample(MIXED), note = "Your site's server sends no notes yet: Settings shows how to add them."
  const tab = await open(MIXED, { ...d, server: { pages: [], network: null, note } })
  try {
    assert.ok(await tab.page.getByText(note).isVisible())
  } finally { await tab.close() }
})

/** Each row of Pages visited as its cells' text, and who acted there (the badge's category). */
const pageRows = (page) => page.locator("[data-pages] [data-page-row]").evaluateAll((trs) => trs.map((tr) => ({
  cells: [...tr.querySelectorAll("td")].map((td) => td.innerText), who: tr.querySelector("[data-slot=badge]")?.dataset.category ?? null })))

test("Pages visited names the entry and exit page, then each page in order: when, how long, who acted, its actions", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED)
  try {
    const ends = await tab.page.locator("[data-pages] dl > div").evaluateAll((divs) => divs.map((div) => div.innerText.replace(/\s+/g, " ")))
    assert.deepEqual(ends, [`Entry page ${d.pages[0].path}`, `Exit page ${d.pages.at(-1).path}`])
    const rows = await pageRows(tab.page)
    assert.deepEqual(rows.map((row) => row.cells[0]), ["0:00", "0:21", "1:06", "1:10"])
    assert.deepEqual(rows.map((row) => row.cells[1]), d.pages.map((p) => p.path))
    assert.deepEqual(rows.map((row) => row.cells[2]), ["21s", "44s", "4s", "26s"])
    assert.deepEqual(rows.map((row) => row.who), d.pages.map((p) => p.who))
    assert.deepEqual(rows.map((row) => row.cells[4]), d.pages.map((p) => String(p.actions)))
  } finally { await tab.close() }
})

test("without a replay to move, the rows of Pages visited are no buttons, and a page without actions says 0 and names nobody", async () => {
  const d = sessionSample(FREED), tab = await open(FREED)
  try {
    assert.equal(await tab.page.locator("[data-pages] tbody").getByRole("button").count(), 0)
    const rows = await pageRows(tab.page)
    assert.equal(rows.length, d.pages.length)
    assert.equal(rows.at(-1).cells[4], "0")
    assert.equal(d.pages.at(-1).who, null)
    assert.deepEqual([rows.at(-1).who, rows.at(-1).cells[3]], [null, "—"])
  } finally { await tab.close() }
})

test("at 485 px Pages visited fits without scrolling sideways and leaves out the Actions column", async () => {
  const tab = await open(MIXED, undefined, 485)
  try {
    const table = tab.page.locator("[data-pages] [data-slot=table-container]")
    const { scroll, client } = await table.evaluate((el) => ({ scroll: el.scrollWidth, client: el.clientWidth }))
    assert.ok(scroll <= client, `the table is ${scroll} px wide in ${client} px`)
    assert.equal(await tab.page.locator("[data-pages] thead").getByText("Actions").isVisible(), false)
  } finally { await tab.close() }
})

test("the times in Pages visited and All actions that move the replay are at least 32 px tall, in both styles, wide and on a phone", async () => {
  for (const style of ["cake", "minimal"]) for (const width of [1280, 390]) {
    const tab = await open("7f3a-c1", null, width, style)
    try {
      const times = tab.page.locator("table").getByRole("button", { name: /^\d+:\d{2}$/ })
      await times.first().waitFor({ timeout: WAIT_MS })
      const heights = await times.evaluateAll((all) => all.map((b) => b.getBoundingClientRect().height))
      assert.ok(heights.length > 2 && heights.every((h) => h >= 32), `${style} ${width}: ${JSON.stringify(heights)}`)
    } finally { await tab.close() }
  }
})

test("on a phone the session page is one column as wide as the page: no card reaches past the window, in both styles", async () => {
  for (const id of ["7f3a-c1", "4c2d-71", "3c8e-50"]) for (const style of ["cake", "minimal"]) for (const width of [360, 390]) {
    const tab = await open(id, null, width, style)
    try {
      const cut = await tab.page.evaluate((w) => [...document.querySelectorAll('main [data-slot="card"]')]
        .map((card) => Math.round(card.getBoundingClientRect().right)).filter((right) => right > w), width)
      assert.deepEqual(cut, [], `${id} ${style} ${width}: cards end past the window`)
    } finally { await tab.close() }
  }
})
