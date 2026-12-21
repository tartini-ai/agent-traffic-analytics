// The replay page in Chromium, against the built app and the recorded samples: the player reads a chunk only
// when it needs it, "Jump to hand-off" lands the API's lead before a hand-off, the cursor carries the name of who acts,
// the timeline's segments sit where the segments say, a replay recorded without its page says so while it has none,
// a chunk that fails can be tried again, and nothing is asked of any other address. Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { openTab, sample, sessionSample, startApp } from "./app.mjs"

const MIXED = "7f3a-c1" // a human, Claude in Chrome from 0:38, the human again: two hand-offs
const AGENT = "6e0f-13" // 48 s of an agent, five chunks, starts at the beginning
const AUTOMATED = "19fc-90" // 13 s of an automated browser
const FREED = "2b9e-c4" // a human; the replay was deleted to make room, the timeline stays
const TABS = "4c2d-71" // two tabs, overlapping in the middle
const HALF_SECOND_MS = 500
const WAIT_MS = 15000
let app
before(async () => { app = await startApp() })
after(() => app?.close())

const range = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i)
const chunkAt = (chunks, ms) => chunks.reduce((found, chunk, n) => (chunk.start_ms <= ms ? n : found), 0)
const chunksAsked = (requests, id) => requests.map((u) => new URL(u)).filter((u) => u.pathname === `/api/session/${id}/replay`)
  .map((u) => Number(u.searchParams.get("chunk"))).sort((a, b) => a - b)
const position = (page) => page.getAttribute("[role=slider]", "aria-valuenow").then(Number)
const address = (page) => page.locator("[data-address]").innerText()

/** Picks an item of a Select by the Select's name and the item's text. */
async function pick(page, name, item) {
  await page.getByRole("combobox", { name }).click()
  await page.getByRole("option", { name: item, exact: true }).click()
}

/** The session page in a fresh tab, once its stage is past loading; `detail` replaces the sample's answer and
 *  `chunk(n, body, tabId)` changes each replay chunk's. */
async function open(id, { detail, width, chunk } = {}) {
  const tab = await openTab(app, { width })
  if (detail) await tab.page.route(`**/api/session/${id}`, (route) => route.fulfill({ json: detail }))
  if (chunk) {
    await tab.page.route(`**/api/session/${id}/replay*`, async (route) => {
      const url = new URL(route.request().url())
      const n = Number(url.searchParams.get("chunk")), tabId = url.searchParams.get("tab")
      await route.fulfill({ json: chunk(n, sample(`replay/${tabId ?? id}/${n}`), tabId) })
    })
  }
  await tab.page.goto(app.url(`#/sessions/${id}`))
  await tab.page.waitForSelector('[data-replay]:not([data-replay="loading"])', { timeout: WAIT_MS })
  return tab
}

/** Clicks the timeline at a session moment and waits until the replay is there (to the timeline's pixel). */
async function clickTimelineAt(page, ms, durationMs) {
  const bar = await page.$("[data-timeline-bar]")
  await bar.scrollIntoViewIfNeeded() // a note under the stage can push it out of the window
  const { x, y, width } = await bar.evaluate((el) => {
    const box = el.getBoundingClientRect()
    return { x: box.left + el.clientLeft, y: box.top + box.height / 2, width: el.clientWidth }
  })
  await page.mouse.click(x + (width * ms) / durationMs, y)
  const pixelMs = durationMs / width
  await page.waitForFunction(([target, slack]) => Math.abs(Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) - target) <= slack,
    [ms, pixelMs], { timeout: WAIT_MS })
}

/** Every value the timeline's position takes from now on, in order (window.positions). */
const notePositions = (page) => page.evaluate(() => {
  const slider = document.querySelector("[role=slider]")
  window.positions = []
  new MutationObserver(() => window.positions.push(Number(slider.getAttribute("aria-valuenow")))).observe(slider, { attributes: true, attributeFilter: ["aria-valuenow"] })
})
const firstPosition = (page) => page.waitForFunction(() => window.positions.length && window.positions[0], undefined, { timeout: WAIT_MS }).then((h) => h.jsonValue())

test("the player opens with the chunks its first moment needs and the next one, and shows the recorded page", async () => {
  const d = sessionSample(AGENT), tab = await open(AGENT)
  try {
    assert.equal(await tab.page.getAttribute("[data-replay]", "data-replay"), "ready")
    assert.deepEqual(chunksAsked(tab.requests, AGENT), range(0, chunkAt(d.replay.chunks, d.replay.start_ms) + 1))
    const shown = await tab.page.frameLocator(".cake-replay iframe").locator("body").innerText()
    assert.match(shown, /Classic T-shirt/, "the stage shows the recorded shop, not a blank frame")
  } finally { await tab.close() }
})

