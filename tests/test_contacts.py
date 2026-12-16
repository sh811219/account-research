"""Contacts from Sumble: the connector (network faked) and the stage (connector faked)."""

import dataclasses

import httpx
import pytest

from account_research import cache, http
from account_research.config import get_settings, set_settings
from account_research.models import Account, AITools, Confidence, Evidence, Signal, UseCase
from account_research.sources import sumble
from account_research.stages import contacts

ACME = Account(query="acmetab.com", domain="acmetab.com")


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("SUMBLE_API_KEY", "test")
    monkeypatch.setattr(sumble, "POLL_SECONDS", 0)
    sumble.reset_budget()


def fake_api(monkeypatch, handler):
    monkeypatch.setattr(http, "_client", httpx.Client(transport=httpx.MockTransport(handler)))


def test_people_search_polls_records_and_replays(key, monkeypatch):
    calls = []

    def handler(req):
        calls.append(req.content)
        if b"request_id" in req.content:
            return httpx.Response(200, json={"status": "succeeded", "credits_used": 3, "people": [
                {"person_id": 7, "attributes": {"name": "Ada", "job_title": "VP Engineering",
                                                "job_level": "VP"}}]})
        return httpx.Response(200, json={"request_id": "r1", "status": "pending", "credits_used": 0})

    fake_api(monkeypatch, handler)
    assert [p["name"] for p in sumble.executives(1)] == ["Ada"] and sumble.spent() == 3
    set_settings(dataclasses.replace(get_settings(), cache_mode="replay"))
    n = len(calls)
    assert [p["name"] for p in sumble.executives(1)] == ["Ada"] and len(calls) == n  # no network


def test_refused_queries_are_free_recorded_and_reported(key, monkeypatch):
    fake_api(monkeypatch, lambda req: httpx.Response(400, json={"detail": "Unknown technology"}))
    assert sumble.teams_using(1, "no-such-tech") == []
    assert sumble.spent() == 0 and "Unknown technology" in sumble.errors[0]


def test_credit_limit_and_plan_errors_stop_the_run(key, monkeypatch):
    monkeypatch.setenv("SUMBLE_MAX_CREDITS", "5")
    fake_api(monkeypatch, lambda req: httpx.Response(200, json={"credits_used": 5, "teams": []}))
    sumble.teams_using(1, "a")
    with pytest.raises(sumble.SumbleError, match="limit of 5"):
        sumble.teams_using(1, "b")
    sumble.reset_budget()
    fake_api(monkeypatch, lambda req: httpx.Response(403, json={"detail": "not on your plan"}))
    with pytest.raises(sumble.SumbleError, match="not on your plan"):
        sumble.teams_using(1, "c")


def test_only_read_only_paths():
    with pytest.raises(PermissionError):
        sumble.request("/people/enrich-email", {})


# ---------- the stage ----------

def person(pid, name, title, level, location=None, confidence=None):
    return {"person_id": pid, "name": name, "title": title, "level": level, "location": location,
            "confidence": confidence, "sumble_url": f"https://sumble.com/p/{pid}"}


LAKEHOUSE = Signal(claim="Data Platform is moving to a lakehouse", why_it_matters="w",
                   use_case=UseCase.data_migration, owner_role="Head of Data Platform", evidence=[
                       Evidence(quote="Migrating to Apache Iceberg.", url="u", kind="job_post",
                                title="Staff Engineer - Data Platform", location="Dublin, Ireland")])


@pytest.fixture
def company(key, monkeypatch):
    monkeypatch.setattr(sumble, "org", lambda d: {"id": 1, "name": "Acme", "hq": None})
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [
        person(1, "Sam", "SVP of Engineering", "SVP"),
        person(2, "Hal", "VP, Hardware Engineering", "VP"),
        person(3, "Dee", "VP, Data & AI Engineering", "VP")])
    monkeypatch.setattr(contacts, "_techs", lambda signals: {1: ["apache-iceberg"]})
    monkeypatch.setattr(sumble, "teams_using", lambda org, slug, limit=3: [
        {"team_id": 9, "name": "Payments team"}, {"team_id": 10, "name": "Data Platform team"}]
        if slug != "claude-code" else [{"team_id": 11, "name": "Developer Productivity team"}])
    monkeypatch.setattr(sumble, "team_people", lambda team, n: [
        person(20, "Ivy", "Software Engineer", "Individual Contributor"),
        person(21, "Raj", "Staff Software Engineer", "Principal")])
    monkeypatch.setattr(sumble, "related", lambda pid, d: [
        person(30, "Mo", "Director of Engineering", "Director", "Bengaluru, India", 0.8)] if d == "managers" else [])


