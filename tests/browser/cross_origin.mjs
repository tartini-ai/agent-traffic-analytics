// cross_origin.mjs — the subdomain route in a real browser: the website's pages on one origin, AgentCake on another.
// A scratch `agentcake serve` (its own CAKE_HOME and free ports) runs with the server settings of the subdomain route:
// the public listener on 127.0.0.1, path_prefix /cake, trust_lb, site_domain example.localhost and public_url
// http://cake.example.localhost:<port>. In front of it a stand-in for Caddy (deploy/Caddyfile) forwards only the page
// script and collect, answers 404 to anything else, writes the visitor's address and protocol into the headers
// AgentCake trusts, removes the others, and counts every request it gets by method. Every page of the test website
// carries exactly the line the settings API gives (script_tag), so it loads cake.js from the subdomain. Chromium opens
// the website on www.example.localhost (*.localhost is this computer to Chrome), stays, follows a link to a second
// page and stays again; cake.js then sends a batch whose answer the front door holds back (a slow machine), and the
// visit ends once every upload made has its answer; then the same from shop.elsewhere.localhost, a site that is not
// the website. Written to
// <out>/cross-origin.json: per visit, every upload the browser made and the batches they carried (answered, failed,
// never seen to end, copies of a batch already sent; an upload of a page already left that the browser never saw end
// has AgentCake's answer at the front door, see answerOf), the batches parked in sessionStorage at the end, CORS errors
// in the console; the requests the front door got, a preflight among them, and the batches it passed on with every
// answer AgentCake gave to each (the batches unanswered, answered more than once, answered otherwise than 204), counted
// again there because the browser's own list can miss the keepalive batches a page sends as it is left; and what
// AgentCake kept: the session's origin, whether the session list shows it, and the batches that reached it kept other
// than once. Batches are counted by their key, page view and number (pv:seq): cake.js sends a batch it parked again
// when it cannot know that the first upload arrived (transport.js), so a batch can arrive twice, each answered, and
// AgentCake keeps one copy (collect_store.py). Nothing leaves 127.0.0.1.
// With --mutate (the check of the checks: test_cross_origin.py's CaughtWhenBroken) the front door breaks what those
// checks guard, in the website's visit only: it swallows the first batch a page sends as it is left, neither passing
// it on nor answering it; passes the first other batch on to AgentCake a second time, as a copy of its own, which must
// still pass; and answers the next one 204 itself without passing it on, so AgentCake never keeps it. The report names
// all three (mutated).
//
//   node tests/browser/cross_origin.mjs --out <folder> [--mutate]   (playwright-core: CAKE_PLAYWRIGHT; Chromium: chromium.mjs)
import { execFileSync, spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import http from "node:http"
import { createRequire } from "node:module"
import net from "node:net"
import os from "node:os"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { executablePath } from "./chromium.mjs"
import { argument, batchOf, pause } from "./revisit_kit.mjs"

const here = path.dirname(fileURLToPath(import.meta.url))
const repo = path.join(here, "..", "..")
const require = createRequire(import.meta.url)
const { chromium } = require(process.env.CAKE_PLAYWRIGHT || path.join(repo, "web", "node_modules", "playwright-core"))
const data = (name) => JSON.parse(readFileSync(path.join(repo, "agentcake", "data", name), "utf8"))
const LB_HEADERS = data("lb_headers.json").headers // what AgentCake believes with trust_lb (netfacts.py)
const STORAGE = data("cakejs.json").script.storage // cake.js's sessionStorage keys: the session id, parked batches
const PYTHON = process.env.CAKE_PYTHON || "python3"
const AGENTCAKE = path.join(repo, "agentcake", "__main__.py")
const LOOPBACK = "127.0.0.1"
const SITE_KEY = "ck_crossorigin"
const PREFIX = "/cake"
const SITE_DOMAIN = "example.localhost"
const VISITS = [["site", `www.${SITE_DOMAIN}`], ["other", "shop.elsewhere.localhost"]] // the website, then another site
const ANSWERED = 204 // collect's answer to a batch it took
const EXIT = "exit" // the why of a batch cake.js sends as its page is left (transport.js)
const CORS_HEADERS = "access-control-" // the answer's CORS headers (the Fetch standard), as Node names them
const DWELL_MS = 6000 // cake.js sends every 2 s and sends a batch again on its next tick: three ticks on each page
const FIRST_UPLOAD_TIMEOUT_MS = 30000
const LATE_ANSWER_MS = 1000 // the answer to the visit's last upload: longer than closing the browser context takes
const START_TIMEOUT_MS = 15000
const POLL_MS = 50
const QUIET_MS = 500 // how long no request reaches the front door before a visit's requests there are counted
const QUERY = "import json, sqlite3, sys\ncon = sqlite3.connect(sys.argv[1])\n" +
  "print(json.dumps(con.execute(sys.argv[2], json.loads(sys.argv[3])).fetchall()))"

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.on("error", reject)
    server.listen(0, LOOPBACK, () => { const { port } = server.address(); server.close(() => resolve(port)) })
  })
}

