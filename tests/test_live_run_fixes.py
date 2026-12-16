"""Bugs found in the first live run (Toast, 2026-12-15). One test each."""

from datetime import date

from account_research import llm, report
from account_research.models import (Account, AccountReport, AIStance, AITools, Confidence,
                                     Evidence, Signal, UseCase)
from account_research.sources import jobs
from account_research.stages import signals

TODAY = date(2026, 12, 15)
ACME = Account(query="acmetab.com", domain="acmetab.com")
LAKEHOUSE = "We are migrating from legacy ETL patterns toward a cloud-native data lakehouse."


def post(title, quote="q", day="2026-11-01", location="Boston"):
    return Evidence(quote=quote, url=f"https://careers.acmetab.com/jobs?gh_jid={hash(title) % 999}",
                    title=title, kind="job_post", published=day, first_party=True, location=location)


def draft(claim, ids, specific=True):
    return signals.SignalDraft(claim=claim, why_it_matters="w", use_case="migration",
                               finding_ids=ids, names_specific_work=specific, owner_role="")


def test_wording_spread_across_many_teams_is_not_high():
    """On-call duty showed up in posts for 7 teams and ranked as the top signal."""
    broad = [post(f"Senior Engineer, {team}") for team in ("Orders", "Android", "Reporting", "Payroll")]
    assert signals._strength(draft("on-call", []), broad, TODAY) == Confidence.medium
    one_team = [post("Staff Engineer, Android"), post("Principal Engineer - Android")]
    assert signals._strength(draft("upgrades", []), one_team, TODAY) == Confidence.high


def test_within_a_tier_the_models_order_wins_over_post_count(monkeypatch):
    """Sorting by how many posts backed a signal pushed named projects out of the top five."""
    findings = [signals.Finding(post("Staff Engineer, Data Platform", LAKEHOUSE), "s")] + [
        signals.Finding(post(f"Engineer {i}, Testing", f"Write more automated tests, part {i}."), "s")
        for i in range(3)]
    drafts = signals.SignalDrafts(signals=[draft("Lakehouse", ["F1"]), draft("Tests", ["F2", "F3", "F4"])])
    monkeypatch.setattr(llm, "structured", lambda *a, **k: drafts)
    kept, _, _ = signals.combine(ACME, findings, TODAY)
    assert [s.claim for s in kept] == ["Lakehouse", "Tests"]


def test_template_and_contained_quotes_are_collapsed():
    """Three managers' posts shared one sentence, and one quote contained another."""
    template = "Champion the use of AI tools to accelerate development."
    ev = [post("Manager, Retail", template), post("Manager - Payments", template.rstrip(".")),
          post("Staff Engineer, Data", LAKEHOUSE),
          post("Staff Engineer, Data", LAKEHOUSE + " Our backend services are Kotlin.")]
    quotes = [e.quote for e in signals._dedupe(ev)]
    assert len(quotes) == 2 and LAKEHOUSE + " Our backend services are Kotlin." in quotes


def _web_run(monkeypatch, board, found_on):
    """from_web with an agent that records one job-post quote from `found_on`."""
    monkeypatch.setattr(jobs, "careers_site", lambda account: None)
    def agent(prompt, *, system, tools=(), documents=None, **kw):
        documents[found_on] = f"Intro. {LAKEHOUSE} Apply now."
        call = {"quote": LAKEHOUSE, "summary": "s", "kind": "job_post", "title": "Data Platform"}
        return llm.AgentResult(text="", documents=documents,
                               calls=[{"name": "record_finding", "input": call, "output": {}}])
    monkeypatch.setattr(llm, "agent", agent)
    return signals.from_web(ACME, None, board, TODAY)


def test_web_job_post_must_be_open_on_the_board(monkeypatch):
    """An aggregator copy and a careers page for roles that had closed shipped as evidence."""
    board_post = jobs.Job("7", "Staff Engineer - Data Platform", "Eng", "Dublin",
                          "https://careers.acmetab.com/jobs?gh_jid=7", "2026-07-30", f"About. {LAKEHOUSE}")
    open_board = jobs.Board("greenhouse", "acme", True, [board_post])
    g = _web_run(monkeypatch, open_board, "https://aggregator.example/job/1")
    assert [f.evidence.url for f in g.findings] == [board_post.url]  # re-pointed to the live post
    assert g.findings[0].evidence.location == "Dublin"

    closed_board = jobs.Board("greenhouse", "acme", True, [])
    g = _web_run(monkeypatch, closed_board, "https://aggregator.example/job/1")
    assert not g.findings and "not open on greenhouse/acme" in g.dropped[0]

    g = _web_run(monkeypatch, None, "https://aggregator.example/job/1")
    assert not g.findings[0].evidence.first_party  # no board to check it against


