"""Which AI coding tools does the account already use? Decided in code from verified
text, because it flips the pitch: a "meet Devin" email to a Devin user burns the account."""

from __future__ import annotations

import re

from .config import get_settings
from .models import AIStance, AITools, Evidence

DEVIN = {"Devin": r"\b[Dd]evin\b", "Windsurf (now Devin Desktop)": r"\bWindsurf\b",
         "Cognition (Devin's maker)": r"\bCognition\b"}
OTHERS = {
    "Claude Code": r"\bClaude Code\b",
    "Cursor": r"\bCursor\b",
    "GitHub Copilot": r"\bCopilot\b",
    "Codex": r"\bCodex\b",
    "Gemini Code Assist": r"\bGemini (?:Code Assist|CLI)\b",
    "Amazon Q Developer": r"\bAmazon Q\b",
    "Augment Code": r"\bAugment Code\b",
    # AI code review: Devin's pull requests would go through it (BMW uses CodeRabbit, Cowork round 2)
    "CodeRabbit": r"\bCodeRabbit\b",
    "Graphite": r"\bGraphite\b(?= (?:Agent|Reviewer|Diamond)|.{0,80}\b(?:review|pull request|PR)s?\b)",
    "Qodo": r"\bQodo\b",
    "Greptile": r"\bGreptile\b",
}
# Most of these are also ordinary words or names, so require coding-AI context nearby.
CONTEXT = re.compile(
    r"\bAI\b|\bKI\b|\bLLMs?\b|(?i:agenti(?:c|sch)|coding (?:assistant|agent|tool))|"
    r"Claude Code|\bCursor\b|\bCopilot\b|\bCodex\b|\bCognition\b|(?i:code reviews?|pull requests?|software changes)")
WINDOW = 160


def _sentence(text: str, start: int, end: int) -> str:
    left = max(text.rfind("\n", 0, start), text.rfind(". ", 0, start)) + 1
    stops = [i for i in (text.find("\n", end), text.find(". ", end)) if i != -1]
    return text[left:min(stops, default=len(text))].strip()[:400]


def _mention(pattern: str, text: str, page: str = "") -> str | None:
    """`page` is the source's address and title: a quote on Cognition's own page about the
    account is in context even if the sentence itself doesn't say "AI"."""
    for m in re.finditer(pattern, text):
        around = (text[max(0, m.start() - WINDOW):m.start()] + " " + text[m.end():m.end() + WINDOW]
                  + " " + page)
        if CONTEXT.search(around):
            return _sentence(text, m.start(), m.end())
    return None


def page_items(pages: dict[str, str], account_words: list[str]) -> list[Evidence]:
    """Whole pages the research opened, as text to scan, when they're about the account: a tool
    named in a paragraph nobody quoted still counts (Cowork round 2: CodeRabbit at BMW)."""
    words = [w for w in account_words if w and len(w) > 2]
    return [Evidence(quote=text, url=url, kind="other") for url, text in pages.items()
            if not VENDOR.match(url) and any(re.search(rf"\b{re.escape(w)}\b", text, re.I) for w in words)]


def scan(items: list[Evidence]) -> AITools:
    """`items` hold text already known to be about the account (job posts, verified quotes)."""
    tools: list[str] = []
    evidence: list[Evidence] = []
    devin_kinds: set[str] = set()
    catalog = OTHERS if get_settings().blind else {**DEVIN, **OTHERS}
    for name, pattern in catalog.items():
        for it in items:
            quote = _mention(pattern, it.quote, f"{_page(it)} {it.title or ''}")
            if quote:
                tools.append(name)
                if name in DEVIN:
                    devin_kinds |= {x.kind for x in items
                                    if _mention(pattern, x.quote, f"{_page(x)} {x.title or ''}")}
                if not any(e.url == it.url and e.quote == quote for e in evidence):
                    evidence.append(it.model_copy(update={"quote": quote}))
                break
    stance = (AIStance.devin_present if any(t in DEVIN for t in tools)
              else AIStance.competitor if tools else AIStance.none_found)
    devin_use = ("announced" if devin_kinds - {"job_post"} else "job_post" if devin_kinds else "none")
    return AITools(stance=stance, tools=tools, evidence=evidence, devin_use=devin_use)


# Cognition's own sites. A page there about a customer is the vendor speaking, not the customer.
VENDOR = re.compile(r"^https?://(?:[\w-]+\.)*(?:cognition\.(?:ai|com)|devin\.ai|windsurf\.com)(?:/|$)", re.I)


def is_vendor(url: str | None) -> bool:
    return bool(VENDOR.match(url or ""))


def _page(it: Evidence) -> str:
    return "Cognition" if is_vendor(it.url) else ""


def knows_devin(t: AITools | None, devin_customer: bool = False) -> bool:
    """Devin is an existing relationship: the CRM says so, or it's public outside job posts."""
    return devin_customer or bool(t and t.devin_use == "announced")


KNOWN = ("They already work with Cognition: it's public beyond job posts. Expand from that "
         "relationship to teams not using Devin yet; never introduce or explain Devin.")
UNCONFIRMED = ("A job post names Devin, but nothing confirms they use it. Don't introduce Devin as "
               "new and don't say they use it; confirm in the CRM first.")


def pitch(t: AITools, devin_customer: bool = False) -> str:
    if knows_devin(t, devin_customer):
        return KNOWN
    if t.stance == AIStance.devin_present:
        return UNCONFIRMED
    return PITCH[t.stance]


# Building its own coding agents means every pitch meets "why not build it ourselves?".
IN_HOUSE = re.compile(
    r"\b(?:build|building|built|architect|deliver|develop|create|maintain)\w*\b[^.\n]{0,120}?"
    r"\b(?:autonomous agents|coding agents|AI agents|SDLC agents|agent harness|AI harness)\b"
    r"|\bautonomous agents that participate\b[^.\n]{0,80}\b(?:software development|SDLC)", re.I)
MAX_IN_HOUSE = 3


def in_house(items: list[Evidence]) -> list[Evidence]:
    """Sentences showing the company builds its own coding agents, open posts first."""
    found: list[Evidence] = []
    for it in sorted(items, key=lambda e: e.closed):
        m = IN_HOUSE.search(it.quote)
        if m:
            quote = _sentence(it.quote, m.start(), m.end())
            if not any(e.quote == quote for e in found):
                found.append(it.model_copy(update={"quote": quote}))
    return found[:MAX_IN_HOUSE]


PITCH = {
    AIStance.devin_present: "Don't introduce Devin. Their own material names it, which isn't proof of "
                            "a contract: check the CRM first, then pitch expansion.",
    AIStance.competitor: "Don't explain AI coding tools. They already use some, so lead with the "
                         "work those leave undone.",
    AIStance.none_found: "No AI coding tool turned up in what was read. That isn't proof they have "
                         "none, so ask rather than assume.",
}
