// Runs cake.js's SPA navigation (agentcake/static/src/navigation.js) with its real session, transport and startup
// parts (session.js, transport.js, cake_main.js) in Node, every other part a stand-in, and mocked location, fetch,
// setTimeout and clock; prints what happened as JSON for tests/browser/test_navigation_logic.py.
//   node tests/browser/navigation_logic.mjs
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const data = (name) => JSON.parse(readFileSync(path.join(repo, 'agentcake', 'data', name), 'utf8'))
const CFG = data('cakejs.json').script
CFG.privacy = data('privacy.json').page // the build adds it to CFG (cakejs.json "build" "data")
const part = (name) => readFileSync(path.join(repo, 'agentcake', 'static', 'src', name), 'utf8')
const SOURCES = ['session.js', 'navigation.js', 'transport.js', 'cake_main.js'].map(part)
const T0 = 1794518371300
const SITE_KEY = 'ck_nav_test'

/** A part this harness does not run: any property is another stand-in, any call does nothing. */
function standIn() {
  const kept = {}
  return new Proxy(function () {}, {
    get: (_, key) => (key in kept ? kept[key] : (kept[key] = standIn())),
    apply: () => undefined
  })
}

/** A Map behind C.store's or C.shared's interface. */
function fakeStore(map) {
  return {
    get: (key) => (map.has(key) ? map.get(key) : null),
    set: (key, value) => { map.set(key, value); return true },
    remove: (key) => { map.delete(key); return true }
  }
}

/** Starts cake.js on a page at `pathname` with mocked location, fetch, setTimeout and controllable clock. */
function makePage({ pathname = '/', search = '', compression = false } = {}) {
  const tab = new Map()
  const browser = new Map()
  const sent = []
  const faults = []
  const snapshots = []
  let clock = T0
  let ids = 0
  const base = {
    off: false,
    now: () => clock,
    round: (value) => value,
    randomId: () => `id${++ids}`,
    safe: (fn) => { try { return fn() } catch (e) { return String(e) } },
    fault: (where, error) => faults.push([where, String((error && error.message) || error)]),
    unsigned: (text) => text,
    unsignedPage: (text) => text,
    withoutSecrets: (text) => text,
    withoutOwnSecrets: (text) => text,
    own: (node, name) => (typeof node[name] === 'function' ? node[name].bind(node) : node[name]),
    store: fakeStore(tab),
    shared: fakeStore(browser),
    source: { fields: () => ({ rd: '', utm: {}, ck: [], lang: 'en-US', tzo: 0 }) },
    visitor: { id: () => 'vid1', hash: () => null, follow: () => null },
    replay: { start: () => undefined, snapshot: () => snapshots.push(clock) }
  }
  const C = new Proxy(base, { get: (target, key) => (key in target ? target[key] : (target[key] = standIn())) })
  const location = { origin: 'https://shop.example', pathname, search }
  const window = compression ? { CompressionStream: globalThis.CompressionStream } : {}
  const page = {
    TAG: { src: 'https://cake.example/cake.js', getAttribute: (name) => (name === CFG.attr.site ? SITE_KEY : null) },
    RUNTIME: {},
    BUILD: 'nav-test',
    STARTED: 0,
    window,
    document: { visibilityState: 'visible', hasFocus: () => true, prerendering: false },
    location,
    navigator: { userAgent: 'node', webdriver: false },
    performance: { timeOrigin: T0, now: () => clock - T0, getEntriesByType: () => [] },
    history: { length: 1 },
    setTimeout: () => 0,
    clearTimeout: () => undefined,
    fetch: (url, init) => {
      const text = new TextDecoder().decode(init.body)
      sent.push({ url, keepalive: init.keepalive, batch: JSON.parse(text) })
      return Promise.resolve({ ok: true, status: 204 })
    }
  }
  const names = ['C', 'CFG', ...Object.keys(page)]
  for (const source of SOURCES) {
    new Function(...names, source)(C, CFG, ...Object.values(page)) // eslint-disable-line no-new-func
  }
  C.flush('start') // send initial page record so each scenario begins with an empty buffer
  const initialSession = sent[0].batch.s
  const initialBrowserSession = sent[0].batch.bs
  sent.length = 0
  return {
    C,
    location,
    sent,
    faults,
    snapshots,
    initialSession,
    initialBrowserSession,
    setClock: (t) => { clock = t },
    getClock: () => clock
  }
}

