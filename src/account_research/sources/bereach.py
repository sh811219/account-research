"""BeReach connector (https://api.bereach.ai, OpenAPI: /openapi.json).

Used for the parts of research that live on LinkedIn without scraping it ourselves:
  - people at a company by role          -> contacts stage (buying center)
  - posts by people at a company         -> signals (engineers posting about a migration)
  - dated company events                 -> signals (why now: raise, new exec, hiring)
  - company page                         -> research (size, industry, description)

Read-only by design. BeReach can also send LinkedIn messages, connection requests
and scheduled DMs; none of those endpoints are reachable from this module, so the
agent can never act on a rep's LinkedIn account. Drafts stay drafts.

Auth: BEREACH_API_KEY (a `brc_...` key from BeReach > Settings > API keys). If the
key is instead stored as a network secret for api.bereach.ai, leave the variable
unset: the proxy adds the header. Every call spends BeReach credits; responses are
cached, so reruns and --replay cost nothing.
"""

from __future__ import annotations

import os
from typing import Any

from .. import http
from ..llm import LocalTool
from . import register

BASE = "https://api.bereach.ai"

# The only paths this module may call. Anything that writes or sends is excluded.
READ_ONLY_PATHS = frozenset({
    "/public/company",
    "/public/employees",
    "/public/post-search",
    "/public/signals",
})


def _post(path: str, body: dict) -> Any:
    if path not in READ_ONLY_PATHS:
        raise PermissionError(f"BeReach path {path} is not on the read-only allowlist")
    key = os.getenv("BEREACH_API_KEY")
    headers = {"Authorization": f"Bearer {key}"} if key else None
    body = {k: v for k, v in body.items() if v is not None}
    return http.post_json(BASE + path, body, headers=headers, namespace="bereach")


def company(domain: str) -> dict:
    """Public company page: description, industry, head count, HQ, recent posts."""
    return _post("/public/company", {"domain": domain})


def employees(company: str, keywords: list[str] | None = None, count: int = 25) -> list[dict]:
    """People whose public profile says they work at `company` (name, website or page URL),
    narrowed to roles in `keywords` (up to 3 of one role family per call)."""
    res = _post("/public/employees", {"company": company, "keywords": keywords, "count": count})
    return [
        {k: p.get(k) for k in ("name", "currentTitle", "headline", "location", "profileUrl",
                                "unverified")}
        for p in res.get("items", [])
    ]


def company_posts(company: str, query: str | None = None, since: str | None = None,
                  limit: int = 20) -> list[dict]:
    """Public posts by people at `company`, optionally on a topic (e.g. "migration")."""
    res = _post("/public/post-search", {"authorCompany": company, "query": query,
                                         "since": since, "limit": limit})
    return [
        {k: p.get(k) for k in ("url", "authorName", "authorHeadline", "publishedAt", "text")}
        for p in res.get("posts", [])
    ]


def company_events(description: str, since: str | None = None, limit: int = 20) -> list[dict]:
    """Dated public events matching a description, e.g. "Nubank appoints new CTO"."""
    res = _post("/public/signals", {"mode": "events", "description": description,
                                    "since": since, "limit": limit, "save": "skip"})
    return [{k: e.get(k) for k in ("title", "date", "url", "text")} for e in res.get("events", [])]


_S = {"type": "string"}
register(LocalTool(
    name="linkedin_people_at_company",
    description="Find current employees of a company by role, from public LinkedIn profiles. "
                "Give up to 3 role keywords of one family per call, e.g. "
                "['VP Engineering', 'Head of Engineering', 'CTO']. Costs credits: be targeted.",
    input_schema={"type": "object", "properties": {
        "company": {**_S, "description": "Company name, website or LinkedIn page URL"},
        "keywords": {"type": "array", "items": _S, "maxItems": 3},
        "count": {"type": "integer", "maximum": 50}},
        "required": ["company"]},
    fn=employees,
))
register(LocalTool(
    name="linkedin_company_posts",
    description="Public LinkedIn posts by people who work at a company, optionally on a topic "
                "(e.g. 'migration', 'legacy', 'tech debt', 'on-call'). Good for first-party "
                "evidence in employees' own words. Dates are ISO (YYYY-MM-DD).",
    input_schema={"type": "object", "properties": {
        "company": _S, "query": _S, "since": _S, "limit": {"type": "integer", "maximum": 50}},
        "required": ["company"]},
    fn=company_posts,
))
register(LocalTool(
    name="company_events",
    description="Dated public events (funding, exec appointments, acquisitions, layoffs, "
                "job openings) matching a plain-language description that names the company.",
    input_schema={"type": "object", "properties": {
        "description": _S, "since": _S, "limit": {"type": "integer", "maximum": 50}},
        "required": ["description"]},
    fn=company_events,
))
