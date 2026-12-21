// AgentCake page script, part: small shared helpers.
//
// build_js.py concatenates the parts in agentcake/static/src/ into agentcake/static/cake.js, each inside its own
// function, and gives them in the enclosing scope:
//   C        the parts' private namespace (never a global; parts talk to each other only through it)
//   CFG      the "script" object of agentcake/data/cakejs.json (every number and name the script uses)
//   RUNTIME  values cake fills in when it serves cake.js (site key, settings the site owner turned on)
//   TAG      this <script> element, read while the script first runs
//   BUILD    a short hash of the sources, sent with every page so data can be traced to the script that made it
//   STARTED  performance.now() when cake.js began to run
//   nativeValue(node, name)  a property of a node's as the browser defines it, whatever the page has named so
//
// The helpers here read clocks, sessionStorage and localStorage and keep the list of everything stop() must undo.

var HEX_RADIX = 16 // protocol: hexadecimal digits of an id
var HEX_DIGITS_PER_BYTE = 2 // protocol: one byte is two hexadecimal digits

// Event timestamps are relative to the page's time origin; cake wants epoch milliseconds that compare across pages.
var timeOrigin = performance.timeOrigin || Date.now() - performance.now()

C.off = false

/** Epoch milliseconds for a performance timestamp (event.timeStamp, performance.now()), to CFG.time_precision. */
C.epoch = function (ts) {
  return Math.round((timeOrigin + ts) * CFG.time_precision) / CFG.time_precision
}

C.now = function () {
  return C.epoch(performance.now())
}

/** A coordinate or size rounded the same way as times (the lab recorded both at this precision). */
C.round = function (value) {
  return Math.round(value * CFG.time_precision) / CFG.time_precision
}

/** fn's value, or why it failed: a probe that throws records the reason instead of breaking the page. */
C.safe = function (fn) {
  try {
    return fn()
  } catch (e) {
    return 'error: ' + (e && e.message)
  }
}

/** A property of the document or of an element as the browser defines it, a method ready to call. A page with a form, a
 *  picture or a frame named body gives that for document.body, and a form gives its field named id for form.id: an
 *  element, or a list of them. What a script has set there itself stays. */
C.own = function (node, name) {
  var value = node[name]
  if (value && typeof value === 'object') value = nativeValue(node, name)
  if (typeof value !== 'function') return value
  return function () {
    return value.apply(node, arguments)
  }
}

/** Bytes (a Uint8Array) as lowercase hexadecimal digits, two per byte. */
C.hex = function (bytes) {
  return Array.prototype.map
    .call(bytes, function (b) {
      return b.toString(HEX_RADIX).padStart(HEX_DIGITS_PER_BYTE, '0')
    })
    .join('')
}

/** A random hexadecimal id for a visit or a page view. Nothing about the device or the time goes into it. */
C.randomId = function () {
  if (window.crypto && crypto.randomUUID) return crypto.randomUUID().replace(/-/g, '')
  return C.hex(crypto.getRandomValues(new Uint8Array(CFG.id_bytes)))
}

// sessionStorage and localStorage can be missing or throw (private windows, storage turned off, a full quota; even
// reading the property can throw, so `open` is called inside the try). Then cake.js keeps working without them: a
// page simply starts new ids of its own and nothing is parked for the next page.
function storage(open) {
  return {
    get: function (key) {
      try {
        return open().getItem(key)
      } catch (e) {
        return null
      }
    },
    /** Returns whether the value was stored. */
    set: function (key, value) {
      try {
        open().setItem(key, value)
        return true
      } catch (e) {
        return false
      }
    },
    remove: function (key) {
      try {
        open().removeItem(key)
      } catch (e) {
        return false
      }
      return true
    }
  }
}

/** This tab's storage (sessionStorage): the tab's id, its session, its page count, parked uploads. */
C.store = storage(function () {
  return sessionStorage
})

/** The storage every tab of the site shares (localStorage): the browser's session (session.js). */
C.shared = storage(function () {
  return localStorage
})

