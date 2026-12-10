// The session page's replay player in Chromium, for the replay tests (replay-clock, replay-drawing, replay-moves,
// replay-follow, replay-pinned): a session opened with its replay's chunks changed, held back or failing, or its frames
// held, stepped or slowed; moves of the playhead with the timeline, its keys, the play button and the tab menu; until
// when a page has done all that a move does, or comes to show what it should; and what the playhead and the stage
// showed on the way.
import { openTab, sample, sessionSample } from "./app.mjs"

export const WAIT_MS = 15000
export const KEY_STEP_MS = 5000 // timeline.tsx: an arrow key moves the playhead this much
const QUIET_MS = 1000 // a page whose replay changed nothing for this long has done all it does
/** The stage's badge while playback waits for a chunk (words.ts replayWaiting). */
export const WAITING = "Loading the next part…"
export const META = 4, FULL_SNAPSHOT = 2 // rrweb's EventType: a page opens with a Meta event and its full snapshot

/** The sample session of one tab the replay tests play: 48 s of an agent, five chunks, one in each 10-second window. */
export const AGENT = "6e0f-13"
export const CHECKOUT = "/demo/checkout" // the page of the AGENT session's last chunk
export const CHECKOUT_TEXT = "Shipping address"
/** The sample session of two tabs; following the visitor: Tab 1 to 0:20, Tab 2 to 1:08, then Tab 1 again. */
export const TABS = "4c2d-71"
const CHUNK_MS = 10000 // storage.json's chunk_ms: the API lists a replay in windows of this much event time
/** Well past rrweb's finish, which comes 50 ms after it casts its last event. */
export const PAST_FINISH_MS = 200

export const position = (page) => page.getAttribute("[role=slider]", "aria-valuenow").then(Number)
export const address = (page) => page.locator("[data-address]").innerText()
export const stageTab = (page) => page.locator("[data-stage-tab]").innerText()
export const press = (page, name) => page.getByRole("button", { name }).click()
/** Clicks a button in the page itself: the pointer stays where it is (a tooltip that opens asks for frames too). */
export const clickInPage = (page, label) => page.evaluate((label) => document.querySelector(`button[aria-label="${label}"]`).click(), label)
export const pickSpeed = (page, label) => page.locator('[aria-label="Playback speed"]').getByText(label).click()
/** Where the replay's pointer is drawn (its style's left: "750px"). */
export const pointerLeft = (page) => page.evaluate(() => document.querySelector(".cake-replay .replayer-mouse")?.style.left ?? null)
/** Waits until the machine's clock in the page is `ms` past `since` (window.realNow(), open() with init: frameClock). */
export const realPast = (page, since, ms) => page.waitForFunction(([since, ms]) => window.realNow() - since >= ms, [since, ms],
  { polling: 50, timeout: WAIT_MS })
/** Waits until the page's clock is `ms` past `since` (performance.now()). */
export const wallPast = (page, since, ms) => page.waitForFunction(([since, ms]) => performance.now() - since >= ms, [since, ms],
  { polling: 50, timeout: WAIT_MS })

/** In the page, before its own scripts: the frames it asks for (window.frames_asked). */
export const countFrames = () => {
  const request = window.requestAnimationFrame.bind(window)
  window.frames_asked = 0
  window.requestAnimationFrame = (callback) => { window.frames_asked += 1; return request(callback) }
}
/** In the page, before its own scripts: how many replay chunks it asked for and has no answer to yet. */
const countChunksAway = () => {
  const fetch = window.fetch.bind(window)
  window.chunks_away = 0
  window.fetch = (input, init) => {
    if (!String(input).includes("/replay")) return fetch(input, init)
    window.chunks_away += 1
    return fetch(input, init).finally(() => { window.chunks_away -= 1 })
  }
}

/** In the page, before its own scripts: how many replay chunks it read the answer of (window.chunks_read). The page
 *  hands a chunk's events to the player in the same turn as it reads its answer (api.ts reads it as text). */
