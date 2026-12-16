"""Renders an AccountReport to Markdown (for reps) and JSON (for other tools / ABM)."""

from __future__ import annotations

import re
from urllib.parse import quote_plus

from pathlib import Path

from .config import get_settings
from .ai_tools import pitch
from datetime import date

from .models import AccountReport, Brief, Evidence, Signal, Source, UseCase

MAX_QUOTES = 3  # per signal in the Markdown; report.json keeps them all
STALE_DAYS = 90  # older job posts may be filled or stale: flag them for the rep


def _cite(sources: list[Source]) -> str:
    return " ".join(f"[[{i + 1}]]({s.url})" for i, s in enumerate(sources))


WIDER = ("Direct report", "Team member")


def _source_link(c) -> str:
    """Where someone found outside Sumble was named, so a rep can read it."""
    src = next((x for x in c.sources if x.kind != "sumble"), None)
    return f" [Source]({src.url})" if src and not c.linkedin_url else ""


def buying_center(r, names: dict[int, str]) -> list[str]:
    """The people to write to in a table; their reports and teammates below it, grouped, for
    a rep who wants a wider net."""
    company = r.account.name or r.account.domain or r.account.query
    cell = lambda x: str(x or "").replace("|", "/")  # noqa: E731  a "|" in a title breaks the row
    core = [c for c in r.contacts if c.role_in_deal not in WIDER]
    wider = [c for c in r.contacts if c.role_in_deal in WIDER]
    lines = any(c.reports_to for c in core)
    out = ["## Buying center",
           "_Names, teams and reporting lines are inferred from public data. Check them "
           "before writing. No contact details were looked up._", "",
           "| Name | Title | Role | Signal | Based in |" + (" Reports to |" if lines else "") + " Confidence | Note |",
           "|---|---|---|---|---|" + ("---|" if lines else "") + "---|---|"]
    for c in core:
        sig = ", ".join(names.get(n, str(n)) for n in c.signals)
        out.append(f"| [{c.name}]({linkedin(c, company)}) | {cell(c.title)} | {c.role_in_deal} | {cell(sig)} "
                   f"| {cell(c.country or c.location)} |" + (f" {cell(c.reports_to)} |" if lines else "")
                   + f" {c.confidence.value} | {cell(with_names(c.note, names))}{_source_link(c)} |")
    out.append("")
    if wider:
        out += ["### Wider net", "_Not drafted. People to reach next, or to ask for an intro._", ""]
        groups: dict[str, list] = {}
        for c in wider:
            if c.role_in_deal == "Direct report":
                boss = next((x for x in core if x.name == c.reports_to), None)
                key = f"Reports to {c.reports_to}" + (f" ({boss.title})" if boss else "")
            else:
                sig = ", ".join(names.get(n, str(n)) for n in c.signals)
                team = c.team if (c.team or "").lower().endswith(" team") else f"{c.team} team"
                key = f"On the {team}" + (f" ({sig})" if sig else "") + ", reporting lines unknown"
            groups.setdefault(key, []).append(c)
        for key, people in groups.items():
            who = "; ".join(f"[{c.name}]({linkedin(c, company)}), {cell(c.title)}"
                            + ("" if c.confidence.value == "high" else f" ({c.confidence.value} confidence)")
                            for c in people)
            out += [f"- **{key}:** {who}"]
        out.append("")
    return out


def company_block(p, pressures: bool = True) -> str:
    """The profile as prompt material for the brief and the drafts."""
    if not p:
        return ""
    lines = [p.summary] + [f"- Builds: {x.text}" for x in p.builds] + [f"- Engineering: {x.text}" for x in p.engineering]
    if pressures:
        lines += [f"- Current pressure: {x.text}" for x in p.pressures]
    return "<company>\n" + "\n".join(lines) + "\n</company>"


def company(p) -> list[str]:
    """What they build, how engineering works, what they're under pressure to do: each point
    links the pages its quotes came from."""
    def links(point) -> str:
        urls = list(dict.fromkeys(p.evidence[i].url for i in point.evidence if i < len(p.evidence)))
        return " " + " ".join(f"[[{n}]]({u})" for n, u in enumerate(urls, 1)) if urls else ""
    out = ["## Company", p.summary, ""]
    for title, points in (("What they build", p.builds), ("How engineering is organised", p.engineering),
                          ("Current pressures", p.pressures)):
        if points:
            out += [f"### {title}", ""] + [f"- {x.text}{links(x)}" for x in points] + [""]
    return out


