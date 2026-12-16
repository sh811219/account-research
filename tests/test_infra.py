import dataclasses

import pytest

from account_research import cache, store
from account_research.config import get_settings, set_settings
from account_research.models import AccountReport, Account, MessageDraft
from account_research import report


def test_cache_records_then_replays():
    calls = []
    assert cache.cached("t", {"a": 1}, lambda: calls.append(1) or "v") == "v"
    set_settings(dataclasses.replace(get_settings(), cache_mode="replay"))
    assert cache.cached("t", {"a": 1}, lambda: calls.append(1) or "x") == "v"
    assert len(calls) == 1
    with pytest.raises(cache.CacheMiss):
        cache.cached("t", {"a": 2}, lambda: "nope")


def test_feedback_roundtrip():
    run_id = store.new_run("acme.com")
    d = store.save_draft(run_id, MessageDraft(contact_name="Ada", channel="email", body="hi"))
    store.add_feedback(draft_id=d, rating=5, comment="great opener")
    rows = store.undistilled_feedback()
    assert rows[0]["body"] == "hi" and rows[0]["rating"] == 5
    assert store.top_rated_drafts()[0]["draft_id"] == d
    store.mark_distilled([rows[0]["id"]])
    assert store.undistilled_feedback() == []


def test_report_renders():
    r = AccountReport(account=Account(query="acme.com", domain="acme.com"), run_id="r1")
    path = report.save(r)
    assert path.read_text().startswith("# acme.com")


def test_rep_edits_become_drafting_examples():
    """An edited draft (rating 3) used to be left out of the examples; the rep's version is the
    best example there is. A draft later rejected is not an example."""
    from account_research.models import MessageDraft
    from account_research.stages import messaging
    ids = [store.save_draft("r", MessageDraft(channel="email", body=f"Original {i}", contact_name=f"P{i}",
                                              role_in_deal="Champion")) for i in range(4)]
    store.add_feedback(draft_id=ids[0], rating=5)                                    # approved as is
    store.add_feedback(draft_id=ids[1], rating=3, edited_body="Rep's shorter version")  # edited
    store.add_feedback(draft_id=ids[2], rating=3, edited_body="Edited, then rejected")
    store.add_feedback(draft_id=ids[2], rating=1, comment="wrong person")
    store.add_feedback(draft_id=ids[3], rating=2)                                    # weak
    rows = store.top_rated_drafts()
    assert [r["draft_id"] for r in rows] == [ids[1], ids[0]]
    ex = messaging._examples()
    assert "Rep's shorter version" in ex and "Original 1" not in ex and "rejected" not in ex
