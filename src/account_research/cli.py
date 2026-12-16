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
from concurrent.futures import ThreadPoolExecutor
import re
from typing import Optional

import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.markup import escape

from . import report as report_mod
from . import cache, store
from .config import get_settings, set_settings
from .models import Account, AccountReport, clean_domain
from .stages import brief as brief_stage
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
    if is_domain:  # the query names the recordings, so every spelling of a domain must match
        domain = clean_domain(q)
        return Account(query=domain, domain=domain)
    return Account(query=query.strip(), name=query.strip())


def _progress(line: str) -> None:
    # Under `acct serve` (no terminal) the page reads these lines to show the run's progress.
    console.print(f"PROGRESS {line}" if not console.is_terminal else f"[dim]{escape(line)}[/]", markup=False
                  if not console.is_terminal else True, soft_wrap=True)


def _start_research(r: AccountReport):
    """Company research runs alongside the signal search; its result is collected before the
    brief, which uses it. A failure costs the Company section, not the run."""
    pool = ThreadPoolExecutor(1)
    future = pool.submit(research_stage.run, r.account, _progress)
    pool.shutdown(wait=False)
    return future


def _collect_research(r: AccountReport, future) -> None:
    try:
        r.profile = future.result()
    except cache.CacheMiss as e:
        console.print(f"[red]company research failed:[/] {escape(str(e))}")
        raise typer.Exit(1)
    except Exception as e:
        r.coverage.append(f"Company research failed: {e or type(e).__name__}")
        console.print(f"[yellow]company research failed:[/] {escape(str(e) or type(e).__name__)}")
    if r.profile is None:
        r.coverage.append("Company research found nothing it could quote.")


def _find_signals(r: AccountReport, skip: list[int] = (), devin_customer: bool = False, research=None) -> None:
    res = _stage("signals", signals_stage.run, r.account, None, _progress)
    if research is not None:
        _collect_research(r, research)
    if res:
        r.signals, r.ai_tools, r.coverage = res.signals, res.ai_tools, res.coverage
        r.dropped, r.reserve = res.dropped, res.reserve
        r.skipped = sorted(n for n in set(skip) if 1 <= n <= len(res.signals))
        r.brief = _stage("brief", brief_stage.run, r.account, res.signals, res.reserve, res.ai_tools,
                         set(r.skipped), devin_customer, cache.run_date(r.account.query), r.profile)


def _stage(label: str, fn, *args):
    """Run a stage; a stage that isn't built yet is skipped, not fatal."""
    if not console.is_terminal:  # e.g. under `acct serve`, which shows these as a step list
        console.print(f"STEP {label}")
    with console.status(f"{label}…"):
        try:
            return fn(*args)
        except NotImplementedError as e:
            console.print(f"[yellow]skipped {label}:[/] {e}")
            return None
        except Exception as e:
            console.print(f"[red]{label} failed:[/] {escape(str(e) or type(e).__name__)}")
            if "authentication" in str(e).lower():
                console.print("Check that ANTHROPIC_API_KEY is set in .env (see README).")
            raise typer.Exit(1)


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
    r.profile = _stage("company research", research_stage.run, r.account, _progress)
    _finish(r)


@app.command()
def signals(account: str) -> None:
    """Evidence the account could use Devin today."""
    r = _report(account)
    _find_signals(r)
    _finish(r)


def _find_contacts(r: AccountReport) -> None:
    r.contacts = _stage("contacts", lambda *a: contacts_stage.run(*a, progress=_progress), r.account,
                        r.profile, r.signals, r.ai_tools) or []
    r.coverage += contacts_stage.coverage()
    r.account.hq_country = contacts_stage.hq()


@app.command()
def contacts(account: str) -> None:
    """Buying center and their likely reports, tied to the signals (runs signals first)."""
    r = _report(account)
    _find_signals(r)
    _find_contacts(r)
    _finish(r)


SKIP = typer.Option([], "--skip", help="Signal number to leave out of the drafts (repeatable), "
                     "e.g. --skip 4. Recorded as feedback, so `acct learn` sees what reps reject.")


DEVIN_CUSTOMER = typer.Option(False, "--devin-customer", help="The CRM confirms they already use "
                              "Devin: drafts may say so. Off by default, since a job post isn't proof.")


@app.command()
def draft(account: str, skip: list[int] = SKIP, devin_customer: bool = DEVIN_CUSTOMER) -> None:
    """Research + contacts + email/LinkedIn drafts."""
    run(account, ask_feedback=False, skip=skip, devin_customer=devin_customer)


