// The page tests' helper (tests/app.mjs) when the browser cannot start. node --test waits for each test file's process
// with no time limit, so startApp() must fail with the browser's error and leave nothing that keeps the process alive:
// a server left listening once kept a run on GitHub waiting 28 minutes.
import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { mkdtempSync, readdirSync, rmSync } from "node:fs"
import os from "node:os"
import path from "node:path"
import { test } from "node:test"
import { fileURLToPath, pathToFileURL } from "node:url"

const app = pathToFileURL(path.join(path.dirname(fileURLToPath(import.meta.url)), "app.mjs")).href
/** How long the process may go on once startApp() has failed: time for its last callbacks, none for work. */
const GRACE_MS = 5000
/** The helper process's own limit, whatever happens (a build of the app on a busy machine takes a minute at most). */
const HELPER_LIMIT_MS = 150000
/** This test's limit: the helper's, and a little more to collect its exit. */
const TEST_LIMIT_MS = HELPER_LIMIT_MS + 30000
/** The helper's exit codes when it does not end by itself: still running after the grace, or at its limit. */
const STILL_RUNNING = 3
const AT_LIMIT = 4

/** Runs startApp() in a process of its own with env added; resolves to its exit code and what it printed. */
function startAppAlone(env) {
  const helper = `
    setTimeout(() => { console.log("at its limit"); process.exit(${AT_LIMIT}) }, ${HELPER_LIMIT_MS}).unref()
    const { startApp } = await import(${JSON.stringify(app)})
    try {
      const started = await startApp()
      console.log("started")
      await started.close()
    } catch (error) {
      console.log("failed: " + String(error.message).split("\\n")[0])
      setTimeout(() => { console.log("still running"); process.exit(${STILL_RUNNING}) }, ${GRACE_MS}).unref()
    }`
  const child = spawn(process.execPath, ["--input-type=module", "-e", helper], {
    env: { ...process.env, ...env },
    stdio: ["ignore", "pipe", "inherit"],
  })
  let printed = ""
  child.stdout.setEncoding("utf8").on("data", (text) => { printed += text })
  return new Promise((resolve, reject) => {
    child.on("error", reject)
    child.on("close", (code) => resolve({ code, printed }))
  })
}

test("startApp() whose browser cannot start fails with the browser's error, ends its process and leaves no build", { timeout: TEST_LIMIT_MS }, async () => {
  const temp = mkdtempSync(path.join(os.tmpdir(), "cake-app-test-"))
  try {
    const missing = path.join(temp, "no-browser")
    const { code, printed } = await startAppAlone({ CAKE_CHROME: missing, TMPDIR: temp, TMP: temp, TEMP: temp })
    assert.match(printed, /^failed: .*no-browser/m, `startApp() must fail with the browser's error; it printed:\n${printed}`)
    assert.equal(code, 0, `the process must end by itself once startApp() failed; it printed:\n${printed}`)
    assert.deepEqual(readdirSync(temp).filter((name) => name.startsWith("cake-web-test-")), [], "the scratch build folder is removed")
  } finally {
    rmSync(temp, { recursive: true, force: true })
  }
})
