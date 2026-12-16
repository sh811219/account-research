"""Job-post connector: every open role on a company's own board, read in full.

Uses the public, no-login APIs of Greenhouse, Lever and Ashby. A role listed there is
open now, in the company's own words, which makes this the strongest signal source.
"""

from __future__ import annotations

import html
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlparse

from .. import http
from ..evidence import squash
from ..models import Account

ENGINEERING = re.compile(
    r"\b(engineer(?:ing)?|developer|software|data|security|sre|devops|platform|infrastructure"
    r"|architect|qa|sdet|machine learning|technology|technical (?:program|operations|lead))\b", re.I)
NOT_ENGINEERING = re.compile(
    r"\b(sales engineer|solutions? (?:engineer|architect|consultant)|customer engineer|account executive"
    r"|recruit\w*|talent|data entry|data cent(?:er|re) technician|security (?:guard|officer)"
    r"|marketing|counsel)\b", re.I)

_BOARD_LINKS = {
    "greenhouse": re.compile(
        r"(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board(?:/js)?\?for=)?([\w-]+)"
        r"|boards-api\.greenhouse\.io/v1/boards/([\w-]+)"),
    "lever": re.compile(r"(?:jobs|api)(?:\.eu)?\.lever\.co/(?:v0/postings/)?([\w-]+)"),
    "ashby": re.compile(r"(?:jobs\.ashbyhq\.com|api\.ashbyhq\.com/posting-api/job-board)/([\w.-]+)"),
}
_NOT_SLUGS = {"embed", "v0", "v1", "api", "posting-api"}


@dataclass(frozen=True)
class Job:
    id: str
    title: str
    department: str
    location: str
    url: str
    published: str | None  # YYYY-MM-DD
    text: str


@dataclass(frozen=True)
class Board:
    provider: str
    slug: str
    confirmed: bool  # False: only the name matches, so a rep should check it
    jobs: list[Job]

    @property
    def label(self) -> str:
        return f"{self.provider}/{self.slug}"


def to_text(markup: str) -> str:
    """HTML (Greenhouse escapes it a second time) to readable text."""
    t = html.unescape(markup)
    t = re.sub(r"(?i)<(?:br|/p|/li|/h\d|/div|/tr)\b[^>]*>", "\n", t)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"[^\S\n]+", " ", t)
    return re.sub(r"\s*\n\s*", "\n", t).strip()


def _greenhouse(slug: str) -> list[Job] | None:
    data = http.get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
                         {"content": "true"}, missing_ok=True)
    if data is None:
        return None
    return [Job(
        id=str(j["id"]), title=j["title"].strip(),
        department=", ".join(d["name"] for d in j.get("departments") or [] if d.get("name")),
        location=(j.get("location") or {}).get("name") or "", url=j["absolute_url"],
        published=(j.get("first_published") or j.get("updated_at") or "")[:10] or None,
        text=to_text(j.get("content") or ""),
    ) for j in data.get("jobs", [])]


def _lever(slug: str) -> list[Job] | None:
    data = http.get_json(f"https://api.lever.co/v0/postings/{slug}", {"mode": "json"}, missing_ok=True)
    if not isinstance(data, list):
        return None
    jobs = []
    for j in data:
        cat = j.get("categories") or {}
        lists = "\n".join(f"{x.get('text', '')}\n{to_text(x.get('content', ''))}" for x in j.get("lists") or [])
        created = j.get("createdAt")
        jobs.append(Job(
            id=j["id"], title=j["text"].strip(),
            department=", ".join(x for x in (cat.get("department"), cat.get("team")) if x),
            location=cat.get("location") or "", url=j["hostedUrl"],
            published=datetime.fromtimestamp(created / 1000, timezone.utc).date().isoformat()
            if created else None,
            text="\n".join(x for x in (j.get("descriptionPlain"), lists, j.get("additionalPlain")) if x),
        ))
    return jobs


def _ashby(slug: str) -> list[Job] | None:
    data = http.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", missing_ok=True)
    if data is None:
        return None
    return [Job(
        id=j["id"], title=j["title"].strip(),
        department=", ".join(x for x in (j.get("department"), j.get("team")) if x),
        location=j.get("location") or "", url=j["jobUrl"],
        published=(j.get("publishedAt") or "")[:10] or None,
        text=j.get("descriptionPlain") or to_text(j.get("descriptionHtml") or ""),
    ) for j in data.get("jobs", []) if j.get("isListed", True)]


PROVIDERS = {"greenhouse": _greenhouse, "lever": _lever, "ashby": _ashby}


def _stem(account: Account) -> str:
    if account.domain:
        labels = account.domain.split(".")
        if len(labels) > 2 and len(labels[-2]) <= 3:  # nubank.com.br
            return labels[-3]
        return labels[-2] if len(labels) > 1 else labels[0]
    return re.sub(r"[^a-z0-9]", "", (account.name or account.query).lower())


def guess_slugs(account: Account) -> list[str]:
    stem = _stem(account)
    out = [stem]
    trimmed = re.sub(r"^(?:get|try|use|join|the)-?|-?(?:tab|hq|app|inc|labs|io)$", "", stem)
    if len(trimmed) >= 3:
        out.append(trimmed)
    if account.name:
        words = re.findall(r"[a-z0-9]+", account.name.lower())
        out += ["".join(words), "-".join(words)]
    return list(dict.fromkeys(out))