def _age_flag(e: Evidence, today: date | None) -> str:
    if e.closed:
        return " · **post since closed**"
    if not e.published and e.kind != "job_post":
        return " · **undated**"
    day = date.fromisoformat(e.published) if e.published and len(e.published) == 10 else None
    if today and day and (today - day).days > STALE_DAYS:
        return f" · **{(today - day).days} days old**"
    return ""


def _quotes(evidence: list[Evidence], limit: int | None = None, today: date | None = None) -> list[str]:
    out = []
    for e in evidence[:limit]:
        quote = " ".join(e.quote.split())
        where = "".join(f", {x}" for x in (e.location, e.published) if x)
        out += [f'- "{quote}" ([{e.title or e.url}]({e.url}){where}){_age_flag(e, today)}']
    if limit is not None and len(evidence) > limit:
        out.append(f"- _{len(evidence) - limit} more in report.json_")
    return out + [""] if out else []


CATEGORY = {UseCase.migration: "Migration and modernization", UseCase.data_migration: "Data platform",
            UseCase.tech_debt: "Tech debt", UseCase.security: "Security fixes",
            UseCase.testing: "Testing and QA", UseCase.triage: "Bugs and incidents",
            UseCase.throughput: "Engineering capacity"}


def linkedin(c, company: str) -> str:
    """Their LinkedIn profile if Sumble has it, else a LinkedIn people search for them."""
    if c.linkedin_url:
        return c.linkedin_url if c.linkedin_url.startswith("http") else "https://" + c.linkedin_url
    return "https://www.linkedin.com/search/results/people/?keywords=" + quote_plus(f"{c.name} {company}")


def _tools_section(t, today, devin_customer: bool = False) -> list[str]:
    """AI coding and code-review tools they use, as one more point under the evidence."""
    if not t:
        return []
    if not (t.tools or t.in_house):
        return ["### AI tools they already use", "",
                "None named in their job posts or the pages read. That isn't proof they use none: ask.", ""]
    out = ["### AI tools they already use", ""]
    if t.tools:
        out += [f"#### {', '.join(t.tools)}", pitch(t, devin_customer), ""]
        out += _quotes(t.evidence, today=today)
    if t.in_house:
        out += ["#### Their own coding agents",
                "Expect \"why not build it ourselves?\" Position Devin alongside what they've built, "
                "not against it.", ""]
        out += _quotes(t.in_house, today=today)
    return out


def signal_names(r: AccountReport) -> dict[int, str]:
    """A short name per signal, for reps: numbers mean nothing to them. The brief writes the
    names; a run without them falls back to the start of the claim."""
    got = {x.number: x.name.strip() for x in (r.brief.names if r.brief else [])
           if 1 <= x.number <= len(r.signals) and x.name.strip()}
    for n, s in enumerate(r.signals, 1):
        if n not in got:
            words = s.claim.split()
            got[n] = " ".join(words[:6]).rstrip(",.:;") + ("…" if len(words) > 6 else "")
    return got


def with_names(text: str, names: dict[int, str]) -> str:
    """'linked to signal 3' -> 'linked to "Android test automation"'."""
    def sub(m: re.Match) -> str:
        nums = [int(x) for x in re.findall(r"\d+", m.group(1))]
        if not all(n in names for n in nums):
            return m.group(0)
        quoted = [f"\u201c{names[n]}\u201d" for n in nums]
        return quoted[0] if len(quoted) == 1 else ", ".join(quoted[:-1]) + " and " + quoted[-1]
    return re.sub(r"\bsignals? (\d+(?:(?:, | and )\d+)*)\b", sub, text)


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:]


