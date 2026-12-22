// Runs what cake.js masks in a record where it names the page or a frame by an address with a secret in it
// (agentcake/static/src/util.js, C.withoutOwnSecrets) on its own in Node; the secrets of an address are masked by the
// names in data/privacy.json, as privacy.js does. Prints each case's record before and after as JSON for
// tests/browser/test_page_address_logic.py.
//   node tests/browser/page_address_logic.mjs [<another folder with util.js and privacy.json>]
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const FOLDER = process.argv[2]
const read = (name, where) => readFileSync(FOLDER ? path.join(FOLDER, name) : path.join(repo, 'agentcake', where, name),
  'utf8')
const CFG = JSON.parse(read('cakejs.json', 'data')).script
CFG.privacy = JSON.parse(read('privacy.json', 'data')).page // the build adds it to CFG (cakejs.json "build" "data")
const SOURCE = read('util.js', path.join('static', 'src'))
const SECRET = CFG.privacy.source.token_parameter
const JWT = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwiaWF0IjoxNTE2MjM5MDIyfQ.'

/** cake.js on a page opened with the address `opened`: go(address) is the page's history.pushState, frame(address)
 * what privacy.js notes of a frame that the replay shows, record(object) a record's text as C.push keeps it. */
function page(opened) {
  const location = { href: opened }
  const C = {
    unsigned: (text) => text,
    own: (node, name) => node[name],
    safe: (fn) => { try { return fn() } catch (e) { return 'error: ' + e.message } },
    withoutSecrets: (text) => text.replace(new RegExp(SECRET.pattern, SECRET.flags),
      (all, name, value) => name + '*'.repeat(value.length))
  }
  const performance = { timeOrigin: 0, now: () => 0, getEntriesByType: () => [{ name: opened }] }
  const names = { C, CFG, location, performance, document: { URL: opened }, nativeValue: (node, name) => node[name] }
  new Function(...Object.keys(names), SOURCE)(...Object.values(names)) // eslint-disable-line no-new-func
  return {
    go: (address) => { location.href = address },
    frame: (address) => C.frameAddress(address),
    record: (object) => {
      const text = JSON.stringify(object)
      return { text, kept: C.withoutOwnSecrets(text) }
    },
    time: (text) => C.withoutOwnSecrets(text)
  }
}

const cases = {}

// A single-page app goes on to another view with another token, which begins as the first one does: each is a JWT.
let one = page(`https://shop.example/app?token=${JWT}FIRSTfirst`)
one.go(`https://shop.example/app?token=${JWT}SECONDsecond`)
cases.another_token_that_begins_as_the_first = one.record({ src: `https://shop.example/app?token=${JWT}SECONDsecond#` })

// A sign-in page that comes back to itself with a ticket.
const BACK = 'https://shop.example/sso?return=https://shop.example/sso?ticket=zqTICKETzq&lang=en'
cases.its_own_address_in_its_own = page(BACK).record({ src: BACK + '#' })

// A picture that tells an ad network of the visit carries the page's address in its own: encoded by each of the ways
// that the scripts of such networks use, once or twice, or not at all, and its own parameters stay.
const CART = 'https://uni.example/~ada/cart?session=zqCARTzq&lang=en'
cases.carried_by_another_address = page(CART).record({
  component: `https://ads.example/p?u=${encodeURIComponent(CART)}&size=1x1`,
  params: 'https://ads.example/p?' + new URLSearchParams({ u: CART, w: 'one' }),
  escape: `https://ads.example/p?u=${escape(CART)}&sz=two`,
  twice: `https://ads.example/p?u=${encodeURIComponent('https://sync.example/?u=' + encodeURIComponent(CART))}&z=3`,
  raw: `https://ads.example/p?u=${CART.replace('&', '%26')}`
})

// What stays: what follows the address where rrweb has made one whole, the address of another page, and the path.
const HERE = 'https://shop.example/a/b?token=zqHEREzq&back=/c/'
cases.what_stays = page(HERE).record({
  style: `background: url(${HERE}paper.png) no-repeat`,
  srcset: `${HERE}#one 1x,${HERE}#two 2x`,
  colors: `${HERE}#colors`,
  other: 'https://shop.example/a/c?token=zqOTHERzq',
  parentheses: `url(https://shop.example/a/b?q=(1)&token=zqHEREzq) "https://shop.example/a/b?q=f(x)&token=zqHEREzq"`
})

// A frame that the replay shows, with a token in its address, in a page without one.
one = page('https://shop.example/')
one.frame('https://shop.example/embed?ticket=zqFRAMEzq')
cases.in_a_frame = one.record({ src: 'https://shop.example/embed?ticket=zqFRAMEzq#' })

// The address that the page was opened with, after a visitor has gone through 100 views of an app, each with a token.
one = page('https://shop.example/start?token=zqOPENEDzq')
for (let view = 0; view < 100; view++) {
  one.go(`https://shop.example/view/${view}?token=zqVIEWzq`)
  one.record({})
}
cases.after_many_views = one.record({ canonical: 'https://shop.example/start?token=zqOPENEDzq&ref=mail' })

// A path that isn't ASCII, which location gives percent-encoded as UTF-8, and the page writes its address decoded.
const WORDS = 'https://shop.example/%E5%95%86%E5%93%81/caf%C3%A9?token=zqWORDSzq&lang=en'
cases.written_decoded = page(WORDS).record({ text: `Share: ${decodeURI(WORDS)}`, title: decodeURIComponent(WORDS) })

// No secret in the page's address: the record stays as it is.
cases.no_secret = page('https://shop.example/a?x=1').record({ src: 'https://shop.example/a?x=1#', p: '?#%3f%23' })

// How long a page's text takes, with a token in the page's address: one of 30 MB with a ? or a # in each character,
// and a list of 30,000 links to parts of the page (#item-1, ...) that rrweb makes whole by its address.
one = page(`https://shop.example/app?token=${JWT}LISTlist`)
const timed = (text) => {
  const begun = performance.now()
  const kept = one.time(text)
  const left = kept.split('LISTlist').length - 1
  return { ms: performance.now() - begun, mb: text.length / 1e6, same: kept === text, left }
}
const link = (i) => `{"href":"https://shop.example/app?token=${JWT}LISTlist#item-${i}"}`
cases.time = { marks: timed('?#'.repeat(15e6)), list: timed(Array.from({ length: 3e4 }, (_, i) => link(i)).join(',')) }

process.stdout.write(JSON.stringify(cases))
