// rrweb's cursor in the replay: it carries the name of who acted at the moment shown (data-who, data-label; index.css
// draws the label in token colours), its trail is drawn in that actor's colour, and its label keeps its size whatever
// the player's scale. ./replay-moment.ts tells it each moment the replay shows.
import type { Actor, Segment } from "@/data/types"
import { actorAt } from "./replay-timing"
import type { Replayer } from "./rrweb-player"

/** The token each actor's cursor trail is drawn in (a canvas needs the colour itself, read from the page). */
const TRAIL_TOKEN: Record<Actor, string> = { human: "--human", agent: "--agent", unsure: "--unsure" }

export class ReplayCursor {
  private readonly el: HTMLElement
  private readonly segments: Segment[]
  private readonly labels: Record<Actor, string>
  private who: Actor | undefined | null = null // null: not drawn yet

  /** el: the player's element; segments: who acted when; labels: the cursor's label for each actor. */
  constructor(el: HTMLElement, segments: Segment[], labels: Record<Actor, string>) {
    this.el = el
    this.segments = segments
    this.labels = labels
  }

  /** rrweb's mouseTail option for an actor (undefined: nobody acts). */
  trail(who: Actor | undefined) {
    return { strokeStyle: getComputedStyle(this.el).getPropertyValue(TRAIL_TOKEN[who ?? "unsure"]).trim() }
  }

  /** The cursor's name and trail for a moment shown. */
  show(replayer: Replayer, ms: number) {
    const who = actorAt(this.segments, ms)
    if (who === this.who) return
    this.who = who
    const cursor = replayer.wrapper.querySelector<HTMLElement>(".replayer-mouse")
    if (cursor) Object.assign(cursor.dataset, { who: who ?? "", label: who ? this.labels[who] : "" })
    replayer.setConfig({ mouseTail: this.trail(who) })
  }

  /** The cursor's label keeps its size whatever the player's scale (--replay-unscale, index.css). */
  unscale(replayer: Replayer | null) {
    const wrapper = replayer?.wrapper
    const shown = wrapper?.getBoundingClientRect().width
    if (wrapper?.offsetWidth && shown) this.el.style.setProperty("--replay-unscale", String(wrapper.offsetWidth / shown))
  }
}
