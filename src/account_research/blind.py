"""Blind mode: hide anything that reveals the account's relationship with Devin.

Evals ask "could the agent find the need on its own?". That only means something
if *every* source is filtered, so web tools, connectors and job posts all come here.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from .config import get_settings

# Whole words only: a plain substring match would flag "recognition".
LEAK = re.compile(r"\b(?:[Dd]evin|DEVIN|[Ww]indsurf|WINDSURF|Cognition|COGNITION)\b")


def is_blocked_url(url: str) -> bool:
    host = (urlparse(url if "//" in url else f"//{url}").hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in get_settings().blind_domains)


def mentions(text: str) -> bool:
    return bool(LEAK.search(text)) or any(
        is_blocked_url(u) for u in re.findall(r"https?://\S+", text)
    )


def scrub_text(text: str) -> str:
    """Drop the lines and sentences that mention Devin; keep the rest."""
    lines = []
    for line in text.split("\n"):
        if mentions(line):
            line = " ".join(s for s in re.split(r"(?<=[.!?])\s+", line) if not mentions(s))
        lines.append(line)
    return "\n".join(lines)


def scrub(value: Any) -> Any:
    """Filter a connector result: records that leak are dropped, loose text is trimmed."""
    if isinstance(value, str):
        return "" if is_blocked_url(value) and " " not in value else scrub_text(value)
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value if not _leaks(v)]
    return value


def _leaks(value: Any) -> bool:
    if isinstance(value, str):
        return mentions(value)
    if isinstance(value, dict):
        return any(_leaks(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return any(_leaks(v) for v in value)
    return False
