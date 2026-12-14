"""Typed output of every stage. Stages pass these between each other and the
report renderer reads them, so each capability can run alone or in the full loop.

Field shapes for signals and research are deliberately minimal: they are the
next thing to design (see docs/PLANNING.md).
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Confidence(str, Enum):
    high = "high"
    medium = "medium"
    low = "low"


class UseCase(str, Enum):
    """Devin use-case buckets; headings in knowledge/use_cases.md. A signal must map to one."""

    migration = "migration"            # code migration and modernization
    data_migration = "data_migration"  # data platform migration
    tech_debt = "tech_debt"            # tech debt cleanup
    security = "security"              # security vulnerability remediation
    testing = "testing"                # test coverage and QA
    triage = "triage"                  # bug triage and incident response
    throughput = "throughput"          # backlog throughput (tickets to PRs)


class Source(BaseModel):
    """Where a fact came from. Every claim shown to a rep must cite one."""

    url: str
    title: str | None = None
    retrieved_at: datetime = Field(default_factory=_now)
    kind: str = "web"  # e.g. github, job_post, sec_filing, blog, news, hn


class Account(BaseModel):
    """The input: what the rep typed, normalized."""

    query: str
    name: str | None = None
    domain: str | None = None


class CompanyProfile(BaseModel):
    summary: str = ""
    products: list[str] = []
    engineering_org: str = ""
    current_pressures: list[str] = []
    sources: list[Source] = []


class Signal(BaseModel):
    """One piece of evidence the account could use Devin today."""

    claim: str
    why_it_matters: str
    use_case: UseCase
    strength: Confidence = Confidence.medium
    sources: list[Source] = []
    related_contacts: list[str] = []


class Contact(BaseModel):
    name: str
    title: str
    role_in_deal: str = ""  # e.g. economic buyer, champion, technical evaluator
    reports_to: str | None = None
    confidence: Confidence = Confidence.medium
    linkedin_url: str | None = None
    sources: list[Source] = []


class MessageDraft(BaseModel):
    contact_name: str
    channel: str  # "email" | "linkedin"
    subject: str | None = None
    body: str
    signals_used: list[str] = []
    draft_id: str | None = None  # set when stored for feedback


class AccountReport(BaseModel):
    account: Account
    run_id: str
    created_at: datetime = Field(default_factory=_now)
    profile: CompanyProfile | None = None
    signals: list[Signal] = []
    contacts: list[Contact] = []
    messages: list[MessageDraft] = []
