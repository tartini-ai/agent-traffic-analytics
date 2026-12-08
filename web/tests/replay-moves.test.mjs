// Moves of the replay's playhead in Chromium, against the built app and the recorded samples. Play and Pause pressed
// while a jump reads its chunks are kept, and Play then plays on from where the jump went, through the replay's tail,
// or, past its end, from its start. A jump to the end leaves it paused, as the button says, also for a move of the
// playhead the moment it lands. A moment shown paused holds its own events and none of the next millisecond's. The
// timeline keeps the keyboard's focus while its keys move the replay past the fields the visitor went into. Playback
// waits at a chunk that hasn't come (a page that opens right there shows with its address once it comes, paused) and
// stops at one that fails; a chunk that failed for a jump left behind is read again ahead of playback. Chunks that come
// together after rrweb played all it had start it once, with the events of all of them. An address with ?at= (a moment
// the dashboard links to) starts the replay there once it is ready and plays on, showing the tab ?tab= names. The
// replay's clock:
// replay-clock.test.mjs; what the replay's frame shows against the playhead: replay-drawing.test.mjs.
// Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { openTab, sample, sessionSample, startApp } from "./app.mjs"
import { WORDS } from "../src/lib/words.ts"
import {
  AGENT, CHECKOUT, CHECKOUT_TEXT, KEY_STEP_MS, TABS, WAITING, WAIT_MS, address, clickInPage, clickTimelineAt, comesToShow, countFrames,
  endingInPage, exposeReplayer, framesWhileQuiet, holdBack, keysTo, noteShown, noteWaits, open, pageOpening, pickSpeed, position,
  positions, press, pressKeyTo, reached, seekPaused, settled, snapshotNode, withEvent,
} from "./player.mjs"

const PLAYED_MS = 300 // of playback that tells where it went on from
/** A moment in the AGENT session's last chunk (the checkout page), while that chunk is held back. */
const LATE_MS = 40000
let app
before(async () => { app = await startApp() })
after(() => app?.close())

/** Opens the session page at address and waits until the playhead is at least at; the playhead then. */
async function openAt(tab, address, at) {
  await tab.page.goto(app.url(address))
  await tab.page.waitForSelector('[data-replay]:not([data-replay="loading"])', { timeout: WAIT_MS })
  await tab.page.waitForFunction((at) => Number(document.querySelector("[role=slider]")?.getAttribute("aria-valuenow")) >= at, at, { timeout: WAIT_MS })
  return position(tab.page)
}
const LANDS_MS = 2000 // how far past the moment the playhead may have played by the time it is read

test("an address with ?at= starts the replay at that moment once it is ready and plays on; the back link leaves the moment out", async () => {
  const tab = await openTab(app)
  try {
    const landed = await openAt(tab, `#/sessions/${AGENT}?range=30d&at=20000`, 20000)
    assert.ok(landed <= 20000 + LANDS_MS, `the replay went to the moment, not past it: ${landed} ms`)
    await reached(tab.page, landed + PLAYED_MS)
    assert.equal(await tab.page.getByRole("link", { name: WORDS.sessionsPage }).last().getAttribute("href"), "#/sessions?range=30d")
  } finally { await tab.close() }
})

test("an address with ?tab= shows that tab at the moment, where following the visitor would show another", async () => {
  const d = sessionSample(TABS), at = 70000
  const id = (number) => d.tabs.find((t) => t.tab === number).id
  assert.equal(d.follow.find((s) => s.start_ms <= at && at < s.end_ms)?.tab, id(1), "following the visitor shows Tab 1 then")
  assert.ok(d.tabs.find((t) => t.tab === 2).replay.start_ms < at, "Tab 2's replay has begun by then")
  const tab = await openTab(app)
  try {
    const landed = await openAt(tab, `#/sessions/${TABS}?range=30d&tab=2&at=${at}`, at)
    assert.ok(landed <= at + LANDS_MS, `at the moment: ${landed} ms`)
    assert.equal(await tab.page.getByRole("combobox", { name: "Tab shown in the replay" }).innerText(), "Tab 2")
    assert.equal(await tab.page.getByRole("link", { name: WORDS.sessionsPage }).last().getAttribute("href"), "#/sessions?range=30d")
  } finally { await tab.close() }
})

