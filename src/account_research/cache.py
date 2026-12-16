"""Record/replay cache for every external call (HTTP and LLM).

Reviewers must be able to rerun the agent and get the same results. LLM output
is not deterministic, so instead of hoping for that we record every external
response to disk on a live run and read it back in replay mode.

Layout: <cache_dir>/<namespace>/<sha256(key)[:2]>/<sha256(key)>.json
Each file stores {"key", "value", "saved_at"} so entries are inspectable by hand.

Live runs refetch anything that can change on the web once it is older than
ACCT_CACHE_TTL_HOURS, so a rep never acts on a job post that closed last month.
Replay ignores age.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any, Callable, TypeVar

from .config import get_settings

T = TypeVar("T")
MISS = object()  # distinct from a recorded null, e.g. "this board doesn't exist"


class CacheMiss(RuntimeError):
    """Raised in replay mode when a call was never recorded."""


def _key_str(key: Any) -> str:
    return key if isinstance(key, str) else json.dumps(key, sort_keys=True, default=str)


def _path(namespace: str, key: Any) -> Path:
    digest = hashlib.sha256(_key_str(key).encode()).hexdigest()
    return get_settings().cache_dir / namespace / digest[:2] / f"{digest}.json"


def get(namespace: str, key: Any, *, max_age_s: float | None = None) -> Any:
    """The recorded value, or MISS."""
    p = _path(namespace, key)
    if not p.exists():
        return MISS
    entry = json.loads(p.read_text())
    if max_age_s is not None and time.time() - entry.get("saved_at", 0) > max_age_s:
        return MISS
    return entry["value"]


def put(namespace: str, key: Any, value: Any) -> None:
    p = _path(namespace, key)
    p.parent.mkdir(parents=True, exist_ok=True)
    entry = {"key": _key_str(key), "value": value, "saved_at": time.time()}
    # Write then rename: sources are fetched in parallel, and a crash must not leave half a file.
    tmp = p.with_suffix(f".{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(entry, indent=2, default=str))
    os.replace(tmp, p)


def cached(namespace: str, key: Any, fn: Callable[[], T], *, expires: bool = False) -> T:
    """Return the recorded value for (namespace, key), computing and recording it if live.
    Set `expires` for anything read from the web."""
    s = get_settings()
    replay = s.cache_mode == "replay"
    hit = get(namespace, key, max_age_s=s.cache_ttl_hours * 3600 if expires and not replay else None)
    if hit is not MISS:
        return hit
    if replay:
        raise CacheMiss(f"replay mode: no recording for {namespace}:{_key_str(key)[:200]}")
    value = fn()
    put(namespace, key, value)
    return value


def run_date(account: str) -> date:
    """Today, recorded per account: prompts and recency rules depend on the date, so a
    replay next month must see the date of the original run."""
    return date.fromisoformat(
        cached("clock", {"account": account}, lambda: date.today().isoformat(), expires=True)
    )
