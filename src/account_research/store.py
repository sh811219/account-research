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
CREATE TABLE IF NOT EXISTS verdicts (  -- one per person per reviewer, set draft by draft
  run_id     TEXT NOT NULL,
  contact    TEXT NOT NULL,
  reviewer   TEXT NOT NULL,
  verdict    TEXT NOT NULL,      -- send | edit | dont
  created_at TEXT NOT NULL,
  PRIMARY KEY (run_id, contact, reviewer)
);
CREATE TABLE IF NOT EXISTS reviews (
  run_id     TEXT NOT NULL,
  reviewer   TEXT NOT NULL,
  account    TEXT NOT NULL,
  people     INTEGER NOT NULL,
  send       INTEGER NOT NULL,   -- send as is
  edit       INTEGER NOT NULL,   -- send with edits
  dont       INTEGER NOT NULL,   -- don't send
  score      REAL NOT NULL,      -- 0-100: send 1, edit 0.5, don't 0, averaged
  flagged    INTEGER NOT NULL,   -- drafts code had flagged before the review
  created_at TEXT NOT NULL,
  PRIMARY KEY (run_id, reviewer)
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


def last_comment(draft_id: str | None) -> str | None:
    """The latest feedback comment on a draft, e.g. why it wasn't sent."""
    if not draft_id:
        return None
    with connect() as c:
        row = c.execute("SELECT comment FROM feedback WHERE draft_id=? ORDER BY id DESC LIMIT 1",
                        (draft_id,)).fetchone()
    return row[0] if row else None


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
    """Few-shot examples for drafting: drafts a rep approved as they were, and drafts a rep edited
    (their version is the one they'd send). Only each draft's latest verdict counts, so a draft
    edited and then rejected isn't an example. Edited versions come first: they show what a rep
    actually wants, not just what they accepted."""
    with connect() as c:
        rows = c.execute(
            "SELECT d.*, f.rating, f.edited_body FROM feedback f JOIN drafts d USING (draft_id)"
            " WHERE f.id = (SELECT MAX(id) FROM feedback WHERE draft_id = f.draft_id AND rating IS NOT NULL)"
            " AND (f.rating >= 4 OR (f.rating >= 3 AND f.edited_body IS NOT NULL))"
            " ORDER BY f.edited_body IS NOT NULL DESC, f.rating DESC, f.id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def has_review(run_id: str, reviewer: str) -> bool:
    with connect() as c:
        return c.execute("SELECT 1 FROM reviews WHERE run_id = ? AND reviewer = ?",
                         (run_id, reviewer)).fetchone() is not None


def save_review(**row) -> None:
    with connect() as c:
        c.execute("INSERT INTO reviews VALUES (:run_id, :reviewer, :account, :people, :send, :edit, :dont,"
                  " :score, :flagged, :created_at)", {**row, "created_at": _now()})


def reviews(account: str | None = None) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM reviews WHERE ? IS NULL OR account = ? ORDER BY run_id, reviewer",
                         (account, account)).fetchall()
    return [dict(r) for r in rows]


def set_verdict(run_id: str, contact: str, reviewer: str, verdict: str | None) -> None:
    """Record (or with None, clear) one person's verdict; reviewers go draft by draft."""
    with connect() as c:
        c.execute("DELETE FROM verdicts WHERE run_id = ? AND contact = ? AND reviewer = ?",
                  (run_id, contact, reviewer))
        if verdict:
            c.execute("INSERT INTO verdicts VALUES (?,?,?,?,?)", (run_id, contact, reviewer, verdict, _now()))


def verdicts(run_id: str, reviewer: str) -> dict[str, str]:
    with connect() as c:
        rows = c.execute("SELECT contact, verdict FROM verdicts WHERE run_id = ? AND reviewer = ?",
                         (run_id, reviewer)).fetchall()
    return {r["contact"]: r["verdict"] for r in rows}


def refresh_review(run_id: str, reviewer: str, account: str, people: int, flagged: int) -> dict | None:
    """The run's score from the verdicts given so far (unreviewed drafts don't count)."""
    v = list(verdicts(run_id, reviewer).values())
    with connect() as c:
        c.execute("DELETE FROM reviews WHERE run_id = ? AND reviewer = ?", (run_id, reviewer))
    if not v:
        return None
    points = {"send": 1.0, "edit": 0.5, "dont": 0.0}
    row = dict(run_id=run_id, reviewer=reviewer, account=account, people=people,
               send=v.count("send"), edit=v.count("edit"), dont=v.count("dont"),
               score=round(100 * sum(points[x] for x in v) / len(v), 1), flagged=flagged)
    save_review(**row)
    return row
