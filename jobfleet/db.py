"""Local sqlite store: jobs, applications, contacts, drafts, events.

One file per machine at ~/.jobfleet/jobfleet.db. The shared board (see board.py)
syncs a subset of `jobs` between friends; everything else stays local.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from typing import Any, Iterable

from . import config

# Workers share one connection, so every write goes through this lock.
_lock = threading.RLock()

_DDL = """
CREATE TABLE IF NOT EXISTS jobs (
  id TEXT PRIMARY KEY,          -- fingerprint(company, title, url)
  company TEXT, title TEXT, url TEXT, location TEXT,
  source TEXT, salary TEXT, description TEXT,
  score REAL DEFAULT 0, reason TEXT,
  found_by TEXT, found_at REAL
);
CREATE TABLE IF NOT EXISTS applications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL, profile TEXT NOT NULL,
  status TEXT NOT NULL,         -- queued|filled|submitted|failed|skipped
  variant TEXT, resume_path TEXT, screenshot TEXT,
  detail TEXT, at REAL,
  UNIQUE(job_id, profile)
);
CREATE TABLE IF NOT EXISTS contacts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT, company TEXT, name TEXT, role TEXT,
  email TEXT, email_confidence REAL DEFAULT 0,
  linkedin TEXT, evidence TEXT, at REAL,
  UNIQUE(company, email)
);
CREATE TABLE IF NOT EXISTS drafts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contact_id INTEGER, job_id TEXT, profile TEXT,
  subject TEXT, body TEXT, variant TEXT,
  status TEXT DEFAULT 'drafted',   -- drafted|sent|replied
  location TEXT, at REAL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT, profile TEXT, job_id TEXT, payload TEXT, at REAL
);
CREATE INDEX IF NOT EXISTS app_profile ON applications(profile, status);
CREATE INDEX IF NOT EXISTS ev_kind ON events(kind, at);
"""

_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.home() / "jobfleet.db", check_same_thread=False)
        _conn.row_factory = sqlite3.Row
        _conn.executescript(_DDL)
        _conn.commit()
    return _conn


def write(sql: str, args: Iterable[Any] = ()) -> sqlite3.Cursor:
    """Every mutation goes through here so concurrent workers cannot interleave."""
    with _lock:
        cur = conn().execute(sql, tuple(args))
        conn().commit()
        return cur


def field(job: Any, key: str, default: str = "") -> str:
    """Read a key off a job whether it is a dict (from discover) or a sqlite Row
    (from the database). A dict raises KeyError and a Row raises IndexError for a
    missing key, so callers that handle only one of those break on the other."""
    try:
        value = job[key]
    except (KeyError, IndexError, TypeError):
        return default
    return default if value is None else value


def fingerprint(company: str, title: str, url: str = "") -> str:
    """Stable job id. Two friends who find the same req produce the same id,
    which is what makes cross-person dedupe work."""
    base = f"{company.strip().lower()}|{title.strip().lower()}"
    if url:
        base += "|" + url.split("?")[0].rstrip("/").lower()
    return hashlib.sha256(base.encode()).hexdigest()[:20]


def save_job(job: dict[str, Any], found_by: str) -> str:
    jid = job.get("id") or fingerprint(job.get("company", ""), job.get("title", ""), job.get("url", ""))
    write(
        """INSERT OR IGNORE INTO jobs
           (id, company, title, url, location, source, salary, description, score, reason, found_by, found_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            jid, job.get("company", ""), job.get("title", ""), job.get("url", ""),
            job.get("location", ""), job.get("source", ""), job.get("salary", ""),
            job.get("description", ""), job.get("score", 0), job.get("reason", ""),
            found_by, time.time(),
        ),
    )
    return jid


def score_job(job_id: str, score: float, reason: str) -> None:
    write("UPDATE jobs SET score=?, reason=? WHERE id=?", (score, reason, job_id))


def unapplied(profile: str, limit: int = 50, min_score: float = 0.0) -> list[sqlite3.Row]:
    return conn().execute(
        """SELECT j.* FROM jobs j
           LEFT JOIN applications a ON a.job_id = j.id AND a.profile = ?
           WHERE a.id IS NULL AND j.score >= ?
           ORDER BY j.score DESC, j.found_at DESC LIMIT ?""",
        (profile, min_score, limit),
    ).fetchall()


def record_application(job_id: str, profile: str, status: str, /, **extra: Any) -> None:
    """Positional-only for the same reason as `log`: callers splat a result dict
    that carries its own `job_id` and `status` keys."""
    write(
        """INSERT INTO applications (job_id, profile, status, variant, resume_path, screenshot, detail, at)
           VALUES (?,?,?,?,?,?,?,?)
           ON CONFLICT(job_id, profile) DO UPDATE SET
             status=excluded.status, screenshot=excluded.screenshot,
             detail=excluded.detail, at=excluded.at""",
        (
            job_id, profile, status, extra.get("variant", ""), extra.get("resume_path", ""),
            extra.get("screenshot", ""), extra.get("detail", ""), time.time(),
        ),
    )


def applied_today(profile: str) -> int:
    cutoff = time.time() - 86400
    return conn().execute(
        "SELECT COUNT(*) FROM applications WHERE profile=? AND status='submitted' AND at>?",
        (profile, cutoff),
    ).fetchone()[0]


def drafted_today(profile: str) -> int:
    cutoff = time.time() - 86400
    return conn().execute(
        "SELECT COUNT(*) FROM drafts WHERE profile=? AND at>?", (profile, cutoff)
    ).fetchone()[0]


def save_contact(c: dict[str, Any]) -> int | None:
    cur = write(
        """INSERT OR IGNORE INTO contacts
           (job_id, company, name, role, email, email_confidence, linkedin, evidence, at)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            c.get("job_id", ""), c.get("company", ""), c.get("name", ""), c.get("role", ""),
            c.get("email", ""), c.get("email_confidence", 0), c.get("linkedin", ""),
            json.dumps(c.get("evidence", [])), time.time(),
        ),
    )
    if cur.lastrowid:
        return cur.lastrowid
    row = conn().execute(
        "SELECT id FROM contacts WHERE company=? AND email=?", (c.get("company", ""), c.get("email", ""))
    ).fetchone()
    return row["id"] if row else None


def save_draft(d: dict[str, Any]) -> int:
    cur = write(
        """INSERT INTO drafts (contact_id, job_id, profile, subject, body, variant, location, at)
           VALUES (?,?,?,?,?,?,?,?)""",
        (
            d.get("contact_id"), d.get("job_id", ""), d.get("profile", ""), d.get("subject", ""),
            d.get("body", ""), d.get("variant", ""), d.get("location", ""), time.time(),
        ),
    )
    return cur.lastrowid


def log(kind: str, profile: str = "", job_id: str = "", /, **payload: Any) -> None:
    """Append an event.

    The three leading parameters are positional-only on purpose. Callers pass
    arbitrary payloads (`**result`, `**contact`), and those dicts routinely carry
    their own `kind` or `job_id` keys -- without the `/` those collide with the
    parameter names and raise TypeError at runtime, in exactly the paths that
    only execute during a real run.
    """
    write(
        "INSERT INTO events (kind, profile, job_id, payload, at) VALUES (?,?,?,?,?)",
        (kind, profile, job_id, json.dumps(payload, default=str), time.time()),
    )


def rows(sql: str, args: Iterable[Any] = ()) -> list[sqlite3.Row]:
    return conn().execute(sql, tuple(args)).fetchall()
