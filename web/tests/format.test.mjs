// How the pages write a count (src/lib/format.ts integer()): a whole number with a comma between thousands, as PostHog
// and the rest of the industry write it (1,900), whatever language the browser is set to, so one number reads the same
// on every card, chart, table and hover. And the address the top bar's website link opens (siteAddress()).
// Usage: node --test tests/
import assert from "node:assert/strict"
import { test } from "node:test"
import { integer, siteAddress } from "../src/lib/format.ts"

test("a count of a thousand or more has a comma between thousands", () => {
  assert.deepEqual([1000, 1323, 1900, 12345, 1234567].map(integer), ["1,000", "1,323", "1,900", "12,345", "1,234,567"])
})

test("a count under a thousand reads as it is", () => {
  assert.deepEqual([0, 7, 86, 999].map(integer), ["0", "7", "86", "999"])
})

test("a website at any address of this computer opens with http, any other with https", () => {
  for (const domain of ["localhost:3000", "LocalHost", "shop.localhost:8080", "127.0.0.1:8000", "127.0.1.1:5173", "0.0.0.0:3000",
    "[::1]:3000", "[::]:3000"]) {
    assert.equal(siteAddress(domain), `http://${domain}/`)
  }
  for (const domain of ["example.com", "localhost.example.com", "127.0.0.1.example.com", "shop.example.com:8443"]) {
    assert.equal(siteAddress(domain), `https://${domain}/`)
  }
})
