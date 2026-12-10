// Following the visitor across two tabs in Chromium, against the built app and the recorded samples. Where a tab's
// replay ends (its last event, or the start of its last page after that: its tail, which plays on the clock), the tab
// the visitor went on in takes over at the moment its stretch starts, however short that stretch, and the playhead
// never goes back; a tab that comes back inside its tail plays the rest of it. Play after a pause in a tab's last mouse
// movement, or after a paused jump past its last event, hands on to the next tab too. A jump asked while the next tab's
// replay loads is where playback goes on, playing on through a hand-over, though a chunk only an earlier jump needed fails;
// so is the second of two jumps at once that come back to the tab shown, and a Pages row of another tab clicked the
// moment the replay shown is ready. A tab picked while playback waits for a chunk shows no wait once its own replay plays.
// Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { sessionSample, startApp } from "./app.mjs"
import {
  TABS, WAITING, WAIT_MS, ascending, clickTimelineAt, frameClock, holdBack, noteShown, noteWaits, open, pickSpeed, pickTab,
  playThenAt, playThenPauseAt, position, positions, press, pumpFrames, reached, seekPaused, settled, shown, stageTab,
  tab2WithTail, tabShown,
} from "./player.mjs"

const PLAYED_MS = 300 // of playback that tells where it went on from
/** How long a page gets no frame, on a machine too busy to give it any, in the test of a tab's tail (longer than the
 *  tail that plays there: 1.1 s between the margins). */
const NO_FRAMES_MS = 1500
let app
before(async () => { app = await startApp() })
after(() => app?.close())

/** The TABS session with Tab 2's replay ending in a mouse movement of 900 ms, a second after its last event. */
function tabsEndingInMove() {
  const d = sessionSample(TABS), second = d.tabs[1], chunks = second.replay.chunks
  const lastChunk = chunks.length - 1, moveMs = chunks[lastChunk].end_ms + 1000
  const point = (x, y, timeOffset) => ({ x, y, id: 58, timeOffset }) // 58: a field on the checkout page of its last snapshot
  const move = { type: 3, timestamp: d.replay.epoch_ms + moveMs, // rrweb IncrementalSnapshot, MouseMove: the batch ends at its timestamp
    data: { source: 1, positions: [point(600, 400, -900), point(650, 420, -600), point(700, 440, -300), point(750, 460, 0)] } }
  const listed = chunks.map((c, n) => (n === lastChunk ? { ...c, end_ms: moveMs } : c))
  const detail = { ...d, tabs: [d.tabs[0], { ...second, replay: { ...second.replay, chunks: listed } }] }
  const chunk = (n, body, tabId) => (tabId === second.id && n === lastChunk ? { ...body, events: [...body.events, move] } : body)
  return { d, detail, chunk, moveStartMs: moveMs - 900, moveMs }
}

test("following the visitor, Play after a pause inside a tab's last mouse movement plays on and hands on to the next tab", async () => {
  const { d, detail, chunk, moveStartMs, moveMs } = tabsEndingInMove()
  const next = d.follow[2]
  assert.ok(next.start_ms > moveMs && d.follow[1].end_ms === next.start_ms, "Tab 1 takes over after Tab 2's last event")
  const tab = await open(app, TABS, { detail, chunk })
  try {
    await seekPaused(tab.page, moveStartMs - 1500, d.timeline.duration_ms)
    await tabShown(tab.page, "Tab 2")
    const pausedAt = await playThenPauseAt(tab.page, moveStartMs + 200)
    assert.ok(pausedAt < moveMs, `paused inside the movement (${pausedAt} ms)`)
    await settled(tab.page) // rrweb's finish for the movement came while paused
    await press(tab.page, "Play")
    await tabShown(tab.page, "Tab 1")
    assert.ok(await position(tab.page) >= next.start_ms, "Tab 1 takes over where its stretch starts")
  } finally { await tab.close() }
})

/** From now on, the playhead the moment the stage's replay is next ready (window.ready_at). Frames held till then
 *  (holdFrames(), open() with init: pumpFrames) go on from then: the playhead then is where that replay opened, however
 *  late React shows it ready. */