function listen(server) {
  return new Promise((resolve) => server.listen(0, LOOPBACK, () => resolve(server.address().port)))
}

async function until(test, timeoutMs, what) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    if (await test()) return
    await pause(POLL_MS)
  }
  throw new Error(`${what} within ${timeoutMs} ms`)
}

/** `agentcake serve` with the subdomain route's settings; public_url names the front door, which isn't up yet. */
async function startCake(frontPort) {
  const home = mkdtempSync(path.join(os.tmpdir(), "agentcake-cross-origin-"))
  const [localPort, publicPort] = [await freePort(), await freePort()]
  const env = { ...process.env, CAKE_HOME: home, CAKE_PORT: String(localPort) }
  for (const [key, value] of [["site_key", SITE_KEY], ["public_listen", `${LOOPBACK}:${publicPort}`], ["path_prefix", PREFIX],
    ["trust_lb", "true"], ["site_domain", SITE_DOMAIN], ["public_url", `http://cake.${SITE_DOMAIN}:${frontPort}`],
    ["lists_auto_update", "false"]]) {  // a test never goes online (agentcake/updates.py)
    execFileSync(PYTHON, ["-I", AGENTCAKE, "config", "set", key, value], { env, stdio: "ignore" })
  }
  const child = spawn(PYTHON, ["-I", AGENTCAKE, "serve"], { env, stdio: ["ignore", "pipe", "pipe"] })
  let output = ""
  child.stdout.on("data", (chunk) => { output += chunk })
  child.stderr.on("data", (chunk) => { output += chunk })
  const local = `http://${LOOPBACK}:${localPort}`
  const cake = {
    local, publicPort,
    get: async (route) => (await fetch(local + route)).json(),
    rows: (sql, args) => JSON.parse(execFileSync(PYTHON, ["-I", "-c", QUERY, path.join(home, "cake.db"), sql, JSON.stringify(args)],
      { encoding: "utf8" })),
    stop: async () => {
      if (child.exitCode === null) { child.kill("SIGTERM"); await new Promise((resolve) => child.once("exit", resolve)) }
      rmSync(home, { recursive: true, force: true })
      return output
    },
  }
  await until(async () => {
    if (child.exitCode !== null) throw new Error(`agentcake serve stopped: ${output}`)
    try {
      const answer = await fetch(`${local}/api/health`)
      await answer.arrayBuffer() // left unread, it can end Node.js once the server closes the connection
      return answer.ok
    } catch { return false }
  }, START_TIMEOUT_MS, "agentcake serve did not answer")
  return cake
}

/** The stand-in for Caddy in front of AgentCake's public listener, on frontPort. It reads each request whole before it
 * passes it on, and keeps for each the batch it carries, cake.js's why, and AgentCake's answer (status; settled once
 * nothing more is to come); lastArrival is when the last request reached it. With mutate, it swallows the first exit
 * batch (neither passed on nor answered), passes the first other batch on a second time, once AgentCake has answered
 * it, as an entry of its own whose answer goes nowhere, and answers the next other batch it has not seen before 204
 * itself, never passing it on (mutated names all three). */
