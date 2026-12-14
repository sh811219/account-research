"""Runtime settings. Everything is overridable by environment variable."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    # Reasoning, synthesis and message drafting.
    main_model: str = os.getenv("ACCT_MAIN_MODEL", "claude-opus-5-5")
    # Bulk reading: summarizing pages, filtering job posts, etc.
    fast_model: str = os.getenv("ACCT_FAST_MODEL", "claude-haiku-5-5")
    effort: str = os.getenv("ACCT_EFFORT", "high")

    data_dir: Path = field(
        default_factory=lambda: Path(os.getenv("ACCT_DATA_DIR", REPO_ROOT / "data"))
    )
    knowledge_dir: Path = field(
        default_factory=lambda: Path(os.getenv("ACCT_KNOWLEDGE_DIR", REPO_ROOT / "knowledge"))
    )

    # "live": hit the network and record. "replay": only read the cache; a miss is an error.
    cache_mode: str = os.getenv("ACCT_CACHE_MODE", "live")

    github_token: str | None = os.getenv("GITHUB_TOKEN")

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "feedback.db"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def set_settings(s: Settings) -> None:
    global _settings
    _settings = s
