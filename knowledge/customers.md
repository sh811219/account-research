# How other companies use Devin

_Public customer stories from devin.ai, captured via search summaries on 2026-12-14. All figures
are vendor-published; cite the customer and link, and verify against the page before quoting._

| Customer | Industry | Use case | Reported result | Source |
|---|---|---|---|---|
| Nubank | Fintech | ETL / code migration (millions of lines) | ~8-12x efficiency, 20x+ cost savings | [story](https://devin.ai/customers/nubank) |
| Itaú | Banking | 59 .NET BFF services to Java; tests; vuln fixes | ~6x faster migration; coverage <50% to ~90%; ~70% vulns auto-remediated | [story](https://devin.ai/customers/itau) |
| Wayfair | E-commerce | Stalled 4-year DB migration; regression testing | Migration 8-12x faster; 2.78x weighted PR throughput; regression ~2 weeks to ~1 hour | [story](https://devin.ai/customers/wayfair) |
| The Access Group | Software | Legacy product rebuild; bug-to-PR | ~5x merged PRs; ~half of bugs go to PR without a first engineer pass | [story](https://devin.ai/customers/access-group) |
| Ramp | Fintech | Tech debt: feature-flag removal | 150 complex flags removed in a month; thousands of hours saved | [story](https://devin.ai/customers/ramp) |
| Tavrn | Startup | General engineering throughput | ~6x output, 1,800+ PRs in 6 weeks (8-person team) | [story](https://devin.ai/customers/tavrn) |
| FE fundinfo | Fintech data | Engineering capacity | 10% immediate capacity; 2-4x projected | [story](https://devin.ai/customers/fefundinfo) |
| AngelList | Fintech | Redshift to Snowflake (20 parallel Devins) | ~5.2x faster than projected (~3 weeks) | secondary; verify |
| The Citation Group | Compliance software | Business analysts query the codebase | Qualitative | [story](https://devin.ai/customers/thecitationgroup) |

Other published stories not yet summarized: [RV Tech (Rivian and Volkswagen)](https://devin.ai/customers/rvtech),
[Ripple Treasury](https://devin.ai/customers/ripple), [Endava](https://devin.ai/customers/endava),
[AHEAD](https://devin.ai/customers/ahead).

## Who bought and who drove it

_From 12 published stories on devin.ai/customers, read 2026-12-16. Titles are as written on the
pages. Match the story to the reader: a CTO hears from a CTO, a technical evaluator from a technical evaluator._

| Customer | Economic buyer (signs off) | Technical evaluator (runs the pilot) | Team with the first pain |
|---|---|---|---|
| Itaú | Carlos Eduardo Mazzei, CTO: "Devin is an important strategic investment." | Gabriel Pegorelli, Head of Developer Experience | Migration teams (59 .NET services to Java) |
| Wayfair | Fiona Tan, CTO: "We felt cloud agents were going to be a big part of how our engineers work." | Victor Andreoni Paseka, Director of Software Engineering, "led the company's move to Devin" and runs its Devin Center of Excellence | Database migration "stalled for four years"; regression testing |
| The Access Group | James Bolt, CTO: "I wasn't seeking percentage improvements. I'm seeking multipliers." With Jon Coello, CPO, and Conor Whelan, CIO | Adam Lonsdale, AI Adoption, Acceleration, Tooling, & LLM Ops | Legacy product rebuilds; bug-to-PR |
| FE fundinfo | Richard Thorpe, Head of Engineering, "decided to pilot Devin" | Richard Thorpe | Maintenance and tech debt "crowd[ing] out new feature development" |
| RV Tech | Wassym Bensaid, Co-CEO & CTO | Arjuna Siva, VP of Infotainment & Connectivity, "has been leading the initiative" | Vehicle Access team: triage "consumes the full capacity of multiple engineers every sprint" |
| Tavrn | Vitor Vavolizza, CTO, "set it up himself" | Vitor Vavolizza | Whole 8-person team |
| Endava | Matt Cloke, CTO, sponsored the Keystone initiative | Rob Purcell, Dava.X AI Group, co-leads the initiative | Client delivery |
| AHEAD | Eric Kaplan, CTO: "Devin is the keystone of our AI Accelerated Development offering." | Not named | Internal engineering as "client zero" |
| Ramp | Not named | Rahul Sengottuvelu, Head of Applied AI | Platform Engineering (Airflow errors); tech debt "up to 20% of engineering time" |
| The Citation Group | Not named ("engineering leaders") | Anthony Wray, AI Engineering Lead | Legacy systems and tech debt |
| Nubank | Not named | Not named (Jose Carlos Castro, Senior Product Manager, is quoted) | ETL monolith migration |
| Ripple Treasury | Not named | Not named | Triage backlog "grew faster than the team could work through them" |

Patterns:
- **Economic buyer:** usually the CTO; also a VP who owns a product area (RV Tech) or a Head of
  Engineering (FE fundinfo).
- **Technical evaluator:** a Director of Software Engineering, a Head of Developer Experience, or an
  AI tooling or applied-AI lead. They run the pilot and measure it.
- **First use case:** the team with a stalled migration, a growing bug backlog, manual QA, or
  tech debt crowding out features.

Sources: [Itaú](https://devin.ai/customers/itau), [Wayfair](https://devin.ai/customers/wayfair),
[Access Group](https://devin.ai/customers/access-group), [FE fundinfo](https://devin.ai/customers/fefundinfo),
[RV Tech](https://devin.ai/customers/rvtech), [Tavrn](https://devin.ai/customers/tavrn),
[Endava](https://devin.ai/customers/endava), [AHEAD](https://devin.ai/customers/ahead),
[Ramp](https://devin.ai/customers/ramp), [Citation](https://devin.ai/customers/thecitationgroup),
[Nubank](https://devin.ai/customers/nubank), [Ripple](https://devin.ai/customers/ripple).