@app.command()
def run(
    account: str,
    ask_feedback: bool = typer.Option(True, help="Prompt for feedback on each draft at the end."),
    skip: list[int] = SKIP,
    devin_customer: bool = DEVIN_CUSTOMER,
) -> None:
    """Full loop: research -> signals -> contacts -> messages -> feedback."""
    r = _report(account)
    r.devin_customer = devin_customer
    _find_signals(r, skip, devin_customer, research=_start_research(r))
    _find_contacts(r)
    for n in r.skipped:
        store.add_feedback(run_id=r.run_id, comment=f"Rep rejected signal {n} before drafting: "
                                                    f"{r.signals[n - 1].claim}")
    _, r.later = messaging_stage.plan(r.contacts, r.signals, set(r.skipped), r.account.hq_country)
    r.messages = _stage("messages", lambda *a: messaging_stage.run(*a, progress=_progress),
                        r.profile, r.signals, r.contacts,
                        r.brief, r.ai_tools, set(r.skipped), devin_customer,
                        cache.run_date(r.account.query), r.account.hq_country) or []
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
    diff = learn_stage.run_with_diff()
    if diff is None:
        console.print("No new feedback.")
        return
    added, removed = diff
    console.print(f"[bold]knowledge/lessons.md:[/] {len(added)} added or reworded, {len(removed)} removed "
                  "(review it with `git diff knowledge/lessons.md`).")
    for x in added:
        console.print(f"[green]+ {escape(x)}[/]")
    for x in removed:
        console.print(f"[red]- {escape(x)}[/]")


@app.command(name="eval")
def eval_cmd(
    only: Optional[list[str]] = typer.Option(None, "--only", help="Account id(s) to run."),
) -> None:
    """Backtest signals against known Devin customers (evals/accounts.json), in blind mode."""
    from rich.table import Table

    from . import evals

    cases = [c for c in evals.load_cases() if not only or c.id in only]
    table = Table("account", "expected", "found", "recall", "extra", "leaked", "unsupported", "result")
    results = []
    for c in cases:
        with console.status(f"{c.id}…"):
            r = evals.run_case(c, signals_stage.run)
        results.append(r)
        table.add_row(
            c.id, ", ".join(sorted(u.value for u in c.expected)),
            ", ".join(sorted(u.value for u in r.found)) or "-",
            "control" if c.is_control else f"{r.recall:.0%}", ", ".join(sorted(u.value for u in r.extra)) or "-",
            str(len(r.leaked)), str(len(r.unsupported)),
            "[green]pass[/]" if r.passed else f"[red]{escape(r.reason)}[/]",
        )
    console.print(table)
    if results:
        scored = [r.recall for r in results if not r.case.is_control]
        mean = f"mean recall {sum(scored) / len(scored):.0%} · " if scored else ""
        console.print(f"{mean}passed {sum(r.passed for r in results)}/{len(results)}")


@app.command()
def review(
    run_id: Optional[str] = typer.Argument(None, help="Run to review; default: the newest run with drafts."),
    reviewer: str = typer.Option("sales-rep", help="Who is reviewing, e.g. sales-rep or a rep's name."),
    submit: bool = typer.Option(False, "--submit", help="Record the filled-in review."),
    learn_after: bool = typer.Option(True, "--learn/--no-learn", help="Run `acct learn` after submitting."),
) -> None:
    """Review a run's drafts: write the review file, or --submit it as feedback and a score."""
    from . import review as review_mod
    try:
        run_id = run_id or review_mod.latest_run()
        if not submit:
            p = review_mod.template(run_id, reviewer)
            console.print(f"Review file: {p}\n{review_mod.HOW.replace('RUN', run_id)}")
            return
        row = review_mod.submit(run_id, reviewer)
    except review_mod.ReviewError as e:
        console.print(f"[red]{escape(str(e))}[/]")
        raise typer.Exit(1)
    console.print(f"Recorded: {row['send']} send, {row['edit']} with edits, {row['dont']} don't send "
                  f"-> score {row['score']}/100.")
    if learn_after:
        _learn()


