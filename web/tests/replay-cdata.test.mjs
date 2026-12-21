// A replay's CDATA sections as the text nodes that rrweb's player can make (src/lib/replay-cdata.ts), in events as an
// upload may hold them: whatever isn't a node stays as it is, and what stands beside it is still changed. How such a
// replay plays: replay.test.mjs.
// Usage: node --test tests/   (npm test)
import assert from "node:assert/strict"
import { test } from "node:test"
import { cdataAsText } from "../src/lib/replay-cdata.ts"

const section = () => ({ type: 4, id: 3, textContent: "" })
const text = { type: 3, id: 3, textContent: "" }
const snapshot = (node) => ({ type: 2, timestamp: 1, data: { node } })
const mutation = (more) => ({ type: 3, timestamp: 2, data: { source: 0, texts: [], attributes: [], removes: [], ...more } })

test("a section is a text node wherever the page has it", () => {
  const events = [
    snapshot({ type: 0, id: 1, childNodes: [{ type: 2, id: 2, tagName: "style", childNodes: [section()] }, section()] }),
    mutation({ adds: [{ parentId: 2, nextId: null, node: section() }] }),
  ]
  cdataAsText(events)
  assert.deepEqual(events[0].data.node.childNodes, [{ type: 2, id: 2, tagName: "style", childNodes: [text] }, text])
  assert.deepEqual(events[1].data.adds[0].node, text)
})

test("an event that is no event of rrweb's stays as it is, and those beside it are changed", () => {
  const odd = [
    { type: 2, timestamp: 1, data: null }, { type: 2, timestamp: 1 }, snapshot(null), snapshot("text"), snapshot({ type: 0, childNodes: "none" }),
    mutation({}), mutation({ adds: null }), mutation({ adds: {} }), { type: 3, timestamp: 1, data: "text" },
  ]
  const mixed = snapshot({ type: 0, id: 1, childNodes: [section(), null, 7, "text", [], section()] })
  const adds = mutation({ adds: [{ node: section() }, null, {}, { node: null }, { node: section() }] })
  const events = [...structuredClone(odd), mixed, adds]
  assert.equal(cdataAsText(events), events)
  assert.deepEqual(events.slice(0, odd.length), odd)
  assert.deepEqual(mixed.data.node.childNodes, [text, null, 7, "text", [], text])
  assert.deepEqual(adds.data.adds, [{ node: text }, null, {}, { node: null }, { node: text }])
})
