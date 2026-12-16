# Signal design

Built in `stages/signals.py`. The GitHub and SEC detectors below are not built yet.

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

   A signal resting on posts from more than three teams can't score high, however it scores
   above: wording every team shares ("participate in on-call") describes the company, not a
   project a rep can name. Repeated template sentences and quotes contained in a longer one
   are collapsed before scoring.

4. **Corroboration beats volume.** Two sources pointing at the same project (a job post
   *and* a repo *and* a blog post about one migration) is the insight a rep can't find in
   20 minutes. Merge them into one signal with several sources, don't list them three times.
5. **Check every quote in code.** Each signal carries exact quotes, string-matched against
   the page they came from. No match means no signal, and closed job posts are rejected.
   A job post found on the web (a careers page or an aggregator) counts only if the same text
   is in a role open on the company's own board, and it is then cited from the board. With no
   board to check, an aggregator's copy isn't first-party.
6. **Settle AI tools first.** No tools, a competitor, or Devin already present: this decides
   the pitch. A mention isn't proof of a contract, so the rep is told to check the CRM.
7. **Attach an owner.** Each signal names the role (and, once contacts exist, the person)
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
3. **Rank**: high before medium; within a tier, the model's own best-first order. Ranking by
   how many posts back a signal put wording every post repeats above named projects.
   Cap at 5 per account so the rep reads all of them; what was cut is listed under "Left out"
   in the report, and every dropped quote is in report.json.

## Testing against known customers

`evals/accounts.json` lists published Devin customers and the use cases they bought for.
`acct eval` runs the signals stage on each in **blind mode** (Devin/Cognition domains
blocked in every source; Devin mentions count as leaks). A customer passes when at least half
its known use cases are found, no more than three extra are claimed, and a second model call
agrees the quotes support each claim. Two control accounts with little engineering should
return nothing.

Caveats:
- A customer story covers one deal, so "extra" use cases aren't necessarily wrong: review by hand.
- The agent searches today's web, after the purchase. Evidence may have changed since
  (e.g. the migration finished). Prefer older evidence when it exists; treat results as a
  sanity check, not a precise score.

## Open questions

- Should job-post coverage go beyond the three public ATS APIs (Workday is common at banks)?
  BeReach's `/search/linkedin/jobs` would cover them, but it searches through the rep's
  connected LinkedIn account, so it's left out of the read-only connector for now.
