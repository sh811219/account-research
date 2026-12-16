"""Typed output of every stage. Stages pass these between each other and the
report renderer reads them, so each capability can run alone or in the full loop.
"""

from __future__ import annotations

import re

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


def clean_domain(text: str) -> str:
    """`https://www.ToastTab.com/about` -> `toasttab.com`: one account, however it's typed."""
    t = text.strip().lower()
    t = re.sub(r"^[a-z]+://", "", t).split("/")[0].split("?")[0].split("#")[0].split(":")[0]
    return t.removeprefix("www.").strip(".")


class Account(BaseModel):
    """The input: what the rep typed, normalized."""

    query: str
    name: str | None = None
    domain: str | None = None
    hq_country: str | None = None  # where the company is headquartered (Sumble)


class Evidence(BaseModel):
    """An exact quote that was checked against the page it came from."""

    quote: str
    url: str
    title: str = ""
    kind: str = "web"
    published: str | None = None  # YYYY-MM-DD
    first_party: bool = False
    location: str | None = None  # job posts: the office, so a rep knows which team it is
    closed: bool = False  # verified on the page, but the role is no longer open: context only
    # Job posts: "requirements" when the quote is under a requirements heading. It describes the
    # candidate, not work under way, so it can support a signal but not carry one.
    section: str = ""


class AIStance(str, Enum):
    """Decides the pitch, so it is settled before anything is drafted."""

    none_found = "none_found"
    competitor = "competitor"
    devin_present = "devin_present"


class AITools(BaseModel):
    stance: AIStance = AIStance.none_found
    tools: list[str] = []
    evidence: list[Evidence] = []
    # The company builds its own coding agents: a build-versus-buy question for every pitch.
    in_house: list[Evidence] = []
    # How Devin is known there: "announced" (named outside job posts: their site, Cognition's,
    # the news), "job_post" (only job posts name it; use unconfirmed) or "none".
    devin_use: str = "none"


class ProfilePoint(BaseModel):
    text: str
    evidence: list[int] = []  # indexes into CompanyProfile.evidence


class CompanyProfile(BaseModel):
    """What a rep needs to sell into the company; every point cites checked quotes."""

    summary: str = ""
    builds: list[ProfilePoint] = []
    engineering: list[ProfilePoint] = []
    pressures: list[ProfilePoint] = []
    evidence: list[Evidence] = []
    sources: list[Source] = []


class PagePerson(BaseModel):
    """Someone a cited page names as working on the signal's work at the company: an author
    bio, a person quoted, a named lead. The quote, which contains the name, was checked."""

    name: str
    title: str
    quote: str
    url: str
    page_title: str = ""


class Signal(BaseModel):
    """One piece of evidence the account could use Devin today."""

    claim: str
    why_it_matters: str
    use_case: UseCase
    strength: Confidence = Confidence.medium
    sources: list[Source] = []
    evidence: list[Evidence] = []
    owner_role: str = ""  # whose problem this is; contacts and messaging hook onto it
    status: str = ""  # "under_way" or "unclear"; work the sources call done is left out
    related_contacts: list[str] = []
    reasons: list[str] = []  # why it ranks where it does, in plain words for the rep
    people: list[PagePerson] = []  # named on its pages; contacts makes them owners


class SignalResult(BaseModel):
    signals: list[Signal] = []
    reserve: list[Signal] = []  # scored but over the cap; the brief may still use them
    ai_tools: AITools = Field(default_factory=AITools)
    coverage: list[str] = []  # what was and wasn't read, so "no signal" is interpretable
    dropped: list[str] = []


class BriefPoint(BaseModel):
    text: str
    signals: list[int] = []  # 1-based numbers of the signals it rests on (reserve continues the count)


class SignalName(BaseModel):
    number: int
    name: str  # 2-5 plain words a rep can say, e.g. "Mainframe-to-Java migration"


class Brief(BaseModel):
    """Half a page at the top of the report: what a rep reads before anything else."""

    angle: BriefPoint
    why_now: BriefPoint
    lead_with: int  # signal number
    who: list[str] = []
    check_first: list[str] = []
    dont_say: list[str] = []
    names: list[SignalName] = []  # a short name for each shown signal, used instead of numbers


class Contact(BaseModel):
    name: str
    title: str
    role_in_deal: str = ""  # e.g. economic buyer, champion, technical evaluator
    reports_to: str | None = None
    confidence: Confidence = Confidence.medium
    linkedin_url: str | None = None
    sources: list[Source] = []
    signals: list[int] = []  # the report's signal numbers this person owns; messaging cites them
    team: str | None = None
    location: str | None = None
    country: str | None = None
    unit: str | None = None  # the business unit their title names, e.g. "Mobility"
    note: str = ""  # why this person, and anything a rep should double-check


class MessageDraft(BaseModel):
    contact_name: str
    channel: str  # "email" | "linkedin"
    subject: str | None = None
    body: str
    signals_used: list[int] = []
    draft_id: str | None = None  # set when stored for feedback
    role_in_deal: str = ""
    customer_story: str = ""
    checks: list[str] = []  # problems code found; the rep sees them before sending


class AccountReport(BaseModel):
    account: Account
    run_id: str
    created_at: datetime = Field(default_factory=_now)
    profile: CompanyProfile | None = None
    brief: Brief | None = None
    signals: list[Signal] = []
    reserve: list[Signal] = []
    ai_tools: AITools | None = None
    coverage: list[str] = []
    contacts: list[Contact] = []
    messages: list[MessageDraft] = []
    dropped: list[str] = []  # what was left out and why, so a reviewer can check the cuts
    skipped: list[int] = []  # signal numbers the rep rejected before drafting
    devin_customer: bool = False  # the rep said the CRM confirms they use Devin
    later: list[str] = []  # contacts held for the next wave, and why
