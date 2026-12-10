// A session's likely intent (DESIGN.md §6.1, §6.4; agentcake/data/intent.json): the dropdown that narrows the session
// list and Top agents to one intent, and the session page's Likely intent card. A session has one likely intent, found
// by rules from what it did; its name and its reasons come with the data, and it has no percent: it is likely, never
// scored.
import { Target } from "lucide-react"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import type { Intent, IntentKey } from "@/data/types"
import { ALL } from "@/lib/filters"
import { integer } from "@/lib/format"
import { INTENTS } from "@/lib/intents"
import { WORDS } from "@/lib/words"

/** All intents, or one. */
export type IntentChoice = IntentKey | typeof ALL

/** All intents first, then each intent in the order its rules are tried. label names the dropdown for screen readers
 *  ("Likely intent", "Top agents: Likely intent"); counts, when given, is how many sessions have each intent, written
 *  after its name as the verdict chips write theirs (the session list's: Top agents counts agents, so it gives none). */
export function IntentFilter({ label, value, onValue, counts }: {
  label: string; value: IntentChoice; onValue: (value: IntentChoice) => void; counts?: Record<IntentKey, number>
}) {
  return (
    <Select value={value} onValueChange={(v) => onValue(v as IntentChoice)}>
      <SelectTrigger aria-label={label}><SelectValue /></SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{WORDS.intent.all}</SelectItem>
        {INTENTS.map((intent) => (
          <SelectItem key={intent.key} value={intent.key}>
            {intent.label}{counts && <> <span className="font-mono text-xs">{integer(counts[intent.key])}</span></>}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/** The session page's Likely intent: the intent, then its reasons, a sentence each. When a reason rests on a page type
 *  guessed from common addresses (guessed), the API's last reason is the note that says so: small print under the
 *  others, as it is no reason itself. Nothing for a session whose intent isn't worked out (null). */
export function LikelyIntent({ intent }: { intent: Intent | null }) {
  if (!intent) return null
  const reasons = intent.guessed ? intent.reasons.slice(0, -1) : intent.reasons
  const note = intent.guessed ? intent.reasons.at(-1) : undefined
  return (
    <Card>
      <CardHeader><CardTitle icon={Target}>{WORDS.intent.name}</CardTitle></CardHeader>
      <CardContent className="flex flex-col gap-2">
        <p data-intent={intent.key} className="font-heading text-xl font-semibold minimal:text-lg minimal:font-bold">{intent.label}</p>
        <ul className="flex flex-col gap-1 text-sm">{reasons.map((reason, i) => <li key={i}>{reason.text}</li>)}</ul>
        {note && <p className="text-xs text-muted-foreground">{note.text}</p>}
      </CardContent>
    </Card>
  )
}
