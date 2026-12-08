// Replay timing and tab-source helpers (src/lib/replay-timing.ts, src/lib/replay-tabs.ts): resolving SPA page paths
// against a base origin, picking the open address at any moment across rrweb Meta events and session pages, finding
// the next stop after a moment, and keeping each tab's (and each tab part's) own pages isolated.
// Usage: node --test tests/
import assert from "node:assert/strict"
import { test } from "node:test"
import { addressAt, firstAfter, resolvePageUrl } from "../src/lib/replay-timing.ts"
import { sourcesOf } from "../src/lib/replay-tabs.ts"
import { sessionSample } from "./app.mjs"

test("resolvePageUrl resolves root-relative and relative paths against the base origin without corrupting hosts", () => {
  assert.equal(resolvePageUrl("/pricing", "https://shop.example/home?x=1"), "https://shop.example/pricing")
  assert.equal(resolvePageUrl("/checkout?plan=pro#pay", "http://127.0.0.1:7878/demo"), "http://127.0.0.1:7878/checkout?plan=pro#pay")
  assert.equal(resolvePageUrl("/pricing", "http://[::1]:7878/demo"), "http://[::1]:7878/pricing")
  assert.equal(resolvePageUrl("/docs/", "https://shop.example/a"), "https://shop.example/docs/")
  // double-slash, backslash and leading-space prefixes must never hijack the base host
  assert.equal(resolvePageUrl("//foo/bar", "https://shop.example/home"), "https://shop.example//foo/bar")
  assert.equal(resolvePageUrl("\\\\evil.com/phish", "https://shop.example/home"), "\\\\evil.com/phish")
  assert.equal(resolvePageUrl(" //evil.com/phish", "https://shop.example/home"), " //evil.com/phish")
  assert.equal(resolvePageUrl("sub/page?a=1", "https://shop.example/dir/index.html"), "https://shop.example/dir/sub/page?a=1")
  assert.equal(resolvePageUrl("", "https://shop.example/home?x=1"), "https://shop.example/home?x=1")
  assert.equal(resolvePageUrl("?tab=2", "https://shop.example/home?x=1"), "https://shop.example/home?tab=2")
  assert.equal(resolvePageUrl("#sec", "https://shop.example/home?x=1"), "https://shop.example/home?x=1#sec")
})

test("resolvePageUrl keeps full URLs verbatim and falls back cleanly on missing, malformed or opaque base URLs", () => {
  assert.equal(resolvePageUrl("https://other.example/login?next=%2F", "https://shop.example/"), "https://other.example/login?next=%2F")
  assert.equal(resolvePageUrl("http://localhost:3000/app", "https://shop.example/"), "http://localhost:3000/app")
  assert.equal(resolvePageUrl("app+custom://open/1", "https://shop.example/"), "app+custom://open/1")
  assert.equal(resolvePageUrl("about:blank", "https://shop.example/"), "about:blank")
  for (const base of ["", "not a url", "/relative/base", "about:blank", "data:text/html,hi", "file:///tmp/index.html"]) {
    assert.equal(resolvePageUrl("/pricing", base), "/pricing", `base=${JSON.stringify(base)}`)
    assert.equal(resolvePageUrl("sub/page", base), "sub/page", `relative path with base=${JSON.stringify(base)}`)
  }
})

test("addressAt follows SPA session pages forward, backward, and before rrweb Meta chunks arrive", () => {
  const metas = [{ ms: 100, href: "https://app.example/" }]
  const pages = [
    { at_ms: 100, path: "/" },
    { at_ms: 2000, path: "/pricing" },
    { at_ms: 5000, path: "/checkout?plan=pro" },
    { at_ms: 9000, path: "/" },
  ]
  const fallback = "https://app.example/initial"
  assert.equal(addressAt(metas, 0, fallback, pages), fallback)
  assert.equal(addressAt(metas, 100, fallback, pages), "https://app.example/")
  assert.equal(addressAt(metas, 1999, fallback, pages), "https://app.example/")
  assert.equal(addressAt(metas, 2000, fallback, pages), "https://app.example/pricing")
  assert.equal(addressAt(metas, 5000, fallback, pages), "https://app.example/checkout?plan=pro")
  assert.equal(addressAt(metas, 9000, fallback, pages), "https://app.example/")
  // backward seeks return to the earlier SPA route or landing Meta
  assert.equal(addressAt(metas, 2500, fallback, pages), "https://app.example/pricing")
  assert.equal(addressAt(metas, 500, fallback, pages), "https://app.example/")
  // before chunks load (no Meta events yet), session pages resolve against fallback
  assert.equal(addressAt([], 5000, "https://app.example/", pages), "https://app.example/checkout?plan=pro")
  assert.equal(addressAt([], 50, "https://app.example/", pages), "https://app.example/")
})

