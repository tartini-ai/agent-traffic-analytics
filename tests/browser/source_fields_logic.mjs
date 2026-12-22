// Runs the source fields of cake.js (agentcake/static/src/source.js: what each page record and each record that begins
// a session say of where the visit came from) on their own in Node, for the page addresses of
// tests/fixtures/campaign_queries.json, whose campaign parameters carry a secret, as a link in an e-mail may: written
// as it is or percent-encoded, and where cake.js cuts a value. The same addresses go through the collector and the
// cleaning of stored data in tests/test_campaign.py. The secrets of a value are masked by the names in
// data/privacy.json, as privacy.js does (C.withoutSecrets). Prints, for each address, the campaign values that went and
// each value as a version before 0.6.9 sent it, as JSON for tests/browser/test_source_fields_logic.py.
//   node tests/browser/source_fields_logic.mjs
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const repo = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..')
const read = (...parts) => readFileSync(path.join(repo, ...parts), 'utf8')
const CFG = JSON.parse(read('agentcake', 'data', 'cakejs.json')).script
CFG.privacy = JSON.parse(read('agentcake', 'data', 'privacy.json')).page // the build adds it to CFG (cakejs.json)
const SOURCE = read('agentcake', 'static', 'src', 'source.js')
const QUERIES = JSON.parse(read('tests', 'fixtures', 'campaign_queries.json')).queries
const LANDING = 'https://shop.example/landing'
const SECRET = CFG.privacy.source.token_parameter
const withoutSecrets = (text) => text.replace(new RegExp(SECRET.pattern, SECRET.flags),
  (all, name, value) => name + '*'.repeat(value.length))

const cases = QUERIES.map((query) => {
  const search = new URL(query, LANDING).search // as location.search has it: the fragment is not in it
  const C = { own: (node, name) => node[name], withoutSecrets }
  const names = { C, CFG, location: { search }, document: { referrer: '' }, navigator: { language: 'en-US' } }
  new Function(...Object.keys(names), SOURCE)(...Object.values(names)) // eslint-disable-line no-new-func
  const params = new URLSearchParams(search)
  const before = {} // as source.js sent each value before 0.6.9: decoded and cut, nothing masked
  for (const name of CFG.source.campaign) {
    if (params.get(name)) before[name] = params.get(name).slice(0, CFG.source.max_chars)
  }
  return { query, utm: C.source.fields().utm, before }
})
console.log(JSON.stringify(cases))