const countChunksRead = () => {
  const text = Response.prototype.text
  window.chunks_read = 0
  Response.prototype.text = function () {
    const read = text.call(this)
    return this.url.includes("/replay") ? read.then((body) => { window.chunks_read += 1; return body }) : read
  }
}
/** In the page, before its own scripts and before pumpFrames: the page's clock (performance.now(), which the player and
 *  rrweb's timer read) moves only with the frames pumpFrames runs, a frame's time each (60 a second), with a frame that
 *  begins late or a page busy in a frame taking it on that much more (window.slowFrame, slowDrawAt, actAt's busyMs), and
 *  with window.advanceClock(ms) while the frames stop. What a frame draws so depends on the replay alone, not on how long
 *  the machine takes between two frames: on a busy machine frames came so far apart that one drew two positions of a
 *  movement, and the playhead had too few values to tell a speed. Timers keep the machine's time (rrweb's finish, 50 ms
 *  after its last event, among them); window.realNow() reads it. */
export const frameClock = () => {
  const realNow = performance.now.bind(performance)
  let now = realNow()
  Object.defineProperty(performance, "now", { configurable: true, value: () => now })
  window.realNow = realNow
  window.pageClock = { frameMs: 1000 / 60, advance: (ms) => { now += ms } }
  window.advanceClock = (ms) => window.pageClock.advance(ms)
}

/** In the page, before its own scripts: the frames it asks for come from one loop of the browser's frames, which
 *  window.holdFrames() stops and window.releaseFrames() starts again, so a test sees what the page does between two of
 *  its frames, however long that is. window.stepFrame() runs one frame while they are stopped; window.slowFrame(ms)
 *  keeps the page busy for `ms` as the next frame starts, before its callbacks (as a page busy when the frame was due:
 *  they are given the time the frame started), and stops the frames after it. Each resolves once its frame ran. With
 *  frameClock, each frame takes the page's clock on by a frame's time, and window.busy(ms) by `ms` (else it keeps the page
 *  busy that long). */
export const pumpFrames = () => {
  const request = window.requestAnimationFrame.bind(window), clock = window.pageClock
  let asked = new Map(), due = new Map(), next = 1, held = false, step = null, slow = null
  window.requestAnimationFrame = (callback) => { asked.set(next, callback); return next++ }
  // as the browser's: a callback cancelled before its turn in this frame does not run (a Map skips what is deleted)
  window.cancelAnimationFrame = (id) => { asked.delete(id); due.delete(id) }
  window.busy = (ms) => {
    if (clock) return clock.advance(ms)
    const until = performance.now() + ms
    while (performance.now() < until) { /* the page busy */ }
  }
  const pump = (time) => {
    if (!held || step) {
      if (clock) clock.advance(clock.frameMs) // the frame starts a frame after the last one, on the page's clock
      const at = clock ? performance.now() : time // when the frame started, what its callbacks are given
      window.busy(slow?.ms ?? 0) // the page busy as the frame starts
      due = asked // the callbacks asked for before this frame, in the order asked (a frame asks for the next one)
      asked = new Map()
      for (const callback of due.values()) callback(at)
      if (slow) held = true
      for (const ran of [step, slow?.ran]) ran?.()
      step = slow = null
    }
    request(pump)
  }
  request(pump)
  window.holdFrames = () => { held = true }
  window.releaseFrames = () => { held = false }
  window.stepFrame = () => new Promise((ran) => { step = ran })
  window.slowFrame = (ms) => new Promise((ran) => { slow = { ms, ran } })
}

/** In the page, before its own scripts: rrweb's Replayer of the player last made (window.replayer), and the time of the
 *  last event it has each time it starts playing (window.starts: getMetaData().endTime, on the session's epoch).
 *  rrweb-player's script puts its module on window, where rrweb-player.ts reads its Player. */
