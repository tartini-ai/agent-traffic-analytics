// What the replay's frame shows against the playhead, in Chromium, against the built app and the recorded samples. A
// chunk that opens a page at the very moment playback waits for it shows that page, played on or paused there, though
// rrweb drew past that moment before the wait. Pause right after a frame rrweb took long to draw, or one that began late,
// shows the pointer where the movement is at the playhead. A jump within the replay's tail leaves its page as it is. A
// recorded video plays on through a stretch of chunks without events, and Play in a tail whose last event removed the
// page's root plays on. A page whose stylesheet rrweb waited for plays on with the playhead, shows the events due as
// rrweb built it when playback ends right then, ends where the replay ends as it opens, and stays as it is while a jump
// reads its chunks right after playback waited there.
// The replay's clock: replay-clock.test.mjs; jumps, waits and failures: replay-moves.test.mjs.
// Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { sample, sessionSample, startApp } from "./app.mjs"
import {
  AGENT, CHECKOUT_TEXT, FULL_SNAPSHOT, WAITING, WAIT_MS, agentEndingInMove, ascending, clickInPage, clickTimelineAt, comesToShow,
  endingInPage, exposeReplayer, frameClock, holdBack, noteBuilds, noteShown, open, pageOpening, pickSpeed, pickSpeedInPage, playThenAt,
  playThenHoldAt, playThenPauseAt, pointerLeft, position, positions, press, pumpFrames, reached, seekPaused, settled, slowDrawAt,
  snapshotNode, wallPast, withEmptyWindows, withEvent,
} from "./player.mjs"

const DOCUMENT_NODE = 0, ELEMENT_NODE = 2 // rrweb's NodeType in a full snapshot
let app
before(async () => { app = await startApp() })
after(() => app?.close())

/** The AGENT session whose chunk 4, held back until release(), only opens the checkout page, at that chunk's start. */
function checkoutOpeningAlone() {
  const d = sessionSample(AGENT), n = 4, opensMs = d.replay.chunks[n].start_ms
  const lastEventMs = sample(`replay/${AGENT}/${n - 1}`).events.at(-1).timestamp - d.replay.epoch_ms
  const listed = d.replay.chunks.map((c, i) => (i === n ? { start_ms: opensMs, end_ms: opensMs } : c))
  return { d, n, opensMs, lastEventMs, held: holdBack((i) => i === n), detail: { ...d, replay: { ...d.replay, chunks: listed } },
    chunk: (i, body) => (i === n ? { ...body, events: pageOpening(AGENT, n, opensMs) } : body) }
}

/** Plays checkoutOpeningAlone()'s session at 4× until playback waits for chunk n, which rrweb drew past: the frames
 *  stop before rrweb casts chunk n − 1's last event, and the page's clock moves on while they stand, so that their first
 *  frame takes the playhead well past chunk n's start: rrweb's frame draws up to there before the clock's frame waits
 *  (open() with init: [frameClock, pumpFrames]). The page's clock moves a frame at a time: on the machine's, a busy
 *  machine that gave no frame for half a second took the playhead at 4× past chunk n − 1's last event in one frame,
 *  before the frames could stop (12/9, load 157). Its frames are FRAME_MS long here: the run to the stop is 5 s of the
 *  replay (a jump into chunk n − 1 would read chunk n too), 77 frames of a 60th of a second, more than a page on a 12×
 *  slower CPU got within WAIT_MS (12/11), and 26 of 50 ms; at 4× a frame then takes the playhead 200 ms on, and the
 *  frames have 9 more after the one that reaches the stop before rrweb would cast that last event. */
