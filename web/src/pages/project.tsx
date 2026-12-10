// The project around every page: the top bar with the website's address. Read from /api/settings as the pages open (once,
// and again after each login), as PostHog 1.0's App read its team's app_url once; the pages that save the domain (the
// onboarding, Settings) tell it the new one.
// Until the website has sent a session (/api/setup's recorded.site), "Set up your website" opens the four steps; the
// onboarding tells it when the first session arrives. The top bar is drawn once, for the page's life: in the pages'
// place it shows what the login gate shows (pages/login.tsx: the login page, or what failed), with no address and
// nothing asked until the gate is open; on the dashboard at a web address, "Log out" ends the bar.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react"
import { AppShell, LogOutButton } from "@/components/cake/app-shell"
import { ProjectLink } from "@/components/cake/project-link"
import { api } from "@/data/api"
import { useLoginView } from "@/pages/login"

const Project = createContext<{ setDomain: (domain: string) => void; setConnected: () => void }>({
  setDomain: () => undefined, setConnected: () => undefined,
})

/** For a page that saved site_domain: shows the new one in the top bar. */
export const useSetProjectDomain = () => useContext(Project).setDomain
/** For the page that saw the website's first session: the top bar's "Set up your website" then opens Settings. */
export const useSetWebsiteConnected = () => useContext(Project).setConnected

export function ProjectShell({ children }: { children: ReactNode }) {
  // undefined until /api/settings answers (nothing is shown rather than a guess), then the domain or null
  const [domain, setDomain] = useState<string | null | undefined>(undefined)
  const [connected, setConnected] = useState(false)
  const gate = useLoginView()
  useEffect(() => {
    if (!gate.open) return
    let open = true // an answer that comes after the gate shut (a 401, a Log out) changes nothing: the next opening asks again
    api.settings().then((s) => open && setDomain(s.site_domain || null), () => open && setDomain(undefined))
    api.setup().then((s) => open && setConnected(s.recorded.site > 0), () => open && setConnected(false))
    return () => { open = false }
  }, [gate.open])
  // one value for the shell's life, so the pages that hold its functions don't start over when the top bar changes
  const project = useMemo(() => ({ setDomain: (saved: string) => setDomain(saved || null), setConnected: () => setConnected(true) }), [])
  return (
    <Project.Provider value={project}>
      <AppShell project={!gate.open || domain === undefined ? null : <ProjectLink domain={domain} connected={connected} />}
        logOut={gate.logOut && <LogOutButton onClick={gate.logOut.logOut} busy={gate.logOut.leaving} />}>{gate.shown ?? children}</AppShell>
    </Project.Provider>
  )
}
