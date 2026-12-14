"""SQLite store for runs, message drafts and rep feedback.

Feedback is the raw material for learning: `acct learn` distills it into
knowledge/lessons.md, which the drafting stage reads on every run.
"""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator

from .config import get_settings
from .models import MessageDraft

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id     TEXT PRIMARY KEY,
  account    TEXT NOT NULL,
  created_at TEXT NOT NULL,
  report_path TEXT
);
CREATE TABLE IF NOT EXISTS drafts (
  draft_id     TEXT PRIMARY KEY,
  run_id       TEXT NOT NULL REFERENCES runs(run_id),
  contact_name TEXT NOT NULL,
  channel      TEXT NOT NULL,
  subject      TEXT,
  body         TEXT NOT NULL,
  created_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS feedback (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  draft_id    TEXT REFERENCES drafts(draft_id),
  run_id      TEXT,
  rating      INTEGER,          -- 1..5, nullable for comment-only feedback
  comment     TEXT,
  edited_body TEXT,             -- what the rep actually sent, if they changed it
  created_at  TEXT NOT NULL,
  distilled   INTEGER NOT NULL DEFAULT 0  -- 1 once folded into lessons.md
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = get_settings().db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def new_run(account: str, report_path: str | None = None) -> str:
    run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    with connect() as c:
        c.execute("INSERT INTO runs VALUES (?,?,?,?)", (run_id, account, _now(), report_path))
    return run_id


def save_draft(run_id: str, d: MessageDraft) -> str:
    draft_id = d.draft_id or uuid.uuid4().hex[:8]
    with connect() as c:
        c.execute(
            "INSERT OR REPLACE INTO drafts VALUES (?,?,?,?,?,?,?)",
            (draft_id, run_id, d.contact_name, d.channel, d.subject, d.body, _now()),
        )
    return draft_id


def add_feedback(
    *, draft_id: str | None = None, run_id: str | None = None,
    rating: int | None = None, comment: str | None = None, edited_body: str | None = None,
) -> None:
    with connect() as c:
        c.execute(
            "INSERT INTO feedback (draft_id, run_id, rating, comment, edited_body, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (draft_id, run_id, rating, comment, edited_body, _now()),
        )


def undistilled_feedback() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT f.*, d.contact_name, d.channel, d.subject, d.body"
            " FROM feedback f LEFT JOIN drafts d USING (draft_id)"
            " WHERE f.distilled = 0 ORDER BY f.id"
        ).fetchall()
    return [dict(r) for r in rows]


def mark_distilled(ids: list[int]) -> None:
    with connect() as c:
        c.executemany("UPDATE feedback SET distilled = 1 WHERE id = ?", [(i,) for i in ids])


def top_rated_drafts(limit: int = 5) -> list[dict]:
    """Best-rated messages, used as few-shot examples when drafting."""
    with connect() as c:
        rows = c.execute(
            "SELECT d.*, f.rating, f.edited_body FROM feedback f JOIN drafts d USING (draft_id)"
            " WHERE f.rating >= 4 ORDER BY f.rating DESC, f.id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
