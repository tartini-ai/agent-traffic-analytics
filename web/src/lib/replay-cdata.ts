// A replay recorded before AgentCake 0.6.9 can hold CDATA sections: the text of a page of XML, or the styles of an SVG
// file that a script put into a page. rrweb's player can't make one in a page: the replay didn't open, or lacked the
// file. They become the text nodes that cake.js records them as since (privacy.js).
import type { ReplayEvent } from "@/data/types"

const FULL_SNAPSHOT = 2, INCREMENTAL = 3 // rrweb's EventType
const MUTATION = 0 // rrweb's IncrementalSource.Mutation
const TEXT = 3, CDATA = 4 // rrweb's NodeType

const listed = (value: unknown): unknown[] => (Array.isArray(value) ? value : [])
const told = (value: unknown) => (typeof value === "object" && value !== null ? value as Record<string, unknown> : {})

/** The events, with their CDATA sections as text; changed in place. An upload may hold anything, so what isn't a node is
 *  passed over: the player says what it makes of it. */
export function cdataAsText(events: ReplayEvent[]) {
  const nodes: unknown[] = []
  for (const event of events) {
    const data = told(event.data)
    if (event.type === FULL_SNAPSHOT) nodes.push(data.node)
    else if (event.type === INCREMENTAL && data.source === MUTATION) for (const add of listed(data.adds)) nodes.push(told(add).node)
  }
  while (nodes.length) {
    const node = told(nodes.pop())
    if (node.type === CDATA) node.type = TEXT
    for (const child of listed(node.childNodes)) nodes.push(child)
  }
  return events
}
