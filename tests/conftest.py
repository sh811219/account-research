import dataclasses

import pytest

from account_research.config import get_settings, set_settings


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path):
    """Tests never touch real recordings, and never inherit blind or replay mode."""
    original = get_settings()
    set_settings(dataclasses.replace(original, data_dir=tmp_path, cache_mode="live", blind=False))
    yield
    set_settings(original)


class LiveCallBlocked(RuntimeError):
    pass


@pytest.fixture(autouse=True)
def no_live_calls(monkeypatch):
    """Tests are offline and free: reaching Claude or the web is a test bug, even with keys in .env.
    A test that needs a page sets `http._client` to a mock transport, or monkeypatches the call."""
    from account_research import http, llm

    def no_claude():
        if llm._client is not None:  # a test's fake client
            return llm._client
        raise LiveCallBlocked("a test reached the real Claude API: monkeypatch llm.structured/llm.agent")

    def no_web():
        if http._client is not None:  # a test's mock transport
            return http._client
        raise LiveCallBlocked("a test reached the real web: set http._client to a mock transport")
    monkeypatch.setattr(llm, "client", no_claude)
    monkeypatch.setattr(llm, "_client", None)
    monkeypatch.setattr(http, "_client", None)
    monkeypatch.setattr(http, "client", no_web)
