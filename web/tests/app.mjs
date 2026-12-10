// The built app for the page tests: Vite builds it once per test file into a scratch folder, served the way the
// screenshot server serves dist/ (scripts/shots.mjs: the fixture /api and cake's /static/ player files), and
// Playwright's Chromium opens it. The samples the pages show are read from src/data/fixtures/ for the expectations.
import { mkdtempSync, readFileSync, rmSync } from "node:fs"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { build } from "vite"
import { launch, pickStyle, serve } from "../scripts/shots.mjs"

const web = path.join(path.dirname(fileURLToPath(import.meta.url)), "..")
const fixtures = path.join(web, "src", "data", "fixtures")

/** A sample answer from src/data/fixtures/ ("session", "session/2b9e-c4", "replay/7f3a-c1/0"). */
export const sample = (name) => JSON.parse(readFileSync(path.join(fixtures, `${name}.json`), "utf8"))

/** /api/overview's and /api/sessions' visit_upgrade after an upgrade from a version before 0.6.2: joining the tabs it
 *  recorded into sessions, or waiting to begin, for disk space for the backup it makes first or after that failed
 *  (before it begins, every tab is still to join). The samples answer null: every tab joined. */
export const VISIT_UPGRADE = {
  joining: { pending_tabs: 3480, total_tabs: 12000, waiting: null, needed_bytes: null },
  space: { pending_tabs: 12000, total_tabs: 12000, waiting: "space", needed_bytes: 1717986918 },
  backup: { pending_tabs: 12000, total_tabs: 12000, waiting: "backup", needed_bytes: null },
}

/** The sample detail of a session, wherever it lives. */
export function sessionSample(id) {
  const main = sample("session")
  return main.session.id === id ? main : sample(`session/${id}`)
}

export async function startApp() {
  const out = mkdtempSync(path.join(os.tmpdir(), "cake-web-test-"))
  await build({ root: web, configFile: path.join(web, "vite.config.ts"), logLevel: "silent", build: { outDir: out, emptyOutDir: true } })
  const server = await serve(out)
  // A browser that cannot start fails the tests with its error, once the server is closed and the build removed: a
  // server left listening keeps the test file's process alive, and node --test waits for it with no time limit.
  const browser = await launch().catch((error) => {
    server.close()
    rmSync(out, { recursive: true, force: true })
    throw error
  })
  const origin = `http://127.0.0.1:${server.address().port}`
  return {
    origin,
    browser,
    url: (route) => `${origin}/index.html${route}`,
    async close() {
      await browser.close()
      server.close()
      rmSync(out, { recursive: true, force: true })
    },
  }
}

/** How each agent avatar under `locator` is drawn: its body's outline (which blob) and its fill, as the browser paints
 *  them. */
export const avatarLooks = (locator) => locator.locator("svg.avatar").evaluateAll((avatars) => avatars.map((avatar) => {
  const body = avatar.querySelector('path[class^="f-avatar"]')
  return { d: body.getAttribute("d"), fill: getComputedStyle(body).fill }
}))

/** The grey Bot and Unknown use (--unsure), as the browser paints it. */
export const unsureGrey = (page) => page.evaluate(() => {
  const probe = document.createElement("span")
  probe.style.color = "var(--unsure)"
  document.body.append(probe)
  const grey = getComputedStyle(probe).color
  probe.remove()
  return grey
})

/** Once a scroll has landed: the browser tells the page about a scroll on the next frame, and a tooltip open by then
 *  closes on it (Radix closes tooltips on scroll), so a test focuses a trigger only after this. */
export const scrolled = (page) => page.evaluate(() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))))

/** A fresh tab at `width` (light, still: reduced motion), with every request it makes noted; in `style` when given, as
 *  the Style menu leaves it, else in the default a browser that picked nothing shows. */
export async function openTab(app, { width = 1280, style } = {}) {
  const context = await app.browser.newContext({ viewport: { width, height: 900 }, colorScheme: "light", reducedMotion: "reduce" })
  if (style) await pickStyle(context, style)
  const page = await context.newPage()
  // CAKE_CPU_THROTTLE=<rate>: the page runs on a CPU that many times slower (Chrome's CPU throttling), as on a busy
  // machine, where frames come far apart: the replay tests' clocks hold at 12 (player.mjs frameClock)
  const rate = Number(process.env.CAKE_CPU_THROTTLE || 1)
  if (rate > 1) await (await context.newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate })
  const requests = []
  page.on("request", (request) => requests.push(request.url()))
  return { page, requests, close: () => context.close() }
}
