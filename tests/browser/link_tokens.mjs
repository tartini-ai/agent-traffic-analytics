// Links with tokens in their addresses, in one browser (checked by tests/browser/test_own_site_link_tokens.py):
// tests/browser/pages/link-tokens.html from the stand-in collector, which changes and adds links once the recording
// runs.
//
//   node tests/browser/link_tokens.mjs --base <collector> --browser chromium|firefox|webkit --addresses <JSON list>
//
// Prints one JSON line: {browser, version, addresses, elsewhere}, the addresses as the page has those of the links that
// were there first, and the origin of its frame, or {browser, missing} when it isn't installed. playwright-core comes
// from CAKE_PLAYWRIGHT or web/node_modules/playwright-core, as for the others.
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { executablePath } from './chromium.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const args = Object.fromEntries(process.argv.slice(2).reduce(
  (pairs, a, i, all) => (a.startsWith('--') ? [...pairs, [a.slice(2), all[i + 1]]] : pairs), []))
const playwright = createRequire(import.meta.url)(
  process.env.CAKE_PLAYWRIGHT || path.join(here, '..', '..', 'web', 'node_modules', 'playwright-core'))
const SETTLE_MS = 700 // rrweb tells of what it saw at once or in the next turn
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
    const elsewhere = args.base.replace('127.0.0.1', 'localhost')
    await page.addInitScript((given) => { Object.assign(window, given) },
      { addresses: JSON.parse(args.addresses), elsewhere })
    await page.goto(`${args.base}/pages/link-tokens.html`)
    await page.waitForFunction(() => window.cake)
    await pause(SETTLE_MS)
    await page.evaluate(() => change())
    await pause(SETTLE_MS)
    const addresses = await page.evaluate(() => [...document.querySelectorAll('.first')].map((each) => each.href))
    await page.goto('about:blank')
    await pause(SETTLE_MS)
    return { browser: name, version: browser.version(), addresses, elsewhere }
  } finally {
    await browser.close()
  }
}

console.log(JSON.stringify(await main()))