test("a jump reads every chunk up to the moment and one more, and none past that", async () => {
  const d = sessionSample(AGENT), chunks = d.replay.chunks, tab = await open(AGENT)
  try {
    const target = Math.round((chunks[2].start_ms + chunks[2].end_ms) / 2)
    await clickTimelineAt(tab.page, target, d.timeline.duration_ms)
    await tab.page.waitForFunction(() => document.querySelector("[data-replay]").dataset.replay === "ready")
    assert.deepEqual(chunksAsked(tab.requests, AGENT), range(0, chunkAt(chunks, target) + 1))
  } finally { await tab.close() }
})

test("playing reads the next chunk only once playback enters the chunk before it", async () => {
  const d = sessionSample(AGENT), chunks = d.replay.chunks, tab = await open(AGENT)
  try {
    // inside chunk 1: a click on its first millisecond can round into the pause before it, which belongs to chunk 0
    await clickTimelineAt(tab.page, Math.round((chunks[1].start_ms + chunks[1].end_ms) / 2), d.timeline.duration_ms)
    assert.deepEqual(chunksAsked(tab.requests, AGENT), [0, 1, 2])
    await tab.page.locator('[aria-label="Playback speed"]').getByText("4×").click()
    const third = tab.page.waitForRequest((r) => r.url().endsWith(`/replay?chunk=3`), { timeout: WAIT_MS })
    await tab.page.getByRole("button", { name: "Play" }).click()
    await third
    const at = await position(tab.page)
    assert.ok(at >= chunks[2].start_ms, `chunk 3 was asked for at ${at} ms, before playback reached chunk 2 (${chunks[2].start_ms} ms)`)
    assert.ok(!chunksAsked(tab.requests, AGENT).includes(4), "chunk 4 was asked for too early")
  } finally { await tab.close() }
})

test("Jump to hand-off starts the player the API's lead before the next hand-off, then goes round to the first", async () => {
  const d = sessionSample(MIXED), lead = d.replay.handoff_lead_ms, [first, second] = d.timeline.handoffs
  assert.ok(d.replay.start_ms > first.at_ms && d.replay.start_ms < second.at_ms - lead, "the sample opens between the two hand-offs")
  const tab = await open(MIXED)
  try {
    await notePositions(tab.page)
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    assert.equal(await firstPosition(tab.page), second.at_ms - lead)
    await tab.page.getByRole("button", { name: "Pause" }).click() // a playing replay moves the position by itself
    await notePositions(tab.page)
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    assert.equal(await firstPosition(tab.page), first.at_ms - lead)
  } finally { await tab.close() }
})

test("a row of Pages visited starts the player where its page opened, by pointer or by keyboard", async () => {
  const d = sessionSample(MIXED), [, product, cart] = d.pages
  const tab = await open(MIXED)
  try {
    await notePositions(tab.page)
    await tab.page.locator("[data-pages] [data-page-row]").nth(2).click()
    assert.equal(await firstPosition(tab.page), cart.at_ms)
    await tab.page.getByRole("button", { name: "Pause" }).click() // it plays from there, as Jump to hand-off does
    await notePositions(tab.page)
    await tab.page.locator("[data-pages] [data-page-row]").nth(1).getByRole("button").press("Enter")
    assert.equal(await firstPosition(tab.page), product.at_ms)
  } finally { await tab.close() }
})

test("the lead before a hand-off is the API's setting, not a number of the page's own", async () => {
  const d = sessionSample(MIXED), lead = 5000, second = d.timeline.handoffs[1]
  const tab = await open(MIXED, { detail: { ...d, replay: { ...d.replay, handoff_lead_ms: lead } } })
  try {
    await notePositions(tab.page)
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    assert.equal(await firstPosition(tab.page), second.at_ms - lead)
  } finally { await tab.close() }
})

test("the cursor carries the name of who acts, and the name changes as playback crosses the hand-off", async () => {
  const d = sessionSample(MIXED), first = d.timeline.handoffs[0]
  const tab = await open(MIXED, { detail: { ...d, replay: { ...d.replay, start_ms: 0 } } })
  try {
    await tab.page.getByRole("button", { name: "Jump to hand-off" }).click()
    const human = await tab.page.waitForSelector('.replayer-mouse[data-label="A human"]', { timeout: WAIT_MS })
    assert.equal(await human.getAttribute("data-who"), "human")
    await tab.page.waitForSelector(`.replayer-mouse[data-label="${d.session.agent}"][data-who="agent"]`, { timeout: WAIT_MS })
    assert.ok(await position(tab.page) >= first.at_ms, "the agent's name appeared before the hand-off")
  } finally { await tab.close() }
})