async function waitPastOpening(page, { d, n, opensMs, lastEventMs }) {
  const SPEED = 4, PAST_MS = 2000, FRAME_MS = 50
  await seekPaused(page, d.replay.chunks[n - 1].start_ms - 1000, d.timeline.duration_ms) // it reads up to chunk n − 1
  await pickSpeed(page, `${SPEED}×`)
  await page.evaluate((ms) => { window.pageClock.frameMs = ms }, FRAME_MS)
  const stopped = await playThenHoldAt(page, lastEventMs - PAST_MS)
  assert.ok(stopped.at < lastEventMs, `the frames stopped before rrweb cast chunk ${n - 1}'s last event (at ${stopped.at} ms)`)
  await page.evaluate((ms) => window.advanceClock(ms), (opensMs + PAST_MS - stopped.at) / SPEED)
  await page.evaluate(() => window.releaseFrames())
  await page.waitForFunction((text) => document.body.textContent.includes(text), WAITING, { timeout: WAIT_MS })
}

test("a chunk that opens a page the moment playback waits for it shows that page as playback goes on", async () => {
  // rrweb draws first in a frame: on the frame the clock gets to a chunk not read yet, rrweb's time is already past that
  // chunk's start. Handed over then, the chunk's events are older than rrweb's time: rrweb, resting, keeps them uncast,
  // and playing on from the wait has to cast them, not take the page for one that shows them all
  const session = checkoutOpeningAlone()
  const { detail, chunk, held } = session
  const tab = await open(app, AGENT, { detail, chunk, wait: held.wait, init: [frameClock, pumpFrames] })
  try {
    await waitPastOpening(tab.page, session)
    held.release()
    assert.equal(await comesToShow(tab.page, { text: CHECKOUT_TEXT }), true, "the checkout page shows")
  } finally { await tab.close() }
})

test("a chunk that opens a page the moment playback waits for it shows that page, paused there, after Pause in the wait", async () => {
  const session = checkoutOpeningAlone()
  const { opensMs, detail, chunk, held } = session
  const tab = await open(app, AGENT, { detail, chunk, wait: held.wait, init: [frameClock, pumpFrames] })
  try {
    await waitPastOpening(tab.page, session)
    await clickInPage(tab.page, "Pause")
    held.release()
    assert.equal(await comesToShow(tab.page, { at: opensMs, text: CHECKOUT_TEXT }), true,
      `the checkout page shows, paused where it opens (the playhead stands at ${await position(tab.page)} ms)`)
  } finally { await tab.close() }
})

/** Whether the last event rrweb cast is a mouse movement: paused or played on from past its start, rrweb skips that
 *  event, and its pointer stays where it was drawn (open() with init: exposeReplayer). */
const lastCastMoves = (page) => page.evaluate(() => {
  const event = window.replayer.service.state.context.lastPlayedEvent
  return event?.type === 3 && event.data.source === 1 // rrweb IncrementalSnapshot, MouseMove
})
/** Where agentEndingInMove()'s replay is played from in the tests of Pause: past its last event but the movement, which
 *  is under way there (its 5 s lead), so that the movement is the last event rrweb casts. */
const PAST_LAST_EVENT_MS = 50
/** agentEndingInMove()'s movement draws its last but one position (700px) this long before its end (750px). */
const LAST_STEP_MS = 300

test("Pause right after a frame rrweb took long to draw shows the pointer where the movement is at the playhead", async () => {
  // rrweb reads the time as its frame starts; a costly page makes that frame end late. A clock that read the time once
  // rrweb was done showed the movement's end, where Pause then stopped, while rrweb had drawn the position before it:
  // paused at the end, rrweb skips the movement (the last event it cast), and the pointer stood short of the end
  const { d, lastEventMs, moveMs, detail, chunk } = agentEndingInMove({ leadMs: 5000 }) // rrweb's finish comes long after
  const SPEED = 2, BUSY_MS = 400 // at 2×, the frame takes the clock 800 ms on: past the last 300 ms of the movement
  // the page's clock moves a frame at a time (frameClock): on a busy machine, a frame that came late drew the movement's
  // end too, before the frames could stop
  const tab = await open(app, AGENT, { detail, chunk, init: [frameClock, pumpFrames, exposeReplayer] })
  try {
    await seekPaused(tab.page, lastEventMs + PAST_LAST_EVENT_MS, d.timeline.duration_ms)
    await pickSpeed(tab.page, `${SPEED}×`)
    await slowDrawAt(tab.page, "700px", BUSY_MS) // the movement's last but one position; the frames stop after it
    await press(tab.page, "Play")
    await tab.page.waitForFunction(() => window.drawn !== null, null, { polling: 50, timeout: WAIT_MS })
    assert.equal(await pointerLeft(tab.page), "700px", "the frames stopped before rrweb drew the movement's end")
    assert.equal(await lastCastMoves(tab.page), true, "the movement is the last event rrweb cast")
    await clickInPage(tab.page, "Pause")
    await tab.page.evaluate(() => window.releaseFrames())
    await settled(tab.page)
    const at = await position(tab.page), left = await pointerLeft(tab.page)
    assert.equal(left, at >= moveMs ? "750px" : "700px", `paused at ${at} ms with the pointer at ${left} (the movement ends at ${moveMs} ms)`)
  } finally { await tab.close() }
})