export const exposeReplayer = () => {
  window.starts = []
  Object.defineProperty(window, "rrwebPlayer", {
    configurable: true,
    set(module) {
      const Player = new Proxy(module.Player, {
        construct(target, args) {
          const player = Reflect.construct(target, args)
          const replayer = (window.replayer = player.getReplayer())
          replayer.on("start", () => window.starts.push(replayer.getMetaData().endTime))
          return player
        },
      })
      Object.defineProperty(window, "rrwebPlayer", { configurable: true, writable: true, value: { ...module, Player } })
    },
  })
}

/** From now on, the frame in which rrweb first draws the replay's pointer at `left` ("700px") takes `busyMs` longer to
 *  draw, after rrweb read the time for it, as a frame with a costly page does; the page's frames stop after it (open()
 *  with init: [pumpFrames, exposeReplayer]). window.drawn: the page's clock when that frame's drawing was done. */
export const slowDrawAt = (page, left, busyMs) => page.evaluate(([left, busyMs]) => {
  const replayer = window.replayer, moveAndHover = replayer.moveAndHover // rrweb draws each pointer position with it
  window.drawn = null
  replayer.moveAndHover = function (...args) {
    moveAndHover.apply(this, args)
    if (window.drawn !== null || this.mouse.style.left !== left) return
    window.busy(busyMs) // rrweb draws a costly frame
    window.holdFrames()
    window.drawn = performance.now()
  }
}, [left, busyMs])

/** The session page in a fresh tab, once its stage is past loading. `detail` replaces the session's answer. A replay
 *  chunk's answer is `chunk(n, body, tabId)` of the sample's; it comes once `wait(n, tabId)` resolves, when that gives a
 *  promise, and is AgentCake's 503 when `fail(n, tabId)`. `init` (a script, or a list of them) runs in the page before
 *  its own scripts, given `initArg`. */
export async function open(app, id, { detail, chunk, wait, fail, init, initArg } = {}) {
  const tab = await openTab(app)
  await tab.page.addInitScript(countChunksAway)
  await tab.page.addInitScript(countChunksRead)
  for (const script of [init ?? []].flat()) await tab.page.addInitScript(script, initArg)
  if (detail) await tab.page.route(`**/api/session/${id}`, (route) => route.fulfill({ json: detail }))
  if (chunk || wait || fail) {
    await tab.page.route(`**/api/session/${id}/replay*`, async (route) => {
      const url = new URL(route.request().url())
      const n = Number(url.searchParams.get("chunk")), tabId = url.searchParams.get("tab")
      await wait?.(n, tabId)
      if (fail?.(n, tabId)) return route.fulfill({ status: 503, json: { error: "AgentCake is busy." } })
      const body = sample(`replay/${tabId ?? id}/${n}`)
      await route.fulfill({ json: chunk ? chunk(n, body, tabId) : body })
    })
  }
  await tab.page.goto(app.url(`#/sessions/${id}`))
  await tab.page.waitForSelector('[data-replay]:not([data-replay="loading"])', { timeout: WAIT_MS })
  return tab
}

/** open()'s wait: the chunks `held(n, tabId)` picks come once release() is called. */
export function holdBack(held) {
  let release
  const released = new Promise((resolve) => { release = resolve })
  return { wait: (n, tabId) => (held(n, tabId) ? released : undefined), release: () => release() }
}

/** Clicks the timeline at a session moment and waits until the playhead is there (to the timeline's pixel): that
 *  moment as the playhead shows it. */
export async function clickTimelineAt(page, ms, durationMs) {
  const bar = page.locator("[data-timeline-bar]").first()
  await bar.scrollIntoViewIfNeeded()
  const { x, y, width } = await bar.evaluate((el) => {
    const box = el.getBoundingClientRect()
    return { x: box.left + el.clientLeft, y: box.top + box.height / 2, width: el.clientWidth }
  })
  await page.mouse.click(x + (width * ms) / durationMs, y)
  await page.waitForFunction(([target, slack]) => Math.abs(Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) - target) <= slack,
    [ms, durationMs / width], { timeout: WAIT_MS })
  return position(page)
}

