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


def get_json(url: str, params: dict | None = None, headers: dict | None = None,
             *, missing_ok: bool = False) -> Any:
    """GET a JSON endpoint. Headers are not part of the cache key (they may hold tokens).
    With missing_ok, a 404 returns None and is recorded, so a replay sees the same answer."""

    def fetch() -> Any:
        r = client().get(url, params=params, headers=headers)
        if missing_ok and r.status_code == 404:
            return None
        r.raise_for_status()
        return r.json()

    return cache.cached("http_json", {"url": url, "params": params}, fetch, expires=True)


def try_page(url: str) -> dict | None:
    """Best-effort GET for pages that may not exist: {"url": final_url, "text": body} or None."""

    def fetch() -> dict | None:
        try:
            r = client().get(url, timeout=10.0)
            return {"url": str(r.url), "text": r.text} if r.is_success else None
        except httpx.HTTPError:
            return None

    return cache.cached("http_page", {"url": url}, fetch, expires=True)


def post_json(url: str, body: dict, headers: dict | None = None, namespace: str = "http_post") -> Any:
    """POST a JSON body. The body is part of the cache key; headers are not."""

    def fetch() -> Any:
        r = client().post(url, json=body, headers=headers)
        r.raise_for_status()
        return r.json()

    return cache.cached(namespace, {"url": url, "body": body}, fetch, expires=True)
