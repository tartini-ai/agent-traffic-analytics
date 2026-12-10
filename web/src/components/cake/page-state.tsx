// What a page shows before its data is there (DESIGN.md §6.3): PageLoading while /api answers, PageError when it
// can't (CardError inside a card that asks for its own data), and Loaded to pick between them and the page. Made of
// Crumb, Card, Alert and Button only.
import type { ReactNode } from "react"
import { LoaderCircle, RotateCw } from "lucide-react"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import type { ApiState } from "@/data/api"
import { WORDS } from "@/lib/words"
import { Crumb } from "./crumb"

/** Quiet on purpose: it fades in only when loading takes a moment, so a quick answer never flashes it (shown at once
 *  with reduced motion, where the fade is off). waiting: a page's own data is on its way (Loaded), marked
 *  data-page="loading" as a replay marks data-replay, so a screenshot waits until the page is drawn. */
export function PageLoading({ what, waiting = false }: { what: string; waiting?: boolean }) {
  return (
    <div role="status" data-page={waiting ? "loading" : undefined} className="flex animate-in items-center justify-center gap-3 py-10 text-sm text-muted-foreground fade-in fill-mode-both delay-300">
      <Crumb pose="look" className="w-16" label={WORDS.crumb.loading} />Loading {what}…
    </div>
  )
}

/** "Try again", after something couldn't load or be done: a page's data, a replay, a log out; busy: the new try is on
 *  its way (off, with a spinner). */
export function RetryButton({ onClick, busy = false }: { onClick: () => void; busy?: boolean }) {
  return (
    <Button variant="outline" size="sm" onClick={onClick} disabled={busy} aria-busy={busy || undefined}>
      {busy ? <LoaderCircle className="animate-spin" aria-hidden /> : <RotateCw aria-hidden />}Try again
    </Button>
  )
}

/** What happened and what to do: the message comes from the API (or says cake can't be reached); retrying: its "Try
 *  again" is on its way. */
export function PageError({ title, message, onRetry, retrying = false }: { title: string; message: string; onRetry?: () => void; retrying?: boolean }) {
  return (
    <Card variant="sunk" role="alert">
      <CardContent className="flex flex-col items-center gap-3 py-6 text-center">
        <Crumb pose="oops" className="w-32" label={WORDS.crumb.error} />
        <h2 className="text-lg font-semibold">{title}</h2>
        <p className="text-sm text-muted-foreground">{message}</p>
        {onRetry && <RetryButton onClick={onRetry} busy={retrying} />}
      </CardContent>
    </Card>
  )
}

/** PageError inside a card whose own request failed while the rest of the page is there (the dashboard's Path
 *  funnel): what failed and why (text) in an Alert, then Try again, as the session list says Load more failed. */
export function CardError({ text, onRetry }: { text: string; onRetry?: () => void }) {
  return (
    <div className="flex flex-col items-start gap-3">
      <Alert variant="destructive"><AlertDescription>{text}</AlertDescription></Alert>
      {onRetry && <RetryButton onClick={onRetry} />}
    </div>
  )
}

/** The page once its data is ready; until then PageLoading, or PageError with "Try again" (none for a missing
 *  session: trying again won't bring it back); inCard: CardError instead, for a card's own data. `what` names the
 *  data: "the dashboard", "this session". */
export function Loaded<T>({ state, what, inCard = false, children }: { state: ApiState<T>; what: string; inCard?: boolean; children: (data: T) => ReactNode }) {
  if (state.status === "ready") return <>{children(state.data)}</>
  if (state.status === "loading") return <PageLoading what={what} waiting />
  const title = `Unable to load ${what}`, onRetry = state.error.status === 404 ? undefined : state.retry
  if (inCard) return <CardError text={`${title}. ${state.error.message}`} onRetry={onRetry} />
  return <PageError title={title} message={state.error.message} onRetry={onRetry} />
}