// The name and the password the page was opened with (https://name:password@example.com/, RFC 3986 3.2.1), as an
// address holds them. location leaves them out, but the browser puts them in each address that it makes whole by the
// document's own: a link's or a picture's, which the replay has, and a script's, which a stack trace names. In an
// address of this site, its default port written or not, they go, and so does any other name with a password there: as
// they are, and percent-encoded as often as encoded_most, as another address carries the page's. The cleaning of stored
// data takes out the same (replay_rules.without_sign_in). The page's own go wherever they are, as written and encoded
// once, before another host or this one in Unicode too: what the cleaning can't know, as 0.6.8 stored location's.
var signIn = (function () {
  try {
    var opened = new URL(C.own(document, 'URL'))
    var both = opened.username + (opened.password && ':' + opened.password)
    return both && '//' + both + '@'
  } catch (e) {
    return ''
  }
})()
var signedHere = null // the two patterns, made at the first record: this site's host is known by then
// An encoded address is encoded as often all through as its // (what LEVEL reads again): a name and a password write
// their own @ and / percent-encoded, and so once more than the address's
var LEVEL = '(?:\\2)'
var DEFAULT_PORTS = '(?:443|80)' // protocol: https's and http's (RFC 9110 4.2), the same as none (RFC 3986 6.2.3)

function signedAt(host) {
  var written = function (isEncoded) { // as it is, an IPv6 host's [ : ] and a port's : percent-encoded too (encodeURI)
    return host.replace(/[^\w-]/g, function (each) { // protocol: what a host holds but letters, digits and - (RFC 3986)
      var hex = each.charCodeAt(0).toString(HEX_RADIX)
      return each === '.' ? '\\.' : isEncoded ? LEVEL + hex : '(?:\\' + each + '|%' + hex + ')'
    })
  }
  var both = '[^/@' + SPACES + '"\\\\<>?#' // protocol: what the name and the password hold (RFC 3986 3.2.1)
  var port = function (colon) { return /:\d*$/.test(host) ? '' : '(?:' + colon + DEFAULT_PORTS + ')?' }
  return [new RegExp('//' + both + ']+@(?=' + written(false) + port('(?::|%3a)') + '(?![\\w.:-]|%3a))', 'gi'),
    new RegExp('((' + ONCE + ')2f' + LEVEL + '2f)(?:(?!' + LEVEL + '(?:2f|40))' + both + '&])+' + LEVEL + '40(?=' +
      written(true) + port(LEVEL + '3a') + '(?![\\w.-]|' + LEVEL + '3a))', 'gi')]
}

/** A text without them, also where another address carries the page's, percent-encoded. Each record goes through it
 * once it is text (C.push); what is cut short does so before. */
C.unsigned = function (text) {
  if (text.indexOf('@') < 0 && text.search(AT) < 0) return text
  if (!signedHere) signedHere = signedAt(location.host)
  if (signIn) text = text.split(signIn).join('//').split(encodeURIComponent(signIn)).join(encodeURIComponent('//'))
  return text.replace(signedHere[0], '//').replace(signedHere[1], '$1')
}

/** The page's address without them, as every batch carries it (transport.js). The last one is remembered, as each
 * record asks for the page's: one that failed is not. */
C.unsignedPage = (function () {
  var last, kept
  return function (address) {
    if (address !== last) {
      kept = C.unsigned(address)
      last = address
    }
    return kept
  }
})()

/** A stack trace without them, nor any other name and password (a stack trace names nothing but scripts), without the
 * secrets in the addresses that it names scripts by (privacy.js), and without what follows a #, which Firefox leaves
 * there. Line by line: a script in a page goes by the address that the page was opened with, whatever the page has
 * made of it since. */
C.traced = function (stack) {
  return C.unsigned(String(stack || ''))
    .split('\n')
    .map(function (line) {
      return C.withoutSecrets(line.replace(SIGNED, '//').replace(FRAGMENT, '$1'))
    })
    .join('\n')
}

