"""Backtest the signals stage against known Devin customers (evals/accounts.json).

Each test account runs in blind mode, so Devin/Cognition sources are blocked and
the agent must find the underlying need itself. Scoring:

  recall       share of the customer's known use cases the agent surfaced
               (only medium/high strength signals count); at least half to pass
  extra        surfaced use cases the story doesn't mention. A few are fine (a story
               is one deal), but more than MAX_EXTRA means it is guessing: an agent
               that claims everything must not pass
  leaked       signals citing a blocked domain or mentioning Devin/Cognition
  unsupported  claims a separate model call says their own quotes don't back up
  control      accounts with little to find: the right answer is (almost) nothing
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from pydantic import BaseModel

from . import blind, llm
from .config import REPO_ROOT, get_settings, set_settings
from .models import Account, Confidence, Signal, UseCase

ACCOUNTS_FILE = REPO_ROOT / "evals" / "accounts.json"
MIN_RECALL = 0.5
MAX_EXTRA = 3


@dataclass
class EvalCase:
    id: str
    query: str
    expected: set[UseCase]
    story: str = ""
    max_signals: int = 1  # controls only

    @property
    def is_control(self) -> bool:
        return not self.expected


@dataclass
class EvalResult:
    case: EvalCase
    found: set[UseCase] = field(default_factory=set)
    leaked: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)
    n_signals: int = 0
    error: str | None = None

    @property
    def recall(self) -> float:
        if self.case.is_control:
            return 0.0
        return len(self.found & self.case.expected) / len(self.case.expected)

    @property
    def extra(self) -> set[UseCase]:
        return self.found - self.case.expected

    @property
    def reason(self) -> str:
        """Why it failed; empty when it passed."""
        if self.error:
            return self.error
        if self.leaked:
            return "leaked"
        if self.unsupported:
            return "unsupported claim"
        if self.case.is_control:
            return "too many signals" if self.n_signals > self.case.max_signals else ""
        if self.recall < MIN_RECALL:
            return "missed known use cases"
        return "claims too many use cases" if len(self.extra) > MAX_EXTRA else ""

    @property
    def passed(self) -> bool:
        return not self.reason


def load_cases(path: Path = ACCOUNTS_FILE) -> list[EvalCase]:
    data = json.loads(path.read_text())
    return [
        EvalCase(id=a["id"], query=a["query"], expected={UseCase(u) for u in a["expected"]},
                 story=a.get("story", ""), max_signals=a.get("max_signals", 1))
        for a in data["accounts"]
    ]


def _is_leak(sig: Signal) -> bool:
    quotes = " ".join(e.quote for e in sig.evidence)
    return blind.mentions(f"{sig.claim} {sig.why_it_matters} {quotes}") or any(
        blind.is_blocked_url(src.url) for src in sig.sources)


class Verdict(BaseModel):
    supported: bool
    reason: str


def unsupported_claims(signals: list[Signal]) -> list[str]:
    """Second opinion on each claim, from a call that sees only the claim and its quotes."""
    out = []
    for s in signals:
        quotes = "\n".join(f"- ({e.title}, {e.published}) {e.quote}" for e in s.evidence)
        v = llm.structured(
            f"Claim: {s.claim}\n\nQuotes:\n{quotes or '(none)'}", Verdict,
            system="Decide whether the quotes support the claim about this company. Fail it if it "
                   "adds a system, number, cause or certainty the quotes don't give. A hedged "
                   "inference (\"suggests\") passes if it is reasonable.")
        if not v.supported:
            out.append(f"{s.claim} ({v.reason})")
    return out


def score(case: EvalCase, signals: list[Signal],
          judge: Callable[[list[Signal]], list[str]] = lambda _: []) -> EvalResult:
    r = EvalResult(case=case, n_signals=len(signals), unsupported=judge(signals))
    for s in signals:
        if _is_leak(s):
            r.leaked.append(s.claim)
        elif s.strength in (Confidence.high, Confidence.medium):
            r.found.add(s.use_case)
    return r


def run_case(case: EvalCase, signals_fn, judge=unsupported_claims) -> EvalResult:
    original = get_settings()
    set_settings(dataclasses.replace(original, blind=True))
    try:
        result = signals_fn(Account(query=case.query, domain=case.query), None)
        return score(case, result.signals, judge)
    except NotImplementedError as e:
        return EvalResult(case=case, error=f"not implemented: {e}")
    except Exception as e:  # one bad account shouldn't stop the suite
        return EvalResult(case=case, error=f"{type(e).__name__}: {e}")
    finally:
        set_settings(original)