test("addressAt lets Meta win on equal or later times and resolves later SPA pages against a cross-origin reload", () => {
  const metas = [
    { ms: 100, href: "https://shop.example/" },
    { ms: 4000, href: "https://pay.example/start?ref=1" },
  ]
  const pages = [
    { at_ms: 100, path: "/" },
    { at_ms: 2000, path: "/pricing" },
    { at_ms: 4000, path: "/start" },
    { at_ms: 6000, path: "/confirm?ok=1" },
  ]
  assert.equal(addressAt(metas, 2500, "https://shop.example/", pages), "https://shop.example/pricing")
  // equal timestamp: full-reload Meta wins over SessionPage
  assert.equal(addressAt(metas, 4000, "https://shop.example/", pages), "https://pay.example/start?ref=1")
  assert.equal(addressAt(metas, 4500, "https://shop.example/", pages), "https://pay.example/start?ref=1")
  // SPA navigation after cross-origin reload resolves against the new origin
  assert.equal(addressAt(metas, 6000, "https://shop.example/", pages), "https://pay.example/confirm?ok=1")
})

test("addressAt tolerates out-of-order Meta arrivals, legacy 0.3.x sessions and omitted sessionPages", () => {
  // out-of-order Meta arrivals (chunk 2 loaded before chunk 0) must not overwrite a later Meta or SPA page
  const outOfOrderMetas = [
    { ms: 4000, href: "https://app.example/later" },
    { ms: 100, href: "https://app.example/earlier" },
  ]
  const outOfOrderPages = [
    { at_ms: 6000, path: "/spa-after" },
    { at_ms: 2000, path: "/spa-mid" },
  ]
  assert.equal(addressAt(outOfOrderMetas, 2500, "https://app.example/", outOfOrderPages), "https://app.example/spa-mid")
  assert.equal(addressAt(outOfOrderMetas, 4500, "https://app.example/", outOfOrderPages), "https://app.example/later")
  assert.equal(addressAt(outOfOrderMetas, 6500, "https://app.example/", outOfOrderPages), "https://app.example/spa-after")

  // legacy 0.3.x session: single SessionPage at 0, later full-page Meta events take over
  const legacyMetas = [
    { ms: 100, href: "https://legacy.example/" },
    { ms: 8000, href: "https://legacy.example/about" },
  ]
  assert.equal(addressAt(legacyMetas, 100, "https://legacy.example/", [{ at_ms: 0, path: "/" }]), "https://legacy.example/")
  assert.equal(addressAt(legacyMetas, 9000, "https://legacy.example/", [{ at_ms: 0, path: "/" }]), "https://legacy.example/about")

  // 3-argument call without sessionPages still works
  assert.equal(addressAt(legacyMetas, 1000, "https://legacy.example/fallback"), "https://legacy.example/")
  assert.equal(addressAt(legacyMetas, 50, "https://legacy.example/fallback"), "https://legacy.example/fallback")

  // page at_ms === 0 wins at ms = 0 (before a later Meta arrives or with no Metas at all)
  const atZero = [{ at_ms: 0, path: "/landing" }]
  assert.equal(addressAt([], 0, "https://app.example/fallback", atZero), "https://app.example/landing")
  assert.equal(addressAt([{ ms: 140, href: "https://app.example/loaded" }], 0, "https://app.example/fallback", atZero), "https://app.example/landing")
  assert.equal(addressAt([{ ms: 140, href: "https://app.example/loaded" }], 140, "https://app.example/fallback", atZero), "https://app.example/loaded")

  // duplicate same-timestamp session pages: later entry wins (rapid client-side redirect)
  const dupPages = [
    { at_ms: 2000, path: "/old" },
    { at_ms: 2000, path: "/redirected" },
  ]
  assert.equal(addressAt([{ ms: 100, href: "https://app.example/" }], 2000, "https://app.example/", dupPages), "https://app.example/redirected")
})