def test_report_names_the_office_caps_quotes_and_lists_cuts():
    """Reps couldn't tell which team used Devin, wade through 11 quotes, or see what was cut."""
    devin = post("Senior Engineer, Full Stack", "Use AI tools (e.g., Cursor, Devin) daily.",
                 location="Chennai")
    sig = Signal(claim="Lakehouse", why_it_matters="w", use_case=UseCase.data_migration,
                 strength=Confidence.high, evidence=[post(f"Eng {i}", f"Quote {i}") for i in range(5)])
    r = AccountReport(account=ACME, run_id="r", signals=[sig],
                      ai_tools=AITools(stance=AIStance.devin_present, tools=["Devin"], evidence=[devin]),
                      dropped=["Over the limit of 5: On-call everywhere", "Quote not found: x"])
    md = report.to_markdown(r)
    assert "Chennai" in md and "Don't introduce Devin" in md and "### AI tools they already use" in md
    assert "Before you reach out" not in md
    assert md.count('- "Quote') == 3 and "2 more in report.json" in md
    assert "## Left out" in md and "On-call everywhere" in md and "1 quote(s) the model gave" in md
    assert "Senior Engineer, Full Stack" in md  # the quote says which team named Devin


def test_in_house_agents_shown_even_from_a_closed_post():
    """Toast's AI Pod builds its own SDLC agents; the post closed, but reps still need to know."""
    from account_research import ai_tools
    closed = Evidence(quote="Our products include autonomous agents that participate directly in the "
                            "software development lifecycle.", url="https://careers.acmetab.com/ai-pod",
                      title="Staff Engineer, AI Pod", kind="job_post", closed=True)
    found = ai_tools.in_house([closed, Evidence(quote="Build great products with agents of change.", url="u")])
    assert [e.title for e in found] == ["Staff Engineer, AI Pod"]
    r = AccountReport(account=ACME, run_id="r",
                      ai_tools=AITools(stance=AIStance.competitor, tools=["Cursor"], in_house=found))
    md = report.to_markdown(r)
    assert "Their own coding agents" in md and "post since closed" in md


def test_old_posts_are_flagged_and_each_signal_says_why_it_ranks():
    """Every signal said "Strength: high", and a 9-month-old post looked as fresh as last week's."""
    old, new = post("Staff Engineer, Data", "Old quote.", "2026-03-20"), post("Engineer, Data", "New.", "2026-12-01")
    d = draft("Lakehouse", [])
    sig = Signal(claim="Lakehouse", why_it_matters="w", use_case=UseCase.data_migration,
                 strength=Confidence.high, evidence=[new, old], reasons=signals._reasons(d, [new, old], TODAY))
    assert sig.reasons == ["names a specific project or system", "one team", "first-party (job post)",
                           "newest source dated 2026-12-01"]
    md = report.to_markdown(AccountReport(account=ACME, run_id="r", signals=[sig],
                                          created_at="2026-12-15T00:00:00Z"))
    assert "high strength: names a specific project" in md
    assert md.count("days old**") == 1 and "270 days old" in md


def test_devin_found_in_signal_quotes_and_cognition_pages():
    """Mercedes-Benz: a Cognition page and a German press release said they deployed Devin,
    but only job posts were scanned, so the report said no AI tools were seen."""
    from account_research import ai_tools
    from account_research.models import AIStance, Evidence
    r = ai_tools.scan([
        Evidence(quote="In an initial four-week pilot, both Devin and Windsurf demonstrated gains.",
                 url="https://cognition.com/blog/mercedes-benz-cognition"),
        Evidence(quote="Mercedes-Benz setzt auf agentische KI mit dem Start-up Cognition.",
                 url="https://group.mercedes-benz.com/x")])
    assert r.stance == AIStance.devin_present and "Cognition (Devin's maker)" in r.tools
    assert ai_tools.scan([Evidence(quote="Research on human Cognition and memory.", url="u")]).stance \
        == AIStance.none_found


def test_signal_lists_are_named_and_pipes_dont_break_the_table():
    from account_research import report
    from account_research.models import Account, AccountReport, Confidence, Contact
    names = {3: "Test automation", 4: "Data center exit"}
    assert report.with_names("over the area of signals 3 and 4.", names) == \
        "over the area of “Test automation” and “Data center exit”."
    md = report.to_markdown(AccountReport(account=Account(query="a.com"), run_id="r", contacts=[
        Contact(name="Dan", title="Logistics Manager | Process Automation", confidence=Confidence.low,
                linkedin_url="linkedin.com/in/dan")]))
    row = next(x for x in md.splitlines() if x.startswith("| [Dan]"))
    header = next(x for x in md.splitlines() if x.startswith("| Name |"))
    assert row.count("|") == header.count("|") and "(https://linkedin.com/in/dan)" in row


def test_careers_site_found_for_companies_without_a_hosted_board(monkeypatch):
    """google.com has no Greenhouse/Lever/Ashby board but its own careers site; point research there."""
    from account_research import http
    from account_research.models import Account
    from account_research.sources import jobs
    pages = {"https://google.com/careers": {"url": "https://www.google.com/about/careers/applications/", "text": "x"},
             "https://evil.com/careers": {"url": "https://jobs.elsewhere.com/evil", "text": "x"}}
    monkeypatch.setattr(http, "try_page", lambda url: pages.get(url))
    assert jobs.careers_site(Account(query="google.com", domain="google.com")) == \
        "https://www.google.com/about/careers/applications/"
    assert jobs.careers_site(Account(query="evil.com", domain="evil.com")) is None  # left their domain