async function startFrontDoor(frontPort, publicPort, forwarded, mutate) {
  const requests = [], swallowed = [], mutated = { swallowed: null, answered_twice: null, answered_by_the_door: null }
  const server = http.createServer((request, answer) => {
    const where = new URL(request.url, "http://front.door").pathname
    const seen = { method: request.method, path: where, batch: null, why: null, status: null, settled: false }
    requests.push(seen)
    door.lastArrival = Date.now()
    if (!forwarded.includes(where)) { seen.settled = true; answer.writeHead(404); answer.end(); return }
    const chunks = []
    request.on("data", (chunk) => chunks.push(chunk))
    request.on("close", () => { if (!request.complete) seen.settled = true }) // cut short by the browser: nothing to pass on
    request.on("end", () => {
      const body = Buffer.concat(chunks)
      const batch = batchOf(body)
      seen.batch = batch ? `${batch.pv}:${batch.seq}` : null
      seen.why = batch?.why ?? null
      if (mutate && seen.batch && seen.why === EXIT && mutated.swallowed === null) {
        mutated.swallowed = seen.batch
        seen.settled = true
        swallowed.push(answer)
        return
      }
      const other = mutate && seen.batch !== null && seen.why !== EXIT
      // answered as AgentCake answers, with the CORS headers of an answer it gave already, so the page reads it; not a
      // batch cake.js sent again (parked, then sent by the next page), whose first upload AgentCake kept already
      if (other && door.cors && mutated.answered_by_the_door === null && mutated.answered_twice !== null &&
          !requests.some((r) => r !== seen && r.batch === seen.batch)) {
        mutated.answered_by_the_door = seen.batch
        seen.status = ANSWERED
        seen.settled = true
        answer.writeHead(ANSWERED, door.cors)
        answer.end()
        return
      }
      const again = other && mutated.answered_twice === null
      if (again) mutated.answered_twice = seen.batch
      forward(request, body, seen, answer, again)
    })
  })
  // passes the request on, and AgentCake's answer to the browser (to nobody when answer is null); with again, the same
  // request once more after that, as an entry of its own
  function forward(request, body, seen, answer, again) {
    const headers = { ...request.headers }
    for (const name of Object.values(LB_HEADERS)) delete headers[name.toLowerCase()]
    headers[LB_HEADERS.ip.toLowerCase()] = request.socket.remoteAddress
    headers[LB_HEADERS.proto.toLowerCase()] = `HTTP/${request.httpVersion}`
    const upstream = http.request({ host: LOOPBACK, port: publicPort, method: request.method, path: request.url, headers }, (reply) => {
      seen.status = reply.statusCode
      if (seen.batch && reply.statusCode === ANSWERED) {
        door.cors = Object.fromEntries(Object.entries(reply.headers).filter(([name]) => name.startsWith(CORS_HEADERS)))
      }
      reply.on("end", () => {
        seen.settled = true
        if (!again) return
        const copy = { ...seen, status: null, settled: false }
        requests.push(copy)
        door.lastArrival = Date.now()
        forward(request, body, copy, null, false)
      })
      if (!answer) { reply.resume(); return }
      const pass = () => { answer.writeHead(reply.statusCode, reply.headers); reply.pipe(answer) }
      if (door.late) setTimeout(pass, door.late)
      else pass()
    })
    upstream.on("error", () => {
      seen.settled = true
      if (answer && !answer.headersSent) { answer.writeHead(502); answer.end() }
    })
    upstream.end(body)
  }
  await new Promise((resolve) => server.listen(frontPort, LOOPBACK, resolve))
  const close = () => { for (const answer of swallowed) answer.socket?.destroy(); server.close() }
  // late: ms each answer is held back; cors: the CORS headers of AgentCake's last answer to a batch
  const door = { requests, mutated, lastArrival: 0, late: 0, cors: null, close }
  return door
}