test("Pause right after a frame that began late shows the pointer where the movement is at the playhead", async () => {
  // a page busy when a frame was due starts it late: rrweb reads the page's time as it draws, and a clock that read the
  // time the frame started let rrweb draw the movement on past the playhead. Paused at the playhead, rrweb skips the
  // movement (the last event it cast), and the pointer stood past it. The clock reads the time rrweb read, so that frame
  // takes the playhead past the movement, the replay's last event: a page that opens later keeps the replay playing
  const { d, lastEventMs, moveMs, detail: ending, chunk } = agentEndingInMove({ leadMs: 5000 }) // rrweb's finish comes long after
  const SPEED = 2, LATE_MS = 400 // at 2×, rrweb reads the time 800 ms past the clock: past the last 300 ms of the movement
  const TAIL_MS = 2000 // the page that opens after the movement, well past where the late frame takes the playhead
  const opensLater = { path: "/demo/thanks", at_ms: moveMs + TAIL_MS, duration_ms: 1000, actions: 0, who: "agent" }
  const detail = { ...ending, pages: [...ending.pages, opensLater] }
  // the page's clock moves a frame at a time (frameClock): on a busy machine, the frame before the late one came late
  // too, and drew the movement's end itself
  const tab = await open(app, AGENT, { detail, chunk, init: [frameClock, pumpFrames, exposeReplayer] })
  try {
    await seekPaused(tab.page, lastEventMs + PAST_LAST_EVENT_MS, d.timeline.duration_ms)
    await pickSpeed(tab.page, `${SPEED}×`)
    // once the movement's last but one position shows, the next frame begins late; the frames stop after it
    const before = await playThenAt(tab.page, moveMs - LAST_STEP_MS, { slowMs: LATE_MS })
    assert.equal(before.left, "700px", "the frame before it drew the movement's last but one position")
    assert.equal(await pointerLeft(tab.page), "750px", "rrweb drew the movement's end in the frame that began late")
    assert.equal(await lastCastMoves(tab.page), true, "the movement is the last event rrweb cast")
    await clickInPage(tab.page, "Pause")
    await tab.page.evaluate(() => window.releaseFrames())
    await settled(tab.page)
    const at = await position(tab.page), left = await pointerLeft(tab.page)
    assert.equal(left, at >= moveMs ? "750px" : "700px", `paused at ${at} ms with the pointer at ${left} (the movement ends at ${moveMs} ms)`)
  } finally { await tab.close() }
})

test("a jump within a replay's tail, after rrweb's finish, leaves its page as it is: rrweb doesn't build it again", async () => {
  // rrweb's finish, 50 ms after its last event, forgets the last event it cast: played from a moment of the tail, it
  // would build the page anew from its last full snapshot (the page's own animations start over)
  const { d, lastEventMs, detail } = endingInPage(AGENT, 4000)
  const tab = await open(app, AGENT, { detail })
  try {
    await seekPaused(tab.page, lastEventMs - 1000, d.timeline.duration_ms)
    await press(tab.page, "Play")
    await reached(tab.page, lastEventMs + 500) // past rrweb's finish
    await noteBuilds(tab.page)
    assert.equal(await tab.page.locator('button[aria-label="Pause"]').count(), 1, "it plays in the tail")
    const at = await clickTimelineAt(tab.page, lastEventMs + 1500, d.timeline.duration_ms) // a jump asked to play: it ends there
    await settled(tab.page)
    assert.equal(await position(tab.page), at, "it ended where it jumped to")
    const builds = await tab.page.evaluate(() => window.builds)
    assert.deepEqual(builds, [], `the page was built again with the playhead at ${builds.join(", ")} ms`)
  } finally { await tab.close() }
})