test("the cursor's label is drawn in the colours of who acts, from the theme's tokens", async () => {
  const d = sessionSample(MIXED), tab = await open(MIXED, { detail: { ...d, replay: { ...d.replay, start_ms: 0 } } })
  /** The label's colours when `who` acts, and the colours of that side's soft and text tokens. */
  const drawn = async (who) => {
    await tab.page.waitForSelector(`.replayer-mouse[data-who="${who}"]`, { timeout: WAIT_MS })
    return tab.page.evaluate((side) => {
      const token = (name) => {
        const probe = document.body.appendChild(document.createElement("i"))
        probe.style.color = `var(${name})`
        const colour = getComputedStyle(probe).color
        probe.remove()
        return colour
      }
      const label = getComputedStyle(document.querySelector(".replayer-mouse"), "::before")
      return { drawn: [label.backgroundColor, label.color], tokens: [token(`--${side}-soft`), token(`--${side}-foreground`)] }
    }, who)
  }
  try {
    const human = await drawn("human")
    assert.deepEqual(human.drawn, human.tokens)
    const stretch = d.timeline.segments.find((s) => s.who === "agent")
    await clickTimelineAt(tab.page, Math.round((stretch.start_ms + stretch.end_ms) / 2), d.timeline.duration_ms)
    const agent = await drawn("agent")
    assert.deepEqual(agent.drawn, agent.tokens)
    assert.notDeepEqual(agent.drawn, human.drawn)
  } finally { await tab.close() }
})

for (const [id, width] of [[MIXED, 1280], [MIXED, 485], [AGENT, 1280], [AUTOMATED, 485], [FREED, 1280]]) {
  test(`${id} at ${width} px: the timeline's segments and hand-offs sit within half a second of the API's times`, async () => {
    const d = sessionSample(id), tab = await open(id, { width })
    try {
      const drawn = await tab.page.evaluate(() => {
        const bar = document.querySelector("[data-timeline-bar]"), box = bar.getBoundingClientRect()
        const share = (x) => (x - box.left - bar.clientLeft) / bar.clientWidth
        return {
          segments: [...bar.querySelectorAll("[data-segment]")].map((s) => { const r = s.getBoundingClientRect(); return [share(r.left), share(r.right)] }),
          handoffs: [...document.querySelectorAll("[data-handoff]")].map((h) => share(h.getBoundingClientRect().left)),
        }
      })
      const duration = d.timeline.duration_ms
      assert.equal(drawn.segments.length, d.timeline.segments.length)
      d.timeline.segments.forEach((s, i) => {
        for (const [edge, ms] of [[drawn.segments[i][0], s.start_ms], [drawn.segments[i][1], s.end_ms]]) {
          assert.ok(Math.abs(edge * duration - ms) < HALF_SECOND_MS, `segment ${i} edge drawn at ${Math.round(edge * duration)} ms, the API says ${ms}`)
        }
      })
      d.timeline.handoffs.forEach((h, i) => assert.ok(Math.abs(drawn.handoffs[i] * duration - h.at_ms) < HALF_SECOND_MS, `hand-off ${i}`))
    } finally { await tab.close() }
  })
}

const FULL_SNAPSHOT = 2 // rrweb EventType.FullSnapshot: a whole page
const withoutPages = (body) => ({ ...body, events: body.events.filter((e) => e.type !== FULL_SNAPSHOT) })
const NO_PAGE_NOTE = '[data-replay-note="no-page"]'
const stageElements = (page) => page.evaluate(() => document.querySelector(".cake-replay iframe")?.contentDocument?.body?.querySelectorAll("*").length ?? 0)

test("a replay recorded without its page plays the pointer and says so under the stage, wherever it is", async () => {
  const d = sessionSample(AGENT), tab = await open(AGENT, { chunk: (n, body) => withoutPages(body) })
  try {
    assert.equal(await tab.page.getAttribute("[data-replay]", "data-replay"), "ready")
    await tab.page.waitForSelector(NO_PAGE_NOTE, { timeout: WAIT_MS })
    assert.equal(await stageElements(tab.page), 0, "the stage has no page to show")
    await clickTimelineAt(tab.page, d.replay.chunks.at(-1).start_ms + HALF_SECOND_MS, d.timeline.duration_ms) // the last chunk
    assert.equal(await tab.page.locator(NO_PAGE_NOTE).count(), 1)
  } finally { await tab.close() }
})

test("a replay with its page from the start never shows the note", async () => {
  const d = sessionSample(AGENT), tab = await open(AGENT)
  try {
    assert.ok(await stageElements(tab.page) > 0)
    assert.equal(await tab.page.locator(NO_PAGE_NOTE).count(), 0)
    await clickTimelineAt(tab.page, d.timeline.duration_ms / 2, d.timeline.duration_ms)
    assert.equal(await tab.page.locator(NO_PAGE_NOTE).count(), 0)
  } finally { await tab.close() }
})