def _brief(b: Brief, signals: list[Signal], names: dict[int, str]) -> list[str]:
    plain = lambda t: with_names(re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", t), names)  # noqa: E731
    out = ["## Brief", f"**Angle.** {plain(b.angle.text)}", "",
           f"**Why now.** {plain(b.why_now.text)}", "",
           f"**Lead with: {names[b.lead_with]}.** {signals[b.lead_with - 1].claim}", ""]
    for label, items in (("Who to contact", b.who), ("Check in your CRM first", b.check_first),
                         ("Don't say", b.dont_say)):
        if items:
            out += [f"**{label}:**"] + [f"- {_cap(plain(re.sub(r'^In (the|your) CRM:\s*', '', x)))}"
                                       for x in items] + [""]
    return out


def _left_out(dropped: list[str]) -> list[str]:
    signals = [d for d in dropped if d.startswith(("Too weak:", "Over the limit"))]
    if not dropped:
        return []
    closed = sum(d.startswith("Job post not open") for d in dropped)
    missing = len(dropped) - len(signals) - closed
    out = ["## Left out"] + [f"- {d}" for d in signals]
    if closed:
        out.append(f"- {closed} quote(s) from job posts no longer open on the company's board.")
    if missing:
        out.append(f"- {missing} quote(s) the model gave that weren't on the page it cited.")
    return out + [""]


def to_markdown(r: AccountReport) -> str:
    name = r.account.name or r.account.query
    out = [f"# {name}", f"_Run `{r.run_id}` · {r.created_at:%Y-%m-%d %H:%M} UTC_", ""]
    today = r.created_at.date()
    names = signal_names(r)
    if r.brief and r.signals:
        out += _brief(r.brief, r.signals, names)

    if r.profile:
        out += company(r.profile)

    if r.signals:
        out += ["## Evidence they could use Devin today", ""]
        groups: dict[str, list[int]] = {}
        for n, s in enumerate(r.signals, 1):  # categories in the order of their best signal
            groups.setdefault(CATEGORY.get(s.use_case, "Other"), []).append(n)
        for category, numbers in groups.items():
            out += [f"### {category}", ""]
            for n in numbers:
                s = r.signals[n - 1]
                rejected = " _(you left this out of the drafts)_" if n in r.skipped else ""
                meta = ([f"Likely owner: {s.owner_role}"] if s.owner_role else []) + (
                    [f"{s.strength.value} strength: " + "; ".join(s.reasons)] if s.reasons else [])
                out += [f"#### {names[n]}{rejected}", s.claim, "", f"**Why Devin:** {s.why_it_matters}", ""]
                if meta:
                    out += ["_" + " · ".join(meta) + "_", ""]
                out += _quotes(s.evidence, MAX_QUOTES, today) or [_cite(s.sources), ""]
        out += _tools_section(r.ai_tools, today, r.devin_customer)
    elif r.coverage:
        out += ["## Evidence they could use Devin today",
                "Nothing strong enough to act on. See what was read below.", ""]
    if not r.signals:  # no signals, but what they use still decides the opening
        tools = _tools_section(r.ai_tools, today, r.devin_customer)
        out += (["## AI tools they already use"] + tools[1:]) if tools else []

    if r.contacts:
        out += buying_center(r, names)

    if r.messages:
        out += ["## Messages",
                f"_Drafts only: nothing is sent. To review them: `acct review {r.run_id}`, fill in the "
                f"file it writes, then `acct review {r.run_id} --submit`._", ""]
        by_person: dict[str, list] = {}
        for m in r.messages:
            by_person.setdefault(m.contact_name, []).append(m)
        for name, ms in by_person.items():
            m0 = ms[0]
            sig = ", ".join(names.get(n, str(n)) for n in m0.signals_used)
            story = f" · story: {m0.customer_story}" if m0.customer_story else ""
            about = (f" · {sig}" if sig else " · how Devin fits their AI tools"
                     if m0.role_in_deal.startswith("Technical") else " · company level")
            out += [f"### {name} · {m0.role_in_deal}{about}{story}", ""]
            if m0.checks:
                out += ["**Check before sending:**"] + [f"- {with_names(c, names)}" for c in m0.checks] + [""]
            for m in ms:
                label = "Email" if m.channel == "email" else "LinkedIn note"
                out.append(f"**{label}** (draft `{m.draft_id}`)" if m.draft_id else f"**{label}**")
                if m.subject:
                    out.append(f"Subject: {m.subject}")
                out += ["", m.body, ""]
        if r.later:
            out += ["**Next wave** (not written to yet, so colleagues don't get the same pitch):"]
            out += [f"- {with_names(x, names)}" for x in r.later] + [""]

    out += _left_out(r.dropped)

    if r.coverage:
        out += ["## What was read"] + [f"- {with_names(c, names)}" for c in r.coverage] + [""]

    return "\n".join(out)


def save(r: AccountReport) -> Path:
    d = get_settings().runs_dir / r.run_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.json").write_text(r.model_dump_json(indent=2))
    md = d / "report.md"
    md.write_text(to_markdown(r))
    return md