test("Pause pressed while a jump reads its chunks keeps the jump: the replay lands where it was asked, paused", async () => {
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1
  const held = holdBack((n) => n === last)
  const tab = await open(app, AGENT, { wait: held.wait })
  try {
    await press(tab.page, "Play")
    await reached(tab.page, d.replay.start_ms + PLAYED_MS)
    const target = await clickTimelineAt(tab.page, LATE_MS, d.timeline.duration_ms)
    await press(tab.page, "Pause")
    held.release()
    assert.equal(await comesToShow(tab.page, { at: target, path: CHECKOUT, text: CHECKOUT_TEXT }), true,
      `the replay stands where the jump went, with that moment's page (${await position(tab.page)} ms, ${await address(tab.page)})`)
    assert.equal(await tab.page.locator('button[aria-label="Play"]').count(), 1, "paused")
  } finally { await tab.close() }
})

test("Play pressed while a paused jump reads its chunks plays from where the jump went", async () => {
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1
  const held = holdBack((n) => n === last)
  const tab = await open(app, AGENT, { wait: held.wait })
  try {
    const target = await clickTimelineAt(tab.page, LATE_MS, d.timeline.duration_ms)
    await noteShown(tab.page)
    await press(tab.page, "Play")
    held.release()
    // it plays on, from the jump or from where the playhead stood before it
    await tab.page.waitForFunction(([target, played]) => {
      const at = Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow"))
      return at >= target + played || at < target - played
    }, [target, PLAYED_MS], { timeout: WAIT_MS })
    const seen = await positions(tab.page)
    assert.ok(seen.every((at) => at >= target), `it played from where the jump went (${seen.join(", ")})`)
  } finally { await tab.close() }
})

test("Play pressed while a paused jump into the replay's tail reads its chunks plays the rest of the tail", async () => {
  // the tail: from the replay's last event to the start of its last page (3 s here); Play there plays it to its end,
  // whether pressed before the jump's chunks came or after
  const { d, lastEventMs, endMs, detail } = endingInPage(AGENT, 3000)
  const last = d.replay.chunks.length - 1, held = holdBack((n) => n === last)
  const tab = await open(app, AGENT, { detail, wait: held.wait })
  try {
    const target = await clickTimelineAt(tab.page, lastEventMs + 1000, d.timeline.duration_ms)
    assert.ok(target > lastEventMs && target < endMs - PLAYED_MS, `the jump went into the tail (${target} ms)`)
    await press(tab.page, "Play")
    held.release()
    assert.equal(await comesToShow(tab.page, { at: endMs, path: "/demo/thanks" }), true,
      `it played to the end of the tail (${await position(tab.page)} ms, ${await address(tab.page)})`)
  } finally { await tab.close() }
})

test("Play pressed while a paused jump past the replay's end reads its chunks plays the replay from its start", async () => {
  // nothing is left to play past the end: as Play pressed there once the jump landed, it starts from the beginning
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1, lastEventMs = d.replay.chunks[last].end_ms
  const held = holdBack((n) => n === last)
  const tab = await open(app, AGENT, { wait: held.wait })
  try {
    const target = await clickTimelineAt(tab.page, lastEventMs + 3000, d.timeline.duration_ms)
    assert.ok(target > lastEventMs, `the jump went past the replay's end (${target} ms)`)
    await press(tab.page, "Play")
    held.release()
    const restarted = await tab.page.waitForFunction((ms) => document.querySelector('button[aria-label="Pause"]') !== null &&
      Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) < ms, d.replay.chunks[1].start_ms, { timeout: WAIT_MS })
      .then(() => true, () => false)
    assert.equal(restarted, true, `it plays from the beginning (the playhead stands at ${await position(tab.page)} ms)`)
  } finally { await tab.close() }
})