test("the note goes once the playhead reaches the first page that was recorded, and the page shows", async () => {
  // the first two chunks lose their pages, so the first page left is chunk 3's
  const d = sessionSample(AGENT), page3 = sample(`replay/${AGENT}/3`).events.find((e) => e.type === FULL_SNAPSHOT)
  const tab = await open(AGENT, { chunk: (n, body) => (n < 2 ? withoutPages(body) : body) })
  try {
    await tab.page.waitForSelector(NO_PAGE_NOTE, { timeout: WAIT_MS })
    await clickTimelineAt(tab.page, page3.timestamp - d.replay.epoch_ms + HALF_SECOND_MS, d.timeline.duration_ms)
    await tab.page.waitForSelector(NO_PAGE_NOTE, { state: "detached", timeout: WAIT_MS })
    assert.ok(await stageElements(tab.page) > 0, "the stage shows the page")
  } finally { await tab.close() }
})

test("a chunk that doesn't come shows what happened and Try again, which then plays", async () => {
  const tab = await openTab(app)
  try {
    await tab.page.route(`**/api/session/${AGENT}/replay?chunk=0`, (route) => route.fulfill({ status: 503, json: { error: "AgentCake is busy." } }))
    await tab.page.goto(app.url(`#/sessions/${AGENT}`))
    await tab.page.waitForSelector('[data-replay="failed"]', { timeout: WAIT_MS })
    assert.match(await tab.page.locator('[data-replay="failed"]').innerText(), /Couldn't load the replay\. AgentCake is busy\./)
    await tab.page.unroute(`**/api/session/${AGENT}/replay?chunk=0`)
    await tab.page.getByRole("button", { name: "Try again" }).click()
    await tab.page.waitForSelector('[data-replay="ready"]', { timeout: WAIT_MS })
  } finally { await tab.close() }
})

/** What a script put into a page, as cake.js kept it before 0.6.9: an SVG file with its styles in a CDATA section, which
 *  rrweb tells of as a node of type 4 without its text and its player can't make in a page, and then a paragraph. */
const ADDED = [
  { in: "body", node: { type: 2, tagName: "svg", isSVG: true, id: 900001, attributes: { width: "200", height: "40" }, childNodes: [] } },
  { in: 900001, node: { type: 2, tagName: "style", isSVG: true, id: 900002, attributes: { _cssText: ".in-file { fill: rgb(1, 2, 3); }" }, childNodes: [] } },
  { in: 900002, node: { type: 4, textContent: "", id: 900003 } },
  { in: 900001, node: { type: 2, tagName: "rect", isSVG: true, id: 900004, attributes: { class: "in-file", width: "200", height: "40" }, childNodes: [] } },
  { in: "body", node: { type: 2, tagName: "p", id: 900005, attributes: { class: "after-file" }, childNodes: [] } },
  { in: 900005, node: { type: 3, textContent: "Put there after the file", id: 900006 } },
]
const isSnapshot = (event) => event.type === 2
const bodyOf = (snapshot) => snapshot.data.node.childNodes.find((n) => n.tagName === "html").childNodes.find((n) => n.tagName === "body")

for (const [when, put] of [
  // a full snapshot has a page's nodes inside one another
  ["from its start", (events, added) => {
    const body = bodyOf(events.find(isSnapshot)), all = new Map([["body", body], ...added.map(({ node }) => [node.id, node])])
    for (const { in: parent, node } of added) all.get(parent).childNodes.push(node)
  }],
  // what comes later is told one node at a time
  ["later", (events, added) => {
    const at = events.findIndex(isSnapshot) + 1, snapshot = events[at - 1]
    const adds = added.map(({ in: parent, node }) => ({ parentId: parent === "body" ? bodyOf(snapshot).id : parent, nextId: null, node }))
    events.splice(at, 0, { type: 3, timestamp: snapshot.timestamp + 1, data: { source: 0, texts: [], attributes: [], removes: [], adds } })
  }],
]) {
  test(`a replay recorded before 0.6.9 plays with an SVG file in the page ${when}, its CDATA sections as text`, async () => {
    const d = sessionSample(AGENT)
    const tab = await open(AGENT, { chunk: (n, body) => { if (n === 0) put(body.events, structuredClone(ADDED)); return body } })
    try {
      const inPage = tab.page.frameLocator(".cake-replay iframe")
      const shown = async (moment) => {
        assert.equal(await tab.page.getAttribute("[data-replay]", "data-replay"), "ready", moment)
        await inPage.locator("p.after-file").waitFor({ state: "attached", timeout: WAIT_MS })
        assert.equal(await inPage.locator("p.after-file").innerText(), "Put there after the file", moment)
        assert.equal(await inPage.locator("rect.in-file").evaluate((el) => getComputedStyle(el).fill), "rgb(1, 2, 3)", moment)
        assert.match(await inPage.locator("body").innerText(), /Demo shop/, moment)
      }
      await clickTimelineAt(tab.page, d.replay.chunks[0].end_ms + 1000, d.timeline.duration_ms)
      await shown("jumped there")
      await clickTimelineAt(tab.page, d.replay.chunks[3].end_ms, d.timeline.duration_ms) // a later page of the same session
      await clickTimelineAt(tab.page, d.replay.chunks[0].end_ms + 1000, d.timeline.duration_ms)
      await shown("back from a later page")
    } finally { await tab.close() }
  })
}

test("playing a replay asks nothing of any address but the page's own", async () => {
  const tab = await open(MIXED)
  try {
    await tab.page.getByRole("button", { name: "Play" }).click()
    await tab.page.waitForFunction(() => Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) > 53000, undefined, { timeout: WAIT_MS })
    const elsewhere = tab.requests.filter((u) => !u.startsWith(app.origin) && !u.startsWith("about:") && !u.startsWith("data:"))
    assert.deepEqual(elsewhere, [])
  } finally { await tab.close() }
})

