// Runs cake.js's frame checks (agentcake/static/src/automation.js) on their own in Node, on a page whose history counts
// writes and whose errors keep their stacks as each browser engine's do; prints what happened as JSON for
// tests/browser/test_frames_logic.py. As measured on 2026-12-18 (Playwright 1.64.1's WebKit 27.2, Firefox 157 and
// Chromium 149; Google Chrome and Edge 159):
//   WebKit    a page and its frames share 100 writes in 10 s; one more throws a SecurityError
//   Blink     each frame has 200 writes in 10 s of its own; one more does nothing, without an error. Its V8 asks
//             Error.prepareStackTrace for an error's stack and writes a built-in function's source on one line; the
//             other two do neither. From Chrome 102 on a write within the limit fires "navigate" first, and goes no
//             further when that is cancelled, but not in a frame's first document; loading another is one write
//   Gecko     as Blink, each frame has 200 writes in 10 s of its own; one more does nothing but a line in the console
//   node tests/browser/frames_logic.mjs
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import vm from 'node:vm'

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const CFG = JSON.parse(readFileSync(path.join(repo, 'agentcake', 'data', 'cakejs.json'), 'utf8')).script
const SOURCE = readFileSync(path.join(repo, 'agentcake', 'static', 'src', 'automation.js'), 'utf8')
const SHARED = 100, OWN = 200
const WINDOW_MS = 10000 // Chrome counts for so long, from the frame's making on (its navigation_rate_limiter.cc)
const LOAD_MS = 30, SLOW_LOAD_MS = WINDOW_MS - 50, PAUSE_MS = WINDOW_MS + 1000
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit'
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko)'
const ANDROID = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36'
const CHROME = `${MAC}/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36`
const BROWSERS = {
  'Safari on an iPhone': ['webkit', `${IPHONE} Version/26.0 Mobile/15E148 Safari/604.1`],
  'Chrome on an iPhone': ['webkit', `${IPHONE} CriOS/149.0.7827.55 Mobile/15E148 Safari/604.1`],
  'Safari on a Mac': ['webkit', `${MAC}/605.1.15 (KHTML, like Gecko) Version/26.0 Safari/605.1.15`],
  'Safari that says it is Chrome': ['webkit', CHROME],
  'a Safari to come that asks Error.prepareStackTrace': ['webkit asks', CHROME],
  'a Safari to come that writes functions as V8 does': ['webkit one line', CHROME],
  Firefox: ['gecko', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:157.0) Gecko/20100101 Firefox/157.0'],
  Chrome: ['blink', CHROME],
  'Chrome on Android': ['blink', `${ANDROID} (KHTML, like Gecko) Chrome/149.0.0.0 Mobile Safari/537.36`],
  Edge: ['blink', `${CHROME} Edg/149.0.0.0`],
  'Chrome whose Error.prepareStackTrace a script has locked': ['locked blink', CHROME],
  'Chrome that says it is Safari on an iPhone': ['blink', `${IPHONE} Version/26.0 Mobile/15E148 Safari/604.1`],
  'Chrome without its limit, as Playwright starts it': ['unlimited blink', CHROME.replace('Chrome', 'HeadlessChrome')],
  'Chrome 101': ['old blink', CHROME.replace('149', '101')],
  'Chrome 101 without its limit': ['old unlimited blink', CHROME.replace('149', '101')],
  'Chrome whose frame loads so late that the count starts over': ['slow blink', CHROME],
  'Chrome on a computer that stops for a while between the writes': ['paused blink', CHROME],
  'Chrome 101 on a computer that stops for a while between the writes':
    ['old paused blink', CHROME.replace('149', '101')],
  'Chrome whose frame never loads': ['stuck blink', CHROME],
  'Chrome whose frame a script of the page takes out': ['taken blink', CHROME],
  'Chrome whose frame a script takes out between the writes': ['leaving blink', CHROME],
  'Chrome 101 whose frame a script takes out between the writes': ['old leaving blink', CHROME.replace('149', '101')]
}
const UNLIMITED = /unlimited|webkit/ // WebKit's own limit is the page's

/** Error and eval in a new window of the engine `kind`: V8's own for Blink, and for the others an Error whose stack is a
 * plain text that nothing is asked for and an eval whose source has line breaks. */
function realm(kind) {
  const v8 = vm.runInNewContext('({ Error, eval })')
  if (kind === 'locked blink') Object.defineProperty(v8.Error, 'prepareStackTrace', { writable: false })
  const other = { Error: class Error { stack = '@' }, eval: { toString: () => 'function eval() {\n    [native code]\n}' } }
  return { Error: kind.endsWith('blink') || kind.endsWith('asks') ? v8.Error : other.Error,
    eval: kind.endsWith('blink') || kind.endsWith('one line') ? v8.eval : other.eval }
}

