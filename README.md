# Account research agent

Give it one company name or domain; it researches the account deeply and returns
what a rep needs to break in: what the company does and is under pressure to do,
evidence they could use Devin today, the buying center and their direct reports,
and email + LinkedIn drafts. Rep feedback on the drafts is folded back into the
messaging playbook, so drafts improve over time.

> Status: infrastructure is in place. The research, signal, contact and messaging
> stages are stubs while their design is planned (see `docs/PLANNING.md`).

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
ant auth login   # or set ANTHROPIC_API_KEY
```

Optional: set `GITHUB_TOKEN` for higher GitHub API rate limits (see `.env.example`).

## Usage

```bash
acct research acme.com    # company profile
acct signals  acme.com    # evidence they could use Devin today
acct contacts acme.com    # buying center + direct reports
acct draft    acme.com    # email + LinkedIn drafts
acct run      acme.com    # full loop, then asks for feedback
acct feedback <draft_id> --rating 4 --comment "too long"
acct learn                # fold feedback into knowledge/lessons.md
acct eval                 # backtest signals on known Devin customers (blind mode)
```

Reports are written to `data/runs/<run_id>/report.md` (for reps) and
`report.json` (for ABM tooling).

## Reproducing results

LLM output isn't deterministic, so every external call (HTTP and model) is
recorded under `data/cache/`. Rerun from the recording with no network calls:

```bash
acct --replay run acme.com
```

## Layout

```
src/account_research/
  cli.py          commands
  config.py       models, paths, cache mode (env-overridable)
  llm.py          Claude wrapper: structured outputs + research tool loop with web search/fetch
  cache.py        record/replay cache
  http.py         cached HTTP helpers for connectors
  models.py       typed outputs of every stage
  store.py        SQLite: runs, drafts, feedback
  knowledge.py    loads knowledge/*.md
  report.py       Markdown + JSON report
  sources/        data-source connectors (planned)
  stages/         research, signals, contacts, messaging (planned), learn
knowledge/        positioning, use cases, customer stories, lessons learned
```
