// AgentCake page script, part: probes for a browser driven over the DevTools protocol, stream "x".
//
// The ideas of these checks come from rebrowser-bot-detector (github.com/rebrowser/rebrowser-bot-detector, commit
// 55fa59b); the code is our own. That repository declares MIT in its package.json but has no licence file, so none of
// its code is used (our rule: no code without a licence). The ideas:
//   1. A DevTools-protocol client with the Runtime domain on (Puppeteer, Playwright) has console messages serialised
//      at once, so a logged error is formatted right away: Error.prepareStackTrace runs for it and its name is read
//      more often (research lab, 11/11: per round 1 formatting and 3 name reads for Playwright, 0 and 1 for Claude in
//      Chrome). Our own addition: the probe logs in a frame of its own, never through the page's console, which a
//      site's console recorder wraps and reads just as the protocol does.
//   2. Chrome ignores a burst of same-document history updates beyond its IPC flooding limit, unless it was started
//      with --disable-ipc-flooding-protection, as Puppeteer and Playwright start it.
//   3. A document the automation tool served itself has a navigation entry no network or service worker made.
//   4. Code a DevTools client evaluates in the page leaves its own frames on the call stack (Puppeteer's pptr: URLs,
//      Playwright's UtilityScript), visible from inside the page's DOM lookups. Off unless the site owner turns it
//      on, since it wraps the site's own DOM methods.
// Field names follow the research lab's (runtimeEnableLeak, ipcFlooding.all300, …): cake's environment rules
// read them.

// ---------------------------------------------------------------- 1. the logged-error probe
// Each round runs in a realm no page script has touched: an about:blank frame made, used and removed within the
// round's one task. A site's own console recorder (rrweb's console plugin, an analytics or error-tracking script)
// wraps the page's console and reads every argument it is given, which counts like the protocol's serialisation; it
// never sees this frame's console. Nor can it reach the frame between rounds: rrweb's plugin also wraps the console
// of every same-origin frame it records, once the frame has loaded, so a frame kept from one round to the next could
// be wrapped by then. A DevTools-protocol client with Runtime on serialises the console calls of every frame of the
// page, so it still shows. A page where no frame can be used gets no probe (console "none"): the page's own console
// would count the site's recorder again.
var leak = {
  rounds: 0,
  prepareStackTraceCount: 0,
  nameGetterCount: 0,
  stackLookupCount: 0,
  firstHitRound: null,
  console: 'frame'
}

// V8's own format, for the watched error formatted while the counting hook is in place.
function plainStack(error, callSites) {
  return [String(error)]
    .concat(
      callSites.map(function (site) {
        return '    at ' + site
      })
    )
    .join('\n')
}

// Runs probe(window of a new hidden frame) and removes the frame, all in the caller's task; false when no frame could
// be made or used (its error is kept in the record).
function inFreshRealm(probe) {
  var frame = C.own(document, 'createElement')('iframe')
  frame.setAttribute(CFG.env.probe_attr, '')
  frame.style.display = 'none'
  try {
    ;(C.own(document, 'body') || C.own(document, 'documentElement')).appendChild(frame)
    probe(frame.contentWindow)
    return true
  } catch (e) {
    leak.error = String(e.name || e)
    return false
  } finally {
    frame.remove()
  }
}

// The realm is new and thrown away after the round, so its Error.prepareStackTrace is ours to set.
function countFormatting(realm) {
  var watched = new realm.Error(CFG.env.cdp_message)
  realm.Error.prepareStackTrace = function (error, callSites) {
    if (error === watched) leak.prepareStackTraceCount++
    return plainStack(error, callSites)
  }
  realm.console.debug(watched)
}

function countReads(realm, property, field) {
  var watched = new realm.Error(CFG.env.cdp_message)
  var value = property === 'name' ? watched.name : ''
  realm.Object.defineProperty(watched, property, {
    configurable: true,
    get: function () {
      leak[field]++
      return value
    }
  })
  realm.console.debug(watched)
}

