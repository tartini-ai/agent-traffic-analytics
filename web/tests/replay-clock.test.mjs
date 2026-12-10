// The replay's clock in Chromium, against the built app and the recorded samples. Playback goes on through a stretch of
// chunks without events (a session recompressed after 14 days lists every 10-second window, empty ones too), also from
// a paused jump into it and after a change of speed there, and through a replay's tail, from its last event to the
// start of its last page, with what its last event changed (Play the moment a pause lands on that event too), and
// without building its page again, also paused and played on there and at its end; the page's own animations stop where
// the replay ends. The playhead moves at the speed chosen, and a page that opens in a frame that began late shows with
// the playhead at its moment; a change of speed keeps a mouse movement going, and the page in step with the playhead
// after a long frame (one rrweb took long to draw, or one that began late, too), right after a chunk set rrweb going
// again, while rrweb has nothing to draw after a jump into a movement, and right after a chunk woke rrweb's timer with
// a movement under way; a chunk that comes as a movement ends keeps it going, and a replay that ends in one is drawn to
// its end. No frame is drawn for the replay while it is paused or ended.
// What the replay's frame shows against the playhead: replay-drawing.test.mjs; jumps, waits and failures:
// replay-moves.test.mjs; following the visitor across tabs: replay-follow.test.mjs.
// Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { sample, sessionSample, startApp } from "./app.mjs"
import {
  AGENT, CHECKOUT, CHECKOUT_TEXT, FULL_SNAPSHOT, KEY_STEP_MS, PAST_FINISH_MS, WAIT_MS, address, agentEndingInMove, ascending,
  clickInPage, countFrames, endingInPage, exposeReplayer, frameClock, framesWhileQuiet, holdBack, keysTo, noteBuilds, noteShown, open,
  pickSpeed, pickSpeedInPage, playThenAt, playThenHoldAt, playThenKeyAt, playThenPauseAt, playThenSpeedAt, pointerLeft, position,
  positions, press, pressKeyTo, pumpFrames, reached, realPast, seekPaused, settled, slowDrawAt, snapshotNode, speedAt, wallPast,
  withEmptyWindows,
} from "./player.mjs"

let app
before(async () => { app = await startApp() })
after(() => app?.close())

/** withEmptyWindows()'s session with a mouse movement over the product page in the first empty chunk, from 12.2 s to
 *  20 s: the pointer goes from (600, 400) to (750, 460). rrweb casts it at its first position. */
function withMoveInGap() {
  const windows = withEmptyWindows(), n = windows.empty[0], firstMs = 12200, moveMs = 20000
  const page = snapshotNode(sample(`replay/${AGENT}/1`), (node) => node.tagName === "body")
  const point = (x, y, atMs) => ({ x, y, id: page, timeOffset: atMs - moveMs })
  const move = { type: 3, timestamp: windows.d.replay.epoch_ms + moveMs, // rrweb IncrementalSnapshot, MouseMove: the batch ends at its timestamp
    data: { source: 1, positions: [point(600, 400, firstMs), point(650, 420, 12700), point(700, 440, 14000), point(750, 460, moveMs)] } }
  return { ...windows, firstMs, moveMs, chunk: (i, body) => (i === n ? { ...body, events: [move] } : windows.chunk(i, body)) }
}
const checkoutShown = (page) => page.frameLocator(".cake-replay iframe").getByText(CHECKOUT_TEXT).waitFor({ timeout: WAIT_MS })
/** When the AGENT session's checkout page opens (its last chunk's full snapshot), on the session's clock. */
const checkoutOpens = (d) => sample(`replay/${AGENT}/${d.replay.chunks.length - 1}`).events
  .find((e) => e.type === FULL_SNAPSHOT).timestamp - d.replay.epoch_ms

test("a paused jump into a stretch of empty chunks, then Play, plays on through it to the events after it", async () => {
  const { d, listed, empty, afterGapMs, detail, chunk } = withEmptyWindows()
  assert.equal(listed.length, d.replay.chunks.length, "the sample has a chunk in every window")
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    // inside the first empty window: the chunks read for it (that window and the next) hold no later event
    await seekPaused(tab.page, Math.round((listed[empty[0]].start_ms + listed[empty[0]].end_ms) / 2), d.timeline.duration_ms)
    await pickSpeed(tab.page, "4×")
    await press(tab.page, "Play")
    await reached(tab.page, afterGapMs, CHECKOUT)
    await checkoutShown(tab.page)
  } finally { await tab.close() }
})

test("playback goes on through a stretch of empty chunks to the events after it", async () => {
  const { d, listed, beforeGapMs, afterGapMs, detail, chunk } = withEmptyWindows()
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    await seekPaused(tab.page, beforeGapMs - 3000, d.timeline.duration_ms)
    assert.ok(beforeGapMs - 3000 > listed[1].start_ms, "playback starts in chunk 1, before its last event")
    await noteShown(tab.page)
    await pickSpeed(tab.page, "4×")
    await press(tab.page, "Play")
    await reached(tab.page, afterGapMs, CHECKOUT)
    await checkoutShown(tab.page)
    assert.ok(ascending(await positions(tab.page)), "the playhead never went back")
  } finally { await tab.close() }
})

