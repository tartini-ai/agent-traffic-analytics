// Runs what cake.js takes out of a record where it names the page by an address with a secret or a sign-in in it
// (agentcake/static/src/util.js: C.unsigned, C.withoutOwnSecrets, C.traced) on its own in Node, for
// tests/browser/test_address_alike.py, which puts the same records through the cleaning of stored data in Python.
// Reads a JSON list of cases {pages, doc, kind, text} and prints the list of what cake.js uploads of each.
//   node tests/browser/address_alike.mjs < cases.json
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const read = (...names) => readFileSync(path.join(repo, 'agentcake', ...names), 'utf8')
const CFG = JSON.parse(read('data', 'cakejs.json')).script
CFG.privacy = JSON.parse(read('data', 'privacy.json')).page // the build adds it to CFG (cakejs.json "build" "data")
const SOURCE = read('static', 'src', 'util.js')
const SECRET = CFG.privacy.source.token_parameter

/** What cake.js uploads of a record on the last of pages, the page having been opened with the address doc
 * (document.URL, with its sign-in): a text as transport.js keeps it, a stack trace as env.js keeps an error's
 * (C.traced) or, with " | " between its frames, as automation.js keeps a hook's, and then as transport.js keeps the
 * record. */
function uploaded({ pages, doc, kind, text }) {
  const last = pages[pages.length - 1]
  const location = { href: last, host: new URL(last).host }
  const C = {
    own: (node, name) => node[name],
    safe: (fn) => { try { return fn() } catch (e) { return undefined } },
    withoutSecrets: (part) => part.replace(new RegExp(SECRET.pattern, SECRET.flags),
      (all, name, value) => name + '*'.repeat(value.length))
  }
  const performance = { timeOrigin: 0, now: () => 0, getEntriesByType: () => [{ name: pages[0] }] }
  const names = { C, CFG, location, performance, document: { URL: doc }, nativeValue: (node, name) => node[name] }
  new Function(...Object.keys(names), SOURCE)(...Object.values(names)) // eslint-disable-line no-new-func
  pages.forEach((each) => C.frameAddress(each)) // the pages it has been on
  const upload = (record) => C.withoutOwnSecrets(C.unsigned(record))
  if (kind === 'text' || kind === 'record') return upload(text) // a record of the env stream, its stacks kept so
  if (text.indexOf(' | ') >= 0) { // a hook's: automation.js joins the lines of C.traced so
    const stack = C.traced(text.split(' | ').join('\n')).split('\n').join(' | ')
    return JSON.parse(upload(JSON.stringify({ t: 1, ty: 'globals', hookHits: [{ fn: 'querySelector', stack }] })))
      .hookHits[0].stack
  }
  return JSON.parse(upload(JSON.stringify({ t: 1, ty: 'auto', errorStack: C.traced(text) }))).errorStack
}

console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map(uploaded)))
