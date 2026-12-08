// The component overview's block for the shop's three dashboard cards (OrdersCards, ShopFunnel, BlockerTable), from
// fixed sample props (ORDERS_LOOK, ORDERS_UNSET, ORDERS_UNREAD) whose moments name cake's own sessions, so that each
// opens a replay here; kept apart from ./components.tsx so each file stays one job.
import { OrdersCards } from "@/components/cake/orders"
import type { OrdersReport, SessionSummary } from "@/data/types"
import { Block } from "@/pages/component-block"
import { ORDERS_LOOK, ORDERS_UNREAD, ORDERS_UNSET } from "@/pages/component-samples"

/** The report with each moment's session one of cake's own (sessions: the overview's), the look unchanged. */
function withSessions(report: OrdersReport, sessions: SessionSummary[]): OrdersReport {
  const own = (i: number, sample: string) => (sessions.length ? sessions[i % sessions.length].id : sample)
  return { ...report, blockers: report.blockers.map((b) => ({ ...b, moments: b.moments.map((m, i) => ({ ...m, session: own(i, m.session) })) })) }
}

export function ShopBlock({ sessions }: { sessions: SessionSummary[] }) {
  return (
    <Block name="OrdersCards · ShopFunnel · BlockerTable" use={[
        "Three cards on the dashboard after Path funnel, from one report: Orders, Shop funnel and Where agents get stuck. Each card is a whole row.",
        "Orders shows Agent and Human orders, then each agent's sessions, orders and conversion. An order is each different address of the shop's order page that a session opened. Select an agent to open its sessions.",
        "Shop funnel shows how far Agent and Human sessions got through the shop's pages and how long that took. For sessions that stopped without ordering, it lists the paths they viewed last. Select a path to open those sessions.",
        "Where agents get stuck counts the sessions that met a login wall, a captcha or a changed price, with their latest moments. Select a moment to open the session's replay there, in that tab. Until the order page is set, only the Orders card shows, with a link to Settings.",
        "While sessions are still being read, the Orders card says how many. With no Agent or Human sessions in the range, each card says so.",
      ]} code="Card · StatCard · Table · TableNote · AgentTag · Button link cell · InfoTip · CardEmpty · Crumb · /api/orders · /sessions/<id>?range=…&tab=<n>&at=<ms>">
        <div className="flex w-full flex-col gap-5"><OrdersCards report={withSessions(ORDERS_LOOK, sessions)} range="7d" /></div>
        <div className="w-full"><OrdersCards report={ORDERS_UNSET} range="7d" /></div>
        <div className="flex w-full flex-col gap-5"><OrdersCards report={ORDERS_UNREAD} range="7d" /></div>
      </Block>
  )
}
