// Where a replay is, on the session's own clock: which chunks the player needs for a moment, where "Jump to
// hand-off" goes, who the cursor belongs to and the page's address at a moment. Plain functions over the API's numbers
// (src/data/types.ts); the player itself (./replay-engine.ts, for React ./use-replay.ts) is a thin layer over rrweb-player.
import type { Actor, Handoff, ReplayEvent, ReplayInfo, Segment, SessionPage } from "@/data/types"

type Chunks = ReplayInfo["chunks"]

/** rrweb's event type for a page's address and window size (rrweb EventType.Meta). */
export const RRWEB_META = 4
/** rrweb's event type for a whole page (rrweb EventType.FullSnapshot): with none, the player has only the pointer and
 *  the clicks to show. */
export const RRWEB_FULL_SNAPSHOT = 2
/** A jump this close to where the player already is counts as "already there", so pressing again moves on. */
const SAME_MOMENT_MS = 500

/** The chunk a moment falls in: the last one that starts at or before it (the first one for a moment before any). */
export function chunkAt(chunks: Chunks, ms: number): number {
  let found = 0
  chunks.forEach((chunk, n) => { if (chunk.start_ms <= ms) found = n })
  return found
}

/** Where a moment would go in a sorted list of moments: the index of the first one after it (the list's length when
 *  none is). */
export function firstAfter(sorted: readonly number[], ms: number): number {
  let low = 0, high = sorted.length
  while (low < high) {
    const mid = (low + high) >> 1
    if (sorted[mid] <= ms) low = mid + 1
    else high = mid
  }
  return low
}

/** The last chunk the player must have to show a moment and play on from it: the chunk the moment falls in and the
 *  next one, so the next chunk is there before playback reaches it; never the whole replay at once. -1: no chunks. */
export const lastChunkFor = (chunks: Chunks, ms: number) => Math.min(chunks.length - 1, chunkAt(chunks, ms) + 1)

/** Where "Jump to hand-off" starts the player: leadMs before the next hand-off ahead of the playhead, round to the first
 *  one after the last; never before the session's start. null when the session has no hand-off. */
export function handoffJump(handoffs: Handoff[], playheadMs: number, leadMs: number): number | null {
  if (!handoffs.length) return null
  const starts = handoffs.map((h) => Math.max(0, h.at_ms - leadMs))
  return starts.find((start) => start > playheadMs + SAME_MOMENT_MS) ?? starts[0]
}

/** Who acted at a moment, if anyone did (a moment between two segments belongs to no one). */
export const actorAt = (segments: Segment[], ms: number): Actor | undefined =>
  segments.find((s) => s.start_ms <= ms && ms < s.end_ms)?.who

/** A page address and the moment it opened, from one rrweb Meta event. */
export type PageAt = { ms: number; href: string }

/** The pages a run of events opened (their Meta events), on the session's clock. */
export function pagesIn(events: ReplayEvent[], epochMs: number): PageAt[] {
  return events.filter((e) => e.type === RRWEB_META && typeof e.data.href === "string").map((e) => ({ ms: e.timestamp - epochMs, href: e.data.href as string }))
}

/** When a run of events first holds a whole page, on the session's clock; Infinity when it holds none. */
export function firstPageIn(events: ReplayEvent[], epochMs: number): number {
  const page = events.find((e) => e.type === RRWEB_FULL_SNAPSHOT)
  return page ? page.timestamp - epochMs : Infinity
}

const HAS_SCHEME = /^[a-z][a-z0-9+.-]*:\/\//i
const HAS_ANY_SCHEME = /^[a-z][a-z0-9+.-]*:/i

/** Resolves a page path (or full URL) against a base URL's origin, keeping full URLs intact and falling back safely
 *  when the base URL is missing, invalid or opaque (such as about:blank). */
export function resolvePageUrl(path: string, baseUrl: string): string {
  if (HAS_SCHEME.test(path)) return path
  try {
    const base = new URL(baseUrl)
    if (base.origin !== "null") {
      if (path.startsWith("/")) return base.origin + path
      const resolved = new URL(path, base)
      return resolved.origin === base.origin || HAS_ANY_SCHEME.test(path.trimStart()) ? resolved.href : path
    }
  } catch {
    // baseUrl is missing, relative or malformed; fall back to path itself
  }
  return path
}

/** The address of the page open at a moment: the latest rrweb Meta event or session page at or before it (Meta wins on
 *  equal or later times; a session page resolves against the latest Meta's origin or `fallback`), else `fallback`. */
export function addressAt(metas: readonly PageAt[], ms: number, fallback: string,
  sessionPages: readonly Pick<SessionPage, "at_ms" | "path">[] = []): string {
  let meta: PageAt | undefined
  for (const m of metas) if (m.ms <= ms && (meta === undefined || m.ms >= meta.ms)) meta = m
  let page: Pick<SessionPage, "at_ms" | "path"> | undefined
  for (const p of sessionPages) if (p.at_ms <= ms && (page === undefined || p.at_ms >= page.at_ms)) page = p
  if (page && (meta === undefined || page.at_ms > meta.ms)) return resolvePageUrl(page.path, meta?.href ?? fallback)
  return meta?.href ?? fallback
}

/** A moment kept inside the session: 0 … duration. */
export const clampMs = (ms: number, durationMs: number) => Math.min(Math.max(0, ms), durationMs)

/** Where playback ends, on the session's clock, after the replay's last event so far (lastMs): in a replay that is all
 *  there, the later of that event and the start of the tab's last page (a route's path record can be timed a clock step
 *  after the event that showed it; a page start counts up to the session's length, the last event wherever it is, as in
 *  a session that grew after its page was read); in a replay cut short, its last event (what came after it was not
 *  recorded). */
export function playbackEnd(lastMs: number, cutShort: boolean, pages: readonly Pick<SessionPage, "at_ms">[], durationMs: number) {
  return cutShort ? lastMs : pages.reduce((end, page) => Math.max(end, clampMs(page.at_ms, durationMs)), lastMs)
}
