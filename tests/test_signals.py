"""The signals stage end to end against a simulated company. Only the network is faked."""

import dataclasses
import html
from datetime import date, timedelta

import httpx
import pytest
from typer.testing import CliRunner

from account_research import ai_tools, cli, evidence, http, llm
from account_research.config import get_settings, set_settings
from account_research.models import Account, AIStance, Confidence, Evidence, UseCase
from account_research.sources import jobs
from account_research.stages import signals

RECENT = (date.today() - timedelta(days=30)).isoformat()
MIGRATION = "You will lead our move from a legacy Oracle billing monolith to Kotlin services."
BLOG = "Our Oracle billing monolith still handles every invoice, and we are moving it piece by piece."
TOOLS = "Use AI-assisted development tools (e.g., Claude Code, Cursor, Devin) daily."


def gh_job(i, title, text, dept="Engineering"):
    return {"id": i, "title": title, "absolute_url": f"https://careers.acmetab.com/jobs?gh_jid={i}",
            "first_published": RECENT + "T10:00:00-04:00", "location": {"name": "Boston"},
            "departments": [{"name": dept}], "content": html.escape(f"<p>{text}</p>")}


BOARD = {"jobs": [
    gh_job(1, "Staff Engineer, Billing", f"<b>About</b></p><p>{MIGRATION}"),
    gh_job(2, "Full Stack Engineer", TOOLS),
    gh_job(3, "Full Stack Engineer", TOOLS),  # same role, another city
    gh_job(4, "Account Executive", "Sell things.", "Sales"),
    gh_job(5, "Sales Engineer", "Demo things.", "Sales"),
]}


@pytest.fixture
def company(monkeypatch):
    def handler(req):
        if str(req.url).startswith("https://boards-api.greenhouse.io/v1/boards/acme/jobs"):
            return httpx.Response(200, json=BOARD)
        return httpx.Response(404)

    monkeypatch.setattr(http, "_client", httpx.Client(transport=httpx.MockTransport(handler)))

    def structured(prompt, schema, *, system=None, **kw):
        from account_research import cache

        def call():
            if schema.__name__ == "_People":
                return schema(people=[]).model_dump(mode="json")
            if schema.__name__ == "Brief":
                return schema(angle={"text": "Expand Devin", "signals": [1, 9]},
                              why_now={"text": "Billing moves now", "signals": [1]}, lead_with=7,
                              who=["Director, Billing [1]"], dont_say=["Severance"],
                              names=[{"number": 1, "name": "Oracle billing exit"}]).model_dump(mode="json")
            if schema is signals.PostQuotes:
                return schema(findings=[
                    {"post_id": "1", "quote": MIGRATION, "summary": "Billing migration"},
                    {"post_id": "1", "quote": "We have forty thousand failing tests today.", "summary": "Invented"},
                ]).model_dump(mode="json")
            return schema(signals=[
                {"claim": "Billing is moving off Oracle", "why_it_matters": "w", "use_case": "migration",
                 "finding_ids": ["F1", "F2"], "names_specific_work": True, "owner_role": "Director, Billing"},
                {"claim": "Cites nothing real", "why_it_matters": "w", "use_case": "testing",
                 "finding_ids": ["F99"], "names_specific_work": True, "owner_role": ""},
            ]).model_dump(mode="json")

        return schema.model_validate(cache.cached("fake", [prompt, schema.__name__], call))

    def agent(prompt, *, system, tools=(), documents=None, **kw):
        from account_research import cache

        def call():
            documents["https://eng.acmetab.com/billing"] = f"Intro.\n{BLOG}\nMore."
            record = {t.name: t.fn for t in tools}["record_finding"]
            with pytest.raises(ValueError):
                record(quote="Nobody ever wrote this sentence anywhere.", summary="", kind="news")
            good = {"quote": BLOG, "summary": "Oracle", "kind": "company_blog", "published": RECENT}
            return {"text": "", "documents": documents,
                    "calls": [{"name": "record_finding", "input": good, "output": record(**good)}]}

        out = cache.cached("fake", [prompt, system], call)
        documents.update(out["documents"])
        return llm.AgentResult(**out)

    monkeypatch.setattr(llm, "structured", structured)
    monkeypatch.setattr(llm, "agent", agent)


