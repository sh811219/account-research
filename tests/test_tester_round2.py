"""Fixes for the second tester round (docs/TEST-RESULTS.md, round 2)."""

from datetime import date

import pytest

from account_research import llm, report
from account_research.models import (Account, AccountReport, AITools, Confidence, Contact, Evidence, PagePerson,
                                     Signal, UseCase)
from account_research.sources import sumble
from account_research.stages import contacts, signals

BMW = Account(query="bmw.com", domain="bmw.com", name="BMW")
AWS_POST = ("How the BMW Group governs hundreds of agents. About the authors. Jane Roe is a principal engineer at "
            "BMW Group. Currently, she drives Agentic Software Development, shaping the agent tooling for BMW's "
            "software engineers. Sam Vendor is a solutions architect at AWS who helps automotive customers.")


def _signal(url="https://aws.example/bmw-agents", kind="company_blog"):
    return Signal(claim="BMW R&D is building an agent platform", why_it_matters="w", use_case=UseCase.throughput,
                  evidence=[Evidence(quote="Flows are end-to-end orchestrations of skills.", url=url, kind=kind,
                                     title="How the BMW Group governs hundreds of agents")])


# ---------- 3. owners named on the cited pages ----------

def test_people_named_on_a_signals_pages_are_checked_and_attached(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: seen.append(prompt) or signals._People(people=[
        signals._Person(name="Jane Roe", title="Lead, Agentic Software Development",
                        quote="Currently, she drives Agentic Software Development", page="P1", tie="leads"),  # name not in quote
        signals._Person(name="Jane Roe", title="Lead, Agentic Software Development",
                        quote="Jane Roe is a principal engineer at BMW Group.", page="P1", tie="author"),
        signals._Person(name="Ghost Person", title="CTO", quote="Ghost Person leads it all.", page="P1", tie="leads"),  # not on page
        signals._Person(name="Jane Roe", title="Lead", quote="Jane Roe is a principal engineer at BMW Group.",
                        page="P9", tie="author")]))  # no such page
    s = _signal()
    signals.people_on_pages(BMW, [s], {s.evidence[0].url: AWS_POST})
    assert [(p.name, p.url) for p in s.people] == [("Jane Roe", "https://aws.example/bmw-agents")]
    assert "Sam Vendor" in seen[0]  # the model sees the page; the prompt tells it to skip vendors
    job = _signal(kind="job_post")
    signals.people_on_pages(BMW, [job], {job.evidence[0].url: AWS_POST})
    assert job.people == [] and len(seen) == 1  # job posts name no owners; no call


def test_page_people_become_signal_owners_with_their_source():
    s = _signal()
    s.people = [PagePerson(name="Jane Roe", title="Lead, Agentic Software Development", url="https://aws.example/x",
                           quote="Jane Roe is a principal engineer at BMW Group.", page_title="BMW agents"),
                PagePerson(name="Max Mustermann", title="Vice President Transformation Programs", url="https://a/b",
                           quote="Max Mustermann leads the factory."),
                PagePerson(name="Pat Known", title="CTO", url="u", quote="Pat Known said."),
                PagePerson(name="Mia Sales", title="Head of Sales", url="u", quote="Mia Sales said.")]
    found = {c.name: c for c in contacts.page_owners([s], ["Pat Known"])}
    assert set(found) == {"Jane Roe", "Max Mustermann"}
    assert found["Jane Roe"].role_in_deal == "Champion" and found["Jane Roe"].signals == [1]
    assert found["Max Mustermann"].role_in_deal == "Economic buyer"
    md = report.to_markdown(AccountReport(account=BMW, run_id="r", contacts=list(found.values())))
    assert "[Source](https://aws.example/x)" in md  # the article is linked, not only a LinkedIn search


def test_people_only_quoted_or_investing_are_not_owners(monkeypatch):
    """Live BMW re-run: a venture-fund partner and an executive quoted in investment news became
    champions of the agent platform."""
    page = ("BMW i Ventures invests in a review tool. \"It helps us,\" said Kai Quote, Head of E/E Integration. "
            "\"Great team,\" said Pia Fund, Managing Partner at BMW i Ventures. Lu Lead leads the agent platform team.")
    monkeypatch.setattr(llm, "structured", lambda *a, **k: signals._People(people=[
        signals._Person(name="Kai Quote", title="Head of E/E Integration", page="P1", tie="commented",
                        quote="said Kai Quote, Head of E/E Integration."),
        signals._Person(name="Pia Fund", title="Managing Partner at BMW i Ventures", page="P1", tie="leads",
                        quote="said Pia Fund, Managing Partner at BMW i Ventures."),
        signals._Person(name="Lu Lead", title="Agent platform lead", page="P1", tie="leads",
                        quote="Lu Lead leads the agent platform team.")]))
    s = _signal()
    signals.people_on_pages(BMW, [s], {s.evidence[0].url: page})
    assert [p.name for p in s.people] == ["Lu Lead"]