// The pages that a record may name, when there is a secret in their address: this one, from the address that it was
// opened with on, and the frames that the replay shows. Where a page writes only # or a relative address, rrweb tells
// the whole, made by the page's own, and a picture that tells an ad network of the visit carries the page's in its own,
// percent-encoded once or more often. So each is told by what it begins with, decoded: from http:// or https:// to its
// first ? or # (startOf). Wherever a text has an address that begins as one of these does, the secrets in it are
// masked, as far as it goes there: to a quote, a space or a backslash, or a ) that it doesn't open unless it stands
// in quotes, as in a style's url(...); one that another carries, also to an & or a # of that one's. However many pages
// there are, a text is read once, and only an address's first ? or # is looked for.
var ONCE = '%(?:25){0,' + (CFG.privacy.encoded_most - 1) + '}' // protocol: a % percent-encoded (RFC 3986 2.1)
var BEGIN = '(https?(?::|' + ONCE + '3a)(?:/|' + ONCE + '2f){2})' // protocol: :// as it is or percent-encoded
var BEGINS = new RegExp(BEGIN, 'gi')
var SCHEMES = /https?:\/\//gi // protocol: where an address begins, its letters in either case (RFC 3986 3.1)
var UNPORTED = new RegExp(':' + DEFAULT_PORTS + '$') // as a host without a port has it (signedAt)
var MARKS = new RegExp('[?#]|' + ONCE + '(?:3f|23)', 'gi') // protocol: so are ? and #
var SPACES = CFG.privacy.address_spaces // what JavaScript and Python each take for a space: they read an address alike
var AT = new RegExp(ONCE + '40') // protocol: an @ percent-encoded
var SIGNED = new RegExp('//[^/@' + SPACES + '"\\\\<>?#]+@', 'g') // protocol: a name and a password (RFC 3986 3.2.1)
var FRAGMENT = new RegExp('(:\\/\\/[^' + SPACES + '#]*)#.*(?=:\\d+:\\d+)') // what follows # in a frame from Firefox
var ENDS = [false, true].map(function (isCarried) {
  var stops = SPACES + '"\'\\\\<>' + (isCarried ? '&#' : '')
  var inQuotes = new RegExp('[^' + stops + ']*', 'y')
  return [new RegExp('(?:[^' + stops + '()]|\\([^' + stops + '()]*\\))*', 'y'), inQuotes]
})
var own = new Set()
var pageAddress = null

// What an address says, percent-encoded as often as encoded_most: each character in UTF-8, as a browser encodes a
// path that isn't ASCII and as decodeURI shows it, and each other byte as the character of that number, as a page in
// Latin-1 has it. The cleaning of stored data reads it so too (own_address.py).
// protocol: a character of more than one byte in UTF-8 (RFC 3629 4), each byte percent-encoded (RFC 3986 2.1)
var UTF8 = '%(?:c[2-9a-f]|d[0-9a-f])%[89ab][0-9a-f]|%e0%[ab][0-9a-f]%[89ab][0-9a-f]' +
  '|%e[1-9a-cef](?:%[89ab][0-9a-f]){2}|%ed%[89][0-9a-f]%[89ab][0-9a-f]|%f0%[9ab][0-9a-f](?:%[89ab][0-9a-f]){2}' +
  '|%f[1-3](?:%[89ab][0-9a-f]){3}|%f4%8[0-9a-f](?:%[89ab][0-9a-f]){2}'
var PERCENT = new RegExp(UTF8 + '|%[0-9a-f]{2}', 'gi') // protocol: or one byte

function decoded(text) {
  for (var i = 0; i < CFG.privacy.encoded_most && text.indexOf('%') >= 0; i++) {
    text = text.replace(PERCENT, function (bytes) {
      if (bytes.lastIndexOf('%') > 0) return decodeURIComponent(bytes)
      return String.fromCharCode(parseInt(bytes.slice(1), HEX_RADIX))
    })
  }
  return text
}

