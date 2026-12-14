"""Thin wrapper over the Anthropic SDK.

Two entry points:
  - structured(): one call that returns a validated Pydantic object.
  - agent(): a manual tool-use loop for open-ended research, with Claude's
    server-side web search/fetch plus any local tools you pass in.

Both are recorded through the cache so runs can be replayed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable, TypeVar

import anthropic
from pydantic import BaseModel

from . import cache
from .config import get_settings

M = TypeVar("M", bound=BaseModel)

WEB_SEARCH = {"type": "web_search_20260318", "name": "web_search", "max_uses": 10}
WEB_FETCH = {"type": "web_fetch_20260318", "name": "web_fetch", "max_uses": 15}

# On a safety-classifier decline, the API reruns the request on a fallback model
# instead of stopping. "default" routes by refusal category.
FALLBACK_BETA = "server-side-fallback-2026-07-01"

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        # Picks up ANTHROPIC_API_KEY or an `ant auth login` profile.
        _client = anthropic.Anthropic()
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
    max_tokens: int = 16000,
) -> M:
    """Single call constrained to `schema`."""
    kw = _common(model, effort)
    key = {"prompt": prompt, "system": system, "schema": schema.__name__, **kw}

    def call() -> dict:
        resp = client().beta.messages.parse(
            max_tokens=max_tokens,
            system=system or anthropic.omit,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
            **kw,
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"model declined: {resp.stop_details}")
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


def agent(
    prompt: str,
    *,
    system: str,
    tools: list[LocalTool] = (),
    web: bool = True,
    model: str | None = None,
    effort: str | None = None,
    max_turns: int = 30,
) -> str:
    """Run a research loop; return the model's final text. The whole transcript is cached."""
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
    key = {"prompt": prompt, "system": system, "tools": sorted(local), "web": web_tools, **kw}

    def run() -> str:
        messages: list[dict] = [{"role": "user", "content": prompt}]
        for _ in range(max_turns):
            with client().beta.messages.stream(
                max_tokens=64000, system=system, tools=tool_specs, messages=messages, **kw
            ) as stream:
                resp = stream.get_final_message()

            messages.append({"role": "assistant", "content": resp.content})
            if resp.stop_reason == "refusal":
                raise RuntimeError(f"model declined: {resp.stop_details}")
            if resp.stop_reason == "pause_turn":
                continue  # server tool still working; send back to resume
            if resp.stop_reason != "tool_use":
                return "".join(b.text for b in resp.content if b.type == "text")

            results = []
            for block in resp.content:
                if block.type != "tool_use" or block.name not in local:
                    continue
                try:
                    out = local[block.name].fn(**block.input)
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

    return cache.cached("llm_agent", key, run)