/** Until every chunk the page asked for came, the replay is not playing, and nothing it shows (address, playhead, play
 *  button) changed for QUIET_MS. */
export async function settled(page) {
  await page.evaluate(() => {
    const seen = (window.__quiet = { changed: performance.now() })
    const observer = new MutationObserver(() => { seen.changed = performance.now() })
    observer.observe(document.querySelector("[data-address]"), { characterData: true, childList: true, subtree: true })
    observer.observe(document.querySelector("[role=slider]"), { attributes: true, attributeFilter: ["aria-valuenow"] })
    observer.observe(document.querySelector('button[aria-label="Play"], button[aria-label="Pause"]'), { attributes: true, attributeFilter: ["aria-label"] })
  })
  await page.waitForFunction((quiet) => window.chunks_away === 0 && performance.now() - window.__quiet.changed > quiet &&
    document.querySelector('button[aria-label="Play"]') !== null, QUIET_MS, { timeout: WAIT_MS, polling: 100 })
}

/** A paused jump to a moment, until the page settled (every chunk it reads came, and rrweb drew the moment): that
 *  moment as the playhead shows it. */
export async function seekPaused(page, ms, durationMs) {
  const at = await clickTimelineAt(page, ms, durationMs)
  await settled(page)
  return at
}

/** From now on, each moment the playhead shows with the tab on the stage then (window.shown: [ms, tab or null]). */
export const noteShown = (page) => page.evaluate(() => {
  const slider = document.querySelector("[role=slider]")
  window.shown = []
  const note = () => {
    const at = Number(slider.getAttribute("aria-valuenow")), tab = document.querySelector("[data-stage-tab]")?.textContent ?? null
    const last = window.shown.at(-1)
    if (!last || last[0] !== at || last[1] !== tab) window.shown.push([at, tab])
  }
  new MutationObserver(note).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["aria-valuenow"] })
})
export const shown = (page) => page.evaluate(() => window.shown)
export const positions = (page) => page.evaluate(() => window.shown.map(([at]) => at))
/** Whether the moments a list holds never go back. */
export const ascending = (list) => list.every((at, i) => i === 0 || at >= list[i - 1])

const SPEED_BUTTONS = '[aria-label="Playback speed"] button'
/** Picks a speed ("1×") in the page itself, at once: no frame needs to come first (Playwright's own click waits for one).
 *  What the page showed as it did: the playhead, where the pointer was drawn, and whether the replay's frame showed
 *  `text`: { at, left, shows }. */
export const pickSpeedInPage = (page, label, text = null) => page.evaluate(([selector, label, text]) => {
  const shown = {
    at: Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")),
    left: document.querySelector(".cake-replay .replayer-mouse")?.style.left ?? null,
    shows: text !== null && Boolean(document.querySelector(".cake-replay iframe")?.contentDocument?.body?.textContent.includes(text)),
  }
  ;[...document.querySelectorAll(selector)].find((b) => b.textContent === label).click()
  return shown
}, [SPEED_BUTTONS, label, text])

/** Acts on the first frame the playhead shows `ms` or later, after pressing Play in the page when `play` (a test can so
 *  act inside a stretch of a few hundred milliseconds, however busy the machine), each step when asked, in this order:
 *  keeps the page busy for `busyMs` (a long frame: no frame comes in between), stops its frames when `hold` (open() with
 *  init: pumpFrames), presses `key` on the timeline and the first button `selector` picks (with the text `text`, when
 *  given), and has the next frame begin `slowMs` late (pumpFrames' slowFrame: the frames stop after it), done once it
 *  ran. The playhead, the page's clock and where the pointer was drawn then: { at, wall, left }. */