/** From now on, the playhead around the moment the replay's frame first shows `text`, or first draws the pointer at
 *  `left` ("650px") (window.shown_between: its value before and when it showed), looked at each time it moves. rrweb
 *  draws a moment's events on the frame that moves the playhead past it: their moment lies between the two, however late
 *  that frame. */
const noteShownBetween = (page, { text = null, left = null }) => page.evaluate(([text, left]) => {
  const slider = document.querySelector("[role=slider]")
  const shows = () => (text !== null
    ? Boolean(document.querySelector(".cake-replay iframe")?.contentDocument?.body?.textContent.includes(text))
    : document.querySelector(".cake-replay .replayer-mouse")?.style.left === left)
  let before = Number(slider.getAttribute("aria-valuenow"))
  window.shown_between = null
  const observer = new MutationObserver(() => {
    const at = Number(slider.getAttribute("aria-valuenow"))
    if (!shows()) {
      before = at
      return
    }
    window.shown_between = [before, at]
    observer.disconnect()
  })
  observer.observe(slider, { attributes: true, attributeFilter: ["aria-valuenow"] })
}, [text, left])
/** The playhead before and when the frame first showed what noteShownBetween() looks for. */
async function shownBetween(page) {
  await page.waitForFunction(() => window.shown_between !== null, null, { polling: 50, timeout: WAIT_MS }) // frames may be held
  return page.evaluate(() => window.shown_between)
}
/** Whether a moment lies between two values of the playhead, give or take `slackMs`. */
const between = ([before, at], ms, slackMs) => before <= ms + slackMs && at >= ms - slackMs
/** The page and the playhead read the clock at slightly different moments of a frame. */
const STEP_SLACK_MS = 100
/** A frame this long (a busy page, or a costly one to draw) at 4×, slowed to 1× after it, would leave a clock that
 *  counted it at the wrong speed 1.2 s away from the page. */
const LONG_FRAME_MS = 400

test("a change of speed in a stretch of empty chunks keeps the recorded page in step with the playhead", async () => {
  // rrweb's timer stands still where it has nothing to cast; woken by the next chunk's events, it would count all the
  // time since at the new speed and draw the checkout seconds before the playhead gets there
  const { d, listed, empty, afterGapMs, detail, chunk } = withEmptyWindows()
  const SLOW_MS = 2000 // of playback at 1× before the change
  const SLACK_MS = 1000 // a few frames at 4× between the frame showing the page and the playhead saying where it is
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    const from = await seekPaused(tab.page, listed[empty[0]].start_ms + 200, d.timeline.duration_ms)
    await noteShownBetween(tab.page, { text: CHECKOUT_TEXT })
    await press(tab.page, "Play")
    await reached(tab.page, from + SLOW_MS)
    await pickSpeed(tab.page, "4×")
    const shown = await shownBetween(tab.page)
    assert.ok(between(shown, afterGapMs, SLACK_MS),
      `the checkout showed with the playhead going from ${shown.join(" to ")} ms; its events start at ${afterGapMs} ms`)
  } finally { await tab.close() }
})

test("a change of speed after a long frame keeps the recorded page in step with the playhead", async () => {
  // rrweb's timer counts the time since its last frame at the speed it has at its next one: a clock that counted that
  // time at the old speed would leave the page drawn behind the playhead (here 400 ms at 4×, slowed to 1×: 1.2 s)
  const d = sessionSample(AGENT), checkoutMs = checkoutOpens(d)
  const tab = await open(app, AGENT)
  try {
    await seekPaused(tab.page, checkoutMs - 5000, d.timeline.duration_ms)
    await pickSpeed(tab.page, "4×")
    await noteShownBetween(tab.page, { text: CHECKOUT_TEXT })
    const changedAt = await playThenSpeedAt(tab.page, checkoutMs - 4000, "1×", LONG_FRAME_MS)
    const shown = await shownBetween(tab.page)
    assert.ok(shown[0] >= changedAt, `the checkout showed after the change of speed at ${changedAt} ms (${shown.join(" to ")} ms)`)
    assert.ok(between(shown, checkoutMs, STEP_SLACK_MS),
      `the checkout showed with the playhead going from ${shown.join(" to ")} ms; its page opens at ${checkoutMs} ms`)
  } finally { await tab.close() }
})

test("a change of speed after a frame rrweb took long to draw keeps the page in step with the playhead", async () => {
  // rrweb reads the time as its frame starts and draws all that is due then; a costly page makes that frame end late.
  // A clock that read the time once rrweb was done ran ahead of the page by that time at the old speed, and a change of
  // speed before the next frame left it ahead for good (here 400 ms at 4×, slowed to 1×: 1.2 s)
  const { d, cartMs, cartNextMs, detail, chunk } = agentMoveBeforeNextChunk()
  // the page's clock moves a frame at a time (frameClock): on a busy machine, a frame that came late drew the next
  // position too, before the speed could change
  const tab = await open(app, AGENT, { detail, chunk, init: [frameClock, pumpFrames, exposeReplayer] })
  try {
    await seekPaused(tab.page, cartMs - 1000, d.timeline.duration_ms)
    await pickSpeed(tab.page, "4×")
    await slowDrawAt(tab.page, "600px", LONG_FRAME_MS) // the movement's first position over the cart page; the frames stop after it
    await noteShownBetween(tab.page, { left: "650px" }) // its next one
    await press(tab.page, "Play")
    await tab.page.waitForFunction(() => window.drawn !== null, null, { polling: 50, timeout: WAIT_MS })
    const changed = await pickSpeedInPage(tab.page, "1×")
    assert.equal(changed.left, "600px", "the speed changed before rrweb drew the movement's next position")
    await tab.page.evaluate(() => window.releaseFrames())
    const shown = await shownBetween(tab.page)
    assert.ok(between(shown, cartNextMs, STEP_SLACK_MS),
      `the pointer moved on with the playhead going from ${shown.join(" to ")} ms; the movement gets there at ${cartNextMs} ms`)
  } finally { await tab.close() }
})