def test_long_pages_keep_their_author_section():
    """BMW's AWS post is 300K characters with the bios after 250K; only the first 12K was read."""
    text = "Intro about agents. " * 20_000 + "About the authors Jane Roe drives Agentic Software Development." \
        + " Footer." * 5_000
    cut = signals.page_for_people(text)
    assert "Jane Roe drives Agentic Software Development" in cut and cut.startswith("Intro about agents.")
    assert len(cut) < signals.PEOPLE_HEAD_CHARS + signals.PEOPLE_TAIL_CHARS + 20
    assert signals.page_for_people("short page") == "short page"


# ---------- 4. the evaluator runs developer tools ----------

@pytest.fixture
def acme(monkeypatch):
    from test_contacts import person
    monkeypatch.setenv("SUMBLE_API_KEY", "k")
    monkeypatch.setattr(sumble, "org", lambda d: {"id": 1, "name": "Acme", "hq": None})
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [person(1, "Sam", "CTO", "CXO")])
    monkeypatch.setattr(contacts, "named_leaders", lambda *a: [])
    monkeypatch.setattr(sumble, "related", lambda pid, d: [])
    return person


def test_ai_product_team_isnt_the_evaluator(acme, monkeypatch):
    """Brex: the lead of the customer-facing AI assistant team was named evaluator because the
    team's posts name Claude Code."""
    monkeypatch.setattr(sumble, "teams_using", lambda org, slug, limit=3: [{"team_id": 5, "name": "AI Engineering"}])
    monkeypatch.setattr(sumble, "team_people", lambda t, n: [acme(9, "Akhil", "AI Engineering Manager", "Manager")])
    found = contacts.run(Account(query="acme.com", domain="acme.com"), None, [], AITools(tools=["Claude Code"]))
    assert not any(c.role_in_deal.startswith("Technical") for c in found)
    assert any("no AI or developer-experience team" in x for x in contacts.coverage())


def test_developer_productivity_team_lead_is_the_evaluator(acme, monkeypatch):
    monkeypatch.setattr(sumble, "teams_using", lambda org, slug, limit=3: [
        {"team_id": 5, "name": "Developer Productivity"}])
    monkeypatch.setattr(sumble, "team_people", lambda t, n: [acme(9, "Dee", "Engineering Manager, DevEx", "Manager")])
    found = contacts.run(Account(query="acme.com", domain="acme.com"), None, [], AITools(tools=["Claude Code"]))
    assert [c.name for c in found if c.role_in_deal == "Technical evaluator"] == ["Dee"]


def test_product_title_on_a_tools_team_isnt_the_evaluator(acme, monkeypatch):
    monkeypatch.setattr(sumble, "teams_using", lambda org, slug, limit=3: [{"team_id": 5, "name": "Developer Tools"}])
    monkeypatch.setattr(sumble, "team_people", lambda t, n: [acme(9, "Pam", "Senior Product Manager", "Manager")])
    found = contacts.run(Account(query="acme.com", domain="acme.com"), None, [], AITools(tools=["Claude Code"]))
    assert not any(c.role_in_deal.startswith("Technical") for c in found)
    assert any("works on the product" in x for x in contacts.coverage())


# ---------- 10. direct reports: drafted executives, software titles ----------

def test_direct_reports_skip_non_software_titles(acme, monkeypatch):
    monkeypatch.setattr(sumble, "teams_using", lambda *a, **k: [])
    monkeypatch.setattr(sumble, "related", lambda pid, d: [] if d == "managers" else [
        acme(20, "Volt", "VP High-Voltage Battery Planning", "VP", confidence=0.9),
        acme(21, "Ari", "Head of Enterprise Architecture", "Director", confidence=0.9)])
    found = {c.name for c in contacts.run(Account(query="acme.com", domain="acme.com"), None, [])}
    assert "Ari" in found and "Volt" not in found


