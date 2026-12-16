"""Loads the Markdown knowledge base (positioning, use cases, customers, lessons)
that grounds message drafting. Kept as plain files so a human can review every
change in a git diff, including the agent's own updates.
"""

from __future__ import annotations

import re

from pathlib import Path

from .config import get_settings

FILES = ["positioning.md", "use_cases.md", "customers.md", "lessons.md"]


def path(name: str) -> Path:
    return get_settings().knowledge_dir / name


def load(name: str) -> str:
    p = path(name)
    return p.read_text() if p.exists() else ""


def section(name: str, heading: str) -> str:
    """The text under `## heading` in a knowledge file, up to the next `## `."""
    m = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## |\Z)", load(name), re.M | re.S)
    return m.group(1).strip() if m else ""


def partners() -> list[str]:
    """Cognition's partners, from the Partners section of positioning.md."""
    return re.findall(r"^- \*\*([^*]+)\*\*", section("positioning.md", "Partners"), re.M)


def partners_rule() -> str:
    names = partners()
    return ("\n\n<partners>\nCognition's partners: " + ", ".join(names) + ". Devin works alongside them: "
            "never frame one as a rival, an alternative or something to make a case against.\n</partners>"
            if names else "")


AGAINST = r"against|instead of|rivals?|compet\w*|alternative|versus|\bvs\b|replace|beats?|outperform\w*"


def against_partner(text: str) -> str | None:
    """A sentence setting Devin against a partner, or None."""
    names = partners()
    if not names:
        return None
    alts = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    for sentence in re.split(r"(?<=[.?!])\s+|\n", text):
        if re.search(rf"\b(?:{alts})\b", sentence) and re.search(rf"\b(?:{AGAINST})", sentence, re.I):
            return sentence.strip()
    return None


def load_all() -> str:
    """All knowledge files concatenated, for a system prompt. Stable order keeps
    the prompt prefix byte-identical across runs, which keeps prompt caching effective."""
    parts = []
    for name in FILES:
        text = load(name).strip()
        if text:
            parts.append(f'<knowledge file="{name}">\n{text}\n</knowledge>')
    return "\n\n".join(parts)
