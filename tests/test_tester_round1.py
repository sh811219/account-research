"""Fixes for the first tester round (findings 2-6 in the testing notes)."""

from datetime import date

from account_research import knowledge, llm, serve
from account_research.ai_tools import KNOWN, UNCONFIRMED, pitch, scan
from account_research.cli import _account
from account_research.models import (AIStance, AITools, Brief, BriefPoint, Confidence, Evidence, Signal,
                                     UseCase, clean_domain)
from account_research.sources.jobs import section_of
from account_research.stages import brief as brief_stage
from account_research.stages import messaging
from account_research.stages.signals import requirement_led


# ---------- 2. one account however the address is typed ----------

def test_every_spelling_of_a_domain_is_the_same_account():
    for typed in ("toasttab.com", "https://www.ToastTab.com/about", "WWW.toasttab.com", "http://toasttab.com/?x=1",
                  "  www.toasttab.com/careers#jobs "):
        assert clean_domain(typed) == "toasttab.com"
        assert _account(typed).query == "toasttab.com" == _account(typed).domain
    assert _account("Toast").name == "Toast" and _account("Toast").domain is None


# ---------- 3. a rejected address doesn't silently switch to a paid run ----------

def test_rejected_input_keeps_what_was_entered():
    page = serve.home("Enter a company domain like toasttab.com.",
                      {"account": "toasttab,com", "replay": True}).decode()
    assert 'value="toasttab,com"' in page and 'id="replay" name="replay" checked' in page
    assert "Replay research and drafts</button>" in page
    assert "Run live (costs credits)</button>" in serve.home().decode()


# ---------- 4. three states for Devin ----------

COGNITION_BLOG = Evidence(quote="Mercedes-Benz is doubling down on its strategic partnership with Cognition "
                                "by deploying Devin across R&D.", url="https://cognition.com/blog/mercedes",
                          kind="company_blog", title="Mercedes-Benz and Cognition")
JOB_ONLY = Evidence(quote="Use AI-assisted development tools (e.g., Claude Code, Cursor, Devin) daily.",
                    url="https://careers.toasttab.com/jobs?gh_jid=1", kind="job_post", title="Engineer")


def test_devin_state_comes_from_where_it_is_named():
    assert scan([COGNITION_BLOG, JOB_ONLY]).devin_use == "announced"
    toast = scan([JOB_ONLY])
    assert toast.devin_use == "job_post" and toast.stance == AIStance.devin_present
    assert scan([Evidence(quote="We use AI tools like Cursor daily.", url="u", kind="job_post")]).devin_use == "none"
    assert pitch(scan([COGNITION_BLOG])) == KNOWN
    assert pitch(toast) == UNCONFIRMED and pitch(toast, devin_customer=True) == KNOWN
    assert "pitch expansion" not in UNCONFIRMED  # Toast's report no longer says both


def test_drafts_get_instructions_for_their_state():
    announced = scan([COGNITION_BLOG])
    block = messaging._tools_block(announced, False, False, buyer=True)
    assert "already work with Cognition" in block and "never introduce Devin" in block
    assert "first two sentences" in block and "Devin" in block.split("they use:")[1].split(".")[0]
    job = messaging._tools_block(scan([JOB_ONLY]), False, True)
    assert "nothing confirms they use it" in job and "Devin" not in job.split("they use:")[1].split(".")[0]


def _draft(body):
    return messaging.Draft(email_subject="s", email_body=body, linkedin_body="Hi.", signals_used=[1],
                           customer_story="")


def test_checks_flag_explaining_devin_and_missing_relationship():
    explains = _draft("Hi.\nDevin is an autonomous AI software engineer that writes the tests.\nWorth a chat?")
    for state in ("announced", "job_post"):
        assert any("Explains Devin" in p for p in messaging.checks(explains, "", [], devin_use=state))
    assert not any("Explains Devin" in p for p in messaging.checks(explains, "", [], devin_use="none"))
    silent = _draft("Hi.\nYour data center exit has a long tail of applications.\nWorth a chat?")
    assert any("existing work with Cognition" in p for p in
               messaging.checks(silent, "", [], devin_use="announced", role="Economic buyer"))
    warm = _draft("Hi.\nSince the Cognition rollout in R&D, the next step is the data center tail.\nWorth a chat?")
    assert not any("existing work" in p for p in
                   messaging.checks(warm, "", [], devin_use="announced", role="Economic buyer"))


# ---------- 5. partners come from positioning.md ----------

