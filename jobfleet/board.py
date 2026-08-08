"""The shared job board.

When one friend finds a good role, everyone sees it -- and nobody double-applies
to the same req, because job ids are content fingerprints rather than per-machine
row numbers.

Transport is a plain JSON file in a folder you all sync (Dropbox, Drive, a git
repo, a network share). No server to run, no service to pay for, and if the
folder is missing the board simply no-ops.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from . import config, db


def board_path() -> Path | None:
    raw = os.environ.get("JOBFLEET_BOARD")
    return Path(raw).expanduser() if raw else None


def _read(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"jobs": {}, "claims": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"jobs": {}, "claims": {}}


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")
    tmp.replace(path)  # atomic, so a half-written board is never visible


def push(p: config.Profile, min_score: float = 0.5) -> int:
    """Publish this machine's good finds to the shared board."""
    path = board_path()
    if not path:
        return 0
    data = _read(path)
    added = 0
    for row in db.rows("SELECT * FROM jobs WHERE score >= ?", (min_score,)):
        if row["id"] in data["jobs"]:
            continue
        data["jobs"][row["id"]] = {
            "company": row["company"], "title": row["title"], "url": row["url"],
            "location": row["location"], "salary": row["salary"],
            "summary": (row["description"] or "")[:500],
            "found_by": row["found_by"], "found_at": row["found_at"],
        }
        added += 1
    _write(path, data)
    db.log("board_push", p.name, added=added)
    return added


def pull(p: config.Profile) -> int:
    """Bring everyone else's finds into this machine's local database."""
    path = board_path()
    if not path:
        return 0
    data = _read(path)
    added = 0
    for jid, j in data.get("jobs", {}).items():
        exists = db.rows("SELECT 1 FROM jobs WHERE id=?", (jid,))
        if exists:
            continue
        db.save_job({**j, "id": jid, "source": "shared_board"}, found_by=j.get("found_by", "friend"))
        added += 1
    db.log("board_pull", p.name, added=added)
    return added


def claim(p: config.Profile, job_id: str) -> bool:
    """Take a job so no friend applies to it twice.

    Last-writer-wins on a synced file: if two people claim within one sync
    interval, both may see themselves as the owner. That is an acceptable
    failure -- two applications to one req is mildly awkward, not harmful --
    and avoiding it entirely would mean running a server.
    """
    path = board_path()
    if not path:
        return True
    data = _read(path)
    holder = data.setdefault("claims", {}).get(job_id)
    if holder and holder["by"] != p.name:
        return False
    data["claims"][job_id] = {"by": p.name, "at": time.time()}
    _write(path, data)
    return True


def summary() -> dict[str, Any]:
    path = board_path()
    if not path:
        return {"enabled": False, "hint": "set JOBFLEET_BOARD to a synced folder path"}
    data = _read(path)
    claims = data.get("claims", {})
    by_person: dict[str, int] = {}
    for c in claims.values():
        by_person[c["by"]] = by_person.get(c["by"], 0) + 1
    return {
        "enabled": True,
        "path": str(path),
        "jobs": len(data.get("jobs", {})),
        "claimed": len(claims),
        "claims_by_person": by_person,
    }
