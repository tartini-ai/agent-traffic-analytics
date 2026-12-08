// The JSON contract between cake's Python server and these pages: one response type per endpoint of /api.
// Each endpoint also has a JSON Schema in ./schema/ (the Python tests check cake's answers against it) and a sample
// answer in ./fixtures/ (served only by the screenshot and dev servers, never built into the release). `npm run
// check:ui` checks that every sample matches both its schema and its type here. web/README.md lists the endpoints.
//
// Conventions
// - Keys are snake_case, like PostHog 1.0's API and cake 0.3.4's /api/health.
// - Times inside a session are whole milliseconds from its start (`*_ms`); the pages format them ("1:36", "1m 36s").
// - Wall-clock times and days come formatted by the server in the owner's timezone ("Today 09:12", "Thu").
// - A session's shares are whole percents of its actions; counts are whole numbers; sizes are bytes or MB as named.
// - Text meant for the page (titles, reasons, the coverage table) comes in English, ready to show.
// - Any status other than 2xx carries an ApiErrorBody.

// ---------------------------------------------------------------- shared

/** Who acted in a session, one verdict each (DESIGN.md §3.1): a session cake can't tell counts as human, with
 *  evidence "thin" (its reasons say why). */
import type { AddressCheck } from "./health-types"
import type { WebDimension } from "./web-types"

export type Verdict = "human" | "agent" | "bot"
/** A Human session cake couldn't tell (too few actions, a phone or tablet it can't confirm, evidence too weak or
 *  pointing both ways). */
export type Evidence = "thin"
/** Who acted during one stretch of a session or in one action ("unsure": the behavior model couldn't tell). */
export type Actor = "human" | "agent" | "unsure"
/** An Agent session from start to finish, or a human and an agent taking turns (hand-off points on its timeline). */
export type AgentTurns = "agent_only" | "human_agent"
/** How sure an agent's or a bot's name is: verified by a signature or a published address range; likely from
 *  the name it gives or the product's own traces. Behavior alone never names an agent. */
export type Certainty = "verified" | "likely"
/** The date filter of the dashboard and the session list; all: every session, from the first. */
export type DateRange = "24h" | "7d" | "30d" | "all"

/** Share of a session's actions each actor took, in whole percents that add up to 100 (all 0 when the behavior model
 *  did not run, as for bots). */
export type Share = { human: number; agent: number; unsure: number }
/** One stretch of a session in which one actor acted. */
export type Segment = { who: Actor; start_ms: number; end_ms: number }
/** A moment control passed between a human and an agent. */
export type Handoff = { at_ms: number; to: "human" | "agent" }
/** Who acted when, over a whole session: drawn as the timeline under a replay. */
export type Timeline = { duration_ms: number; segments: Segment[]; handoffs: Handoff[] }

/** One session as every list shows it (sessions page, dashboard, the home page's examples). */
export type SessionSummary = {
  id: string
  verdict: Verdict
  /** "thin" for a Human session cake couldn't tell, which the pages mark; null otherwise. */
  evidence: Evidence | null
  /** Set for Agent sessions, null otherwise. */
  agent_turns: AgentTurns | null
  /** The agent's product or automation tool name (Claude in Chrome, ChatGPT, Playwright…), or the program's name for a
   *  bot; null when no name fits an agent and for sessions without an agent. The agent filter picks its label. */
  agent: string | null
  /** What the pages call the agent or bot (AgentLabel); null without one. */
  agent_label: string | null
  /** Without a name, the kind of agent the evidence shows; null otherwise. */
  agent_category: AgentCategory | null
  /** The label's other parts (AgentName's operator and form): the pages read them, never the label's words. */
  agent_operator: string | null
  agent_form: AgentForm | null
  /** How sure the name is; null without a name. */
  certainty: Certainty | null
  /** When it started, formatted by the server ("Today 09:12"). */
  when: string
  /** How long its recording runs: the player's length (the session page's timeline.duration_ms). */
  duration_ms: number
  /** How many pages it went to: the rows of its page's Pages visited. */
  pages: number
  share: Share
  /** Who acted when, on the recording's clock; sent for every session the behavior model split into runs, so the row can
   *  draw its timeline. */
  segments?: Segment[]
  /** Set only on a session an earlier AgentCake's demo shop recorded (until 0.4.0), not the website: its row says so. */
  demo_shop?: true
  /** Set only on a session with more than one tab session (a visit's tabs share one session, as PostHog's do): each tab
   *  session in the order it opened, with its tab's number and who acted when in it on the session's clock (a tab
   *  recorded in two parts is two, as the session page's tabs are); the row draws them on one line. A session with one
   *  tab has none, and is listed as it always was. */
  tabs?: TabTrack[]
  /** Set only when its tabs name more than one agent: every agent that acted, one per label, named ones first in the
   *  order of their tabs (agent, agent_label, agent_category and certainty are the first's). */
  agents?: AgentName[]
  /** Its kept likely intent and what the pages call it (agentcake/visit_intent.py), null while it is not computed yet;
   *  the samples written before intents were kept have none. */
  intent?: IntentName | null
}

