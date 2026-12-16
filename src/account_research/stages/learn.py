"""Feedback -> lessons. Distills new rep feedback into knowledge/lessons.md,
which every later drafting run reads. Lessons stay a short, human-editable list
so a rep lead can review what the agent "learned" in a git diff."""

from __future__ import annotations

import json

from pydantic import BaseModel

from .. import knowledge, llm, store

SYSTEM = (
    "You maintain a short playbook of lessons for writing cold outbound messages. "
    "You receive the current playbook and new feedback from sales reps on drafts. "
    "Return the full updated playbook: merge duplicates, keep each lesson to one "
    "concrete, actionable line, drop lessons the new feedback contradicts, and keep "
    "at most 25 lessons. Only add a lesson the feedback actually supports."
)


class Playbook(BaseModel):
    lessons: list[str]
    changes: list[str]  # human-readable summary of what changed and why


def run() -> Playbook | None:
    rows = store.undistilled_feedback()
    if not rows:
        return None
    current = knowledge.load("lessons.md")
    prompt = (
        f"<current_playbook>\n{current}\n</current_playbook>\n\n"
        f"<new_feedback>\n{json.dumps(rows, indent=2, default=str)}\n</new_feedback>"
    )
    pb = llm.structured(prompt, Playbook, system=SYSTEM)
    body = "# Messaging lessons\n\n_Maintained by `acct learn` from rep feedback. Edit freely._\n\n"
    body += "\n".join(f"- {line}" for line in pb.lessons) + "\n"
    knowledge.path("lessons.md").write_text(body)
    store.mark_distilled([r["id"] for r in rows])
    return pb


def run_with_diff() -> tuple[list[str], list[str]] | None:
    """Run learning and return the lessons it (added or reworded, removed); None if no feedback."""
    before = knowledge.load("lessons.md").splitlines()
    if run() is None:
        return None
    after = knowledge.load("lessons.md").splitlines()
    added = [x[2:] for x in after if x.startswith("- ") and x not in before]
    removed = [x[2:] for x in before if x.startswith("- ") and x not in after]
    return added, removed
