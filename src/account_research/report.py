"""Renders an AccountReport to Markdown (for reps) and JSON (for other tools / ABM)."""

from __future__ import annotations

from pathlib import Path

from .config import get_settings
from .models import AccountReport, Source


def _cite(sources: list[Source]) -> str:
    return " ".join(f"[[{i + 1}]]({s.url})" for i, s in enumerate(sources))


def to_markdown(r: AccountReport) -> str:
    name = r.account.name or r.account.query
    out = [f"# {name}", f"_Run `{r.run_id}` · {r.created_at:%Y-%m-%d %H:%M} UTC_", ""]

    if r.profile:
        p = r.profile
        out += ["## Company", p.summary, ""]
        if p.engineering_org:
            out += ["**Engineering org.** " + p.engineering_org, ""]
        if p.current_pressures:
            out += ["**Under pressure to:**"] + [f"- {x}" for x in p.current_pressures] + [""]
        if p.sources:
            out += ["Sources: " + _cite(p.sources), ""]

    if r.signals:
        out += ["## Evidence they could use Devin today", ""]
        for s in r.signals:
            out += [f"### {s.claim} ({s.strength.value})", s.why_it_matters]
            if s.use_case:
                out.append(f"_Use case: {s.use_case}_")
            if s.sources:
                out.append(_cite(s.sources))
            out.append("")

    if r.contacts:
        out += ["## Buying center", "", "| Name | Title | Role | Reports to | Confidence |",
                "|---|---|---|---|---|"]
        for c in r.contacts:
            out.append(f"| {c.name} | {c.title} | {c.role_in_deal} | {c.reports_to or ''} "
                       f"| {c.confidence.value} |")
        out.append("")

    if r.messages:
        out += ["## Messages", ""]
        for m in r.messages:
            out.append(f"### {m.contact_name} · {m.channel}"
                       + (f" · draft `{m.draft_id}`" if m.draft_id else ""))
            if m.subject:
                out.append(f"**Subject:** {m.subject}")
            out += ["", m.body, ""]

    return "\n".join(out)


def save(r: AccountReport) -> Path:
    d = get_settings().runs_dir / r.run_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "report.json").write_text(r.model_dump_json(indent=2))
    md = d / "report.md"
    md.write_text(to_markdown(r))
    return md