const RRWEB_META = 4 // rrweb EventType.Meta: page address on full loads
/** Keeps only chunk 0's landing Meta (pointing at `href`) and strips all later Meta events, modelling an SPA. */
const onlyLandingMeta = (n, body, href) => ({
  ...body,
  events: n === 0
    ? body.events.map((e) => (e.type === RRWEB_META ? { ...e, data: { ...e.data, href } } : e))
    : body.events.filter((e) => e.type !== RRWEB_META),
})

test("SPA navigations update the address bar on Pages visited jumps, backward seeks and playback without extra rrweb Meta events", async () => {
  const d = sessionSample(AGENT), { origin, host } = new URL(d.replay.start_url)
  const pages = [
    { path: "/", at_ms: 134, duration_ms: 4866, actions: 1, who: "agent" },
    { path: "/pricing", at_ms: 5000, duration_ms: 10000, actions: 2, who: "agent" },
    { path: "/checkout?plan=pro", at_ms: 15000, duration_ms: 15000, actions: 2, who: "agent" },
    { path: "/", at_ms: 30000, duration_ms: 18000, actions: 2, who: "agent" },
  ]
  const detail = { ...d, pages, replay: { ...d.replay, start_url: `${origin}/` } }
  const tab = await open(AGENT, { detail, chunk: (n, body) => onlyLandingMeta(n, body, `${origin}/`) })
  const jumpAndPause = async (rowIndex) => {
    await tab.page.locator("[data-pages] [data-page-row]").nth(rowIndex).click()
    await tab.page.getByRole("button", { name: "Pause" }).click()
  }
  try {
    assert.equal(await address(tab.page), `${host}/`)
    await jumpAndPause(1)
    assert.equal(await address(tab.page), `${host}/pricing`)
    await jumpAndPause(2)
    assert.equal(await address(tab.page), `${host}/checkout?plan=pro`)
    await jumpAndPause(3)
    assert.equal(await address(tab.page), `${host}/`)
    // backward seek lands back on /checkout?plan=pro
    await clickTimelineAt(tab.page, 18000, d.timeline.duration_ms)
    assert.equal(await address(tab.page), `${host}/checkout?plan=pro`)
    // live playback crossing an SPA route boundary (4.5s -> 5s+) updates the address bar
    await clickTimelineAt(tab.page, 4500, d.timeline.duration_ms)
    assert.equal(await address(tab.page), `${host}/`)
    await tab.page.getByRole("button", { name: "Play" }).click()
    await tab.page.waitForFunction(
      (want) => Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) >= 5000 &&
        document.querySelector("[data-address]")?.textContent === want,
      `${host}/pricing`,
      { timeout: WAIT_MS },
    )
    await tab.page.getByRole("button", { name: "Pause" }).click()
  } finally { await tab.close() }
})

/** From now on, notes when the address, the playhead or the play button last changed, and how long the button stayed on
 *  Pause (an attribute record keeps the old value, so a Pause that came and went within one task is still seen). */
const watchReplay = (page) => page.evaluate(() => {
  const seen = (window.__replay = { changed: performance.now(), paused: null, playedMs: null })
  const observer = new MutationObserver((records) => {
    const now = performance.now()
    seen.changed = now
    for (const r of records) {
      if (r.oldValue === "Play" && seen.paused === null) seen.paused = now
      if (r.oldValue === "Pause" && seen.paused !== null && seen.playedMs === null) seen.playedMs = now - seen.paused
    }
  })
  observer.observe(document.querySelector("[data-address]"), { characterData: true, childList: true, subtree: true })
  observer.observe(document.querySelector("[role=slider]"), { attributes: true, attributeFilter: ["aria-valuenow"] })
  const button = document.querySelector('button[aria-label="Play"], button[aria-label="Pause"]')
  observer.observe(button, { attributes: true, attributeFilter: ["aria-label"], attributeOldValue: true })
})
/** Once the replay is not playing and the address, the playhead and the play button have stayed as they are for a
 *  second (a jump or playback has done all it does; a page starved of frames under load can't pass for it), or after
 *  WAIT_MS, whatever it shows then: what they show, and for how long it played on the way (null: it never played). */