const cases = {}

{ // 1. Silent SPA route change flushed by C.flush('timer')
  const p = makePage()
  p.setClock(T0 + 5000)
  p.location.pathname = '/pricing'
  const flushed = p.C.flush('timer')
  const second = p.C.flush('timer')
  cases.silent_flush = { flushed, second, batches: p.sent.map((s) => s.batch), faults: p.faults }
}

{ // 2. Query-string-only change on flush emits NO path record
  const p = makePage({ pathname: '/pricing' })
  p.setClock(T0 + 8000)
  p.location.search = '?tab=2'
  const flushed = p.C.flush('timer')
  p.setClock(T0 + 9000)
  p.C.push('r', { t: T0 + 9000, ty: 'click', s: '#tab2' })
  p.C.flush('timer')
  cases.query_only = { flushed, batches: p.sent.map((s) => s.batch), faults: p.faults }
}

{ // 3. Raw input timestamp inversion prevented (e.timeStamp before getBoundingClientRect() delay)
  const p = makePage()
  const clickT = T0 + 1000
  p.location.pathname = '/checkout'
  p.setClock(clickT + 2)
  p.C.push('r', { t: clickT, ty: 'click', s: '#buy' })
  p.C.flush('timer')
  cases.raw_timestamp_order = { clickT, nowAtPush: clickT + 2, batches: p.sent.map((s) => s.batch), faults: p.faults }
}

{ // 4. Stale/bogus raw timestamps rejected: before start(), after C.now(), before prior path, or NaN
  const p = makePage()
  const beforeStartNow = T0 + 5000
  p.setClock(beforeStartNow)
  p.location.pathname = '/stale'
  p.C.push('r', { t: T0 - 10, ty: 'click', s: '#old' })
  p.C.flush('timer')

  const futureNow = T0 + 6000
  p.setClock(futureNow)
  p.location.pathname = '/future'
  p.C.push('r', { t: futureNow + 500, ty: 'click', s: '#ahead' })
  p.C.flush('timer')

  const earlierThanPriorNow = T0 + 7000
  p.setClock(earlierThanPriorNow)
  p.location.pathname = '/backwards'
  p.C.push('r', { t: futureNow - 100, ty: 'click', s: '#prior' })
  p.C.flush('timer')

  const nanNow = T0 + 8000
  p.setClock(nanNow)
  p.location.pathname = '/nan'
  p.C.push('r', { t: NaN, ty: 'click', s: '#nan' })
  p.C.flush('timer')

  cases.bogus_raw_timestamp = {
    expected: [beforeStartNow, futureNow, earlierThanPriorNow, nanNow],
    batches: p.sent.map((s) => s.batch),
    faults: p.faults
  }
}

{ // 5. rrweb event (stream === 'e') does NOT step path.t backwards across a sub-ms click on the old route
  const p = makePage()
  const linkClickT = T0 + 1000.3
  p.setClock(linkClickT)
  p.C.push('r', { t: linkClickT, ty: 'click', s: '#nav-link' })
  p.location.pathname = '/app'
  const nowAtMutation = T0 + 1000.6
  p.setClock(nowAtMutation)
  // rrweb uses integer Date.now() (T0 + 1000), truncating sub-ms precision below linkClickT
  p.C.push('e', { type: 3, timestamp: T0 + 1000, data: { source: 0 } })
  p.C.flush('timer')
  cases.rrweb_timestamp = {
    linkClickT,
    nowAtMutation,
    batches: p.sent.map((s) => s.batch),
    faults: p.faults
  }
}

