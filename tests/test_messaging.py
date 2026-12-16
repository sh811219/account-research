"""Message drafting: who gets a draft, what the model sees, and the checks code runs."""

from datetime import date

from account_research import llm, report
from account_research.models import (Account, AccountReport, AIStance, AITools, BriefPoint, Brief,
                                     Confidence, Contact, Evidence, Signal, UseCase)
from account_research.stages import messaging

LAKEHOUSE = Signal(claim="Data Platform is moving legacy ETL to Iceberg", why_it_matters="w",
                   use_case=UseCase.data_migration, evidence=[Evidence(
                       quote="We are migrating legacy ETL to Apache Iceberg.", url="u", kind="job_post",
                       title="Staff Engineer - Data Platform", published="2026-07-30")])
TIMEKEEPING = Signal(claim="Timekeeping is modernizing", why_it_matters="w", use_case=UseCase.migration,
                     evidence=[Evidence(quote="We are modernizing.", url="u", kind="job_post",
                                        title="Senior Software Engineer-Timekeeping")])
UPGRADES = Signal(claim="DevEx runs dependency upgrades across hundreds of services", why_it_matters="w",
                  use_case=UseCase.migration, evidence=[Evidence(
                      quote="Managing dependency upgrades across hundreds of services.", url="u",
                      kind="job_post", title="Engineer, Developer Experience")])
BRIEF = Brief(angle=BriefPoint(text="Expand"), why_now=BriefPoint(text="Timekeeping and Data Platform"),
              lead_with=1, dont_say=["Don't call their agents \"toy projects\"."])


def contact(name, role, signals=(), conf=Confidence.medium, **kw):
    return Contact(name=name, title="t", role_in_deal=role, signals=list(signals), confidence=conf, **kw)


def fake(monkeypatch, body="Hi.\nNubank reported ~8-12x efficiency (devin.ai/customers/nubank).",
         linkedin="Hi.", story="Nubank: ETL migration", seen=None):
    def structured(prompt, schema, *, system=None, **kw):
        if schema is messaging._Breaches:
            return schema(breaches=[])
        if seen is not None:
            seen.append(prompt)
        return messaging.Draft(email_subject="s", email_body=body, linkedin_body=linkedin,
                               signals_used=[1, 7], customer_story=story)
    monkeypatch.setattr(llm, "structured", structured)


def test_one_person_per_signal_and_the_rest_wait():
    people = [contact("Vee", "Economic buyer"), contact("Pia", "Economic buyer", [1]),
              contact("Ray", "Economic buyer"), contact("Eve", "Technical evaluator"),
              contact("Cam", "Champion", [1]), contact("Lo", "Champion", [3], Confidence.low),
              contact("Tom", "Champion", [2]), contact("Ted", "Team member", [1])]
    targets, later = messaging.plan(people, [LAKEHOUSE, TIMEKEEPING, UPGRADES], skip={2})
    # Cam beats Pia on signal 1 (a tie goes to the champion), so Pia waits. Lo is a
    # low-confidence champion: they wait and signal 3 has no owner this wave. Signal 2 was
    # rejected. Vee and Ray get company-level messages (two executives at most). Team members
    # never get drafts.
    assert [(c.name, s) for c, s in targets] == [("Vee", []), ("Ray", []), ("Eve", []), ("Cam", [1])]
    assert any(x.startswith("Pia") and "Cam gets it" in x for x in later)
    # Round 2, finding 11: one line per signal, by title, with who might own it.
    line = [x for x in later if "Lo (" in x]
    assert len(line) == 1 and line[0].startswith(f"\u201c{messaging.signal_title(UPGRADES)}\u201d: possibly Lo")
    assert "Signal 3" not in " ".join(later)
    assert not any(x.startswith(("Ted", "Tom")) for x in later)


def test_an_executive_without_a_signal_gets_the_company_why_now(monkeypatch):
    people = [contact("Vee", "Economic buyer"), contact("Cam", "Champion", [1])]
    targets, _ = messaging.plan(people, [LAKEHOUSE, UPGRADES], skip=set())
    assert [(c.name, s) for c, s in targets] == [("Vee", []), ("Cam", [1])]
    seen = []
    fake(monkeypatch, seen=seen)
    brief = BRIEF.model_copy(update={"why_now": BriefPoint(text="R&D is scaling AI tools", signals=[2])})
    messaging.run(None, [LAKEHOUSE, UPGRADES], people, brief)
    assert "<example_signals>" in seen[0] and "dependency upgrades" in seen[0] and "Why now: R&D" in seen[0]


