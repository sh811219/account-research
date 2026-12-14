# Devin use cases

_Each use case lists the public signals that suggest an account needs it. The signals stage maps
evidence to these headings; a signal that maps to none is dropped. Sources: Devin docs
([gallery](https://docs.devin.ai/use-cases/gallery), [common use cases](https://docs.devin.ai/desktop/best-practices/use-cases))
and customer stories (see customers.md)._

## Code migration and modernization
- What Devin does: language/framework migrations (e.g. .NET to Java, AngularJS to React),
  version upgrades, monolith decomposition, run as many parallel sessions.
- Signals: job posts mentioning "migrate", "legacy", "modernize", a named source/target stack;
  public repos on end-of-life versions; blog posts or talks about an ongoing migration;
  AWS/cloud migration announcements.
- Owner: VP/Director of Engineering, platform or architecture lead.
- Proof: Itaú, Nubank, Access Group, Wayfair.

## Data platform migration
- What Devin does: moves ETL, warehouse objects and pipelines (e.g. Redshift or legacy
  platforms to Snowflake/Databricks).
- Signals: data engineering job posts naming both old and new platforms; Databricks/Snowflake
  adoption announcements; data platform blog posts.
- Owner: Head of Data / Data Platform.
- Proof: Nubank (ETL), AngelList (Redshift to Snowflake), Databricks migration offering.

## Tech debt cleanup
- What Devin does: removes stale feature flags, dead code, deprecated APIs; dependency upgrades
  as recurring PRs.
- Signals: large count of outdated dependencies in public repos; engineering blog posts about
  tech debt or "engineering excellence" programs; Dependabot PR backlogs.
- Owner: platform / developer productivity lead.
- Proof: Ramp (150 feature flags removed in a month).

## Security vulnerability remediation
- What Devin does: fixes findings from SonarQube, Veracode, Fortify, etc. in CI; Devin Security
  scans; Red Teaming.
- Signals: AppSec hiring; security incidents or disclosures; compliance regimes (SOC 2, PCI,
  FedRAMP) in job posts; open security advisories on public repos.
- Owner: CISO / Head of AppSec, plus the engineering leader who owns the backlog.
- Proof: Itaú (~70% of vulnerabilities auto-remediated).

## Test coverage and QA
- What Devin does: writes unit/integration tests, runs nightly end-to-end suites, cuts manual
  regression cycles.
- Signals: QA/SDET hiring; posts about flaky tests or slow releases; low test presence in public repos.
- Owner: VP Engineering, QA lead.
- Proof: Itaú (coverage <50% to ~90%), Wayfair (regression testing ~2 weeks to ~1 hour).

## Bug triage and incident response
- What Devin does: hooked to Sentry/Datadog/PagerDuty, investigates alerts and opens fix PRs
  (Auto-Triage).
- Signals: SRE/on-call hiring; public status-page incidents; reliability blog posts.
- Owner: SRE / platform lead, VP Engineering.
- Proof: Access Group (~half of incoming bugs go report-to-PR without a first engineer pass).

## Backlog throughput (tickets to PRs)
- What Devin does: picks up Jira/Linear tickets, builds features, first-pass code review.
- Signals: aggressive roadmap vs. hiring freeze or layoffs; exec "AI productivity" mandates in
  earnings calls; heavy engineering hiring.
- Owner: CTO / VP Engineering; CFO when the driver is efficiency.
- Proof: Tavrn (~6x output on an 8-person team), Wayfair (2.78x complexity-weighted PR throughput).