export const actAt = (page, ms, { play = false, busyMs = 0, hold = false, key = null, selector = null, text = null, slowMs = 0 } = {}) => page.evaluate(
  ([ms, play, busyMs, hold, key, selector, text, slowMs, waitMs]) => new Promise((done, fail) => {
    const slider = document.querySelector("[role=slider]")
    const observer = new MutationObserver(() => {
      const at = Number(slider.getAttribute("aria-valuenow"))
      if (at < ms) return
      observer.disconnect()
      if (window.busy) window.busy(busyMs) // a long task
      else for (const until = performance.now() + busyMs; performance.now() < until;) { /* a long task */ }
      if (hold) window.holdFrames()
      const left = document.querySelector(".cake-replay .replayer-mouse")?.style.left ?? null
      if (key !== null) slider.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }))
      if (selector !== null) {
        const button = [...document.querySelectorAll(selector)].find((b) => text === null || b.textContent === text)
        if (!button) return fail(new Error(`there was no ${selector} ${text ?? ""} when the playhead reached ${at} ms`))
        button.click()
      }
      const acted = { at, wall: performance.now(), left }
      if (slowMs > 0) window.slowFrame(slowMs).then(() => done(acted))
      else done(acted)
    })
    observer.observe(slider, { attributes: true, attributeFilter: ["aria-valuenow"] })
    if (play) document.querySelector('button[aria-label="Play"]').click()
    setTimeout(() => { observer.disconnect(); fail(new Error(`the playhead did not reach ${ms} ms`)) }, waitMs)
  }), [ms, play, busyMs, hold, key, selector, text, slowMs, WAIT_MS])
/** Presses Play in the page, then acts as actAt() once the playhead shows `ms` or later. */
export const playThenAt = (page, ms, steps) => actAt(page, ms, { ...steps, play: true })
/** Presses Play, then Pause once the playhead shows `ms` or later: the playhead then. */
export const playThenPauseAt = (page, ms) => playThenAt(page, ms, { selector: 'button[aria-label="Pause"]' }).then(({ at }) => at)
/** Presses Play, then picks a speed ("2×") once the playhead shows `ms` or later, after a long frame of `busyMs` when
 *  given: the playhead then. */
export const playThenSpeedAt = (page, ms, label, busyMs = 0) =>
  playThenAt(page, ms, { busyMs, selector: SPEED_BUTTONS, text: label }).then(({ at }) => at)
/** Picks a speed ("4×") once the playhead shows `ms` or later: the playhead then. */
export const speedAt = (page, ms, label) => actAt(page, ms, { selector: SPEED_BUTTONS, text: label }).then(({ at }) => at)
/** Presses Play, then stops the page's frames once the playhead shows `ms` or later (open() with init: pumpFrames). */
export const playThenHoldAt = (page, ms) => playThenAt(page, ms, { hold: true })
/** Presses Play, then a key on the timeline ("ArrowRight") once the playhead shows `ms` or later. */
export const playThenKeyAt = (page, ms, key) => playThenAt(page, ms, { key })

/** Waits until the playhead is at `ms` or later (and the address bar ends with `path`, when given). */
export const reached = (page, ms, path = "") => page.waitForFunction(([ms, path]) =>
  Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) >= ms &&
  document.querySelector("[data-address]")?.textContent.endsWith(path), [ms, path], { timeout: WAIT_MS })

/** Whether, within WAIT_MS, the playhead stands at `at`, the address bar ends with `path` and the frame's page shows `text`
 *  (each when given): the page shows a moment's page a little after its chunks came. */