def test_buying_center_from_signals(company):
    found = {c.name: c for c in contacts.run(ACME, None, [LAKEHOUSE])}
    assert "Hal" not in found  # hardware leader, and no signal is about hardware
    assert found["Dee"].role_in_deal == "Economic buyer" and found["Dee"].signals == [1]
    assert found["Sam"].signals == []
    mo = found["Mo"]
    assert mo.role_in_deal == "Champion" and mo.team == "Data Platform team"
    # Sumble scored the link 0.8, but Mo is in Bengaluru and the posts are in Dublin.
    assert mo.confidence == Confidence.medium and "check this is the right team" in mo.note
    # Team members are not presented as anyone's reports: Sumble doesn't say who they report to.
    assert found["Ivy"].role_in_deal == "Team member" and found["Ivy"].reports_to is None


def test_stops_cleanly_when_sumble_says_stop(company, monkeypatch):
    monkeypatch.setattr(sumble, "team_people", lambda *a: (_ for _ in ()).throw(sumble.SumbleError("out")))
    found = contacts.run(ACME, None, [LAKEHOUSE])
    assert {c.role_in_deal for c in found} == {"Economic buyer"}
    assert any("stopped early: out" in line for line in contacts.coverage())


def test_replay_of_a_run_cut_short_is_not_an_error(company, monkeypatch):
    monkeypatch.setattr(sumble, "related", lambda *a: (_ for _ in ()).throw(cache.CacheMiss("x")))
    contacts.run(ACME, None, [LAKEHOUSE])
    assert any("recording ends here" in line for line in contacts.coverage())


def test_no_key_skips_the_stage(monkeypatch):
    monkeypatch.delenv("SUMBLE_API_KEY", raising=False)
    with pytest.raises(NotImplementedError, match="SUMBLE_API_KEY"):
        contacts.run(ACME, None, [])


def test_adoption_lead_from_the_team_that_uses_their_ai_tools(company, monkeypatch):
    """In Devin's stories a Head of Developer Experience or AI tooling lead runs the pilot."""
    tools = AITools(tools=["Claude Code", "Cursor"])
    found = {c.name: c for c in contacts.run(ACME, None, [LAKEHOUSE], tools)}
    # The fake returns the same manager for every team, so Mo is champion and technical evaluator.
    assert found["Mo"].role_in_deal == "Technical evaluator and champion" and found["Mo"].signals == [1]
    monkeypatch.setattr(sumble, "related", lambda pid, d: [person(40, "Ana", "Director, AI", "Director")]
                        if d == "managers" else [])
    found = [c for c in contacts.run(ACME, None, [], tools)]
    assert [c.role_in_deal for c in found][-1] == "Technical evaluator" and "Claude Code" in found[-1].note


def test_headquarters_leaders_first_with_linkedin_and_country(company, monkeypatch):
    """Mercedes-Benz had CTOs in several countries: outreach starts at headquarters."""
    asked = []
    monkeypatch.setattr(sumble, "org", lambda d: {"id": 1, "name": "Acme", "hq": "Germany", "hq_code": "DE"})

    def execs(org, n, country=None):
        asked.append(country)
        hq = {**person(5, "Gerd", "CTO", "CXO"), "country": "Germany", "linkedin_url": "https://linkedin.com/in/gerd"}
        away = {**person(6, "Anil", "CTO, India", "CXO"), "country": "India"}
        publisher = {**person(7, "Lu", "Global Publisher and Technical Blueprint Owner", "CXO"), "country": "Germany"}
        return [hq] if country else [hq, away, publisher]
    monkeypatch.setattr(sumble, "executives", execs)
    found = {c.name: c for c in contacts.run(ACME, None, [LAKEHOUSE])}
    # Sumble's headquarters is a code ("DE"); people's country is a name ("Germany").
    assert asked == ["DE", None] and contacts.hq() == "Germany" and "Lu" not in found
    assert found["Gerd"].linkedin_url == "https://linkedin.com/in/gerd" and "At headquarters" in found["Gerd"].note
    assert "outside headquarters (Germany)" in found["Anil"].note


