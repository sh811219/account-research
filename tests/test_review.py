"""The review loop: template -> filled in -> submitted as feedback and a score -> compared."""

import json

import pytest
from typer.testing import CliRunner

from account_research import report, review, store
from account_research.cli import app
from account_research.models import Account, AccountReport, MessageDraft


def _run(run_id="r1", people=("Ann", "Bo")):
    msgs = []
    for name in people:
        common = dict(contact_name=name, role_in_deal="Champion", signals_used=[1],
                      checks=["The email is 140 words"] if name == "Bo" else [])
        msgs += [MessageDraft(channel="email", subject="s", body=f"Hi {name}.", **common),
                 MessageDraft(channel="linkedin", body="Hi.", **common)]
    for m in msgs:
        m.draft_id = store.save_draft(run_id, m)
    report.save(AccountReport(account=Account(query="toasttab.com", domain="toasttab.com"), run_id=run_id,
                              messages=msgs))
    return run_id


def _fill(run_id, **by_person):
    p = review.path(run_id, "sales-rep")
    data = json.loads(p.read_text())
    for x in data["people"]:
        x.update(by_person.get(x["contact"], {}))
    data["rules"] = ["Never ask an SVP to route."]
    data["reject_signals"] = [4]
    p.write_text(json.dumps(data))


def test_template_lists_each_person_once_with_both_drafts_and_checks():
    run_id = _run()
    p = review.template(run_id, "sales-rep")
    data = json.loads(p.read_text())
    assert [x["contact"] for x in data["people"]] == ["Ann", "Bo"]
    bo = data["people"][1]
    assert bo["email"] == ["Hi Bo."] and bo["linkedin"] == "Hi." and bo["code_checks"]
    assert bo["verdict"] == "" and "acct review RUN --submit" in data["how_to"]
    p.write_text(p.read_text().replace('"verdict": ""', '"verdict": "send"', 1))
    review.template(run_id, "sales-rep")  # a second call keeps the reviewer's work
    assert '"verdict": "send"' in p.read_text()


def test_incomplete_review_is_refused_with_what_is_missing():
    run_id = _run()
    review.template(run_id, "sales-rep")
    _fill(run_id, Ann={"verdict": "maybe"}, Bo={"verdict": "dont"})
    with pytest.raises(review.ReviewError) as e:
        review.submit(run_id, "sales-rep")
    assert "Ann: verdict must be" in str(e.value) and "Bo: say why not" in str(e.value)
    assert store.reviews() == []


def test_submit_records_feedback_edits_and_a_score_once():
    run_id = _run()
    review.template(run_id, "sales-rep")
    _fill(run_id, Ann={"verdict": "edit", "edited_email": ["Hi Ann,", "", "Shorter."],
                       "edited_subject": "New subject", "comment": "Too long."},
          Bo={"verdict": "dont", "comment": "Wrong person.", "send_to_instead": "Reporting manager"})
    row = review.submit(run_id, "sales-rep")
    assert (row["send"], row["edit"], row["dont"], row["score"], row["flagged"]) == (0, 1, 1, 25.0, 1)
    fb = store.undistilled_feedback()
    ann = [f for f in fb if f["contact_name"] == "Ann" and f["channel"] == "email"][0]
    assert ann["rating"] == 3 and ann["edited_body"] == "Subject: New subject\n\nHi Ann,\n\nShorter." and "Too long." in ann["comment"]
    assert any("Send to instead: Reporting manager" in (f["comment"] or "") for f in fb)
    assert any("Rule: Never ask an SVP to route." in (f["comment"] or "") for f in fb)
    assert any("Rejected signal 4" in (f["comment"] or "") for f in fb)
    with pytest.raises(review.ReviewError, match="already reviewed"):
        review.submit(run_id, "sales-rep")


def test_cli_loop_and_scores_compare_rounds():
    cli = CliRunner()
    for run_id, verdict in (("r1", "dont"), ("r2", "send")):
        _run(run_id)
        assert cli.invoke(app, ["review", run_id]).exit_code == 0
        _fill(run_id, Ann={"verdict": verdict, "comment": "x"}, Bo={"verdict": verdict, "comment": "x"})
        out = cli.invoke(app, ["review", run_id, "--submit", "--no-learn"])
        assert out.exit_code == 0, out.output
    out = cli.invoke(app, ["scores", "toasttab.com"]).output
    assert "r1" in out and "r2" in out and "Flagged:" in out and " 0 " in out and "100" in out
    assert review.latest_run("toasttab.com") == "r2"
