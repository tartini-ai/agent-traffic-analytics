// The recorded page a ReplayEngine (./replay-engine.ts) shows: rrweb's Replayer (./rrweb-player.ts) moved on the
// session's clock. The engine keeps the time and says when rrweb plays on from a moment (it then casts each event as
// its time comes, on its own timer, and stops by itself after its last one: its finish) or shows a moment, paused. A
// page that already shows every event up to the moment stops and goes on as it is: moved there, rrweb would build it
// anew from its last full snapshot once its finish forgot the last event it cast (the page's own animations start over).
// rrweb also plays on by itself once it waited for a page's stylesheet: the engine is told, to put it back on the clock.
// The events that were due as it built that page wait uncast (it stopped its timer, which dropped them) until it next
// plays or pauses at a moment; those in that page's own millisecond stay uncast even then (it skips each event up to
// the last one it cast: the page itself).
import type { Replayer } from "./rrweb-player"

/** rrweb moved to a moment casts that moment's own events on its next frame, which a pause drops, and builds the page
 *  from the last Meta event at or before it. Event times are whole milliseconds (Date.now): a moment shown paused is
 *  moved this far into its millisecond, holding its own events and none of the next one's (a page that opens then). */
const INSIDE_MS = 0.5
/** rrweb's class on the recorded page while it is paused: it stops the page's own animations. */
const PAUSED_CLASS = "rrweb-paused"

export class ReplayDrawing {
  /** rrweb plays: it casts each event as its time comes, until its finish. */
  playing = false
  private started = -Infinity // rrweb's time when it last played or paused from a moment
  private seen = NaN // rrweb's time at the clock's last frame
  private idle = false // playing, rrweb's time stood still from the clock's frame before the last to the last
  private uncast = Infinity // rrweb's time of the first event it was handed after its time had passed it, not cast yet
  private told = false // rrweb plays or pauses from a moment as the engine tells it (any other start: restarted)
  private sheetWait = false // rrweb stopped its timer for a page's stylesheet, and plays from no moment since

  /** baseMs: the session moment of the replayer's first event, its time 0. finished: rrweb cast its last event and
   *  stopped (50 ms after that cast, or later after a last MouseMove; not when events were added since). restarted, a
   *  moment later: rrweb played on by itself, from where its timer stood before it built a page whose stylesheet still
   *  loads (its waitForStylesheetLoad): the time the build took is lost to rrweb, not to the clock. */
  constructor(private readonly replayer: Replayer, private readonly baseMs: number, finished: () => void, restarted: () => void) {
    replayer.on("finish", () => {
      this.playing = false
      finished()
    })
    replayer.on("start", () => {
      this.sheetWait = false
      if (!this.told) queueMicrotask(restarted)
    })
    replayer.on("load-stylesheet-start", () => {
      this.sheetWait = true
      // rrweb stops its timer from inside that timer's own frame, whose end marks it as running again: an event added
      // while rrweb stands (waiting, or resting after) would start the timer by itself. Once the frame is done, it stops.
      queueMicrotask(() => { if (this.sheetWait) replayer.timer.clear() })
    })
  }

  /** rrweb plays from a moment; that very moment's events it casts on its next frame, as any (a click animates). */
  playFrom(ms: number) {
    this.tell(() => this.replayer.play(Math.max(0, ms - this.baseMs)))
    this.begin(true)
  }

  /** rrweb shows a moment, paused, with that moment's own events. */
  pauseAt(ms: number) {
    this.tell(() => this.replayer.pause(Math.floor(Math.max(0, ms - this.baseMs)) + INSIDE_MS))
    this.begin(false)
  }

  /** rrweb stops where it is; the recorded page's own animations stop with it (its rrweb-paused class). */
  rest() {
    this.replayer.pause()
    this.playing = false
  }

  /** rrweb shows a moment, paused; a page that shows every event up to it (the last one handed over, at `lastMs`, is at
   *  or before it and cast) stops as it is. */
  freezeAt(ms: number, lastMs: number) {
    if (this.shows(ms, lastMs)) this.rest()
    else this.pauseAt(ms)
  }