def test_evaluator_is_the_teams_lead_not_an_executive_above_it(company, monkeypatch):
    """Mercedes-Benz: the AI Tools CoE's inferred manager was an EVP of Product in another country."""
    monkeypatch.setattr(sumble, "related", lambda pid, d: [person(50, "Eve", "EVP, Product Management", "SVP")]
                        if d == "managers" else [])
    found = {c.name: c for c in contacts.run(ACME, None, [], AITools(tools=["Claude Code"]))}
    assert found["Raj"].role_in_deal == "Technical evaluator" and "Eve" not in found


def test_direct_reports_of_buyers_and_evaluator(company, monkeypatch):
    """Cowork round 1, test 15: every "Reports to" was blank. Sumble's inferred reports fill it."""
    reports = {1: [person(60, "Lee", "Director, Platform Engineering", "Director", confidence=0.9),
                   person(61, "Pat", "Director, Marketing", "Director", confidence=0.9),  # not engineering
                   person(21, "Raj", "Staff Software Engineer", "Principal", confidence=0.5)]}  # already listed

    def related(pid, d):
        if d == "managers":
            return [person(30, "Mo", "Director of Engineering", "Director", "Bengaluru, India", 0.8)]
        return reports.get(pid, [])
    monkeypatch.setattr(sumble, "related", related)
    found = {c.name: c for c in contacts.run(ACME, None, [LAKEHOUSE], AITools(tools=["Claude Code"]))}
    assert found["Lee"].role_in_deal == "Direct report" and found["Lee"].reports_to == "Sam"
    assert found["Lee"].confidence == Confidence.high and "Pat" not in found
    assert found["Raj"].role_in_deal != "Direct report" and found["Raj"].reports_to in ("Sam", "Mo")
    order = [c.role_in_deal for c in found.values()]
    assert order.index("Direct report") > order.index("Economic buyer")


def test_report_groups_the_wider_net_and_hides_empty_reports_to():
    from account_research import report
    from account_research.models import AccountReport, Contact
    people = [Contact(name="Sam", title="SVP Engineering", role_in_deal="Economic buyer", confidence=Confidence.high),
              Contact(name="Lee", title="Director, Platform", role_in_deal="Direct report", reports_to="Sam",
                      confidence=Confidence.high),
              Contact(name="Ivy", title="Engineer", role_in_deal="Team member", team="Data Platform", signals=[1],
                      confidence=Confidence.low)]
    md = report.to_markdown(AccountReport(account=Account(query="a.com"), run_id="r", contacts=people))
    table = md.split("### Wider net")[0]
    assert "Reports to |" not in table and "| [Lee]" not in table and "| [Ivy]" not in table
    assert "**Reports to Sam (SVP Engineering):** [Lee]" in md
    assert "**On the Data Platform team (1), reporting lines unknown:** [Ivy]" in md and "(low confidence)" in md


# ---------- live runs on Brex and BMW, 2026-12-16 ----------

def test_wrong_company_match_retries_the_research_domain(company, monkeypatch):
    """bmw.com matched "BMW Car", a small US firm with no engineering leaders; the research
    cites bmwgroup.com, which is BMW Group."""
    from account_research.stages import research
    monkeypatch.setattr(contacts, "named_leaders", lambda *a: [])  # the quotes name nobody here
    orgs = {"bmw.com": {"id": 7, "name": "BMW Car", "hq": "United States", "hq_code": "US"},
            "bmwgroup.com": {"id": 8, "name": "BMW Group", "hq": "Germany", "hq_code": "DE"}}
    monkeypatch.setattr(sumble, "org", lambda d: orgs.get(d))
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [
        person(1, "Sam", "SVP of Engineering", "SVP")] if org == 8 else [])
    profile = research.CompanyProfile(evidence=[
        Evidence(quote="q", url=f"https://{h}/x") for h in
        ("www.bmwgroup.com", "press.bmwgroup.com", "newsroom.bmwgroup.com", "cio.de", "bmw.com")])
    bmw = Account(query="bmw.com", domain="bmw.com")
    assert contacts.other_domains(bmw, profile, []) == ["bmwgroup.com"]
    found = contacts.run(bmw, profile, [])
    assert [c.name for c in found if c.role_in_deal == "Economic buyer"] == ["Sam"]
    assert contacts.hq() == "Germany"
    assert any('"BMW Car"' in x and "bmwgroup.com" in x for x in contacts.coverage())


