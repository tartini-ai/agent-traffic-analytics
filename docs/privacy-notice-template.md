# Privacy notice template: the part about AgentCake

**This is not legal advice.** It is a starting point for the paragraph of your website's privacy notice that covers
AgentCake, written from what AgentCake records ([`PRIVACY.md`](../PRIVACY.md)). What you must tell your visitors,
whether you need their consent before recording, and how long you may keep what you record depend on the laws where
you and your visitors are. Have it checked by someone who can advise you on them.

How to use it: copy the text between the lines into your privacy notice, replace each `[bracketed]` part, and delete the
sentences that do not apply to your site (for example the server middleware sentence when your server does not run
AgentCake's middleware). Keep it in step with how you set AgentCake up: if you ask visitors before recording, say so; if
you chose a retention period, give it. AgentCake reads visitors' IP addresses from page uploads only when it runs on a
server whose load balancer passes them on, with `trust_lb` on. It then checks them against published ranges, hashes them
and looks up the country, region, and city. If you import your web server's logs (`agentcake logs import`), it also
looks up and hashes the addresses in them.

---

### Telling AI agents from human visitors (AgentCake)

[Site name] uses AgentCake, a program [we run / [operator] runs for us] on [our own server / a server we control].
AgentCake looks for signs that a human, an AI agent or both used this website during a visit, and names the agent when
it can. An AI agent is software that uses websites on someone's behalf. We use this to [understand how AI agents use our
site / protect our forms and checkout from automated use / describe the purpose]. AgentCake does not try to identify who
you are.

**What is recorded during a visit** [after you agree to it in our cookie and consent settings]:

- a replay of the pages you see and how they change while you use them. The text in form fields is hidden: only its
  length is kept. The replay shows which options and boxes you ticked. Password fields, payment card fields and other
  fields we mark as private are not recorded at all;
- how the mouse, finger or keyboard was used: positions and times of movements, clicks and scrolling, and for each
  key press only its time and its kind (letter, digit, space, …), never which key;
- what your browser shows about itself: its name and version, screen and window size, time zone, language, graphics
  renderer, and signs of automation software;
- the page addresses you visited during the visit and when;
- where you came from: the domain of the website that linked to ours (not the address of its page), the campaign
  parameters in the address you arrived on (such as `utm_source`), and whether it carried an ad-click identifier
  (such as `gclid`), noted by name;
