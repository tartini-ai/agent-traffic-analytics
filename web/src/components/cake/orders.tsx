// The shop's orders, its funnel and where agents get stuck (GET /api/orders, DESIGN.md §6.1): three Deep dive cards
// after Path funnel, each a whole row, from one report. Orders are counted by the address of the shop's order page, as
// PostHog 1.0 counted a URL action; no amount is stored or shown. Agent includes Human + agent; script bots aren't
// counted.
import { useEffect, useRef, useState, type ReactNode } from "react"
import { ListFilter, OctagonAlert, ShoppingBag } from "lucide-react"
import { Link } from "react-router"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import type { Blocker, BlockerMoment, DateRange, Orders, OrdersFunnelStep, OrdersReport, StepCounts } from "@/data/types"
import { NO_VALUE, clock, duration, integer, percent } from "@/lib/format"
import { cn } from "@/lib/utils"
import { WORDS } from "@/lib/words"
import { AgentTag } from "./avatar"
import { CardEmpty, Columns, InfoTip, StatCard, TableNote } from "./bits"
import { Crumb } from "./crumb"
import { VERDICTS } from "./verdict"

const W = WORDS.orders
const MOMENTS_SHOWN = 5 // a blocker's latest moments, then "Show all N"
const STOPPED_SHOWN = 3 // the pages a step's stopped sessions viewed last
const COUNTED = ["agent", "human"] as const
type Counted = (typeof COUNTED)[number]
const TONE: Record<Counted, string> = { agent: "text-agent-foreground", human: "text-human-foreground" }

const sessionsOf = (verdict: Counted) => `${VERDICTS[verdict].label} ${WORDS.sessions}`
const share = (part: number, whole: number) => (whole ? `${percent(part, whole)}%` : NO_VALUE)
const listLink = (query: Record<string, string>) => `/sessions?${new URLSearchParams(query)}`

/** The card a section is in while its report loads or when it can't: the Orders card's frame and title. */
export function OrdersFrame({ children }: { children: ReactNode }) {
  return (
    <section aria-label={W.title}>
      <Card>
        <CardHeader><CardTitle icon={ShoppingBag}>{W.title}<InfoTip label={W.title} lines={[W.help, W.counts]} /></CardTitle></CardHeader>
        <CardContent>{children}</CardContent>
      </Card>
    </section>
  )
}

/** The three cards; before an order page is set, the Orders card alone, saying how to set one. */
export function OrdersCards({ report, range }: { report: OrdersReport; range: DateRange }) {
  if (!report.set_up) return <OrdersFrame><SetUpOrders /></OrdersFrame>
  const any = report.totals.agent.sessions + report.totals.human.sessions > 0
  return (
    <>
      <OrdersFrame>
        <div className="flex flex-col gap-4">
          {any ? <OrdersBody report={report} range={range} /> : <CardEmpty text={W.none} />}
          {report.unread > 0 && <TableNote>{W.unread(integer(report.unread), report.unread === 1)}</TableNote>}
        </div>
      </OrdersFrame>
      <ShopFunnel report={report} range={range} any={any} />
      <BlockerTable blockers={report.blockers} any={any} range={range} />
    </>
  )
}

function SetUpOrders() {
  return (
    <Card variant="sunk"><CardContent className="flex flex-col items-center gap-3 py-6 text-center">
      <Crumb pose="look" className="w-32" label={WORDS.crumb.empty} />
      <p className="text-sm">{W.setUp}</p>
      <Button variant="outline" size="sm" asChild><Link to="/settings">{W.openSettings}</Link></Button>
    </CardContent></Card>
  )
}

