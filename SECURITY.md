# Security policy

## Supported versions

Security fixes go into the latest release only. Before you report, check that the problem is still there in the latest
release, and say which version you run (`agentcake --version`).

## Reporting a vulnerability

Please don't open a public issue. Write to [admin@tartini.ai](mailto:admin@tartini.ai) with:

- **The version** and how AgentCake runs: on your computer, or on a server with Docker or systemd.
- **What an attacker can do**, and the steps or a proof of concept that shows it.
- **No real visitors' data.** Leave out replays, IP addresses, e-mail addresses and site keys; if your report needs
  them, say so first and we'll agree how to send them.

You can also report a vulnerability privately on GitHub. On the repository's **Security** tab, select **Report a
vulnerability**.

We reply to every report, and fix what we confirm in a new release whose notes credit you, unless you'd rather not be
named.

## What is in scope

- **The public half on a server:** everything the public listener answers under your site's path
  ([`SERVER.md`](SERVER.md), "What the public listener answers").
- **The local page:** the dashboard, sessions, replay, settings and their JSON API, which listen on 127.0.0.1 only.
- **The dashboard at a web address:** its login, its password and the dashboard listener that Caddy reaches on
  127.0.0.1 or [::1], when you turn it on ([`SERVER.md`](SERVER.md#at-a-web-address)).
- **What it promises not to keep:** anything [`PRIVACY.md`](PRIVACY.md) says is never recorded (the text typed into
  fields, passwords, card numbers, the content of private elements, cookies, IP addresses) that ends up in the data
  folder anyway.
- **The site middleware and the install:** the middleware `agentcake setup --print --site` prints, the release files and
  their checksums, and the steps of [`INSTALL.md`](INSTALL.md).

## What is not a vulnerability

- **An agent judged human.** An agent that moves and types like a human, with no name and no trace, can pass as a human
  ([`docs/FAQ.md`](docs/FAQ.md), "How accurate is it?"). Report it as a wrong classification in an issue instead.
- **Anyone who can log in to the server can open the local page.** It has no login on purpose: it listens on 127.0.0.1
  only, and you reach it through an SSH tunnel ([`SERVER.md`](SERVER.md#on-the-server-only-default)). This stays true
  with the dashboard at a web address.
- **Closing the login by guessing.** At the dashboard's web address, 100 failed login attempts in a row close logging
  in, on purpose. Anyone on the internet can cause this: the dashboard's certificate makes its name public. The
  tunnel still opens the dashboard. Setting the password again opens logging in again.
- **Made-up visits sent to the collect endpoint.** Like any analytics script's endpoint, it takes what browsers send
  it, within the limits [`SERVER.md`](SERVER.md) lists.
