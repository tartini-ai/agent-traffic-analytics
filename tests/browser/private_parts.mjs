// The private parts of a page, in one browser (checked by tests/browser/test_own_site_private_parts.py): opens
// tests/browser/pages/private-parts.html from the stand-in collector with the parts asked for. Once the recording
// runs, every part changes what it shows in place (and some are made private, or moved into a private element, first),
// changes it once more when rrweb has told of that, shows something new, changes that too, and has its field clicked
// and typed into. Before that, a key goes to each element that takes keys itself.
//
//   node tests/browser/private_parts.mjs --base <collector> --browser chromium|firefox|webkit --parts <part,part,...>
//
// Prints one JSON line: {browser, version, typed: {part: what its field holds}, keys: how many the page itself took},
// or {browser, missing} when it isn't installed. playwright-core comes from CAKE_PLAYWRIGHT or
// web/node_modules/playwright-core, as for the other scripts.
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { executablePath } from './chromium.mjs'

const here = path.dirname(fileURLToPath(import.meta.url))
const args = Object.fromEntries(process.argv.slice(2).reduce(
  (pairs, a, i, all) => (a.startsWith('--') ? [...pairs, [a.slice(2), all[i + 1]]] : pairs), []))
const playwright = createRequire(import.meta.url)(
  process.env.CAKE_PLAYWRIGHT || path.join(here, '..', '..', 'web', 'node_modules', 'playwright-core'))
const SETTLE_MS = 700 // rrweb tells of what it saw at once or in the next turn; a frame's document once it has loaded
const TYPED = '12345'
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

async function main() {
  const { base, browser: name } = args
  const parts = args.parts.split(',')
  let browser
  try {
    browser = await playwright[name].launch(name === 'chromium' ? { executablePath: executablePath() } : {})
  } catch (error) {
    return { browser: name, missing: String(error.message).split('\n')[0] }
  }
  try {
    const page = await browser.newPage()
    await page.goto(`${base}/pages/private-parts.html?${new URLSearchParams(parts.map((part) => ['make', part]))}`)
    await page.waitForFunction((all) => all.every((part) => window.parts[part]), parts)
    await pause(SETTLE_MS)
    await page.evaluate(() => {
      for (const { el, part, how } of window.marked) {
        if (how === '+') el.setAttribute('data-cake-private', '')
        el.title = word(part, 'marked', 'own-title')
      }
      for (const { rest, to } of window.moved) to.append(rest)
      for (const [part, root] of Object.entries(window.parts)) change(root, part, 'marked')
    })
    await pause(SETTLE_MS)
    for (const [make, moment] of [['change', 'settled'], ['show', 'later'], ['change', 'changed']]) {
      await page.evaluate(([make, moment]) => {
        for (const [part, root] of Object.entries(window.parts)) window[make](root, part, moment)
      }, [make, moment])
      await pause(SETTLE_MS)
    }
    // To no element, to one with a tabindex, and to one that scrolls, where the browser lets Tab reach it.
    let keys = 0
    for (const id of ['', 'takes', 'scrolls']) {
      const there = await page.evaluate((id) => {
        document.activeElement.blur()
        if (id) document.getElementById(id).focus()
        return !id || document.activeElement.id === id
      }, id)
      if (!there) continue
      await page.keyboard.press('ArrowDown')
      keys++
    }
    for (const part of parts) {
      const { x, y } = await page.evaluate((asked) => fieldAt(asked), part)
      await page.mouse.click(x, y)
      // Playwright's clicks miss the fields of a frame in Firefox, and a frame there takes the focus a moment later.
      await page.evaluate((asked) => window.parts[asked].querySelector('input').focus(), part)
      await page.waitForFunction((asked) => hasFocus(asked), part)
      await page.keyboard.type(TYPED)
    }
    await pause(SETTLE_MS)
    const typed = await page.evaluate(() => Object.fromEntries(Object.entries(window.parts).map(
      ([part, root]) => [part, root.querySelector('input').value])))
    await page.goto('about:blank')
    await pause(SETTLE_MS)
    return { browser: name, version: browser.version(), typed, keys }
  } finally {
    await browser.close()
  }
}

console.log(JSON.stringify(await main()))