/** One tab session of a session on its list row: its tab, when its recording runs and who acted when, on the session's
 *  clock. */
export type TabTrack = { tab: number; start_ms: number; end_ms: number; segments: Segment[] }
/** A session's likely intent (agentcake/data/intent.json): the first of these whose rule holds. */
export type IntentKey = "shopping" | "quick_visit" | "collecting" | "comparing" | "login" | "browsing"
/** A kept likely intent and what the pages call it. */
export type IntentName = { key: IntentKey; label: string }
/** An agent: its name (null: no name fits), what the pages call it, its kind without a name, the label's other parts
 *  (operator, form) and how sure the name is. */
export type AgentName = {
  name: string | null; label: string; category: AgentCategory | null; operator: string | null; form: AgentForm | null
  certainty: Certainty | null
}
/** What the pages call an agent or a bot: its name, with its form after it for a product that comes in more than one
 *  ("Muse · Cloud browser"); for an agent no name fits, what the evidence shows: the operator of the agent range the
 *  visit came from ("OpenAI", "OpenAI · Cloud browser"), else Unnamed, followed by what the evidence shows when it shows
 *  one ("Unnamed · Automated browser", "Unnamed"). The API builds it from parts it gives beside it: the name, the
 *  operator and the form (agentcake/detect/verdict_text.py agent_parts); the pages show it and read the parts. */
export type AgentLabel = string
/** What a label writes after its name, its operator or Unnamed (judging.en.json names.kinds). */
export type AgentForm = "automated" | "cloud_browser" | "extension"
/** Without a name, the kind of agent the evidence shows (agentcake/detect/attribute.py): an operator's agent range, an
 *  automated browser, a cloud browser, a browser extension, or nothing but behaviour (local_agent). */
export type AgentCategory = "automated" | "cloud_browser" | "extension" | "infrastructure" | "local_agent"

/** Groups of sessions: the filters of the session list and their counts. all = human + agent + bot; agent splits into
 *  agent_only + human_agent (by agent_turns); thin counts the Human sessions on thin evidence. */
export type SessionGroup = "all" | Verdict | AgentTurns | Evidence
export type SessionCounts = Record<SessionGroup, number>

// ---------------------------------------------------------------- GET /api/overview?range=

/** intent: count only the sessions of one kept likely intent in Top agents (agents_seen). */
export type OverviewQuery = { range?: DateRange; intent?: IntentKey }
/** Sessions per agent as the pages call it (label), Human + agent sessions included; name null and its category for
 *  the agents no product name fits; bots never appear here. */
export type AgentCount = {
  name: string | null; label: string; category: AgentCategory | null; operator: string | null; form: AgentForm | null
  sessions: number
}
/** Page views divided by sessions: of all sessions and of each verdict's; null for a group with no session in the range. */
export type PagesPerSession = { all: number | null; human: number | null; agent: number | null; bot: number | null }

/** What counts as a bot (the Bot number's "?"). Comes from agentcake/data/coverage.en.json, so the pages never carry this
 *  wording. The names of the categories themselves are judging.en.json's, read when the pages are built
 *  (src/lib/taxonomy.ts). */
export type Coverage = {
  bot: { question: string; answer: string }
}

export type Overview = {
  counts: SessionCounts
  /** Agent sessions of the range's previous period, PostHog's: as long as the range runs to the end of its current
   *  hour or day, right before it (25 hours, 8 days, 31 days), for "+12" and "vs. 30 prior"; null for all time, which
   *  has no earlier range (the comparison isn't shown). */
  agent_earlier: number | null
  agents_seen: AgentCount[]
  /** How many times a page opened in the range's sessions (each page view, and each new address a single-page app shows
   *  in one): all of them, and by the session's verdict, which add up to all. */
  page_views: { all: number; human: number; agent: number; bot: number }
  pages_per_session: PagesPerSession
  /** The newest Agent sessions, newest first (the top block). */
  latest_agent: SessionSummary[]
  /** The disk budget and what cake's data uses of it, whatever the filters: the dashboard warns from its warn_at_pct. */
  storage: Storage
  coverage: Coverage
  /** On a server, whether the IP address AgentCake reads is a CDN's own: the dashboard warns while it is. */
  address_check: AddressCheck
  /** After an upgrade from a version before 0.6.2, while it joins that version's tab sessions across tabs; else null. */
  visit_upgrade: VisitUpgrade | null
}

