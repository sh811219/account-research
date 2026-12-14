# Signal design (draft for discussion)

A **signal** is public evidence that an account has a problem Devin solves *today*.
The rules below exist to keep filler away from reps.

## Rules

1. **Every signal maps to one use case** (`UseCase` in `models.py`, headings in
   `knowledge/use_cases.md`). No use case, no signal.
2. **Every signal cites at least one source** a rep can open.
3. **Strength** is scored on three questions:
   - *Specific?* Names a system, stack, team or project ("AngularJS to React in checkout"),
     not a trend ("investing in AI").
   - *Recent?* Within 12 months, or explicitly ongoing.
   - *First-party?* From the company itself: job post, eng blog, filing, repo, exec talk.

   | Strength | Rule |
   |---|---|
   | high | all three |
   | medium | two of three |
   | low | one or none. **Dropped** unless a second independent source corroborates it, which upgrades it to medium |

4. **Corroboration beats volume.** Two sources pointing at the same project (a job post
   *and* a repo *and* a blog post about one migration) is the insight a rep can't find in
   20 minutes. Merge them into one signal with several sources, don't list them three times.
5. **Attach an owner.** Each signal names the role (and, once contacts exist, the person)
   whose problem it is; that's what messaging hooks onto.

## Detectors by source

| Source | How | Use cases it feeds | Connector? |
|---|---|---|---|
| Job posts (Greenhouse, Lever, Ashby public JSON; else web search) | Classify each posting; extract named from→to stacks, team, "reports to" | migration, data_migration, security, testing, triage, throughput | **Yes**: structured, free, high-signal, also feeds contacts |
| GitHub org | Languages; EOL versions in manifests (package.json, pom.xml, .csproj, requirements); open Dependabot PRs; issue/PR backlog age; test-file ratio; security advisories | migration, tech_debt, security, testing | **Yes**: objective and specific; weak for companies with little open source |
| SEC filings / earnings (EDGAR full-text) | Efficiency mandates, AI investment, headcount, modernization spend | throughput (exec "why now"), migration | **Yes** for public cos (Nubank and Itaú file 20-Fs) |
| Engineering blog, conference talks | Web search + fetch; summarize posts about migrations, flaky tests, incidents | all; best for quotes | No: web search |
| News / press | Exec hires, M&A, layoffs, incidents, cloud deals | why-now context, triage, security | No: web search |
| BeReach (`sources/bereach.py`) | Posts by employees on a topic ("migration", "legacy", "on-call"); dated company events; people at the company by role | all (posts are first-party quotes); why-now; feeds contacts | **Yes** (built, read-only) |
| Status page / incidents | Public incident history | triage | Later, if evals show a gap |

## Pipeline

1. **Gather** (cheap model, connectors + web search in parallel): raw findings, each with source.
2. **Map and score** (main model, structured output): assign use case, score strength, merge
   corroborating findings, drop low/unmapped.
3. **Rank**: high before medium; within a tier, prefer corroborated and owner-attached signals.
   Cap at ~8 per account so the rep reads all of them.

## Testing against known customers

`evals/accounts.json` lists published Devin customers and the use cases they bought for.
`acct eval` runs the signals stage on each in **blind mode** (Devin/Cognition domains
blocked; Devin mentions count as leaks) and reports recall per account.

Caveats:
- A customer story covers one deal, so "extra" use cases aren't necessarily wrong: review by hand.
- The agent searches today's web, after the purchase. Evidence may have changed since
  (e.g. the migration finished). Prefer older evidence when it exists; treat results as a
  sanity check, not a precise score.

## Open questions

- Should job-post coverage go beyond the three public ATS APIs (Workday is common at banks)?
  BeReach's `/search/linkedin/jobs` would cover them, but it searches through the rep's
  connected LinkedIn account, so it's left out of the read-only connector for now.
- Cap of ~8 signals per account: right number?
- Should "already uses Copilot/Cursor" be its own signal type (competitive displacement) or
  context on throughput?