test("a key on the timeline the moment a jump to the replay's end lands moves the playhead and plays nothing", async () => {
  // the jump plays from the end, where nothing is left: it ends there, paused (Play on the button). A move of the playhead
  // right then, before the end is passed on, is a paused one, as the button says
  const { d, lastEventMs, endMs, detail } = endingInPage(AGENT, 1)
  const tab = await open(app, AGENT, { detail })
  try {
    // from the last page: the jump builds no page anew, so the frame's document element watched is the one it plays
    await seekPaused(tab.page, lastEventMs - 1000, d.timeline.duration_ms)
    await tab.page.evaluate((waitMs) => new Promise((done, fail) => {
      const html = document.querySelector(".cake-replay iframe").contentDocument.documentElement
      const rows = document.querySelectorAll("[data-pages] [data-page-row]")
      let played = false // rrweb plays from the jump, then is paused there before the page is drawn
      const observer = new MutationObserver(() => {
        if (!html.classList.contains("rrweb-paused")) { played = true; return }
        if (!played) return
        observer.disconnect()
        document.querySelector("[role=slider]").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }))
        done()
      })
      observer.observe(html, { attributes: true, attributeFilter: ["class"] })
      rows[rows.length - 1].click()
      setTimeout(() => { observer.disconnect(); fail(new Error("the jump to the end did not land")) }, waitMs)
    }), WAIT_MS)
    await settled(tab.page)
    assert.equal(await position(tab.page), endMs - KEY_STEP_MS, "it stands where the key moved it")
  } finally { await tab.close() }
})

test("a paused jump exactly to a moment shows the change made at that moment", async () => {
  // rrweb casts the events of the very moment it is moved to on its next frame, and a pause drops them
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1, REVIEWED = "Checkout, reviewed"
  const body = sample(`replay/${AGENT}/${last}`)
  const heading = snapshotNode(body, (node) => node.type === 3 && node.textContent === "Checkout") // rrweb's Text node
  const mark = { type: 3, timestamp: d.replay.epoch_ms + LATE_MS, // rrweb IncrementalSnapshot, Mutation: the heading's text
    data: { source: 0, texts: [{ id: heading, value: REVIEWED }], attributes: [], removes: [], adds: [] } }
  const tab = await open(app, AGENT, { chunk: (n, chunk) => (n === last ? withEvent(chunk, mark) : chunk) })
  try {
    await keysTo(tab.page, LATE_MS)
    assert.equal(await comesToShow(tab.page, { at: LATE_MS, text: REVIEWED }), true, "the heading as it is from that moment shows")
  } finally { await tab.close() }
})

test("a paused jump to the millisecond before a page opens shows the page open then", async () => {
  // rrweb rebuilds the page from the last Meta event at or before where it is moved to. The search page (chunk 0's)
  // opens again 1 ms after LATE_MS, over the checkout: LATE_MS still shows the checkout.
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1, SEARCH_TEXT = "Results for"
  const opened = pageOpening(AGENT, 0, LATE_MS + 1)
  const tab = await open(app, AGENT, { chunk: (n, chunk) => (n === last ? opened.reduce(withEvent, chunk) : chunk) })
  try {
    await keysTo(tab.page, LATE_MS + KEY_STEP_MS)
    assert.ok(LATE_MS + KEY_STEP_MS < d.timeline.duration_ms, "one step later is still in the session")
    assert.equal(await comesToShow(tab.page, { text: SEARCH_TEXT }), true, "the search page shows once it opened again")
    await pressKeyTo(tab.page, "ArrowLeft", LATE_MS)
    assert.equal(await comesToShow(tab.page, { at: LATE_MS, path: CHECKOUT, text: CHECKOUT_TEXT }), true,
      `the checkout shows the millisecond before (${await address(tab.page)})`)
  } finally { await tab.close() }
})

/** rrweb's IncrementalSnapshot event, its MouseInteraction source and the interaction Focus: the visitor went into a field. */
const FOCUS = { type: 3, source: 2, interaction: 5 }
/** The moments of the visitor's focus events in a session's replay, on the session's clock. */
function focusMoments(id) {
  const d = sessionSample(id)
  return d.replay.chunks.flatMap((_, n) => sample(`replay/${id}/${n}`).events)
    .filter((e) => e.type === FOCUS.type && e.data.source === FOCUS.source && e.data.type === FOCUS.interaction)
    .map((e) => e.timestamp - d.replay.epoch_ms)
}
const FOCUS_STEPS = 5 // steps of the timeline's keys from the start, past fields the AGENT visitor went into

