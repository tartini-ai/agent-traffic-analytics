# Changelog

Every release of AgentCake, newest first. Each release's files and their `SHA256SUMS` are on
[GitHub Releases](https://github.com/tartini-ai/agent-traffic-analytics/releases).

## 0.6.5 (unreleased)

### Upgrading from 0.6.4

- The database gains one table, `shop_tabs`, which AgentCake adds by itself when it opens the database. It keeps what
  the dashboard's shop cards have read of each tab, and stays empty until you name your order page in Settings.

### The dashboard at a web address

- On a server, the dashboard can now also open at a web address of your own, such as `https://agentcake.example.com`,
  with a password. It's off by default. Until you turn it on, the dashboard opens only on the server, through an SSH
  tunnel, as before.
- To turn it on, add a DNS record for the name, and turn on the dashboard's block in `deploy/Caddyfile`. Then set
  `dashboard_listen` and `dashboard_url`, and restart AgentCake and Caddy. Last, set the password with
  `agentcake dashboard password` in a terminal on the server. For the steps, see "At a web address" in
  [`SERVER.md`](SERVER.md#at-a-web-address).
- Only the site owner sets the password, on the server. It needs at least 15 characters. A login lasts 14 days.
- After 5 wrong passwords in a row, an IP address waits 15 minutes. After 100 wrong passwords in a row, logging in
  closes until you set the password again. The SSH tunnel still opens the dashboard.
- Each response carries security headers, such as `Strict-Transport-Security` and a `Content-Security-Policy`.
- `agentcake doctor` checks the dashboard's name, certificate, login and headers. Whether or not the dashboard opens at
  a web address, it also checks that the subdomain that receives visits never opens the dashboard.
- When a coding agent sets up AgentCake on a server, it asks whether to open the dashboard at a web address. You type
  the password yourself.
- To keep an SSH tunnel to the dashboard open, `SERVER.md` adds `-o ServerAliveInterval=30` and a loop that opens the
  tunnel again.

### Security fixes

- Deleting a session no longer damages AgentCake's settings. A visitor's browser picks its own session's ID, and
  AgentCake 0.6.4 and earlier replaced a deleted session's ID, as a word, in every setting it kept, field names
  included. If a visitor named a session `salt` and you deleted that session, or deleted all data, AgentCake stopped
  importing web server logs. A server that reads visitors' addresses from its load balancer (`trust_lb`) also stopped
  recording visits: every upload that carried a visitor's address failed. Both lasted until AgentCake made a new address
  salt, which can take up to 30 days. Now a deletion changes only the one setting that names sessions: the record of the
  sessions `agentcake migrate` couldn't copy. A server that a deletion broke this way recovers at its next upload or log
  import after you upgrade.
- A client that sends its request slowly no longer holds a connection to AgentCake. In AgentCake 0.6.4 and earlier, a
  client that sent a byte now and then could keep a connection, and one of AgentCake's threads, for as long as it
  liked. Many such clients could use up the server's connections. This was true of every port AgentCake listens on.
  Now AgentCake drops a client that takes more than a minute to send a request's headers. It also drops a client whose
  request body arrives at less than 500 bytes a second after the first minute. `deploy/Caddyfile` now also cuts off a
  client that takes more than a minute to send a request's body, over HTTP/1.1 and HTTP/2. Caddy already cut off a
  client that took more than a minute to send a request's headers.
- Docker Compose now limits the size of each service's log. In AgentCake 0.6.4 and earlier, Docker's default log
  driver kept each container's log in one file with no size limit, so a flood of requests could fill the server's
  disk. Now `docker-compose.yml` keeps at most three log files of 10 MB for each service. It sets Docker's json-file
  log driver for both services. If you set a log driver in Docker's `daemon.json`, edit or remove the `logging`
  blocks in `docker-compose.yml`.
- AgentCake's answers no longer name the version of Python it runs on. In AgentCake 0.6.4 and earlier, each answer
  carried a Server header such as `BaseHTTP/0.6 Python/3.14.7`. Anyone who reached the port that receives visits could
  read it. Now every answer with headers, on each port AgentCake listens on, says `Server: AgentCake`.
- The monthly download of the agent lists and the city database, and `agentcake lists update`, no longer follow a
  redirect from HTTPS to plain HTTP. In 0.6.4, a download that a server redirected from HTTPS to plain HTTP on the same
  host was followed, so anyone on the network path could change what came back, such as the keys that verify agents'
  signatures. Such a redirect now fails the download, as a redirect to another host already did. A redirect that stays
  on HTTPS and on the same host is followed as before.

### Orders and where agents get stuck

- **Your shop**, a new card in Settings under Page script, names your shop's pages by parts of their paths: product
  pages, the cart, checkout and the order page, such as `/product/`, `/cart`, `/checkout` and `/checkout/success`. A
  page whose path contains one of a kind's parts is that kind of page. When parts of two kinds fit one path, the longer
  part decides, so `/checkout/success` is the order page. `agentcake config set` changes the same settings:
  `shop_product_paths`, `shop_cart_paths`, `shop_checkout_paths` and `shop_order_paths`.
- **Orders**, a new card on the dashboard after Path funnel, counts the orders of the Agent and Human sessions in the
  dashboard's date range. A session that opens the order page placed an order: one for each different address of the
  page, so a reload isn't a second order. If your order page has the same address for every order, a session counts
  one order at most. Orders by agent gives each agent's sessions, the sessions that ordered, their orders and the
  conversion rate, and each agent opens its sessions in Session replay. As on the rest of the dashboard, a Human +
  agent session counts as Agent, and Script bot sessions aren't counted. The cards show no amounts.
- **Shop funnel**, under Orders, has a row for each kind of page that Your shop names, from product pages to the order
  page. For Agent and Human sessions, each row shows how many got at least that far, as a share of the first row, and
  the median time they took from their first page view. It also shows how many stopped there without ordering, and the
  paths they viewed last. Each path opens the sessions that viewed it.
- **Where agents get stuck**, under Shop funnel, counts the Agent and Human sessions that met a login wall, a captcha
  or a changed price. A login wall is a sign-in page the shop sent the visitor to on the way, such as
  `/login?redirect=/checkout`. A captcha counts when it asked the visitor something, so invisible reCAPTCHA and
  hCaptcha and Cloudflare Turnstile aren't counted. A changed price is an order page whose total differs from the last
  total the cart or checkout showed. Each kind lists its latest moments, such as Tab 2 · 3:23. A moment opens the
  session's replay in that tab at that time.
- To count, AgentCake reads the sessions' recordings: their page views, their addresses and what their pages showed,
  never what visitors typed. It keeps when a total changed, not the total. Each time the dashboard asks, AgentCake
  reads for about 4 seconds. Until every session in the date range is read, a note under Orders says how many aren't
  counted yet, and a refresh counts more.
- A session page's address can name a moment, such as `#/sessions/<id>?tab=2&at=203000`: the page shows Tab 2 and
  plays its replay from 3:23. The link back to Session replay leaves the moment out.

### Detection

- A session's class and its percent no longer say opposite things. The percent says how sure AgentCake is of the class.
  When it's under 50%, the class now goes to the more likely side, and never towards an agent. An Agent or a Human +
  agent whose agent percent is under 50% is now a Human, at 100 minus that percent. The agent's traces and name stay in
  its reasons. A Human whose percent is under 50% now has the Limited evidence tag. In 0.6.4, a session could show
  Human + agent, 18%, or Human, 43%. In the data sets AgentCake is tested on, no session moves towards Agent. 18 test
  sessions made by joining an agent's recording to a person's are now Human, and 102 Humans now have the Limited
  evidence tag.
- A session with the Limited evidence tag no longer shows a percent, on the session page or in the session list. No
  layer found evidence that counts, and the session page now says so. In 0.6.4, such a session still showed a percent,
  such as 50%, the percent of no evidence, or 19% from a single pointer movement that the behavior model took for an
  agent's.
- Traces that count only together with another trace or with agent-like behavior no longer lower a person's percent
  when they're alone. In 0.6.4, they did: a person whose behavior gave 69% could show Human, 43%.
- In a session of several tabs, a tab with the Limited evidence tag where a person acted long enough to count now keeps
  the person's part next to an agent's tab, so the session is Human + agent. The person's stretch needs the length that
  makes a tab with its own agent traces Human + agent. In 0.6.4, a tab with limited evidence counted for nothing next to
  an agent's tab, so the session was an Agent. Sessions recorded before the upgrade get this when AgentCake classifies
  them again. In the data sets AgentCake is tested on, no session changes.
- When you import your web server's log, a signed request that may be another request's no longer names or verifies
  the session's agent. That's a log line matched to a page view by its time alone, one whose path, host or scheme isn't
  the page's or can't be read, and one matched to a page whose address was cut at its maximum length. Its signature now
  only says that a name the session claims doesn't match. AgentCake uses this reading only when it makes the session
  no more of an agent's, and otherwise classifies the session as before. In 0.6.4, a verified signature on such a line
  named the session's agent, and a forged one made the session an Agent impersonating the signer. A line imported
  before the upgrade kept no host, so when AgentCake classifies its session again, only its path is compared. The data
  sets AgentCake is tested on have no imported log, so no session there changes.
- In such a session, a product that drives its own cloud browser, such as Muse or Grok Bot, is now named by its own
  traces. Chrome with Muse's trace, a person's long stretch of activity and a verified ChatGPT signature on a line of
  this kind now shows Human + agent, Muse. In 0.6.4, it showed Human + agent, ChatGPT, verified. The class doesn't
  change.
- A User-Agent cut short after `AppleWebKit/537.36` no longer names an automated browser. Such User-Agents come from
  copied lists of fake ones. One is now only a weak sign among a session's reasons, as a User-Agent cut short after
  `Safari/537.3` already was. In 0.6.4, it named an automated browser, Truncated WebKit UA, so such a visit counted as
  an Agent.
- NotebookLM is now one agent, Google's, and Google's published addresses verify it whether its User-Agent says
  `Google-NotebookLM` or `NotebookLM`. In 0.6.4, the lists had a second NotebookLM, so a request whose User-Agent said
  `NotebookLM` alone wasn't verified, even from Google's addresses.
- A request from MiniMax Agent, or one whose User-Agent is just `node` or `Ruby`, now gets its name: MiniMax Agent,
  Node.js fetch or Ruby Net::HTTP. In 0.6.4, two entries on the lists matched each of these User-Agents, so such a
  request got no name, only a reason saying that its User-Agent matched more than one name.
- The company shown with an agent or bot is now a company's name, from the company's own page or from a list, or
  none. In 0.6.4, "Unknown" counted as a company, and some agents showed a whole sentence from a list as their company,
  such as "Cloudflare that returns rendered website content for research". The companies of 58 names change: 16 gain
  one, 17 show a shorter or corrected one (Allen Institute for AI is now Ai2), and 25 show none, as no page names one.
- A click is now a teleport only when the behavior model saw the pointer jump. That means a jump of more than 100
  pixels in under 50 ms just before the click, or no pointer move at all before it. In 0.6.4, a click right after the
  session's first recorded move was a teleport too. That fit a pointer at rest that moved once before a click.
- Fast arrivals now count only from the press before. In 0.6.4, a pointer path could reach back across earlier presses.
  One fast approach followed by quick presses with small moves in between counted as several fast arrivals. Now a
  press arrives fast only when its own part of the path, after the press before it, also reaches the target at full
  speed.
- When either check no longer counts in a session, the timeline judges the actions it covered by their own evidence.
  The stretch it covered still separates the timeline's parts. Without that, the timeline could join a person's actions
  next to it to the agent's part and give the agent more of the session. A person's part that such an action begins
  starts no later than it did. The agent percent of an Agent or Human + agent session reads those actions as before, so
  it's never surer. A Muse or Grok Bot session that showed a person taking over the live view still does.

### Fixes

- The server middleware now ignores spaces, tabs and line breaks around its secret, in Node.js, Python, PHP and the
  WordPress plugin. In 0.6.4, a secret saved with a line break at its end, as a pipe in PowerShell or a paste can leave
  it, made tokens that AgentCake couldn't verify. A secret that AgentCake makes holds none of these characters, so a
  working setup stays the same. In PHP, copy all three files: with 0.6.4's `cake_edge.json`, the new `cake_edge.php`
  turns itself off and says so in the error log, and your pages keep working.
- On the session page, the title, the timeline's hand-offs, who took each action in All actions and Share of actions now
  follow the same turns. Each "then" in the title is a hand-off on the timeline. Typing in a field is split where the
  typist changes, and a scroll stays with the wheel that caused it. Next to an agent's tab, a tab with the Limited
  evidence tag gives the person only the actions of a stretch long enough to count, as the classification does, and its
  other actions are Unknown. A Human + agent session whose person has no action in All actions is now titled like
  "Claude in Chrome, with a human in the browser". In 0.6.4, the title and the timeline counted the turns of a session
  of several tabs separately, so the title could say "then" where the timeline showed no hand-off. Classifications don't
  change. In the data sets AgentCake is tested on, with every session classified again, as AgentCake does after the
  upgrade, the 49 sessions of several tabs keep their titles and hand-offs, and Share of actions changes in 3 of them,
  by up to 6 points.
- On the session page, the agent's part of Share of actions is now rounded on its own, to the nearest whole percent,
  with a half rounded down. The Human and Unknown parts share the rest. In 0.6.4, the three parts were rounded
  together, so the agent's part could be a point off its own count: 4 of 11 actions showed Agent 37%, and now show 36%.
- After an upgrade, AgentCake no longer uses lists that an earlier version downloaded. Such lists could be dated after
  the new release's own lists and undo what the release changed until the next monthly update. The release's own lists
  now serve until AgentCake downloads lists of its own, which it does the next day instead of a month after the earlier
  version's last update.
- A downloaded copy of the lists that AgentCake can't read no longer stops it. AgentCake skips such a copy and uses the
  newest readable one, or the release's own lists. That's a copy with a pattern that Python can't compile, such as a
  repeat count past its limit or groups nested too deeply, JSON nested too deeply, or a damaged header. In 0.6.4, such
  a copy stopped `agentcake lists`, `agentcake doctor`, the update that would have replaced it, and every
  classification. A copy whose files come from different updates is now skipped too. In 0.6.4, it was used. The
  monthly update now reads the new lists before it puts them in place, so it no longer writes lists that AgentCake
  can't read: it's tried again later, and the lists in use stay.
- A session's replay no longer shows Pause with nothing moving after you press Play. In 0.6.4, it did in two cases.
  In one, you paused, jumped into a stretch of about 20 seconds or more with nothing recorded, and pressed Play, in a
  replay that AgentCake had compressed again, which it does at night after 14 days. In the other, with Follow the
  visitor, you paused during a tab's last mouse movements and pressed Play, and the replay didn't go on to the next tab
  either.
- With Follow the visitor, the replay now plays each tab until the visitor turns to another tab, and goes on there at
  that moment. In 0.6.4, it went on to the other tab as soon as the tab's last recorded event had played, and skipped
  the time between. After a pause and a jump past a tab's last recorded event, Play now plays on from there too. In
  0.6.4, it played that tab again from its start.
- When you pick one tab instead of Follow the visitor, Play in the time between two parts of that tab now plays on into
  the second part. A tab has two parts when it went quiet for 30 minutes and then went on. In 0.6.4, Play there played
  the first part again from its start.
- When a replay ends, or you jump to its end, the animations of the recorded page now stop, as they do when you pause.
  In 0.6.4, they kept moving.
- The replay no longer moves the keyboard focus into the recorded page at a moment when the visitor focused a field,
  such as by clicking into it. In 0.6.4, it did, so after that moment the arrow keys no longer moved the timeline. Such
  a field now shows without the browser's focus outline.

### Evaluation

- In `agentcake eval`, the takeover measures A3 and A4 now count each action as the session page shows it. In a
  session with the Limited evidence tag, the actions of an agent stretch that the classification didn't count are
  Unknown. A session that AgentCake leaves out, such as a page that was prerendered and never shown, is no longer
  scored, as a Script bot's isn't. In 0.6.4, A3 and A4 counted such actions as the agent's, and scored a session left
  out. No takeover session in the data sets AgentCake is tested on is either kind, so no figure changes.
- `agentcake eval`'s calibration table now checks the session percent without Script bot sessions. The check reads a
  session's percent as the chance that an agent acted, and a Script bot's percent says how sure AgentCake is of the
  bot's name. The data sets AgentCake is tested on have no Script bot session with an answer, so no figure changes.

### Local API

- `GET /api/orders?range=` is new: the orders of the range's Agent and Human sessions, by verdict and by agent, the
  shop funnel, and the login walls, captchas and changed prices with their latest moments. Before an order page is set,
  `set_up` is `false` and every count is zero.
- `GET /api/settings` gives, and `POST /api/settings` takes, the four shop settings. Each part starts with `/`, without
  a query string or fragment, and a pasted web address keeps its path.

### Documentation

- [`docs/agents.md`](docs/agents.md) lists every AI agent and bot AgentCake can name and how it recognizes each: by
  User-Agent, signature, published address range or traces in the page. It's written from the lists that ship with
  AgentCake. It has a table of the agents that act for people in a browser, and it names the agents AgentCake can't
  name yet.
- [`docs/compare.md`](docs/compare.md) sets AgentCake beside web analytics, bot protection and botscent. It asks eight
  questions and answers each for every tool from the tool's own documentation, with the page and the day it was read.
- `llms.txt` now lists both pages.

### Detection

- A trace that counts only together with another kind of trace or with agent-like behavior is now evidence only when
  its own kind has that company. In 0.6.4, once one kind had it, the session page listed every such trace as an
  agent's, also a trace of a kind that had none. Such a trace is now listed in grey, as something seen, and doesn't
  count as evidence. Classifications and their percentages don't change.
- The behavior model now recognizes the scrolls a page makes by itself after the visitor scrolled it, such as a smooth
  scroll after a key press, after a link to a place on the page or after a swipe on a touch screen. A scroll counts as
  the page's own when it comes at most a quarter of a second after the scroll before it, and at most 2 seconds after
  the last scroll that a wheel, a key, a touch or a held button made. It now counts as a scroll with the visitor's input
  behind it. In 0.6.4, it counted as scrolling without a wheel, which looks like an agent's.

### Other changes

- When your coding agent asks where AgentCake runs, it recommends a server, which receives the visits of all your
  website's visitors. It says that AgentCake on your computer receives none of your website's visits. It no longer
  calls your computer a trial or gives it a price.
- The shadcn CLI, which adds components to the local page's source, is now 4.23.1. Its newer ts-morph brings minimatch
  11.0.10, so `web/package.json` no longer sets minimatch's version. With 11.0.9, set before, an options object with a
  `__proto__` key could change how later calls with the same pattern match (GHSA-3924-r96c-gp9w). minimatch is used
  only during development and is in no release file. The built local page is unchanged, apart from the shadcn version
  that its third-party notices name.
- AgentCake's page on PyPI now has keywords, classifiers and a Documentation link to the README of the release.

### Known limits

- Deleting a session also removes the lines of `cake.log` that contain the session's ID as a word. `cake.log` is the log
  that `agentcake start` writes on your computer. A visitor's browser picks its own session's ID, so if a visitor names
  a session after a common word in the log, such as `Traceback`, deleting that session, or deleting all data, removes
  every line with that word. Your settings and recorded visits aren't affected.
- Where agents get stuck can miss a changed price, or show one that didn't happen, on a page that shows its total
  inside a web component through a slot: for example, a `<price-summary>` element that shows "Total" and the amount
  that the page writes inside it. AgentCake reads such an element's text in the order it was recorded, not in the order
  the page shows it.

## 0.6.4

Session replay lists every route of a single-page app, and the session list and the session page count them as the
dashboard does. Instinct's cloud browser gets its name, and two new signs of an agent read how a page was opened and how
fast the pointer reaches distant click targets. A site that imports its web server's log gets the header checks that a
site with the server middleware gets. On a server, GPTBot is verified at every address that OpenAI publishes for it.
The links under Agent sessions on the dashboard keep the date range, and on a path of your own site, `agentcake doctor`
accepts the page script address that the WordPress plugin writes. A review of the whole classification fixes ways in
which a person could be classified as an agent, and values that could stop a classification or lose an upload.

### Upgrading from 0.6.3

- To upgrade a server, follow "Upgrading" in [`SERVER.md`](SERVER.md#upgrading). On a computer, give your coding agent
  the instructions in [`README.md`](README.md) again. It asks you before it stops the running version. Your site key
  and your data stay the same.
- `deploy/cake.service`, `deploy/Caddyfile`, `docker-compose.yml`, `Dockerfile` and the database's format are the
  same as in 0.6.3.
- After the upgrade, AgentCake classifies the sessions it already has again with the new rules. A session is
  classified again when you open it, and the others in the background, newest first. A session whose replay was
  removed to free space keeps its 0.6.3 classification.

### Detection

- On a server, an address in more than one published IP range is now checked against each of them. OpenAI's ranges
  for OAI-SearchBot and GPTBot share 6 blocks, which hold 768 of the 2,704 addresses that OpenAI publishes for GPTBot.
  AgentCake 0.6.3 checked only the first range, OAI-SearchBot's, so a visit that called itself GPTBot from these
  addresses counted as an impersonation, and its session as Agent. It's now a Script bot session of GPTBot, Verified.
  A session recorded before the upgrade keeps its classification: AgentCake kept only the first range, not the
  address. Contributed by Vamsi-klu in [#24](https://github.com/tartini-ai/agent-traffic-analytics/pull/24).
- A page that a program may have opened is now a sign of an agent. The page request says that the browser opened the
  address itself, as it does for a typed address or a bookmark, but the page reports a referrer, such as a search
  engine. A click from another site usually says cross-site, and a typed address has no referrer. Pages that a search
  engine prefetched or prerendered are left out. The sign counts only together with another trace or with agent-like
  behavior. The rule needs the server middleware on your site, and reads Chrome and other Chromium browsers on
  computers without a touch screen.
- Instinct is now named by its cloud computer: Linux, Google Chrome, software graphics, a 1920 x 1080 screen, 4
  processor cores and 8 GB of memory. The rule only names an agent that other evidence found, as likely. It never
  decides whether a session is an agent. In 0.6.3, only botscent's two page traces named Instinct, and a recent
  Instinct session showed neither.
- An agent that a name-only trace names now counts as its product's kind of agent. The session page explains it as an
  AI agent's visit, also when the browser shows automation markers. In 0.6.3, the page explained such a session as an
  automated browser's. Instinct's sessions are labelled Instinct · Cloud browser.
- On a site that imports its web server's log with `agentcake logs import`, each page request in the log now goes
  through the header checks that a page the server middleware signs gets. HeadlessChrome in the User-Agent or
  Sec-CH-UA header is a sign of automation, and a first page opened from another site without a click, tap or key
  press is a weak sign of an extension. A header that the log format doesn't record counts as unknown, not as
  missing. When the server middleware signed the same page, its headers count instead of the log's. Contributed by
  Vamsi-klu in [#25](https://github.com/tartini-ai/agent-traffic-analytics/pull/25).
- The behavior model now checks how fast the pointer reaches distant click targets. In the recorded Instinct session,
  the pointer crossed 370 to 1,180 pixels to each click in a tenth to a sixth of a second and clicked as it arrived.
  People slow down near the target: in public data sets of 5,245 people's sessions, none had most of its long moves
  that fast. The check is one kind of agent evidence, and a session needs a second kind before it counts as an agent.
- A person who comes back to a page after 30 minutes, in a tab where an agent worked before, is now classified by what
  happens in the new session. The new session keeps only what describes the browser, such as its screen and its
  User-Agent. In 0.6.3, it also took the earlier session's agent traces, such as Claude in Chrome's indicator and the
  page lookups an agent made. A person who clicked 31 minutes after Claude in Chrome worked on the page was classified
  as Human + agent, Claude in Chrome, 99%.
- On a server, AgentCake no longer reads a page's signed data when it was made for another browser than the one that
  sends the page's uploads. That happens when a shared cache keeps a page with its Server-Timing header and serves it to
  everyone. In 0.6.3, the visitor took the headers of the request that filled the cache: a Chrome visitor whose cached
  page Googlebot had fetched was classified as an Agent impersonating Googlebot, 99%.
- A page that the browser prerendered and never showed no longer counts in the classification: not its User-Agent, its
  server data, its signature, its uploads or its events. Neither does the request a browser makes to prefetch a page:
  its User-Agent and its signature claim no longer count. In 0.6.3, either could still give the session its User-Agent,
  which could make a person an impersonation, and a never-shown page's events reached the behavior model. A prerendered
  page that the visitor then saw now counts, also when it recorded no input there. 0.6.3 left such a page out.
- A visit from a phone or a tablet that recorded no environment, such as a page left within its first moment or a visit
  recorded by cake.js 0.3.4, now goes by the device type its User-Agent gives. In 0.6.3, it went to the desktop behavior
  model whatever its device, so an iPhone's taps read as a mouse's clicks.
- The behavior model now reads more of a person's ordinary input as what it is. A double-click counts as two clicks, not
  three actions. A held key's repeats aren't typing, and a click made with the keyboard has no pointer position.
  Safari's reports of a resting pointer while the page moves under it aren't movement. Several moves in one millisecond
  no longer give a move rate of zero, and lifting one of two fingers no longer ends the other finger's touch. On a
  browser that rounds event times, such as Tor Browser or Firefox with resistFingerprinting, the typing rhythm isn't
  measured. In 0.6.3, each of these could make a person's input look like an agent's.
- Clicks, typed input and changes that a page's own scripts make no longer count as the visitor's actions: not in the
  behavior model, the timeline or the session page's All actions list. The browser marks such events as not from the
  visitor. In 0.6.3, a page's scripted clicks could make up a session's minimum number of actions, split a person's
  typing in two, and count as the visitor's actions.
- Web Bot Auth: a session's first request that names a signature agent without a signature no longer keeps the session's
  later signed requests from being verified. In 0.6.3, the agent's name then stayed self-reported. A session that begins
  after 30 idle minutes also no longer takes the result of the session before it.
- Behavior alone now makes a session an Agent only when the part that looks like an agent's clicked or typed. When that
  part only scrolled or moved the pointer, the session now counts as Human with the Limited evidence tag, and its
  reasons say that the agent's run of actions is too short to count. In the data sets AgentCake is tested on, this
  changes one session: a person's, which 0.6.3 classified as an Agent, 99%, from its scrolls and pointer movement alone.
- A visitor whose uploads reach AgentCake without the Accept-Language header, but with the browser's other headers, is
  no longer classified as an Agent from that alone. A proxy between the visitor and AgentCake can remove that header.
  The session page now lists the missing header as a weak sign, as it already did when the User-Agent was replaced or
  the Sec-Fetch headers were removed on the way too. chrome-headless-shell, which sends no Accept-Language, is still
  found by its other traces, such as HeadlessChrome in its User-Agent.
- With the `hook_dom` setting on, a document lookup whose call stack names an automation tool's script, such as a site's
  own file named `UtilityScript.js`, now counts only when that frame is Puppeteer's or Playwright's own. In 0.6.3, such
  a file name alone could make a site's visitors Agents. `hook_dom` is off unless you turn it on.
- Two traces that one extension makes together now count as one kind of evidence: a User-Agent switcher's two
  mismatches, and a fingerprint-spoofing extension's traces in the plugin list and the list of file types. Like a single
  trace, each pair counts only together with another kind of trace or with agent-like behavior. In 0.6.3, either pair
  could make a short visit an Agent, 90%. A plain Chromium on an Android tablet also no longer gets the trace of a
  browser whose brands match Chrome for Testing's.
- When the uploads from a page reach AgentCake with a User-Agent that the page didn't report, an HTTP library's or an
  automated browser's name that only the uploads give no longer counts, unless another User-Agent names such a tool too.
  That happens when a site passes the uploads on through its own code, such as a Go program, instead of a reverse proxy.
  Any other name that only the uploads give counts as before. In 0.6.3, every visitor of such a site was classified as
  an Agent.
- Playwright's and Selenium's traces among a page's global variables now count only the variables that these tools add,
  by name: Playwright's own, the one OpenAI's agents add when they drive Playwright, ChromeDriver's, and the ones that
  BotD lists for Selenium and WebDriver. The reason for Playwright's trace now names the variables that the page had. In
  0.6.3, any global variable with Playwright in its name counted, so a site's own variable such as `playwrightBiography`
  would have made every visitor an Agent named Playwright, and Selenium's variables were matched by their shape. Its
  reason named `__pwInitScripts` and `__playwright__binding__` whatever the page had.
- The element that Claude in Chrome adds to a page, a `<div>` without attributes that holds a closed shadow root, now
  only names Claude in Chrome when another trace or the behavior model finds an agent. It no longer counts as evidence
  of an agent, because an ordinary element can look the same. In 0.6.3, it counted together with another trace, so a
  person with DevTools open, which leaves a trace of its own, on a page with such an element was classified as an Agent
  named Claude in Chrome.
- The lists that ship with AgentCake were built on 2026-12-02. They name the same agents and bots as 0.6.3's.
  ChatGPT's key directory has a second key, and the published addresses of iCloud Private Relay, AWS and DigitalOcean
  changed.

### Fixes

- On the dashboard, Watch replays and each agent's link under Agent sessions now open Session replay with the
  dashboard's date range, as the links in Deep dive do. In 0.6.3, they always opened the last 7 days, so the list
  could show other sessions than the dashboard counted, or none. Contributed by Vamsi-klu in
  [#22](https://github.com/tartini-ai/agent-traffic-analytics/pull/22).
- With [a path of your own site](SERVER.md#a-path-of-your-own-site-advanced), `agentcake doctor` now accepts a page
  that loads the page script from your site's full address, such as `https://example.com/cake/cake.js`, with or
  without `www.`. That's the address the WordPress plugin writes. In 0.6.3, doctor accepted only the path, such as
  `/cake/cake.js`, so a WordPress site set up this way failed "Page loading cake.js". Contributed by Vamsi-klu in
  [#23](https://github.com/tartini-ai/agent-traffic-analytics/pull/23).
- `agentcake doctor`'s check "Page loading cake.js" no longer passes a page that names the page script's address only
  inside another script's address, such as `/loader.js?next=/cake/cake.js`. The browser loads `/loader.js` there.
  The check now also reads the scheme and host of the address in any case, as browsers do.
- Session replay lists every route of a single-page app in Pages visited, from the moment the visitor went there, and
  the session list and the session page now count them as the dashboard does. In 0.6.3, a route entered and left
  between two uploads was missing, and the other routes started at the time of an upload. Each click or scroll now
  counts on the route that was open at that moment, and the replay's address bar shows each route, in every tab.
  cake.js also notices a route change at its next upload, and times it at the input that showed it. Contributed by
  Vamsi-klu in [#26](https://github.com/tartini-ai/agent-traffic-analytics/pull/26).
- On the session page, the Server half table no longer counts a single-page app's routes as pages without the server
  middleware's signed data. Only a page load brings that data. In 0.6.3, a session with one signed page load and
  routes that its uploads showed got a note such as "1 of 2 pages don't have signed data". A page that was already
  open when the session began counts no page load either, such as a tab that a visitor comes back to after 30 minutes.
  In 0.6.3, a session of two tabs got the same note when its only page load was signed. A session that loaded no
  page, because the visitor only came back to one, no longer tells you to set up the server middleware.
- On the session page, the behavior layer of a Human + agent session without a hand-off now shows what it found,
  such as Human with its percent. That's a session whose agent is named by the browser or a signature, while only a
  person acts. In 0.6.3, the layer said that a human and an agent took turns.
- In a session of several tabs, the timeline and the title now show the hand-off back to a person who acts again
  after an agent acted in another tab. In 0.6.3, they missed it when the person's stretch of activity began before
  the agent's. A change of hands within one tab is also marked once, where 0.6.3 could mark it twice.
- A session's page and replay now open when its recording holds a number too large for JSON, or an input whose type
  isn't text. cake.js never sends either, but another script that sends to AgentCake can. In 0.6.3, such a session
  didn't open.
- A session that AgentCake can't classify no longer holds up the others. In 0.6.3, every maintenance round, the
  dashboard and each opening of its page tried it again, with its error in the log each time. Enough such sessions used
  up each round, so after an upgrade other sessions kept their old classification. Such a session now keeps its last
  classification and is tried again only when new data comes or a version with other rules is installed. Its replay is
  kept, so a later version can still classify it. A session whose replay was removed to free space no longer takes every
  round's turns either.
- Values that cake.js never sends no longer stop a classification or lose an upload. Another script that sends to
  AgentCake can send them, and AgentCake now reads such a value as not recorded. In 0.6.3, about 50 of them could stop
  the classification of a session, or fail an upload with error 500 and lose its batch, such as a page's referrer that
  isn't text or a time zone offset too large to store, and a classification could hold a number too large for JSON. The
  same goes for a list update whose build date isn't a date, which stopped every classification, a Web Bot Auth key
  directory with one key whose type isn't text, which hid its other keys, and a log line whose request can't be read,
  which stopped the log import.
- When you import your web server's log, a line that appears twice in one import now matches one page view. In 0.6.3,
  the second copy could match another visitor's page view and give it the line's signature. A request path longer than
  200 characters is now matched in full. In 0.6.3, only its first 200 characters were compared, so it could match
  another page view close in time.
- On the session page, the timeline and the layers now show what the classification decided. A Human session with the
  Limited evidence tag shows no agent stretch and no agent share, and neither does a person's session that an assistive
  tool explains. Two stretches that begin at the same moment both show, and stretches no longer overlap. The environment
  layer no longer shows a trace that the classification didn't count as Agent at 90%. Hand-off and indicator moments
  count from the session's first page, also in a session that began on a page left open for 30 minutes.

### Evaluation

- `agentcake eval`'s table of recording cohorts also counts Grok Bot's visits in a data folder, labelled `grok-bot`
  in `truth_goal.jsonl`: the visits it made alone and the visits where a person took over, with how many of them were
  named Grok Bot. Visits with too little data count too. See [`eval/README.md`](eval/README.md#recording-cohorts).
  Threshold A2 lists recordings labelled `grok-bot` as a reference line. Contributed by Vamsi-klu in
  [#15](https://github.com/tartini-ai/agent-traffic-analytics/pull/15).
- For hand-offs, the table now shows how many true hand-offs the timeline marked within A5's limit, and A5's median.
  It no longer shows the count of hand-offs found at any distance, which could count one marked hand-off several
  times.

### Documentation

- The README's FAQ is shorter, in English and in Chinese: 9 questions, each folded as before
  ([#27](https://github.com/tartini-ai/agent-traffic-analytics/pull/27),
  [#28](https://github.com/tartini-ai/agent-traffic-analytics/pull/28)). [`docs/FAQ.md`](docs/FAQ.md) now gives the
  whole rule for classifying a session of several tabs, which the README's FAQ no longer has.
- [`docs/collect-format.md`](docs/collect-format.md) says when cake.js makes a `path` record and which time it
  gives it, which address a batch has when it's sent for a session that ends, and that `session` is one of a batch's
  `why` values.
- With [`INSTALL.md`](INSTALL.md), a coding agent now says in its plan how it will do each task, such as adding a DNS
  record in the browser where you're signed in or with step-by-step guidance, instead of asking about it before the
  plan.

### Other changes

- minimatch, which the shadcn CLI uses to add components to the local page's source, is now 11.0.9. The 11.0.4 used
  before could compile long wildcard patterns in quadratic time (GHSA-cf2h-pxjq-68xw), exhaust memory through its
  pattern cache (GHSA-hqmv-qgp3-jx75), and make `escape()` match more or less than its input (GHSA-c859-jr93-m5j4).
  minimatch is used only during development: it's in no release file, and the built local page is unchanged.
- cross-spawn, which the shadcn CLI uses to start programs, is now 7.1.2. On Windows, with the 7.0.6 used before, the
  arguments of a batch file could run other commands (GHSA-ghv9-86vm-4v8m). Like minimatch, it's used only during
  development and is in no release file.

## 0.6.3

A path on the dashboard opens its sessions in Session replay, a new Path funnel counts the sessions that view pages in
a set order, a session can be deleted from its replay page, and a session's timeline is one bar again, however many
tabs it had. An agent AgentCake can't name is labelled by what the evidence shows, such as Unnamed · Automated browser.
Grok Bot is told apart from Muse, Muse's Chrome extension gets its name, and more automated browsers are named
Playwright or Puppeteer. A Muse or Grok Bot session whose actions look like a person's is now shown as Agent only,
unless its timeline shows the agent acting and a hand-off.

### Upgrading from 0.6.2

- To upgrade a server, follow "Upgrading" in [`SERVER.md`](SERVER.md#upgrading). On a computer, give your coding agent
  the instructions in [`README.md`](README.md) again. It asks you before it stops the running version. Your site key
  and your data stay the same.
- `deploy/cake.service`, `deploy/Caddyfile`, `docker-compose.yml` and `Dockerfile` are the same as in 0.6.2. The
  database gains one small table, `deletions`, which AgentCake adds by itself when it opens the database; 0.6.2 can
  still open it.
- After the upgrade, AgentCake classifies the sessions it already has again with the new rules. A session is
  classified again when you open it, and the others in the background, newest first. A session whose replay was
  removed to free space keeps its 0.6.2 classification.

### Dashboard and Session replay

- **Paths open their sessions**: a path in the dashboard's Paths table opens Session replay with the sessions that
  viewed it, in any of their tabs, as a row of Sources, Devices or Geography opens its sessions. The list keeps the
  dashboard's date range and the table's choice of All, Agent or Human. A tag in its filter bar names the path, and
  Remove filter beside it removes only the path.
- **Path funnel**, a new card under Paths: enter two or more page paths in the order a visit should view them, such as
  `/pricing` and `/checkout`, and run it. For each step it shows how many sessions reached it after the steps before
  it, as a share of the sessions at the first step, and how many dropped off since the step before, in all and for
  Agent and Human. A session counts once at each step, whichever of its tabs viewed the page, and a Human + agent
  session counts as Agent. The steps are kept in the page's address.
- **Delete session**, beside the link back to Session replay on a session's replay page, deletes that session, with
  its replay and every tab, once you confirm, and nothing more: a later session of the same tab stays. The session
  list opens again with its filters. If a backup or `cake.log` can't be cleaned, the page says so, and choosing Delete
  session again before you leave the page finishes it. After that, `agentcake delete --session <id>` with the same
  Session ID finishes it, and deletes nothing more either.
- These three were contributed by Vamsi-klu in [#14](https://github.com/tartini-ai/agent-traffic-analytics/pull/14).

### Local page

- A session's timeline is one bar for the whole visit again, however many tabs it had, with no tab drawn on it. Its
  grey means no one acted then, and a minute or more with no tab recording is shortened to a grey stretch, which on the
  session page says how long it lasted. A session's row in Session replay has one line too, instead of a line for
  each tab, and Why this classification picks its tab from a menu, as the replay does.
- An agent AgentCake can't name isn't just Unnamed anymore: its label says what the evidence shows, such as Unnamed ·
  Automated browser, Unnamed · Cloud browser or Unnamed · Browser extension, or the company whose published agent IP
  range the visit came from, such as OpenAI. Unnamed alone means the evidence shows nothing more.
- A product that comes in more than one form shows the form after its name, such as Muse · Cloud browser. The
  dashboard's agents and Top agents list each label on its own row.
- On the dashboard, an agent whose product comes in more than one form links to that form's sessions, such as Muse ·
  Cloud browser, and Session replay's agent filter lists each form on its own, by its own count.
- On a phone, the session page fits the screen: its replay, timeline and tables no longer run past the right edge.
- Links in tables, such as the paths in Paths and the times in All actions, are 32 px tall, so they're easier to tap.
- Below 1024 px wide, the top bar shows only its icons, so the Style menu stays in view.

### Detection

- Muse and Grok Bot drive their own cloud browser, where a person can act only by taking over from the agent. A
  session AgentCake names Muse or Grok Bot, whose actions look like a person's, is now Agent only: those actions count
  as the agent's, and the session's reasons say why. It is still Human + agent when its timeline shows the agent acting
  and a hand-off, in either order: a person who takes over the live view from the agent, or who signs in before the
  agent goes on. The rule needs the name: a cloud browser AgentCake can't name is judged as before. Contributed by
  Vamsi-klu in [#10](https://github.com/tartini-ai/agent-traffic-analytics/pull/10).
- Grok Bot has one name. A session whose User-Agent has the GrokAgent token is now named Grok Bot instead of
  GrokAgent, and the lists name xAI as Grok Bot's operator. Lists that AgentCake downloaded before the upgrade give it
  the same name. Vamsi-klu contributed the merge of the two names in
  [#8](https://github.com/tartini-ai/agent-traffic-analytics/pull/8).
- Grok Bot's cloud computer now runs 1Password, as Muse's cloud browser does, so AgentCake 0.6.2 named its sessions
  Muse. AgentCake now tells the two apart by the browser's brand list and names Grok Bot sessions Grok Bot. A cloud
  browser with 1Password that reports no brand list is an agent without a name.
- Grok Bot's cloud computer is now also named by its machine: Linux with Chrome 139 or later, graphics drawn in
  software by SwiftShader's Subzero, the Google Chrome brand, a 1920 × 1200 screen, 6 processor cores and 16 GB of
  memory. Grok Bot keeps its name if its computer stops running 1Password.
- AgentCake now names Muse's Chrome extension, as Likely, by the overlay it adds to the page while it acts, and shows
  such a session as Muse · Browser extension. The overlay only names an agent that the session's other evidence found
  when nothing else names it: on its own it changes nothing, and a person stays Human.
- AgentCake now names an automated browser it couldn't name as Playwright or Puppeteer, as Likely, when one of its
  pages has that tool's default size. For Playwright, that's a 1280 × 720 page on a screen of the same size. For
  Puppeteer, it's an 800 × 600 page in a wider window. With Extra automation detection on, the tool's own frames on
  the call stack of your site's document lookups name it too. The session's class and row stay the same. When other
  evidence points to a name, such as an agent product's trace or indicator, the default size names no tool.
- A session named after an automation tool, such as Selenium or curl, now says "The automation tool is Selenium.
  This can be an AI tool working for a human or a script." It no longer also says that the browser doesn't show
  which tool. A session that keeps an earlier version's classification, because its replay was removed to free
  space, reads the same way.
- When a session's name comes from a product's trace, its reason now says that AgentCake has seen this trace from the
  product, rather than that the trace belongs to it.
- A browser that draws its graphics in software, or that reports only the Chromium brand, is no longer taken for an
  agent on these signs alone, or with only the DevTools connection that open DevTools leave. A person on a virtual
  machine without a graphics card, using a plain Chromium build, now stays Human. With agent-like behavior or another
  trace, such a session is an Agent as before.
- AgentCake now reads how mouse presses arrive in Chrome and other Chromium browsers on a computer. When every press
  on a page, at two or more spots, reports no pressure and lands exactly where the pointer last moved, as a program's
  clicks through the DevTools protocol do, the session's reasons say so. With agent-like behavior, or with a trace
  that only an agent or an automation tool leaves, the session is an Agent. Clicks from screen readers and other
  assistive tools don't move the pointer, so they don't match. Pointer moves that all land on whole pixels on a
  high-resolution screen only add a reason.
- The lists that ship with AgentCake were built on 2026-11-28. They have 34 more names, all but one from PostHog's
  list, such as Claude Code, OpenAI File Downloader and Kagibot. Bravebot is now Brave's search crawler, KeenableBot is
  named Keenable, and OpenAI's published addresses for ChatGPT-User have 115 more blocks.

### Evaluation

- `agentcake eval`'s report has a table of recording cohorts: the labels that `mode_cohorts` in
  `agentcake/data/eval.json` names, counted on their own, per task and answer. The table only reports, and every
  session still counts everywhere else. Its first labels are Antigravity's: `agy`, its built-in browser agent, and
  `agy-human`, a person browsing in its built-in browser. A recording labelled `agy-human` is a clean human
  recording, which threshold A1 counts. See [`eval/README.md`](eval/README.md#recording-cohorts). The table first
  came in Vamsi-klu's [#9](https://github.com/tartini-ai/agent-traffic-analytics/pull/9).
- The report's A1 lines also say how many human sessions were judged Human + agent, when any were. The held-out
  scoreboard names Antigravity's built-in browser `antigravity-browser`, as the lists do.
- Threshold A6 counts an automated browser that has a name as right when its class and row are right, because its
  reasons now name the tool. One without a name still needs the reason that says the browser doesn't show which
  tool.

### Local API

- `GET /api/funnel?range=&step=&step=` is new: the Path funnel's Agent and Human sessions at each step. Each step is
  a path that starts with `/`, without a query string or fragment; fewer than two steps, or any other step, gets 400.
- `GET /api/sessions` takes `path`: only the Agent and Human sessions that viewed that exact path, in any of their
  tabs.
- `POST /api/delete` takes `{"visit": "<id>"}`: exactly that visit, every tab of it, as the replay page sends it. Its
  answer gives each backup's `cleaned` and `error`, and `log_error` when `cake.log` couldn't be rewritten; a backup
  that can't be cleaned no longer stops the others or makes the answer 500.
- The API gives each agent's operator and form beside its label: `operator` and `form` on agents, `agent_operator` and
  `agent_form` on sessions and their tabs.
- `GET /api/overview` and `GET /api/sessions` give `visit_upgrade`: after an upgrade from a version before 0.6.2, how
  many of the tabs that version recorded are still to be joined into sessions across tabs, of how many, and what the
  joining waits for (`space`, with `needed_bytes`, or `backup`); `null` otherwise.

### Fixes

- `agentcake session-counts --db <file>` counts a copy of `cake.db` without the `replays/` folder beside it, such as
  the one in `backups/`, instead of stopping with an error. Replay chunks it can't find change only the active time of
  a session whose tabs were shown at the same time.
- A deletion, from Delete session, Delete all data or `agentcake delete --session <id>`, goes on past a backup it can't
  clean or rewrite, and past a file in `backups/`, or `backups/` itself, that it can't open, and says so. Running it
  again finishes the cleaning and the rewriting, Delete all data too once no session is left. In 0.6.2, such a backup
  stopped the deletion with an error.
- After an upgrade from 0.6.0 or 0.6.1, AgentCake joins the tabs of the sessions it already has into sessions across
  tabs as soon as it starts, all at once. In 0.6.2, this began 30 seconds after the start and went on for 5 seconds
  every 30 seconds, and until it ended, the dashboard counted each older tab as a session of its own. Until it ends,
  the dashboard and Session replay now say so at the top, with how many of the tabs it has joined, or how much free
  disk the backup it makes first needs.

### Documentation

- [`THIRD_PARTY.md`](THIRD_PARTY.md) lists the Playwright, Puppeteer and puppeteer-extra source that the new naming
  rules follow.
- The README ends with an FAQ, in English and in Chinese, with 10 questions, each folded: what a session and active
  time are, what Human, Agent, Script bot and limited evidence mean, and how Human and Agent visitors and page views
  are counted. The answers on sessions and on Human, Agent and Script bot in [`docs/FAQ.md`](docs/FAQ.md) say the same.
- The README has a new animation: it scrolls through the dashboard to Sources by UTM campaign, opens one campaign's
  sessions, then replays a hand-off from Claude in Chrome to a human.
- The README and the FAQ say that the Path funnel leaves out Script bot sessions, and the FAQ that a path's list in
  Session replay does too. `PRIVACY.md`, `SERVER.md` and the privacy notice template's notes give Delete session as the
  first way to delete a session, and say what to do when cleanup isn't finished.
- [`SERVER.md`](SERVER.md) now says what a server without `trust_lb` can't do: check published IP ranges, show a
  company's name for an agent it can't name, match imported log lines, or compare an upload's network with the page
  request's. The privacy notice template now names the visit's identifier in local storage, and says that a visitor
  identifier is replaced after a year without a page view.
- To go back to the previous release with Docker Compose, "Upgrading" in [`SERVER.md`](SERVER.md#upgrading) now says
  to run `docker compose build` in the previous release folder. Each release builds an image of the same name, and
  Docker's containerd image store doesn't keep the previous image.

## 0.6.2

A session is now one browser's visit across all of its tabs, and a human who scrolls or hovers beside their work, or
whose page clicks by itself, is no longer shown as Human + agent.

### Upgrading from 0.6.1

- To upgrade a server, follow "Upgrading" in [`SERVER.md`](SERVER.md#upgrading). On a computer, give your coding agent
  the instructions in [`README.md`](README.md) again. It asks you before it stops the running version. Your site key
  and your data stay the same.
- `deploy/cake.service`, `deploy/Caddyfile`, `docker-compose.yml` and `Dockerfile` are the same as in 0.6.1. AgentCake
  adds a table and three columns to the database when it first opens it.
- After it starts, AgentCake joins the tabs of the sessions it already has into sessions across tabs, in the
  background. First it copies `cake.db` to `backups/`, which needs free disk of 1.1 times the database's size. New
  uploads wait while it copies, and none is lost. Until the joining is done, the dashboard counts each older tab as a
  session of its own. After it, there are fewer sessions, more pages per session and longer active time; visitors and
  page views stay the same. The copy stays in `backups/` until you delete it.
- AgentCake also classifies the sessions it already has again with the new rules. A session is classified again when
  you open it, and the others in the background, newest first. A session whose replay was removed to free space
  keeps its 0.6.1 classification.
- A tab that is open while your site starts serving the new page script begins a new session at its next page.

### Sessions across tabs

- A session is one browser's visit to your site, across all of its tabs. A new one starts once no tab has had
  activity for 30 minutes, or after 24 hours. Until now, each tab was a session of its own.
- The page script keeps the session's id in `localStorage`, which every tab of your site shares, and an id for each
  tab in `sessionStorage`. A duplicated tab, or a window your site opens with `window.open`, gets an id of its own.
  Where `localStorage` takes no writes, each tab is a session of its own; where no storage can be used, each page.
  When `window.cake.stop()` removes the ids in one tab, no other tab writes them back.
- AgentCake joins the tabs of a script that sends no session id, such as an older page script, by its visitor id,
  with the same rules.
- Each tab is still classified on its own. A session is an Agent session when an agent acted in any tab, and Human +
  agent when a human with enough actions acted in another tab too, or one tab was Human + agent. A tab with too few
  actions doesn't count next to a tab with enough. A session is a Script bot only when every tab is one.
- The session list has one row per session, with how many tabs it had and a line for each tab. On the session page,
  the replay follows the visitor from tab to tab, or shows the tab you pick. The timeline has a track for each tab and
  marks the hand-offs between tabs. Pages visited, Server middleware and All actions have a Tab column, and the
  reasons are shown for each tab.
- On the dashboard, Sessions counts sessions and Pages per session counts the pages of all their tabs. Active time is
  the time any tab of the session was shown: a moment two tabs were shown counts once. The source and the entry page
  are the first tab's.
- The old address of a tab opens the session it is part of now.
- `agentcake delete --session <id>` deletes the whole session, given the id of any of its tabs or the session's id. A
  retention of 30 or 90 days deletes whole sessions.
- New command: `agentcake session-counts [--db <file>]` counts a database's sessions both ways, one per tab and across
  tabs. It opens the database read-only and prints only counts, so you can see how your numbers will change before
  you upgrade a server.

### Detection

- A human is no longer shown as Human + agent for scrolling or hovering over a browser window that isn't active, for
  moving that window, or for a page's own scripts that click, such as an autoplaying carousel:
  - Acting while the page has no focus counts only clicks, key presses and typing. An agent that clicks or types into
    a window without focus still counts.
  - The movements a browser reports while a page scrolls under a pointer at rest don't count as movements without
    motion. A change in where the page sits on the screen doesn't count when the window moved by as much, when the
    next movement keeps it, or when it is 2 pixels or less. A click made with the keyboard is not a press.
  - Events a script sends count as automation only when they imitate a device: a pointer, a key, a wheel or a touch.
    A script's clicks and inputs, which sites send to drive their own widgets, don't, and behavior is read from the
    visitor's own input only.
  - Human + agent decided from behavior alone needs at least 3 clicks or inputs from the agent itself. Otherwise the
    session is Human, and its reasons show the agent's part as too short.
- When a name, a signature or a trace makes a session Human + agent but the agent took no action of its own, the
  title says "A human, with <agent> in the browser", and the agent's share of the actions is 0%.
- In our tests, AgentCake recognized 1,020 of 1,118 agent sessions (1,025 in 0.6.1) and judged 81 of 159 sessions with
  a hand-off Human + agent (106 in 0.6.1). It still judged 2 of 7,122 human sessions agents. See
  [`eval/README.md`](eval/README.md).

### Local page

- The pages open in the Minimal style unless this browser picked a style before. A browser that picked Cake keeps it.

### Install guide

- `INSTALL.md` asks the site owner about an install of a command-line tool as an item of its own, and doesn't ask
  about defaults the guide doesn't ask about. The agent's proposal names a domain as the other choice to an sslip.io
  name, with its risks. When the site owner approves only part of it, the agent does only that part and lists what is
  left. Its last message says that, after registering, the local page shows how to connect the website.

### Fixes

- `agentcake migrate` removes a backup copy that fails its check, instead of leaving it in `backups/`.
- A window geometry record whose values aren't numbers no longer keeps a session from being classified.

### Page script

- `cake.js` is 151 KiB minified, 49 KiB gzipped (148 KiB and 48 KiB in 0.6.1).

## 0.6.1

A visit from a real phone or tablet, with nothing else found, now counts as Human without the Limited evidence
tag.

### Upgrading from 0.6.0

- To upgrade a server, follow "Upgrading" in [`SERVER.md`](SERVER.md#upgrading). On a computer, give your coding agent
  the instructions in [`README.md`](README.md) again. It asks you before it stops the running version. Your site key
  and your data stay the same.
- `deploy/cake.service`, `deploy/Caddyfile`, `docker-compose.yml`, `Dockerfile` and the database's format are the
  same as in 0.6.0.
- After the upgrade, AgentCake classifies the sessions it already has again with the new rules. A session is
  classified again when you open it. The others are classified again in the background, newest first, up to 50 every
  30 seconds. The dashboard's counts change as this goes on.
- A session whose replay was removed to free space keeps its 0.6.0 classification. If it's a phone or tablet session
  shown as Human, it no longer shows a percent.

### Detection

- The behavior model isn't used on phones and tablets. A phone or tablet visit now counts as Human, without the
  Limited evidence tag, when all of these are true:
  - At least one page recorded the browser's details. On every page that did, the browser says it's a phone or
    tablet, reports touch points, and has a screen the size of the device that the User-Agent names.
  - The name and verification layers found nothing. The environment layer found only weak signals, which are for
    information only.
  - No rule names the browser the page is open in, such as Cursor's in-app browser, and no agent product's indicator
    appeared on a page.
- To check the device, AgentCake also recognizes these real devices:
  - Chrome on an Android tablet that shows the desktop site, which is its default there. Its User-Agent names no
    device.
  - A Pixel Tablet, whose User-Agent the Devices table reads as a phone's.
  - An iPad or iPhone that shows the desktop site. Its User-Agent names a Mac, so AgentCake reads the device from a
    web worker. If a page closed before its own web worker reported, AgentCake uses the device that the web workers
    of the visit's other pages reported, if they all reported the same iPad, iPhone, or iPod.
- Other phone or tablet visits that aren't an Agent or a Script bot still count as Human with the Limited evidence
  tag. When the device didn't pass the check, the behavior layer's reasons say which part failed: the browser reports
  a phone or tablet on some pages but not on others, a page reports no touch points or no valid screen size, the
  screen is too large or too small for the device type, the User-Agent names no phone or tablet, or no web worker
  reported the device of an iPad or iPhone that shows the desktop site.
- The behavior layer's first reason for a phone or tablet now reads "The browser reports a phone or tablet, so the
  behavior model isn't used."
- A phone or tablet session shown as Human doesn't show a percent, with or without the Limited evidence tag. An Agent
  or a Script bot on a phone keeps its percent.
- On phones and tablets, AgentCake no longer reads the weak signal "The visible page area became shorter." A mobile
  browser's address bar changes the page's height in the same way when it hides and appears.
- The Limited evidence count under Human on the dashboard and the Limited evidence filter of the session list follow
  the new rules.

### Local API

- `/api/session` gives `percent` as `null` for a phone or tablet session shown as Human.

## 0.6.0

You can have a coding agent set up AgentCake for your website after you approve its plan. On a server, AgentCake runs at
a subdomain of your site by default. AgentCake also downloads the latest agent lists every month.

### Upgrading from 0.5.1

- To upgrade a server, see "Upgrading from 0.5.1" in [`SERVER.md`](SERVER.md#upgrading-from-051). Your site key stays
  the same. The dashboard keeps all existing data.
- By default, AgentCake downloads updates from the internet every month. To stop these downloads, turn off **Automatic
  updates** in **Settings**.
- AgentCake no longer reads location headers from a load balancer. You can remove `X-Cake-Region`, `X-Cake-Subdivision`,
  and `X-Cake-City` from your load balancer's settings. Sessions recorded earlier keep their location data.
- For Next.js, Express, and Hono, copy the server middleware into an `agentcake-edge` folder in your repository. Vercel
  and other CI services can then install the middleware. To get the steps, run `agentcake setup --print --site`.

### Install with a coding agent

- Use the instructions in [`README.md`](README.md) to install AgentCake on your computer or a server. Paste them into a
  coding agent in your website's code folder. For a site builder, use a new, empty folder.
- The agent follows the guide in [`INSTALL.md`](INSTALL.md). The agent reviews your website's code, hosting, and DNS
  without changing any files. Answer the agent's questions about your website, such as its address.
- The agent will prompt you to approve its plan before it installs AgentCake. Each plan lists the setup, your tasks,
  the monthly cost of each item, and the total cost.
- The agent can also do these tasks:
  - Create a server
  - Add a DNS record
  - Deploy your website
  - Paste the script tag in a site builder
  - Check the setup with `agentcake doctor`
- These tasks might require you to sign in to your accounts, enter payment details, and accept terms.
- If AgentCake is already installed, copy the instructions for your agent from the **Connect your website** page.
- AgentCake recognizes a folder with only a WordPress theme or plugin as a WordPress site. The setup steps for this
  folder use AgentCake's WordPress plugin.

### Install on a server

- By default, your website's pages load the page script from a subdomain, such as `cake.example.com`. To start AgentCake
  and Caddy, run `docker compose up -d` in the release folder on the server.
- Caddy automatically obtains and renews the HTTPS certificate for your subdomain. Caddy forwards only requests for
  `/cake/cake.js` and `/cake/collect` to AgentCake. For details, see [`SERVER.md`](SERVER.md).
- If your site has its own load balancer or reverse proxy, you can use a path of your site instead. With either option,
  the dashboard is available only at 127.0.0.1 on the server.
- Use the new `public_url` setting for the address where browsers reach AgentCake on a subdomain. For details, see
  "Settings" in [`SERVER.md`](SERVER.md#settings).
- With the new `proxy_hops` setting, AgentCake can read the visitor's IP address from `X-Forwarded-For` on the path
  option. By default, the value is 0, and AgentCake reads `X-Cake-Client-IP` as before.
- On the public listener, `/cake/collect` supports CORS, so pages on your website can send data to your subdomain. No
  cookies are sent or requested.
- The setup page shows the commands and the DNS record that a subdomain needs. To get the script tag for your subdomain,
  set `public_url` and run `agentcake setup --print --site`.
- To use CloudFront with the path option, follow the steps in [`SERVER.md`](SERVER.md#path-rules). Requests from
  CloudFront to the server use plain HTTP on port 8080 and travel over the internet.
- If your site doesn't have its own domain, you can use a free sslip.io name for AgentCake's server. To learn about the
  risks, see "Sites without their own domain" in [`SERVER.md`](SERVER.md#sites-without-their-own-domain).
- To compare hosting platforms and their requirements, see [`docs/hosting.md`](docs/hosting.md). It shows which setups
  are free and the approximate monthly cost of the others.
- With Docker Compose, you can back up the `agentcake-data` volume with the commands in "Backups" in
  [`SERVER.md`](SERVER.md#backups).

### `agentcake doctor`

- For a subdomain, doctor checks each step that a visitor's browser takes to reach AgentCake. Doctor's test upload
  doesn't count as a visit. For the path option, doctor runs three of these checks:
  - **Self-check upload**
  - **Visitor IP address**
  - **Recent visitor IP addresses**
- When a header is removed or replaced, doctor can identify the CDN or proxy that AgentCake runs behind. For some
  platforms, doctor also shows the setting to change.
- The self-check upload can fail with a 403 error from CloudFront. To fix it, check that the `/cake/*` behavior forwards
  requests to AgentCake and allows POST. Doctor shows which **Allowed HTTP methods** to choose.
- Doctor shows a warning instead of a failure in these cases:
  - Proxied DNS records on Cloudflare
  - Cached pages without the token
  - Uncached pages that time out
- On a server, doctor shows a warning when the city database is missing or old. The warning says when AgentCake
  downloads the database, or shows the command that downloads it.
- For Next.js, Express, and Hono, doctor checks the `agentcake-edge` folder. For each problem, doctor shows how to fix
  it.
- For a folder with only a WordPress theme or plugin, doctor skips the code checks. To check the plugin, set `site_url`
  to a page of your WordPress site.
- When `agentcake doctor --url` can't verify a site's HTTPS certificate, it says why. For example, the certificate has
  expired, is self-signed, or is for another host name.
- When the certificate's issuer isn't trusted, doctor also lists possible causes, such as a proxy that replaces
  certificates. Doctor no longer blames a sandbox for certificate errors.

### Location

- When an upload arrives, AgentCake looks up the visitor's country, region, and city in the server's city database.
  Sessions recorded while the server has no city database show Not set as their country.
- The city database is DB-IP's IP to City Lite, under the CC BY 4.0 license. AgentCake doesn't store the visitor's IP
  address or send any data about it outside your server.
- By default, AgentCake downloads a missing database 1 to 15 minutes after it starts. It does this only on a server that
  reads visitors' IP addresses. To see the database in use, run `agentcake lists`.
- In **Geography**, the Region and City tables are grouped by country. Sessions without a known region or city appear in
  one row per country, such as "Germany – Not set".
- While the database is in use, the dashboard and the session page show "IP Geolocation by DB-IP" with a link to DB-IP.
  The database's license requires this credit.

### Automatic updates

- Once a month, `agentcake serve` downloads the latest agent lists and IP ranges. On a server that reads visitors' IP
  addresses, AgentCake also downloads the city database. You can also run `agentcake lists update`.
- The updates connect only to public addresses that are listed in AgentCake's data files. The updates don't send any
  data about your site, its visitors, or your installation. For details, see [`PRIVACY.md`](PRIVACY.md).
- In **Settings**, use the **Automatic updates** switch to turn the updates on or off. By default, the switch is on,
  both on your computer and on a server. The setting is `lists_auto_update`.
- If you turn off **Automatic updates** while the lists download, AgentCake skips the city database. When a download
  fails, AgentCake keeps the lists or database in use and tries again the next day.
- Settings shows when the last update ran and whether it succeeded. Doctor and `/api/health` also show the last update.
  AgentCake records the updates in `updates.json` in the data folder.
- Updates run at the lowest CPU priority on every server, with Docker Compose or systemd. On a server with 1 vCPU,
  Docker reports AgentCake as healthy during the first update.
- The Docker health check has a timeout of 30 seconds.
- With systemd, AgentCake keeps running if an update exceeds the memory limit. **Settings** and `agentcake doctor` show
  the failed update. To install the new `deploy/cake.service`, follow the steps in [`SERVER.md`](SERVER.md#upgrading).

### Detection

- With CloudFront's default settings, the session page lists the missing `Accept-Language` header only as a weak signal.
  This also applies to other proxies that change the `User-Agent` header or remove `Sec-Fetch-Mode`.
- AgentCake can now verify signed agents behind a proxy that changes the `Host` header. AgentCake also checks the
  signature against `site_domain` and the host in `public_url`.
- If most recent sessions with an IP address come from a CDN, AgentCake might read the CDN's address. The dashboard
  shows a warning, and sessions that end during this time are classified without IP addresses.
- On a server, AgentCake ignores the order of request headers, because a proxy or CDN might change it.
- AgentCake stores the `Host` header of each upload, which contains your site's name or AgentCake's name. Doctor uses
  this header to check that its test upload arrives unchanged. For details, see [`PRIVACY.md`](PRIVACY.md).
- AgentCake checks whether a phone or tablet user agent matches the browser. Device emulation in developer tools can
  cause the same mismatches. These mismatches alone don't classify a session as Agent.
- In desktop mode, an iPad page reports a Mac, while its web worker reports an iPad. On a touch screen, AgentCake
  doesn't treat this as a mismatch.
- The bundled lists date from November 19, 2026, and include these changes:
  - CloudFront ranges marked as CDN
  - More PerplexityBot and Claude-Agent ranges
  - Updated iCloud Private Relay ranges
  - Updated AWS ranges

### Dashboard

- **Script bot** is the new name of the **Bot** classification. AgentCake records only bots that run the page script.
  This count differs from the bot traffic in other analytics tools.
- Counts on the dashboard and in Session replay use a thousands separator, such as 1,900. The API returns numbers
  without a separator.
- The local pages have two styles: **Cake**, which is the default, and **Minimal**, a plain style for reports and
  screenshots. To switch, use the **Style** menu in the top bar. Your browser saves your selection.
- The local pages always use a light theme.
- The behavior model doesn't classify phone or tablet visits. If such a visit is classified as Human with limited
  evidence, its session page has the title "Phone or tablet visit".

### Local API

- Both `/api/health` and `/api/overview` return a new `address_check` field. It shows how many recent sessions with an
  IP address came from a CDN. It also indicates whether AgentCake might be reading a CDN's IP address.
- The new `places` field in `/api/health` shows the city database in use. The new `updates` field shows the status of
  automatic updates. `/api/settings` also includes `lists_auto_update` and the result of the last update.
- In `/api/web`, the `place` field shows where Geography gets its location data. When AgentCake uses the city database,
  the `attribution` field in `/api/session` contains DB-IP's credit.
- The new `server` field in `/api/setup` contains the server setup that the setup page shows.
- The API continues to use `bot` in field names and values for Script bot sessions.

### Fixes

- AgentCake compresses the page script, cake.js, with gzip for browsers that support it. This reduces the download from
  148 KB to 48 KB. AgentCake also sends an ETag for the script.
- You don't need to restart AgentCake after `agentcake lists update`. This also applies to the keys that verify Web Bot
  Auth signatures.
- When a download is shorter than its `Content-Length` header, AgentCake tries the download again. If every attempt
  fails, AgentCake keeps using the current lists.
- AgentCake rejects these POST requests on both listeners. It returns an error and closes the connection without reading
  the body:
  - No `Content-Length` header
  - Two `Content-Length` headers
  - A negative or non-numeric length
  - A length above the limit
  - A `Transfer-Encoding` header
- To clear the `site_dir` setting, run `agentcake config set site_dir ""`. This command doesn't set `site_dir` to the
  current folder.
- The WordPress plugin's signatures work on PHP without `getallheaders()`. On the Plugins page, WordPress shows the
  plugin's version as 0.6.0.

### Removed

- To run AgentCake, use `bin/agentcake` or the installed `agentcake` command. The release doesn't include `bin/cake` or
  `cake.py` from 0.3.x. If your systemd service runs `cake.py`, install `deploy/cake.service` again.
- If a page still loads `/rrweb-record.min.js` or `/cake/rrweb-record.min.js`, remove that script tag. This recorder
  file from 0.3.x is no longer available. The page script includes the session recorder.
- For more about these changes, see "Upgrading" in [`SERVER.md`](SERVER.md#upgrading).

## 0.5.1

Last 24 hours replaces Today, dates and times follow a time zone you can choose, and the date ranges and their
comparison work as PostHog's web analytics does.

### Dashboard

- **Last 24 hours replaces Today** in the date filter of the dashboard and the session list. Today counted from
  midnight in the server's time zone: on a server set to UTC it started over late in the afternoon in California, and
  showed 0 until new sessions came. Last 24 hours runs from the start of the hour 24 hours ago to now. Last 7 days is
  still the default, and a link to the old Today range opens on it.
- **Time zone**: a new setting, in Settings or `agentcake config set timezone America/Los_Angeles`, for every date and
  time on the dashboard and in Session replay: where a day starts, the hours and days of Trends, and words such as
  Today 21:12. By default AgentCake follows the time zone of the computer or server it runs on, as before. A note under
  Trends names the time zone in use ("Times in PST").
- **Last 7 days and Last 30 days** start at midnight 7 and 30 days ago, as PostHog's do, so they hold 8 and 31 days,
  today's included. Their numbers can be larger than before.
- **Agent sessions** compares each range with its previous period, as long as the range and right before it, as
  PostHog does: the change, and the previous count ("+12", "vs. 30 prior"). It compared with a week earlier before.
- **Trends** shows Last 24 hours by hour, from the hour 24 hours ago to the current one, each hour with its date
  ("Nov 15, 23:00"). All time is by day now, as the last 7 and 30 days are; a range that crosses a new year names the
  year in its days ("Nov 3, 2025"). Its time axis names the hours or days at an even step: every 3 hours for Last 24
  hours, every day for Last 7 days, every 3 days for Last 30 days, and each month for All time ("Nov 2026"). On a
  narrow screen, where the labels would touch, the step doubles, and All time names quarters or years. Hovering still
  shows each hour or day.

### Command line

- `agentcake doctor` writes the time of the last log import in AgentCake's time zone, and names it.

### Local API

- `range=24h` takes the place of `range=today` on `/api/overview`, `/api/web` and `/api/sessions`, which now answer
  `range=today` with 400, as for any unknown range.
- `/api/overview`'s `agent_last_week` is `agent_earlier`: the Agent sessions of the range's previous period.
- `/api/web` says the time zone of its days and hours (`time_zone`), `/api/settings` reads and saves `timezone`, and
  `/api/timezones` lists the time zones that Settings offers.
- `/api/web`'s `trends` gives each point's hour or day as `key`, and how often the time axis names one as `every` (a
  number of points, or `month`).

## 0.5.0

The first public release: the repository is public, and the release's wheel is on PyPI. The browsers built into AI
apps now name the browser without deciding who acted, Antigravity's in-app browser is recognized, the bundled lists are
new, a site that records its own console no longer looks like a debugging connection, and the release files carry only
what an installation runs.

### Install

- **A public repository**: the release downloads with curl, without a GitHub sign-in. [`README.md`](README.md) and
  [`INSTALL.md`](INSTALL.md) no longer describe the private preview's download with the GitHub CLI.
- **PyPI**: when a release is published, `.github/workflows/pypi.yml` checks the release's wheel against its
  `SHA256SUMS` and uploads that wheel, and nothing else, to PyPI as `agentcake`, with Trusted Publishing and no token.
- README's pictures and links name their files at the release's tag, so the README shows the same on GitHub and on
  PyPI.

### Detection

- **The browsers built into AI apps only name the browser**: the in-app browsers of Antigravity, Codex and Cursor,
  ChatGPT Desktop, Claude Desktop and PostHog Desktop are browsers that people also use by hand. Their name, from the
  User-Agent or from a product rule, no longer makes a session Agent or Human + agent by itself. Automation traces and
  behavior decide who acted, as in any other browser, and the browser's name is the agent's when the session is Agent
  or Human + agent. When another product rule names the agent in such a browser, such as ChatGPT for Chrome's badge,
  the session names that agent instead of saying that its names disagree. Sessions in Codex's in-app browser keep their
  class and name, and some show a lower percent.
- **Antigravity in-app browser**: recognized by the `Antigravity/<version>` that ends its User-Agent, in every version.
  Its list of browser brands, which names only Chromium, no longer counts as an automation trace there.
- **Debugging connections**: the page script's check for a DevTools-protocol client now logs in a hidden frame of its
  own, which it removes at once. A site's own console recorder (rrweb's console plugin, analytics and error trackers)
  reads what the page logs, as such a client does, so every visitor of that site matched the check; a client with
  Runtime enabled still does. Sessions recorded by an earlier page script are judged as before. On a page whose
  sandbox policy keeps the frame apart, the check doesn't run.
- **Bundled lists, built on 2026-11-16**: HatchFeed, which ai.robots.txt lists as the link-preview fetcher of Meta's
  Muse, is a new name. On a server, OAI-AdsBot is verified against OpenAI's published addresses, and a visitor that
  calls itself OAI-AdsBot from anywhere else is an impersonation, as with GPTBot and OAI-SearchBot. Claude-Agent's
  entry follows Anthropic's own documentation.

### Evaluation

- **A website's own labelled sessions, held out**: given a copy of a website's data folder (with its `config.json`, so
  that a server's sessions are judged as on a server) and a list of its sessions whose answers you know, `agentcake eval
  --site-home <folder> --truth-site <list>` counts them on their own, in the sessions table and the scoreboard's
  held-out lines, and in no pooled rate, calibration or threshold ([`eval/README.md`](eval/README.md)).
- A rate in the report says how many sessions it left out as too little data, and A2 says, as A1 does, that A8 counts
  them.
- The figures in [`eval/README.md`](eval/README.md) are counted again with this release's code. They are unchanged,
  except that 5 sessions in Antigravity's in-app browser are now too little data instead of Not sure.

### Fixes

- **Help for one command**: `--help` or `-h` after a command prints its help and runs nothing. Before, `agentcake start
  --help` started AgentCake, `agentcake stop --help` stopped it and `agentcake ping --help` sent a test visit. A word a
  command doesn't take, or an option without its value, now stops it before anything runs, and the error names the
  word or the option.
- **The documents a sentence names**: where the command line, the API or the local pages name `SERVER.md` or
  `PRIVACY.md`, they give its address in the repository at this version's tag. An installation from the wheel or
  `agentcake.pyz` doesn't carry these files, so a coding agent couldn't find them.
- **An address that can't be read**, such as one with an unclosed IPv6 bracket, no longer stops a session from being
  judged or a server's log lines from being matched: the page view is matched by its time alone, as one without an
  address. A request whose target can't be read gets a 400 on both listeners instead of no answer, and a mistyped
  `register_url` of that kind is reported as unreachable, as any other address that isn't one.
- **One time for an agent on a session page**: the summary says an agent was active from its first to its last action,
  as Every action lists them, and the reasons give no other time for it. A reason that rests on a working indicator,
  such as Claude in Chrome's, no longer names the times the indicator was visible, which could run past the agent's
  last action.

### Removed

- The release files no longer carry the evaluation code: `agentcake eval` runs from a checkout of the source, which has
  its thresholds and data sets, and an installed AgentCake says so. Nor do they carry the page script's sources or the
  tool that builds it from them, now `tools/build_js.py` in the source (an installation serves the built cake.js, whose
  first line names that tool), or `copy.zh.json`, which nothing read.

### Deprecated

- cake 0.3.x's entry points, `bin/cake` and `cake.py`, and the recorder file that pages set up for cake 0.3.x still
  load, `/rrweb-record.min.js` (`/cake/rrweb-record.min.js` on a server), will be removed in the next release. Use
  `bin/agentcake` or the installed `agentcake` command; the page script has had the recorder inside since 0.4.0.

### Other changes

- [`README.md`](README.md) asks whether some of a site's visits come from AI agents, cites HUMAN Security's figure for
  the growth of traffic from AI agents and agentic browsers, and says that AgentCake can make mistakes. It has a new
  animation and, under it, a row of pictures of the dashboard and the session list that scrolls sideways.
- The name is written AgentCake, one word, everywhere: in the documents, the comments and the first line of the page
  script, whose build id changes with it while its code stays the same.
- Every warning and note on the local pages has the same look: its text in the alert's own colour, with a contrast of
  at least 6.5:1 in both themes. Before, the disk warnings, some warnings in Settings, a session's summary and the
  dashboard's note that a website isn't connected used the main text colour.

## 0.4.2

Web analytics for human and agent sessions on the dashboard, visitors counted across devices when your site says who
signed in, plainer words on every local page, and a fix for a new installation's first page.

### Dashboard

- **Key metrics**: sessions, visitors, page views, active time spent and pages per session, below the Agent sessions
  block.
- **Trends**: one of those five metrics over time, with a line for Human and one for Agent sessions: by hour for
  Today, by day for the last 7 and 30 days, and by month for All time.
- **Paths, Sources, Devices and Geography**: four tables that each show All, Agent or Human sessions, with each row's
  sessions, visitors and page views, and for All the Agent sessions' share. Sources break down by channel, referring
  domain and campaign (UTM) fields, Devices by device type, browser and operating system, and Geography by region,
  country, city, time zone and language. Country, region and city come from a load balancer, so they appear only on a
  server.
- **Top agents** (was Agents that visited) shows the same five metrics for each agent, and every agent is named.
  Unnamed agents share one grey avatar.
- **Reference**, at the bottom, in place of the table of what AgentCake records: the session categories, and which
  visits are counted.
- Until your website sends its own first session, the home page keeps showing how to connect it. Sessions that an
  earlier AgentCake's demo shop recorded don't count.
- **Hover text**: every tooltip and hint on the local pages has the same look, starts each line at the left edge, and
  opens after the pointer rests for 400 ms, or at once on keyboard focus.
- Every dropdown has the same height, and every card title has an icon. The Visitors card's description is two
  sentences, and Top agents and Trends no longer have an information icon beside their metric menus.

### Sessions, visitors and sources

- **Sessions**: a session is one browser tab's activity, and it ends after 30 minutes without activity or after 24
  hours. Each tab keeps its own session, so a human in one tab and an agent in another never share a timeline.
  AgentCake splits uploads from page scripts that don't apply these rules in the same way.
- **Visitors**: the page script keeps a random ID in the browser's local storage, not in a cookie, until a year after
  the visitor's last page view. AgentCake counts visitors by this ID.
- **Signed-in visitors**: call `window.cake.identify(id)` after a visitor signs in and `window.cake.reset()` when they
  sign out. Each signed-in visitor then counts once across browsers and devices, including their visits from before
  they signed in. The browser sends only a one-way hash of the ID with your site key ([`PRIVACY.md`](PRIVACY.md)).
- **Sources**: each page view sends its referring domain (never the full address), its campaign parameters and the
  names of any ad-click parameters (never their values).

### Words and names

- **Plainer words** on every local page and in the reasons for each classification.
- **New names**, the same on the local pages, in the documents and in what the command line prints: "Register and
  continue" (was "Register & Continue"), the server middleware (was the server half), limited evidence (was thin
  evidence), "Install with your AI agent" and "Install manually" (were "Copy this to your AI agent" and "Set up
  manually"), and a session's classification (was its verdict).
- The documents and the local pages' examples name only agents AgentCake can name.

### Detection

- **Extra automation detection**: with this setting on, the rule that notices an automation framework calling your
  site's own document lookups now runs. It never ran before. A visit is judged with the setting as it was when the
  visit was recorded.
- **Impersonated bots**: when a check proves a bot's name false (Googlebot's User-Agent from outside Google's published
  ranges, or a signature that fails verification), the Name layer now reads Agent instead of Bot, as the session's
  classification already did.
- **Agent indicators**: a session whose only mark on the page is an agent's indicator no longer also says that only
  its behavior points to an agent.
- The reason given for a session with too little data no longer says that the minimum number of actions can be
  changed.
- A reason no longer says that a visit has no name when another check names it, such as a verified signature.

### Fixes

- **A new installation's first page**: on its first open, the local page could show "Unable to load AgentCake" until
  it was reloaded. Its first requests each set up the new database at the same time, and one of them found it locked.
  A new database is now set up once per process, and a process waits while another one sets it up.
- **Timeline**: two hand-off labels that are close together take two rows, so they no longer overlap.

### Disk

- **One cleanup rule**: once AgentCake's data reaches 90% of the disk budget, it deletes session replays, oldest first,
  from every kind of session, until the data is under 90% again. Visits and classifications stay. Before, it deleted
  the replays of the oldest human-only sessions once the budget was full.
- When the disk itself runs low (less free space than `disk_min_free_mb`), new replays stop and none is deleted, until
  there is room again.

### Install

- [`INSTALL.md`](INSTALL.md) asks the installing agent to answer in the user's language at its start, not only in its
  last steps.
- `agentcake sentence` prints the English sentence that the local page shows.

### Evaluation and licences

- `agentcake eval` has more labelled agent sessions, 1,118 in all (405 for 0.4.1): more recordings of Claude in Chrome
  and of Codex, more coding agents driving browser tools, libraries that run their own agents, and eight more
  libraries made to look human. The results are in [`eval/README.md`](eval/README.md).
- [`THIRD_PARTY.md`](THIRD_PARTY.md) lists what the web analytics follow: posthog-js's session, visitor ID, source and
  device rules, PostHog's channel rules and web analytics definitions, and the Unicode CLDR region names, whose
  licence ships as `agentcake/data/cldr.LICENSE.txt`.

### Other changes

- [`README.md`](README.md) is rewritten: the problem, the solution, how to install, how AgentCake decides and the size
  of its test data, your data, and connecting a website.
- The bundled lists of names, published IP ranges and signature keys are the ones built for 0.4.1 on 2026-11-14.
  `agentcake lists update` fetches newer ones when you ask.
- A review before this release fixed 15 problems, each with a test. Among them: the links and hover values of the
  dashboard's tables and Trends, active time when uploads arrive out of order, an address that can't be read, the IDs
  of sessions after older ones are deleted, and the page script's start when a session times out as a page opens. The
  review also removed duplicated and unused code, and the evaluation's results are unchanged.

## 0.4.1

Hand-offs found closer to where they happen, a new behavior check, two new environment checks, and the licence texts in
every release file.

### Behavior

- **Fast arrivals.** A pointer that reaches what it clicks at full speed, instead of slowing down into it as a hand
  does, now counts toward Agent. Tools that make the pointer move like a hand often trace their path at an even or
  rising pace; this check reads the whole session's mouse movements before its clicks.
- **Hand-offs at the new actor's first action.** A hand-off is placed at the first action of whoever takes over.
  Steps the model can't tell between the two actors go to the side their own scores make likeliest. The timeline, the
  session's summary and its reasons name the same moment.
- **One meaning of an action.** The Every action list, the hand-offs and the spliced sessions of `agentcake eval` count
  the same actions: the visitor's own click, key or typed input, wheel, and a scroll their input caused. Moving the
  pointer is not an action.
- **Claude in Chrome's indicator tail.** Its working indicator stays on for a few seconds after the agent's last
  action. When the indicator goes off and the visitor acts before another one comes on, its last 4.9 seconds are
  judged on their own evidence instead of given to the agent, so a human who takes over at once is counted as the
  human.
- **A click repeated in place** (inside the square a browser counts as a double-click, the pointer never leaving it)
  shows no approach of its own, so paging through pictures or pressing an arrow again no longer looks like a click
  with no movement before it.
- **Calibration refit** with more Claude in Chrome sessions. The refit changes no verdict, and a session's percent
  moves by 2 points at most.

### Environment

- **Requests that name different operating systems.** A soft rule: in one visit, the page script's requests name
  different operating systems in their User-Agent header. A browser sends the same one with every request; automation
  that changes it can miss some.
- **Apple's system font names on another system.** The page script asks the browser one question: whether it
  recognizes a system font name that only Apple's systems map while it says it runs on another system. Only the
  answer (yes, no or can't tell) leaves the page, never font names or sizes. A soft rule, because a system can alias
  those names, as fontconfig can on Linux. [`PRIVACY.md`](PRIVACY.md) lists it.

### Install and connecting a website

- A coding agent that installs AgentCake or connects a website stops only the programs it started, by the process ID it
  noted, never by port or name, and answers in the user's language ([`INSTALL.md`](INSTALL.md),
  [`AGENTS.md`](AGENTS.md) and `agentcake setup --print --site`).

### Licences

- `agentcake.pyz` carries `LICENSE` and `THIRD_PARTY.md` at its top, as the wheel and the release folder do.
- The bundled lists ship with the licence texts of their sources (PostHog's bot definitions, ai.robots.txt and
  botscent), refreshed with the lists.

### Other changes

- The dashboard's coverage note says a bot is Verified when a signature or the operator's published address range
  confirms it.
- `agentcake eval` writes its report and help in English and checks the thresholds in `eval/thresholds.json`. A5 now
  judges the median hand-off error over the sessions judged Human + agent; a hand-off it did not find counts as over
  the limit.
- [`README.md`](README.md) starts with the problem, then the solution, then the technical details, and calls what
  AgentCake does AI agent traffic analytics.
- The repository is now `tartini-ai/agent-traffic-analytics`. GitHub redirects the old name,
  `tartini-ai/agent-behavior-analysis`.

## 0.4.0

The first release of AgentCake: self-hosted session replay that tells humans from AI agents.

### What it does

- **Every visit judged.** Each session is Human, Agent or Bot. An Agent session is agent only, or human + agent when a
  human and an agent took turns. A session AgentCake can't tell counts as Human and is marked thin evidence.
- **Agents by name.** Claude in Chrome, ChatGPT, Playwright, Selenium and the others, each marked Verified or
  Likely, and Unnamed when AgentCake can't tell which agent it was.
- **Replay and reasons.** Each session plays back with every input masked. A timeline shows who acted when and marks
  each hand-off, and four layers say why: the agent's name, its verification, the browser's environment and the
  behavior.
- **On your computer or a server.** One Python process and one SQLite database, standard library only. On a server,
  only the page script and the collect endpoint are public, and signatures and published IP ranges confirm who an
  agent is.
- **Connected by your coding agent.** One line in your pages loads cake.js. `agentcake setup --print --site` prints the
  steps and the middleware for Next.js, Express, Flask, FastAPI, Django, PHP and WordPress, and `agentcake logs import`
  reads nginx, Apache and Caddy access logs.
- **Private by default.** No telemetry. What visitors type, which keys they press, passwords, card numbers, cookies and
  IP addresses are never recorded. `window.cake.start()` and `window.cake.stop()` follow your site's consent, and
  `agentcake delete --session <id>` removes a visit everywhere.

### Install

Paste the install sentence of [`README.md`](README.md) into a coding agent, or follow [`INSTALL.md`](INSTALL.md) by
hand. Check the download with `shasum -a 256 -c SHA256SUMS`.

### Known limits

An agent that moves and types like a human, with no name and no trace, can pass as a human, and hand-offs are often
found late. [`README.md`](README.md) ("What it can't tell yet") gives this release's numbers, and
[`eval/README.md`](eval/README.md) says how they are measured.
