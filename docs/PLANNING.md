# Planning: research and signals

The infrastructure (CLI, cache/replay, LLM wrapper, report, feedback store,
learning loop) is built. These stages are stubs, pending design:

- `stages/research.py`: company profile
- `stages/signals.py`: evidence they could use Devin today
- `stages/contacts.py`: buying center + direct reports
- `stages/messaging.py`: email + LinkedIn drafts
- `sources/`: data-source connectors

Signal design draft: [SIGNALS.md](SIGNALS.md). Test set: `evals/accounts.json`, run with `acct eval`.

## Open questions

- Which signals count as real evidence, and how strong is each kind?
- Which sources are worth building a dedicated connector for, versus plain web search?
- What is the bar for dropping a signal so reps never see filler?
- How do signals attach to specific people?
- How deep should research go per run (cost/time budget)?