async function settled(page) {
  await page.waitForFunction(() => performance.now() - window.__replay.changed > 1000 &&
    document.querySelector('button[aria-label="Play"]') !== null, null, { timeout: WAIT_MS, polling: 100 }).catch(() => {})
  const label = await page.locator('button[aria-label="Play"], button[aria-label="Pause"]').getAttribute("aria-label")
  return { address: await address(page), at: await position(page), label, playedMs: await page.evaluate(() => window.__replay.playedMs) }
}
/** A paused jump to `ms` (a click on the timeline), until the page settled. */
async function seekPaused(tab, d, ms) {
  await watchReplay(tab.page)
  await clickTimelineAt(tab.page, ms, d.timeline.duration_ms)
  await settled(tab.page)
}
/** Reads every chunk of the replay before a case runs: a paused jump to `ms` in its last chunk, until each chunk the
 *  opening did not read (it reads the one it starts in and the next) came whole and the page settled. Later jumps then
 *  wait for none, so a settled page is the jump's own end. */
async function preload(tab, d, id, ms) {
  const chunkOf = (r) => new URL(r.url()).pathname === `/api/session/${id}/replay` ? new URL(r.url()).searchParams.get("chunk") : null
  const read = range(chunkAt(d.replay.chunks, d.replay.start_ms) + 2, d.replay.chunks.length - 1)
  const came = read.map((n) => tab.page.waitForResponse((r) => chunkOf(r) === String(n), { timeout: WAIT_MS }).then((r) => r.finished()))
  await seekPaused(tab, d, ms)
  await Promise.all(came)
  await watchReplay(tab.page) // a quiet second from here, so that the jump has read what came
  await settled(tab.page)
}

/** The ends of a replay, built from the AGENT sample's own last event (#26's end-to-end test, tests/browser/
 *  test_spa_replay.py, failed about one run in three: a history.back() just before the visitor left was timed 1 ms
 *  after the rrweb event that showed it, and the end of the replay went back to the page before it). */
const END = (() => {
  const d = sessionSample(AGENT), { origin, host } = new URL(d.replay.start_url)
  const lastChunk = d.replay.chunks.length - 1
  const lastEventMs = sample(`replay/${AGENT}/${lastChunk}`).events.at(-1).timestamp - d.replay.epoch_ms
  return { d, origin, host, lastChunk, lastEventMs, near: lastEventMs - 1500 } // near: a row there plays 1.5 s to the end
})()
const endPage = (path, at_ms) => ({ path, at_ms, duration_ms: 1000, actions: 0, who: "agent" })
/** The AGENT session as a single-page app with these pages, its chunks read before the case runs. */
async function openEnd(pages, { missing = null, chunk = (n, body) => body, durationMs } = {}) {
  const { d, origin, near } = END
  const detail = { ...d, pages, replay: { ...d.replay, start_url: `${origin}/`, missing },
    timeline: { ...d.timeline, duration_ms: durationMs ?? d.timeline.duration_ms } }
  const tab = await open(AGENT, { detail, chunk: (n, body) => chunk(n, onlyLandingMeta(n, body, `${origin}/`)) })
  await preload(tab, detail, AGENT, near)
  return tab
}
/** A click on page row n (and, in the page itself, on row `then` the moment rrweb plays from the first jump, which drops
 *  its paused class: the second jump then moves rrweb within the 50 ms before the finish that the first one set off):
 *  what the page settles on, and whether it played. */
async function jumpTo(tab, n, { then } = {}) {
  await watchReplay(tab.page)
  if (then === undefined) await tab.page.locator("[data-pages] [data-page-row]").nth(n).click()
  else await tab.page.evaluate(([first, second]) => new Promise((done, fail) => {
    const rows = document.querySelectorAll("[data-pages] [data-page-row]")
    const html = document.querySelector(".cake-replay iframe").contentDocument.documentElement
    if (!html.classList.contains("rrweb-paused")) return fail(new Error("rrweb was not paused before the first jump"))
    const observer = new MutationObserver(() => {
      if (html.classList.contains("rrweb-paused")) return
      observer.disconnect()
      rows[second].click()
      done()
    })
    observer.observe(html, { attributes: true, attributeFilter: ["class"] })
    rows[first].click()
    setTimeout(() => { observer.disconnect(); fail(new Error("rrweb did not play from the first jump")) }, 5000)
  }), [n, then])
  const { playedMs, ...shown } = await settled(tab.page)
  return { shown, played: playedMs === null ? "no" : playedMs > 1000 ? "on to the end" : `${Math.round(playedMs)} ms` }
}
const endShown = (path, at) => ({ address: `${END.host}${path}`, at, label: "Play" })