test("firstAfter finds the first moment after a moment in a sorted list, past equal ones", () => {
  const stops = [0, 20000, 20000, 68000]
  assert.equal(firstAfter(stops, -Infinity), 0, "before every stop: the first")
  assert.equal(firstAfter(stops, 0), 1, "a stop at the moment itself is not after it")
  assert.equal(firstAfter(stops, 19999.5), 1)
  assert.equal(firstAfter(stops, 20000), 3, "equal stops are passed together")
  assert.equal(firstAfter(stops, 68000), stops.length, "after the last stop: none")
  assert.equal(firstAfter([], 5), 0, "no stops")
})

test("sourcesOf keeps all pages on a single-tab session where page.tab is undefined", () => {
  const single = sessionSample("6e0f-13")
  assert.equal(single.tabs, undefined)
  assert.ok(single.pages.length > 1 && single.pages.every((p) => p.tab === undefined))
  const sources = sourcesOf(single)
  assert.equal(sources.length, 1)
  assert.equal(sources[0].tab, null)
  assert.deepEqual(sources[0].pages, single.pages)
})

test("sourcesOf isolates each tab's pages in a multi-tab session and partitions disjoint multi-part tabs", () => {
  const multi = sessionSample("4c2d-71")
  const pages = [
    { path: "/tab1-home", at_ms: 140, duration_ms: 10000, actions: 1, who: "human", tab: 1 },
    { path: "/tab1-pricing", at_ms: 15000, duration_ms: 40000, actions: 2, who: "agent", tab: 1 },
    { path: "/tab2-checkout", at_ms: 25000, duration_ms: 30000, actions: 2, who: "agent", tab: 2 },
  ]
  const sources = sourcesOf({ ...multi, pages })
  assert.deepEqual(sources[0].pages.map((p) => p.path), ["/tab1-home", "/tab1-pricing"])
  assert.deepEqual(sources[1].pages.map((p) => p.path), ["/tab2-checkout"])

  // a tab split into two disjoint parts after >=30 min idle gets only its own part's pages
  const part1 = { ...multi.tabs[0], id: "t1-a", tab: 1, start_ms: 0, end_ms: 10_000 }
  const tab2 = { ...multi.tabs[1], id: "t2-a", tab: 2, start_ms: 20_000, end_ms: 30_000 }
  const part2 = { ...multi.tabs[0], id: "t1-b", tab: 1, start_ms: 2_000_000, end_ms: 2_050_000 }
  const splitPages = [
    { path: "/early-a", at_ms: 500, duration_ms: 5000, actions: 1, who: "human", tab: 1 },
    { path: "/early-b", at_ms: 10_000, duration_ms: 0, actions: 0, who: null, tab: 1 },
    { path: "/other-tab", at_ms: 21_000, duration_ms: 5000, actions: 1, who: "agent", tab: 2 },
    { path: "/resumed-a", at_ms: 2_000_500, duration_ms: 10_000, actions: 1, who: "human", tab: 1 },
    { path: "/resumed-b", at_ms: 2_020_000, duration_ms: 10_000, actions: 1, who: "agent", tab: 1 },
  ]
  const splitSources = sourcesOf({ ...multi, tabs: [part1, tab2, part2], pages: splitPages })
  assert.deepEqual(splitSources[0].pages.map((p) => p.path), ["/early-a", "/early-b"])
  assert.deepEqual(splitSources[1].pages.map((p) => p.path), ["/other-tab"])
  assert.deepEqual(splitSources[2].pages.map((p) => p.path), ["/resumed-a", "/resumed-b"])

  // overlapping synthetic multi-part tabs (same tab number, overlapping windows) keep their tab's pages intact
  const overlapLater = { ...multi.tabs[1], tab: 1 }
  const overlapSources = sourcesOf({ ...multi, tabs: [multi.tabs[0], overlapLater], pages })
  assert.deepEqual(overlapSources[0].pages.map((p) => p.path), ["/tab1-home", "/tab1-pricing"])
  assert.deepEqual(overlapSources[1].pages.map((p) => p.path), ["/tab1-home", "/tab1-pricing"])

  // a tab with no matching entries in d.pages gets an empty pages list
  const emptyTab = { ...multi.tabs[1], id: "t3-empty", tab: 3 }
  const withEmpty = sourcesOf({ ...multi, tabs: [...multi.tabs, emptyTab], pages })
  assert.deepEqual(withEmpty[2].pages, [])
})