def test_named_cio_takes_a_draft_slot_for_direct_reports(acme, monkeypatch):
    """BMW: reports were fetched for the head of R&D China, who wasn't drafted, while the CIO from
    the news was."""
    monkeypatch.setattr(sumble, "executives", lambda org, n, country=None: [
        acme(1, "Sat", "CTO | Head of Enterprise Architecture", "CXO"), acme(2, "Rob", "SVP R&D China", "SVP")])
    cio = Contact(name="Frank Dorn", title="CIO and Senior Vice President Group IT", role_in_deal="Economic buyer",
                  confidence=Confidence.medium)
    monkeypatch.setattr(contacts, "named_leaders", lambda *a: [cio])
    monkeypatch.setattr(sumble, "teams_using", lambda *a, **k: [])
    asked = []
    monkeypatch.setattr(sumble, "related", lambda pid, d: asked.append(pid) or [] if d == "direct_reports" else [])
    contacts.run(Account(query="acme.com", domain="acme.com"), None, [])
    assert asked == [1]  # Sat; the CIO has no Sumble id; Rob isn't in the first two


# ---------- 6. drafts keep to the brief and to the stories ----------

def test_draft_crediting_a_customer_title_is_flagged():
    from account_research.stages import messaging
    assert messaging.story_credits("Wayfair's CTO put it on a database migration last year.")
    assert not messaging.story_credits("Wayfair used Devin on a database migration.")
    assert not messaging.story_credits("Your CTO asked about migrations.")  # no customer named


def test_dont_say_breaches_are_checked_and_must_be_in_the_draft(monkeypatch):
    from account_research.stages import messaging
    d = messaging.Draft(email_subject="s", email_body="Hi. While R&D spend comes down, teams still ship.",
                        linkedin_body="Hi.", signals_used=[1], customer_story="")
    seen = []
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: seen.append(prompt) or messaging._Breaches(
        breaches=["R&D spend comes down", "an invented phrase"]))
    out = messaging.dont_say_breaches(d, ["Don't mention cost cuts"])
    assert out == ['Breaks the brief\'s don\'t-say list: "R&D spend comes down".']
    assert "Don't mention cost cuts" in seen[0]
    assert messaging.dont_say_breaches(d, []) == [] and len(seen) == 1  # no list, no call


# ---------- 7 and 8. what a signal may claim ----------

def test_quotes_must_be_whole_sentences():
    assert not signals.full_sentence("coding assistants to automatically fix recurring IT issues")
    assert signals.full_sentence("BMW uses coding assistants to automatically fix recurring IT issues.")
    assert not signals.full_sentence("We use Tailwind.")  # too short to stand alone


def test_numbers_in_a_claim_need_a_quote():
    ev = [Evidence(quote="About 15,000 Linux and Windows servers are monitored.", url="u", kind="news")]
    assert signals.unsupported_numbers("BMW runs 15,000 servers and a 30-year-old system", ev) == ["30"]


def test_undated_sources_are_marked_and_treated_as_old():
    from account_research.stages import brief, messaging
    e = Evidence(quote="We ran dozens of gRPC migrations with our agents.", url="u", kind="company_blog")
    assert "undated" in report._age_flag(e, date(2026, 12, 15))
    assert "undated" in brief._when(None, date(2026, 12, 15))
    assert "undated" in messaging._age(e, date(2026, 12, 15))
    job = Evidence(quote="q", url="u", kind="job_post")
    assert report._age_flag(job, date(2026, 12, 15)) == ""  # open job posts are current


def test_work_the_sources_call_done_is_left_out(monkeypatch):
    finding = signals.Finding(Evidence(quote="We upgraded 180 services to Micronaut 4 in a month.",
                                       url="https://brex.example/eng", kind="company_blog", published="2026-11-01"),
                              "Micronaut upgrade")
    drafts = [signals.SignalDraft(claim="Brex upgraded 180 services", why_it_matters="w", use_case=UseCase.migration,
                                  finding_ids=["F1"], names_specific_work=True, owner_role="", status="done"),
              signals.SignalDraft(claim="Brex is moving to Tailwind", why_it_matters="w", use_case=UseCase.migration,
                                  finding_ids=["F1"], names_specific_work=True, owner_role="", status="under_way")]
    monkeypatch.setattr(llm, "structured", lambda *a, **k: signals.SignalDrafts(signals=drafts))
    kept, reserve, dropped = signals.combine(Account(query="brex.com", domain="brex.com"), [finding],
                                             date(2026, 12, 15))
    assert [s.status for s in kept + reserve] == ["under_way"]
    assert any("Already done" in x for x in dropped)


# ---------- 9. AI code review, found anywhere on a page about them ----------

def test_code_review_tool_on_an_unquoted_page_is_found():
    from account_research import ai_tools
    page = ("BMW Group modernises its IT. Since August, CodeRabbit reviews software changes at BMW before they "
            "are merged. Other news follows.")
    other = "Acme Corp uses CodeRabbit for code review."  # not about BMW
    items = ai_tools.page_items({"https://news.example/bmw": page, "https://news.example/acme": other,
                                 "https://devin.ai/customers/bmw": page}, ["BMW", "bmw"])
    assert [i.url for i in items] == ["https://news.example/bmw"]
    t = ai_tools.scan(items)
    assert t.tools == ["CodeRabbit"] and "reviews software changes" in t.evidence[0].quote
    assert not ai_tools.scan([Evidence(quote="The graphite brake pads ship in May.", url="u")]).tools