/** The test website: two pages, each with the line in its head, linking to each other. */
async function startSite(line) {
  const page = (title, next) => `<!doctype html><html><head><meta charset="utf-8"><title>${title}</title>${line}</head>` +
    `<body><h1>${title}</h1><p>A page of the website.</p><a id="next" href="${next}">Next page</a></body></html>`
  const server = http.createServer((request, answer) => {
    answer.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" })
    answer.end(request.url.startsWith("/next") ? page("Second page", "/") : page("Home", "/next"))
  })
  return { port: await listen(server), close: () => server.close() }
}

/** The answer to an upload, or null while it has none: the status the browser saw, once it saw the upload end. An
 * upload of a page already left (its page view, pv, is not openPv's) that the browser never saw answered, never seen
 * to end or seen to fail once the page was left (leftMs, when the link was followed: cut short with the page), has
 * AgentCake's answer to the batch at the front door instead (one seen to fail before is a failure): cake.js sends a
 * page's last batches with keepalive as the page is left and never reads their answer, a batch too big for keepalive
 * dies with the page (parked first, the next page sends it again), and Playwright reports such a request unreliably.
 * On this computer it reports none of them; a run on a GitHub macOS machine counted one upload unanswered (10 of
 * 11), taken to be such a batch, though its report could not say which upload it was (open_pv and never_seen_to_end
 * now do). Holding back AgentCake's answer to such a batch until the next page has taken its place did not make that
 * happen here. A batch that a page parked and the next page sent again keeps the first page's pv and counts the same
 * way; an answer it never got leaves it parked (parked_at_the_end). */
function answerOf(upload, openPv, front, leftMs) {
  const cutShort = upload.failed !== null && leftMs !== null && upload.ended_ms >= leftMs
  if (upload.ended_ms !== null && !cutShort) return upload.status
  if (upload.pv === null || openPv === null || upload.pv === openPv) return null
  return front.requests.find((r) => r.batch === upload.id && r.status !== null)?.status ?? null
}

