"""Per-workspace cache of file-only activity computations (issue #20).

Only results that depend solely on a parsed activity's file live here: basic
statistics, best efforts, pace load, heart-rate zones (the maximum heart rate
is part of their key), the intensity zone grouping and the route preview.
Anything that depends on RPE, notes or the profile stays out, or includes that
value in its key. The cache is bound to a request through a ContextVar and is
cleared with the workspace's parsed activities whenever the file signature
changes or the account is deleted.
"""

from __future__ import annotations

import threading
from contextvars import ContextVar, Token
from typing import Any, Callable

from . import activity as activity_mod


class ActivityCache:
    """File-only results for one workspace's parsed activities."""

    def __init__(self) -> None:
        self._values: dict[tuple[str, str], Any] = {}
        self._lock = threading.Lock()

    def get_or_compute(
        self, kind: str, activity_id: str, compute: Callable[[], Any]
    ) -> Any:
        """Return the cached value for ``(kind, activity_id)``, computing once."""
        key = (kind, activity_id)
        with self._lock:
            if key in self._values:
                return self._values[key]
        value = compute()
        with self._lock:
            stored = self._values.setdefault(key, value)
        return stored

    def clear(self) -> None:
        """Drop every cached value, e.g. when the files are rescanned."""
        with self._lock:
            self._values.clear()


_current: ContextVar[ActivityCache | None] = ContextVar(
    "coach_activity_cache", default=None
)


def current_cache() -> ActivityCache | None:
    """The cache bound to the current request, or None outside a request."""
    return _current.get()


def set_current_cache(cache: ActivityCache) -> Token:
    """Bind ``cache`` to the current context; returns a reset token."""
    return _current.set(cache)


def reset_current_cache(token: Token) -> None:
    """Undo :func:`set_current_cache` once the request is done."""
    _current.reset(token)


def memo(kind: str, activity_id: str, compute: Callable[[], Any]) -> Any:
    """Compute ``compute()`` once per ``(kind, activity_id)`` when cached."""
    cache = _current.get()
    if cache is None:
        return compute()
    return cache.get_or_compute(kind, activity_id, compute)


def stats(activity) -> dict:
    """``activity.compute_stats`` cached for the current workspace."""
    return memo("stats", activity.id, lambda: activity_mod.compute_stats(activity))


def best_efforts(activity) -> list[dict]:
    """``analysis.compute_best_efforts`` cached for the current workspace."""
    from . import analysis as analysis_mod

    return memo(
        "best_efforts",
        activity.id,
        lambda: analysis_mod.compute_best_efforts(activity),
    )


def route_preview(activity, max_points: int) -> list[list[float]]:
    """``activity.route_preview`` cached per activity and point budget."""
    return memo(
        f"route_preview:{max_points}",
        activity.id,
        lambda: activity_mod.route_preview(activity.points, max_points=max_points),
    )