/** The chunk with `node` last in its full snapshot's element `tagName` (head, body). */
function withNodeIn(body, tagName, node) {
  const events = structuredClone(body.events)
  const add = (n) => (n.tagName === tagName ? n.childNodes.push(node) > 0 : (n.childNodes ?? []).some(add))
  add(events.find((e) => e.type === FULL_SNAPSHOT).data.node)
  return { ...body, events }
}
/** withEmptyWindows()'s session whose product page has a muted video, playing when the page was recorded: rrweb plays
 *  it while it plays the replay, and pauses it when it stops (its finish, after its last event). */
function withVideoBeforeGap() {
  const windows = withEmptyWindows(), VIDEO_ID = 1e6 // an rrweb id no node of the sample has
  const video = { type: ELEMENT_NODE, tagName: "video", id: VIDEO_ID, childNodes: [], // muted first: rrweb mutes it, then plays it
    attributes: { rr_mediaMuted: true, rr_mediaLoop: true, rr_mediaState: "played" } }
  return { ...windows, chunk: (n, body) => (n === 1 ? withNodeIn(body, "body", video) : windows.chunk(n, body)) }
}
const videoPaused = (page) => page.evaluate(() =>
  document.querySelector(".cake-replay iframe").contentDocument.querySelector("video")?.paused ?? null)

test("a recorded video plays on through a stretch of chunks without events, as the playhead does", async () => {
  // rrweb pauses the page's media when it stops after its last event, and plays them as it plays again: playback reads
  // on at once to the chunk with the next events, as 0.6.4 did, and rrweb plays on from the clock, the video too
  const { d, beforeGapMs, detail, chunk } = withVideoBeforeGap()
  const IN_GAP_MS = 3000 // well past rrweb's finish, and the chunks read on to
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    await seekPaused(tab.page, beforeGapMs - 1000, d.timeline.duration_ms)
    assert.equal(await videoPaused(tab.page), true, "the video is paused while the replay is")
    await press(tab.page, "Play")
    await reached(tab.page, beforeGapMs + IN_GAP_MS)
    assert.equal(await videoPaused(tab.page), false, "the video plays")
  } finally { await tab.close() }
})

/** endingInPage()'s AGENT session whose replay ends in a change, 100 ms after its last event, that removes the page's
 *  root (its <html>). */
function agentEndingInRootRemoved() {
  const tail = endingInPage(AGENT, 3000), { d } = tail, last = d.replay.chunks.length - 1
  const body = sample(`replay/${AGENT}/${last}`), removeMs = tail.lastEventMs + 100
  const root = snapshotNode(body, (node) => node.type === DOCUMENT_NODE), html = snapshotNode(body, (node) => node.tagName === "html")
  const remove = { type: 3, timestamp: d.replay.epoch_ms + removeMs, // rrweb IncrementalSnapshot, Mutation: a node is removed
    data: { source: 0, texts: [], attributes: [], removes: [{ parentId: root, id: html }], adds: [] } }
  const listed = d.replay.chunks.map((c, n) => (n === last ? { ...c, end_ms: removeMs } : c))
  return { ...tail, removeMs, detail: { ...tail.detail, replay: { ...d.replay, chunks: listed } },
    chunk: (n, body) => (n === last ? withEvent(body, remove) : body) }
}