function startOf(address) {
  var text = decoded(address)
  var mark = text.search(/[?#]/)
  var begin = -1
  SCHEMES.lastIndex = 0
  for (var found = SCHEMES.exec(text); found && found.index < mark; found = SCHEMES.exec(text)) begin = found.index
  return mark > 0 && begin >= 0 ? lowered(text.slice(begin, mark + 1)) : null
}

/** An address's scheme and host with their letters A to Z in lower case, and without a default port: they are the same
 * so (RFC 3986 3.1, 3.2.2, 6.2.3). The cleaning of stored data reads them so too (own_address._lowered). */
function lowered(start) {
  return start.replace(/^[^/]*\/\/[^/?#]*/, function (part) {
    return part.replace(/[A-Z]+/g, function (each) { return each.toLowerCase() }).replace(UNPORTED, '')
  })
}

function noted(address) {
  var text = C.unsigned(String(address))
  var rest = text.slice(text.search(/[?#]/))
  var start = startOf(text)
  if (!start || C.withoutSecrets(rest) === rest) return
  own.delete(start) // the last ones are kept
  own.add(start)
  if (own.size > CFG.privacy.named_addresses_max) own.delete(own.values().next().value)
}

/** Notes the address of a frame that the replay shows. */
C.frameAddress = noted

function endOf(text, at, isCarried, isInQuotes) {
  var ends = ENDS[+isCarried][+isInQuotes]
  ends.lastIndex = at
  ends.test(text)
  var end = ends.lastIndex
  while (text.charAt(end - 1) === ',') end-- // as in a list of addresses (srcset)
  return end
}

/** A record's text without the secrets in the addresses of those pages. */
C.withoutOwnSecrets = function (text) {
  if (pageAddress === null) noted((C.safe(openedWith) || {}).name) // its scripts may have taken them out since
  if (location.href !== pageAddress) {
    pageAddress = location.href
    noted(pageAddress)
  }
  if (!own.size) return text
  var kept = ''
  var copied = 0
  var start, isOwn // the last beginning, and whether it is a page's: a page names itself in many places, as # does
  var query, keptQuery // and its last query: no name or value of a parameter goes on after a #
  BEGINS.lastIndex = 0
  for (var next = BEGINS.exec(text), begin, mark; next; ) {
    begin = next
    MARKS.lastIndex = BEGINS.lastIndex
    if (!(mark = MARKS.exec(text))) break
    while ((next = BEGINS.exec(text)) && next.index < mark.index) begin = next // an address in its path
    if (text.slice(begin.index, MARKS.lastIndex) !== start) {
      start = text.slice(begin.index, MARKS.lastIndex)
      isOwn = own.has(startOf(start))
    }
    if (isOwn) {
      var end = endOf(text, mark.index, begin[0].indexOf('%') >= 0, /["']/.test(text.charAt(begin.index - 1)))
      var address = text.slice(mark.index, end)
      var cut = address.indexOf('#', 1)
      if (cut < 0) cut = address.length
      if (address.slice(0, cut) !== query) keptQuery = C.withoutSecrets((query = address.slice(0, cut)))
      var fragment = address.slice(cut) // most often what a page names its parts by: no = there, so no secret
      var masked = keptQuery + (/[=%]/.test(fragment) ? C.withoutSecrets(fragment) : fragment)
      if (masked !== address) {
        kept += text.slice(copied, mark.index) + masked
        copied = end
      }
      if (next && next.index < end) {
        BEGINS.lastIndex = end // those in it are done
        next = BEGINS.exec(text)
      }
    }
  }
  return kept + text.slice(copied)
}

function openedWith() {
  return performance.getEntriesByType('navigation')[0]
}

/** Records one of cake.js's own failures (where, and the message only) so a broken probe shows up in cake. */
C.fault = function (where, error) {
  if (!C.push) return
  var message = C.unsigned(String((error && error.message) || error)).slice(0, CFG.limits.error_chars)
  C.push('x', { t: C.now(), ty: 'err', where: where, msg: message })
}

// Everything that has to be undone when the visitor says no (window.cake.stop()): listeners, timers, observers,
// the recorder. Each part registers its own undo here.
var undo = []

C.onStop = function (fn) {
  undo.push(fn)
}

C.listen = function (target, type, fn, options) {
  C.own(target, 'addEventListener')(type, fn, options)
  C.onStop(function () {
    C.own(target, 'removeEventListener')(type, fn, options)
  })
}

C.every = function (fn, ms) {
  var id = setInterval(fn, ms)
  C.onStop(function () {
    clearInterval(id)
  })
}

C.later = function (fn, ms) {
  var id = setTimeout(function () {
    if (!C.off) fn()
  }, ms)
  C.onStop(function () {
    clearTimeout(id)
  })
}

C.stopAll = function () {
  C.off = true
  undo.splice(0).forEach(function (fn) {
    try {
      fn()
    } catch (e) {
      // Stopping must finish even if one recorder fails to stop; nothing is sent any more, so there is no one to tell.
      return
    }
  })
}
