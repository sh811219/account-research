"""Stage 3: buying center and direct reports -> list[Contact].

TODO(planning): which roles matter, how to infer reporting lines, confidence rules.
"""

from __future__ import annotations

from ..models import Account, CompanyProfile, Contact, Signal


def run(account: Account, profile: CompanyProfile | None, signals: list[Signal]) -> list[Contact]:
    raise NotImplementedError("contact discovery is not designed yet; see docs/PLANNING.md")
