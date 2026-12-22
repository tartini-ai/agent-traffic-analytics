// What fields hold, in one browser (checked by tests/browser/test_own_site_typed_values.py): opens
// tests/browser/pages/typed-values.html from the stand-in collector, with a word after the # of its address. Once the
// recording runs, the page fills, empties and adds what it has; a file is chosen; each field of window.fields is typed
// into; the word after the # changes; and a new session begins, so that the replay takes the page whole once more. Then
// the player that the dashboard has plays what was uploaded, to its end.
//
//   node tests/browser/typed_values.mjs --base <collector> --browser chromium|firefox|webkit
//
// Prints one JSON line: {browser, version, typed: {field: {from, to, value}}, editor, replay: {fault, text, fill}}, or
// {browser, missing} when it isn't installed. replay: why the player stopped, the text that it shows, and the colour of
// what the SVG file draws. playwright-core comes from CAKE_PLAYWRIGHT or web/node_modules/playwright-core, as for the
// others.
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { gunzipSync } from 'node:zlib'
import { executablePath } from './chromium.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const args = Object.fromEntries(process.argv.slice(2).reduce(
  (pairs, a, i, all) => (a.startsWith('--') ? [...pairs, [a.slice(2), all[i + 1]]] : pairs), []))
const playwright = createRequire(import.meta.url)(
  process.env.CAKE_PLAYWRIGHT || path.join(here, '..', '..', 'web', 'node_modules', 'playwright-core'))
const SETTLE_MS = 700 // rrweb tells of what it saw at once or in the next turn; a frame's document once it has loaded
const APART_MS = 60 // between two fields, so that the time of a key says which one it was typed into
const TYPED = '12345'
const GZIP = 0x1f // the first byte of a gzipped upload
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const clock = (page) => page.evaluate(() => performance.timeOrigin + performance.now())

async function typeInto(page, name) {
  const show = () => page.evaluate((field) => { window.fields[field].type = 'text' }, name)
  await page.evaluate((field) => window.fields[field].focus(), name)
  if (name === 'password shown') await show()
  await pause(APART_MS)
  const from = await clock(page)
  for (const key of TYPED) {
    if (key === '3' && name === 'password shown midway') await show()
    await page.keyboard.type(key)
  }
  const to = await clock(page)
  await pause(APART_MS)
  return { from, to, value: await page.evaluate((field) => window.fields[field].value, name) }
}

/** What the player shows at the end of these events of rrweb's. */
async function replayed(browser, events) {
  const page = await browser.newPage()
  await page.setContent('<!doctype html><div id="player"></div>')
  await page.addScriptTag({ path: path.join(here, '..', '..', 'agentcake', 'static', 'rrweb-player.umd.cjs') })
  return page.evaluate(async ([events, settled]) => {
    const texts = (doc) => [doc.documentElement.textContent, ...[...doc.querySelectorAll('iframe')].flatMap(
      (frame) => (frame.contentDocument && frame.contentDocument.documentElement ? texts(frame.contentDocument) : []))]
    try {
      const player = new window.rrwebPlayer.default({
        target: document.getElementById('player'), props: { events, autoPlay: false, showController: false } })
      const replayer = player.getReplayer()
      replayer.pause(replayer.getMetaData().totalTime)
      await new Promise((resolve) => setTimeout(resolve, settled))
      const doc = replayer.iframe.contentDocument
      const drawn = doc.querySelector('.in-file')
      return { fault: null, text: texts(doc).join(' '), fill: drawn && doc.defaultView.getComputedStyle(drawn).fill }
    } catch (error) {
      return { fault: String(error), text: '', fill: null }
    }
  }, [events, SETTLE_MS])
}

async function main() {
  const { base, browser: name } = args
  let browser
  try {
    browser = await playwright[name].launch(name === 'chromium' ? { executablePath: executablePath() } : {})
  } catch (error) {
    return { browser: name, missing: String(error.message).split('\n')[0] }
  }
  try {
    const page = await browser.newPage()
    const events = []
    page.on('request', (request) => {
      const body = request.method() === 'POST' && request.postDataBuffer()
      if (!body) return
      const batch = JSON.parse(body[0] === GZIP ? gunzipSync(body) : body)
      if (batch.e && !batch.u.includes('?frame=')) events.push(...batch.e) // not those of the frames' own cake.js
    })
    await page.goto(`${base}/pages/typed-values.html#[address first]`)
    await pause(SETTLE_MS)
    await page.evaluate(() => change())
    const file = { name: '[file chosen].txt', mimeType: 'text/plain', buffer: Buffer.from('x') }
    await page.setInputFiles('#file', file)
    await pause(SETTLE_MS)
    const typed = {}
    const fields = await page.evaluate(() => Object.keys(window.fields))
    for (const field of fields) typed[field] = await typeInto(page, field)
    await page.evaluate(() => { location.hash = '[address changed]' })
    await page.evaluate(() => window.cake.reset())
    await pause(SETTLE_MS)
    const editor = await page.evaluate(() => window.editor.innerHTML)
    await page.goto('about:blank')
    await pause(SETTLE_MS)
    const replay = await replayed(browser, events.sort((a, b) => a.timestamp - b.timestamp))
    return { browser: name, version: browser.version(), typed, editor, replay }
  } finally {
    await browser.close()
  }
}

console.log(JSON.stringify(await main()))
