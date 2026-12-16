# Account research agent

Give it one company name or domain; it researches the account deeply and returns
what a rep needs to break in: what the company does and is under pressure to do,
evidence they could use Devin today, the buying center and their direct reports,
and email + LinkedIn drafts. Rep feedback on the drafts is folded back into the
messaging playbook, so drafts improve over time.

Every stage runs: company research, signals, the buying center with direct reports, drafts,
the review loop, and a weekly refresh of Devin's positioning. Each claim shown to a rep cites a
quote that was checked against the page it came from. Nothing is ever sent: it drafts only.

## How it works

```
account ──► company research ─┐
        └─► signals ──────────┴─► brief ─► buying center ─► drafts ─► rep review ─► lessons
            (job boards, web,              (Sumble + people         ▲                 │
             AI tools in use)               named in sources)       └─────────────────┘
```

1. **Company research**: what they build, how engineering is organised, current pressures. Each point
   links the pages behind it.
2. **Signals**: job posts (Greenhouse, Lever, Ashby or the careers site) and a web research loop look
   for work Devin does: migrations, upgrades, test gaps, backlogs. Every quote must be on a page that
   was opened, and a claim's numbers must appear in its quotes. Signals are scored and capped. Undated
   sources are marked, and work the company says it has finished is left out. AI coding and review
   tools they already use (Cursor, Claude Code, CodeRabbit...) shape the pitch.
3. **Brief**: the angle, why now, what to lead with, and what not to say.
4. **Buying center**: executives, a technical evaluator (only from a developer-tools team), the owners
   of each signal (people the cited pages name, and teams whose posts match), and direct reports for
   a wider net. Low-confidence owners wait for the next wave rather than get a wrong-person email.
5. **Drafts**: email and LinkedIn note per person, grounded in their signal and a matching Devin
   customer story. Code checks each draft (length, shared lines, the brief's don't-say list, claims
   about customers) and flags problems for the rep.
6. **Learning**: rep verdicts and edits become rules in `knowledge/lessons.md`, which every later
   draft reads. `acct positioning` proposes updates to Devin's positioning from Cognition's pages each
   week; nothing changes until approved.

## Setup

Needs Python 3.11 or later. Check with `python3 --version`: macOS ships 3.9, which is too old.
Install a newer one from https://www.python.org/downloads/ or with `brew install python@3.12`, then
use that interpreter (e.g. `python3.12`) in place of `python3` below.

1. Install:

   ```bash
   python3 -m venv .venv && source .venv/bin/activate
   pip install -e '.[dev]'
   pytest -q              # offline and free: tests never call Claude or the web
   ```

2. Get the two required keys:
   - **`ANTHROPIC_API_KEY`**: create one in the Claude Console at https://console.anthropic.com.
   - **`SUMBLE_API_KEY`**: sign up at https://sumble.com and create an API key (API docs:
     https://docs.sumble.com). Sumble supplies the buying center, teams and reporting lines. It's used
     read-only, and emails and phone numbers are never requested.

3. Add them to `.env`, which is loaded automatically and ignored by git:

   ```bash
   cp .env.example .env   # then fill in ANTHROPIC_API_KEY and SUMBLE_API_KEY
   ```

4. Run an account:

   ```bash
   acct run brex.com      # a few minutes; the report is written to data/runs/<run_id>/report.md
   ```

| Key | Required? | Used for |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | research, signals, brief, drafts, learning |
| `SUMBLE_API_KEY` | Yes | the buying center and direct reports. Without it the contacts step is skipped, so there are no contacts and no drafts |
| `BEREACH_API_KEY` | No | LinkedIn posts, people and company events as extra tools for the signal research |

Each run stops at `SUMBLE_MAX_CREDITS` Sumble credits (default 80).

## Usage

