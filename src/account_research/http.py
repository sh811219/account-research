"""Cached HTTP helpers for source connectors."""

from __future__ import annotations

from typing import Any

import httpx

from . import cache

USER_AGENT = "account-research-agent/0.1"
_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            timeout=30.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        )
    return _client


def get_json(url: str, params: dict | None = None, headers: dict | None = None) -> Any:
    """GET a JSON endpoint. Headers are not part of the cache key (they may hold tokens)."""

    def fetch() -> Any:
        r = client().get(url, params=params, headers=headers)
        r.raise_for_status()
        return r.json()

    return cache.cached("http_json", {"url": url, "params": params}, fetch)


def get_text(url: str, params: dict | None = None, headers: dict | None = None) -> str:
    def fetch() -> str:
        r = client().get(url, params=params, headers=headers)
        r.raise_for_status()
        return r.text

    return cache.cached("http_text", {"url": url, "params": params}, fetch)


def post_json(url: str, body: dict, headers: dict | None = None, namespace: str = "http_post") -> Any:
    """POST a JSON body. The body is part of the cache key; headers are not."""

    def fetch() -> Any:
        r = client().post(url, json=body, headers=headers)
        r.raise_for_status()
        return r.json()

    return cache.cached(namespace, {"url": url, "body": body}, fetch)
