# AGENTS.md (AgentCake)

If a user asks you to install, set up or check AgentCake, follow [`INSTALL.md`](INSTALL.md) step by step: one command
per step, and the `agentcake` command always by its full path. The command that sends the middleware secret to the
platform is the only exception to one command per step. In this folder (AgentCake's source, or its release folder
`agentcake-<version>/`) that is `<this folder>/bin/agentcake`. On Windows, where that sh script doesn't run, it is
`& '<python.exe>' -I '<this folder>\agentcake\__main__.py'`, with the full path of a `python.exe` 3.11 or newer.
Installation starts only after your plan is approved.
On an install and on an upgrade alike, your plan shows the shop's pages for the user to confirm, and your last message
names the ones that you set, or why you set none.
INSTALL.md also covers connecting the user's website. After the user approves your plan and its costs, you can create
the server and add the DNS record. You can also set variables, deploy the website and paste the script tag in a site
builder. The user signs in, enters passwords, tokens and codes, pays, upgrades plans and accepts terms. With the
dashboard at a web address, never open it or create its account: whoever opens it first creates the account, so once
it is open, tell the user to open it at once and create the account there. End with
`agentcake doctor` and report its result, the local page to open (`http://127.0.0.1:7878/`) and that, after they
register, it shows how to connect their website. The first time the user opens the local page it asks them to register:
that is theirs to do. Give them the address; never fill in their e-mail address or press "Register and continue" for
them. Answer in the user's language. If you start a program yourself (a site's dev server for doctor), note its process
ID and stop only that process, never by port or name.

Any change to AgentCake's interface (local pages, dashboard, sessions, replay, settings, or any new page): read `DESIGN.md`
first and follow it. The UI is shadcn/ui components + the Frosting theme in `web/` (tokens only in `web/src/styles/tokens.css`).
Never style a page by hand: use the components; a new look is a new variant in `web/src/components/ui/` (or a component in
`web/src/components/cake/`) added to DESIGN.md §6 and to the component overview (`#/components`). Before you finish, pass all three:
`cd web && npm run check:ui` (rules + DESIGN.md token table), the component overview, and `npm run build && npm run visual`
(pixel diff against `web/visual/baseline/`; if the change is intended, run `npm run visual:update` and commit the new baseline).