function OrdersBody({ report, range }: { report: OrdersReport; range: DateRange }) {
  return (
    <div className="flex flex-col gap-4">
      <Columns ratio="1-1" equalHeight>{COUNTED.map((verdict) => <OrdersTotal key={verdict} verdict={verdict} orders={report.totals[verdict]} />)}</Columns>
      {report.agents.length > 0 && (
        <Table aria-label={W.agents}>
          <TableHeader>
            <TableRow>
              <TableHead scope="col">{W.columns.agent}</TableHead>
              <TableHead scope="col" className="text-right max-md:hidden">{W.columns.sessions}</TableHead>
              <TableHead scope="col" className="text-right max-md:hidden">{W.columns.ordered}</TableHead>
              <TableHead scope="col" className="text-right">{W.columns.orders}</TableHead>
              <TableHead scope="col" className="text-right">{W.columns.conversion}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {report.agents.map((agent) => (
              <TableRow key={agent.label}>
                <TableHead scope="row">
                  <Button variant="link" size="cell" asChild>
                    <Link to={listLink({ filter: "agent", agent: agent.label, range })} aria-label={W.watch(agent.label)}><AgentTag agent={{ ...agent, certainty: null }} /></Link>
                  </Button>
                </TableHead>
                <TableCell className="text-right tabular-nums max-md:hidden">{integer(agent.sessions)}</TableCell>
                <TableCell className="text-right tabular-nums max-md:hidden">{integer(agent.ordered)}</TableCell>
                <TableCell className="text-right font-bold tabular-nums">{integer(agent.orders)}</TableCell>
                <TableCell className="text-right tabular-nums">{share(agent.ordered, agent.sessions)}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <TableNote>{W.botsNote}</TableNote>
    </div>
  )
}

function OrdersTotal({ verdict, orders }: { verdict: Counted; orders: Orders }) {
  const Icon = VERDICTS[verdict].icon
  const none = orders.sessions === 0
  return (
    <StatCard label={`${VERDICTS[verdict].label} ${W.columns.orders.toLowerCase()}`} value={none ? NO_VALUE : integer(orders.orders)}
      mark={<Icon className={cn("size-4", TONE[verdict])} aria-hidden />}
      sub={none ? WORDS.web.noKind(VERDICTS[verdict].label) : W.ordered(integer(orders.ordered), integer(orders.sessions), share(orders.ordered, orders.sessions))} />
  )
}

/** The shop's pages that are set, in order: how many Agent and Human sessions got this far, how long that took them,
 *  and how many stopped there without ordering, with the pages they viewed last (each opens that verdict's sessions on
 *  that path). any: whether the range has Agent or Human sessions at all. */
export function ShopFunnel({ report, range, any }: { report: OrdersReport; range: DateRange; any: boolean }) {
  const first = report.funnel[0]
  return (
    <section aria-label={W.funnelTitle}>
      <Card>
        <CardHeader><CardTitle icon={ListFilter}>{W.funnelTitle}<InfoTip label={W.funnelTitle} lines={[W.funnelHelp, W.counts]} /></CardTitle></CardHeader>
        <CardContent className="flex flex-col gap-2">
          {!any ? <CardEmpty text={W.none} />
            : first && first.agent.reached + first.human.reached > 0 ? <FunnelTable funnel={report.funnel} first={first} range={range} />
              : <CardEmpty text={W.noneReached} />}
        </CardContent>
      </Card>
    </section>
  )
}

function FunnelTable({ funnel, first, range }: { funnel: OrdersFunnelStep[]; first: OrdersFunnelStep; range: DateRange }) {
  return (
    <>
      <Table aria-label={W.funnelTitle}>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">{W.step}</TableHead>
            {COUNTED.map((verdict) => <TableHead key={verdict} scope="col" className="text-right whitespace-normal">{sessionsOf(verdict)}</TableHead>)}
          </TableRow>
        </TableHeader>
        <TableBody>
          {funnel.map((step) => (
            <TableRow key={step.step}>
              <TableHead scope="row" className="align-top whitespace-normal">{W.steps[step.step]}</TableHead>
              {COUNTED.map((verdict) => <StepCell key={verdict} counts={step[verdict]} first={first[verdict]} verdict={verdict} range={range} />)}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <TableNote>{W.denominator}</TableNote>
    </>
  )
}

function StepCell({ counts, first, verdict, range }: { counts: StepCounts; first: StepCounts; verdict: Counted; range: DateRange }) {
  return (
    <TableCell className="text-right align-top tabular-nums">
      <strong>{integer(counts.reached)}</strong>{` (${share(counts.reached, first.reached)})`}
      {counts.median_ms !== null && <span className="block text-xs text-muted-foreground">{W.median(duration(counts.median_ms))}</span>}
      {counts.stopped > 0 && <span className="block text-xs text-muted-foreground">{W.stopped(integer(counts.stopped))}</span>}
      {counts.stopped_at.slice(0, STOPPED_SHOWN).map(({ path }) => (
        <Button key={path} variant="link" size="cell" className="block max-w-full truncate font-mono" asChild>
          <Link to={listLink({ path, range, filter: verdict })} aria-label={W.watchPath(sessionsOf(verdict), path)}>{path}</Link>
        </Button>
      ))}
    </TableCell>
  )
}

/** The three blockers: each one's Agent and Human sessions, and its latest moments, each a link to the moment in the
 *  session's replay, in the dashboard's date range (the replay's back link returns to the sessions of that range). */
export function BlockerTable({ blockers, any, range }: { blockers: Blocker[]; any: boolean; range: DateRange }) {
  const met = blockers.some((b) => b.agent + b.human > 0)
  return (
    <section aria-label={W.blockersTitle}>
      <Card>
        <CardHeader><CardTitle icon={OctagonAlert}>{W.blockersTitle}<InfoTip label={W.blockersTitle} lines={[W.blockersHelp, W.counts]} /></CardTitle></CardHeader>
        <CardContent className="flex flex-col gap-2">
          {!any ? <CardEmpty text={W.none} /> : !met ? <CardEmpty text={W.noBlockers} /> : (
            <Table aria-label={W.blockersTitle}>
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">{W.blocker}</TableHead>
                  {COUNTED.map((verdict) => <TableHead key={verdict} scope="col" className="text-right whitespace-normal">{sessionsOf(verdict)}</TableHead>)}
                </TableRow>
              </TableHeader>
              <TableBody>{blockers.map((blocker) => <BlockerRows key={blocker.kind} blocker={blocker} range={range} />)}</TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </section>
  )
}

function BlockerRows({ blocker, range }: { blocker: Blocker; range: DateRange }) {
  const [all, setAll] = useState(false)
  const list = useRef<HTMLUListElement>(null)
  const name = W.kinds[blocker.kind]
  const shown = all ? blocker.moments : blocker.moments.slice(0, MOMENTS_SHOWN)
  // "Show all" goes away once pressed: the keyboard moves to the first moment it brought in, not to the page's start
  useEffect(() => { if (all) list.current?.querySelectorAll("a")[MOMENTS_SHOWN]?.focus() }, [all])
  return (
    <>
      <TableRow>
        <TableHead scope="row" className="whitespace-normal"><span className="inline-flex items-center gap-1">{name}<InfoTip label={name} lines={[W.about[blocker.kind]]} /></span></TableHead>
        {COUNTED.map((verdict) => <TableCell key={verdict} className="text-right font-bold tabular-nums">{integer(blocker[verdict])}</TableCell>)}
      </TableRow>
      {shown.length > 0 && (
        <TableRow>
          <TableCell colSpan={COUNTED.length + 1} className="whitespace-normal">
            <ul ref={list} aria-label={name} className="flex flex-col gap-1">
              {shown.map((moment) => <li key={`${moment.session}:${moment.tab}:${moment.at_ms}`}><MomentLink moment={moment} range={range} /></li>)}
            </ul>
            {!all && blocker.moments.length > MOMENTS_SHOWN && (
              <Button variant="link" size="cell" onClick={() => setAll(true)}>{W.showAll(integer(blocker.moments.length))}</Button>
            )}
          </TableCell>
        </TableRow>
      )}
    </>
  )
}

/** Who met it and when: the agent's tag, or "A human", and "Tab 2 · 3:23", which opens the session's replay there, that
 *  tab shown (?tab=, as the tab menu picks one) at that moment (?at=, on the session's clock). */
function MomentLink({ moment, range }: { moment: BlockerMoment; range: DateRange }) {
  const when = W.moment(integer(moment.tab), clock(moment.at_ms))
  const who = moment.verdict === "agent"
    ? <AgentTag agent={{ name: moment.agent, label: moment.agent_label ?? VERDICTS.agent.label, operator: moment.agent_operator, form: moment.agent_form, certainty: null }} />
    : <span className="text-sm">{WORDS.aHuman}</span>
  return (
    <span className="flex flex-wrap items-center gap-2">
      {who}
      <Button variant="link" size="cell" asChild>
        <Link to={`/sessions/${encodeURIComponent(moment.session)}?${new URLSearchParams({ range, tab: String(moment.tab), at: String(moment.at_ms) })}`}
          aria-label={W.watchMoment(moment.verdict === "agent" ? (moment.agent_label ?? VERDICTS.agent.label) : W.human, when)}>{when}</Link>
      </Button>
    </span>
  )
}