def test_no_engineering_leaders_anywhere_is_reported(company, monkeypatch):
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [])
    contacts.run(ACME, None, [])
    assert any("lists no engineering leaders" in x for x in contacts.coverage())


def test_two_records_for_one_person_are_merged(company, monkeypatch):
    """A CTO came back twice, with two LinkedIn profiles."""
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [
        person(1, "Jordan Rivers", "Chief Technology Officer", "CXO"),
        person(2, "Jordan  Rivers", "Chief Technology Officer", "CXO")])
    found = [c for c in contacts.run(ACME, None, []) if c.role_in_deal == "Economic buyer"]
    assert len(found) == 1 and "share this title" not in found[0].note


def test_evaluator_is_found_before_signal_teams_spend_the_credits(company, monkeypatch):
    """Brex hit its credit limit in the signal teams, before the evaluator was looked up."""
    order = []
    monkeypatch.setattr(contacts, "_adoption_team", lambda org, tools: order.append("evaluator") or (None, ""))
    real = sumble.teams_using
    monkeypatch.setattr(sumble, "teams_using", lambda *a, **k: order.append("signal") or real(*a, **k))
    contacts.run(ACME, None, [LAKEHOUSE], AITools(tools=["Claude Code"]))
    assert order[0] == "evaluator" and "signal" in order


def test_team_named_team_isnt_doubled():
    from account_research import report
    from account_research.models import AccountReport, Contact
    md = report.to_markdown(AccountReport(account=Account(query="a.com"), run_id="r", contacts=[
        Contact(name="Ivy", title="Analyst", role_in_deal="Team member", team="Data team", confidence=Confidence.low)]))
    assert "On the Data team," in md and "team team" not in md


# ---------- BMW and Brex re-runs, 2026-12-16 ----------

def test_rnd_letters_dont_tie_an_executive_to_a_signal(company, monkeypatch):
    """BMW: "SVP R&D China" was pitched Munich's R&D agent platform through "r" and "d"."""
    platform = Signal(claim="R&D builds an agent platform", why_it_matters="w", use_case=UseCase.throughput,
                      owner_role="Lead, Agentic Software Development (R&D)", evidence=[])
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [
        person(1, "Rob", "SVP R&D China BMW Group", "SVP")])
    rob = next(c for c in contacts.run(ACME, None, [platform]) if c.name == "Rob")
    assert rob.signals == []


def test_company_wide_cio_goes_before_specialist_chiefs():
    """BMW: the CIO waited behind an enterprise-architecture head and an R&D China SVP."""
    from account_research.models import Contact
    people = [Contact(name=n, title=t, role_in_deal="Economic buyer", country=c, unit=u) for n, t, c, u in [
        ("Satish", "CTO | Head of Enterprise Architecture BMW Group", "Germany", "Enterprise Architecture"),
        ("Boulos", "Chief Robotics Officer", "Germany", "Robotics"),
        ("Rob", "SVP R&D China BMW Group", "Germany", "China"),
        ("Franz", "CIO and Senior Vice President BMW Group IT", None, None),
        ("Jubal", "Chief Technology Officer", "United Kingdom", None)]]
    assert [c.name for c in contacts.first_buyers(people, "Germany", 2)] == ["Franz", "Satish"]
    from account_research.stages import messaging
    targets, _ = messaging.plan(people, [], set(), "Germany")
    assert {c.name for c, _ in targets} == {"Franz", "Satish"}


def test_direct_reports_only_for_the_first_executives_and_not_assistants(company, monkeypatch):
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [
        person(1, "Cy", "Chief Robotics Officer", "CXO"), person(2, "Tia", "Chief Technology Officer", "CXO"),
        person(3, "Ida", "Chief Information Officer", "CXO")])
    asked = []

    def related(pid, d):
        if d == "managers":
            return []
        asked.append(pid)
        return [person(70 + pid, f"EA{pid}", "Executive Assistant to the CTO", "Other", confidence=0.9),
                person(80 + pid, f"Dir{pid}", "Director of Engineering", "Director", confidence=0.9)]
    monkeypatch.setattr(sumble, "related", related)
    found = {c.name: c for c in contacts.run(ACME, None, [])}
    assert 1 not in asked and {2, 3} <= set(asked)  # the robotics chief isn't drafted first
    assert "EA2" not in found and found["Dir2"].reports_to == "Tia"