test("a page that opens in a frame that began late shows with the playhead at its moment", async () => {
  // a page busy when a frame is due runs it late: rrweb reads the time as it draws, and the clock read the time the
  // frame began, so the page showed what rrweb drew ahead of the playhead (here a frame 150 ms late at 4×: rrweb drew
  // 600 ms past the playhead, and the checkout, 400 ms ahead, showed at once)
  const d = sessionSample(AGENT), checkoutMs = checkoutOpens(d)
  const LATE_MS = 150, BEFORE_MS = 400 // the frame after the one that takes the playhead this close to the checkout is late
  const tab = await open(app, AGENT, { init: pumpFrames })
  try {
    await seekPaused(tab.page, checkoutMs - 5000, d.timeline.duration_ms)
    await pickSpeed(tab.page, "4×")
    await noteShownBetween(tab.page, { text: CHECKOUT_TEXT })
    await playThenAt(tab.page, checkoutMs - BEFORE_MS, { slowMs: LATE_MS }) // the frames stop after the late one
    const shown = await shownBetween(tab.page)
    assert.ok(between(shown, checkoutMs, STEP_SLACK_MS),
      `the checkout showed with the playhead going from ${shown.join(" to ")} ms; its page opens at ${checkoutMs} ms`)
  } finally { await tab.close() }
})

test("a change of speed after a frame that began late keeps the page in step with the playhead", async () => {
  // a page busy when a frame is due runs it late: rrweb, which reads the time as it draws, takes the replay that much
  // further at once, and the clock, which reads the time rrweb read, goes there too. A change of speed then goes on from
  // there; a clock left behind rrweb by that frame stayed behind the page for good (here 400 ms at 4×, slowed to 1×: 1.2 s)
  const d = sessionSample(AGENT), checkoutMs = checkoutOpens(d)
  const tab = await open(app, AGENT, { init: pumpFrames })
  try {
    await seekPaused(tab.page, checkoutMs - 5000, d.timeline.duration_ms)
    await pickSpeed(tab.page, "4×")
    await noteShownBetween(tab.page, { text: CHECKOUT_TEXT })
    await playThenAt(tab.page, checkoutMs - 4000, { slowMs: LONG_FRAME_MS }) // the frames stop after the late one
    const changed = await pickSpeedInPage(tab.page, "1×", CHECKOUT_TEXT)
    assert.equal(changed.shows, false, `the speed changed before the checkout showed (at ${changed.at} ms)`)
    await tab.page.evaluate(() => window.releaseFrames())
    const shown = await shownBetween(tab.page)
    assert.ok(between(shown, checkoutMs, STEP_SLACK_MS),
      `the checkout showed with the playhead going from ${shown.join(" to ")} ms; its page opens at ${checkoutMs} ms`)
  } finally { await tab.close() }
})

test("a change of speed right after a chunk set rrweb going again, before the next frame, keeps the page in step with the playhead", async () => {
  // rrweb, which cast all it had, plays on from the clock when a chunk comes, its timer counting from then. Here the
  // clock's last frame came a second before (a busy page): a change of speed counted from that frame left the clock
  // behind rrweb by that second times the change (at 4×, slowed to 1×: 3 s), and the checkout showed that much early
  const { d, listed, empty, detail, chunk } = withEmptyWindows()
  const last = listed.length - 1, checkoutMs = checkoutOpens(d), HELD_MS = 1000
  const held = holdBack((n) => n === last)
  const tab = await open(app, AGENT, { detail, chunk, wait: held.wait, init: pumpFrames })
  try {
    await seekPaused(tab.page, listed[empty[0]].start_ms + 200, d.timeline.duration_ms) // it reads the chunks before the last
    await pickSpeed(tab.page, "4×")
    await noteShownBetween(tab.page, { text: CHECKOUT_TEXT })
    // in the second empty chunk, past where playback asks for the last one, the frames stop
    const stopped = await playThenHoldAt(tab.page, listed[empty[1]].start_ms + 2000)
    await wallPast(tab.page, stopped.wall, HELD_MS)
    const read = await tab.page.evaluate(() => window.chunks_read)
    held.release()
    await tab.page.waitForFunction((read) => window.chunks_read > read, read, { polling: 50, timeout: WAIT_MS })
    await pickSpeedInPage(tab.page, "1×")
    await tab.page.evaluate(() => window.releaseFrames())
    const shown = await shownBetween(tab.page)
    assert.ok(between(shown, checkoutMs, STEP_SLACK_MS),
      `the checkout showed with the playhead going from ${shown.join(" to ")} ms; its page opens at ${checkoutMs} ms`)
  } finally { await tab.close() }
})