async function visit(browser, cake, front, site, [name, host], collectPath) {
  const context = await browser.newContext()
  const page = await context.newPage()
  const uploads = [], corsErrors = [], began = Date.now()
  page.on("request", (request) => {
    if (new URL(request.url()).pathname !== collectPath) return
    const batch = batchOf(request.postDataBuffer())
    uploads.push({ request, method: request.method(), id: batch ? `${batch.pv}:${batch.seq}` : null, pv: batch?.pv ?? null,
      why: batch?.why ?? null, made_ms: Date.now() - began, ended_ms: null, status: null, failed: null })
  })
  page.on("requestfinished", async (request) => {
    const upload = uploads.find((u) => u.request === request)
    if (!upload) return
    upload.status = (await request.response())?.status() ?? null
    upload.ended_ms = Date.now() - began
  })
  page.on("requestfailed", (request) => {
    const upload = uploads.find((u) => u.request === request)
    if (!upload) return
    upload.ended_ms = Date.now() - began
    upload.failed = request.failure()?.errorText || "failed"
  })
  page.on("console", (message) => { if (/CORS|Access-Control/.test(message.text())) corsErrors.push(message.text()) })
  const before = front.requests.length
  const origin = `http://${host}:${site.port}`
  let pvsBeforeTheLink = new Set(), leftMs = null
  for (const where of ["/", "/next"]) {
    const answeredBefore = uploads.filter((u) => u.status === ANSWERED).length
    if (where === "/") await page.goto(`${origin}/`)
    else {
      pvsBeforeTheLink = new Set(uploads.map((u) => u.pv))
      leftMs = Date.now() - began
      await page.click("#next")
    }
    await until(() => uploads.filter((u) => u.status === ANSWERED).length > answeredBefore, FIRST_UPLOAD_TIMEOUT_MS,
      `no upload of ${origin}${where} was answered`)
    await pause(DWELL_MS)
  }
  // Last, cake.js sends a batch whose answer comes late: something to send, then its upload.
  front.late = LATE_ANSWER_MS
  const sentBefore = uploads.length
  await page.mouse.move(200, 200)
  await until(() => uploads.length > sentBefore, FIRST_UPLOAD_TIMEOUT_MS, `no upload of ${origin}/next after the stay`)
  // Every upload made so far gets its answer, or fails, before the visit counts them: one still under way as the
  // context closes is never seen to end. The batches the page sends as it is left are counted at the front door.
  // the page still open: the second, whose pv is first seen after the link was followed (a batch the first page
  // parked, sent again by the second, keeps the first page's pv)
  const openPv = uploads.filter((u) => u.pv !== null && !pvsBeforeTheLink.has(u.pv)).at(-1)?.pv ?? null
  const deadline = Date.now() + FIRST_UPLOAD_TIMEOUT_MS
  while (Date.now() < deadline && !uploads.every((u) => answerOf(u, openPv, front, leftMs) !== null || u.failed)) await pause(POLL_MS)
  const made = uploads.slice()
  const stored = await page.evaluate((keys) => ({ session: sessionStorage.getItem(keys.session), parked: sessionStorage.getItem(keys.pending) }), STORAGE)
  const scriptSrc = await page.evaluate(() => document.querySelector("script[data-site]").src)
  await context.close()
  front.late = 0
  // every request reaches the door, and every answer AgentCake gives there is in, before they are counted: a batch the
  // page sent as the context closed may still be on its way (the door is quiet for QUIET_MS first)
  const settleBy = Date.now() + FIRST_UPLOAD_TIMEOUT_MS
  const settled = () => Date.now() - front.lastArrival >= QUIET_MS && front.requests.slice(before).every((r) => r.settled)
  while (Date.now() < settleBy && !settled()) await pause(POLL_MS)
  const posts = made.filter((u) => u.method === "POST")
  const ids = posts.map((u) => u.id).filter(Boolean)
  // the uploads by the batch they carry: one batch, several uploads when cake.js sent it again (an upload whose body
  // holds no batch is one of its own)
  const byBatch = new Map()
  posts.forEach((u, i) => { const key = u.id ?? `upload ${i}`; byBatch.set(key, [...(byBatch.get(key) || []), u]) })
  const sent = [...byBatch.values()]
  const answered = (u) => answerOf(u, openPv, front, leftMs) === ANSWERED
  const atTheDoor = front.requests.slice(before)
  const passedOn = atTheDoor.map((r) => r.batch).filter(Boolean)
  const reached = [...new Set(passedOn)]
  const answersTo = (id) => atTheDoor.filter((r) => r.batch === id && r.status !== null).map((r) => r.status)
  // AgentCake's rows for the batches that reached the door: its key, (s, pv, seq), keeps one copy of a batch sent twice
  const pvs = [...new Set(reached.map((id) => id.split(":")[0]))]
  const rows = new Map(pvs.length ? cake.rows("SELECT pv || ':' || seq, COUNT(*) FROM batches WHERE pv IN " +
    `(${pvs.map(() => "?").join(", ")}) GROUP BY pv, seq`, pvs) : [])
  const session = stored.session
  const kept = cake.rows("SELECT origin FROM sessions WHERE id = ?", [session])
  // the session the tab session is in (a visit's id; its own id while it is in none) is what the list shows
  const [[visit] = [session]] = cake.rows("SELECT COALESCE(visit_id, session_id) FROM session_web WHERE session_id = ?", [session])
  const listed = (await cake.get("/api/sessions")).results.map((row) => row.id)
  return {
    name, page: origin, script_src: scriptSrc,
    browser: {
      uploads: posts.length,
      batches: sent.length,
      open_pv: openPv,
      // the batches one of whose uploads was answered 204
      answered: sent.filter((uploads) => uploads.some(answered)).length,
      // the uploads the browser did not see answered, of a page already left, that AgentCake answered at the door
      answered_at_the_door: posts.filter((u) => (u.ended_ms === null || u.failed) && answered(u)).map((u) => u.id),
      other_statuses: [...new Set(posts.map((u) => answerOf(u, openPv, front, leftMs)).filter((s) => s !== null && s !== ANSWERED))],
      // the uploads that failed, but for those cut short with a page already left that AgentCake answered at the door
      failed: posts.filter((u) => u.failed && !answered(u)).map((u) => u.failed),
      // what the browser never saw end, with AgentCake's answers to the same batch at the front door
      never_seen_to_end: posts.filter((u) => u.ended_ms === null).map((u) => ({ id: u.id, why: u.why, made_ms: u.made_ms,
        at_the_door: atTheDoor.filter((r) => r.batch === u.id).map((r) => r.status) })),
      copies_of_a_batch_already_sent: ids.length - new Set(ids).size,
      parked_at_the_end: stored.parked ? JSON.parse(stored.parked).length : 0,
      preflights: made.filter((u) => u.method === "OPTIONS").length,
      console_cors_errors: corsErrors,
    },
    front_door: {
      requests: atTheDoor.length,
      by_method: atTheDoor.reduce((count, r) => ({ ...count, [r.method]: (count[r.method] || 0) + 1 }), {}),
      not_forwarded: atTheDoor.filter((r) => r.path !== collectPath && r.path !== new URL(scriptSrc).pathname).length,
      batches: reached.length,
      copies_of_a_batch_already_sent: passedOn.length - reached.length,
      // AgentCake's answers to each batch, as the front door saw them: every upload of it is answered, 204 (a copy too)
      unanswered: reached.filter((id) => atTheDoor.some((r) => r.batch === id && r.status === null)),
      answered_more_than_once: reached.filter((id) => answersTo(id).length > 1),
      other_answers: [...new Set(passedOn.flatMap(answersTo).filter((s) => s !== ANSWERED))],
    },
    agentcake: {
      session_kept: kept.length === 1, origin: kept.length ? kept[0][0] : null, in_the_session_list: listed.includes(visit),
      // the batches answered 204 at the door that AgentCake does not keep once, with its rows for each
      not_kept_once: reached.filter((id) => answersTo(id).includes(ANSWERED) && rows.get(id) !== 1)
        .map((id) => ({ id, rows: rows.get(id) ?? 0 })),
    },
  }
}

