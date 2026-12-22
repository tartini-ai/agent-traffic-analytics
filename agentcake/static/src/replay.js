// AgentCake page script, part: the session replay recorder, stream "e".
//
// rrweb's record (bundled into cake.js unchanged, see THIRD_PARTY.md) with the privacy rules of
// agentcake/data/privacy.json: every input masked (the replay keeps its length), text typed into
// editable elements masked, private elements (data-cake-private, passwords, payment card fields, and what the site
// owner hides in AgentCake's settings) not recorded at all. What rrweb leaves in all the same, privacy.js takes out.
// Each full snapshot is sent as soon as rrweb has emitted it (with the page record and whatever else is buffered), so
// a page left within a second still has its snapshot in cake. rrweb takes the first one at once when the document is
// already parsed (cake.js is loaded with defer), else at DOMContentLoaded.

var FULL_SNAPSHOT = 2 // protocol: rrweb EventType.FullSnapshot

var recording = null // rrweb's record function once it records
var failed = false // whether an event of rrweb's could not be checked

C.replay = {
  start: function () {
    var record = C.rrweb && (C.rrweb.record || C.rrweb)
    if (typeof record !== 'function') {
      C.fault('rrweb', 'rrweb record is missing')
      return
    }
    // Private elements (and those the site owner hides, cake_main.js) become empty placeholders, as does cake.js's own
    // probe frame (automation.js).
    var blocked = C.privateSelector + ',[' + CFG.env.probe_attr + ']'
    var stopRecording = record({
      emit: function (event) {
        var kept = null
        try {
          kept = C.kept(event, record.mirror, blocked)
        } catch (e) {
          // What could not be checked is not sent, and the page goes on. The first one is told.
          if (!failed) C.fault('rrweb_event', e)
          failed = true
        }
        if (kept) C.push('e', kept)
        if (event.type === FULL_SNAPSHOT) C.flushSoon('snapshot')
      },
      maskAllInputs: CFG.privacy.mask_all_inputs,
      maskTextSelector: C.editableSelector,
      blockSelector: blocked,
      sampling: CFG.rrweb.sampling
    })
    if (stopRecording) C.onStop(stopRecording)
    recording = record
  },
  /** A full snapshot now: the replay of a session that began on this page starts from the page as it is. */
  snapshot: function () {
    if (!recording || typeof recording.takeFullSnapshot !== 'function') return
    try {
      recording.takeFullSnapshot(true)
    } catch (e) {
      C.fault('rrweb_snapshot', e)
    }
  }
}
