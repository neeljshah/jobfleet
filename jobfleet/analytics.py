"""What actually gets replies.

Every resume and every email is written under a named variant. Outcomes are
recorded against the variant, so after a few hundred applications across a few
friends the system knows which angle works -- and starts favouring it.

Selection is epsilon-greedy: 20% of the time pick at random to keep learning,
otherwise pick the current leader. A variant with fewer than `MIN_TRIALS`
results is treated as unknown rather than good or bad, so one lucky reply does
not lock in a bad angle.
"""
from __future__ import annotations

import random
from typing import Any

from . import db

EPSILON = 0.2
MIN_TRIALS = 8

VARIANTS: dict[str, dict[str, str]] = {
    "resume": {
        "impact": "Lead every bullet with the outcome and the number, then the action that produced it.",
        "keywords": "Mirror the posting's exact vocabulary and required technologies, prominently and early.",
        "narrative": "Open with a two-line summary framing the candidate's trajectory toward exactly this role.",
        "compact": "Cut ruthlessly to one dense page of only what this posting asks for.",
    },
    "email": {
        "specific": "Open on one concrete detail about their team or a recent thing they shipped or wrote.",
        "problem": "Name a problem the role implies they have, and the closest thing the candidate has solved.",
        "brief": "Four sentences total. Who I am, what I did, why you, one small ask.",
        "referral": "Ask who the right person is rather than asking for the job, making it easy to forward.",
    },
}

# Outcomes worth counting, and what each is worth when ranking a variant.
# "sent" is a trial with no result yet -- it counts toward the denominator, so a
# variant that goes out often and never gets a reply correctly ranks low.
WEIGHTS = {"sent": 0.0, "reply": 1.0, "interview": 3.0, "offer": 10.0, "rejection": 0.0}
OUTCOMES = tuple(WEIGHTS)


def pick_variant(kind: str, profile: str) -> str:
    options = list(VARIANTS[kind])
    if random.random() < EPSILON:
        return random.choice(options)
    ranked = rank(kind)
    for name, stats in ranked:
        if stats["trials"] >= MIN_TRIALS:
            return name
    # Nothing has enough data yet -- spread trials over the least-tried option.
    counts = {name: stats["trials"] for name, stats in ranked}
    return min(options, key=lambda o: counts.get(o, 0))


def record(kind: str, variant: str, outcome: str, *, profile: str = "", job_id: str = "") -> None:
    """Log a result. `outcome` is one of WEIGHTS, or 'sent' for a trial with no
    result yet."""
    db.log("outcome", profile, job_id, kind=kind, variant=variant, outcome=outcome)


def _tally(kind: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {v: {"trials": 0, "score": 0.0, "by_outcome": {}} for v in VARIANTS[kind]}
    for row in db.rows("SELECT payload FROM events WHERE kind='outcome'"):
        import json

        p = json.loads(row["payload"])
        if p.get("kind") != kind:
            continue
        v = p.get("variant")
        if v not in out:
            continue
        out[v]["trials"] += 1
        outcome = p.get("outcome", "sent")
        out[v]["by_outcome"][outcome] = out[v]["by_outcome"].get(outcome, 0) + 1
        out[v]["score"] += WEIGHTS.get(outcome, 0.0)
    for stats in out.values():
        stats["rate"] = round(stats["score"] / stats["trials"], 3) if stats["trials"] else 0.0
    return out


def rank(kind: str) -> list[tuple[str, dict[str, Any]]]:
    return sorted(_tally(kind).items(), key=lambda kv: kv[1]["rate"], reverse=True)


def report() -> dict[str, Any]:
    """Everything worth knowing about how the system is performing."""
    apps = db.rows("SELECT profile, status, COUNT(*) n FROM applications GROUP BY profile, status")
    drafts = db.rows("SELECT profile, status, COUNT(*) n FROM drafts GROUP BY profile, status")
    return {
        "applications": {f"{r['profile']}/{r['status']}": r["n"] for r in apps},
        "drafts": {f"{r['profile']}/{r['status']}": r["n"] for r in drafts},
        "resume_variants": dict(rank("resume")),
        "email_variants": dict(rank("email")),
        "best_resume_angle": rank("resume")[0][0] if rank("resume") else None,
        "best_email_angle": rank("email")[0][0] if rank("email") else None,
    }


def mark(kind: str, job_id: str, outcome: str) -> bool:
    """Record a real-world result against whatever variant was used for that job.

    Call this when a reply or interview lands -- it is what turns the variant
    table from a log into a feedback loop.
    """
    table = "applications" if kind == "resume" else "drafts"
    row = db.rows(f"SELECT profile, variant FROM {table} WHERE job_id=? LIMIT 1", (job_id,))
    if not row:
        return False
    record(kind, row[0]["variant"] or "", outcome, profile=row[0]["profile"], job_id=job_id)
    if kind == "email":
        db.write("UPDATE drafts SET status=? WHERE job_id=?", (outcome, job_id))
    return True


def export_csv(path: str = "") -> str:
    """Every application and draft as one CSV, for your own records or a
    spreadsheet. Nothing here is proprietary -- it is your job search."""
    import csv
    import time as _time

    from . import config

    target = path or str(config.home() / f"jobfleet-{_time.strftime('%Y-%m-%d')}.csv")
    rows = db.rows(
        """SELECT j.company, j.title, j.location, j.url, j.score, j.reason,
                  a.profile, a.status AS application, a.variant AS resume_angle,
                  a.detail, a.at AS applied_at,
                  c.name AS contact, c.email AS contact_email, c.email_confidence,
                  d.subject AS email_subject, d.status AS email_status, d.variant AS email_angle
           FROM jobs j
           LEFT JOIN applications a ON a.job_id = j.id
           LEFT JOIN drafts d ON d.job_id = j.id
           LEFT JOIN contacts c ON c.id = d.contact_id
           ORDER BY j.score DESC"""
    )
    with open(target, "w", newline="", encoding="utf-8") as fh:
        if not rows:
            fh.write("no data yet\n")
            return target
        writer = csv.DictWriter(fh, fieldnames=rows[0].keys())
        writer.writeheader()
        for r in rows:
            row = dict(r)
            if row.get("applied_at"):
                row["applied_at"] = _time.strftime("%Y-%m-%d %H:%M", _time.localtime(row["applied_at"]))
            writer.writerow(row)
    return target
