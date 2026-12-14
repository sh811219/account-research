"""CLI: one command per capability, plus `run` for the full loop.

    acct research acme.com      company profile
    acct signals  acme.com      evidence they could use Devin today
    acct contacts acme.com      buying center + direct reports
    acct draft    acme.com      email + LinkedIn drafts
    acct run      acme.com      all of the above, then asks for feedback
    acct feedback <draft_id>    rate / comment on a draft
    acct learn                  fold feedback into knowledge/lessons.md

Put --replay before any command (`acct --replay run acme.com`) to run only from
recorded data, with no network calls.
"""

from __future__ import annotations

import dataclasses
from typing import Optional

import typer
from rich.console import Console
from rich.markdown import Markdown

from . import report as report_mod
from . import store
from .config import get_settings, set_settings
from .models import Account, AccountReport
from .stages import contacts as contacts_stage
from .stages import learn as learn_stage
from .stages import messaging as messaging_stage
from .stages import research as research_stage
from .stages import signals as signals_stage

app = typer.Typer(no_args_is_help=True, add_completion=False)
console = Console()


@app.callback()
def main(
    replay: bool = typer.Option(False, "--replay", help="Read only from the recorded cache."),
) -> None:
    if replay:
        set_settings(dataclasses.replace(get_settings(), cache_mode="replay"))


def _account(query: str) -> Account:
    q = query.strip().lower()
    is_domain = "." in q and " " not in q
    domain = q.removeprefix("https://").removeprefix("http://").removeprefix("www.").split("/")[0]
    return Account(query=query, domain=domain if is_domain else None,
                   name=None if is_domain else query.strip())


def _stage(label: str, fn, *args):
    """Run a stage; a stage that isn't built yet is skipped, not fatal."""
    with console.status(f"{label}…"):
        try:
            return fn(*args)
        except NotImplementedError as e:
            console.print(f"[yellow]skipped {label}:[/] {e}")
            return None


def _finish(r: AccountReport) -> None:
    for m in r.messages:
        m.draft_id = store.save_draft(r.run_id, m)
    path = report_mod.save(r)
    console.print(Markdown(report_mod.to_markdown(r)))
    console.print(f"\n[dim]Saved {path}[/]")


def _report(query: str) -> AccountReport:
    acct = _account(query)
    return AccountReport(account=acct, run_id=store.new_run(query))


@app.command()
def research(account: str) -> None:
    """Company research: what they build, how engineering works, current pressures."""
    r = _report(account)
    r.profile = _stage("company research", research_stage.run, r.account)
    _finish(r)


@app.command()
def signals(account: str) -> None:
    """Evidence the account could use Devin today."""
    r = _report(account)
    r.signals = _stage("signals", signals_stage.run, r.account, None) or []
    _finish(r)


@app.command()
def contacts(account: str) -> None:
    """Buying center and their direct reports."""
    r = _report(account)
    r.contacts = _stage("contacts", contacts_stage.run, r.account, None, []) or []
    _finish(r)


@app.command()
def draft(account: str) -> None:
    """Research + contacts + email/LinkedIn drafts."""
    run(account, ask_feedback=False)


@app.command()
def run(
    account: str,
    ask_feedback: bool = typer.Option(True, help="Prompt for feedback on each draft at the end."),
) -> None:
    """Full loop: research -> signals -> contacts -> messages -> feedback."""
    r = _report(account)
    r.profile = _stage("company research", research_stage.run, r.account)
    r.signals = _stage("signals", signals_stage.run, r.account, r.profile) or []
    r.contacts = _stage("contacts", contacts_stage.run, r.account, r.profile, r.signals) or []
    r.messages = _stage("messages", messaging_stage.run, r.profile, r.signals, r.contacts) or []
    _finish(r)

    if ask_feedback and r.messages and typer.confirm("Give feedback on the drafts now?"):
        for m in r.messages:
            _collect_feedback(m.draft_id, r.run_id, f"{m.contact_name} · {m.channel}")
        _learn()


def _collect_feedback(draft_id: str | None, run_id: str | None, label: str) -> None:
    console.print(f"\n[bold]{label}[/] ([dim]{draft_id}[/])")
    rating = typer.prompt("Rating 1-5 (blank to skip)", default="", show_default=False)
    comment = typer.prompt("What would you change?", default="", show_default=False)
    if rating or comment:
        store.add_feedback(draft_id=draft_id, run_id=run_id,
                           rating=int(rating) if rating else None, comment=comment or None)


@app.command()
def feedback(
    draft_id: str,
    rating: Optional[int] = typer.Option(None, min=1, max=5),
    comment: Optional[str] = typer.Option(None),
    edited_body_file: Optional[typer.FileText] = typer.Option(
        None, "--sent", help="File with the version the rep actually sent."),
) -> None:
    """Record feedback on one draft."""
    store.add_feedback(draft_id=draft_id, rating=rating, comment=comment,
                       edited_body=edited_body_file.read() if edited_body_file else None)
    console.print("Feedback recorded. Run `acct learn` to fold it into the playbook.")


def _learn() -> None:
    pb = learn_stage.run()
    if pb is None:
        console.print("No new feedback.")
        return
    console.print("[bold]Playbook updated:[/]")
    for c in pb.changes:
        console.print(f"- {c}")


@app.command(name="eval")
def eval_cmd(
    only: Optional[list[str]] = typer.Option(None, "--only", help="Account id(s) to run."),
) -> None:
    """Backtest signals against known Devin customers (evals/accounts.json), in blind mode."""
    from rich.table import Table

    from . import evals

    cases = [c for c in evals.load_cases() if not only or c.id in only]
    table = Table("account", "expected", "found", "recall", "extra", "leaked", "result")
    results = []
    for c in cases:
        with console.status(f"{c.id}…"):
            r = evals.run_case(c, signals_stage.run)
        results.append(r)
        table.add_row(
            c.id, ", ".join(sorted(u.value for u in c.expected)),
            ", ".join(sorted(u.value for u in r.found)) or "-",
            f"{r.recall:.0%}", ", ".join(sorted(u.value for u in r.extra)) or "-",
            str(len(r.leaked)), "[green]pass[/]" if r.passed else f"[red]{r.error or 'fail'}[/]",
        )
    console.print(table)
    if results:
        mean = sum(r.recall for r in results) / len(results)
        console.print(f"mean recall {mean:.0%} · passed {sum(r.passed for r in results)}/{len(results)}")


@app.command()
def learn() -> None:
    """Distill new feedback into knowledge/lessons.md."""
    _learn()


if __name__ == "__main__":
    app()