// rounds counts the rounds that ran: none when the first frame could not be used.
function probeRound() {
  var ran = inFreshRealm(function (realm) {
    countFormatting(realm)
    countReads(realm, 'name', 'nameGetterCount')
    countReads(realm, 'stack', 'stackLookupCount')
    leak.rounds++
  })
  if (!ran) leak.console = 'none'
  var seen = ran && (leak.prepareStackTraceCount > 0 || leak.stackLookupCount > 0)
  seen = seen || (ran && leak.nameGetterCount / leak.rounds > CFG.env.cdp_name_lookups_per_round)
  if (seen && leak.firstHitRound === null) leak.firstHitRound = leak.rounds
  if (ran && !seen && leak.rounds < CFG.env.cdp_rounds) {
    C.later(probeRound, CFG.env.cdp_round_ms)
    return
  }
  var copy = {}
  Object.keys(leak).forEach(function (key) {
    copy[key] = leak[key]
  })
  C.push('x', { t: C.now(), ty: 'cdp', runtimeEnableLeak: copy })
}

// ---------------------------------------------------------------- 2. history writes in a hidden frame
// How V8 writes a built-in function's source and the stack of an error. JavaScriptCore and SpiderMonkey put line breaks
// in the first, and write each frame of the second as name@place.
var V8_BUILT_IN = 'function eval() { [native code] }'
var V8_STACK = /^Error\n    at /

// Whether the browser runs V8, as of the browser engines only Blink does. Two signs must agree, so that another engine
// that takes one of them up one day isn't taken for V8: how it writes a built-in function's source, and that it asks
// Error.prepareStackTrace for an error's stack or writes the stack as V8 does. (realm is a new frame's window, where no
// script of the page has been. But a script that the browser's driver puts into every frame may have locked
// Error.prepareStackTrace there.) False when it can't be told.
function runsV8(realm) {
  var asked = false
  try {
    Reflect.set(realm.Error, 'prepareStackTrace', function () {
      asked = true
    })
    var stack = new realm.Error().stack
    return (asked || V8_STACK.test(stack)) && realm.eval.toString() === V8_BUILT_IN
  } catch (e) {
    return false
  }
}

// A write that goes through is work for the main thread of Chrome's browser process: it updates the address bar and, on
// a Mac, asks macOS about the camera and the microphone. Up to 0.6.8 the 200 that Chrome lets through held the whole
// browser up, for 0.1 to 0.3 s on many computers. Now none goes through: Chrome counts a write against its limit, then
// fires "navigate" in the frame, and when that is cancelled the write ends there. For a write beyond the limit it fires
// none, so the events are the writes it would have let through. It fires none in a frame's first, empty document
// either: the frame gets a second one, whose loading counts as a write. Without the event (Chrome before 102) the
// writes do go through.
//
// Chrome counts for 10 seconds from the frame's making on, and then starts over: all the writes would go through in any
// Chrome. So when the frame hasn't loaded within CFG.env.frame_window_ms, a little less, or the writes end later,
// because the computer was slow or asleep, the question stays open: the record has no ipcFlooding. The writes go in
// short bursts (CFG.env.frame_burst_writes every frame_burst_gap_ms), well inside that time, and cake_main.js runs this
// once per tab session, when idle. The frame is marked, so raw.js does not report it and rrweb records only an empty
// placeholder for it; calls done(record) when finished.
//
// Only Blink gets the writes, as the protection is its own. WebKit counts the writes of a page and of its frames
// together and refuses more than 100 in 10 s: these would use up the site's own, and its router's next
// history.pushState would throw. The engine is asked, not the user agent: on an iPhone, Chrome runs WebKit too.
function frameChecks(done) {
  var frame = C.own(document, 'createElement')('iframe')
  frame.setAttribute(CFG.env.probe_attr, '')
  frame.style.display = 'none'
  var record = { ty: 'frames' }
  var made = performance.now()
  var finish = function () {
    if (performance.now() - made >= CFG.env.frame_window_ms) delete record.ipcFlooding
    frame.remove()
    record.t = C.now()
    done(record)
  }
  try {
    ;(C.own(document, 'body') || C.own(document, 'documentElement')).appendChild(frame)
    record.iframeSharesRealm = frame.contentWindow.Navigator === window.Navigator
  } catch (e) {
    record.error = String(e)
    finish()
    return
  }
  C.onStop(function () {
    frame.remove()
  })
  if (!runsV8(frame.contentWindow)) {
    finish()
    return
  }
  if (!frame.contentWindow.navigation) {
    writeHistory(frame.contentWindow, record, finish)
    return
  }
  var waiting = true
  var loaded = function (inTime) {
    if (!waiting) return
    waiting = false
    var realm = inTime && frame.contentWindow // null: a script of the page has just taken the frame out
    if (realm) writeHistory(realm, record, finish)
    else finish()
  }
  C.listen(frame, 'load', function () {
    loaded(true)
  })
  C.later(function () {
    loaded(false)
  }, CFG.env.frame_window_ms)
  frame.contentWindow.location.replace('about:blank')
}