test("a change of speed while rrweb has nothing to draw, after a jump into a mouse movement, keeps the page in step with the playhead", async () => {
  // played on from inside a movement it already cast, rrweb skips the movement (the last event it cast): its timer stands
  // still, with nothing to cast, until an event added later wakes it, and then counts all the time it stood at the speed
  // it has then. Picked faster meanwhile, it drew the checkout early (here 1 s at 1×, then 4×: 3 s)
  const { d, detail, chunk, firstMs, moveMs } = withMoveInGap()
  const checkoutMs = checkoutOpens(d), SLOW_MS = 1000
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    await seekPaused(tab.page, firstMs - 700, d.timeline.duration_ms)
    await noteShownBetween(tab.page, { text: CHECKOUT_TEXT })
    // playing, once rrweb cast the movement, the timeline's key moves the playhead on, into the movement
    const { at } = await playThenKeyAt(tab.page, firstMs + 200, "ArrowRight")
    const landedMs = at + KEY_STEP_MS
    assert.ok(landedMs < moveMs, `the key moved the playhead into the movement (from ${at} ms)`)
    await speedAt(tab.page, landedMs + SLOW_MS, "4×") // once the jump landed and played on at 1× for a while
    const shown = await shownBetween(tab.page)
    assert.ok(between(shown, checkoutMs, STEP_SLACK_MS),
      `the checkout showed with the playhead going from ${shown.join(" to ")} ms; its page opens at ${checkoutMs} ms`)
  } finally { await tab.close() }
})

/** The AGENT session's first two chunks, then two of one mouse movement each over the product page: chunk 2's from
 *  12.2 s to 21 s, and chunk 3's from 18.6 s, under way as soon as rrweb has it once playback is in chunk 2 (listed from
 *  18.5 s: playback there asks for chunk 3), drawn at 600px, then on to 750px at 25 s. */
function withMovesAcrossChunks() {
  const d = sessionSample(AGENT), epoch = d.replay.epoch_ms, firstMs = 12200, secondMs = 18600, nextChunkMs = 18500
  const page = snapshotNode(sample(`replay/${AGENT}/1`), (node) => node.tagName === "body")
  const move = (ms, points) => ({ type: 3, timestamp: epoch + ms, // rrweb IncrementalSnapshot, MouseMove: the batch ends at its timestamp
    data: { source: 1, positions: points.map(([x, y, atMs]) => ({ x, y, id: page, timeOffset: atMs - ms })) } })
  const first = move(21000, [[500, 380, firstMs], [550, 390, 21000]])
  const second = move(25000, [[600, 400, secondMs], [650, 420, 22000], [700, 440, 23500], [750, 460, 25000]])
  const listed = [...d.replay.chunks.slice(0, 2), { start_ms: nextChunkMs, end_ms: 21000 }, { start_ms: 21500, end_ms: 25000 }]
  return { d, firstMs, nextChunkMs, detail: { ...d, replay: { ...d.replay, chunks: listed } },
    chunk: (n, body) => (n === 2 ? { ...body, events: [first] } : n === 3 ? { ...body, events: [second] } : body) }
}

test("a change of speed right after a chunk woke rrweb's timer keeps the mouse movement it brought going to its end", async () => {
  // played on from inside a movement it cast, rrweb skips it (the last event it cast): its timer stands, with nothing to
  // cast. A chunk with a movement under way wakes it, and rrweb then asks for its frame after the clock's: on that frame
  // the clock saw rrweb stand still, and a change of speed before the next one took it for standing and started it
  // again, which skips the new movement too, its first position drawn: the pointer stood there
  const { d, firstMs, nextChunkMs, detail, chunk } = withMovesAcrossChunks()
  const ON_MS = 1500 // of the page's clock after the key: playback goes on into chunk 2, and asks for chunk 3
  const held = holdBack((n) => n === 3)
  const tab = await open(app, AGENT, { detail, chunk, wait: held.wait, init: [pumpFrames, exposeReplayer] })
  try {
    await seekPaused(tab.page, firstMs - 700, d.timeline.duration_ms) // it reads up to chunk 2
    // playing, once rrweb cast chunk 2's movement, the frames stop and the timeline's key moves the playhead into it
    const { at, wall } = await playThenAt(tab.page, firstMs + 200, { hold: true, key: "ArrowRight" })
    assert.ok(at + KEY_STEP_MS < nextChunkMs, `the key moved the playhead to before chunk 2's start (from ${at} ms)`)
    await wallPast(tab.page, wall, ON_MS)
    await tab.page.evaluate(() => window.stepFrame()) // rrweb, with nothing to cast, stands from here; chunk 3 is asked for
    const read = await tab.page.evaluate(() => window.chunks_read)
    held.release()
    await tab.page.waitForFunction((read) => window.chunks_read > read, read, { polling: 50, timeout: WAIT_MS })
    await tab.page.evaluate(() => window.stepFrame()) // rrweb draws the new movement's first position
    const starts = await tab.page.evaluate(() => window.starts.length)
    const changed = await pickSpeedInPage(tab.page, "4×")
    assert.equal(changed.left, "600px", "the speed changed once rrweb drew the movement's first position")
    assert.equal(await tab.page.evaluate(() => window.starts.length), starts, "the change of speed left rrweb casting: it didn't start it again")
    await tab.page.evaluate(() => window.releaseFrames())
    const ended = await tab.page.waitForFunction(() => document.querySelector(".cake-replay .replayer-mouse")?.style.left === "750px",
      null, { timeout: WAIT_MS }).then(() => true, () => false)
    assert.equal(ended, true, `the pointer got to where the movement ends (left ${await pointerLeft(tab.page)})`)
  } finally { await tab.close() }
})