test("the timeline keeps the keyboard's focus while its keys move the replay past the fields the visitor went into", async () => {
  // rrweb would focus each of those fields as it casts the visitor's focus event (its triggerFocus): the page's focus
  // would go into the recorded page, and the keys after it with it
  const lastMs = FOCUS_STEPS * KEY_STEP_MS
  assert.ok(focusMoments(AGENT).filter((at) => at < lastMs).length >= 2, "the visitor goes into fields on the way")
  const tab = await open(app, AGENT)
  try {
    await pressKeyTo(tab.page, "Home", 0) // the replay opens at its own start, not at 0; the steps count from 0
    for (let at = KEY_STEP_MS; at <= lastMs; at += KEY_STEP_MS) {
      await tab.page.keyboard.press("ArrowRight") // to the timeline, which pressKeyTo focused
      assert.equal(await comesToShow(tab.page, { at }), true, `the key moved the playhead to ${at} ms (it stands at ${await position(tab.page)} ms)`)
      await settled(tab.page) // the replay shows that moment, its focus events cast
    }
    assert.equal(await tab.page.evaluate(() => document.activeElement?.getAttribute("role")), "slider", "the timeline has the focus")
  } finally { await tab.close() }
})

test("playback waits at a chunk that hasn't come, drawing no frame; Pause ends the wait, and the chunk then shows paused", async () => {
  const d = sessionSample(AGENT), boundaryMs = d.replay.chunks[2].start_ms, TYPED = "held"
  // chunk 2's one event, at its start, types into the product page's search box: the box shows when it was drawn
  const searchBox = snapshotNode(sample(`replay/${AGENT}/1`), (node) => node.attributes?.id === "q")
  const typed = (n, body) => (n === 2 ? { ...body, events: body.events.map((e) => ({ ...e, data: { ...e.data, id: searchBox, text: TYPED } })) } : body)
  const held = holdBack((n) => n === 2)
  const tab = await open(app, AGENT, { chunk: typed, wait: held.wait, init: countFrames })
  try {
    await pickSpeed(tab.page, "4×")
    await tab.page.mouse.move(1, 1)
    await clickInPage(tab.page, "Play")
    await tab.page.getByText(WAITING).waitFor({ timeout: WAIT_MS })
    assert.equal(await position(tab.page), boundaryMs, "it waits where the chunk starts")
    assert.equal(await framesWhileQuiet(tab.page), 0, "no frame while it waits")
    await clickInPage(tab.page, "Pause")
    await tab.page.locator('button[aria-label="Play"]').waitFor({ timeout: WAIT_MS })
    assert.equal(await tab.page.getByText(WAITING).count(), 0, "Pause ends the wait")
    held.release()
    const box = await tab.page.waitForFunction((typed) => document.querySelector(".cake-replay iframe")?.contentDocument
      ?.querySelector("#q")?.value === typed, TYPED, { timeout: WAIT_MS }).then(() => true, () => false)
    assert.equal(box, true, "the chunk's first moment shows, paused")
    assert.equal(await position(tab.page), boundaryMs, "it stays where it waited")
    await press(tab.page, "Play")
    await reached(tab.page, boundaryMs + PLAYED_MS)
  } finally { await tab.close() }
})

test("a page that opens where a held chunk starts shows with its address once the chunk comes, paused", async () => {
  // playback waits where chunk 2 starts; right there the checkout (the last chunk's page) opens
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1, boundaryMs = d.replay.chunks[2].start_ms
  const opened = pageOpening(AGENT, last, boundaryMs)
  const held = holdBack((n) => n === 2)
  const tab = await open(app, AGENT, { chunk: (n, chunk) => (n === 2 ? opened.reduce(withEvent, chunk) : chunk), wait: held.wait })
  try {
    await pickSpeed(tab.page, "4×")
    await press(tab.page, "Play")
    await tab.page.getByText(WAITING).waitFor({ timeout: WAIT_MS })
    await press(tab.page, "Pause")
    held.release()
    assert.equal(await comesToShow(tab.page, { at: boundaryMs, path: CHECKOUT, text: CHECKOUT_TEXT }), true,
      `the checkout shows, under its own address (${await address(tab.page)})`)
  } finally { await tab.close() }
})

