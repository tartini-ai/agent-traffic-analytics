// Runs what cake.js sends of the page's address alone in Node: the address that every batch carries (transport.js,
// currentUrl) and a record that names the page (util.js, C.unsigned and C.withoutOwnSecrets, as C.push keeps it), each
// way a batch goes: when it is due, as the page is left, and kept in sessionStorage while cake doesn't take it, then
// sent again by the tab's next page (parked.js). The page was opened with a name and a password, as a test site behind
// HTTP authentication may be, and its address carries an address of its site with them, as a script writes one there
// from document.URL or a link's href (location leaves them out). The secrets of an address are masked by the names in
// data/privacy.json, as privacy.js does. Prints what went to cake and what was kept as JSON for
// tests/browser/test_batch_address_logic.py.
//   node tests/browser/batch_address_logic.mjs [<another folder with the three parts, cakejs.json and privacy.json>]
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const FOLDER = process.argv[2]
const read = (name, where) => readFileSync(FOLDER ? path.join(FOLDER, name) : path.join(repo, 'agentcake', where, name),
  'utf8')
const CFG = JSON.parse(read('cakejs.json', 'data')).script
CFG.privacy = JSON.parse(read('privacy.json', 'data')).page // the build adds it to CFG (cakejs.json "build" "data")
const PARTS = ['util.js', 'parked.js', 'transport.js'].map((name) => read(name, path.join('static', 'src')))
const SECRET = CFG.privacy.source.token_parameter
const BUSY = 503 // cake is stopped or busy: the batch is kept for later (CFG.batch.retry_statuses)
const SIGN_IN = 'admin:zqPASSzq'
const ACCOUNT = `https://${SIGN_IN}@shop.example/account?tab=orders` // an address of the site the browser made whole

/** A page of the tab, opened at `opened` (document.URL); kept: the tab's sessionStorage; status: what cake answers;
 * broken: the page broke what the cleaning of an address uses, and AgentCake's edge token waits to go (edge_token.js);
 * wrap(C, location): called once the parts are there, before cake.js starts.
 * record() pushes rrweb's first events: the page's address as location has it, and a link to the page as the browser
 * made it whole; flush(why, left) is C.flush, resend() the task after load that sends what earlier pages kept. */
function page(opened, kept, status, { broken, wrap } = {}) {
  const url = new URL(opened)
  const location = { origin: url.origin, host: url.host, pathname: url.pathname, search: url.search, hash: url.hash }
  location.href = location.origin + location.pathname + location.search + location.hash // without the sign-in
  const sent = []
  const C = {
    own: (node, name) => node[name],
    withoutSecrets: (text) => {
      if (broken) throw new TypeError('String.prototype.replace is not a function')
      const each = (all, name, value) => name + '*'.repeat(value.length)
      return text.replace(new RegExp(SECRET.pattern, SECRET.flags), each)
    },
    session: { admit: () => true },
    token: { pending: () => (broken ? 'edge-token' : null), accepted: () => undefined }
  }
  const storage = {
    getItem: (key) => (kept.has(key) ? kept.get(key) : null),
    setItem: (key, value) => kept.set(key, value),
    removeItem: (key) => kept.delete(key)
  }
  const fetch = (address, init) => {
    sent.push({ body: new TextDecoder().decode(init.body), keepalive: init.keepalive })
    return Promise.resolve({ ok: status < 300, status })
  }
  const names = {
    C,
    CFG,
    location,
    document: { URL: opened },
    performance: { timeOrigin: 0, now: () => 0, getEntriesByType: () => [{ name: location.href }] },
    nativeValue: (node, name) => node[name],
    sessionStorage: storage,
    localStorage: storage,
    window: { AbortController },
    navigator: { vendor: '' },
    fetch,
    setTimeout: () => 0,
    clearTimeout: () => undefined
  }
  for (const part of PARTS) new Function(...Object.keys(names), part)(...Object.values(names)) // eslint-disable-line
  if (wrap) wrap(C, location)
  C.transport.start('https://cake.example/collect', { v: CFG.format_version, pv: url.pathname })
  return {
    sent,
    location,
    record: () => {
      C.push('e', { type: 4, data: { href: location.href, width: 1280, height: 720 }, timestamp: 1 })
      C.push('e', { type: 2, data: { node: { type: 2, tagName: 'a', attributes: { href: opened } } }, timestamp: 2 })
    },
    flush: (why, left) => C.flush(why, left),
    resend: () => C.transport.resendParked()
  }
}

const settle = () => new Promise(setImmediate)
const cases = {}
// Its sign-in page, to which a script sent the visitor with the address they came from: encoded once, or as it is.
for (const [name, carried] of [['encoded', encodeURIComponent(ACCOUNT)], ['as_it_is', ACCOUNT]]) {
  const opened = `https://${SIGN_IN}@shop.example/login?next=${carried}&token=zqTOKENzq`
  const due = page(opened, new Map(), 204)
  due.record()
  due.flush('timer')
  const left = page(opened, new Map(), 204)
  left.record()
  left.flush('exit', true)
  const kept = new Map()
  const busy = page(opened, kept, BUSY)
  busy.record()
  busy.flush('timer')
  await settle()
  const parked = JSON.parse(kept.get(CFG.storage.pending) || '[]').map((item) => item.body)
  const next = page(ACCOUNT, kept, 204)
  next.resend()
  await settle()
  const broken = { sent: [] }
  try { // before 0.6.9 such a page broke cake.js's start (an error the page saw, and nothing went)
    Object.assign(broken, page(opened, new Map(), 204, { broken: true }))
    broken.record()
    broken.flush('timer')
  } catch (error) {
    broken.error = String(error)
  }
  cases[name] = { due: due.sent, left: left.sent, busy: busy.sent, parked, again: next.sent, broken: broken.sent,
    brokenError: broken.error }
}
// Each record asks for the page's address (C.push), and so does each batch: it is cleaned once for each address, and
// again each time when that failed (a page that broke what C.unsigned uses), as it isn't remembered then. The page has
// a #, so what C.withoutOwnSecrets notes of it (location.href) is told apart from what currentUrl asks.
const asked = []
let failing = false
const opened = `https://${SIGN_IN}@shop.example/login?next=${encodeURIComponent(ACCOUNT)}&token=zqTOKENzq#top`
const counted = page(opened, new Map(), 204, {
  wrap: (C, location) => {
    const unsigned = C.unsigned
    C.unsigned = (text) => {
      if (text.startsWith(location.origin) && !text.includes('#')) {
        asked.push(text)
        if (failing) throw new TypeError('String.prototype.split is not a function')
      }
      return unsigned(text)
    }
  }
})
const remembered = { asked: [], u: [] }
const stage = () => {
  counted.record()
  counted.flush('timer')
  remembered.asked.push(asked.length)
  remembered.u.push(JSON.parse(counted.sent[counted.sent.length - 1].body).u)
}
const go = (search) => { // another address, as a single-page app gives its page
  const { origin, pathname } = counted.location
  Object.assign(counted.location, { search, href: origin + pathname + search + '#top' })
}
stage() // the address as the page was opened
go('?page=2')
stage()
go('?page=3')
failing = true
stage()
failing = false
stage() // the same address, now that cleaning it works
console.log(JSON.stringify({ cases, remembered }))