const noteReady = (page) => page.evaluate(() => {
  const stage = document.querySelector("[data-replay]")
  window.ready_at = null
  const observer = new MutationObserver(() => {
    if (stage.getAttribute("data-replay") !== "ready") return
    window.ready_at = Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow"))
    observer.disconnect()
    window.releaseFrames?.()
  })
  observer.observe(stage, { attributes: true, attributeFilter: ["data-replay"] })
})
/** The page's frames stop until noteReady() sees the next replay ready (open() with init: pumpFrames). */
const holdFrames = (page) => page.evaluate(() => window.holdFrames())
/** Whether, within WAIT_MS, the stage's replay is ready and plays (Pause on the button) at `ms` or later. */
const playsPast = (page, ms) => page.waitForFunction((ms) => document.querySelector('[data-replay="ready"]') !== null &&
  document.querySelector('button[aria-label="Pause"]') !== null &&
  Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) >= ms, ms, { timeout: WAIT_MS }).then(() => true, () => false)

/** The index of the first page of the session's list (a Pages row) that opens inside a stretch of Follow. */
const rowIn = (d, stretch) => d.pages.findIndex((p) => p.at_ms > stretch.start_ms && p.at_ms < stretch.end_ms)

/** Each moment the playhead showed with the tab on the stage then, as text for a message. */
const said = (seen) => seen.map(([at, name]) => `${at} ${name}`).join(", ")

test("following the visitor, the next tab takes over inside a tab's tail, where its stretch starts, and the playhead never goes back", async () => {
  // Tab 1's next stretch starts halfway through Tab 2's tail: Tab 2's tail plays on the clock up to that moment. As the
  // tail starts, the page gets no frame for NO_FRAMES_MS, as on a machine too busy to give it any (12/9: 1.7 s): the
  // page's clock moves a frame at a time (frameClock), so the next frame still shows the tail; on the machine's clock
  // it took the playhead past the whole tail
  const switchMs = (lastMs) => lastMs + 1500
  const { d, lastMs, detail } = tab2WithTail((d, lastMs) =>
    [d.follow[0], { ...d.follow[1], end_ms: switchMs(lastMs) }, { ...d.follow[2], start_ms: switchMs(lastMs) }])
  const tab = await open(app, TABS, { detail, init: [frameClock, pumpFrames] })
  try {
    await seekPaused(tab.page, lastMs - 1500, d.timeline.duration_ms)
    await tabShown(tab.page, "Tab 2")
    await noteShown(tab.page)
    await playThenAt(tab.page, lastMs, { hold: true }) // Tab 2's tail starts: its frames stop
    await new Promise((waited) => setTimeout(waited, NO_FRAMES_MS))
    await tab.page.evaluate(() => window.releaseFrames())
    await tabShown(tab.page, "Tab 1")
    const seen = await shown(tab.page)
    assert.ok(ascending(seen.map(([at]) => at)), `the playhead never went back (${said(seen)})`)
    assert.ok(seen.some(([at, name]) => name === "Tab 2" && at > lastMs + 200 && at < switchMs(lastMs) - 200), `Tab 2's tail played on the clock (${said(seen)})`)
    assert.equal(seen.find(([, name]) => name === "Tab 1")?.[0], switchMs(lastMs), `Tab 1 took over where its stretch starts (${said(seen)})`)
  } finally { await tab.close() }
})

test("following the visitor, a stretch shorter than a frame inside a tab's tail is not stepped over, and the tab back plays the rest of its tail", async () => {
  // in Tab 2's tail the visitor is in Tab 1 for 1 ms, then back in Tab 2: at 4×, one frame moves the playhead some 67 ms.
  // Back in Tab 2, its tail plays on to where its last page starts (lastMs + 3000), before Tab 1 takes over again.
  const stopMs = (lastMs) => lastMs + 1500
  const { d, lastMs, detail } = tab2WithTail((d, lastMs) => [d.follow[0], { ...d.follow[1], end_ms: stopMs(lastMs) },
    { tab: d.tabs[0].id, start_ms: stopMs(lastMs), end_ms: stopMs(lastMs) + 1 }, { ...d.follow[1], start_ms: stopMs(lastMs) + 1 }, d.follow[2]])
  const tab = await open(app, TABS, { detail })
  try {
    await seekPaused(tab.page, lastMs - 1500, d.timeline.duration_ms)
    await tabShown(tab.page, "Tab 2")
    await pickSpeed(tab.page, "4×")
    await noteShown(tab.page)
    await press(tab.page, "Play")
    await tab.page.waitForFunction((ms) => window.shown.some(([at]) => at >= ms), d.follow[2].start_ms, { timeout: WAIT_MS })
    const seen = await shown(tab.page)
    assert.ok(ascending(seen.map(([at]) => at)), `the playhead never went back (${said(seen)})`)
    assert.equal(seen.find(([, name]) => name === "Tab 1")?.[0], stopMs(lastMs), `Tab 1 showed where its stretch starts (${said(seen)})`)
    // back in Tab 2 from stopMs + 1, the rest of its tail takes 375 ms at 4×: any moment it shows past its return says
    // it played on (a tab ending where it came back shows none, and its end is drawn with Tab 1's start, in one render)
    assert.ok(seen.some(([at, name]) => name === "Tab 2" && at > stopMs(lastMs) + 1), `back in Tab 2, the rest of its tail played (${said(seen)})`)
  } finally { await tab.close() }
})

