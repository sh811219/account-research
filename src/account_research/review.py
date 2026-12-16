"""The review loop for message drafts: draft -> review -> learn -> draft again -> compare.

  acct review RUN              writes data/runs/RUN/review-<reviewer>.json: one entry per person
                               with the drafts, code's checks and empty fields to fill in.
  (a rep, or an agent playing one, fills in the file)
  acct review RUN --submit     checks the file, records every verdict and edit as feedback,
                               scores the run and runs `acct learn`.
  acct scores [ACCOUNT]        each reviewed run's score, so rounds can be compared.

Score: send as is = 1, send with edits = 0.5, don't send = 0, averaged over the people
drafted, out of 100. The edited text a reviewer writes is stored as the version they would
send, which `acct learn` and the drafting examples use.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from . import store
from .config import get_settings
from .models import AccountReport

VERDICTS = {"send": 1.0, "edit": 0.5, "dont": 0.0}
RATING = {"send": 5, "edit": 3, "dont": 1}
HOW = ('Fill in "verdict" for each person: "send" (as is), "edit" (send with edits: put your '
       'version in edited_subject / edited_email / edited_linkedin) or "dont" (don\'t send: say why '
       'in comment, and who should get it instead in send_to_instead). Emails are lists of lines, '
       'so write edits the same way: one string per line, "" for a blank line. Account-level notes '
       'go in account_comment; one-line rules the tool should always follow go in rules; signal '
       'numbers that shouldn\'t be pitched go in reject_signals. Then run: acct review RUN --submit')


def _text(v):
    """Edits may be a string or a list of lines; JSON makes long strings painful to edit."""
    return "\n".join(v) if isinstance(v, list) else (v or "")


class PersonReview(BaseModel):
    contact: str
    role: str
    signals: list[int] = []
    code_checks: list[str] = []
    email_draft_id: str | None = None
    email_subject: str = ""
    email: list[str] = []
    linkedin_draft_id: str | None = None
    linkedin: str = ""
    # Filled in by the reviewer:
    verdict: str = ""
    comment: str = ""
    edited_subject: str = ""
    edited_email: list[str] = []
    edited_linkedin: str = ""
    send_to_instead: str = ""

    @field_validator("email", "edited_email", mode="before")
    @classmethod
    def _lines(cls, v):
        return _text(v).split("\n") if _text(v) else []

    @field_validator("edited_linkedin", mode="before")
    @classmethod
    def _one(cls, v):
        return _text(v)


class Review(BaseModel):
    how_to: str = HOW
    run_id: str
    account: str
    reviewer: str
    people: list[PersonReview]
    account_comment: str = ""
    rules: list[str] = Field(default_factory=list)
    reject_signals: list[int] = Field(default_factory=list)


class ReviewError(Exception):
    pass


def run_dir(run_id: str) -> Path:
    return get_settings().runs_dir / run_id


def latest_run(account: str | None = None) -> str:
    """The newest run with drafts, optionally for one account."""
    for d in sorted(get_settings().runs_dir.glob("*/report.json"), reverse=True):
        r = AccountReport.model_validate_json(d.read_text())
        if r.messages and (account is None or account in (r.account.query, r.account.domain)):
            return r.run_id
    raise ReviewError("no run with drafts found")


def path(run_id: str, reviewer: str) -> Path:
    return run_dir(run_id) / f"review-{reviewer}.json"


def template(run_id: str, reviewer: str) -> Path:
    """Write the file a reviewer fills in. An existing one is kept, so work isn't lost."""
    out = path(run_id, reviewer)
    if out.exists():
        return out
    src = run_dir(run_id) / "report.json"
    if not src.exists():
        raise ReviewError(f"no run {run_id}")
    r = AccountReport.model_validate_json(src.read_text())
    if not r.messages:
        raise ReviewError(f"run {run_id} has no drafts")
    people: dict[str, PersonReview] = {}
    for m in r.messages:
        p = people.setdefault(m.contact_name, PersonReview(
            contact=m.contact_name, role=m.role_in_deal, signals=m.signals_used, code_checks=m.checks))
        if m.channel == "email":
            p.email_draft_id, p.email_subject, p.email = m.draft_id, m.subject or "", m.body.split("\n")
        else:
            p.linkedin_draft_id, p.linkedin = m.draft_id, m.body
    review = Review(run_id=run_id, account=r.account.domain or r.account.query, reviewer=reviewer,
                    people=list(people.values()))
    out.write_text(review.model_dump_json(indent=2))
    return out


def load(run_id: str, reviewer: str) -> Review:
    p = path(run_id, reviewer)
    if not p.exists():
        raise ReviewError(f"no review file at {p}; run `acct review {run_id}` first")
    try:
        review = Review.model_validate(json.loads(p.read_text()))
    except (json.JSONDecodeError, ValueError) as e:
        raise ReviewError(f"{p} isn't a valid review file: {e}") from e
    problems = []
    for x in review.people:
        if x.verdict not in VERDICTS:
            problems.append(f"{x.contact}: verdict must be send, edit or dont (got {x.verdict!r})")
        elif x.verdict == "edit" and not (x.edited_email or x.edited_linkedin or x.edited_subject or x.comment):
            problems.append(f"{x.contact}: an edit verdict needs your edited version or a comment")
        elif x.verdict == "dont" and not x.comment:
            problems.append(f"{x.contact}: say why not in comment")
    if problems:
        raise ReviewError("Review not complete:\n- " + "\n- ".join(problems))
    return review


def submit(run_id: str, reviewer: str) -> dict:
    """Record the review as feedback and a score. Each reviewer reviews a run once."""
    review = load(run_id, reviewer)
    if store.has_review(run_id, reviewer):
        raise ReviewError(f"{reviewer} already reviewed {run_id}; draft again and review the new run")
    for x in review.people:
        note = " ".join(t for t in (
            f"[{reviewer}] {x.role}, verdict {x.verdict}.", x.comment,
            f"Send to instead: {x.send_to_instead}." if x.send_to_instead else "") if t)
        email = "\n".join(x.edited_email)
        if email and x.edited_subject:
            email = f"Subject: {x.edited_subject}\n\n{email}"
        elif x.edited_subject:
            note += f" Subject should be: {x.edited_subject}"
        for draft_id, edited in ((x.email_draft_id, email), (x.linkedin_draft_id, x.edited_linkedin)):
            if draft_id:
                store.add_feedback(draft_id=draft_id, run_id=run_id, rating=RATING[x.verdict],
                                   comment=note, edited_body=edited or None)
    if review.account_comment:
        store.add_feedback(run_id=run_id, comment=f"[{reviewer}] Account-level: {review.account_comment}")
    for rule in review.rules:
        store.add_feedback(run_id=run_id, comment=f"[{reviewer}] Rule: {rule}")
    for n in review.reject_signals:
        store.add_feedback(run_id=run_id, comment=f"[{reviewer}] Rejected signal {n} as a pitch.")
    counts = {v: sum(x.verdict == v for x in review.people) for v in VERDICTS}
    row = dict(run_id=run_id, reviewer=reviewer, account=review.account, people=len(review.people),
               send=counts["send"], edit=counts["edit"], dont=counts["dont"],
               score=round(100 * sum(VERDICTS[x.verdict] for x in review.people) / len(review.people), 1),
               flagged=sum(bool(x.code_checks) for x in review.people))
    store.save_review(**row)
    return row