def test_partners_are_read_from_positioning_and_never_framed_as_rivals(monkeypatch):
    monkeypatch.setattr(knowledge, "load", lambda name: "## Partners\nRule.\n- **Acme Migrate**: partner.\n"
                                                        "- **Beta Cloud**: partner.\n\n## Pricing\n- **Not one**: x")
    assert knowledge.partners() == ["Acme Migrate", "Beta Cloud"]
    assert "Acme Migrate, Beta Cloud" in knowledge.partners_rule()
    assert knowledge.against_partner("Devin works fine.\nIt gives the rep a case against Acme Migrate.")
    assert knowledge.against_partner("Devin runs alongside Beta Cloud for the long tail.") is None
    d = _draft("Hi.\nDevin is a cheaper alternative to Acme Migrate.\nWorth a chat?")
    assert any("Cognition partner" in p for p in messaging.checks(d, "", []))


def test_the_live_positioning_file_lists_partners():
    assert len(knowledge.partners()) >= 3  # the list the code reads isn't empty or misformatted


# ---------- 6. job requirements aren't work under way ----------

POST = """About the team
We are migrating our data platform to Apache Iceberg.
What you'll do
Design self-service golden paths.
Do you have the right ingredients*? (Requirements)
8+ years of professional software engineering experience.
Strong experience with dependency management at scale, including managing software migrations across hundreds of services."""


def test_section_of_a_quote_in_a_job_post():
    assert section_of(POST, "Strong experience with dependency management at scale") == "requirements"
    assert section_of(POST, "We are migrating our data platform to Apache Iceberg.") == ""
    assert section_of(POST, "Design self-service golden paths.") == ""
    assert section_of(POST, "not in the post") == ""


def _ev(quote, section=""):
    return Evidence(quote=quote, url="u", kind="job_post", title="t", section=section)


REQ = Signal(claim="DevEx wants someone who has run migrations", why_it_matters="w", use_case=UseCase.migration,
             strength=Confidence.high, evidence=[_ev("a", "requirements"), _ev("b", "requirements"), _ev("c")])
WORK = Signal(claim="Data Platform is moving to Iceberg", why_it_matters="w", use_case=UseCase.data_migration,
              strength=Confidence.high, evidence=[_ev("We are migrating to Iceberg.")])


def test_requirement_led_signals_cant_lead_the_brief(monkeypatch):
    assert requirement_led(REQ) and not requirement_led(WORK)
    assert not requirement_led(REQ.model_copy(update={"evidence": REQ.evidence + [_ev("d"), _ev("e")]}))
    seen = []
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: seen.append(prompt) or Brief(
        angle=BriefPoint(text="a"), why_now=BriefPoint(text="w"), lead_with=1))
    b = brief_stage.run(_account("toasttab.com"), [REQ, WORK], [], AITools(), today=date(2026, 12, 16))
    assert b.lead_with == 2
    assert "listed as a job requirement, not work under way" in seen[0]


def test_combine_caps_requirement_led_signals(monkeypatch):
    from account_research.stages import signals as sig
    findings = [sig.Finding(_ev(f"Requirement {i} about migrations across hundreds of services.", "requirements"),
                            "s") for i in range(2)]
    findings.append(sig.Finding(_ev("We contribute to the AI developer workflows here."), "s"))
    draft = sig.SignalDraft(claim="DevEx wants migration experience", why_it_matters="It gives the rep a "
                            "case against AWS Transform.", use_case=UseCase.migration, finding_ids=["F1", "F2", "F3"],
                            owner_role="Director", names_specific_work=True)
    seen = []
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: seen.append((prompt, kw)) or
                        sig.SignalDrafts(signals=[draft]))
    monkeypatch.setattr(sig, "_strength", lambda d, ev, today: Confidence.high)
    kept, _, _ = sig.combine(_account("toasttab.com"), findings, date(2026, 12, 16))
    s = kept[0]
    assert s.strength == Confidence.medium and "mostly from job requirements, not described work" in s.reasons
    assert 'section="requirements"' in seen[0][0] and "<partners>" in seen[0][1]["system"]
    assert any("against a Cognition partner" in r for r in s.reasons)  # finding 5, from the live list


# ---------- round 1, findings 7-9 ----------

