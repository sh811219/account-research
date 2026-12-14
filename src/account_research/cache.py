"""Record/replay cache for every external call (HTTP and LLM).

Reviewers must be able to rerun the agent and get the same results. LLM output
is not deterministic, so instead of hoping for that we record every external
response to disk on a live run and read it back in replay mode.

Layout: <cache_dir>/<namespace>/<sha256(key)[:2]>/<sha256(key)>.json
Each file stores {"key": ..., "value": ...} so entries are inspectable by hand.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, TypeVar

from .config import get_settings

T = TypeVar("T")


class CacheMiss(RuntimeError):
    """Raised in replay mode when a call was never recorded."""


def _key_str(key: Any) -> str:
    return key if isinstance(key, str) else json.dumps(key, sort_keys=True, default=str)


def _path(namespace: str, key: Any) -> Path:
    digest = hashlib.sha256(_key_str(key).encode()).hexdigest()
    return get_settings().cache_dir / namespace / digest[:2] / f"{digest}.json"


def get(namespace: str, key: Any) -> Any | None:
    p = _path(namespace, key)
    if not p.exists():
        return None
    return json.loads(p.read_text())["value"]


def put(namespace: str, key: Any, value: Any) -> None:
    p = _path(namespace, key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"key": _key_str(key), "value": value}, indent=2, default=str))


def cached(namespace: str, key: Any, fn: Callable[[], T]) -> T:
    """Return the recorded value for (namespace, key), computing and recording it if live."""
    hit = get(namespace, key)
    if hit is not None:
        return hit
    if get_settings().cache_mode == "replay":
        raise CacheMiss(f"replay mode: no recording for {namespace}:{_key_str(key)[:200]}")
    value = fn()
    put(namespace, key, value)
    return value
