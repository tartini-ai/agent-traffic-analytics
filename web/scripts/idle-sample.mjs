// Writes the sample of a long visit across six tabs with long idle stretches, for the dev, screenshot, visual and test
// servers (DESIGN.md §6.4): made up from the recorded samples in the shape such visits take. Tab 1 is the start of
// session 7f3a-c1 (a human, its first two replay chunks, 0:00 to 0:09); then nothing is recorded for 17 minutes. Codex
// in-app browser acts in Tabs 2 and 3, its runs a single moment each (one action), with the hand-off to it in Tab 2.
// Tab 4 opens a page and stays quiet for over a minute; 10 minutes later Tabs 5 and 6 each open a page and take one
// click, without runs (too few actions), as Tab 4. Only Tab 1 has a replay (the other tabs sent no page events). The
// rest is put together the way the API does it for a session of several tabs (agentcake/api/session_tabs.py): pages,
// actions and each tab's own verdict, reasons and runs, the verdict resting on Tab 2, the replay following the tab
// acted in. Usage: node scripts/idle-sample.mjs      (again whenever the samples it takes from change)
import { read, share, write } from "./sample-files.mjs"


export const IDLE_SAMPLE = "3c8e-50" // the session; its tabs are 7f3a-c1 (the recorded start) and 3c8e-52 … 3c8e-56
const human = read("session"), agent = read("session/6e0f-13"), quiet = read("session/2b9e-c4")
const ORIGIN = new URL(human.replay.start_url).origin
const LENGTH_MS = 2_205_000 // 36:45
const CHUNKS = human.replay.chunks.slice(0, 2) // Tab 1's replay: 0:00 to 0:09 of 7f3a-c1
const END_1 = CHUNKS[1].end_ms
const NAMED = { agent: agent.session.agent, agent_label: agent.session.agent_label, agent_category: agent.session.agent_category,
  certainty: agent.session.certainty }
const layer = (id, state, reasons = []) => ({ layer: id, state, reasons, percent: null, leans: null })
const TOO_FEW = [layer("name", "no_hit"), layer("verify", "off"), layer("environment", "no_hit"),
  layer("behavior", "unknown", [{ kind: "model", tone: "none", text: "The behavior model doesn't classify this session because it has too few actions.", detail: null }])]

// Each tab: its id, when it is open, its page, its actions (the first opens the page) and runs, its own verdict.
const TABS = [
  { id: "7f3a-c1", start: 0, end: END_1, path: "/demo?cat=Tops", who: "human", acts: [[140, "Open /demo?cat=Tops"], [4001, "Scroll"]],
    runs: [{ who: "human", start_ms: 0, end_ms: END_1 }], verdict: "human", percent: quiet.percent, layers: quiet.layers,
    summary: `A human was active from 0:00 to 0:09. Layers that reached the same classification: Behavior (${quiet.percent}% confidence).` },
  { id: "3c8e-52", start: 1_040_000, end: 1_068_000, path: "/demo?q=t-shirt", who: "agent",
    acts: [[1_040_000, "Open /demo?q=t-shirt"], [1_049_800, "Key press on #search"], [1_049_820, "Scroll"], [1_055_000, "Key press on #search"], [1_067_140, "Click “Classic T-shirt” (centre hit)"]],
    runs: [{ who: "unsure", start_ms: 1_067_100, end_ms: 1_067_100 }, { who: "agent", start_ms: 1_067_140, end_ms: 1_067_140 }], verdict: "agent", ...NAMED,
    percent: agent.percent, layers: agent.layers, summary: `${NAMED.agent} was active from 17:29 to 17:47. Layers that reached the same classification: Environment (99% confidence) and Behavior (88% confidence).` },
  { id: "3c8e-53", start: 1_068_900, end: 1_170_000, path: "/demo/product?id=classic-tee", who: "agent",
    acts: [[1_068_900, "Open /demo/product?id=classic-tee"], [1_093_500, "Key press on body"], [1_093_520, "Scroll"], [1_145_500, "Key press on body"], [1_168_000, "Key press on body"]],
    runs: [{ who: "unsure", start_ms: 1_104_000, end_ms: 1_104_000 }, { who: "agent", start_ms: 1_169_500, end_ms: 1_169_500 }], verdict: "agent", ...NAMED,
    percent: agent.percent, layers: agent.layers, summary: `${NAMED.agent} was active from 18:13 to 19:28. Layers that reached the same classification: Environment (99% confidence) and Behavior (88% confidence).` },
  { id: "3c8e-54", start: 1_480_000, end: 1_555_000, path: "/demo", who: "human", acts: [[1_480_000, "Open /demo"]], runs: [], verdict: "human", thin: true },
  { id: "3c8e-55", start: 2_160_000, end: 2_166_000, path: "/demo/cart", who: "human", acts: [[2_160_000, "Open /demo/cart"], [2_165_500, "Click “Checkout”"]], runs: [], verdict: "human", thin: true },
  { id: "3c8e-56", start: 2_199_500, end: LENGTH_MS, path: "/demo/checkout", who: "human", acts: [[2_199_500, "Open /demo/checkout"], [2_204_800, "Click “Place order”"]], runs: [], verdict: "human", thin: true },
]
const HANDOFF = { at_ms: 1_067_140, to: "agent" } // the human in Tab 1, then the agent in Tab 2: no judge marks it, the API does
const VERDICT_TAB = 1 // the surer of the two Agent tabs, the first of equals