test("Play in a replay's tail whose last event removed the page's root plays the rest of the tail", async () => {
  // played on from a page that shows every event, the page goes on as it is: its rrweb-paused class goes, as rrweb
  // drops it, which leaves a page without a root as it is
  const { d, lastEventMs, removeMs, endMs, detail, chunk } = agentEndingInRootRemoved()
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    await seekPaused(tab.page, lastEventMs - 1000, d.timeline.duration_ms)
    const pausedAt = await playThenPauseAt(tab.page, removeMs + 1000)
    assert.ok(pausedAt < endMs, `paused in the tail (${pausedAt} ms)`)
    await settled(tab.page)
    await press(tab.page, "Play")
    assert.equal(await comesToShow(tab.page, { at: endMs }), true, `it played the rest of the tail (the playhead stands at ${await position(tab.page)} ms)`)
  } finally { await tab.close() }
})

/** The AGENT session whose page that opens in chunk n (by default 3: at its end, 6 s after its first events) links a
 *  stylesheet, still loading as rrweb builds that page (a stylesheet the recorder could not read, as one from another
 *  site, stays a <link>): rrweb then pauses, and plays on by itself a moment later (its waitForStylesheetLoad). opensMs:
 *  where that page opens; snapshot: its full snapshot's timestamp. */
function withStylesheetLoading(n = 3) {
  const d = sessionSample(AGENT)
  const snapshot = sample(`replay/${AGENT}/${n}`).events.find((e) => e.type === FULL_SNAPSHOT).timestamp
  return { d, opensMs: snapshot - d.replay.epoch_ms, snapshot, chunk: (i, body) => (i === n ? withNodeIn(body, "head", LATE_STYLESHEET) : body) }
}
/** A stylesheet the page links, which loads only after rrweb built the page. */
const LATE_STYLESHEET = { type: ELEMENT_NODE, tagName: "link", id: 1e6, childNodes: [], // an rrweb id no node of the sample has
  attributes: { rel: "stylesheet", href: "/demo/late.css" } }
/** The attribute the changes markOn() makes set on the page's <body>. */
const MARK = "data-cake-mark"
/** A change at `timestamp` that sets MARK on the <body> of the page the chunk's full snapshot records. */
const markOn = (body, timestamp) => ({ type: 3, timestamp, // rrweb IncrementalSnapshot, Mutation: an attribute of the <body> changes
  data: { source: 0, texts: [], removes: [], adds: [], attributes: [{ id: snapshotNode(body, (node) => node.tagName === "body"), attributes: { [MARK]: "cast" } }] } })
/** endingAsStylesheetPageOpens()'s change comes this long after the page's full snapshot. */
const MARK_AFTER_MS = 5
/** The AGENT session whose last page links LATE_STYLESHEET and whose replay ends as that page opens: at its full
 *  snapshot, or, with `markAfterMs`, that long after it, in a change that sets MARK on the page's <body> (rrweb casts it in
 *  the frame that builds the page, when that frame comes after it). markAt: the change's timestamp; endMs: where
 *  playback ends. */
function endingAsStylesheetPageOpens({ markAfterMs = null } = {}) {
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1, body = sample(`replay/${AGENT}/${last}`)
  const snapshot = body.events.find((e) => e.type === FULL_SNAPSHOT).timestamp
  const markAt = markAfterMs === null ? null : snapshot + markAfterMs, endMs = (markAt ?? snapshot) - d.replay.epoch_ms
  const listed = d.replay.chunks.map((c, n) => (n === last ? { ...c, end_ms: endMs } : c))
  const opened = (chunk) => {
    const linked = withNodeIn(chunk, "head", LATE_STYLESHEET) // the page opens, and nothing after it but the change
    const opening = { ...linked, events: linked.events.filter((e) => e.timestamp <= snapshot) }
    return markAt === null ? opening : withEvent(opening, markOn(body, markAt))
  }
  return { d, markAt, endMs, detail: { ...d, replay: { ...d.replay, chunks: listed } },
    chunk: (n, chunk) => (n === last ? opened(chunk) : chunk) }
}
const marked = (page) => page.evaluate((mark) =>
  document.querySelector(".cake-replay iframe").contentDocument.body?.getAttribute(mark) ?? null, MARK)
/** From now on, rrweb takes `busyMs` longer to build the page of the full snapshot of `timestamp`, the first time it
 *  builds it, after it read the time for that frame (open() with init: exposeReplayer). */
