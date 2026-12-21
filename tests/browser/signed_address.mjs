// A page opened with a name and a password in its address, in one browser (checked by
// tests/browser/test_own_site_signed_address.py): tests/browser/pages/signed-address.html from the stand-in collector,
// which adds and changes addresses of its own once the recording runs.
//
//   node tests/browser/signed_address.mjs --base <collector> --browser chromium|firefox|webkit \
//     --sign-in <name:password> [--script whole]
//
// --script whole: the page loads cake.js from an address that is whole, not from a path on the site.
//
// Prints one JSON line: {browser, version, address}, the address of a link on the page as a script reads it, or
// {browser, missing} when it isn't installed. playwright-core comes from CAKE_PLAYWRIGHT or
// web/node_modules/playwright-core, as for the others.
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
    const script = args.script ? `?${args.script}` : ''
    await page.goto(`${args.base.replace('://', `://${args['sign-in']}@`)}/pages/signed-address.html${script}`)
    await page.waitForFunction(() => window.cake)
    await pause(SETTLE_MS)
    await page.evaluate(() => change())
    await pause(SETTLE_MS)
    const address = await page.evaluate(() => document.querySelector('a').href)
    await page.goto('about:blank')
    await pause(SETTLE_MS)
    return { browser: name, version: browser.version(), address }
  } finally {
    await browser.close()
  }
}

console.log(JSON.stringify(await main()))