test("following the visitor, Play after a paused jump past a tab's last event hands on to the next tab", async () => {
  const d = sessionSample(TABS), lastMs = d.tabs[1].replay.chunks.at(-1).end_ms, next = d.follow[2]
  const jumpMs = Math.round((lastMs + next.start_ms) / 2) // in Tab 2's stretch, after its replay's last event
  const tab = await open(app, TABS)
  try {
    await seekPaused(tab.page, jumpMs, d.timeline.duration_ms)
    await tabShown(tab.page, "Tab 2")
    await noteShown(tab.page)
    await press(tab.page, "Play")
    await tabShown(tab.page, "Tab 1")
    const seen = await positions(tab.page)
    assert.ok(seen.every((at) => at >= jumpMs), `it didn't play Tab 2 again from its start (${seen.join(", ")})`)
    assert.ok(await position(tab.page) >= next.start_ms, "Tab 1 takes over where its stretch starts")
  } finally { await tab.close() }
})

test("following the visitor, a jump asked while the next tab's replay loads is where playback goes on", async () => {
  // playing, a jump past Tab 2's last event opens Tab 2's replay, which ends there at once and hands on to Tab 1; a jump
  // back into Tab 2's events while that replay loads comes after it, and wins. The player opens at Tab 1's first event,
  // so nothing of Tab 2 is read before the first jump.
  const d = sessionSample(TABS), second = d.tabs[1], lastMs = second.replay.chunks.at(-1).end_ms
  const detail = { ...d, replay: { ...d.replay, start_ms: d.tabs[0].replay.chunks[0].start_ms } }
  const pastMs = Math.round((lastMs + d.follow[1].end_ms) / 2), backMs = Math.round((second.start_ms + lastMs) / 2)
  const held = holdBack((n, tabId) => tabId === second.id)
  const tab = await open(app, TABS, { detail, wait: held.wait, init: pumpFrames })
  try {
    await press(tab.page, "Play")
    await clickTimelineAt(tab.page, pastMs, d.timeline.duration_ms)
    await tab.page.waitForSelector('[data-replay="loading"]', { timeout: WAIT_MS })
    const back = await clickTimelineAt(tab.page, backMs, d.timeline.duration_ms)
    await noteReady(tab.page)
    await holdFrames(tab.page)
    held.release()
    assert.equal(await playsPast(tab.page, back + PLAYED_MS), true, `it plays on from the jump back (${await position(tab.page)} ms)`)
    const readyAt = await tab.page.evaluate(() => window.ready_at)
    assert.ok(readyAt >= back && readyAt < back + PLAYED_MS, `Tab 2's replay opened where the jump went (${readyAt} ms)`)
    assert.equal(await stageTab(tab.page), "Tab 2")
    assert.ok(await position(tab.page) < lastMs, "it plays Tab 2 from the jump back")
  } finally { await tab.close() }
})

