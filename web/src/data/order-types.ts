// The JSON of GET /api/orders (agentcake/api/orders.py): the shop's orders by agent, its funnel and its blockers.
// Part of the /api contract of ./types.ts, which re-exports these types (kept apart so each file stays one job).
import type { AgentCategory, AgentForm, DateRange } from "./types"

export type OrdersQuery = { range?: DateRange }
/** The shop's pages, as the settings shop_product_paths, shop_cart_paths, shop_checkout_paths and shop_order_paths
 *  name them, in the funnel's order. */
export type ShopStep = "product" | "cart" | "checkout" | "order"
/** Sessions, those that placed an order (opened the order page), their orders (each different address of the order
 *  page a session opened) and ordered / sessions (null without sessions). */
export type Orders = { sessions: number; ordered: number; orders: number; conversion: number | null }
/** One agent's Agent sessions, by what the pages call it (label; name null and its category for one no name fits). */
export type AgentOrders = Orders & { name: string | null; label: string; category: AgentCategory | null; operator: string | null; form: AgentForm | null }
/** A session's furthest step is the last of the steps it viewed. reached: the sessions whose furthest step is this one
 *  or a later one; median_ms: how long after its first page view a session first got this far (null when none did);
 *  stopped: those whose furthest step is this one that placed no order, and the pages they viewed last, most first. */
export type StepCounts = { reached: number; median_ms: number | null; stopped: number; stopped_at: { path: string; sessions: number }[] }
export type OrdersFunnelStep = { step: ShopStep; agent: StepCounts; human: StepCounts }
/** login_wall: a sign-in page the shop sent the visitor to on the way; captcha: a captcha that asked something;
 *  price_changed: an order page whose total differs from the last one the cart or the checkout showed. */
export type BlockerKind = "login_wall" | "captcha" | "price_changed"
/** Where a session's replay shows a blocker: its tab (1 for the first one opened) and the time on the session's clock;
 *  the session's verdict and agent (null fields for a Human session). */
export type BlockerMoment = {
  session: string; tab: number; at_ms: number; verdict: "agent" | "human"
  agent: string | null; agent_label: string | null; agent_category: AgentCategory | null; agent_operator: string | null; agent_form: AgentForm | null
}
/** The sessions of each verdict that met it, and each one's first moment, the latest first. */
export type Blocker = { kind: BlockerKind; agent: number; human: number; moments: BlockerMoment[] }
/** set_up: whether an order page is set (without one nothing is counted). unread: the range's sessions left out of every
 *  number because a tab of theirs is not read yet (the next request reads on). */
export type OrdersReport = {
  set_up: boolean
  steps: ShopStep[]
  unread: number
  totals: { agent: Orders; human: Orders }
  agents: AgentOrders[]
  funnel: OrdersFunnelStep[]
  blockers: Blocker[]
}
