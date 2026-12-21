# Questions about AgentCake

Short answers, with links to the documents that give the details.

## How do I detect AI agents visiting my website?

Add AgentCake's page script to your pages and run AgentCake on your computer or on a server your site can reach. Each
visit that runs the script is then classified as Human, Agent, or Script bot. You can watch replays and see the reasons
for each classification. Names come from the User-Agent, from signed requests and from the traces some agents and tools
leave in the page or the browser. On a server, the network address ranges that companies publish for their agents can
also show which company's agent it is. Traces in the browser and the way the pointer, keys and scrolling move cover
agents that don't name themselves.

To set it up, paste the instructions from the [README](../README.md#install) into a coding agent. The agent installs
AgentCake and connects your website. If AgentCake is already installed, copy the instructions for your agent from the
**Connect your website** page.

## Can AgentCake detect Claude in Chrome?

Yes, while it marks the page it drives. Claude in Chrome draws its own marks on the page while it acts, such as its
"Claude is working here" tag and its Stop button, and older versions left elements and styles in the page; the page
script notices them. In our tests it recognized 151 of 170 Claude in Chrome
sessions; the 19 it missed are PostHog replays, which hold only its behavior, and lab recordings with no actions
([how it is measured](../eval/README.md)).

## Which agents and automation tools does it recognize?

Among others:

- **Agents that name themselves or sign their requests:** ChatGPT, Manus.
- **Agents that leave traces in the pages they drive:** Claude in Chrome, Grok Bot and Muse. When Grok Bot sends the
  GrokAgent User-Agent token, AgentCake uses the same name. [Grok Bot's listed identity](https://radar.cloudflare.com/bots/directory/grok-bot)
- **Automation tools:** Playwright, Puppeteer, Selenium. Such a name says which tool ran the browser. An AI agent or a
  script can use it.

Each is named with how sure AgentCake is: Verified (a signature or a published IP range) or Likely (the name it gives,
or its own traces). When AgentCake can't name an agent, the label says what the evidence shows, such as Unnamed ·
Automated browser, Unnamed · Cloud browser or Unnamed · Browser extension. A server that receives visitors' network
addresses also checks them against the ranges that companies publish for their agents. If an unnamed agent's address is
in a range that OpenAI publishes for its agents, for example, its label is OpenAI. When the evidence also shows an
automated browser, a cloud browser or a browser extension, that follows the company's name, as in OpenAI · Cloud
browser. When AgentCake finds an agent but none of these clues tells it more, the label is just Unnamed
([what each label means](../README.md#faq)).

For every name AgentCake knows and how it recognizes each one, see
[AI agents and bots AgentCake recognizes](agents.md).

## How does it tell humans from AI agents?

Four layers, all on your machine: the agent's name (User-Agent, signed requests), its verification (on a server:
signatures and published IP ranges), the browser's environment (automation traces, an extension taking over the page)
and the behavior (how the pointer, keys and scrolling move). On a server that receives visitors' network addresses,
published IP ranges can also show the company behind an agent without a name. The lists of names and IP ranges are
included with each release. AgentCake downloads newer lists once a month, or when you run `agentcake lists update`.

## How accurate is it?

We tested it on 14 data sets from about 350 websites, each test session one tab, the part of a visit AgentCake
classifies. It recognized 1,018 of 1,118 agent sessions from 37 tools, and mistook 2 of 7,122 sessions by at least 400
real people for an agent. Where a human and an agent took turns, it judged 81 of 159 sessions Human + agent and put the
hand-off a median of 0 seconds from the real one. An agent that moves and
types like a human, with no name and no trace, can pass as a human. [`eval/README.md`](../eval/README.md) says how each
number is counted and where it falls short.

## What is a session?

One browser's visit to your site, across all of its tabs. It ends once no tab has had activity for more than 30 minutes,
or once it's more than 24 hours old. The next activity in any tab starts a new session. Activity includes clicking,
scrolling, typing and opening a page; typing in a password field, a field marked for card details or another field your
site marks private doesn't count. Leaving a tab open isn't activity, but a page that reloads by itself creates some.
Each subdomain of your site, such as shop.example.com, keeps its own sessions. AgentCake classifies each tab on its own
and gives the session one classification. If it found an agent in any tab, it's an Agent session. It's Human + agent
when AgentCake also found a human, in the agent's tab or in another tab. A tab with limited evidence (see the next
answer) doesn't count as finding a human. It's a Script bot session only when every tab is a Script bot, and a Human
session otherwise. The session's replay follows the visitor from tab to tab, and its timeline shows the whole visit as
one bar.

## What do Human, Agent, and Script bot mean?

- **Human:** AgentCake judged that only a human used your site. Sessions that AgentCake can't classify also count as
  Human, with the **Limited evidence** tag. For example, on a computer, each tab had fewer than 3 actions, such as
  clicks or bursts of typing, and nothing else pointed to an agent or a bot. Or some signs pointed to a human and others
  to an agent, as when a visitor uses only the keyboard. To see why, open the session in **Session replay** and look
  under **Why this classification**. A session that AgentCake hasn't classified yet also counts as Human, with the
  Limited evidence tag, until it's classified.
- **Agent:** AgentCake found signs of software that can use a browser by itself, such as Claude in Chrome or Playwright.
  The signs can be the name it gives, a signature, a network address that an operator publishes for its agents, marks it
  leaves in the browser, or pointer movements, keyboard timing and scrolling ([how AgentCake
  checks](#how-does-it-tell-humans-from-ai-agents)). The software may have acted on your site, or AgentCake may only
  have found it in the browser. Agent only means that AgentCake found no human taking part. Strong signs of automation
  can outweigh actions that look human. Human + agent means that it found a human too, in the agent's tab or in another
  tab of the same session.
- **Script bot:** A program that ran the page script and identified itself as a bot on AgentCake's list. On a server,
  AgentCake can confirm the name of some Script bots, such as Googlebot, from the network address they came from.
  Examples are search engines, services that check whether your site is up and chat apps that build link previews. A
  program that AgentCake catches posing as a known bot counts as an agent. AgentCake records Script bot sessions. The
  dashboard's five overall cards include them: Sessions, Visitors, Page views, Active time spent and Pages per session.
  Each of these also has its own Script bot card. The Top agents and Trends charts, the Paths, Sources, Devices and
  Geography tables, and the Path funnel leave them out. So does Session replay when you open it from a path in the
  Paths table. To see them there, choose **Remove filter** beside the path and select **All** or **Script bot**.

In **Session replay**, the **Activity timeline** of a Human or Agent session shows when AgentCake saw a human or an
agent acting. It marks a stretch Unknown when it couldn't tell who was acting. Where AgentCake had too little to judge,
or skipped its behavior check on a phone or tablet, the timeline shows no Human or Agent stretch.

AgentCake's behavior check judges pointer movements, keyboard timing and scrolling on a computer. When the browser
reports a phone or tablet, AgentCake skips that check. It checks instead whether the details the browser reports, such
as the screen size and touch support, fit a real phone or tablet. If they do, and nothing else points to an agent or a
bot, the tab counts as Human, without the Limited evidence tag. An agent that drives a real phone without leaving traces
can get the same result. If they don't fit, and nothing points to an agent or a bot, the tab has the Limited evidence
tag. So does a tab whose only finding is that it opened in an AI app's built-in browser: people use that browser too, so
the browser alone doesn't show who acted. To see why, open the session in **Session replay** and look under **Why this
classification**. If the session has several tabs, choose the tab there.

AgentCake only counts visits that run the page script, so crawlers and bots that don't run JavaScript aren't recorded.
For how AgentCake counts visitors, page views and active time, see the
[FAQ in the README](../README.md#faq).

## Does it block AI agents?

No. AgentCake records and explains; it never blocks or challenges a visitor, and your site works the same with it.

## How is this different from replaying my own AI agent's runs?

Tools that replay your own agent show what your agent did in its browser. AgentCake works the other way round: it
records the visitors of your website and tells you which of them showed signs of an AI agent or browser automation, and,
when it can tell, when a human and an agent took turns.

## How is it different from web analytics and bot protection?

Web analytics count visitors, and bot protection decides whether a request gets through. AgentCake records each visit
that runs its page script and classifies it as Human, Agent or Script bot, with the reasons. For PostHog, Google
Analytics, Cloudflare and other tools, see [How AgentCake compares](compare.md).

## Does it send my visitors' data anywhere?

No. The page script sends visits only to your own AgentCake, and AgentCake sends no telemetry. AgentCake uses the
internet only to register once, to run site and server checks, and to download its lists. On a server, AgentCake also
downloads the city database. By default, AgentCake downloads these files once a month. You can turn this off in
Settings. What visitors type into form fields is masked. Which keys they press, passwords, card numbers, cookies and IP
addresses are never recorded. To count visitors, the page script keeps a random ID in each visitor's browser, which
expires a year after their last visit ([`PRIVACY.md`](../PRIVACY.md)).

## Does a visitor who uses two devices count twice?

Yes, unless your site tells AgentCake when they sign in. Call `window.cake.identify(user.id)` after a visitor signs in,
with an internal ID that is hard to guess (not an e-mail address or a number that counts up), and `window.cake.reset()`
when they sign out. Each visitor who signs in then counts once across browsers and devices. The first time a browser's
visitor ID is linked to an account, its earlier visits without an account count toward that account too. The browser
sends only a one-way hash of the ID with your site key, never the ID. Your site key is public, so the hash is a
pseudonym, not anonymous data ([`PRIVACY.md`](../PRIVACY.md#counting-a-signed-in-visitor-once)).

## Does it call an AI service to decide?

No. AgentCake classifies every session on your computer or server. Each classification is based on AgentCake's lists
and on what the page script and your web server report.

## Which computers does it run on?

AgentCake runs on macOS, Linux, and Windows 10 or 11, with uv or Python 3.11 or later. On Windows, you run its
commands in PowerShell. On a server, it runs on Linux, with Docker Compose or systemd. To install it, have a coding
agent follow [`INSTALL.md`](../INSTALL.md), or follow the [manual install guide](manual-install.md) yourself.

## Can I run it on a server for a public website?

Yes. You can run AgentCake on your own server with Docker Compose or systemd. By default, your pages load the page
script from a subdomain of your site, such as `cake.example.com`. If your site already has a load balancer or a reverse
proxy, you can use a path of your own site instead. By default, only the page script and the collect endpoint are
public. By default, the dashboard opens only on the server, and you open it from your computer through an SSH tunnel.
You can also open it at a web address of your own, such as `agentcake.example.com`, with a password. Then its login
page is public too. For details, see [`SERVER.md`](../SERVER.md#the-dashboard).

## Is it free and open source?

Yes, under the MIT licence ([`LICENSE`](../LICENSE)). The third-party code it bundles keeps its own licences
([`THIRD_PARTY.md`](../THIRD_PARTY.md)).
