"""Checks evidence in code, so a quote reaches a rep only if it is really on the page."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

MIN_QUOTE_CHARS = 20  # letters and digits; shorter quotes match by accident

CLOSED = re.compile(
    r"no longer accepting applications|position has been filled|job (?:is|has been) closed"
    r"|no longer (?:available|open)|posting has (?:expired|closed)", re.I)


def squash(text: str) -> str:
    """Letters and digits only, so markup, line breaks and curly quotes don't matter."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).lower() if c.isalnum())


def quote_in(quote: str, page: str) -> bool:
    q = squash(quote)
    return len(q) >= MIN_QUOTE_CHARS and q in squash(page)


def find_source(quote: str, documents: dict[str, str]) -> str | None:
    """URL of the page that contains the quote, whatever URL the model claimed."""
    return next((url for url, text in documents.items() if quote_in(quote, text)), None)


def looks_closed(page: str) -> bool:
    return bool(CLOSED.search(page))


def parse_date(value: str | None) -> date | None:
    m = re.match(r"(\d{4})-(\d{2})(?:-(\d{2}))?", value or "")
    if not m:
        return None
    try:
        return date(int(m[1]), int(m[2]), int(m[3] or 1))
    except ValueError:
        return None