test("following the visitor, a jump back while the next tab's replay loads plays from there, though a chunk only the first jump needed fails", async () => {
  // as above, with Tab 2's last chunk failing: the jump past Tab 2's last event needs it, the jump back into chunk 1 doesn't
  const d = sessionSample(TABS), second = d.tabs[1], chunks = second.replay.chunks, lastMs = chunks.at(-1).end_ms
  const detail = { ...d, replay: { ...d.replay, start_ms: d.tabs[0].replay.chunks[0].start_ms } }
  const pastMs = Math.round((lastMs + d.follow[1].end_ms) / 2), backMs = Math.round((chunks[1].start_ms + chunks[1].end_ms) / 2)
  const held = holdBack((n, tabId) => tabId === second.id)
  const fail = (n, tabId) => tabId === second.id && n === chunks.length - 1
  const tab = await open(app, TABS, { detail, wait: held.wait, fail, init: pumpFrames })
  try {
    await press(tab.page, "Play")
    await clickTimelineAt(tab.page, pastMs, d.timeline.duration_ms)
    await tab.page.waitForSelector('[data-replay="loading"]', { timeout: WAIT_MS })
    const back = await clickTimelineAt(tab.page, backMs, d.timeline.duration_ms)
    await noteShown(tab.page)
    await noteReady(tab.page)
    await holdFrames(tab.page)
    held.release()
    assert.equal(await playsPast(tab.page, back + PLAYED_MS), true,
      `it plays from the jump back (the stage: ${await tab.page.locator("[data-replay]").getAttribute("data-replay")})`)
    const readyAt = await tab.page.evaluate(() => window.ready_at)
    assert.ok(readyAt >= back && readyAt < back + PLAYED_MS, `Tab 2's replay opened where the jump went (${readyAt} ms)`)
    assert.equal(await stageTab(tab.page), "Tab 2")
    const seen = await positions(tab.page)
    assert.ok(seen.every((at) => at >= back && at < lastMs) && ascending(seen), `only from the jump back on (${seen.join(", ")})`)
  } finally { await tab.close() }
})

test("following the visitor, a jump while the next tab's replay loads, after a tab's replay ran out, plays on from there", async () => {
  // Tab 2's replay ends about 5 s before its stretch does: playing on, Tab 1 takes over where its next stretch starts
  const d = sessionSample(TABS), first = d.tabs[0], lastMs = d.tabs[1].replay.chunks.at(-1).end_ms, next = d.follow[2]
  const held = holdBack((n, tabId) => tabId === first.id)
  const tab = await open(app, TABS, { wait: held.wait, init: pumpFrames })
  try {
    await seekPaused(tab.page, lastMs - 1000, d.timeline.duration_ms)
    await tabShown(tab.page, "Tab 2")
    await press(tab.page, "Play")
    await tab.page.waitForSelector('[data-replay="loading"]', { timeout: WAIT_MS }) // Tab 1's replay, held back
    const jump = await clickTimelineAt(tab.page, next.start_ms + 2000, d.timeline.duration_ms)
    await noteShown(tab.page)
    await noteReady(tab.page)
    await holdFrames(tab.page)
    held.release()
    await tabShown(tab.page, "Tab 1")
    assert.equal(await playsPast(tab.page, jump + PLAYED_MS), true, `it plays on from the jump (the playhead stands at ${await position(tab.page)} ms)`)
    const readyAt = await tab.page.evaluate(() => window.ready_at)
    assert.ok(readyAt >= jump && readyAt < jump + PLAYED_MS, `Tab 1's replay opened where the jump went (${readyAt} ms)`)
    const seen = await positions(tab.page)
    assert.ok(seen.every((at) => at >= jump) && ascending(seen), `only from the jump on, not from the hand-over (${seen.join(", ")})`)
  } finally { await tab.close() }
})

test("following the visitor, two jumps at once, to the other tab and back to the one shown, play from the second", async () => {
  // both before the page draws again: the second comes back to the tab whose replay the stage has, which still starts
  // again from there
  const d = sessionSample(TABS), [first, second] = d.follow
  const tab = await open(app, TABS, { init: pumpFrames })
  try {
    const name = await stageTab(tab.page)
    const [away, home] = name === "Tab 1" ? [rowIn(d, second), rowIn(d, first)] : [rowIn(d, first), rowIn(d, second)]
    await noteReady(tab.page)
    await holdFrames(tab.page)
    await tab.page.evaluate(([away, home]) => {
      const rows = document.querySelectorAll("[data-pages] [data-page-row]")
      rows[away].click()
      rows[home].click()
    }, [away, home])
    const homeMs = d.pages[home].at_ms
    assert.equal(await playsPast(tab.page, homeMs + PLAYED_MS), true,
      `it plays from the second jump (the stage: ${await tab.page.locator("[data-replay]").getAttribute("data-replay")})`)
    const readyAt = await tab.page.evaluate(() => window.ready_at)
    assert.ok(readyAt >= homeMs && readyAt < homeMs + PLAYED_MS, `the replay opened where the second jump went (${readyAt} ms)`)
    assert.equal(await stageTab(tab.page), name)
  } finally { await tab.close() }
})