const slowBuild = (page, busyMs, timestamp) => page.evaluate(([busyMs, timestamp]) => {
  let built = false
  window.replayer.on("fullsnapshot-rebuilded", (event) => {
    if (built || event.timestamp !== timestamp) return
    built = true
    const until = performance.now() + busyMs
    while (performance.now() < until) { /* rrweb builds a costly page */ }
  })
}, [busyMs, timestamp])

test("a page whose stylesheet rrweb waited for plays on with the playhead: a change of speed after it never takes it back", async () => {
  // rrweb pauses as it builds a page whose stylesheet still loads, and plays on by itself a task later from where its
  // timer stood before it built the page: the time the build took was lost to rrweb, not to the clock, and rrweb drew
  // that far behind the playhead. A change of speed then took rrweb's time from where it had last started it, and the
  // playhead went back
  const { d, opensMs, snapshot, chunk } = withStylesheetLoading()
  const SPEED = 4, BUILD_MS = 400 // at 4×, the build takes the clock 1.6 s on
  const LEAD_MS = 1000 // played from this long before the page opens, after chunk 3's first events: it reads chunk 4 too
  const ON_MS = 500 // played on at 1× after the change: the frames that show where the playhead goes from there
  const tab = await open(app, AGENT, { chunk, init: exposeReplayer })
  try {
    await seekPaused(tab.page, opensMs - LEAD_MS, d.timeline.duration_ms)
    await pickSpeed(tab.page, `${SPEED}×`)
    await slowBuild(tab.page, BUILD_MS, snapshot)
    await noteShown(tab.page)
    const starts = await tab.page.evaluate(() => window.starts.length)
    await press(tab.page, "Play")
    // rrweb plays on by itself once the page is built: a start of its own, after Play's
    await tab.page.waitForFunction((starts) => window.starts.length > starts + 1, starts, { polling: 50, timeout: WAIT_MS })
    const { at } = await pickSpeedInPage(tab.page, "1×")
    await reached(tab.page, at + ON_MS)
    const shown = await positions(tab.page)
    assert.ok(ascending(shown), `the playhead went ${shown.join(", ")} ms (1× picked at ${at} ms)`)
  } finally { await tab.close() }
})

test("playback that ends in the frame that builds a page whose stylesheet rrweb waits for shows the events due then", async () => {
  // rrweb, building a page whose stylesheet still loads, stops its timer, which drops the other events due in that
  // frame, and casts them as it plays on by itself a task later. Playback that ended in that frame stood rrweb still
  // (its Pause stops it playing on): the replay's last event never showed
  const { d, markAt, endMs, detail, chunk } = endingAsStylesheetPageOpens({ markAfterMs: MARK_AFTER_MS })
  const LEAD_MS = 1000 // played from this long before the end, before the last chunk's first events
  const HELD_MS = 2 * LEAD_MS // the page's frames stand still this long: the next takes the clock and rrweb past the end
  const tab = await open(app, AGENT, { detail, chunk, init: [exposeReplayer, pumpFrames] })
  try {
    await seekPaused(tab.page, endMs - LEAD_MS, d.timeline.duration_ms)
    await tab.page.evaluate(() => window.holdFrames())
    await clickInPage(tab.page, "Play")
    // rrweb plays from the clock with every event, the change too, and waits for its next frame
    await tab.page.waitForFunction((markAt) => window.starts.includes(markAt), markAt, { polling: 50, timeout: WAIT_MS })
    const since = await tab.page.evaluate(() => performance.now())
    await wallPast(tab.page, since, HELD_MS)
    await tab.page.evaluate(() => window.stepFrame())
    await tab.page.evaluate(() => window.releaseFrames())
    assert.equal(await comesToShow(tab.page, { at: endMs }), true, `playback ended (the playhead stands at ${await position(tab.page)} ms)`)
    await settled(tab.page)
    assert.equal(await marked(tab.page), "cast", "the replay's last event, due in the frame that built its page, shows")
  } finally { await tab.close() }
})

