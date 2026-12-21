// A page whose scripts and elements have names that the browser has too, in one browser (checked by
// tests/browser/test_own_site_names.py): tests/browser/pages/own-names.html from the stand-in collector.
//
//   node tests/browser/own_names.mjs --base <collector> --browser chromium|firefox|webkit --names class=Node,Blob
//                                    [--page sandbox.html] [--until probes]
//
// --until: the page is left only after the upload that cake.js makes for this reason (its batch's why).
// Prints one JSON line: {browser, version, errors, cake}, the page's script errors and the type of
// window.cake.identify, or {browser, missing} when it isn't installed. The page may have an Object and a Promise of its
// own, and a picture named body, so nothing is evaluated in it: its button does what the test asks for, and the address
// of the picture that it then asks for tells the type. playwright-core comes from CAKE_PLAYWRIGHT or
// web/node_modules/playwright-core, as for the others.
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { executablePath } from './chromium.mjs'
import { batchOf } from './revisit_kit.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const args = Object.fromEntries(process.argv.slice(2).reduce(
  (pairs, a, i, all) => (a.startsWith('--') ? [...pairs, [a.slice(2), all[i + 1]]] : pairs), []))
const playwright = createRequire(import.meta.url)(
  process.env.CAKE_PLAYWRIGHT || path.join(here, '..', '..', 'web', 'node_modules', 'playwright-core'))
const SETTLE_MS = 700 // rrweb tells of what it saw at once or in the next turn
const BUTTON = [60, 20] // the page has it in its corner
const UNTIL_MS = 60000
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

async function main() {
  const name = args.browser
  let browser
  try {
    browser = await playwright[name].launch(name === 'chromium' ? { executablePath: executablePath() } : {})
  } catch (error) {
    return { browser: name, missing: String(error.message).split('\n')[0] }
  }
  try {
    const page = await browser.newPage()
    const errors = []
    let cake = null
    page.on('pageerror', (error) => errors.push(String(error.message)))
    page.on('request', (request) => { cake = /\/said-(\w+)$/.exec(request.url())?.[1] ?? cake })
    const isLast = (request) => request.method() === 'POST' && batchOf(request.postDataBuffer())?.why === args.until
    const last = args.until && page.waitForRequest(isLast, { timeout: UNTIL_MS })
    await page.goto(`${args.base}/pages/${args.page || 'own-names.html'}?${args.names}`)
    await pause(SETTLE_MS)
    await page.mouse.click(...BUTTON)
    await pause(SETTLE_MS)
    await last
    await page.goto('about:blank')
    await pause(SETTLE_MS)
    return { browser: name, version: browser.version(), errors, cake }
  } finally {
    await browser.close()
  }
}

console.log(JSON.stringify(await main()))
