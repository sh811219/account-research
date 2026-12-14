import dataclasses

import pytest

from account_research import cache, store
from account_research.config import get_settings, set_settings
from account_research.models import AccountReport, Account, MessageDraft
from account_research import report


@pytest.fixture(autouse=True)
def tmp_data(tmp_path):
    original = get_settings()
    set_settings(dataclasses.replace(original, data_dir=tmp_path, cache_mode="live"))
    yield
    set_settings(original)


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