/** In the page, before its own scripts: the Pages row `row` is clicked in the commit that first shows the stage's
 *  replay ready, after its layout effects and before its other effects (React tells a DevTools hook of each commit
 *  there), and the page's frames stop (open() with init: pumpFrames) until the next replay is ready; window.ready_at:
 *  the playhead then, where that replay opened. A visitor's click lands there in a page whose ready commit leaves its
 *  effects to a task of their own. In this page no click can: the speed buttons the commit enables count their items in
 *  a layout effect (Radix's roving focus), and React runs the commit's other effects before it renders that count. */
const clickRowInReadyCommit = (row) => {
  window.ready_at = null
  window.row_clicked = false
  let away = false // the stage not ready since the click
  window.__REACT_DEVTOOLS_GLOBAL_HOOK__ = {
    supportsFiber: true,
    inject: () => 1, // the id of React's renderer, for the hook's other calls (none here)
    onCommitFiberRoot: () => {
      if (window.row_clicked || !document.querySelector('[data-replay="ready"]')) return
      window.row_clicked = true
      window.holdFrames()
      document.querySelectorAll("[data-pages] [data-page-row]")[row].click()
    },
  }
  new MutationObserver((_, observer) => {
    const ready = document.querySelector('[data-replay="ready"]') !== null
    if (window.row_clicked && !ready) away = true
    else if (away && ready) {
      observer.disconnect()
      window.ready_at = Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow"))
      window.releaseFrames()
    }
  }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-replay"] })
}

test("following the visitor, a Pages row of another tab clicked the moment the replay shown is ready plays from that row", async () => {
  // the click switches to the row's tab, playing, and that tab's replay opens where the row starts. An effect of the
  // render that showed the replay ready, run after the click, read the moment the switch went to with the tab and the
  // paused state it rendered, and switched there again, paused
  const d = sessionSample(TABS), [first, second] = d.follow, row = rowIn(d, first), rowMs = d.pages[row].at_ms
  assert.ok(d.replay.start_ms > second.start_ms && d.replay.start_ms < second.end_ms, "the replay opens in Tab 2, paused")
  const tab = await open(app, TABS, { init: [pumpFrames, clickRowInReadyCommit], initArg: row })
  try {
    // polled: the page's frames stop at the click
    const clicked = await tab.page.waitForFunction(() => window.row_clicked, null, { polling: 50, timeout: WAIT_MS }).then(() => true, () => false)
    assert.equal(clicked, true, "the row was clicked in the commit that shows the replay ready (React told the hook of it)")
    assert.equal(await playsPast(tab.page, rowMs + PLAYED_MS), true, `it plays from the row (the playhead stands at ${await position(tab.page)} ms)`)
    const readyAt = await tab.page.evaluate(() => window.ready_at)
    assert.ok(readyAt >= rowMs && readyAt < rowMs + PLAYED_MS, `Tab 1's replay opened where the row starts (${readyAt} ms)`)
    assert.equal(await stageTab(tab.page), "Tab 1")
  } finally { await tab.close() }
})

test("a tab picked while playback waits for a chunk shows no wait once that tab's replay plays", async () => {
  const d = sessionSample(TABS), first = d.tabs[0], chunks = first.replay.chunks
  const held = holdBack((n, tabId) => tabId === first.id && n === 3) // Tab 1's chunk from 23.5 s
  const tab = await open(app, TABS, { wait: held.wait })
  try {
    await seekPaused(tab.page, chunks[1].start_ms + 3000, d.timeline.duration_ms) // in Tab 1's first stretch: chunks 0-2
    await tabShown(tab.page, "Tab 1")
    await pickTab(tab.page, "Tab 1") // playback goes on in Tab 1 past the end of its stretch, to chunk 3
    await pickSpeed(tab.page, "4×")
    await noteWaits(tab.page)
    await press(tab.page, "Play")
    await tab.page.waitForFunction(() => window.waited, null, { timeout: WAIT_MS })
    await pickTab(tab.page, "Tab 2")
    await tabShown(tab.page, "Tab 2")
    await reached(tab.page, await position(tab.page) + PLAYED_MS)
    assert.equal(await tab.page.getByText(WAITING).count(), 0, "the stage says nothing about waiting")
  } finally {
    held.release()
    await tab.close()
  }
})