/** After an upgrade from a version before 0.6.2, AgentCake joins the tab sessions that version recorded into sessions
 *  across tabs (agentcake/visit_upgrade.py); until it has, each counts as a session of its own, so the counts change as
 *  it goes. It starts as soon as AgentCake does, after a backup of the database. */
export type VisitUpgrade = {
  /** Tab sessions not joined yet. */
  pending_tabs: number
  /** Those it had to join when it began: joined so far, total_tabs - pending_tabs. */
  total_tabs: number
  /** null while it joins them; "space": the disk has too little room for the backup it makes first (needed_bytes);
   *  "backup": the backup failed for another reason, which its log says. Both are tried again every 30 seconds. */
  waiting: "space" | "backup" | null
  /** What the backup needs (the database's size times 1.1) while waiting is "space"; else null. */
  needed_bytes: number | null
}

/** The settings page's disk numbers in one place (Settings.storage, budget_mb, auto_free): the dashboard warns from
 *  warn_at_pct, and says by auto_free what happens from free_to_pct on (the oldest replays are deleted) or when the
 *  budget is full; disk and replays_stopped say why new replays stop while the disk is below its floor. */
export type Storage = {
  used_bytes: number; budget_mb: number; warn_at_pct: number; days_left: number | null; auto_free: boolean
  /** The share of the budget at which freeing space starts, and under which it stops. */
  free_to_pct: number
  disk: Disk; replays_stopped: ReplaysStopped
}

// ---------------------------------------------------------------- GET /api/sessions?verdict=&turns=&evidence=&agent=&range=&dimension=&key=&path=&cursor=

/** verdict: one verdict; turns: an Agent session's split (keeps only Agent sessions); evidence: thin keeps the Human
 *  sessions cake couldn't tell; agent: a label from agent_names (a product's name picks all its forms); dimension + key:
 *  the sessions of one row of the dashboard's Sources, Devices or Geography tables (dimension without key: those without
 *  a value);
 *  path: an exact stored pathname from Paths, over Agent and Human sessions; cursor: `next` of the page before. */
export type SessionsQuery = {
  verdict?: Verdict; turns?: AgentTurns; evidence?: Evidence; agent?: string; range?: DateRange; dimension?: WebDimension; key?: string
  path?: string; cursor?: string; intent?: IntentKey
}
export type SessionsPage = {
  /** Counts under agent, range, dimension and path, whatever the verdict and turns filters. */
  counts: SessionCounts
  /** How many sessions every filter keeps. */
  total: number
  /** The agent filter's choices: the named agents' labels, each by its own count, most first (a product that comes in
   *  more than one form, one choice a form), as the dashboard counts them. */
  agent_names: string[]
  /** Newest first. */
  results: SessionSummary[]
  /** Opaque cursor for the next page, or null on the last page. */
  next: string | null
  /** The most sessions one page holds. */
  page_size: number
  /** The overview's visit_upgrade: while it is under way, each tab session not joined yet is a row of its own. */
  visit_upgrade: VisitUpgrade | null
  /** How many sessions have each kept likely intent, under every filter but intent (the samples have none). */
  intent_counts?: Record<IntentKey, number>
}

// ---------------------------------------------------------------- GET /api/session/<id> and its replay (./session-types.ts)

export type { Action, FollowStretch, Intent, LayerId, LayerReasons, LayerState, Network, Reason, ReasonKind, ReplayChunk, ReplayEvent, ReplayInfo, ReplayMissing, ServerHalf, ServerPage, SessionDetail, SessionPage, SessionTab, TabReplay } from "./session-types"

// ---------------------------------------------------------------- GET and POST /api/settings

/** Whether visits arrive from a source: shown as Receiving, Waiting or Not connected. */
export type Connection = "receiving" | "waiting" | "not_connected"
/** Where the website's visits arrive: this computer's AgentCake, or AgentCake installed on a server (server mode). */
export type Route = "this_computer" | "server"
/** The last log import of the site's web server: when, the log's format, and the recommended request headers its
 *  log lacks or leaves empty on every page request. */