{ // 6. Re-entrancy guard during window.cake.reset() / C.flush('session')
  // 6a: active session with buffered click, pathname changes before restart()
  const active = makePage()
  active.setClock(T0 + 5000)
  active.C.push('r', { t: T0 + 5000, ty: 'click', s: '#sign-out' })
  active.setClock(T0 + 6000)
  active.location.pathname = '/logged-out'
  active.C.session.restart(active.getClock(), CFG.session.why.reset, () => {
    active.C.transport.visitor('vid2')
  })
  const duringRestart = active.sent.map((s) => s.batch)
  active.sent.length = 0
  active.setClock(T0 + 7000)
  active.C.flush('timer')
  const afterRestart = active.sent.map((s) => s.batch)

  // 6b: idle session with buffered signal, pathname changes before restart() — must NOT double-rotate!
  const idle = makePage()
  idle.setClock(T0 + CFG.session.idle_ms + 5000)
  idle.C.push('x', { t: idle.getClock(), ty: 'markers' })
  idle.setClock(idle.getClock() + 1000)
  idle.location.pathname = '/logged-out'
  let idleThrew = null
  try {
    idle.C.session.restart(idle.getClock(), CFG.session.why.reset, () => {
      idle.C.transport.visitor('vid3')
    })
  } catch (e) {
    idleThrew = String((e && e.message) || e)
  }
  const idleDuringRestart = idle.sent.map((s) => s.batch)
  idle.sent.length = 0
  idle.setClock(idle.getClock() + 1000)
  idle.C.flush('timer')
  const idleAfterRestart = idle.sent.map((s) => s.batch)

  // 6c: direct C.flush('session') with empty buffer skips navigation.check(), subsequent timer flush sends path
  const direct = makePage()
  direct.setClock(T0 + 2000)
  direct.location.pathname = '/after-direct'
  const sessionFlushed = direct.C.flush(CFG.session.flush_why)
  const sentOnSessionFlush = direct.sent.length
  const timerFlushed = direct.C.flush('timer')

  cases.reset_reentrancy = {
    active: {
      initialSession: active.initialSession,
      snapshots: active.snapshots.length,
      duringRestart,
      afterRestart,
      faults: active.faults
    },
    idle: {
      threw: idleThrew,
      initialSession: idle.initialSession,
      snapshots: idle.snapshots.length,
      duringRestart: idleDuringRestart,
      afterRestart: idleAfterRestart,
      faults: idle.faults
    },
    direct: {
      sessionFlushed,
      sentOnSessionFlush,
      timerFlushed,
      batches: direct.sent.map((s) => s.batch)
    }
  }
}

{ // 7. Silent route change after idle timeout before C.flush('exit')
  const basic = makePage()
  basic.setClock(T0 + 1000)
  basic.C.push('r', { t: T0 + 1000, ty: 'click', s: '#before-idle' })
  const exitT = T0 + 1000 + CFG.session.idle_ms + 5000
  basic.setClock(exitT)
  basic.location.pathname = '/after-idle'
  let basicThrew = null
  let basicFlushed = null
  try {
    basicFlushed = basic.C.flush('exit')
  } catch (e) {
    basicThrew = String((e && e.message) || e)
  }

  // 7b: large buffered record triggers async gzip during rotate()'s C.flush('session'),
  // and calling navigation.check() BEFORE sendCompressingPlain() rescues it synchronously as plain keepalive!
  const gzip = makePage({ compression: true })
  gzip.setClock(T0 + 1000)
  gzip.C.push('x', { t: T0 + 1000, ty: 'markers', pad: 'x'.repeat(CFG.batch.compress_min_bytes + 512) })
  gzip.setClock(exitT)
  gzip.location.pathname = '/after-idle'
  let gzipThrew = null
  let gzipFlushed = null
  try {
    gzipFlushed = gzip.C.flush('exit')
  } catch (e) {
    gzipThrew = String((e && e.message) || e)
  }
  const immediate = gzip.sent.slice()
  await new Promise((resolve) => setTimeout(resolve, 25))
  const afterAsync = gzip.sent.slice()

  cases.idle_exit = {
    exitT,
    basic: {
      threw: basicThrew,
      flushed: basicFlushed,
      initialSession: basic.initialSession,
      initialBrowserSession: basic.initialBrowserSession,
      snapshots: basic.snapshots.length,
      sent: basic.sent,
      faults: basic.faults
    },
    gzip: {
      threw: gzipThrew,
      flushed: gzipFlushed,
      initialSession: gzip.initialSession,
      immediateCount: immediate.length,
      afterAsyncCount: afterAsync.length,
      immediate,
      faults: gzip.faults
    }
  }
}