const actions = TABS.flatMap((t, i) => t.acts.map(([at_ms, what]) => ({ at_ms, who: t.who, what, page: t.path, tab: i + 1 })))
const pages = TABS.map((t, i) => {
  const acted = t.acts.length - 1
  return { path: t.path, at_ms: t.acts[0][0], duration_ms: t.end - t.acts[0][0], actions: acted, who: acted ? t.who : null, tab: i + 1 }
})
const tabs = TABS.map((t, i) => ({
  id: t.id, tab: i + 1, start_ms: t.start, end_ms: t.end, verdict: t.verdict, evidence: t.thin ? "thin" : null,
  agent_turns: t.verdict === "agent" ? "agent_only" : null, agent: t.agent ?? null, agent_label: t.agent_label ?? null,
  agent_category: t.agent_category ?? null, certainty: t.certainty ?? null,
  percent: t.thin ? null : t.percent, summary: t.thin ? "Not enough actions to classify." : t.summary, layers: t.thin ? TOO_FEW : t.layers,
  segments: t.runs, handoffs: i === VERDICT_TAB ? [HANDOFF] : [],
  replay: i === 0 ? { start_ms: CHUNKS[0].start_ms, start_url: `${ORIGIN}${t.path}`, chunks: CHUNKS, missing: null }
    : { start_ms: t.start, start_url: `${ORIGIN}${t.path}`, chunks: [], missing: "none" },
}))
// Following the visitor, each tab from when it opens to when the next one does.
const follow = tabs.map((t, i) => ({ tab: t.id, start_ms: i === 0 ? 0 : t.start_ms, end_ms: tabs[i + 1]?.start_ms ?? LENGTH_MS }))
const rests = tabs[VERDICT_TAB]

write(`session/${IDLE_SAMPLE}`, {
  session: {
    id: IDLE_SAMPLE, verdict: "agent", evidence: null, agent_turns: "human_agent", ...NAMED, when: "Yesterday 11:02",
    duration_ms: LENGTH_MS, pages: pages.length, share: share(actions),
    tabs: tabs.map((t) => ({ tab: t.tab, start_ms: t.start_ms, end_ms: t.end_ms, segments: t.segments })),
  },
  title: `A human, then ${NAMED.agent}`, summary: rests.summary, percent: rests.percent,
  timeline: { duration_ms: LENGTH_MS, segments: tabs.flatMap((t) => t.segments), handoffs: [HANDOFF] },
  pages, layers: rests.layers, actions,
  replay: { ...tabs[0].replay, epoch_ms: human.replay.epoch_ms, handoff_lead_ms: human.replay.handoff_lead_ms },
  server: { pages: [], network: null, note: null },
  tabs, follow, verdict_tab: rests.id,
})