async function main() {
  const out = argument("--out", null)
  if (!out) throw new Error("usage: node cross_origin.mjs --out <folder> [--mutate]")
  const mutate = process.argv.includes("--mutate")
  mkdirSync(out, { recursive: true })
  const frontPort = await freePort()
  const cake = await startCake(frontPort)
  let front = null, site = null, browser = null
  try {
    const { script_tag: line, site_domain: domain } = await cake.get("/api/settings")
    const scriptSrc = /src="([^"]+)"/.exec(line)[1]
    const collectPath = new URL(data("cakejs.json").script.collect_path, scriptSrc).pathname
    front = await startFrontDoor(frontPort, cake.publicPort, [new URL(scriptSrc).pathname, collectPath], mutate)
    site = await startSite(line)
    browser = await chromium.launch({ executablePath: executablePath(), headless: true })
    const visits = []
    for (const which of mutate ? VISITS.slice(0, 1) : VISITS) visits.push(await visit(browser, cake, front, site, which, collectPath))
    const report = { browser: browser.version(), line, site_domain: domain, visits, ...(mutate ? { mutated: front.mutated } : {}) }
    writeFileSync(path.join(out, "cross-origin.json"), JSON.stringify(report, null, 1) + "\n")
    for (const v of visits) {
      console.log(`${v.name.padEnd(5)} ${v.page}: ${v.browser.answered}/${v.browser.batches} batches answered ` +
        `(${v.browser.uploads} uploads), ${v.front_door.copies_of_a_batch_already_sent} copies of ` +
        `${v.front_door.batches} batches at the door (${v.front_door.unanswered.length} unanswered, ` +
        `${v.front_door.answered_more_than_once.length} answered twice, ${v.agentcake.not_kept_once.length} not kept once), ` +
        `${v.browser.parked_at_the_end} parked, ` +
        `${v.front_door.by_method.OPTIONS || 0} preflights; kept as ${v.agentcake.origin}, ` +
        `${v.agentcake.in_the_session_list ? "listed" : "not listed"}`)
    }
  } finally {
    await browser?.close()
    site?.close()
    front?.close()
    const output = await cake.stop()
    if (/Traceback/.test(output)) console.error(output)
  }
}

await main()
