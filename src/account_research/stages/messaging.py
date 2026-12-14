"""Stage 4: email + LinkedIn drafts per contact -> list[MessageDraft].

Inputs already wired: knowledge.load_all() (positioning, use cases, customers,
lessons) and store.top_rated_drafts() (few-shot examples from rep feedback).

TODO(planning): message structure, how signals map to contacts, length rules.
"""

from __future__ import annotations

from ..models import CompanyProfile, Contact, MessageDraft, Signal


def run(
    profile: CompanyProfile | None, signals: list[Signal], contacts: list[Contact]
) -> list[MessageDraft]:
    raise NotImplementedError("message drafting is not designed yet; see docs/PLANNING.md")
