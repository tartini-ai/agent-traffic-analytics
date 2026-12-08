import { OrdersCards, OrdersFrame } from "@/components/cake/orders"
import { Loaded } from "@/components/cake/page-state"
import { api, useApi } from "@/data/api"
import type { DateRange } from "@/data/types"
import { WORDS } from "@/lib/words"

/** The shop's three Deep dive cards (Orders, Shop funnel, Where agents get stuck), from one /api/orders request for
 *  the dashboard's range. While it loads, or when it can't, the Orders card says so in itself (Loaded inCard), never
 *  the page: the rest of the dashboard doesn't wait for it. */
export function DashboardOrders({ range }: { range: DateRange }) {
  const report = useApi((signal) => api.orders({ range }, signal), [range])
  if (report.status === "ready") return <OrdersCards report={report.data} range={range} />
  return <OrdersFrame><Loaded state={report} what={WORDS.orders.loading} inCard>{() => null}</Loaded></OrdersFrame>
}