def test_routing_tool_lists_and_repeated_ideas_are_flagged(monkeypatch):
    fake(monkeypatch, story="", body="Hi.\nDoes the ETL work sit with you? It runs beside Claude Code and "
         "Cursor, and every PR goes to your engineers to review. Worth 15 minutes?")
    people = [contact("Vee", "Economic buyer", [1], Confidence.high), contact("Eve", "Technical evaluator",
                                                                             conf=Confidence.low)]
    d = messaging.run(None, [LAKEHOUSE], people, BRIEF)
    vee, eve = d[0].checks, d[2].checks
    assert any("Asks them to route" in x for x in vee) and not any("route" in x for x in eve)
    assert any("Lists their AI tools" in x for x in vee)
    assert sum("Repeats" in x for x in eve) == 3 and not any("Repeats" in x for x in vee)


def test_stories_fit_the_work_and_the_evaluator_gets_its_own():
    assert messaging.stories_for([LAKEHOUSE], [1], "Champion", set())[0] == "Nubank"
    assert messaging.stories_for([UPGRADES], [1], "Champion", set())[0] == "Ramp"
    assert messaging.stories_for([UPGRADES], [1], "Champion", {"Ramp"})[0] == "FE fundinfo"
    assert messaging.stories_for([], [], "Technical evaluator", set()) == ["Itaú", "Ramp", "Wayfair"]


def test_model_sees_dates_and_no_vendor_labels_or_unconfirmed_devin(monkeypatch):
    seen = []
    fake(monkeypatch, seen=seen)
    tools = AITools(tools=["Devin", "Claude Code"], stance=AIStance.devin_present)
    people = [contact("Cam", "Champion", [1], team="AI pod", note="Sumble says")]
    messaging.run(None, [LAKEHOUSE], people, BRIEF, tools, today=date(2026, 12, 16))
    p = seen[0]
    assert "posted 2026-07-30, 139 days before today (old)" in p
    assert "AI pod" not in p and "Sumble" not in p
    assert "nothing confirms they use it" in p and "they use: Claude Code." in p
    assert "Why now" not in p  # the brief's why-now is for economic buyers only


def test_each_draft_sees_the_ones_before_and_shared_lines_are_flagged(monkeypatch):
    seen = []
    fake(monkeypatch, body="Hi.\nScoped migration work comes back as PRs your engineers review.", story="",
         seen=seen)
    people = [contact("Vee", "Economic buyer", [2]), contact("Cam", "Champion", [1])]
    d = messaging.run(None, [LAKEHOUSE, UPGRADES], people, BRIEF)
    assert "<already_written_to_colleagues>" not in seen[0] and "To Vee:" in seen[1]
    assert any("Shares a line with the draft to Vee" in x for x in d[2].checks)


def test_checks(monkeypatch):
    long = ("Hi.\n" + "word " * 140 + "We cut 37% of toil, unlike the severance plan. Not toy projects. "
            "I saw Devin named in your job posts. Open to a pilot on one batch? Your AI pod rocks. "
            "Nubank saw 20x savings.")
    fake(monkeypatch, body=long, linkedin="x 5 " * 80, story="Wayfair")
    c = messaging.run(None, [LAKEHOUSE], [contact("Cam", "Champion", [1], team="AI pod")], BRIEF)[0].checks
    text = "\n".join(c)
    for expect in ["37", "severance", "toy projects", "Implies they already use Devin", "pilot",
                   "AI pod", "Uses Wayfair, which doesn't fit", "without the story's link",
                   "LinkedIn note has a number", "words", "characters"]:
        assert expect in text, expect
    assert "The number 8" not in text  # 8-12x is in the knowledge files


def test_devin_customer_flag_allows_the_line(monkeypatch):
    fake(monkeypatch, body="Hi.\nI saw Devin named in your job posts.", story="")
    d = messaging.run(None, [LAKEHOUSE], [contact("Cam", "Champion", [1])], BRIEF, devin_customer=True)
    assert not any("Devin" in x for x in d[0].checks)


def test_rejected_signal_is_named_to_the_model_and_caught_in_drafts(monkeypatch):
    seen = []
    fake(monkeypatch, body="Hi.\nTimekeeping and Data Platform are both migrating.", story="", seen=seen)
    d = messaging.run(None, [LAKEHOUSE, TIMEKEEPING], [contact("Cam", "Champion", [1])], BRIEF, skip={2})
    assert "<rejected_by_rep>" in seen[0] and "Timekeeping is modernizing" in seen[0]
    assert any("Timekeeping, from a signal the rep rejected" in x for x in d[0].checks)


