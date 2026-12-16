"""Thin wrapper over the Anthropic SDK.

Two entry points:
  - structured(): one call that returns a validated Pydantic object.
  - agent(): a manual tool-use loop for open-ended research, with Claude's
    server-side web search/fetch plus any local tools you pass in.

Both are recorded through the cache so runs can be replayed.
"""

from __future__ import annotations

import json
from urllib.parse import urlparse
from dataclasses import dataclass, field
from typing import Any, Callable, TypeVar

import anthropic
import httpx2
from pydantic import BaseModel

from . import blind, cache
from .config import get_settings

M = TypeVar("M", bound=BaseModel)

WEB_SEARCH = {"type": "web_search_20260318", "name": "web_search", "max_uses": 10}
# "direct" keeps fetched pages in the response, which is what quotes are checked against.
WEB_FETCH = {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 15,
             "max_content_tokens": 20_000, "allowed_callers": ["direct"]}

# On a safety-classifier decline, the API reruns the request on a fallback model
# instead of stopping. "default" routes by refusal category.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

CACHE = {"type": "ephemeral"}  # prompt caching: repeated prefixes are billed at the cached rate


class TruncatedOutput(RuntimeError):
    """The model hit its token limit. Partial output is never treated as an answer."""


def _check_stop(resp: Any) -> None:
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"model declined: {resp.stop_details}")
    if resp.stop_reason in ("max_tokens", "model_context_window_exceeded"):
        raise TruncatedOutput(f"model output was cut off ({resp.stop_reason})")


READ_TIMEOUT = 180.0
_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # Picks up ANTHROPIC_API_KEY or an `ant auth login` profile. A stream that goes
        # silent for READ_TIMEOUT seconds is a dead connection (the API sends pings while it
        # works), so it fails and the SDK retries instead of hanging the run.
        _client = anthropic.Anthropic(
            timeout=httpx2.Timeout(900.0, connect=15.0, read=READ_TIMEOUT), max_retries=3)
    return _client


def _common(model: str | None, effort: str | None) -> dict[str, Any]:
    s = get_settings()
    model = model or s.main_model
    kw: dict[str, Any] = {"model": model, "output_config": {"effort": effort or s.effort}}
    if model == s.main_model:
        kw["betas"] = [FALLBACK_BETA]
        kw["fallbacks"] = "default"
    return kw


def structured(
    prompt: str,
    schema: type[M],
    *,
    system: str | None = None,
    model: str | None = None,
    effort: str | None = None,
    max_tokens: int = 32000,
) -> M:
    """Single call constrained to `schema`."""
    kw = _common(model, effort)
    key = {"prompt": prompt, "system": system, "schema": schema.model_json_schema(), **kw}

    def call() -> dict:
        # Streamed because the SDK refuses long non-streaming requests.
        with client().beta.messages.stream(
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": CACHE}]
            if system else anthropic.omit,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            **kw,
        ) as stream:
            resp = stream.get_final_message()
        _check_stop(resp)
        return resp.parsed_output.model_dump(mode="json")

    return schema.model_validate(cache.cached("llm_structured", key, call))


@dataclass
class LocalTool:
    """A tool the model can call that runs in this process (e.g. a source connector)."""

    name: str
    description: str
    input_schema: dict
    fn: Callable[..., Any]

    def spec(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


@dataclass
class AgentResult:
    text: str
    # Pages the agent actually read, by URL. Quotes are verified against these.
    documents: dict[str, str] = field(default_factory=dict)
    # Successful local tool calls: [{"name", "input", "output"}]
    calls: list[dict] = field(default_factory=list)


def _collect_pages(content: list, documents: dict[str, str]) -> None:
    for b in content:
        if b.type != "web_fetch_tool_result" or b.content.type != "web_fetch_result":
            continue
        source = b.content.content.source
        if source.type == "text":  # PDFs arrive as base64 and can't be checked
            documents[b.content.url] = source.data


def _collect_records(value: Any, documents: dict[str, str]) -> None:
    """Connector records with a url and text (e.g. LinkedIn posts) are quotable too."""
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict) and item.get("url") and item.get("text"):
            documents[item["url"]] = item["text"]


def agent(
    prompt: str,
    *,
    system: str,
    tools: list[LocalTool] = (),
    web: bool = True,
    model: str | None = None,
    effort: str | None = None,
    max_turns: int = 30,
    documents: dict[str, str] | None = None,
    on_step: Callable[[str], None] | None = None,
) -> AgentResult:
    """Run a research loop. The result is cached, with every page read. Pass `documents`
    to let a local tool see pages as they arrive (e.g. to check a quote immediately)."""
    docs = documents if documents is not None else {}
    kw = _common(model, effort)
    local = {t.name: t for t in tools}
    web_tools = [WEB_SEARCH, WEB_FETCH] if web else []
    s = get_settings()
    if s.blind:
        web_tools = [{**t, "blocked_domains": list(s.blind_domains)} for t in web_tools]
        system += (
            "\n\nBLIND MODE: ignore any source that discusses Devin, Cognition or Windsurf, "
            "including the company's own announcements about adopting them. Base findings only "
            "on evidence of the underlying engineering need."
        )
    tool_specs = [t.spec() for t in tools] + web_tools
    key = {"prompt": prompt, "system": system, "tools": sorted((t.spec() for t in tools), key=lambda t: t["name"]), "web": web_tools, **kw}

    def run() -> dict:
        calls: list[dict] = []
        messages: list[dict] = [{"role": "user", "content": prompt}]
        for _ in range(max_turns):
            with client().beta.messages.stream(
                max_tokens=64000, system=system, tools=tool_specs, messages=messages,
                cache_control=CACHE, **kw
            ) as stream:
                resp = stream.get_final_message()

            messages.append({"role": "assistant", "content": resp.content})
            _check_stop(resp)
            _collect_pages(resp.content, docs)
            if on_step:
                for block in resp.content:
                    if block.type == "server_tool_use":
                        inp = block.input if isinstance(block.input, dict) else {}
                        if inp.get("query"):
                            on_step(f"Searching: {inp['query']}")
                        elif inp.get("url"):
                            on_step(f"Reading: {urlparse(inp['url']).netloc or inp['url']}")
            if resp.stop_reason == "pause_turn":
                continue  # server tool still working; send back to resume
            if resp.stop_reason != "tool_use":
                text = "".join(b.text for b in resp.content if b.type == "text")
                return {"text": text, "documents": docs, "calls": calls}

            results = []
            for block in resp.content:
                if block.type != "tool_use" or block.name not in local:
                    continue
                try:
                    out = local[block.name].fn(**block.input)
                    if s.blind:
                        out = blind.scrub(out)
                    _collect_records(out, docs)
                    calls.append({"name": block.name, "input": block.input, "output": out})
                    if on_step and block.name == "record_finding":
                        on_step(f"Kept a quote ({sum(c['name'] == 'record_finding' for c in calls)} so far)")
                    results.append(
                        {"type": "tool_result", "tool_use_id": block.id,
                         "content": json.dumps(out, default=str)[:50_000]}
                    )
                except Exception as e:  # surface tool errors to the model
                    results.append(
                        {"type": "tool_result", "tool_use_id": block.id,
                         "content": f"{type(e).__name__}: {e}", "is_error": True}
                    )
            messages.append({"role": "user", "content": results})
        raise RuntimeError(f"agent did not finish in {max_turns} turns")

    out = cache.cached("llm_agent", key, run, expires=True)
    docs.update(out["documents"])
    return AgentResult(**out)
