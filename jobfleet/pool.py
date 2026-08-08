"""Run independent work in parallel, without losing the kill switch.

A cycle is mostly waiting on the network: forty search queries, twenty resume
rewrites, ten rounds of people research. Done one at a time that is twenty-plus
minutes of a machine doing nothing. Done six at a time it is two or three.

The rules that make this safe:
  - The kill switch is checked before every item, so `jobfleet stop` still stops
    within one in-flight request instead of at the end of the batch.
  - One item failing never kills the batch. Failures come back as None and are
    logged, because a single unreachable posting should not end a run.
  - Order is preserved, so callers can zip results back onto their inputs.
"""
from __future__ import annotations

import concurrent.futures
import os
from typing import Any, Callable, Iterable, Sequence, TypeVar

from . import config

T = TypeVar("T")
R = TypeVar("R")

# Six is comfortably under the API's per-minute limits for a personal key while
# still turning a 20-minute cycle into a 3-minute one. Override if your tier
# allows more: JOBFLEET_WORKERS=12
DEFAULT_WORKERS = int(os.environ.get("JOBFLEET_WORKERS", "6"))


def par_map(
    fn: Callable[[T], R],
    items: Sequence[T],
    *,
    workers: int = DEFAULT_WORKERS,
    label: str = "work",
    on_error: Callable[[T, Exception], Any] | None = None,
) -> list[R | None]:
    """Map `fn` over `items` in parallel. Returns results in input order.

    Failed items are None. Halting via the kill switch leaves the remaining
    items as None too -- a partial batch is a valid outcome here.
    """
    if not items:
        return []
    if len(items) == 1 or workers <= 1:
        return [_safe(fn, items[0], label, on_error)]

    results: list[R | None] = [None] * len(items)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_safe, fn, item, label, on_error): i for i, item in enumerate(items)}
        for future in concurrent.futures.as_completed(futures):
            results[futures[future]] = future.result()
    return results


def _safe(fn, item, label, on_error):
    from . import db

    if config.stopped():
        return None
    try:
        return fn(item)
    except config.Halted:
        return None
    except Exception as exc:
        db.log("parallel_error", label=label, error=f"{type(exc).__name__}: {exc}"[:300])
        if on_error:
            return on_error(item, exc)
        return None


def kept(results: Iterable[R | None]) -> list[R]:
    """Drop the failures. Use when you just want whatever came back."""
    return [r for r in results if r is not None]
