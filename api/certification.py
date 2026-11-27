"""Northica certificate service — core rules, storage-agnostic logic on SQLite.

Two gates, both enforced here and never by the client:
  1. a registered, email-verified learner who accepted the terms
  2. every slide of the course completed

The final assessment is recorded if a course uses one, but it is not a gate:
slide completion alone unlocks the certificate.

A certificate is issued once per (learner, course) and can be revoked, never edited.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

SCHEMA = Path(__file__).with_name("schema.sql")

WATCH_THRESHOLD = 95.0      # percent of the media a learner must actually reach


class NotEligible(Exception):
    """Raised when a certificate is requested for an incomplete learner."""

    def __init__(self, reasons: list[str]):
        self.reasons = reasons
        super().__init__("; ".join(reasons))


@dataclass(frozen=True)
class Certificate:
    id: int
    serial: str
    learner_id: int
    course_id: int
    name_printed: str
    issued_at: str
    status: str
    revoked_at: str | None = None
    revoke_reason: str | None = None


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def connect(db_path: str | Path = ":memory:") -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if not conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='learners'"
    ).fetchone():
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    # migration: attribution columns added after the first deploy
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(learners)")}
    if "source" not in cols:
        conn.execute("ALTER TABLE learners ADD COLUMN source TEXT")
    # migration: aggregate page views (added after the first deploy)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS pageviews ("
        "  path TEXT NOT NULL, day TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0,"
        "  PRIMARY KEY (path, day))"
    )
    return conn


# ────────────────────────────── registration ──────────────────────────────

def register_learner(conn, email, full_name, country, region, source: str | None = None) -> int:
    """Create the account. A certificate cannot exist without this."""
    if country not in ("CA", "US"):
        raise ValueError("country must be CA or US")
    if not full_name.strip():
        raise ValueError("a legal name is required for the certificate")
    cur = conn.execute(
        "INSERT INTO learners (email, full_name, country, region, registered_at, source) "
        "VALUES (?,?,?,?,?,?)",
        (email.strip().lower(), full_name.strip(), country, region.strip(), now(),
         (source or "direct")[:80]),
    )
    return int(cur.lastrowid)


def verify_email(conn, learner_id: int) -> None:
    conn.execute("UPDATE learners SET email_verified_at=? WHERE id=?", (now(), learner_id))


def accept_terms(conn, learner_id: int, marketing_opt_in: bool = False) -> None:
    conn.execute(
        "UPDATE learners SET terms_accepted_at=?, marketing_opt_in=? WHERE id=?",
        (now(), 1 if marketing_opt_in else 0, learner_id),
    )


# ────────────────────────────── progress ──────────────────────────────

def create_course(conn, code, title, country, slides: Iterable[tuple[str, str, int]]) -> int:
    """slides: iterable of (title, kind, duration_s)."""
    rows = list(slides)
    cur = conn.execute(
        "INSERT INTO courses (code, title, country, slides_total) VALUES (?,?,?,?)",
        (code, title, country, len(rows)),
    )
    course_id = int(cur.lastrowid)
    for i, (title, kind, duration) in enumerate(rows, start=1):
        conn.execute(
            "INSERT INTO slides (course_id, ord, title, kind, duration_s) VALUES (?,?,?,?,?)",
            (course_id, i, title, kind, duration),
        )
    return course_id


def record_watch(conn, learner_id: int, slide_id: int, watch_pct: float) -> bool:
    """Record the furthest point reached. Returns True when the slide counts as done."""
    watch_pct = max(0.0, min(100.0, float(watch_pct)))
    row = conn.execute(
        "SELECT watch_pct FROM progress WHERE learner_id=? AND slide_id=?",
        (learner_id, slide_id),
    ).fetchone()
    best = max(watch_pct, row["watch_pct"] if row else 0.0)
    completed = best >= WATCH_THRESHOLD
    conn.execute(
        "INSERT INTO progress (learner_id, slide_id, watch_pct, completed_at) VALUES (?,?,?,?) "
        "ON CONFLICT(learner_id, slide_id) DO UPDATE SET "
        "  watch_pct=excluded.watch_pct, "
        "  completed_at=CASE WHEN excluded.completed_at IS NOT NULL "
        "                    THEN excluded.completed_at ELSE progress.completed_at END",
        (learner_id, slide_id, best, now() if completed else None),
    )
    return completed


def record_assessment(conn, learner_id: int, course_id: int, score: float) -> bool:
    passed = float(score) >= PASS_MARK
    conn.execute(
        "INSERT INTO assessments (learner_id, course_id, score, passed_at) VALUES (?,?,?,?) "
        "ON CONFLICT(learner_id, course_id) DO UPDATE SET "
        "  score=excluded.score, "
        "  passed_at=CASE WHEN excluded.passed_at IS NOT NULL "
        "                 THEN excluded.passed_at ELSE assessments.passed_at END",
        (learner_id, course_id, float(score), now() if passed else None),
    )
    return passed


# ────────────────────────────── eligibility ──────────────────────────────

def eligibility(conn, learner_id: int, course_id: int) -> tuple[bool, list[str]]:
    """Why not, in plain words — the same list the learner sees."""
    reasons: list[str] = []

    learner = conn.execute(
        "SELECT email_verified_at, terms_accepted_at, full_name FROM learners WHERE id=?",
        (learner_id,),
    ).fetchone()
    if learner is None:
        return False, ["no such learner"]
    if not learner["email_verified_at"]:
        reasons.append("email address not verified")
    if not learner["terms_accepted_at"]:
        reasons.append("terms not accepted at registration")
    if not (learner["full_name"] or "").strip():
        reasons.append("no name on the registration")

    total = conn.execute(
        "SELECT slides_total FROM courses WHERE id=?", (course_id,)
    ).fetchone()
    if total is None:
        return False, ["no such course"]

    done = conn.execute(
        "SELECT COUNT(*) AS n FROM progress p JOIN slides s ON s.id = p.slide_id "
        "WHERE p.learner_id=? AND s.course_id=? AND p.completed_at IS NOT NULL",
        (learner_id, course_id),
    ).fetchone()["n"]

    if done < total["slides_total"]:
        reasons.append(f"{done} of {total['slides_total']} slides completed")

    return (not reasons), reasons


# ────────────────────────────── issuance ──────────────────────────────

def _next_serial(conn, country: str) -> str:
    """Allocate the next serial. The caller must already hold a write transaction."""
    year = datetime.now(timezone.utc).year
    scope = f"{year}:{country}"
    row = conn.execute("SELECT next_n FROM serial_counters WHERE scope=?", (scope,)).fetchone()
    n = row["next_n"] if row else 1
    if row:
        conn.execute("UPDATE serial_counters SET next_n=? WHERE scope=?", (n + 1, scope))
    else:
        conn.execute("INSERT INTO serial_counters (scope, next_n) VALUES (?,?)", (scope, n + 1))
    return f"NFA-{year}-{country}-{n:06d}"


def issue(conn, learner_id: int, course_id: int) -> Certificate:
    """Issue once. A second call for the same learner and course returns the first."""
    existing = conn.execute(
        "SELECT * FROM certificates WHERE learner_id=? AND course_id=?",
        (learner_id, course_id),
    ).fetchone()
    if existing:
        return Certificate(**dict(existing))

    ok, reasons = eligibility(conn, learner_id, course_id)
    if not ok:
        raise NotEligible(reasons)

    learner = conn.execute(
        "SELECT full_name, country FROM learners WHERE id=?", (learner_id,)
    ).fetchone()

    conn.execute("BEGIN IMMEDIATE")
    try:
        serial = _next_serial(conn, learner["country"])
        cur = conn.execute(
            "INSERT INTO certificates (serial, learner_id, course_id, name_printed, issued_at) "
            "VALUES (?,?,?,?,?)",
            (serial, learner_id, course_id, learner["full_name"].strip(), now()),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    row = conn.execute(
        "SELECT * FROM certificates WHERE id=?", (cur.lastrowid,)
    ).fetchone()
    return Certificate(**dict(row))


def revoke(conn, serial: str, reason: str) -> None:
    cur = conn.execute(
        "UPDATE certificates SET status='revoked', revoked_at=?, revoke_reason=? "
        "WHERE serial=? AND status='valid'",
        (now(), reason, serial),
    )
    if cur.rowcount == 0:
        raise LookupError(f"no valid certificate {serial}")


# ────────────────────────────── public verify ──────────────────────────────

def verify(conn, serial: str) -> dict | None:
    """Everything a public verification page may show. No email, no address, no learner id."""
    row = conn.execute(
        "SELECT c.serial, c.name_printed, c.issued_at, c.status, c.revoked_at, "
        "       co.title AS course, co.code AS course_code, l.country "
        "FROM certificates c "
        "JOIN courses co ON co.id = c.course_id "
        "JOIN learners l ON l.id = c.learner_id "
        "WHERE c.serial = ?",
        (serial,),
    ).fetchone()
    if row is None:
        return None
    return {
        "serial": row["serial"],
        "name": row["name_printed"],
        "course": row["course"],
        "course_code": row["course_code"],
        "country": row["country"],
        "issued": row["issued_at"][:10],
        "status": row["status"],
        "revoked_on": (row["revoked_at"] or "")[:10] or None,
    }


def issued_count(conn) -> dict:
    """The public counter. Only valid certificates count."""
    row = conn.execute(
        "SELECT COUNT(*) AS total, "
        "       SUM(CASE WHEN status='valid' THEN 1 ELSE 0 END) AS valid "
        "FROM certificates"
    ).fetchone()
    return {"total": row["total"], "valid": row["valid"] or 0}