ACME = Account(query="acmetab.com", domain="acmetab.com")


def test_full_stage(company):
    r = signals.run(ACME, None)
    assert [s.claim for s in r.signals] == ["Billing is moving off Oracle"]
    s = r.signals[0]
    assert s.strength == Confidence.high and s.use_case == UseCase.migration
    assert {e.kind for e in s.evidence} == {"job_post", "company_blog"}
    assert r.ai_tools.stance == AIStance.devin_present
    assert r.ai_tools.evidence[0].quote == TOOLS.rstrip(".") + "."
    assert "read 2 distinct engineering roles out of 5" in r.coverage[0]
    assert any("forty thousand" in d for d in r.dropped)


def test_cli_then_replay_offline_gives_the_same_report(company, monkeypatch):
    live = CliRunner().invoke(cli.app, ["signals", "acmetab.com"])
    assert live.exit_code == 0, live.output
    assert "Don't introduce Devin" in " ".join(live.output.split())
    text = " ".join(live.output.split())
    # The brief leads the report; signal numbers the model made up are corrected or removed.
    # Reps see signal names, never numbers or bracketed references.
    assert "Lead with: Oracle billing exit. Billing is moving off Oracle" in text
    assert "Oracle billing exit" in text and "(signal 1)" not in text
    assert "Director, Billing" in text and "[1]" not in text

    def offline(*a, **k):
        raise AssertionError("network used in replay")

    monkeypatch.setattr(http, "client", offline)
    replay = CliRunner().invoke(cli.app, ["--replay", "signals", "acmetab.com"])
    assert replay.exit_code == 0, replay.output

    def body(out):
        return [x for x in out.splitlines() if x.strip() and "Run " not in x and "Saved" not in x
                and "/runs/" not in x and "report.md" not in x]

    assert body(live.output) == body(replay.output)


def test_blind_mode_hides_devin_from_posts(company):
    set_settings(dataclasses.replace(get_settings(), blind=True))
    r = signals.run(ACME, None)
    assert "Devin" not in r.model_dump_json()


def test_one_source_failing_is_reported(company, monkeypatch):
    monkeypatch.setattr(jobs, "find_board", lambda a: (_ for _ in ()).throw(httpx.ConnectError("down")))
    r = signals.run(ACME, None)
    assert any("Job posts: FAILED" in c for c in r.coverage)


def test_unrelated_board_is_rejected():
    other = [jobs.Job("1", "Engineer", "", "", "https://jobs.lever.co/acme/1", None, "We sell boats.")]
    assert jobs._owned(other, ACME) is None


def test_slug_guesses():
    assert jobs.guess_slugs(Account(query="toasttab.com", domain="toasttab.com")) == ["toasttab", "toast"]
    assert jobs.guess_slugs(Account(query="nubank.com.br", domain="nubank.com.br"))[0] == "nubank"


def test_quotes_survive_markup_but_not_edits():
    page = "We\u2019re moving\n off  <b>Oracle</b> billing this year."
    assert evidence.quote_in("We're moving off Oracle billing", page.replace("<b>", "").replace("</b>", ""))
    assert not evidence.quote_in("We finished moving off Oracle billing", page)
    assert not evidence.quote_in("moving", page)


@pytest.mark.parametrize("text,stance", [
    ("Move the cursor and write a database Cursor.", AIStance.none_found),
    ("Ask Devin Smith, our recruiter, about the role.", AIStance.none_found),
    ("Daily use of AI coding assistants such as Cursor.", AIStance.competitor),
    (TOOLS, AIStance.devin_present),
])
def test_ai_tools_need_context(text, stance):
    assert ai_tools.scan([Evidence(quote=text, url="u")]).stance == stance


def test_weak_signal_dropped_unless_corroborated():
    d = signals.SignalDraft(claim="c", why_it_matters="", use_case="testing", finding_ids=[],
                            names_specific_work=False, owner_role="")
    old = [Evidence(quote="q", url=f"https://n.com/{i}", kind="news", published="2020-01-01") for i in (1, 2)]
    assert signals._strength(d, old[:1], date.today()) is None
    assert signals._strength(d, old, date.today()) == Confidence.medium
