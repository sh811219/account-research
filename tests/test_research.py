"""Company research: facts are checked quotes, every profile point cites them, and the profile
reaches the report, the brief and the drafts."""

from concurrent.futures import Future
from datetime import date

from account_research import llm, report
from account_research.cli import _account, _collect_research
from account_research.models import AccountReport, AITools, Brief, BriefPoint
from account_research.stages import brief as brief_stage
from account_research.stages import messaging, research

PAGE = ("Toast builds a cloud platform for restaurants, from point of sale to payroll. "
        "Our engineering team of 2,000 works from Boston, Dublin and Bangalore. "
        "In 2026 we are focused on improving margins while expanding to enterprise chains.")


def fake_agent(monkeypatch, quotes):
    calls = [{"name": "record_fact", "input": {"quote": q, "topic": t, "title": "About Toast"}, "output": {}}
             for q, t in quotes]
    monkeypatch.setattr(llm, "agent", lambda prompt, **kw: llm.AgentResult(
        text="done", documents={"https://toasttab.com/about": PAGE}, calls=calls))


def test_profile_points_cite_checked_facts_only(monkeypatch):
    fake_agent(monkeypatch, [("Toast builds a cloud platform for restaurants, from point of sale to payroll.", "builds"),
                             ("Our engineering team of 2,000 works from Boston, Dublin and Bangalore.", "engineering"),
                             ("This sentence is on no page we opened, so it is dropped.", "pressure"),
                             ("In 2026 we are focused on improving margins while expanding to enterprise chains.",
                              "pressure")])
    seen = []
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: seen.append(prompt) or research._Profile(
        summary="Restaurant software company.",
        builds=[research._Point(text="A restaurant platform.", fact_ids=["F1"])],
        engineering=[research._Point(text="2,000 engineers in three hubs.", fact_ids=["F2"]),
                     research._Point(text="Unsupported guess.", fact_ids=[])],
        pressures=[research._Point(text="Margins and enterprise growth.", fact_ids=["F3", "F9"])]))
    p = research.run(_account("toasttab.com"))
    assert len(p.evidence) == 3 and "no page" not in seen[0]
    assert [x.text for x in p.engineering] == ["2,000 engineers in three hubs."]  # the guess is dropped
    assert p.pressures[0].evidence == [2]  # F9 doesn't exist
    md = "\n".join(report.company(p))
    assert "### How engineering is organised" in md and "[[1]](https://toasttab.com/about)" in md


def test_no_facts_no_profile(monkeypatch):
    fake_agent(monkeypatch, [])
    assert research.run(_account("toasttab.com")) is None


PROFILE = research.CompanyProfile(
    summary="Restaurant software company.",
    builds=[research.ProfilePoint(text="A restaurant platform.", evidence=[0])],
    pressures=[research.ProfilePoint(text="Improve margins.", evidence=[0])])


def test_profile_reaches_brief_and_drafts(monkeypatch):
    from test_messaging import LAKEHOUSE, contact, fake
    seen = []
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: seen.append(prompt) or Brief(
        angle=BriefPoint(text="a"), why_now=BriefPoint(text="w"), lead_with=1))
    brief_stage.run(_account("toasttab.com"), [LAKEHOUSE], [], AITools(), today=date(2026, 12, 16),
                    profile=PROFILE)
    assert "Restaurant software company." in seen[0] and "Improve margins." in seen[0]
    drafts = []
    fake(monkeypatch, seen=drafts)
    people = [contact("Ann", "Economic buyer"), contact("Cam", "Champion", [1])]
    messaging.run(PROFILE, [LAKEHOUSE], people, None, today=date(2026, 12, 16))
    by = {("Name: Ann" in p): p for p in drafts}
    assert "Improve margins." in by[True] and "A restaurant platform." in by[False]
    assert "Improve margins." not in by[False]  # pressures are for executives


def test_research_failure_costs_the_section_not_the_run():
    r = AccountReport(account=_account("toasttab.com"), run_id="r")
    f = Future()
    f.set_exception(RuntimeError("search quota"))
    _collect_research(r, f)
    assert r.profile is None and any("search quota" in c for c in r.coverage)