def test_leaders_named_in_quotes_join_the_buying_center(monkeypatch):
    """7: Mercedes' new CIO was in the research but not the buying center."""
    from account_research.stages import contacts, research
    news = Evidence(quote="Jonas Example takes over as CIO of Mercedes-Benz on 1 October.", url="https://news.example/cio",
                    title="New CIO", kind="news", published="2026-09-20")
    profile = research.CompanyProfile(evidence=[news])
    monkeypatch.setattr(llm, "structured", lambda prompt, schema, **kw: contacts._NamedList(people=[
        contacts._Named(name="Jonas Example", title="CIO", quote_id="Q1"),
        contacts._Named(name="Made Up", title="CTO", quote_id="Q1"),            # not in the quote
        contacts._Named(name="Sam Known", title="CTO", quote_id="Q1"),          # already listed... not in quote either
        contacts._Named(name="Mercedes-Benz", title="Head of Marketing", quote_id="Q1")]))  # not engineering
    found = contacts.named_leaders([], profile, ["Sam Known"])
    assert [(c.name, c.role_in_deal) for c in found] == [("Jonas Example", "Economic buyer")]
    assert "New CIO" in found[0].note and found[0].sources[0].url == "https://news.example/cio"
    assert contacts.named_leaders([], None, []) == []  # no quotes, no call


def test_business_unit_and_company_name_in_titles():
    """8: "CTO Mercedes-Benz Mobility" matched other units' signals through the company's name."""
    from account_research.stages import contacts
    acct = _account("mercedes-benz.com")
    cw = contacts.company_words(acct, {"name": "Mercedes-Benz Group AG"})
    assert contacts.business_unit("CTO Mercedes-Benz Mobility", cw) == "Mobility"
    assert contacts.business_unit("Chief Technology Officer", cw) is None
    assert contacts.business_unit("Chief Information Officer, Mercedes-Benz Group AG", cw) is None


def test_unit_executives_get_their_units_example_or_none(monkeypatch):
    from test_messaging import contact, fake
    sim = Signal(claim="MBRDI simulation team in Bangalore wants AI-written tests", why_it_matters="w",
                 use_case=UseCase.testing, evidence=[_ev("Write unit tests with AI.")])
    lease = Signal(claim="Mobility leasing platform is moving off its legacy contract system", why_it_matters="w",
                   use_case=UseCase.migration, evidence=[_ev("Mobility contracts move to the new platform.")])
    seen = []
    fake(monkeypatch, seen=seen)
    mob = contact("Carmen", "Economic buyer", unit="Mobility")
    messaging.run(None, [sim, lease], [mob], None, today=date(2026, 12, 16))
    assert "leasing platform" in seen[0] and "simulation" not in seen[0]
    seen.clear()
    messaging.run(None, [sim], [contact("Carmen", "Economic buyer", unit="Mobility")], None, today=date(2026, 12, 16))
    assert "None this wave" in seen[0]


def test_draft_label_is_the_signal_it_uses(monkeypatch):
    """8: the data center email was labelled "Cognition partnership and rivals"."""
    from test_messaging import contact, fake
    dc = Signal(claim="A Bengaluru program manager will lead the data center exit", why_it_matters="w",
                use_case=UseCase.migration, evidence=[_ev("Lead the data center exit.")])
    partner = Signal(claim="Cognition partnership deepens while rival tools compete", why_it_matters="w",
                     use_case=UseCase.throughput, evidence=[_ev("Strategic partnership with Cognition.")])
    fake(monkeypatch, body="Hi.\nYour data center exit has a long tail of applications.\nWorth 20 minutes?")
    msgs = messaging.run(None, [dc, partner], [contact("Marta", "Economic buyer")],
                         Brief(angle=BriefPoint(text="a"), why_now=BriefPoint(text="w", signals=[2]), lead_with=1),
                         today=date(2026, 12, 16))
    assert msgs[0].signals_used == []  # offered signal 2 as the example, but the email doesn't use it


def test_cognition_pages_are_vendor_not_first_party():
    """9: cognition.com's post about Mercedes counted as Mercedes' own words."""
    from account_research.ai_tools import is_vendor
    assert is_vendor("https://cognition.com/blog/mercedes-benz-cognition") and is_vendor("https://www.devin.ai/x")
    assert not is_vendor("https://group.mercedes-benz.com/cognition") and not is_vendor("https://notcognition.com/")
    assert "never as news you read" in messaging._signals_block(
        [Signal(claim="c", why_it_matters="w", use_case=UseCase.migration,
                evidence=[Evidence(quote="q", url="https://cognition.com/b", kind="vendor")])], [1], None)


def test_company_describing_its_own_work_is_never_a_requirement():
    """Round 2, finding 5: Brex's "We're moving from Emotion to Tailwind." sat under "Nice to
    have", was labelled a requirement, and the brief told the rep not to say it."""
    post = ("About the team\nWe build Brex's design system.\nNice to have\n"
            "Experience with Tailwind or CSS-in-JS libraries.\nWe're moving from Emotion to Tailwind.\n"
            "Claude Code and Cursor are part of how we work every day.")
    assert section_of(post, "We're moving from Emotion to Tailwind.") == ""
    assert section_of(post, "Experience with Tailwind or CSS-in-JS libraries.") == "requirements"