test("the replay's end shows the last page when its path record comes 1 ms after the replay's last event", async () => {
  const { d, lastEventMs, near } = END
  assert.ok(lastEventMs + 3000 < d.timeline.duration_ms, "the sample's session goes on after its replay's last event")
  const tab = await openEnd([endPage("/", 134), endPage("/pricing", near), endPage("/checkout", lastEventMs + 1)])
  try {
    // a jump to it: nothing is left to play, so the replay ends there, on that page; and again the same way
    assert.deepEqual(await jumpTo(tab, 2), { shown: endShown("/checkout", lastEventMs + 1), played: "no" })
    assert.deepEqual(await jumpTo(tab, 2), { shown: endShown("/checkout", lastEventMs + 1), played: "no" })
    // playback that reaches the end shows the last page too
    assert.deepEqual(await jumpTo(tab, 1), { shown: endShown("/checkout", lastEventMs + 1), played: "on to the end" })
  } finally { await tab.close() }
})

test("a finish rrweb set off at a jump past the replay's end doesn't stop playback started right after it", async () => {
  const { d, lastEventMs, near } = END
  const tab = await openEnd([endPage("/", 134), endPage("/pricing", near), endPage("/checkout", lastEventMs + 1)])
  try {
    await seekPaused(tab, d, near) // before the last event, so that the jump past it casts that event (and sets off a finish)
    assert.deepEqual(await jumpTo(tab, 2, { then: 1 }), { shown: endShown("/checkout", lastEventMs + 1), played: "on to the end" })
  } finally { await tab.close() }
})

test("a jump past the replay's end to a page that is not the last ends on the page jumped to", async () => {
  const { lastEventMs, near } = END
  const tab = await openEnd([endPage("/", 134), endPage("/pricing", near), endPage("/checkout", lastEventMs + 1),
    endPage("/thanks", lastEventMs + 1001)])
  try {
    assert.deepEqual(await jumpTo(tab, 2), { shown: endShown("/checkout", lastEventMs + 1), played: "no" })
  } finally { await tab.close() }
})

test("a jump exactly to the replay's last event shows that event, and stays there when a page starts just after it", async () => {
  const { d, lastChunk, near } = END
  const markMs = END.lastEventMs + 100 // a last change that marks the page the visitor was on
  const mark = { type: 3, timestamp: d.replay.epoch_ms + markMs,
    data: { source: 0, texts: [], attributes: [{ id: 58, attributes: { "data-cake-end": "1" } }], removes: [], adds: [] } }
  const tab = await openEnd([endPage("/", 134), endPage("/pricing", near), endPage("/done", markMs), endPage("/thanks", markMs + 1)],
    { chunk: (n, body) => (n === lastChunk ? { ...body, events: [...body.events, mark] } : body) })
  try {
    assert.deepEqual(await jumpTo(tab, 2), { shown: endShown("/done", markMs), played: "no" })
    assert.equal(await tab.page.evaluate(() => Boolean(document.querySelector(".cake-replay iframe")?.contentDocument
      ?.querySelector("[data-cake-end]"))), true, "the frame shows the last event")
  } finally { await tab.close() }
})

test("a replay cut short ends playback at its last event, and a jump past it lands where it was asked", async () => {
  const { lastEventMs, near } = END
  const tab = await openEnd([endPage("/", 134), endPage("/pricing", near), endPage("/checkout", lastEventMs + 3000)],
    { missing: "dropped" }) // events not stored while the disk budget was full
  try {
    // playback stops on the page shown at the last event, not on a later page that was not recorded
    assert.deepEqual(await jumpTo(tab, 1), { shown: endShown("/pricing", lastEventMs), played: "on to the end" })
    // a jump to that later page lands on it, as every jump does (Follow goes on from there), over the last frame
    assert.deepEqual(await jumpTo(tab, 2), { shown: endShown("/checkout", lastEventMs + 3000), played: "no" })
  } finally { await tab.close() }
})

test("a session of one page plays to its replay's last event", async () => {
  const { lastEventMs } = END
  const tab = await openEnd([endPage("/", 134)])
  try {
    await watchReplay(tab.page)
    await tab.page.getByRole("button", { name: "Play" }).click()
    const { playedMs, ...shown } = await settled(tab.page)
    assert.deepEqual(shown, endShown("/", lastEventMs))
    assert.ok(playedMs > 1000, `it played on to the end (${playedMs} ms)`)
  } finally { await tab.close() }
})

test("the replay's end shows the last page also when the session's length ends before its last event", async () => {
  // a session that grew after its page was read: its detail gives a length that the replay's last event then passes
  // (by 300 ms: the playhead stops at the length while rrweb plays on, for less than the settling second)
  const { lastEventMs, near } = END
  const tab = await openEnd([endPage("/", 134), endPage("/pricing", near), endPage("/checkout", lastEventMs)],
    { durationMs: lastEventMs - 300 })
  try {
    const { shown, played } = await jumpTo(tab, 1)
    assert.deepEqual({ address: shown.address, label: shown.label, played }, { address: `${END.host}/checkout`, label: "Play", played: "on to the end" })
  } finally { await tab.close() }
})

