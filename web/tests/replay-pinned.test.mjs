// A tab picked in the tab menu, in Chromium against the built app and the recorded samples: the replay shows that tab's
// own replay, its parts in turn. Play after a jump that ended inside the tab's tail plays the rest of that tail, as Play
// after a pause there does; Play past the end of a part goes on with the tab's next part, as playback to that end does.
// A tab picked again where its replay ended, past the length of a session that grew, shows that end.
// Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { after, before, test } from "node:test"
import { sessionSample, startApp } from "./app.mjs"
import {
  TABS, WAIT_MS, address, ascending, clickTimelineAt, comesToShow, noteShown, open, pickTab, position, positions, press, seekPaused,
  settled, tab2WithTail, tabShown,
} from "./player.mjs"

const PLAYED_MS = 300 // of playback that tells where it went on from
const SECOND_PART_TEXT = "Results for" // on the page Tab 2's replay opens with: a search's results (the first part: all products)
let app
before(async () => { app = await startApp() })
after(() => app?.close())

/** The TABS session as one tab in two parts: Tab 1's replay up to its second chunk's end (9.5 s), and after a quiet
 *  stretch, from 20 s, a second part (Tab 2's replay, as Tab 1's). */
function oneTabInTwoParts() {
  const d = sessionSample(TABS), [first, second] = d.tabs, chunks = first.replay.chunks.slice(0, 2)
  const part1 = { ...first, end_ms: chunks.at(-1).end_ms, replay: { ...first.replay, chunks } }
  return { d, part1, part2: second, detail: { ...d, tabs: [part1, { ...second, tab: 1 }] } }
}

test("a tab picked, Play after a jump into its replay's tail plays the rest of that tail from there", async () => {
  // playing, a jump past the replay's last event ends there at once (0.6.4's rule); no tab comes after it in this view,
  // and Play then plays on to where the tab's replay ends (its last page), not the session from its start
  const { d, lastMs, detail } = tab2WithTail()
  const tab = await open(app, TABS, { detail })
  try {
    await pickTab(tab.page, "Tab 2")
    await seekPaused(tab.page, lastMs - 1500, d.timeline.duration_ms)
    await tabShown(tab.page, "Tab 2")
    await press(tab.page, "Play")
    const jump = await clickTimelineAt(tab.page, lastMs + 1000, d.timeline.duration_ms)
    await settled(tab.page)
    assert.equal(await position(tab.page), jump, "the jump ended where it went")
    await noteShown(tab.page)
    await press(tab.page, "Play")
    await settled(tab.page)
    const seen = await positions(tab.page)
    assert.ok(seen.every((at) => at >= jump) && ascending(seen), `it played on from the jump (${seen.join(", ")})`)
    assert.equal(await position(tab.page), lastMs + 3000, "to where Tab 2's last page starts")
  } finally { await tab.close() }
})

test("a tab picked, Play past the end of its first part goes on with its next part, as playback to that end does", async () => {
  const { d, part1, part2, detail } = oneTabInTwoParts()
  const gapMs = Math.round((part1.end_ms + part2.start_ms) / 2)
  const tab = await open(app, TABS, { detail })
  try {
    await pickTab(tab.page, "Tab 1")
    await seekPaused(tab.page, gapMs, d.timeline.duration_ms)
    await noteShown(tab.page)
    await press(tab.page, "Play")
    await tab.page.waitForFunction((ms) => window.shown.some(([at]) => at >= ms), part2.start_ms + PLAYED_MS, { timeout: WAIT_MS })
    const seen = await positions(tab.page)
    assert.ok(seen.every((at) => at >= gapMs) && ascending(seen), `it went on, not back to the first part's start (${seen.join(", ")})`)
    assert.equal(await comesToShow(tab.page, { text: SECOND_PART_TEXT }), true, "the frame shows the second part's page")
  } finally { await tab.close() }
})

/** The TABS session as read while it still grew: its length ends 300 ms before Tab 1's replay's last event, where a last
 *  page of Tab 1 opens (at the session's end the playhead stands at the length, the frame at the replay's end). */
function grownSession() {
  const d = sessionSample(TABS), lastMs = d.tabs[0].replay.chunks.at(-1).end_ms, durationMs = lastMs - 300
  const pages = [...d.pages, { path: "/demo/thanks", at_ms: lastMs, duration_ms: 1000, actions: 0, who: "agent", tab: 1 }]
  return { lastMs, durationMs, detail: { ...d, pages, timeline: { ...d.timeline, duration_ms: durationMs } } }
}

test("a tab picked again where its replay ended, past the length of a session that grew, shows that end", async () => {
  const { lastMs, durationMs, detail } = grownSession()
  const tab = await open(app, TABS, { detail })
  try {
    await pickTab(tab.page, "Tab 1")
    await seekPaused(tab.page, lastMs - 1500, durationMs)
    await tabShown(tab.page, "Tab 1")
    await press(tab.page, "Play")
    await settled(tab.page)
    assert.match(await address(tab.page), /\/demo\/thanks$/, "playback ends on Tab 1's last page")
    await pickTab(tab.page, "Tab 2")
    await tabShown(tab.page, "Tab 2")
    await pickTab(tab.page, "Tab 1")
    await tabShown(tab.page, "Tab 1")
    await settled(tab.page)
    assert.match(await address(tab.page), /\/demo\/thanks$/, "Tab 1 opens where its replay ended, not at the session's length")
  } finally { await tab.close() }
})
