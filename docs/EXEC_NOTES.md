# Executive notes (planned, not built)

> **Status: design only.** Nothing in this repo produces executive notes yet, and no sample is
> shown, because a sample would need a relationship between real people that we can't verify.

## What it's for

Research gets a cold message read. A note from a peer gets it answered. When one of Cognition's
executives already knows an executive at the target account, the best first touch is a short
note from them: the rep's research, written in the executive's voice, approved by the
executive before anything goes out.

## Where relationships come from

Only sources the executive or Cognition already holds, used with the executive's consent:

1. **The executive's own LinkedIn connections export** (LinkedIn's data download: name,
   company, title, date connected). Loaded once, kept locally, refreshed when they choose.
2. **CRM or calendar history**: past meetings or threads with someone at the account.
   Stronger than a connection; needs CRM access.
3. **Shared history from public data**: same former employer, school, investor or board.
   This isn't a relationship, so a note may say "we both worked at X", never "great to
   reconnect".

The tool doesn't scrape anyone's connections. LinkedIn doesn't expose them to other accounts,
and the read-only LinkedIn source the agent uses doesn't either.

## Flow

1. **Match.** After the buying center is found, match the account's executives against the
   loaded connections by name and company, confirmed by LinkedIn profile link where there is one.
   An uncertain match isn't used.
2. **Draft.** For each match, a short peer-to-peer note of about 80 words: one signal, the real
   relationship stated plainly ("connected since 2021"), no product pitch beyond one line and a
   light ask (an intro to the right owner, or a call with the rep).
3. **Rep review.** It shows on the review page under "Executive notes, waiting for approval".
   The rep edits it or drops it.
4. **Executive approval.** The executive approves, edits or rejects. Their edits and reasons go
   into the same feedback loop as rep drafts, so the notes learn the executive's voice.
5. **Sending stays manual.** The executive sends from their own LinkedIn or email. The tool
   never sends.

## Guardrails

- No verified match, no note. The tool never invents or implies a relationship.
- Shared history is labelled as such and never written as acquaintance.
- One message per person per wave: an executive note replaces the rep's draft to that person.
- Connection data is personal. It stays in the gitignored `data/` folder, never in the repo,
  sample output or logs.
- Without a connections file, the report says "Executive notes: no connections file loaded".

## How it would ship to reps

Start with one Cognition executive who opts in and shares an export. Run it on the target-account
list, count warm paths per account, and compare reply rates of executive notes with rep cold
outreach. Add executives and the CRM source if replies justify it.