const pausedClass = (page) => page.evaluate(() =>
  document.querySelector(".cake-replay iframe").contentDocument.documentElement.classList.contains("rrweb-paused"))

test("the page's own animations stop where the replay ends, after a jump there and after playing to it", async () => {
  // rrweb pauses the recorded page's CSS animations with the class rrweb-paused (it drops the class while it plays)
  const { d, lastEventMs, endMs, detail } = endingInPage(AGENT, 1)
  const tab = await open(app, AGENT, { detail })
  try {
    await tab.page.locator("[data-pages] [data-page-row]").last().click() // a jump that plays from the end: it ends there
    await settled(tab.page)
    assert.equal(await position(tab.page), endMs)
    await tab.page.waitForFunction(() => document.querySelector(".cake-replay iframe").contentDocument.documentElement
      .classList.contains("rrweb-paused"), null, { timeout: WAIT_MS }).catch(() => {})
    assert.equal(await pausedClass(tab.page), true, "paused after a jump to the end")
    await seekPaused(tab.page, lastEventMs - 1500, d.timeline.duration_ms)
    await press(tab.page, "Play")
    await settled(tab.page)
    assert.equal(await position(tab.page), endMs)
    assert.equal(await pausedClass(tab.page), true, "paused after playing to the end")
  } finally { await tab.close() }
})

test("Play after a pause in a replay's tail plays the rest of it; Play at the end starts again from the beginning", async () => {
  // the tail: from the replay's last event to the start of its last page (3 s here: the events that showed it were lost)
  const { d, lastEventMs, endMs, detail } = endingInPage(AGENT, 3000)
  const tab = await open(app, AGENT, { detail })
  try {
    await seekPaused(tab.page, lastEventMs - 1000, d.timeline.duration_ms)
    const pausedAt = await playThenPauseAt(tab.page, lastEventMs + 1000)
    assert.ok(pausedAt < endMs, `paused in the tail (${pausedAt} ms)`)
    await settled(tab.page)
    await noteShown(tab.page)
    await press(tab.page, "Play")
    await settled(tab.page)
    assert.equal(await position(tab.page), endMs, "it played the rest of the tail")
    assert.match(await address(tab.page), /\/demo\/thanks$/)
    assert.ok((await positions(tab.page)).every((at) => at >= pausedAt), "it went on from the pause")
    await noteShown(tab.page)
    await press(tab.page, "Play")
    await tab.page.waitForFunction(() => window.shown.length > 0, null, { timeout: WAIT_MS })
    assert.ok((await positions(tab.page))[0] < lastEventMs - 1000, "Play at the end starts from the beginning")
  } finally { await tab.close() }
})

/** The AGENT session whose replay ends in a change of the checkout page's text to LATE_TEXT at 45 s, a moment the
 *  timeline's keys stand at, and has a tail: its last page starts 2 s later (the events that showed it were lost). */
const LATE_TEXT = "Delivery confirmed"
const TEXT_NODE = 3 // rrweb's NodeType of a text node in a full snapshot
function agentEndingInChange() {
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1, changeMs = 9 * KEY_STEP_MS, endMs = changeMs + 2000
  const legend = snapshotNode(sample(`replay/${AGENT}/${last}`), (node) => node.type === TEXT_NODE && node.textContent === CHECKOUT_TEXT)
  const change = { type: 3, timestamp: d.replay.epoch_ms + changeMs, // rrweb IncrementalSnapshot, Mutation: a text changes
    data: { source: 0, texts: [{ id: legend, value: LATE_TEXT }], attributes: [], removes: [], adds: [] } }
  const pages = [...d.pages, { path: "/demo/thanks", at_ms: endMs, duration_ms: 1000, actions: 0, who: "agent" }]
  const listed = d.replay.chunks.map((c, n) => (n === last ? { ...c, end_ms: changeMs } : c))
  return { d, changeMs, endMs, detail: { ...d, pages, replay: { ...d.replay, chunks: listed } },
    chunk: (n, body) => (n === last ? { ...body, events: [...body.events, change] } : body) }
}

