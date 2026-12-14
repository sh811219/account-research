"""Backtest the signals stage against known Devin customers (evals/accounts.json).

Each test account runs in blind mode, so Devin/Cognition sources are blocked and
the agent must find the underlying need itself. Scoring:

  recall     share of the customer's known use cases the agent surfaced
             (only medium/high strength signals count)
  leaked     signals citing a blocked domain or mentioning Devin/Cognition:
             these are cheating, not evidence, and fail the account
  extra      surfaced use cases the story doesn't mention. Not wrong (the story
             is one deal, not the full picture), but reviewed by hand.
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass, field
from pathlib import Path

from .config import REPO_ROOT, get_settings, set_settings
from .models import Account, Confidence, Signal, UseCase

ACCOUNTS_FILE = REPO_ROOT / "evals" / "accounts.json"
LEAK_TERMS = ("devin", "cognition", "windsurf")


@dataclass
class EvalCase:
    id: str
    query: str
    expected: set[UseCase]
    story: str = ""


@dataclass
class EvalResult:
    case: EvalCase
    found: set[UseCase] = field(default_factory=set)
    leaked: list[str] = field(default_factory=list)
    n_signals: int = 0
    error: str | None = None

    @property
    def recall(self) -> float:
        return len(self.found & self.case.expected) / len(self.case.expected)

    @property
    def extra(self) -> set[UseCase]:
        return self.found - self.case.expected

    @property
    def passed(self) -> bool:
        return self.error is None and not self.leaked and self.recall > 0


def load_cases(path: Path = ACCOUNTS_FILE) -> list[EvalCase]:
    data = json.loads(path.read_text())
    return [
        EvalCase(id=a["id"], query=a["query"], expected={UseCase(u) for u in a["expected"]},
                 story=a.get("story", ""))
        for a in data["accounts"]
    ]


def _is_leak(sig: Signal) -> bool:
    blocked = get_settings().blind_domains
    text = f"{sig.claim} {sig.why_it_matters}".lower()
    if any(t in text for t in LEAK_TERMS):
        return True
    return any(any(d in src.url for d in blocked) for src in sig.sources)


def score(case: EvalCase, signals: list[Signal]) -> EvalResult:
    r = EvalResult(case=case, n_signals=len(signals))
    for s in signals:
        if _is_leak(s):
            r.leaked.append(s.claim)
        elif s.strength in (Confidence.high, Confidence.medium):
            r.found.add(s.use_case)
    return r


def run_case(case: EvalCase, signals_fn) -> EvalResult:
    original = get_settings()
    set_settings(dataclasses.replace(original, blind=True))
    try:
        return score(case, signals_fn(Account(query=case.query, domain=case.query), None))
    except NotImplementedError as e:
        return EvalResult(case=case, error=f"not implemented: {e}")
    except Exception as e:  # one bad account shouldn't stop the suite
        return EvalResult(case=case, error=f"{type(e).__name__}: {e}")
    finally:
        set_settings(original)
