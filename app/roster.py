"""The coach-facing projection of an athlete's data (ADR-0014).

Everything a coach can read is built field by field here; a test pins the exact
key set, so a field appears only when the ADR is amended. Pure over
``coaching.*`` and the workspace's ``Store``: no FastAPI, no tenancy, no
``main``. GPS tracks, notes, weights, nutrition, check-ins, pain detail and
activity identifiers never enter a payload.

Flags are derived, not modelled: ``sharp_increase`` from the ACWR band and
``recurring_pain`` when the opt-in pain flag is on and the pain count reaches
``PAIN_FLAG_RECURRING_REPORTS``.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Mapping, Sequence

from . import coaching
from .activity import compute_stats, is_running
from .config import (
    PAIN_FLAG_DAYS,
    PAIN_FLAG_RECURRING_REPORTS,
    ROSTER_ACTIVITY_LIMIT,
    ROSTER_WINDOW_DAYS,
)
from .dates import local_date
from .parsers import Activity
from .store import Store

# Shown when the athlete never set a profile name.
DEFAULT_ATHLETE_NAME = "Athlete"


def _dated(activities: Sequence[Activity]) -> list[tuple[date, Activity]]:
    """Activities with a start time, oldest first, paired with their local date."""
    items = [
        (activity.start_time, activity)
        for activity in activities
        if activity.start_time is not None and is_running(activity)
    ]
    items.sort(key=lambda item: item[1].start_time)
    return [(local_date(start), activity) for start, activity in items]


def _pain_reports_14d(
    feedback: Mapping[str, dict], dated: Sequence[tuple[date, Activity]], today: date
) -> int:
    """Pain reports among the activities of the last ``PAIN_FLAG_DAYS`` days."""
    start = today - timedelta(days=PAIN_FLAG_DAYS - 1)
    return sum(
        1
        for day, activity in dated
        if start <= day <= today and (feedback.get(activity.id) or {}).get("pain")
    )


def _athlete_fields(
    activities: Sequence[Activity],
    store: Store,
    today: date,
    grant: Mapping[str, Any],
) -> dict:
    """The allow-listed per-athlete fields, shared by the list and the view."""
    activities = [activity for activity in activities if is_running(activity)]
    profile = store.get_profile()
    rpe_map = store.all_rpe()
    hr_max = coaching.max_hr_for_profile(profile, today=today)
    dated = _dated(activities)

    window_start = today - timedelta(days=ROSTER_WINDOW_DAYS - 1)
    in_window = [act for day, act in dated if window_start <= day <= today]
    distance_7d_m = round(sum(compute_stats(act)["distance_m"] for act in in_window), 1)

    fitness = coaching.fitness_series(activities, rpe_map, today=today, hr_max=hr_max)[
        "current"
    ]
    acwr_current = coaching.acwr_series(
        activities, rpe_map, today=today, hr_max=hr_max
    )["current"]
    rolling = coaching.intensity_distribution(activities, today=today)["rolling"]

    acwr = acwr_current["acwr"] if acwr_current else None
    acwr_band = acwr_current["band"] if acwr_current else None
    easy_share_pct = rolling["groups"]["easy"]["time_pct"]

    share_pain = bool(grant.get("share_pain"))
    pain_reports_14d = (
        _pain_reports_14d(store.all_feedback(), dated, today) if share_pain else 0
    )

    flags: list[str] = []
    if acwr_band == "sharp_increase":
        flags.append("sharp_increase")
    if share_pain and pain_reports_14d >= PAIN_FLAG_RECURRING_REPORTS:
        flags.append("recurring_pain")

    row: dict[str, Any] = {
        "grant_id": grant["id"],
        "name": (profile.get("name") or "").strip() or DEFAULT_ATHLETE_NAME,
        "shared_since": str(grant["created_at"])[:10],
        "last_run": dated[-1][0].isoformat() if dated else None,
        "runs_7d": len(in_window),
        "distance_7d_m": distance_7d_m,
        "ctl": fitness["ctl"] if fitness else None,
        "atl": fitness["atl"] if fitness else None,
        "tsb": fitness["tsb"] if fitness else None,
        "acwr": acwr,
        "acwr_band": acwr_band,
        "easy_share_pct": easy_share_pct,
        "flags": flags,
    }
    # Health data: the pain flag and its count exist only when the athlete
    # opted in on this grant, and never carry location, severity or notes.
    if share_pain:
        row["pain_flag"] = pain_reports_14d > 0
        row["pain_reports_14d"] = pain_reports_14d
    return row


def roster_row(
    activities: Sequence[Activity],
    store: Store,
    today: date,
    grant: Mapping[str, Any],
) -> dict:
    """One roster row: the allow-listed fields for a single active grant.

    ``grant`` is the grant row (``id``, ``created_at``, ``share_pain``).
    """
    return _athlete_fields(activities, store, today, grant)


def athlete_view(
    activities: Sequence[Activity],
    store: Store,
    today: date,
    grant: Mapping[str, Any],
) -> dict:
    """The athlete view: the roster row plus the last few runs, nothing else.

    Returns ``{"athlete": {...}, "activities": [...]}``; each activity row
    carries only date, distance, moving time, average pace and RPE — no
    activity id, filename, coordinates, route or note.
    """
    rpe_map = store.all_rpe()
    dated = _dated(activities)
    rows = []
    for day, activity in reversed(dated[-ROSTER_ACTIVITY_LIMIT:]):
        stats = compute_stats(activity)
        rows.append(
            {
                "date": day.isoformat(),
                "distance_m": stats["distance_m"],
                "moving_time_s": stats["moving_time_s"],
                "avg_pace_s_per_km": stats["avg_pace_s_per_km"],
                "rpe": rpe_map.get(activity.id),
            }
        )
    return {
        "athlete": _athlete_fields(activities, store, today, grant),
        "activities": rows,
    }