// CFG.env.frame_history_writes writes in this frame's history: how many Chrome lets through goes into the record.
function writeHistory(realm, record, finish) {
  var frameHistory = realm.history
  var target = CFG.env.frame_history_writes
  var written = 0
  var events = 0
  var stoppedBy = null
  if (realm.navigation) {
    realm.navigation.addEventListener('navigate', function (e) {
      events++
      e.preventDefault()
    })
  }
  record.longest_burst_ms = 0
  var burst = function () {
    var started = performance.now()
    var until = Math.min(written + CFG.env.frame_burst_writes, target)
    while (written < until && stoppedBy === null) {
      try {
        frameHistory.replaceState({ n: written + 1 }, '')
        written++
      } catch (e) {
        stoppedBy = String(e.name || e)
      }
    }
    record.longest_burst_ms = Math.max(record.longest_burst_ms, C.round(performance.now() - started))
    if (written < target && stoppedBy === null) {
      C.later(burst, CFG.env.frame_burst_gap_ms)
      return
    }
    // A throttled write is dropped without an error: the events show how many weren't, or without any the state. That
    // can't be read any more when a script of the page has taken the frame out, which stopped the writes with an error.
    var last = events || stoppedBy ? null : frameHistory.state
    var applied = events || (last ? last.n : null)
    record.ipcFlooding = { applied: applied, error: stoppedBy, all300: applied === target }
    finish()
  }
  burst()
}

// ---------------------------------------------------------------- 3. how the document arrived
function documentInterception() {
  var nav = performance.getEntriesByType('navigation')[0]
  if (!nav) return null
  var noHop = nav.nextHopProtocol === ''
  var noWorker = nav.workerStart === 0 && (nav.deliveryType || '') === ''
  return {
    nextHopProtocol: nav.nextHopProtocol,
    transferSize: nav.transferSize,
    deliveryType: nav.deliveryType,
    workerStart: nav.workerStart,
    intercepted: noHop && noWorker && nav.transferSize > 0
  }
}

// ---------------------------------------------------------------- 4. who calls the page's DOM lookups
var hookHits = []
var lookups = { checked: 0, total: 0 }

function noteLookup(method, argument) {
  lookups.total++
  if (lookups.checked >= CFG.env.hook.checks_max || hookHits.length >= CFG.env.hook.hits_max) return
  lookups.checked++
  var stack = C.unsigned(String(new Error(CFG.env.cdp_message).stack || '')) // a name in an address is no marker
  var hit = { fn: method, arg: C.unsigned(String(argument)).slice(0, CFG.env.hook.arg_chars), t: C.now() }
  var found = false
  Object.keys(CFG.env.hook.markers).forEach(function (flag) {
    hit[flag] = stack.indexOf(CFG.env.hook.markers[flag]) >= 0
    found = found || hit[flag]
  })
  if (!found) return
  var frames = C.traced(stack).split('\n').slice(1, CFG.env.hook.stack_frames + 1)
  hit.stack = frames.join(' | ').slice(0, CFG.env.stack_chars)
  hookHits.push(hit)
}

function watchDomLookups() {
  CFG.env.hook.methods.forEach(function (method) {
    var original = document[method]
    if (typeof original !== 'function') return
    var hadOwn = Object.prototype.hasOwnProperty.call(document, method)
    document[method] = function () {
      noteLookup(method, arguments[0])
      return original.apply(this, arguments)
    }
    C.onStop(function () {
      if (hadOwn) document[method] = original
      else delete document[method]
    })
  })
}

C.automation = {
  start: function (watchDom) {
    if (watchDom) watchDomLookups()
  },
  probe: probeRound,
  frameChecks: frameChecks,
  documentInterception: documentInterception,
  /** What the DOM lookups showed so far (only when the site owner turned the watch on). */
  lookups: function () {
    return hookHits.length || lookups.total ? { hookHits: hookHits.slice(), lookups: lookups } : {}
  }
}