test("a replay's end comes each time it is played to it, also when its last moment holds several events", async () => {
  // 19fc-90's last moment holds five events, and rrweb sets off a finish for the last one only
  const d = sessionSample(AUTOMATED), lastChunk = d.replay.chunks.length - 1
  const events = sample(`replay/${AUTOMATED}/${lastChunk}`).events
  const lastEventMs = events.at(-1).timestamp - d.replay.epoch_ms
  assert.ok(events.filter((e) => e.timestamp === events.at(-1).timestamp).length > 1, "the sample's last moment has several events")
  const tab = await open(AUTOMATED)
  try {
    await preload(tab, d, AUTOMATED, lastEventMs - 1500)
    for (const run of [1, 2, 3, 4, 5]) {
      await seekPaused(tab, d, lastEventMs - 1500)
      await watchReplay(tab.page)
      await tab.page.getByRole("button", { name: "Play" }).click()
      const { playedMs, label } = await settled(tab.page)
      assert.equal(label, "Play", `run ${run} ended`)
      assert.ok(playedMs > 1000 && playedMs < 2600, `run ${run} played ${Math.round(playedMs)} ms, where 1.5 s is left`)
    }
  } finally { await tab.close() }
})

test("multi-tab SPA routes stay isolated per tab in the address bar across Follow and the tab picker", async () => {
  const d = sessionSample(TABS), { origin, host } = new URL(d.replay.start_url)
  const pages = [
    { path: "/tab1-home", at_ms: 140, duration_ms: 9860, actions: 2, who: "human", tab: 1 },
    { path: "/tab1-pricing", at_ms: 10000, duration_ms: 86400, actions: 5, who: "agent", tab: 1 },
    { path: "/tab2-home", at_ms: 20134, duration_ms: 9866, actions: 1, who: "agent", tab: 2 },
    { path: "/tab2-checkout", at_ms: 30000, duration_ms: 38000, actions: 3, who: "agent", tab: 2 },
  ]
  const tabs = [
    { ...d.tabs[0], replay: { ...d.tabs[0].replay, start_ms: 5000, start_url: `${origin}/tab1-home` } },
    { ...d.tabs[1], replay: { ...d.tabs[1].replay, start_url: `${origin}/tab2-home` } },
  ]
  const detail = { ...d, pages, tabs, replay: { ...d.replay, start_ms: 5000, start_url: `${origin}/tab1-home` } }
  const tab = await open(TABS, {
    detail,
    chunk: (n, body, tabId) => onlyLandingMeta(n, body, tabId === d.tabs[1].id ? `${origin}/tab2-home` : `${origin}/tab1-home`),
  })
  const waitTab = async (name) => {
    await tab.page.waitForFunction((want) => document.querySelector("[data-stage-tab]")?.textContent === want, name, { timeout: WAIT_MS })
    await tab.page.waitForSelector('[data-replay="ready"]', { timeout: WAIT_MS })
  }
  try {
    assert.equal(await tab.page.locator("[data-stage-tab]").innerText(), "Tab 1")
    assert.equal(await address(tab.page), `${host}/tab1-home`)
    await clickTimelineAt(tab.page, 15000, d.timeline.duration_ms)
    assert.equal(await address(tab.page), `${host}/tab1-pricing`)
    // following the visitor into Tab 2's stretch shows Tab 2's SPA route
    await clickTimelineAt(tab.page, 40000, d.timeline.duration_ms)
    await waitTab("Tab 2")
    assert.equal(await address(tab.page), `${host}/tab2-checkout`)
    // switching to Tab 1 at the same overlapping moment (40s) keeps Tab 1's route and never leaks Tab 2's
    await pick(tab.page, "Tab shown in the replay", "Tab 1")
    await waitTab("Tab 1")
    assert.equal(await address(tab.page), `${host}/tab1-pricing`)
    // switching to Tab 2 via the tab picker updates back to Tab 2's SPA route
    await pick(tab.page, "Tab shown in the replay", "Tab 2")
    await waitTab("Tab 2")
    assert.equal(await address(tab.page), `${host}/tab2-checkout`)
    // returning to Follow after Tab 2 ends shows Tab 1's route, never Tab 2's
    await pick(tab.page, "Tab shown in the replay", "Follow the visitor")
    await clickTimelineAt(tab.page, 75000, d.timeline.duration_ms)
    await waitTab("Tab 1")
    assert.equal(await address(tab.page), `${host}/tab1-pricing`)
  } finally { await tab.close() }
})