test("Play the moment a pause lands on the replay's last event plays its tail with what that event changed", async () => {
  // the pause casts the event and sets off rrweb's finish 50 ms later; Play from that very moment builds the page anew
  // and leaves the event to rrweb's next frame. The finish came first (here no frame comes in between) and dropped it,
  // and rrweb's time, standing where it started, the event's moment, said it was cast: the tail played without it
  const { d, changeMs, endMs, detail, chunk } = agentEndingInChange()
  assert.ok(endMs <= d.timeline.duration_ms, "the tail ends inside the session")
  // the page's clock moves a frame at a time (frameClock): the frame after the finish comes inside the tail however busy
  // the machine is; rrweb's finish, a timer, comes on the machine's clock
  const tab = await open(app, AGENT, { detail, chunk, init: [frameClock, pumpFrames] })
  try {
    await keysTo(tab.page, changeMs - KEY_STEP_MS)
    await settled(tab.page)
    await tab.page.evaluate(([text, waitMs]) => { // once the pause shows the change, the frames stop and Play is pressed
      const doc = document.querySelector(".cake-replay iframe").contentDocument
      window.pressed = new Promise((done, fail) => {
        const observer = new MutationObserver(() => {
          if (!doc.body.textContent.includes(text)) return
          observer.disconnect()
          window.holdFrames()
          document.querySelector('button[aria-label="Play"]').click()
          done({ at: performance.now(), real: window.realNow() })
        })
        observer.observe(doc, { subtree: true, childList: true, characterData: true })
        setTimeout(() => { observer.disconnect(); fail(new Error("the pause never showed the change")) }, waitMs)
      })
    }, [LATE_TEXT, WAIT_MS])
    await pressKeyTo(tab.page, "ArrowRight", changeMs)
    await realPast(tab.page, (await tab.page.evaluate(() => window.pressed)).real, PAST_FINISH_MS) // rrweb's finish came
    // one frame, past the finish and inside the tail (at 1×, the clock gets to its end 2 s after Play): what it shows
    const seen = await tab.page.evaluate(async (text) => {
      await window.stepFrame()
      return { afterMs: performance.now() - (await window.pressed).at,
        shows: document.querySelector(".cake-replay iframe").contentDocument.body.textContent.includes(text) }
    }, LATE_TEXT)
    assert.ok(seen.afterMs < endMs - changeMs, `the frame came inside the tail (${Math.round(seen.afterMs)} ms after Play)`)
    assert.equal(seen.shows, true, "the page shows the change in the tail")
  } finally { await tab.close() }
})

test("playing through a replay's tail, pausing and playing there and reaching its end leave its page as it is: rrweb doesn't build it again", async () => {
  // rrweb's finish, 50 ms after its last event, forgets the last event it cast: started again or paused at a moment
  // from then on, it would build the page anew from its last full snapshot (and its own animations start over). In the
  // tail the page already shows every event: it stops and goes on as it is.
  const { d, lastEventMs, endMs, detail } = endingInPage(AGENT, 3000)
  const tab = await open(app, AGENT, { detail })
  try {
    await seekPaused(tab.page, lastEventMs - 1000, d.timeline.duration_ms)
    await noteBuilds(tab.page)
    await playThenPauseAt(tab.page, lastEventMs + 1000) // past the finish rrweb sets off at the last event
    await settled(tab.page)
    await press(tab.page, "Play")
    await settled(tab.page)
    assert.equal(await position(tab.page), endMs, "it played to the end")
    const builds = await tab.page.evaluate(() => window.builds)
    assert.deepEqual(builds, [], `the page was built again with the playhead at ${builds.join(", ")} ms`)
  } finally { await tab.close() }
})

/** The playhead's value at each change, with the page's clock (window.samples: [performance.now(), value]). */
const noteSamples = (page) => page.evaluate(() => {
  const slider = document.querySelector("[role=slider]")
  window.samples = []
  new MutationObserver(() => window.samples.push([performance.now(), Number(slider.getAttribute("aria-valuenow"))]))
    .observe(slider, { attributes: true, attributeFilter: ["aria-valuenow"] })
})
/** Waits until the samples span `ms` of the page's clock after `since`. */
const sampledFor = (page, since, ms) => page.waitForFunction(([since, ms]) => window.samples.some(([t]) => t - since >= ms),
  [since, ms], { timeout: WAIT_MS, polling: 100 })
const MIN_SAMPLES = 8 // a fit on fewer says little about a speed
/** The playhead's speed between two moments of the page's clock: a least-squares slope of value over time. */
function rate(samples, from, to) {
  const inside = samples.filter(([t]) => t >= from && t <= to)
  assert.ok(inside.length >= MIN_SAMPLES, `${inside.length} values of the playhead in ${Math.round(to - from)} ms`)
  const n = inside.length, meanT = inside.reduce((s, [t]) => s + t, 0) / n, meanV = inside.reduce((s, [, v]) => s + v, 0) / n
  const covariance = inside.reduce((s, [t, v]) => s + (t - meanT) * (v - meanV), 0)
  const variance = inside.reduce((s, [t]) => s + (t - meanT) ** 2, 0)
  return covariance / variance
}

test("the playhead moves at the speed chosen, before and after a change", async () => {
  const d = sessionSample(AGENT), SPAN_MS = 1200, SETTLE_MS = 200 // a change takes effect within a frame or two
  // the page's clock moves a frame at a time (frameClock): on a busy machine, frames came too far apart for a fit
  const tab = await open(app, AGENT, { init: [frameClock, pumpFrames] })
  try {
    await seekPaused(tab.page, d.replay.chunks[1].start_ms + 400, d.timeline.duration_ms)
    await noteSamples(tab.page)
    const started = await tab.page.evaluate(() => { document.querySelector('button[aria-label="Play"]').click(); return performance.now() })
    await sampledFor(tab.page, started, SETTLE_MS + SPAN_MS)
    const changed = await tab.page.evaluate(() => {
      [...document.querySelectorAll('[aria-label="Playback speed"] button')].find((b) => b.textContent === "4×").click()
      return performance.now()
    })
    await sampledFor(tab.page, changed, SETTLE_MS + SPAN_MS)
    await press(tab.page, "Pause")
    const samples = await tab.page.evaluate(() => window.samples)
    const one = rate(samples, started + SETTLE_MS, changed), four = rate(samples, changed + SETTLE_MS, changed + SETTLE_MS + SPAN_MS)
    assert.ok(one > 0.75 && one < 1.25, `at 1× the playhead moved ${one.toFixed(2)} ms a millisecond`)
    assert.ok(four > 3 && four < 5, `at 4× the playhead moved ${four.toFixed(2)} ms a millisecond`)
  } finally { await tab.close() }
})

