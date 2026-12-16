"""Regression tests for problems found in review."""

import dataclasses
import json
from types import SimpleNamespace as NS

import pytest
from pydantic import BaseModel

from account_research import blind, cache, config, evals, llm
from account_research.config import get_settings, set_settings
from account_research.models import Signal, Source, UseCase


def _set(**kw):
    set_settings(dataclasses.replace(get_settings(), **kw))


class FakeClient:
    """Plays back responses and keeps the requests."""

    def __init__(self, *responses):
        self.responses, self.requests = list(responses), []
        self.beta = NS(messages=self)

    def stream(self, **kw):
        self.requests.append(json.loads(json.dumps(kw, default=str)))
        resp = self.responses.pop(0)

        class Ctx:
            def __enter__(self):
                return NS(get_final_message=lambda: resp)

            def __exit__(self, *a):
                pass

        return Ctx()


def _sig(uc):
    return Signal(claim="c", why_it_matters="w", use_case=uc, strength="high",
                  sources=[Source(url="https://x.com/a")])


def test_claiming_every_use_case_fails_every_customer():
    for case in evals.load_cases():
        assert not evals.score(case, [_sig(u) for u in UseCase]).passed, case.id


def test_controls_and_unsupported_claims():
    control = evals.EvalCase("c", "c.com", set(), max_signals=0)
    assert evals.score(control, []).passed
    assert not evals.score(control, [_sig(UseCase.testing)]).passed
    case = evals.EvalCase("x", "x.com", {UseCase.testing})
    assert evals.score(case, [_sig(UseCase.testing)]).passed
    assert not evals.score(case, [_sig(UseCase.testing)], judge=lambda s: ["made up"]).passed


def test_leak_matching_uses_whole_words_and_hosts():
    assert blind.mentions("We use Devin daily") and not blind.mentions("image recognition")
    assert blind.is_blocked_url("https://docs.devin.ai/x")
    assert not blind.is_blocked_url("https://notdevin.ai/x")


def test_blind_mode_filters_local_tools(monkeypatch):
    _set(blind=True)
    tool = llm.LocalTool("posts", "d", {"type": "object"}, lambda: [
        {"url": "https://l.com/1", "text": "Devin cut our migration time"},
        {"url": "https://l.com/2", "text": "We are moving off Oracle"}])
    fake = FakeClient(
        NS(stop_reason="tool_use", content=[NS(type="tool_use", name="posts", input={}, id="t")]),
        NS(stop_reason="end_turn", content=[NS(type="text", text="done")]))
    monkeypatch.setattr(llm, "_client", fake)
    out = llm.agent("p", system="s", tools=[tool])
    assert list(out.documents) == ["https://l.com/2"]
    assert "Devin cut" not in json.dumps(fake.requests[1]["messages"])


def test_schema_change_is_a_new_recording(monkeypatch):
    def schema(**fields):
        return type("Out", (BaseModel,), {"__annotations__": fields})

    a, b = schema(x=str), schema(x=str, y=int)
    monkeypatch.setattr(llm, "_client", FakeClient(
        NS(stop_reason="end_turn", parsed_output=a(x="1")),
        NS(stop_reason="end_turn", parsed_output=b(x="1", y=2))))
    llm.structured("p", a)
    assert llm.structured("p", b).y == 2


def test_cut_off_output_is_an_error(monkeypatch):
    monkeypatch.setattr(llm, "_client", FakeClient(NS(stop_reason="max_tokens", content=[])))
    with pytest.raises(llm.TruncatedOutput):
        llm.agent("p", system="s")


def test_web_data_expires_live_but_not_in_replay():
    cache.cached("t", "k", lambda: "old", expires=True)
    _set(cache_ttl_hours=0)
    assert cache.cached("t", "k", lambda: "new", expires=True) == "new"
    _set(cache_mode="replay")
    assert cache.cached("t", "k", lambda: "never", expires=True) == "new"


def test_null_is_recorded():
    cache.cached("t", "none", lambda: None)
    _set(cache_mode="replay")
    assert cache.cached("t", "none", lambda: "x") is None


def test_env_file_does_not_override(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# note\nACCT_T1='abc'\nACCT_T2=file\nACCT_T3=\n")
    monkeypatch.setenv("ACCT_T2", "shell")
    monkeypatch.setenv("ACCT_T1", "")
    monkeypatch.delenv("ACCT_T1")
    config.load_env(f)
    import os
    assert os.environ.pop("ACCT_T1") == "abc" and os.environ["ACCT_T2"] == "shell"
    assert "ACCT_T3" not in os.environ
