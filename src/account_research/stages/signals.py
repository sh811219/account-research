"""Stage 2: evidence the account could use Devin today -> list[Signal].

TODO(planning): signal taxonomy, scoring, and the bar for dropping weak signals.
"""

from __future__ import annotations

from ..models import Account, CompanyProfile, Signal


def run(account: Account, profile: CompanyProfile | None) -> list[Signal]:
    raise NotImplementedError("signal detection is not designed yet; see docs/PLANNING.md")