export type LogImport = { last: string; format: string; missing: string[]; empty: string[] }

/** The last update of the lists: when it ran, in the server's words ("Yesterday 03:12"); whether it succeeded; why not. */
export type LastUpdate = { when: string; ok: boolean; error: string | null }

export type Settings = {
  /** The website's domain, "" until it is set; the key its page script sends (null before AgentCake first started). */
  site_domain: string
  site_key: string | null
  /** The line a site adds to its pages, with this AgentCake's address and the site key. */
  script_tag: string
  sources: { site: Connection; server_half: Connection }
  /** When each source last sent something, in the server's words ("Today 09:12"); null when it never did. */
  last_seen: { site: string | null; server_half: string | null }
  route: Route
  /** missing: request headers that none of the site's latest page requests brought its server (something in front of
   *  the server removes them); logs: the last log import, null before the first. */
  server_half: { missing: string[]; logs: LogImport | null }
  /** How often the open page asks for sources and last_seen again ("connected" within 10 seconds). */
  refresh_ms: number
  /** The agent and network lists in use (they come with each release, and an update replaces them): their date, how
   *  old they are, whether that is past max_age_days, and the command that downloads newer ones; the last update
   *  (monthly or by the command; null before the first), the failed updates in a row and whether that is enough to
   *  warn; whether the update takes in the city database too (only on a server that reads the visitor's address). */
  lists: {
    built: string; age_days: number; max_age_days: number; stale: boolean; update_command: string
    last_update: LastUpdate | null; failures: number; failing: boolean; city_database: boolean
  }
  /** Whether AgentCake downloads the latest lists, and on a server the city database, once a month (on by default). */
  lists_auto_update: boolean
  /** 0 keeps everything. */
  retention_days: number
  retention_choices: number[]
  budget_mb: number
  budget_choices_mb: number[]
  auto_free: boolean
  /** days_left: when the budget is full at last week's pace; null when nothing was added last week. free_to_pct: the
   *  share of the budget at which freeing space starts and under which it stops (auto_free_target_ratio), as
   *  auto_free's description states it. */
  storage: { used_bytes: number; warn_at_pct: number; days_left: number | null; disk: Disk; replays_stopped: ReplaysStopped; free_to_pct: number }
  /** The page script's settings: watch the site's own document lookups; CSS selectors of parts of its pages never
   *  recorded, on top of cake.js's own private elements. */
  hook_dom: boolean
  hide_selectors: string
  /** The IANA time zone days and times are written in ("America/Los_Angeles"); "" follows this computer's. */
  timezone: string
  /** The shop's pages by parts of their path, comma-separated ("/product/", "/checkout/success"): a page whose path
   *  contains one is that page; "" names none. The order page is the goal: without it no orders are counted. */
  shop_product_paths: string
  shop_cart_paths: string
  shop_checkout_paths: string
  shop_order_paths: string
  /** This computer's time zone: its IANA name (null when nothing names one) and what the pages call it now ("PST"). */
  timezone_machine: { name: string | null; short: string }
  database: { path: string; sessions: number }
}

/** POST body (Content-Type: application/json): only the fields to change; the answer is the whole Settings. */
export type SettingsUpdate = {
  retention_days?: number
  budget_mb?: number
  auto_free?: boolean
  site_domain?: string
  hook_dom?: boolean
  hide_selectors?: string
  timezone?: string
  lists_auto_update?: boolean
  shop_product_paths?: string
  shop_cart_paths?: string
  shop_checkout_paths?: string
  shop_order_paths?: string
}

// ---------------------------------------------------------------- GET /api/timezones

/** The time zones the settings page lists: UTC, then IANA's zones, each labelled with its offset from UTC now. */
export type Timezones = { zones: { name: string; label: string }[] }

// ---------------------------------------------------------------- GET /api/setup