export const comesToShow = (page, { at = null, path = null, text = null }) => page.waitForFunction(([at, path, text]) =>
  (at === null || Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")) === at) &&
  (path === null || Boolean(document.querySelector("[data-address]")?.textContent.endsWith(path))) &&
  (text === null || Boolean(document.querySelector(".cake-replay iframe")?.contentDocument?.body?.textContent.includes(text))),
  [at, path, text], { timeout: WAIT_MS }).then(() => true, () => false)

/** Presses a key on the timeline (Playwright focuses it first) and waits until the playhead stands at `ms`. */
export async function pressKeyTo(page, key, ms) {
  await page.locator("[role=slider]").press(key)
  await page.waitForFunction((ms) => document.querySelector("[role=slider]").getAttribute("aria-valuenow") === String(ms), ms, { timeout: WAIT_MS })
}
/** Moves the playhead with the keys to `ms`, a whole number of steps: Home, then one step at a time. The keys move it by
 *  whole steps from where it is, so this stands it exactly at a moment. */
export async function keysTo(page, ms) {
  await pressKeyTo(page, "Home", 0)
  for (let at = KEY_STEP_MS; at <= ms; at += KEY_STEP_MS) await pressKeyTo(page, "ArrowRight", at)
}

/** From now on, whether the stage said that playback waits for a chunk (window.waited). */
export const noteWaits = (page) => page.evaluate((text) => {
  window.waited = false
  new MutationObserver(() => { if (document.body.textContent.includes(text)) window.waited = true })
    .observe(document.body, { subtree: true, childList: true, characterData: true })
}, WAITING)

/** Picks what the replay shows in the tab menu: a tab ("Tab 2"), or "Follow the visitor". */
export async function pickTab(page, item) {
  await page.getByRole("combobox", { name: "Tab shown in the replay" }).click()
  await page.getByRole("option", { name: item, exact: true }).click()
}

/** Waits until the stage names this tab ("Tab 1") and its replay is ready. */
export async function tabShown(page, name) {
  await page.waitForFunction((want) => document.querySelector("[data-stage-tab]")?.textContent === want, name, { timeout: WAIT_MS })
  await page.waitForSelector('[data-replay="ready"]', { timeout: WAIT_MS })
}

/** The frames the page asked for in QUIET_MS from now (open() with init: countFrames). */
export async function framesWhileQuiet(page) {
  const [before, since] = await page.evaluate(() => [window.frames_asked, performance.now()])
  await page.waitForFunction(([since, quiet]) => performance.now() - since >= quiet, [since, QUIET_MS], { polling: 100 })
  return (await page.evaluate(() => window.frames_asked)) - before
}

/** The chunk's events with `event` among them in time order (after those of its own moment). */
export const withEvent = (body, event) => ({ ...body, events: [...body.events, event].sort((a, b) => a.timestamp - b.timestamp) })

/** The rrweb id of the first node `match` picks in the page the chunk's full snapshot records. */
export function snapshotNode(body, match) {
  const find = (node) => (match(node) ? node.id : (node.childNodes ?? []).reduce((found, child) => found ?? find(child), null))
  return find(body.events.find((event) => event.type === FULL_SNAPSHOT).data.node)
}

/** From now on, the playhead each time rrweb builds the replay's page anew (window.builds): a build gives the frame a new
 *  document element. Looked at on every frame. */
export const noteBuilds = (page) => page.evaluate(() => {
  const root = () => document.querySelector(".cake-replay iframe")?.contentDocument?.documentElement ?? null
  let seen = root()
  window.builds = []
  const look = () => {
    if (root() !== seen) {
      seen = root()
      window.builds.push(Number(document.querySelector("[role=slider]").getAttribute("aria-valuenow")))
    }
    requestAnimationFrame(look)
  }
  requestAnimationFrame(look)
})

/** The AGENT session as the API lists it once the night's recompression made one chunk of its whole stream: a chunk
 *  for each 10-second window between the first event and the last (agentcake/api/replay.py windows()), and chunks
 *  2 and 3 without events. Between chunk 1's last event and chunk 4's first nothing happens for about 25 s. */
export function withEmptyWindows() {
  const d = sessionSample(AGENT), { epoch_ms: epoch, chunks } = d.replay
  const first = chunks[0].start_ms, last = chunks.at(-1).end_ms
  const windowOf = (ms) => Math.floor((epoch + ms) / CHUNK_MS) * CHUNK_MS - epoch
  const listed = []
  for (let start = windowOf(first); start <= last; start += CHUNK_MS) {
    listed.push({ start_ms: Math.max(first, start), end_ms: Math.min(last, start + CHUNK_MS - 1) })
  }
  const empty = [2, 3]
  const afterGapMs = sample(`replay/${AGENT}/4`).events[0].timestamp - epoch
  const beforeGapMs = sample(`replay/${AGENT}/1`).events.at(-1).timestamp - epoch
  return {
    d, listed, empty, beforeGapMs, afterGapMs,
    detail: { ...d, replay: { ...d.replay, chunks: listed } },
    chunk: (n, body) => (empty.includes(n) ? { ...body, events: [] } : body),
  }
}

/** The AGENT session whose replay ends in a mouse movement of 900 ms, a second after its last event: the pointer goes
 *  from (600, 400) to (750, 460) over the checkout page, drawn at 600px, 650px, 700px and 750px from the left. With
 *  `leadMs`, the movement starts that much earlier, at (550, 380): rrweb casts it then, and sets off the finish its
 *  last event brings 50 ms plus the movement's length later, in the page's time. */
export function agentEndingInMove({ leadMs = 0 } = {}) {
  const d = sessionSample(AGENT), last = d.replay.chunks.length - 1, body = sample(`replay/${AGENT}/${last}`)
  const lastEventMs = body.events.at(-1).timestamp - d.replay.epoch_ms, moveMs = lastEventMs + 1000
  const page = snapshotNode(body, (node) => node.tagName === "body")
  const point = (x, y, timeOffset) => ({ x, y, id: page, timeOffset })
  const lead = leadMs > 0 ? [point(550, 380, -900 - leadMs)] : []
  const move = { type: 3, timestamp: d.replay.epoch_ms + moveMs, // rrweb IncrementalSnapshot, MouseMove: the batch ends at its timestamp
    data: { source: 1, positions: [...lead, point(600, 400, -900), point(650, 420, -600), point(700, 440, -300), point(750, 460, 0)] } }
  const listed = d.replay.chunks.map((c, n) => (n === last ? { ...c, end_ms: moveMs } : c))
  return { d, lastEventMs, moveMs, detail: { ...d, replay: { ...d.replay, chunks: listed } },
    chunk: (n, chunk) => (n === last ? { ...chunk, events: [...chunk.events, move] } : chunk) }
}

/** A session of one tab (`id`) with a last page that starts `afterMs` after its replay's last event: the replay's tail. */
export function endingInPage(id, afterMs) {
  const d = sessionSample(id), lastChunk = d.replay.chunks.length - 1
  const lastEventMs = sample(`replay/${id}/${lastChunk}`).events.at(-1).timestamp - d.replay.epoch_ms
  const pages = [...d.pages, { path: "/demo/thanks", at_ms: lastEventMs + afterMs, duration_ms: 1000, actions: 0, who: "agent" }]
  return { d, lastEventMs, endMs: lastEventMs + afterMs, detail: { ...d, pages } }
}

/** The TABS session where Tab 2's last page starts 3 s after its replay's last event (the events that showed it were
 *  lost), so Tab 2's replay has a tail of 3 s, and Follow's stretches are `stretches(d, lastMs)`. */
export function tab2WithTail(stretches = (d) => d.follow) {
  const d = sessionSample(TABS), lastMs = d.tabs[1].replay.chunks.at(-1).end_ms
  const pages = [...d.pages, { path: "/demo/thanks", at_ms: lastMs + 3000, duration_ms: 1000, actions: 0, who: "agent", tab: 2 }]
  return { d, lastMs, detail: { ...d, pages, follow: stretches(d, lastMs) } }
}

/** The events that open the page of a session's chunk n (its Meta event and full snapshot), moved to a session moment. */
export function pageOpening(id, n, ms) {
  const d = sessionSample(id)
  return sample(`replay/${id}/${n}`).events.filter((e) => e.type === META || e.type === FULL_SNAPSHOT)
    .map((e) => ({ ...e, timestamp: d.replay.epoch_ms + ms }))
}