def linked_boards(account: Account) -> list[tuple[str, str]]:
    """Boards the company's own careers pages link to."""
    if not account.domain:
        return []
    d = account.domain
    urls = [f"https://{d}/careers", f"https://www.{d}/careers", f"https://careers.{d}", f"https://{d}/jobs"]
    with ThreadPoolExecutor(4) as pool:
        pages = [p for p in pool.map(http.try_page, urls) if p]
    found: list[tuple[str, str]] = []
    for page in pages:
        text = page["url"] + "\n" + html.unescape(page["text"])
        for provider, pattern in _BOARD_LINKS.items():
            for m in pattern.finditer(text):
                slug = next(g for g in m.groups() if g).lower()
                if slug not in _NOT_SLUGS and (provider, slug) not in found:
                    found.append((provider, slug))
    return found


CAREERS_PATHS = ["https://{d}/careers", "https://www.{d}/careers", "https://careers.{d}", "https://{d}/jobs",
                 "https://jobs.{d}", "https://www.{d}/about/careers", "https://{d}/about/careers"]


def careers_site(account: Account) -> str | None:
    """The company's own careers site, when it isn't a board we read directly (e.g. Google's).
    Only a page that stays on the company's domain counts."""
    if not account.domain:
        return None
    d = account.domain
    for url in (u.format(d=d) for u in CAREERS_PATHS):
        page = http.try_page(url)
        host = (urlparse(page["url"]).hostname or "") if page else ""
        if page and (host == d or host.endswith("." + d)):
            return page["url"]
    return None


# Headings over the candidate's qualifications, as opposed to the team and the work.
REQUIREMENTS = re.compile(
    r"requirements?|qualifications?|what you(?:'|’)?(?:ll)? (?:need|bring|have)|you (?:have|bring|are)|"
    r"about you|who you are|ingredients|looking for|nice to have|bonus|preferred|must[- ]haves?|"
    r"skills|experience you|your profile|ihr profil|dein profil|was (?:du|sie) mitbring|"
    r"qualifikation|anforderung", re.I)


def _heading(line: str) -> bool:
    line = line.strip()
    return 0 < len(line) <= 80 and not line.endswith((".", ",", ";")) and len(line.split()) <= 10


# The company describing its own work ("we're moving from Emotion to Tailwind") is current work
# wherever it sits in the post, even under "Nice to have" (Brex, Cowork round 2).
SELF = re.compile(r"\b(?:we(?:'|’)?re|we are|we(?:'|’)?ve|we have|we will|we(?:'|’)?ll|our (?:team|teams|engineers|"
                  r"platform|stack|services|codebase)|we (?:moved|migrate|build|built|use|run|own|maintain))\b", re.I)


def section_of(text: str, quote: str) -> str:
    """"requirements" when the quote sits under a requirements heading of the post, else ""."""
    if SELF.search(quote):
        return ""
    lines = text.split("\n")
    head = squash(quote)[:40]
    at = next((k for k, line in enumerate(lines) if head and head in squash(line)), None)
    if at is None:
        return ""
    for line in reversed(lines[:at]):
        if _heading(line):
            return "requirements" if REQUIREMENTS.search(line) else ""
    return ""


def _owned(jobs: list[Job], account: Account) -> bool | None:
    """True: the posts point at the account's domain. False: only the name matches.
    None: nothing ties the board to this company, so don't use it."""
    d = account.domain
    if d:
        hosts = [(urlparse(j.url).hostname or "") for j in jobs[:20]]
        if any(h == d or h.endswith("." + d) for h in hosts):
            return True
        if any(re.search(rf"(?<![\w-]){re.escape(d)}\b", j.text, re.I) for j in jobs[:20]):
            return True
    name = re.escape(account.name or _stem(account))
    sample = jobs[:20]
    hits = sum(bool(re.search(rf"\b{name}\b", j.text, re.I)) for j in sample)
    return False if sample and hits >= len(sample) / 2 else None


def find_board(account: Account) -> Board | None:
    for provider, slug in linked_boards(account)[:5]:
        jobs = PROVIDERS[provider](slug)
        if jobs:
            return Board(provider, slug, True, jobs)
    candidates = [(p, s) for s in guess_slugs(account) for p in PROVIDERS]
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(lambda c: PROVIDERS[c[0]](c[1]), candidates))
    by_name = None
    for (provider, slug), jobs in zip(candidates, results):
        owned = _owned(jobs, account) if jobs else None
        if owned:
            return Board(provider, slug, True, jobs)
        if owned is False and by_name is None:
            by_name = Board(provider, slug, False, jobs)
    return by_name


def engineering_jobs(jobs: list[Job]) -> list[Job]:
    """Engineering roles, newest first, with one copy of a role posted in several cities."""
    seen, out = set(), []
    for j in sorted(jobs, key=lambda j: j.published or "", reverse=True):
        if NOT_ENGINEERING.search(j.title):
            continue
        if not ENGINEERING.search(j.title) and not re.search(r"\bengineering\b", j.department, re.I):
            continue
        key = re.sub(r"\W+", "", j.text.lower())
        if key and key not in seen:
            seen.add(key)
            out.append(j)
    return out
