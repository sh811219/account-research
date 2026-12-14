"""Loads the Markdown knowledge base (positioning, use cases, customers, lessons)
that grounds message drafting. Kept as plain files so a human can review every
change in a git diff, including the agent's own updates.
"""

from __future__ import annotations

from pathlib import Path

from .config import get_settings

FILES = ["positioning.md", "use_cases.md", "customers.md", "lessons.md"]


def path(name: str) -> Path:
    return get_settings().knowledge_dir / name


def load(name: str) -> str:
    p = path(name)
    return p.read_text() if p.exists() else ""


def load_all() -> str:
    """All knowledge files concatenated, for a system prompt. Stable order keeps
    the prompt prefix byte-identical across runs, which keeps prompt caching effective."""
    parts = []
    for name in FILES:
        text = load(name).strip()
        if text:
            parts.append(f'<knowledge file="{name}">\n{text}\n</knowledge>')
    return "\n\n".join(parts)