test("no frame is drawn for the replay while it is paused or after its end", async () => {
  const d = sessionSample(AGENT), lastChunk = d.replay.chunks.length - 1
  const lastEventMs = sample(`replay/${AGENT}/${lastChunk}`).events.at(-1).timestamp - d.replay.epoch_ms
  const tab = await open(app, AGENT, { init: countFrames })
  try {
    await seekPaused(tab.page, d.replay.chunks[1].start_ms + 400, d.timeline.duration_ms)
    await tab.page.mouse.move(1, 1) // off the timeline: a tooltip opening asks for frames too
    await playThenPauseAt(tab.page, d.replay.chunks[1].start_ms + 1400)
    await settled(tab.page)
    assert.equal(await framesWhileQuiet(tab.page), 0, "paused")
    await seekPaused(tab.page, lastEventMs - 1000, d.timeline.duration_ms)
    await tab.page.mouse.move(1, 1)
    await clickInPage(tab.page, "Play")
    await settled(tab.page)
    assert.equal(await position(tab.page), lastEventMs, "it played to the end")
    assert.equal(await framesWhileQuiet(tab.page), 0, "ended")
  } finally { await tab.close() }
})


test("a change of speed during a mouse movement keeps the pointer going to where the movement ends", async () => {
  // rrweb draws a movement's positions one by one on its timer: started again from the moment, it would drop the rest
  const { d, lastEventMs, moveMs, detail, chunk } = agentEndingInMove()
  const tab = await open(app, AGENT, { detail, chunk })
  try {
    await seekPaused(tab.page, lastEventMs - 500, d.timeline.duration_ms)
    const changedAt = await playThenSpeedAt(tab.page, moveMs - 700, "2×")
    assert.ok(changedAt < moveMs, `the speed changed during the movement (${changedAt} ms; it ends at ${moveMs} ms)`)
    const ended = await tab.page.waitForFunction(() => document.querySelector(".cake-replay .replayer-mouse")?.style.left === "750px",
      null, { timeout: WAIT_MS }).then(() => true, () => false)
    assert.equal(ended, true, `the pointer got to where the movement ends (left ${await pointerLeft(tab.page)})`)
  } finally { await tab.close() }
})

/** From now on, on the first frame the playhead shows `ms` or later, the page's frames stop for `heldMs` (open() with
 *  init: pumpFrames): the clock goes on without them, as on a busy or hidden page. */
const holdFramesAt = (page, ms, heldMs) => page.evaluate(([ms, heldMs]) => {
  const slider = document.querySelector("[role=slider]")
  const observer = new MutationObserver(() => {
    if (Number(slider.getAttribute("aria-valuenow")) < ms) return
    observer.disconnect()
    window.holdFrames()
    setTimeout(() => window.releaseFrames(), heldMs)
  })
  observer.observe(slider, { attributes: true, attributeFilter: ["aria-valuenow"] })
}, [ms, heldMs])

test("playing to the end of a replay that ends in a mouse movement draws the movement to its end, also after a chunk came late", async () => {
  // a chunk that comes after rrweb cast all it had sets rrweb going again from the clock: its frames then came after the
  // clock's, and on the frame that ends the replay the clock stopped rrweb before it drew the movement's last position
  // (rrweb then skips the movement: the last event it cast). The chunk comes here while the page's frames stop (no frame
  // of the clock gets to its start, to wait for it there), and they stop again just before the end, as on a busy page,
  // so the frame they go on with is the one that ends it.
  const { d, moveMs, detail, chunk } = agentEndingInMove()
  const last = d.replay.chunks.length - 1, SPEED = 2, HELD_MS = 300
  const held = holdBack((n) => n === last)
  const tab = await open(app, AGENT, { detail, chunk, wait: held.wait, init: pumpFrames })
  try {
    await seekPaused(tab.page, d.replay.chunks[last - 1].start_ms - 1000, d.timeline.duration_ms) // it reads up to the chunk before
    await pickSpeed(tab.page, `${SPEED}×`)
    await press(tab.page, "Play")
    await reached(tab.page, d.replay.chunks[last - 1].end_ms + 500) // rrweb cast that chunk's last event and stopped
    await holdFramesAt(tab.page, moveMs - 250, HELD_MS) // between the movement's last two positions
    await tab.page.evaluate(() => window.holdFrames())
    const read = await tab.page.evaluate(() => window.chunks_read)
    held.release()
    await tab.page.waitForFunction((read) => window.chunks_read > read, read, { polling: 50, timeout: WAIT_MS })
    await tab.page.evaluate(() => window.releaseFrames())
    await settled(tab.page)
    assert.equal(await position(tab.page), moveMs, "it played to the end")
    assert.equal(await pointerLeft(tab.page), "750px", "the pointer got to where the movement ends")
  } finally { await tab.close() }
})