def test_no_tools_found_is_said_not_hidden():
    md = report.to_markdown(AccountReport(account=BMW, run_id="r", ai_tools=AITools()))
    assert "None named in their job posts or the pages read" in md


# ---------- after the fresh-clone run ----------

def test_credit_cap_is_never_crossed(monkeypatch):
    """A fresh brex.com run spent 90 of 80 credits: the check ran at 74, then a people lookup
    cost 16."""
    monkeypatch.setenv("SUMBLE_MAX_CREDITS", "80")
    sumble.reset_budget()
    calls = []
    monkeypatch.setattr(sumble, "_live", lambda path, body: calls.append(path) or {"credits_used": 16})
    for i in range(10):
        try:
            sumble.request("/people", {"i": i})
        except sumble.SumbleError as e:
            assert "limit of 80" in str(e)
            break
    assert sumble.spent() == 80 and len(calls) == 5  # 5 x 16 = 80; a 6th could reach 96
    sumble.reset_budget()
    monkeypatch.setattr(sumble, "_live", lambda path, body: {"credits_used": 30})
    sumble.request("/teams", {"x": 1})  # costs more than the estimate: the estimate rises
    assert sumble.cost_estimate("/teams") == 30


def test_person_without_a_title_on_the_page_gets_what_the_page_shows(monkeypatch):
    """Fresh-clone run: Brex's post lists "Contributors: A, B, C" with no titles; the people showed
    as "Bo Park ()"."""
    page = "How we built our agents. Contributors: Ann Lee, Bo Park, Cy Diaz"
    monkeypatch.setattr(llm, "structured", lambda *a, **k: signals._People(people=[
        signals._Person(name="Ann Lee", title="", quote="Contributors: Ann Lee, Bo Park, Cy Diaz", page="P1",
                        tie="works_on")]))
    s = _signal()
    signals.people_on_pages(BMW, [s], {s.evidence[0].url: page})
    assert s.people[0].title == "Contributor, title not stated"  # shown as "Name (title)": no nested brackets


def test_data_science_team_doesnt_own_a_software_migration(acme, monkeypatch):
    """Fresh-clone Brex run: the Head of Data and three data scientists became owners of a Kotlin
    framework migration, matched by technology."""
    mig = Signal(claim="Acme is moving 500 Kotlin services to Micronaut 4", why_it_matters="w",
                 use_case=UseCase.migration, evidence=[Evidence(quote="We use Micronaut and Kotlin.", url="u",
                                                                kind="job_post")])
    monkeypatch.setattr(contacts, "_techs", lambda top: {1: ["kotlin"]})
    monkeypatch.setattr(sumble, "teams_using", lambda org, slug, limit=3: [{"team_id": 5, "name": "Data Science"}])
    monkeypatch.setattr(sumble, "team_people", lambda t, n: [acme(9, "Dee", "Head of Data", "Director")])
    found = contacts.run(Account(query="acme.com", domain="acme.com"), None, [mig])
    assert not any(c.name == "Dee" for c in found)

    monkeypatch.setattr(sumble, "teams_using", lambda org, slug, limit=3: [{"team_id": 6, "name": "Platform"}])
    found = contacts.run(Account(query="acme.com", domain="acme.com"), None, [mig])
    assert not any(c.name == "Dee" for c in found)  # a data leader on a neutral team name
    assert any("a data role" in x for x in contacts.coverage())


def test_direct_reports_come_before_the_signal_team_search(acme, monkeypatch):
    """Sample brex.com run: the signal-team search used the credits, 3 of 5 signals found no team,
    and the cap stopped the run before any direct report was looked up."""
    mig = Signal(claim="Acme is moving its services to Micronaut 4", why_it_matters="w", use_case=UseCase.migration,
                 evidence=[Evidence(quote="We use Micronaut and Kotlin.", url="u", kind="job_post")])
    order = []
    monkeypatch.setattr(contacts, "_techs", lambda top: {1: ["kotlin"]})
    monkeypatch.setattr(sumble, "related", lambda pid, d: order.append(d) or [])
    monkeypatch.setattr(sumble, "teams_using", lambda *a, **k: order.append("signal teams") or [])
    contacts.run(Account(query="acme.com", domain="acme.com"), None, [mig])
    assert "direct_reports" in order and order.index("direct_reports") < order.index("signal teams")

