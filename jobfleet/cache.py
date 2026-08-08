"""Disk cache. One sqlite file, TTL per entry, keyed by a hash of the inputs.

Used for LLM responses, web fetches, and search results -- anything that costs
money or latency and doesn't change minute to minute.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from typing import Any

from . import config

# One connection shared across worker threads, so every write goes through this.
# sqlite will not serialize concurrent writes on a shared connection for us.
_lock = threading.RLock()

_DDL = """
CREATE TABLE IF NOT EXISTS cache (
  k TEXT PRIMARY KEY,
  ns TEXT NOT NULL,
  v TEXT NOT NULL,
  born REAL NOT NULL,
  dies REAL NOT NULL,
  hits INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS cache_dies ON cache(dies);
"""

_conn: sqlite3.Connection | None = None


def conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        _conn = sqlite3.connect(config.home() / "cache.db", check_same_thread=False)
        _conn.executescript(_DDL)
        _conn.commit()
    return _conn


def key(namespace: str, payload: Any) -> str:
    blob = json.dumps(payload, sort_keys=True, default=str)
    return f"{namespace}:{hashlib.sha256(blob.encode()).hexdigest()[:32]}"


def get(k: str) -> Any | None:
    with _lock:
        row = conn().execute("SELECT v, dies FROM cache WHERE k=?", (k,)).fetchone()
        if not row:
            return None
        if row[1] < time.time():
            conn().execute("DELETE FROM cache WHERE k=?", (k,))
            conn().commit()
            return None
        conn().execute("UPDATE cache SET hits=hits+1 WHERE k=?", (k,))
        conn().commit()
        return json.loads(row[0])


def put(k: str, value: Any, ttl: float = 86400.0) -> None:
    now = time.time()
    with _lock:
        conn().execute(
            "INSERT OR REPLACE INTO cache (k, ns, v, born, dies, hits) VALUES (?,?,?,?,?,0)",
            (k, k.split(":", 1)[0], json.dumps(value, default=str), now, now + ttl),
        )
        conn().commit()


def memo(namespace: str, payload: Any, produce, ttl: float = 86400.0) -> Any:
    """get-or-compute. `produce` is a zero-arg callable."""
    k = key(namespace, payload)
    hit = get(k)
    if hit is not None:
        return hit
    value = produce()
    put(k, value, ttl)
    return value


def sweep() -> int:
    with _lock:
        cur = conn().execute("DELETE FROM cache WHERE dies < ?", (time.time(),))
        conn().commit()
        return cur.rowcount


def stats() -> dict[str, Any]:
    rows = conn().execute(
        "SELECT ns, COUNT(*), SUM(hits) FROM cache GROUP BY ns ORDER BY 2 DESC"
    ).fetchall()
    return {
        "entries": sum(r[1] for r in rows),
        "hits": sum(r[2] or 0 for r in rows),
        "by_namespace": {r[0]: {"entries": r[1], "hits": r[2] or 0} for r in rows},
    }