test("playback that ends as rrweb builds a page whose stylesheet it waits for ends there", async () => {
  // rrweb, building a page whose stylesheet still loads, plays on by itself a moment later. Playback then played it on
  // from the clock again, which stood at the replay's end: that page's own moment, from which rrweb built the page anew
  // and waited for its stylesheet again, frame after frame. The playhead stood at the end with Pause showing
  const { d, endMs, detail, chunk } = endingAsStylesheetPageOpens()
  const LEAD_MS = 1000 // played from this long before the end, before the last chunk's first events
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    await seekPaused(tab.page, endMs - LEAD_MS, d.timeline.duration_ms)
    await press(tab.page, "Play")
    await tab.page.waitForSelector('button[aria-label="Pause"]', { timeout: WAIT_MS })
    const ended = await tab.page.waitForSelector('button[aria-label="Play"]', { timeout: WAIT_MS }).then(() => true, () => false)
    assert.equal(ended, true, `playback ended (the playhead stands at ${await position(tab.page)} ms, Pause showing)`)
    assert.equal(await position(tab.page), endMs, "it ended where the replay ends")
    assert.equal(await comesToShow(tab.page, { text: CHECKOUT_TEXT }), true, "the page that opens there shows")
  } finally { await tab.close() }
})

test("a jump while playback waits, right after rrweb built a page whose stylesheet still loads, leaves that page as it is", async () => {
  // rrweb stops its timer for such a page from inside its own frame, which leaves that timer marked as running. Once
  // playback waited there, rrweb resting, a chunk handed over (here one the jump reads) started the timer by itself:
  // rrweb drew that chunk's events while the jump still read its chunks
  const { d, opensMs, chunk: linked } = withStylesheetLoading(1)
  const changeMs = d.replay.chunks[2].start_ms // chunk 2 starts with a change on that page
  const change = markOn(sample(`replay/${AGENT}/1`), d.replay.epoch_ms + changeMs)
  const chunk = (n, body) => (n === 2 ? withEvent(body, change) : linked(n, body))
  const SPEED = 4, LEAD_MS = 200 // played from this long before the page opens, before chunk 1's first events
  const PAST_MS = 2000 // the one frame that builds the page takes the clock this far past chunk 2's start
  const second = holdBack((n) => n === 2), later = holdBack((n) => n > 2)
  const tab = await open(app, AGENT, { chunk, wait: (n) => second.wait(n) ?? later.wait(n), init: [exposeReplayer, pumpFrames] })
  try {
    const fromMs = await seekPaused(tab.page, opensMs - LEAD_MS, d.timeline.duration_ms) // it reads chunks 0 and 1
    await pickSpeed(tab.page, `${SPEED}×`)
    await tab.page.evaluate(() => window.holdFrames())
    const starts = await tab.page.evaluate(() => window.starts.length)
    await clickInPage(tab.page, "Play")
    await tab.page.waitForFunction((starts) => window.starts.length > starts, starts, { polling: 50, timeout: WAIT_MS })
    const since = await tab.page.evaluate(() => performance.now())
    await wallPast(tab.page, since, (changeMs + PAST_MS - fromMs) / SPEED)
    await tab.page.evaluate(() => window.stepFrame()) // rrweb builds the page and waits; playback waits for chunk 2
    await tab.page.waitForFunction((text) => document.body.textContent.includes(text), WAITING, { polling: 50, timeout: WAIT_MS })
    // the timeline's key moves the playhead on, into chunk 2, which reads chunk 3 too: chunk 2 comes, chunk 3 doesn't
    const read = await tab.page.evaluate(() => window.chunks_read)
    await tab.page.evaluate(() => document.querySelector("[role=slider]").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })))
    second.release()
    await tab.page.waitForFunction((read) => window.chunks_read > read, read, { polling: 50, timeout: WAIT_MS })
    await tab.page.evaluate(() => window.stepFrame())
    assert.equal(await marked(tab.page), null, "the page stays as it was while the jump reads its chunks: rrweb drew nothing by itself")
  } finally {
    later.release()
    await tab.close()
  }
})