{ // 8. Raw timestamps <= latest raw input seen on the previous path must not steal that event onto the new route
  const navClickT = T0 + 1000

  // 8a: raw event on new route with timestamp EQUAL to the navigation click on '/'
  const equal = makePage()
  equal.setClock(navClickT + 0.5)
  equal.C.push('r', { t: navClickT, ty: 'click', s: '#nav-link' })
  equal.location.pathname = '/pricing'
  const equalNow = T0 + 1001
  equal.setClock(equalNow)
  equal.C.push('r', { t: navClickT, ty: 'focus', s: '#pricing-heading' })
  equal.C.flush('timer')

  // 8b: raw event on new route with timestamp EARLIER than the navigation click on '/'
  const earlier = makePage()
  earlier.setClock(navClickT + 0.5)
  earlier.C.push('r', { t: navClickT, ty: 'click', s: '#nav-link' })
  earlier.location.pathname = '/pricing'
  const earlierNow = T0 + 1001
  earlier.setClock(earlierNow)
  earlier.C.push('r', { t: navClickT - 0.5, ty: 'focus', s: '#pricing-heading' })
  earlier.C.flush('timer')

  // 8c: later raw event on '/pricing' (at > navClickT, with reflow delay) still gets path.t === buyClickT,
  // and an immediate chained navigation to '/checkout' with a same-timestamp raw event falls back to C.now()
  const later = makePage()
  later.setClock(navClickT + 0.5)
  later.C.push('r', { t: navClickT, ty: 'click', s: '#nav-link' })
  later.location.pathname = '/pricing'
  const buyClickT = T0 + 1100
  later.setClock(buyClickT + 2)
  later.C.push('r', { t: buyClickT, ty: 'click', s: '#buy' })
  later.location.pathname = '/checkout'
  const chainedNow = T0 + 1103
  later.setClock(chainedNow)
  later.C.push('r', { t: buyClickT, ty: 'focus', s: '#checkout-h1' })
  later.C.flush('timer')

  cases.previous_route_raw_guard = {
    navClickT,
    equal: { expectedT: equalNow, batches: equal.sent.map((s) => s.batch), faults: equal.faults },
    earlier: { expectedT: earlierNow, batches: earlier.sent.map((s) => s.batch), faults: earlier.faults },
    later: {
      buyClickT,
      chainedNow,
      batches: later.sent.map((s) => s.batch),
      faults: later.faults
    }
  }
}

{ // 9. The route seen by the next replay record in the clock tick of the click that started it (a coarse clock):
  // the path record comes one clock step after the click, so the click stays on the route it was made on
  const p = makePage()
  const clickT = T0 + 2000
  p.setClock(clickT)
  p.C.push('r', { t: clickT, ty: 'click', s: '#nav-link' })
  p.location.pathname = '/app'
  p.C.push('e', { type: 3, timestamp: clickT, data: { source: 0 } })
  p.C.flush('timer')
  cases.same_tick = { clickT, step: 1 / CFG.time_precision, batches: p.sent.map((s) => s.batch), faults: p.faults }
}

{ // 10. A record cake.js does not keep (over max_record_bytes) leaves the address of the batch a new session sends
  // for the old one as it was when the last record was kept (docs/collect-format.md, u)
  const p = makePage({ pathname: '/search', search: '?q=one' })
  p.setClock(T0 + 3000)
  p.C.push('r', { t: T0 + 3000, ty: 'click', s: '#result' })
  p.location.search = '?q=two'
  const limit = CFG.batch.max_record_bytes
  CFG.batch.max_record_bytes = 200
  p.C.push('e', { type: 3, timestamp: T0 + 3001, data: { source: 0, text: 'x'.repeat(400) } })
  CFG.batch.max_record_bytes = limit
  p.C.flush(CFG.session.flush_why)
  cases.dropped_record_url = { batches: p.sent.map((s) => s.batch), faults: p.faults }
}

{ // 11. Two routes seen by replay records in the tick of the click that started the first keep their order
  const p = makePage()
  const clickT = T0 + 4000
  p.setClock(clickT)
  p.C.push('r', { t: clickT, ty: 'click', s: '#nav-link' })
  p.location.pathname = '/b'
  p.C.push('e', { type: 3, timestamp: clickT, data: { source: 0 } })
  p.location.pathname = '/c'
  p.C.push('e', { type: 3, timestamp: clickT, data: { source: 0 } })
  p.C.flush('timer')
  cases.two_routes_same_tick = { clickT, batches: p.sent.map((s) => s.batch), faults: p.faults }
}

process.stdout.write(JSON.stringify({ T0, gzipQuery: CFG.gzip_query, cases }))
