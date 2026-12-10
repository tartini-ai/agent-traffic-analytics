// The component overview's blocks for the session page's components, drawn where ./components.tsx places them: the
// replay stage and its controls, a session of several tabs, the pages visited, the likely intent, the layers of Why
// this classification and the server middleware's table. They show fixed sample props (./component-samples.ts), and
// for the tabs a session of several tabs from cake's own list.
import { Card } from "@/components/ui/card"
import { LikelyIntent } from "@/components/cake/intent"
import { ReplayControls, ReplayStage } from "@/components/cake/replay-stage"
import { ReasonLayer } from "@/components/cake/reasons"
import { ServerHalfTable } from "@/components/cake/server-half"
import { SessionPages } from "@/components/cake/session-pages"
import { SessionRow } from "@/components/cake/session-row"
import type { SessionSummary } from "@/data/types"
import { Block } from "@/pages/component-block"
import { EXAMPLE_SITE, INTENT_LOOKS, LAYER_LOOKS, LONG_ROW, PAGE_LOOKS, SERVER_LOOKS, nothing, stillReplay, stillTabs } from "@/pages/component-samples"

/** tabbed: a session of several tabs from cake's own list, when it has one. */
export function SessionPageBlocks({ tabbed }: { tabbed: SessionSummary | undefined }) {
  return (
    <>
      <Block name="ReplayStage · ReplayControls" use="During playback, a label on the cursor shows who is acting. A message appears when there's no replay. Controls include play, time, speed, and Jump to hand-off." code="rrweb-player">
        <Card className="w-full max-w-xl gap-0 py-0">
          <ReplayStage replay={stillReplay(EXAMPLE_SITE, "missing")} />
          <ReplayControls replay={stillReplay(EXAMPLE_SITE, "ready")} durationMs={96400} />
        </Card>
      </Block>
      <Block name="Sessions of several tabs: SessionRow · ReplayControls tab menu" use={[
          "A session can include more than one tab of the same browser. Its row shows the number of tabs. Its timeline is one line, like the session page's, shortened in the same places.",
          "On the session page, the timeline doesn't show tabs, and the replay shows one tab at a time. By default, it follows the tab where the visitor is active. To watch one tab from start to end, select it in the tab menu. The address bar names the tab that the replay shows.",
          "Pages visited, All actions, and Server middleware add a Tab column. Why this classification shows the reasons for each tab, picked in a tab menu like the replay's, starting with the tab that the classification is based on.",
        ]} code="MiniTimeline view (rowView) · /api/sessions tabs · /api/session tabs, follow, verdict_tab · replay?tab=">
        {tabbed?.tabs && (
          <div className="flex w-full flex-col gap-4">
            <SessionRow s={tabbed} />
            <SessionRow s={LONG_ROW} />
            <Card className="w-full max-w-xl gap-0 py-0">
              <ReplayStage replay={stillTabs("missing")} />
              <ReplayControls replay={stillTabs("ready")} durationMs={tabbed.duration_ms} />
            </Card>
          </div>
        )}
      </Block>
      <Block name="SessionPages" use="The pages in the replay, in the order they opened, with the entry and exit pages marked. Each row shows when the page opened, the time on it, who acted, and their actions. Selecting a row plays the replay from that page.">
        <div className="w-full max-w-xl"><SessionPages pages={PAGE_LOOKS} onJump={nothing} /></div>
      </Block>
      <Block name="LikelyIntent" use={[
          "On the session page, Likely intent comes first beside the replay, above Why this classification. It names what the session most likely came to do, then lists the reasons.",
          "A likely intent has no percent. When a reason rests on a page that was recognized by a common address, a note in small print says so.",
        ]} code="Card · CardTitle icon={Target} · /api/session/<id> intent">
        <div className="grid w-full gap-3 md:grid-cols-2">{INTENT_LOOKS.map((intent) => <LikelyIntent key={intent.key} intent={intent} />)}</div>
      </Block>
      <Block name="ReasonLayer" use="Each of the four layers in Why this classification lists its reasons. Below each reason's explanation, smaller text lists the details that were detected. When a layer is turned off, it has a dashed border and a note that explains why.">
        <div className="grid w-full gap-3 md:grid-cols-2">{LAYER_LOOKS.map((layer) => <ReasonLayer key={layer.layer} layer={layer} />)}</div>
      </Block>
      <Block name="ServerHalfTable" use="This table shows the details that your site's server middleware reported for each page request. In server mode, the table also shows the network line. A network line that shows a country ends with the city database credit.">
        <div className="w-full"><ServerHalfTable server={SERVER_LOOKS} /></div>
      </Block>
    </>
  )
}