/** The home page's ways to connect (the sentence for a coding agent, in English, and the commands of `setup --print`) and its example preview. */
export type Setup = {
  /** The one sentence for a coding agent, in English. */
  sentence: string
  /** Commands for the Terminal tab, one per line, placeholders only. */
  terminal: string
  /** The On a server tab's three things for the subdomain route, one line each, placeholders only: the commands that
   *  start AgentCake and Caddy from the release folder, the DNS record for cake.<the site's domain>, and the settings
   *  that tell AgentCake on the server its address (public_url). */
  server: { install: string; dns: string; settings: string }
  /** Shown as "Sample data" until real sessions arrive. */
  example: { sessions: SessionSummary[]; timeline: Timeline }
  /** At any time: the sessions the lists show, how many of them the website sent (site: all but those an earlier
   *  AgentCake's demo shop recorded) and how many are Agent sessions. Until the website's first session the home page
   *  shows how to connect it (like PostHog 1.0's overlay before the first event); the dashboard shows how to connect
   *  it until the first session of any kind, and says it isn't connected while only demo shop sessions are listed. */
  recorded: { sessions: number; site: number; agent: number }
}

// ---------------------------------------------------------------- GET and POST /api/register

/** Whether this data folder has registered with Tartini AI: until it has, the pages show the registration card
 *  before anything else. Also the answer to a POST that was sent. */
export type Registration = {
  registered: boolean
  /** What was sent, exactly as "View registration data" showed it, and when (formatted by the server); null before. */
  sent: { body: string; when: string } | null
  /** The checks the card makes before its button turns on, the ones cake makes before it sends: the email address
   *  matches email_pattern as a whole and has at most email_max_chars characters; a company at most company_max_chars. */
  email_pattern: string
  email_max_chars: number
  company_max_chars: number
  /** Where to write to have a registration deleted (PRIVACY.md). */
  delete_contact: string
}

/** POST body (Content-Type: application/json): the registration exactly as the card's "View registration data" shows it,
 *  JSON.stringify(payload, null, 2) with the keys in this order, company only when given. cake sends that text on
 *  unchanged (agentcake/register.py); a body in any other form is a 400. */
export type RegistrationPayload = { email: string; company?: string; product_updates: boolean; consent_version: string }

/** The disk that holds the data: bytes, and whether its free space is below the floor (disk_min_free_mb). */
export type Disk = { total: number; free: number; min_free: number; low: boolean }

/** Why new replays are not being stored, if they aren't: the disk is below its floor (none is deleted for it); the disk
 *  budget is full and nothing is left to delete. */
export type ReplaysStopped = "disk" | "budget" | null
export type { Attribution, PlaceSource, Places } from "./place-types"
export type { AddressCheck, Health } from "./health-types"

// ---------------------------------------------------------------- GET and POST /api/login, POST /api/logout

/** Whether this browser has a login to the dashboard at a web address, the answer of GET /api/login, POST /api/login
 *  (true) and POST /api/logout (false). GET /api/login: {"logged_in": true} with a login, even while logging in is
 *  closed, else {"logged_in": false}; 503 while no dashboard password is set; 403 while logging in is closed and
 *  this browser has no login; 404 on the local page (127.0.0.1), which has no login. POST /api/login: {"logged_in":
 *  true} and the login's cookie; 400 no password sent; 401 incorrect password; 429 this address waits (Retry-After,
 *  in seconds); 403 logging in is closed; 503 no dashboard password is set. POST /api/logout (body {}):
 *  {"logged_in": false}, and this browser's login ends and its cookie is emptied, whether it had a live login, an
 *  ended one or none. Any other /api request: 503 while no dashboard password is set, else 401 without a login.
 *  Every request: 421 for another host name; 403 for a POST that the dashboard's own page did not send, or an /api
 *  GET that another site or the website's pages sent; 415 for a POST that is not JSON. Each non-2xx answer is an
 *  ApiErrorBody: show its sentence. */
export type LoginState = { logged_in: boolean }

/** POST /api/login body (Content-Type: application/json), from the dashboard's own page: the password as typed. */
export type LoginPayload = { password: string }

// ---------------------------------------------------------------- GET /api/web?range= (./web-types.ts)

export type { ActiveTime, AgentNumbers, PathRow, TrendEvery, TrendInterval, TrendNumbers, WebAnalytics, WebDimension, WebQuery, WebRow, WebTable } from "./web-types"
export type { AgentOrders, Blocker, BlockerKind, BlockerMoment, Orders, OrdersFunnelStep, OrdersQuery, OrdersReport, ShopStep, StepCounts } from "./order-types"

// ---------------------------------------------------------------- GET /api/funnel?range=&step=&step=

/** Each step counts visits that reached every preceding step in order. Agent includes Human + agent. */
export type FunnelStep = { path: string; agent: number; human: number }
export type FunnelReport = { steps: FunnelStep[] }

// ---------------------------------------------------------------- errors

/** The body of every answer that is not 2xx: what happened, in a sentence the page can show. */
export type ApiErrorBody = { error: string }