test("a chunk that fails while the replay plays stops it there: the stage says so, and no frame is drawn behind it", async () => {
  const d = sessionSample(AGENT)
  const tab = await open(app, AGENT, { fail: (n) => n === 2, init: countFrames })
  try {
    // chunk 2 is read once playback enters chunk 1, the one before it
    await seekPaused(tab.page, d.replay.chunks[1].start_ms - 1000, d.timeline.duration_ms)
    await tab.page.mouse.move(1, 1)
    await clickInPage(tab.page, "Play")
    await tab.page.waitForSelector('[data-replay="failed"]', { timeout: WAIT_MS })
    assert.match(await tab.page.locator('[data-replay="failed"]').innerText(), /AgentCake is busy\./)
    assert.equal(await framesWhileQuiet(tab.page), 0)
  } finally { await tab.close() }
})

test("a chunk that failed for a jump left behind is read again ahead of playback, so playback doesn't wait for it", async () => {
  const d = sessionSample(AGENT), chunks = d.replay.chunks
  // chunk 2's first answer fails, and comes once the jump that asked for it was left
  let answers = 0
  const held = holdBack((n) => n === 2 && answers === 0)
  const tab = await open(app, AGENT, { wait: held.wait, fail: (n) => n === 2 && answers++ === 0 })
  try {
    await clickTimelineAt(tab.page, chunks[3].start_ms + 1000, d.timeline.duration_ms) // reads chunks 2 to 4
    await clickTimelineAt(tab.page, chunks[0].start_ms + PLAYED_MS, d.timeline.duration_ms) // read already: it lands
    held.release()
    await tab.page.waitForFunction(() => window.chunks_away === 0, null, { timeout: WAIT_MS })
    await noteWaits(tab.page)
    await pickSpeed(tab.page, "4×")
    await press(tab.page, "Play")
    await reached(tab.page, chunks[2].start_ms + PLAYED_MS)
    assert.equal(await tab.page.evaluate(() => window.waited), false, "playback didn't wait for chunk 2")
  } finally { await tab.close() }
})

test("chunks that come together after rrweb played all it had start it once, with the events of all of them", async () => {
  // each chunk handed over starts rrweb again from the clock once rrweb took its events (a microtask each): started for
  // the first of two handed over together, rrweb would start before it had the second's, and once more after
  const d = sessionSample(AGENT), epoch = d.replay.epoch_ms, chunks = d.replay.chunks
  const second = holdBack((n) => n === 2), third = holdBack((n) => n === 3)
  const lastOfThird = sample(`replay/${AGENT}/3`).events.at(-1).timestamp // on the session's epoch, as rrweb's times are
  const tab = await open(app, AGENT, { wait: (n) => second.wait(n) ?? third.wait(n), init: exposeReplayer })
  try {
    await clickTimelineAt(tab.page, chunks[2].start_ms + 1000, d.timeline.duration_ms) // a jump that asks for chunks 2 and 3
    await clickTimelineAt(tab.page, chunks[1].start_ms - 1000, d.timeline.duration_ms) // and one to where it needs neither
    await press(tab.page, "Play") // from there, as soon as it lands
    await reached(tab.page, chunks[1].end_ms + 400) // rrweb cast chunk 1's last event, and stopped
    const starts = await tab.page.evaluate(() => window.starts.length)
    const read = await tab.page.evaluate(() => window.chunks_read)
    third.release()
    await tab.page.waitForFunction((read) => window.chunks_read > read, read, { polling: 50, timeout: WAIT_MS })
    second.release() // chunks 2 and 3 are handed over together now
    await tab.page.waitForFunction((n) => window.starts.length > n, starts, { polling: 50, timeout: WAIT_MS })
    const ends = (await tab.page.evaluate(() => window.starts)).slice(starts).map((ms) => ms - epoch)
    assert.deepEqual(ends, [lastOfThird - epoch], "rrweb started again once, with the last event of chunk 3")
  } finally { await tab.close() }
})
