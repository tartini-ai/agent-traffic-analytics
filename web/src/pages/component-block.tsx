// The component overview's frame for one component (./components.tsx, ./component-session.tsx,
// ./components-gates.tsx).
import type { ReactNode } from "react"

/** One component's part of the overview: its name, what it is for in plain words (a paragraph, or several for a longer
 *  rule), the code it names (props, tokens, files, the API it reads), in code type like the name, and the component. */
export function Block({ name, use, code, children }: { name: string; use: string | string[]; code?: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3 border-t-2 border-dashed border-border pt-6 minimal:border-t minimal:border-solid">
      <div className="flex flex-col gap-0.5"><h2 className="font-mono text-base font-bold">{name}</h2>
        {[use].flat().map((paragraph) => <p key={paragraph} className="text-sm text-muted-foreground">{paragraph}</p>)}
        {code && <p className="font-mono text-xs text-muted-foreground">{code}</p>}</div>
      <div className="flex flex-wrap items-center gap-3">{children}</div>
    </section>
  )
}