- [only if your server runs AgentCake's middleware:] what our web server saw about each page request: the address
  path, the browser's name and language headers, the names of the request headers, and a code derived from your
  network (not your IP address) that cannot be turned back into your address;
- [only if your web server sends its access log to AgentCake:] what our web server logged about each page request of
  your visit: the address path, the response status, and the browser's name and language headers;
- [only if your site calls `window.cake.identify()`:] while you are signed in, a code your browser makes from our
  identifier for your account, so that your visits on different browsers and devices count as one visitor. Your
  browser sends only the code, never the identifier. The code can't be turned back into the identifier, but we can make
  the same code from it, so it can link these visits to your account.

Our server also records the country, region, and city of your IP address. This location comes from a local copy of
DB-IP's IP to City Lite database.

**What is not recorded**: the text you type into forms, which keys you press, passwords, card numbers, the content of
private fields, cookies, and your IP address. Our server checks your IP address against published network ranges, such
as those of AI services. The server also looks up the country, region, and city of the address, and then discards the
address. Only these results are kept, together with salted hashes of the address and its network. The hashes use a
random key that is replaced every [30] days. The hashes show whether two requests came from the same address or network.
A hash can't be reversed to reveal your IP address. AgentCake sets no cookies. It keeps random identifiers in your
browser's storage. Two are for the tab and for its part of your visit, and are cleared when you close the tab. One is
for the visit, which your tabs of our site share when your browser allows it. Another is a visitor identifier for this
browser, which AgentCake uses to count how many visitors the site has. With them, it keeps when the visit began and was
last active. Your browser may also keep part of the visit record in the tab until it has been sent. When no tab of our
site has had activity for 30 minutes, or the visit began more than 24 hours ago, your next activity starts a new visit
with a new identifier. If more than a year passes without a page view on our site in this browser, the next page view
gets a new visitor identifier.[ If you sign in, AgentCake also keeps, with the visitor identifier, a code made from our
identifier for your account. When you sign out, AgentCake deletes the code it keeps with your visitor identifier and
gives you new visit and visitor identifiers. Visits recorded while you were signed in keep that code.]

**Where it is kept, and who receives it**: on [our server in [country or region] / describe where]. AgentCake does
not send what it records about your visit to anyone else, including the makers of AgentCake: no website traffic,
session replay or usage telemetry leaves our server. [List anyone else who can access the server, such as your
hosting provider.]

**How long it is kept**: [until we delete it / for [30 / 90] days], and replays of visits may be
removed earlier when the storage set aside for them is full.

**Your choices**: [You can refuse or withdraw your consent at any time in our cookie and consent settings; from then
on nothing more is recorded during your visit, and the identifiers in your browser are deleted.] You can ask us to
delete the record of a visit: write to [contact address], saying [when you visited and which pages / the visit
identifier our consent settings show you]. We delete it from our database, the replay files, our backups made by
AgentCake and AgentCake's log files[, and from our other backups within [period]].

[Legal basis, if your law asks for one: [consent / legitimate interest in …]. Your rights under [law]: [access,
erasure, objection, complaint to [supervisory authority]].]

---

## Notes for the site owner

- **Consent**: AgentCake records nothing until the page script runs. To record only after consent, add the script
  after the visitor agreed, or add it with `data-consent="required"` and call `window.cake.start()` then; call
  `window.cake.stop()` when they refuse or withdraw (`PRIVACY.md`, "Consent").
- **Deletion requests**: open the session in Session replay, choose **Delete session** and confirm. That deletes the
  session, every tab of it, from AgentCake's database, replay files, backups and log. If AgentCake says that some data
  may be left, choose **Delete session** again before you leave the page. Any other copies you keep, such as your own
  backups and snapshots, are yours to handle.
  - **To find the session**: in Session replay, choose **All** with no other filter, and a date range that includes the
    start of the visit. The list shows when each session started, in the time zone set in Settings. Convert the
    visitor's time to that time zone, then look at the sessions that started around or before it. To list only the
    sessions that viewed one of their pages, choose the same date range on the dashboard. In the Paths table, choose
    All, then select that page's path. If it isn't listed and the table has **Show all**, choose that first. Open the
    likely sessions and check **Pages visited** to find the visitor's. If several still match, ask the visitor for
    another detail.
  - **With an identifier from the visitor**: your consent settings can show a visitor one of two identifiers.
    `localStorage.cake_bsid` names the whole session, and `sessionStorage.cake_sid` names one tab's part of it. Your
    site has to read the identifier before calling `window.cake.stop()`, which clears it. With the current page
    script, a later visit gets new identifiers, so the visitor needs the one shown during the visit they want deleted.
    To preview the deletion, run `agentcake delete --visitor <identifier> --dry-run`, with the visitor's identifier in
    place of `<identifier>`. To delete, run the same command without `--dry-run`. It deletes the whole session. With a
    tab's identifier, the command can also delete other sessions that an older page script recorded under that
    identifier (`PRIVACY.md`, "Deleting"). If the command reports a cleanup problem, follow its message and run it
    again.
- **Signed-in visitors**: the bracketed sentences about the account identifier apply only if your site calls
  `window.cake.identify(<your id for the visitor>)` after sign-in and `window.cake.reset()` at sign-out. The code is the
  SHA-256 hash of your site key and that id, made in the visitor's browser. Your site key is public (it is in your
  pages), so the code is a pseudonym, not anonymous data: anyone who knows or can guess an id can make the same code.
  Pass an internal id that is hard to guess, not an e-mail address or a number that counts up (`PRIVACY.md`, "Counting
  a signed-in visitor once").
- **Server middleware**: the network code is an HMAC keyed with a secret your server and AgentCake share. Whoever
  holds the secret could work out the /24 (or /48) network of a visit, not the full address (`PRIVACY.md`, "The server
  middleware").
- **Not legal advice**: this template describes what the software does; it does not say what your law requires.