def test_report_groups_drafts_and_lists_the_next_wave(monkeypatch):
    fake(monkeypatch)
    msgs = messaging.run(None, [LAKEHOUSE], [contact("Cam", "Champion", [1])], BRIEF)
    md = report.to_markdown(AccountReport(account=Account(query="a.com"), run_id="r", signals=[LAKEHOUSE],
                                          messages=msgs, later=["Pia (VP): also linked to signal 1"]))
    assert md.count("### Cam · Champion · Data Platform is moving legacy ETL… · story: Nubank") == 1
    assert "**Email**" in md and "**LinkedIn note**" in md and "nothing is sent" in md
    assert "**Next wave**" in md and "- Pia (VP)" in md


def test_brief_follows_the_reps_decisions(monkeypatch):
    from account_research.stages import brief as brief_stage
    seen = []

    def structured(prompt, schema, *, system=None, **kw):
        seen.append(prompt)
        return BRIEF.model_copy(update={"lead_with": 2, "why_now": BriefPoint(text="x", signals=[1, 2])})
    monkeypatch.setattr(llm, "structured", structured)
    tools = AITools(tools=["Devin"], stance=AIStance.devin_present)
    b = brief_stage.run(Account(query="a.com"), [LAKEHOUSE, TIMEKEEPING], [], tools, skip={2})
    assert '<signal number="2" rejected>' in seen[0] and "nobody has confirmed" in seen[0]
    assert b.lead_with == 1 and b.why_now.signals == [1]
    brief_stage.run(Account(query="a.com"), [LAKEHOUSE], [], tools, devin_customer=True)
    assert "nobody has confirmed" not in seen[1]


def test_company_level_example_is_a_signal_nobody_else_has(monkeypatch):
    seen = []
    fake(monkeypatch, seen=seen, story="")
    people = [contact("Vee", "Economic buyer"), contact("Pia", "Economic buyer", [1], Confidence.high)]
    brief = BRIEF.model_copy(update={"why_now": BriefPoint(text="x", signals=[1])})
    messaging.run(None, [LAKEHOUSE, UPGRADES], people, brief)
    vee = next(p for p in seen if "Name: Vee" in p)
    assert "dependency upgrades" in vee and "Iceberg" not in vee.split("<example_signals>")[1].split("</")[0]


def test_old_post_presented_as_current_is_flagged(monkeypatch):
    fake(monkeypatch, story="", body="Hi.\nPlatform choices are being made now, while the Databricks evaluation runs.")
    d = messaging.run(None, [LAKEHOUSE], [contact("Cam", "Champion", [1])], BRIEF, today=date(2026, 12, 16))
    assert any("over 90 days old as current" in x for x in d[0].checks)
    d = messaging.run(None, [LAKEHOUSE], [contact("Cam", "Champion", [1])], BRIEF, today=date(2026, 8, 16))
    assert not any("as current" in x for x in d[0].checks)
    for hedged in ("Hi.\nIf that work is still underway, which program would be hardest to match?",
                   "Hi.\nIn July the team was in the middle of the move. Is it done?"):
        fake(monkeypatch, story="", body=hedged)
        d = messaging.run(None, [LAKEHOUSE], [contact("Cam", "Champion", [1])], BRIEF, today=date(2026, 12, 16))
        assert not any("as current" in x for x in d[0].checks), hedged


def test_no_owner_signal_isnt_an_executive_example(monkeypatch):
    seen = []
    fake(monkeypatch, seen=seen, story="")
    people = [contact("Vee", "Economic buyer"), contact("Lo", "Champion", [2], Confidence.low)]
    messaging.run(None, [LAKEHOUSE, UPGRADES], people, BRIEF)
    vee = seen[0].split("<example_signals>")[1].split("</example_signals>")[0]
    assert "Iceberg" in vee and "dependency upgrades" not in vee


def test_brief_marks_old_quotes(monkeypatch):
    from account_research.stages import brief as brief_stage
    seen = []
    monkeypatch.setattr(llm, "structured", lambda p, s, **k: seen.append(p) or BRIEF)
    brief_stage.run(Account(query="a.com"), [LAKEHOUSE], [], AITools(), today=date(2026, 12, 16))
    assert "2026-07-30, 139 days ago (old)" in seen[0]


def test_executives_outside_headquarters_wait_unless_a_signal_ties_them():
    people = [contact("Anil", "Economic buyer", country="India"), contact("Gerd", "Economic buyer", country="Germany"),
              contact("Ravi", "Economic buyer", [1], country="India")]
    targets, later = messaging.plan(people, [LAKEHOUSE], set(), hq="DE")
    assert {c.name for c, _ in targets} == {"Ravi", "Gerd"}
    assert any(x.startswith("Anil") and "starts at headquarters (DE)" in x for x in later)
