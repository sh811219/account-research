"""Sumble connector (https://docs.sumble.com): people, teams and inferred reporting lines.

Read-only: only the lookups below, and never the paid contact reveals (email, phone). The
brief doesn't ask for enrichment, and reps look those up in their own tools.

Sumble infers teams and reporting lines from job posts and public profiles. Each related
person comes with a confidence score, which the report shows, because a guess shown as fact
sends a rep to the wrong person.

Every answer is recorded through `cache`, so `--replay` needs no key and spends nothing.
Live calls spend credits, so each run stops at SUMBLE_MAX_CREDITS (default 80).
"""

from __future__ import annotations

import os
import time

from .. import cache, http

BASE = "https://api.sumble.com/v9"
READ_ONLY_PATHS = frozenset({"/organizations", "/teams", "/people"})
POLL_SECONDS = 3.0
POLL_TRIES = 20

# Sumble's job levels, most senior first.
LEVELS = ["Board Member", "CXO", "SVP", "VP", "Executive Director", "Senior Director", "Director",
          "General Manager", "Head", "Associate Director", "Senior Manager", "Manager", "Principal",
          "Lead", "Senior", "Individual Contributor"]
PERSON = ["name", "job_title", "job_level", "linkedin_url", "country"]  # never email or phone


class SumbleError(RuntimeError):
    """Out of credits, not on the plan, or over this run's limit: stop, don't retry."""


_spent = 0
errors: list[str] = []  # queries Sumble refused this run, so an empty result isn't silent


def reset_budget() -> None:
    global _spent
    _spent = 0
    errors.clear()
    _most.clear()


# What one call can cost, so a call that could cross the limit isn't made (a fresh brex.com run
# reached 90 of 80: the check ran at 74, and the next people lookup cost 16). Starting figures are
# the most each kind cost in that run; they rise to the most seen this run.
COST = {"/people": 16, "/teams": 5, "/organizations": 2}
_most: dict[str, int] = {}


def cost_estimate(path: str) -> int:
    return max(COST.get(path, 5), _most.get(path, 0))


def spent() -> int:
    return _spent


def budget() -> int:
    return int(os.getenv("SUMBLE_MAX_CREDITS", "80"))


def available() -> bool:
    return bool(os.getenv("SUMBLE_API_KEY"))


def rank(level: str | None) -> int:
    """Lower is more senior; unknown levels sort last."""
    return LEVELS.index(level) if level in LEVELS else len(LEVELS)


def _live(path: str, body: dict) -> dict:
    headers = {"Authorization": f"Bearer {os.getenv('SUMBLE_API_KEY', '')}"}
    r = http.client().post(BASE + path, json=body, headers=headers, timeout=65.0)
    if r.status_code in (400, 422):  # a query Sumble can't run: free, and worth recording
        return {"error": str(r.json().get("detail"))[:300]}
    if r.status_code in (401, 402, 403):
        raise SumbleError(f"Sumble {r.status_code}: {str(r.json().get('detail'))[:200]}")
    r.raise_for_status()
    d = r.json()
    for _ in range(POLL_TRIES):  # /people runs in the background
        if d.get("status") not in ("pending", "running"):
            break
        time.sleep(POLL_SECONDS)
        d = http.client().post(BASE + path, json={"request_id": d["request_id"]},
                               headers=headers, timeout=65.0).json()
    if d.get("status") in ("pending", "running"):
        raise SumbleError("Sumble did not finish in time")
    if d.get("status") == "failed":
        return {"error": str(d.get("error"))[:300]}
    return d


def request(path: str, body: dict) -> dict:
    if path not in READ_ONLY_PATHS:
        raise PermissionError(f"Sumble path {path} is not on the read-only allowlist")

    def fetch() -> dict:
        global _spent
        if _spent + cost_estimate(path) > budget():  # a call's cost isn't known until it returns
            raise SumbleError(f"stopped at this run's limit of {budget()} Sumble credits, "
                              f"{_spent} spent (raise SUMBLE_MAX_CREDITS to allow more)")
        d = _live(path, body)
        used = int(d.get("credits_used") or 0)
        _spent += used
        _most[path] = max(_most.get(path, 0), used)
        return d

    d = cache.cached("sumble", {"path": path, "body": body}, fetch, expires=True)
    if d.get("error"):
        errors.append(f"{path}: {d['error']}")
    return d