  /** rrweb plays on from a moment; a page that shows every event up to it goes on as it is, its own animations too,
   *  with nothing left to cast. */
  playOn(ms: number, lastMs: number) {
    // a last recorded change can remove the page's <html> (rrweb guards its own class changes the same way)
    if (this.shows(ms, lastMs)) this.replayer.iframe.contentDocument?.documentElement?.classList.remove(PAUSED_CLASS)
    else this.playFrom(ms)
  }

  /** rrweb was handed events from a moment on. One at or before its time, which it passed, it casts on its next frame
   *  while it plays; stopped or resting, it keeps it uncast until it plays or pauses from a moment again. */
  added(ms: number) {
    const at = ms - this.baseMs
    if (at <= this.replayer.getCurrentTime()) this.uncast = Math.min(this.uncast, at)
  }

  /** The clock's frame: whether rrweb's timer, which runs on frames of its own while it has events to cast, moved since
   *  the clock's last one (it then cast every event due, those handed over late too). */
  frame() {
    const at = this.replayer.getCurrentTime()
    this.idle = this.playing && at === this.seen
    if (this.playing && at !== this.seen) this.uncast = Infinity
    this.seen = at
  }

  /** Where Pause at the playhead `ms` stops: there, or past it where rrweb drew to (its timer starts a moment before
   *  the clock does), as what rrweb drew stays as it is (it skips the last event it cast). Never at or past `stop`
   *  (another replay takes over there; Play goes on from before it), nor past `limit` (where playback ends or waits). */
  pausedAt(ms: number, stop: number, limit: number) {
    const drawn = this.baseMs + this.replayer.getCurrentTime()
    return this.playing && drawn > ms && drawn < stop ? Math.min(drawn, limit) : ms
  }

  /** The page's time rrweb's timer read for the last frame it drew in (or as it last started). */
  readAt() {
    return this.replayer.timer.lastTimestamp
  }

  /** Where rrweb's timer stood at its last frame, on the session's clock, and the page's time it read for that frame. It
   *  counts the time since at the speed it has at its next frame: a change of speed while it casts bends the clock there. */
  bend() {
    return { ms: this.baseMs + this.replayer.getCurrentTime(), wall: this.readAt() }
  }

  /** Whether rrweb still casts towards a moment (the last one handed over): it plays, its timer moved at the clock's
   *  last frame, and it hasn't cast up to there. Else it stands: its timer stands still where it has nothing left to
   *  cast (all it was handed, or a mouse movement it skipped: rrweb skips the last event it cast when it plays on from
   *  past that event's start), and an event added later would wake it to count all the time since at the speed it has
   *  then. */
  casting(ms: number) {
    // an event handed over wakes its timer between the clock's frames: once that frame of rrweb's ran, its time moved
    const idle = this.idle && this.replayer.getCurrentTime() === this.seen
    return this.playing && !idle && !this.castTo(ms)
  }

  /** Whether rrweb cast every event up to a moment: it started past it (it casts every event before the moment it
   *  plays or pauses from at once), or its timer moved on from there to it. Compared in rrweb's own terms, so a cast at
   *  that very millisecond counts, however the time it counted adds up. An event at the very moment it started waits
   *  for its first frame: a finish set off before can stop it first, and its time then stands there, uncast. An event
   *  handed over after its time passed that event's moment is not cast yet (added()). Nor is any from when rrweb stopped
   *  its timer for a page's stylesheet (building that page, which dropped the other events due in that frame) until it
   *  next plays or pauses at a moment, by itself too. */
  castTo(ms: number) {
    const target = ms - this.baseMs, at = this.replayer.getCurrentTime()
    return !this.sheetWait && target < this.uncast && (this.started > target || (at >= target && at > this.started))
  }

  private shows(ms: number, lastMs: number) {
    return ms >= lastMs && this.castTo(lastMs)
  }

  /** rrweb plays or pauses from a moment as the engine says: the start it says then is not one of its own. */
  private tell(move: () => void) {
    this.told = true
    try { move() } finally { this.told = false }
  }

  private begin(playing: boolean) {
    this.playing = playing
    this.started = this.replayer.getCurrentTime()
    this.seen = NaN
    this.idle = false
    this.uncast = Infinity // it cast (or drew at once) every event before the moment, and casts each from there on
  }
}