/** From now on, each place the replay's pointer is drawn at, in order (window.lefts, from where it is now), several in
 *  one frame too: each change of its style keeps the style before it. */
const notePointer = (page) => page.evaluate(() => {
  const mouse = document.querySelector(".cake-replay .replayer-mouse")
  const leftOf = (style) => /(?:^|;)\s*left:\s*([^;]+)/.exec(style ?? "")?.[1].trim() ?? null
  window.lefts = [mouse.style.left]
  new MutationObserver((records) => {
    // the style after each change: the next change's style before it, and the element's own after the last
    for (const style of [...records.slice(1).map((record) => record.oldValue), mouse.getAttribute("style")]) {
      const left = leftOf(style)
      if (left !== window.lefts.at(-1)) window.lefts.push(left)
    }
  }).observe(mouse, { attributes: true, attributeFilter: ["style"], attributeOldValue: true })
})

/** The AGENT session with a mouse movement from 24.1 s, over the product page, then over the cart page (chunk 3's, from
 *  30.1 s) after that chunk's last event, ending at 36 s, a second before chunk 4 starts: the pointer goes from (600, 400)
 *  at 30.2 s (cartMs) to (650, 420) at 30.7 s (cartNextMs), (700, 440) at 32 s, and on to (750, 460) at the movement's
 *  end. Cast last, rrweb sets off a finish as it casts the movement, at its first position, for 50 ms plus the
 *  movement's length later (11.95 s, in the page's time): long after the tests need it to wait. */
function agentMoveBeforeNextChunk() {
  const d = sessionSample(AGENT), n = 3, firstMs = 24100, cartMs = 30200, cartNextMs = 30700, lastButOneMs = 32000, moveMs = 36000
  const body = (i) => snapshotNode(sample(`replay/${AGENT}/${i}`), (node) => node.tagName === "body")
  const product = body(1), cart = body(n)
  const point = (x, y, atMs, page = cart) => ({ x, y, id: page, timeOffset: atMs - moveMs })
  const move = { type: 3, timestamp: d.replay.epoch_ms + moveMs, // rrweb IncrementalSnapshot, MouseMove: the batch ends at its timestamp
    data: { source: 1, positions: [point(550, 380, firstMs, product), point(600, 400, cartMs), point(650, 420, cartNextMs),
      point(700, 440, lastButOneMs), point(750, 460, moveMs)] } }
  const listed = d.replay.chunks.map((c, i) => (i === n ? { ...c, end_ms: moveMs } : c))
  return { d, n, moveMs, lastButOneMs, cartMs, cartNextMs, detail: { ...d, replay: { ...d.replay, chunks: listed } },
    chunk: (i, chunk) => (i === n ? { ...chunk, events: [...chunk.events, move] } : chunk) }
}

test("a chunk that comes as a mouse movement ends, before its last position is drawn, keeps the pointer going there", async () => {
  // rrweb draws a movement's positions on its frames. Here the chunk after the movement comes once the clock is past the
  // movement's end and before rrweb's next frame: started again from the clock then, rrweb would drop the last position
  // and skip the movement (the last event it cast), and the pointer would stand short of its end until it moves again
  const { d, n, moveMs, lastButOneMs, detail, chunk } = agentMoveBeforeNextChunk()
  const SPEED = 2, PAST_MS = 400 // PAST_MS: how far past the movement's end the clock is when the chunk comes
  const held = holdBack((i) => i === n + 1)
  const tab = await open(app, AGENT, { detail, chunk, wait: held.wait, init: pumpFrames })
  try {
    await seekPaused(tab.page, d.replay.chunks[n].start_ms - 1000, d.timeline.duration_ms) // it reads up to chunk n
    await pickSpeed(tab.page, `${SPEED}×`)
    await notePointer(tab.page) // each place it is drawn at from now on, also where a finish of rrweb's would draw it
    // the frames stop between the movement's last two positions (4 s apart: 2 s at 2×)
    const stopped = await playThenHoldAt(tab.page, lastButOneMs + PAST_MS)
    assert.equal(stopped.left, "700px", `the frames stopped before the movement's end (at ${stopped.at} ms)`)
    // the clock goes on without frames; once it is past the movement's end, the next chunk comes
    await wallPast(tab.page, stopped.wall, (moveMs + PAST_MS - stopped.at) / SPEED)
    const read = await tab.page.evaluate(() => window.chunks_read)
    held.release()
    await tab.page.waitForFunction((read) => window.chunks_read > read, read, { polling: 50, timeout: WAIT_MS })
    await tab.page.evaluate(() => window.releaseFrames())
    await tab.page.waitForFunction(() => window.lefts.at(-1) !== "700px", null, { polling: 50, timeout: WAIT_MS }).catch(() => {})
    const lefts = await tab.page.evaluate(() => window.lefts), from = lefts.lastIndexOf("700px")
    assert.deepEqual(lefts.slice(from, from + 2), ["700px", "750px"], `the pointer went on to where the movement ends (${lefts.join(", ")})`)
  } finally { await tab.close() }
})
