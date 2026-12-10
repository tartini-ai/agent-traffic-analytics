# How AgentCake compares with web analytics and bot protection

AgentCake records each visit that runs its page script and classifies it as Human, Agent or Script bot, with the
reasons for each classification. An Agent session where a person also acted is Human + agent. Web analytics tools count
visitors. PostHog, Google Analytics 4, Adobe Analytics and Vercel each describe ways to keep bot traffic out of their
reports. Bot protection decides whether a request reaches your site. The open-source library botscent tells your site
whether an AI agent is browsing it.

This page compares what each tool's own documentation says. Each answer about another tool links to the pages it comes
from, with the day we read them. When those pages don't describe something, the answer says so. That covers only the
linked pages, and it doesn't prove the tool can't do it. Prices and other figures are each company's own, as published
on the day we read them. AgentCake's answers link to its own documentation.

The tools on this page:

- **Web analytics:** [PostHog](https://posthog.com), [Google Analytics 4](https://marketingplatform.google.com/about/analytics/),
  [Adobe Analytics](https://experienceleague.adobe.com/en/docs/analytics) and [Vercel](https://vercel.com/docs/analytics).
  Vercel's rows also cover its bot protection: BotID and its bot rules.
- **Bot protection:** [Cloudflare](https://developers.cloudflare.com/bots/), [HUMAN](https://docs.humansecurity.com/),
  [DataDome](https://docs.datadome.co/), [Akamai](https://techdocs.akamai.com/cloud-security/docs/about-bots) and
  [AWS WAF](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html).
- **Open-source library:** [botscent](https://github.com/nalinbhardwaj/botscent).

## Can you run it yourself, and is it open source?

| Tool | Answer | Source |
|---|---|---|
| AgentCake | Yes. It's one program you run on your computer or server. Its code is open source, under the MIT License. | [README](../README.md#the-solution), [License](../LICENSE) |
| PostHog | Yes. PostHog offers a free Docker Compose deployment under the MIT License. PostHog doesn't provide support for self-hosted deployments. | [Self-host PostHog](https://posthog.com/docs/self-host), Dec 5, 2026 |
| Google Analytics 4 | The linked page describes no version you run yourself and no open-source code. | [Google Analytics](https://marketingplatform.google.com/about/analytics/), Dec 5, 2026 |
| Adobe Analytics | The linked page describes no version you run yourself and no open-source code. | [Adobe Analytics product description](https://helpx.adobe.com/legal/product-descriptions/adobe-analytics.html), Dec 5, 2026 |
| Vercel | The linked page describes no version you run yourself and no open-source code. | [Vercel Web Analytics](https://vercel.com/docs/analytics), Dec 5, 2026 |
| Cloudflare | The linked page describes no version you run yourself and no open-source code. | [Cloudflare bot plans](https://developers.cloudflare.com/bots/plans/), Dec 5, 2026 |
| HUMAN | The linked page describes no version you run yourself and no open-source code. | [AI Agents Monitoring dashboard](https://docs.humansecurity.com/applications/about-the-ai-agents-monitoring-dashboard), Dec 5, 2026 |
| DataDome | The linked page describes no version you run yourself and no open-source code. | [AI Agent Identification](https://docs.datadome.co/docs/ai-agent-identification), Dec 5, 2026 |
| Akamai | The linked pages describe no Bot Manager you run yourself and no open-source code. App & API Protector Hybrid runs its engine in your own cloud or on your premises, and its dashboard stays in Akamai Control Center. Its pages don't list bot detection among Hybrid's protections. | [About bots](https://techdocs.akamai.com/cloud-security/docs/about-bots), [App & API Protector Hybrid](https://techdocs.akamai.com/cloud-security/docs/deploy-a-hybrid-solution-for-consistent-web-applications-security-in-all-environments), [Set protections](https://techdocs.akamai.com/cloud-security/docs/set-protections), Dec 5, 2026 |
| AWS WAF | The linked page describes no version you run yourself and no open-source code. | [AWS WAF Bot Control](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html), Dec 5, 2026 |
| botscent | Yes. It's a library you add to your site. Its code is open source, under the MIT License. | [botscent README](https://github.com/nalinbhardwaj/botscent#license), Dec 5, 2026 |

## Does it find agents in a real browser?

Some agents, such as Claude in Chrome, work inside a person's own browser. The browser then reports its usual
User-Agent, the name a browser or program reports for itself. Others, such as Meta's Muse and xAI's Grok Bot, run a
browser in the cloud. See [the agents AgentCake recognizes](agents.md).

| Tool | Answer | Source |
|---|---|---|
| AgentCake | Yes. It finds agents that run as browser extensions, in cloud browsers or in automated browsers, from the traces they leave in the page and the browser and from how the visitor moves, types and scrolls. It names an agent when the evidence shows which one. | [AI agents and bots AgentCake recognizes](agents.md#how-agentcake-recognizes-a-name), [How it decides](../README.md#how-it-decides) |
| PostHog | It classifies traffic by User-Agent and by IP address ranges that some companies publish. The linked page says an agent with an ordinary browser's User-Agent, from an address outside those ranges, can still go undetected. | [Bot and traffic detection](https://posthog.com/docs/web-analytics/bot-detection), Dec 5, 2026 |
| Google Analytics 4 | It excludes known bots, found by Google's research and the list of spiders and bots from the Interactive Advertising Bureau (IAB). You can't see how much traffic it excluded. The linked page doesn't describe agents inside a person's browser. | [Known bot-traffic exclusion](https://support.google.com/analytics/answer/9888366), Dec 5, 2026 |
| Adobe Analytics | If you turn on its IAB bot filtering or add your own rules by User-Agent or IP address, it stops collecting the matching traffic. The linked page doesn't describe agents inside a person's browser. | [Bot rules](https://experienceleague.adobe.com/en/docs/analytics/admin/admin-tools/manage-report-suites/edit-report-suite/report-suite-general/bot-removal/bot-rules), Dec 5, 2026 |
| Vercel | Web Analytics leaves out automated traffic, which it finds by User-Agent. BotID sends the browser an invisible challenge on the high-value routes you protect. Its bot protection rules recognize verified bots, including agents that sign their requests, such as ChatGPT's. The linked pages don't describe agents inside a person's browser. | [Web Analytics](https://vercel.com/docs/analytics#bots), [BotID](https://vercel.com/docs/botid), [Verified bots](https://vercel.com/docs/bot-management#verified-bots), [Web Bot Auth](https://vercel.com/changelog/vercels-bot-verification-now-supports-web-bot-auth), Dec 5, 2026 |
| Cloudflare | Its JavaScript detections find headless browsers. Agents that sign their requests and register their key directory can be verified. The linked pages don't describe agents inside a person's browser. | [Detection engines](https://developers.cloudflare.com/bots/concepts/bot-detection-engines/), [Web Bot Auth](https://developers.cloudflare.com/bots/reference/bot-verification/web-bot-auth/), Dec 5, 2026 |
| HUMAN | HUMAN's AgenticTrust detects AI agents and MCP (Model Context Protocol) agents and names each one's provider. AI agents need its page script, the Sensor, at version 10.7.1 or later. MCP agents need certain Enforcers. The linked page doesn't say whether this includes agents inside a person's browser. | [AI Agents Monitoring dashboard](https://docs.humansecurity.com/applications/about-the-ai-agents-monitoring-dashboard), Dec 5, 2026 |
| DataDome | It identifies the agents in its catalog. Its methods include client-side fingerprinting, which it rates medium strength. The linked page doesn't say whether this includes agents inside a person's browser. | [AI Agent Identification](https://docs.datadome.co/docs/ai-agent-identification), Dec 5, 2026 |
| Akamai | Akamai's documentation index lists no page about AI agents. Bot Manager detects many bots that don't identify themselves, from traits of the request and from an interaction that checks for a browser typically used only by a person. | [Documentation index](https://techdocs.akamai.com/llms.txt), [Detection methods](https://techdocs.akamai.com/cloud-security/docs/detection-methods), Dec 5, 2026 |
| AWS WAF | Bot Control's targeted level checks the browser, its fingerprint and its behavior to find bots that don't identify themselves. The linked page doesn't describe agents inside a person's browser. | [AWS WAF Bot Control](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html), Dec 5, 2026 |
| botscent | Yes. Its browser component looks for the automation flag, agent cloud browsers, extension markers, and typing or clicks on a page that isn't on screen. It names an agent when the evidence names one. | [botscent README](https://github.com/nalinbhardwaj/botscent#how-it-works), Dec 5, 2026 |

## Does it show where a human and an agent took turns?

| Tool | Answer | Source |
|---|---|---|
| AgentCake | Yes. A session where it finds both a person and an agent, in one tab or across tabs, is Human + agent. Its timeline marks each hand-off it detects. In Muse's and Grok Bot's cloud browsers, it can't yet reliably tell a person's actions from the agent's. | [Sessions](FAQ.md#what-is-a-session), [How it decides](../README.md#how-it-decides) |
| PostHog | The linked page doesn't describe this. | [Bot and traffic detection](https://posthog.com/docs/web-analytics/bot-detection), Dec 5, 2026 |
| Google Analytics 4 | The linked page doesn't describe this. | [Known bot-traffic exclusion](https://support.google.com/analytics/answer/9888366), Dec 5, 2026 |
| Adobe Analytics | The linked page doesn't describe this. | [Bot removal](https://experienceleague.adobe.com/en/docs/analytics/admin/admin-tools/manage-report-suites/edit-report-suite/report-suite-general/bot-removal/bot-removal), Dec 5, 2026 |
| Vercel | The linked page doesn't describe this. | [BotID](https://vercel.com/docs/botid), Dec 5, 2026 |
| Cloudflare | The linked page doesn't describe this. | [Detection engines](https://developers.cloudflare.com/bots/concepts/bot-detection-engines/), Dec 5, 2026 |
| HUMAN | The linked page doesn't describe this. | [AI Agents Monitoring dashboard](https://docs.humansecurity.com/applications/about-the-ai-agents-monitoring-dashboard), Dec 5, 2026 |
| DataDome | The linked page doesn't describe this. | [AI Agent Identification](https://docs.datadome.co/docs/ai-agent-identification), Dec 5, 2026 |
| Akamai | Akamai's documentation index lists no page about AI agents. | [Documentation index](https://techdocs.akamai.com/llms.txt), Dec 5, 2026 |
| AWS WAF | The linked page doesn't describe this. | [AWS WAF Bot Control](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html), Dec 5, 2026 |
| botscent | No. Once its browser component finds an agent, the page's verdict stays agent. | [botscent README](https://github.com/nalinbhardwaj/botscent#how-it-works), Dec 5, 2026 |

## Can you replay a visit?

| Tool | Answer | Source |
|---|---|---|
| AgentCake | Yes, for each visit it recorded and still keeps. The replay shows the reasons for the visit's classification next to it. | [README](../README.md#the-solution) |
| PostHog | Yes. Session Replay plays back what users do, with console logs and network requests. | [Session Replay](https://posthog.com/docs/session-replay), Dec 5, 2026 |
| Google Analytics 4 | The linked page lists no session replay. | [Google Analytics](https://marketingplatform.google.com/about/analytics/), Dec 5, 2026 |
| Adobe Analytics | The linked page lists no session replay. | [Adobe Analytics product description](https://helpx.adobe.com/legal/product-descriptions/adobe-analytics.html), Dec 5, 2026 |
| Vercel | The linked page lists no session replay. | [Vercel Web Analytics](https://vercel.com/docs/analytics), Dec 5, 2026 |
| Cloudflare | The linked page lists no session replay. | [Cloudflare bot plans](https://developers.cloudflare.com/bots/plans/), Dec 5, 2026 |
| HUMAN | The linked page doesn't describe session replay. | [AI Agents Monitoring dashboard](https://docs.humansecurity.com/applications/about-the-ai-agents-monitoring-dashboard), Dec 5, 2026 |
| DataDome | The linked page doesn't describe session replay. | [AI Agent Identification](https://docs.datadome.co/docs/ai-agent-identification), Dec 5, 2026 |
| Akamai | Akamai's documentation index lists no page about session replay. | [Documentation index](https://techdocs.akamai.com/llms.txt), Dec 5, 2026 |
| AWS WAF | The linked page doesn't describe session replay. | [AWS WAF Bot Control](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html), Dec 5, 2026 |
| botscent | Its README describes no session replay. It says botscent sends nothing: no network requests, cookies or storage. | [botscent README](https://github.com/nalinbhardwaj/botscent#botscent), Dec 5, 2026 |

## Does it verify Web Bot Auth signatures?

Web Bot Auth lets an agent sign each request. Its company publishes the key that checks the signature, so a matching
signature shows who sent the request.

| Tool | Answer | Source |
|---|---|---|
| AgentCake | Yes. A signature that matches its signer's published key gives a Verified name. A request that names a signer without a signature AgentCake can check gives a Likely name. | [How AgentCake recognizes a name](agents.md#how-agentcake-recognizes-a-name), [Request signers](agents.md#request-signers) |
| PostHog | The linked page doesn't describe this. It classifies traffic by User-Agent and IP address. | [Bot and traffic detection](https://posthog.com/docs/web-analytics/bot-detection), Dec 5, 2026 |
| Google Analytics 4 | The linked page doesn't describe this. | [Known bot-traffic exclusion](https://support.google.com/analytics/answer/9888366), Dec 5, 2026 |
| Adobe Analytics | The linked page doesn't describe this. Its bot rules match the IAB's list, User-Agents and IP addresses. | [Bot rules](https://experienceleague.adobe.com/en/docs/analytics/admin/admin-tools/manage-report-suites/edit-report-suite/report-suite-general/bot-removal/bot-rules), Dec 5, 2026 |
| Vercel | Yes. Its bot verification has supported Web Bot Auth since August 2025. | [Vercel changelog](https://vercel.com/changelog/vercels-bot-verification-now-supports-web-bot-auth), Dec 5, 2026 |
| Cloudflare | Yes, for verified bots and agents that register their key directory. | [Web Bot Auth](https://developers.cloudflare.com/bots/reference/bot-verification/web-bot-auth/), Dec 5, 2026 |
| HUMAN | The linked page says HUMAN gives an agent its highest Trust Level when it can verify the agent by a cryptographic key on each request, such as ChatGPT's, and points to Web Bot Auth for more. | [Agent Trust Levels](https://docs.humansecurity.com/applications/about-agent-trust-levels), Dec 5, 2026 |
| DataDome | Yes. It verifies the Web Bot Auth signatures of bots and agents whose companies ask for it through its form. | [Bot Authentication](https://docs.datadome.co/docs/bot-authentication), Dec 5, 2026 |
| Akamai | Akamai's documentation index lists no page about Web Bot Auth or HTTP message signatures. | [Documentation index](https://techdocs.akamai.com/llms.txt), Dec 5, 2026 |
| AWS WAF | Yes, if you select version 4.0 or later of Bot Control's rule set yourself. It works in the commercial AWS Regions. | [AWS WAF Bot Control](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html), Dec 5, 2026 |
| botscent | Yes. Its server component checks signatures against keys it bundles. | [botscent README](https://github.com/nalinbhardwaj/botscent#how-it-works), Dec 5, 2026 |

## Does it judge how a visitor moves, types and scrolls?

| Tool | Answer | Source |
|---|---|---|
| AgentCake | Yes. When the visitor uses a mouse and keyboard, it judges pointer movements, keyboard timing and scrolling. | [How it decides](../README.md#how-it-decides) |
| PostHog | The linked page doesn't describe this. | [Bot and traffic detection](https://posthog.com/docs/web-analytics/bot-detection), Dec 5, 2026 |
| Google Analytics 4 | The linked page doesn't describe this. | [Known bot-traffic exclusion](https://support.google.com/analytics/answer/9888366), Dec 5, 2026 |
| Adobe Analytics | The linked page doesn't describe this. | [Bot rules](https://experienceleague.adobe.com/en/docs/analytics/admin/admin-tools/manage-report-suites/edit-report-suite/report-suite-general/bot-removal/bot-rules), Dec 5, 2026 |
| Vercel | Vercel says BotID's optional Deep Analysis, powered by Kasada, uses machine learning on thousands of client-side signals. The linked page doesn't say whether these include movement or typing. | [BotID](https://vercel.com/docs/botid#deep-analysis), Dec 5, 2026 |
| Cloudflare | On Business and Enterprise, its Adaptive Intelligence engine scores traffic with machine-learning models, and Enterprise adds anomaly detection. The linked page doesn't say whether any engine looks at movement or typing. | [Detection engines](https://developers.cloudflare.com/bots/concepts/bot-detection-engines/), Dec 5, 2026 |
| HUMAN | Behavioral consistency is one input to an agent's Trust Level. The linked page doesn't say whether this includes movement or typing. | [Agent Trust Levels](https://docs.humansecurity.com/applications/about-agent-trust-levels), Dec 5, 2026 |
| DataDome | Its intent-based protection looks for malicious behavior, even from agents with a verified identity. The linked page doesn't say whether this includes movement or typing. | [Intent-based Protection](https://docs.datadome.co/docs/intent-based-protection), Dec 5, 2026 |
| Akamai | Yes, with Bot Manager Premier. Its behavioral detection evaluates movement patterns and other interaction details on pages such as login and checkout. | [Detection methods](https://techdocs.akamai.com/cloud-security/docs/detection-methods), Dec 5, 2026 |
| AWS WAF | At Bot Control's targeted level, it uses behavior heuristics and optional machine learning. The linked page doesn't say whether these include movement or typing. | [AWS WAF Bot Control](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html), Dec 5, 2026 |
| botscent | Its README describes no behavior model. Its browser component notes typing or clicks on a page that isn't on screen. | [botscent README](https://github.com/nalinbhardwaj/botscent#how-it-works), Dec 5, 2026 |

## Can it stop a visitor from reaching your site?

Analytics tools can leave a bot out of your reports, but the bot still reaches your site. This question is about
denying or challenging the visit itself.

| Tool | Answer | Source |
|---|---|---|
| AgentCake | No. It records and explains, and it never blocks or challenges a visitor. | [FAQ](FAQ.md#does-it-block-ai-agents) |
| PostHog | The linked page describes keeping bots out of your data: its page script stops the bots it detects from sending events. It doesn't describe stopping a visit. | [Bot and traffic detection](https://posthog.com/docs/web-analytics/bot-detection), Dec 5, 2026 |
| Google Analytics 4 | The linked page describes leaving known bots out of your data. It doesn't describe stopping a visit. | [Known bot-traffic exclusion](https://support.google.com/analytics/answer/9888366), Dec 5, 2026 |
| Adobe Analytics | If you set up bot rules, it stops collecting the matching traffic. The linked page doesn't describe stopping a visit. | [Bot rules](https://experienceleague.adobe.com/en/docs/analytics/admin/admin-tools/manage-report-suites/edit-report-suite/report-suite-general/bot-removal/bot-rules), Dec 5, 2026 |
| Vercel | Yes. Its bot rules, off by default, can challenge non-browser traffic and deny known AI bots. Your code can act on BotID's result. | [Bot Management](https://vercel.com/docs/bot-management), [BotID](https://vercel.com/docs/botid), Dec 5, 2026 |
| Cloudflare | Yes. On the Free plan, Bot Fight Mode challenges the bots it detects, and you can block AI bots. On Pro, Business and Enterprise without Bot Management, Super Bot Fight Mode lets you allow, block or challenge. | [Free](https://developers.cloudflare.com/bots/plans/free/), [Pro](https://developers.cloudflare.com/bots/plans/pro/), [Business and Enterprise](https://developers.cloudflare.com/bots/plans/biz-and-ent/), Dec 5, 2026 |
| HUMAN | Yes. You allow or deny what each agent may do. | [Manage AI agent permissions](https://docs.humansecurity.com/applications/manage-ai-agent-permissions), Dec 5, 2026 |
| DataDome | Yes. By default, it blocks bots and AI agents that don't authenticate. | [Bot Authentication](https://docs.datadome.co/docs/bot-authentication), Dec 5, 2026 |
| Akamai | Yes. You can deny, slow down (tarpit) or challenge bots, and act by bot score. Akamai recommends monitoring first. | [Handle adversarial bots](https://techdocs.akamai.com/cloud-security/docs/handle-adversarial-bots), Dec 5, 2026 |
| AWS WAF | Yes. You can monitor, block or rate-limit bots. At the targeted level, you can also challenge the ones that don't identify themselves. | [AWS WAF Bot Control](https://docs.aws.amazon.com/waf/latest/developerguide/waf-bot-control.html), Dec 5, 2026 |
| botscent | Your code decides. Its README suggests hiding ads, changing prices, logging agents, simplifying pages or blocking agents. | [botscent README](https://github.com/nalinbhardwaj/botscent#botscent), Dec 5, 2026 |

## What does it cost?

| Tool | Answer | Source |
|---|---|---|
| AgentCake | Free. To record visits to a public website, you run it on a server, which you pay for. | [Install](../README.md#install) |
| PostHog | PostHog's hosted service is free each month up to 1M analytics events and 5K recordings. You add a card only for more than that, for advanced features or for more projects. | [PostHog pricing](https://posthog.com/pricing), Dec 5, 2026 |
| Google Analytics 4 | Free. Google Analytics 360 is its premium, enterprise version. | [Google Analytics](https://marketingplatform.google.com/about/analytics/), [Google Analytics 360](https://support.google.com/analytics/answer/14985986), Dec 5, 2026 |
| Adobe Analytics | It's sold in packages, including Select, Prime and Ultimate, and licensed by server calls. Its product description publishes no price. | [Adobe Analytics product description](https://helpx.adobe.com/legal/product-descriptions/adobe-analytics.html), Dec 5, 2026 |
| Vercel | Vercel's free Hobby plan includes 50,000 Web Analytics events a month, and collection pauses at the limit. On Pro, events cost $0.03 per 1,000, counted against Pro's monthly usage credit. BotID's basic check is free, and Deep Analysis costs $1 per 1,000 checks on Pro. | [Web Analytics pricing](https://vercel.com/docs/analytics/limits-and-pricing), [BotID pricing](https://vercel.com/docs/botid#pricing), Dec 5, 2026 |
| Cloudflare | Bot Fight Mode comes with the Free plan. Super Bot Fight Mode comes with Pro ($20 a month billed yearly, or $25 billed monthly), Business ($200 a month billed yearly, or $250 billed monthly) and Enterprise without Bot Management. Your account team adds Bot Management to an Enterprise plan, whose price is set by contract. | [Cloudflare bot plans](https://developers.cloudflare.com/bots/plans/), [Business and Enterprise](https://developers.cloudflare.com/bots/plans/biz-and-ent/), [Cloudflare plans](https://www.cloudflare.com/plans/), Dec 5, 2026 |
| HUMAN | The linked page publishes no price. | [AI Agents Monitoring dashboard](https://docs.humansecurity.com/applications/about-the-ai-agents-monitoring-dashboard), Dec 5, 2026 |
| DataDome | The linked page publishes no price. | [AI Agent Identification](https://docs.datadome.co/docs/ai-agent-identification), Dec 5, 2026 |
| Akamai | Akamai's documentation index lists no page about Bot Manager's price. | [Documentation index](https://techdocs.akamai.com/llms.txt), Dec 5, 2026 |
| AWS WAF | Through January 31, 2027, Bot Control costs $10 a month per web ACL, the set of rules AWS WAF applies to a site. It adds $1 per million requests at the common level, with the first 10 million a month free, or $10 per million at the targeted level, with the first million free. AWS WAF itself costs $5 a month per web ACL, $1 a month per rule and $0.60 per million requests. From February 1, 2027, AWS WAF costs $0.01 an hour per protected resource and $0.60 per million requests, which includes the common level, and the targeted level adds $5 per million requests. | [AWS WAF pricing](https://aws.amazon.com/waf/pricing/), Dec 5, 2026 |
| botscent | Free, under the MIT License. | [botscent README](https://github.com/nalinbhardwaj/botscent#license), Dec 5, 2026 |