@app.command()
def scores(account: Optional[str] = typer.Argument(None)) -> None:
    """Reviewed runs side by side, so each drafting round can be compared with the last."""
    from rich.table import Table
    rows = store.reviews(account)
    if not rows:
        console.print("No reviewed runs yet. Run `acct review`, fill in the file, then `acct review --submit`.")
        return
    t = Table(title="Reviewed drafts", caption="Score: send 1, edit 0.5, don't 0, averaged, out of 100. "
              "Flagged: people whose drafts code had flagged before review.")
    t.add_column("Run", no_wrap=True)
    if not account:
        t.add_column("Account", no_wrap=True)
    t.add_column("Reviewer", no_wrap=True)
    for h in ("People", "Send", "Edit", "Don't", "Flagged", "Score"):
        t.add_column(h, justify="right", no_wrap=True, min_width=len(h))
    for r in rows:
        t.add_row(r["run_id"].split("-", 1)[-1], *([r["account"]] if not account else []), r["reviewer"], str(r["people"]),
                  str(r["send"]), str(r["edit"]), str(r["dont"]), str(r["flagged"]), f"{r['score']:.0f}")
    console.print(t)


@app.command()
def serve(
    port: int = typer.Option(8765, help="Local port."),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="Open the page in a browser."),
) -> None:
    """A local page: enter an account, read the report, review the drafts as a rep."""
    from . import serve as serve_mod
    serve_mod.serve(port, open_browser)


PLIST = "com.account-research.positioning"


def _numbers(text: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", text or "")]


@app.command()
def positioning(
    apply: str = typer.Option("", "--apply", help="Approve proposals by number, e.g. 1,3."),
    reject: str = typer.Option("", "--reject", help="Reject proposals by number; they won't come back."),
    show: bool = typer.Option(False, "--show", help="List pending proposals without reading the pages."),
    notify: bool = typer.Option(False, "--notify", help="Post a macOS notification when there are proposals."),
    install_weekly: bool = typer.Option(False, "--install-weekly", help="Run this every Monday at 9:00."),
    uninstall_weekly: bool = typer.Option(False, "--uninstall-weekly", help="Stop the weekly run."),
) -> None:
    """Re-read Cognition's pages and propose updates to the positioning notes, for approval."""
    from .stages import refresh
    if install_weekly or uninstall_weekly:
        return _schedule(install_weekly)
    if apply or reject:
        done, skipped = refresh.apply(_numbers(apply), _numbers(reject))
        for x in done:
            console.print(f"[green]Applied[/] {escape(x)}")
        for x in skipped:
            console.print(f"[yellow]Skipped[/] {escape(x)}")
        if reject:
            console.print(f"Rejected {escape(reject)}; they won't be proposed again.")
        left = refresh.pending()
        console.print(f"{len(left)} proposal(s) still waiting." if left else "Nothing left to review.")
        return
    if show:
        changes, dropped = refresh.pending(), []
    else:
        console.print("Reading: " + ", ".join(refresh.sources()))
        changes, dropped = refresh.propose()
    for d in dropped:
        console.print(f"[dim]{escape(d)}[/]")
    if not changes:
        console.print(f"No proposals waiting; last checked: {refresh.last_checked()}." if show else
                      "Positioning is current: no changes proposed.")
        return
    console.print(escape(refresh.describe(changes)), soft_wrap=True)
    console.print("\nApprove with `acct positioning --apply 1,2`, reject with `--reject 3`.")
    if notify:
        import subprocess
        subprocess.run(["osascript", "-e", f'display notification "{len(changes)} positioning update(s) to review: '
                        f'acct positioning --show" with title "Account research"'], check=False)


def _schedule(install: bool) -> None:
    import plistlib
    import subprocess
    import sys
    from pathlib import Path
    path = Path.home() / "Library" / "LaunchAgents" / f"{PLIST}.plist"
    subprocess.run(["launchctl", "unload", str(path)], capture_output=True, check=False)
    if not install:
        path.unlink(missing_ok=True)
        console.print("Weekly positioning run removed.")
        return
    root = Path(__file__).resolve().parents[2]
    log = get_settings().data_dir / "positioning" / "weekly.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps({
        "Label": PLIST,
        "ProgramArguments": [sys.executable, "-m", "account_research.cli", "positioning", "--notify"],
        "WorkingDirectory": str(root),
        "StartCalendarInterval": {"Weekday": 1, "Hour": 9, "Minute": 0},  # missed runs happen on wake
        "StandardOutPath": str(log), "StandardErrorPath": str(log),
    }))
    subprocess.run(["launchctl", "load", str(path)], check=True)
    console.print(f"Weekly run installed: Mondays 9:00, log in {log}. "
                  "Remove with `acct positioning --uninstall-weekly`.")


@app.command()
def learn() -> None:
    """Distill new feedback into knowledge/lessons.md."""
    _learn()


if __name__ == "__main__":
    app()