def _person(row: dict) -> dict:
    a = row.get("attributes") or {}
    conf = row.get("confidence")
    return {"person_id": row.get("person_id"), "sumble_url": row.get("sumble_url"),
            "name": a.get("name"), "title": a.get("job_title"), "level": a.get("job_level"),
            "location": a.get("location"), "country": a.get("country"),
            "linkedin_url": a.get("linkedin_url"),
            "confidence": conf.get("score") if isinstance(conf, dict) else conf}


# Sumble gives headquarters as an ISO code and people's country as a name.
COUNTRIES = {
    "US": "United States", "GB": "United Kingdom", "DE": "Germany", "FR": "France", "NL": "Netherlands",
    "IE": "Ireland", "ES": "Spain", "IT": "Italy", "PT": "Portugal", "CH": "Switzerland", "AT": "Austria",
    "BE": "Belgium", "SE": "Sweden", "NO": "Norway", "DK": "Denmark", "FI": "Finland", "PL": "Poland",
    "CZ": "Czechia", "IL": "Israel", "IN": "India", "CN": "China", "JP": "Japan", "KR": "South Korea",
    "SG": "Singapore", "AU": "Australia", "NZ": "New Zealand", "CA": "Canada", "MX": "Mexico",
    "BR": "Brazil", "AR": "Argentina", "CO": "Colombia", "CL": "Chile", "ZA": "South Africa",
    "AE": "United Arab Emirates", "SA": "Saudi Arabia", "TR": "Turkey", "HK": "Hong Kong", "TW": "Taiwan",
    "LU": "Luxembourg", "EE": "Estonia", "RO": "Romania", "HU": "Hungary", "GR": "Greece", "UA": "Ukraine",
}


def country_name(code_or_name: str | None) -> str | None:
    if not code_or_name:
        return None
    return COUNTRIES.get(code_or_name.strip().upper(), code_or_name.strip())


def org(domain: str) -> dict | None:
    """The company: id, name and headquarters country."""
    d = request("/organizations", {"organizations": [{"url": domain}],
                                   "select": {"attributes": ["id", "name", "headquarters_country"]}})
    rows = d.get("organizations") or []
    a = (rows[0].get("attributes") or {}) if rows else {}
    return ({"id": a["id"], "name": a.get("name"), "hq": country_name(a.get("headquarters_country")),
             "hq_code": a.get("headquarters_country")} if a.get("id") else None)


def teams_using(org: int, technology: str, limit: int = 3) -> list[dict]:
    """Teams whose job posts name a technology slug (e.g. 'apache-iceberg'). An unknown slug is free."""
    d = request("/teams", {"filter": {"organization_ids": [org],
                                      "query": {"query": f"technology EQ '{technology}'"}},
                           "select": {"attributes": []}, "limit": limit})
    return [{"team_id": t["team_id"], "name": t["name"], "sumble_url": t.get("sumble_url")}
            for t in d.get("teams") or []]


def team_people(team_id: int, limit: int = 5) -> list[dict]:
    d = request("/teams", {"teams": [team_id],
                           "select": {"related_people": {"max_per_team": limit, "attributes": PERSON}}})
    return [_person(p) for t in d.get("teams") or [] for p in t.get("related_people") or []]


def related(person_id: int, direction: str) -> list[dict]:
    """'managers' or 'direct_reports', inferred by Sumble, each with a 0-1 confidence."""
    d = request("/people", {"people": [{"person_id": person_id}],
                            "select": {"attributes": ["name"], "related_people": {
                                "direction": [direction],
                                "attributes": PERSON + ["location", "confidence"]}}})
    return [_person(p) for row in d.get("people") or []
            for p in (row.get("related_people") or {}).get(direction, [])]


def executives(org: int, limit: int = 5, country: str | None = None) -> list[dict]:
    """Most senior engineering leaders: the economic buyer. `country` keeps to one country,
    e.g. headquarters."""
    q = "job_level IN ('CXO', 'SVP', 'VP') AND job_function EQ 'Engineering & R&D'"
    if country:
        q += " AND country EQ '" + country.replace("'", "") + "'"
    d = request("/people", {"filter": {"organization_ids": [org], "query": {"query": q}},
                            "select": {"attributes": PERSON},
                            "order_by_column": "job_level", "limit": limit})
    return [_person(p) for p in d.get("people") or []]
