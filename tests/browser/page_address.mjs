// A page with tokens in its own address, in one browser (checked by tests/browser/test_own_site_page_address.py):
// tests/browser/pages/page-address.html from the stand-in collector, which goes on to another address of its own once
// the recording runs.
//
//   node tests/browser/page_address.mjs --base <collector> --browser chromium|firefox|webkit \
//     --opened <what follows the path> --then <the path later, and what follows it>
//
// Prints one JSON line: {browser, version, addresses}, both as the page has them, or {browser, missing} when it isn't
// installed. playwright-core comes from CAKE_PLAYWRIGHT or web/node_modules/playwright-core, as for the others.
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
    const address = () => page.evaluate(() => location.href)
    await page.goto(`${args.base}/pages/page-address.html${args.opened}`)
    await page.waitForFunction(() => window.cake)
    await pause(SETTLE_MS)
    const opened = await address()
    await page.evaluate((then) => go(then), args.then)
    await pause(SETTLE_MS)
    const then = await address()
    await page.goto('about:blank')
    await pause(SETTLE_MS)
    return { browser: name, version: browser.version(), addresses: [opened, then] }
  } finally {
    await browser.close()
  }
}

console.log(JSON.stringify(await main()))