/** Whether the browser `kind` lets one more write of `frame` through. */
function allows(kind, page, frame) {
  if (UNLIMITED.test(kind) || ++frame.used <= OWN) return true
  if (page.clock - frame.since <= WINDOW_MS) return false
  frame.since = page.clock
  frame.used = 1
  return true
}

/** A window's history in the browser `kind`; `page` has the time (clock), and counts the writes of the page and its
 * frames together, and those that reach the browser's own process (given). `frame`: how many of its writes its frame
 * has used up since when, what listens to "navigate" in it, and after how many a script of the page takes it out. */
function fakeHistory(kind, page, frame = { used: 0, since: 0, listening: [] }) {
  let current = null
  const inPage = () => {
    if (frame.used >= frame.leaves) throw Object.assign(new Error('not fully active'), { name: 'SecurityError' })
  }
  const history = { writes: 0, get state() { inPage(); return current } }
  history.pushState = history.replaceState = (state) => {
    inPage()
    if (kind.startsWith('webkit') && page.writes >= SHARED) {
      throw Object.assign(new Error('more than 100 times per 10 seconds'), { name: 'SecurityError' })
    }
    history.writes++
    page.writes++
    if (kind.includes('paused') && page.writes === OWN - 50) page.clock += PAUSE_MS
    if (!allows(kind, page, frame)) return
    let goes = true
    for (const told of frame.listening) told({ preventDefault: () => { goes = false } })
    if (!goes) return
    current = state
    page.given++
  }
  return history
}

/** The window of a new hidden frame in the browser `kind`, and the one it has once location.replace() has loaded. */
function showWindow(kind, page, frame) {
  const used = { used: 0, since: page.clock, listening: [], leaves: kind.includes('leaving') ? OWN - 50 : Infinity }
  const parts = { Navigator: function () {}, ...realm(kind) }
  const window = { ...parts, history: fakeHistory(kind, page, used) }
  if (kind.endsWith('blink') && !kind.startsWith('old')) {
    window.navigation = { addEventListener: () => undefined } // fires nothing in the first document
    window.location = { replace: () => {
      if (kind.startsWith('stuck')) return
      page.later(() => {
        allows(kind, page, used)
        const navigation = { addEventListener: (type, fn) => type === 'navigate' && used.listening.push(fn) }
        const loaded = { ...parts, navigation, history: fakeHistory(kind, page, used) }
        frame.contentWindow = kind.startsWith('taken') ? null : loaded
        frame.loaded()
      }, kind.startsWith('slow') ? SLOW_LOAD_MS : LOAD_MS)
    } }
  }
  frame.contentWindow = window
}

/** The frame checks in the browser `kind` with this user agent: their record, the writes in their frame, and what came
 * of the page's own route change right after them. */
function run(kind, userAgent) {
  const waiting = [], later = (fn, ms) => waiting.push({ fn, at: page.clock + ms })
  const page = { writes: 0, given: 0, clock: 0, later }, own = fakeHistory(kind, page), frames = []
  const body = { appendChild: (frame) => showWindow(kind, page, frame) }
  const document = { body, createElement: () => {
    const frame = { style: {}, setAttribute: () => undefined, remove: () => { frame.removed = true } }
    frame.loaded = () => undefined
    frames.push(frame)
    return frame
  } }
  const C = {
    now: () => 1, round: Math.round, push: () => undefined, own: (node, name) => node[name], onStop: () => undefined,
    listen: (frame, type, fn) => { if (type === 'load') frame.loaded = fn }, later
  }
  const window = { Navigator: function () {} }
  const globals = { C, CFG, document, window, navigator: { userAgent }, performance: { now: () => page.clock } }
  new Function(...Object.keys(globals), SOURCE)(...Object.values(globals)) // eslint-disable-line no-new-func
  const records = [], thrown = []
  C.automation.frameChecks((record) => records.push(record))
  while (waiting.length) { // simulated time: what is due first goes first
    const next = waiting.sort((a, b) => a.at - b.at).shift()
    page.clock = Math.max(page.clock, next.at)
    try { next.fn() } catch (e) { thrown.push(String(e)) } // a timer's error goes to the page's own error handler
  }
  const { writes, given } = page
  let route = 'changed'
  try { own.pushState({ route: 1 }) } catch (e) { route = e.name }
  if (route === 'changed' && !own.state) route = 'ignored'
  return { record: records[0], records: records.length, thrown, route, writes, given, frames: frames.length,
    left: frames.filter((frame) => !frame.removed).length }
}

const report = {}
for (const [name, [kind, userAgent]] of Object.entries(BROWSERS)) report[name] = run(kind, userAgent)
process.stdout.write(JSON.stringify(report))