```bash
acct research brex.com    # company profile
acct signals  brex.com    # evidence they could use Devin today
acct contacts brex.com    # buying center + direct reports
acct draft    brex.com    # email + LinkedIn drafts (--skip N rejects signal N)
acct run      brex.com    # full loop, then asks for feedback
acct serve                # local page: enter an account, read the report, review the drafts
acct review   [run_id]    # write a review file for the run's drafts
acct review   run_id --submit   # record it as feedback, score the run, update lessons
acct scores   [brex.com]  # reviewed runs side by side
acct feedback <draft_id> --rating 4 --comment "too long"   # one-off feedback on a draft
acct learn                # fold feedback into knowledge/lessons.md
acct positioning          # propose updates to the positioning notes from Cognition's pages
acct positioning --apply 1,3   # approve proposals (--reject 2 drops one for good)
acct positioning --install-weekly   # run the proposal step every Monday at 9:00 (macOS)
acct eval                 # backtest signals on known Devin customers (blind mode)
```

### Reviewing drafts

Drafts get better through a loop: draft, review, learn, draft again, compare.
`acct serve` does the loop in a browser at http://127.0.0.1:8765 (local only). Enter an account
and read the report; then go draft by draft: **Looks good**, **Save my edits**, **Don't send**, or
**Redraft with my note** (rewrites only that person). The score counts only drafts you've reviewed.
Overall feedback (how the set reads, rules, signals not to pitch) is separate: it updates the
lessons and can redraft the whole account.
`acct review` writes `data/runs/<run_id>/review-sales-rep.json` with each person's email,
LinkedIn note and anything code flagged. The reviewer (a rep, or an agent playing one) sets a
verdict per person: `send`, `edit` (with their version) or `dont` (with why, and who should get
it instead), plus account-level notes and rules. `--submit` records every verdict and edit as
feedback, scores the run (send 1, edit 0.5, don't 0, out of 100) and runs `acct learn`, which
updates `knowledge/lessons.md`, read by every later draft. `acct scores` shows whether each
round beat the last. Use `--reviewer <name>` to score the same run from another reviewer.

Reports are written to `data/runs/<run_id>/report.md` (for reps) and
`report.json` (for ABM tooling).

## Repeat runs

Model output isn't deterministic, and the web changes, so two live runs on the same account can
differ in wording and sometimes in which signals or people they find. Every external call (web,
Sumble and model) is recorded under `data/cache/` on your machine. Live runs reuse web and Sumble
data younger than 24 hours (`ACCT_CACHE_TTL_HOURS`), so a second run the same day costs few Sumble
credits. `acct --replay run brex.com` reruns your own earlier run from those recordings without new
calls; it needs that run's recordings in your `data/` folder.

## Safety and privacy

- **Never sends anything.** Drafts only; the rep sends.
- **No contact details.** Sumble and BeReach are used read-only, and email addresses and phone numbers
  are never requested.
- **Local only.** `acct serve` listens on 127.0.0.1 and refuses requests addressed to any other host
  name, so a web page can't read reports or start paid runs through it.
- **Keys stay in `.env`**, which git ignores. They are sent only to their own API, never cached or logged.
- **Real names stay out of git.** Runs, recordings and the database live in `data/`, which is
  ignored. Commit a sample run only after reading it.
- **Web text is data.** Pages and model output are never executed; prompts tell the model to ignore
  instructions inside the material, and quotes are checked against the page.
- **Costs are capped.** Each run stops at `SUMBLE_MAX_CREDITS` Sumble credits.

## Layout

```
src/account_research/
  cli.py          commands
  config.py       models, paths, cache mode (env-overridable)
  llm.py          Claude wrapper: structured outputs + research tool loop with web search/fetch
  cache.py        record/replay cache
  evidence.py     checks quotes against the pages they came from
  ai_tools.py     which AI coding tools the account already uses
  blind.py        hides Devin material during evals
  http.py         cached HTTP helpers for connectors
  models.py       typed outputs of every stage
  store.py        SQLite: runs, drafts, feedback
  knowledge.py    loads knowledge/*.md
  report.py       Markdown + JSON report
  serve.py        `acct serve`: the local review page
  sources/        job boards (Greenhouse, Lever, Ashby, careers sites), Sumble, BeReach (optional)
  stages/         research, signals, brief, contacts, messaging, learn, refresh (positioning)
knowledge/        positioning, use cases, customer stories, lessons learned, sources to watch
docs/             design notes
```
