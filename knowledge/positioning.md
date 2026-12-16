# Devin positioning

_Last researched 2026-12-14 from Cognition's own sites (devin.ai, cognition.com, docs.devin.ai)
via web search summaries. The pages themselves were not reachable from the build environment, so
verify wording against the live pages before quoting. Update with `git diff`-reviewable edits._

## One-liner
Devin is an autonomous AI software engineer: you delegate well-scoped engineering work
(a ticket, a migration, a bug, a vulnerability) and it comes back as a pull request for your
engineers to review. ([devin.ai](https://devin.ai/), [docs](https://docs.devin.ai/get-started/devin-intro))

## Where it wins
- **Well-scoped, verifiable work at volume**: migrations, framework upgrades, tests, bug fixes,
  security remediation, code review. Cognition's own guidance: success scales with specificity.
  ([use cases](https://docs.devin.ai/use-cases/gallery))
- **Parallelism**: many Devins run at once on a decomposed project (e.g. AngelList ran 20 in
  parallel on a Redshift-to-Snowflake migration). Devin can also manage other Devins.
  ([blog](https://cognition.com/blog/devin-can-now-manage-devins))
- **Always-on maintenance**: wired into alerts, scanners and schedules so work starts without a
  human (Auto-Triage, scheduled sessions, Devin Automations). ([Auto-Triage](https://cognition.com/blog/auto-triage))

## Product line (Dec 2026)
- **Devin**: the cloud agent you delegate tasks to (Slack, Jira/Linear, API, web).
- **Devin Desktop**: the IDE and local-agent product; the successor to Windsurf, renamed
  June 2, 2026. ([blog](https://cognition.com/blog/introducing-devin-desktop))
- **DeepWiki**: AI-generated documentation and Q&A over codebases.
- **Devin Security / Devin Red Teaming**: vulnerability scanning and fixing; red teaming GA
  Nov 2026. ([blog](https://devin.ai/blog))
- **Devin in AWS Transform**: modernization inside AWS's migration service (Dec 2, 2026).
  ([BusinessWire](https://www.businesswire.com/news/home/20261202212928/en/Cognition-Launches-Devin-in-AWS-Transform-to-Help-Enterprises-Modernize-More-Software-at-Scale))
- **Data platform migrations to Databricks** (Nov 2026).
  ([release](https://www.financialcontent.com/article/bizwire-2026-11-19-devin-expands-beyond-software-enterprises-now-use-cognitions-ai-engineer-for-data-migrations))

## Enterprise proof points
- **Compliance/government**: Cognition for Government; FedRAMP High "In Process" reported.
  ([blog](https://cognition.com/blog/cognition-for-government))
- **Delivery partners**: Cognizant (Jan 2026), Infosys, McKinsey alliance, AWS.
  ([Cognizant](https://investors.cognizant.com/news-and-events/news/news-details/2026/Cognizant-and-Cognition-Partner-to-Scale-Autonomous-Software-Engineering-and-Deliver-Business-Value-Across-Enterprise-Operations/default.aspx))
- **Commercial**: an "AI Productivity Guarantee" for enterprise customers was reported (secondary source; verify).

## Partners
Devin works alongside these: never frame one as a rival, an alternative, or something to argue
against. Pitch Devin with them. One name per line (`- **Name**: note`); the code reads this list.
- **AWS Transform**: see "Devin in AWS Transform" above.
- **AWS**: delivery partner.
- **Databricks**: data platform migrations, see above.
- **Cognizant**: delivery partner.
- **Infosys**: delivery partner.
- **McKinsey**: alliance.

## Pricing (context only; don't put in outbound)
Free, Pro ($20/mo), Max ($200/mo), Teams ($80/mo minimum, usage-based) and custom Enterprise
(ACU-based, set per order form). ([blog](https://cognition.com/blog/new-self-serve-plans-for-devin))

## Messaging guardrails
- Lead with the prospect's specific backlog (a named migration, vuln queue, test gap), not
  "AI engineer" hype.
- Customer numbers are vendor-published: cite the customer by name and source, don't
  generalize them into promises.
- Frame Devin as adding capacity that engineers review, not replacing engineers.
