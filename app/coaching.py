"""Coaching analytics: training load, fitness/fatigue/form, injury risk (ACWR),
intensity distribution (80/20), VO2max / race prediction and plan generation.

Load is always minutes in zone x weight: heart-rate zones when the activity
carries usable HR samples, otherwise pace zones, with session-RPE overriding
both when an effort is logged (ADR-0006). Everything downstream (CTL/ATL, ACWR,
the daily series) consumes the same unit whatever the source.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from math import exp
from statistics import median
from typing import Optional

from . import cache as cache_mod
from . import injuries
from .activity import is_moving_step, is_running, step_distance
from .analysis import (
    compute_pace_zones,
    critical_speed,
    fade_index,
)
from .config import (
    ACWR_ACUTE_DAYS,
    ACWR_BANDS,
    ACWR_CHRONIC_DAYS,
    ACWR_GAP_DAYS,
    ATL_TAU_DAYS,
    CTL_CALIBRATION_DAYS,
    CTL_TAU_DAYS,
    FADE_MIN_DISTANCE_M,
    FADE_TREND_RUNS,
    FORM_NEUTRAL_BAND,
    HR_MAX_AGE_COEF,
    HR_MAX_AGE_INTERCEPT,
    HR_MAX_DEFAULT_BPM,
    HR_MAX_OVERRIDE_MAX_BPM,
    HR_MAX_OVERRIDE_MIN_BPM,
    HR_SAMPLE_MAX_BPM,
    HR_SAMPLE_MIN_BPM,
    HR_ZONE_WEIGHTS,
    HR_ZONES,
    INSIGHT_EASY_HIGH_PCT,
    INSIGHT_EASY_MAX_PCT,
    INSIGHT_EASY_MIN_PCT,
    INSIGHT_ENERGY_LOW,
    INSIGHT_HARD_MIN_PCT,
    INSIGHT_MODERATE_MAX_PCT,
    INSIGHT_MODERATE_OK_PCT,
    INSIGHT_NUTRITION_LOGS_MIN,
    INSIGHT_PAIN_RUNS,
    INSIGHT_READINESS_LOW,
    INSIGHT_SUPPLEMENT_DAYS_MIN,
    INSIGHT_SUPPORT_SESSIONS_MIN,
    INSIGHT_TRAINING_GAP_DAYS,
    INSIGHT_TSB_FATIGUE,
    INSIGHT_TSB_FRESH,
    INTENSITY_GROUPS,
    INTENSITY_ROLLING_DAYS,
    INTENSITY_TARGET,
    INTENSITY_WEEKLY_DAYS,
    LOAD_DIVERGENCE_HIGH,
    LOAD_DIVERGENCE_LOW,
    LOAD_DIVERGENCE_MIN_LOAD,
    PACE_ZONE_WEIGHTS,
    PACE_ZONES,
    PLAN_DEFAULT_SESSIONS,
    PLAN_DEFAULT_WEEKLY_MIN,
    PLAN_DEFAULT_WEEKS,
    PLAN_DELOAD_EVERY,
    PLAN_DELOAD_FACTOR,
    PLAN_EASY_FRACTION,
    PLAN_HARD_FRACTION,
    PLAN_LONG_RUN_FRACTION,
    PLAN_LONG_TO_EASY_RATIO,
    PLAN_MAX_SESSIONS,
    PLAN_MAX_WEEKS,
    PLAN_MIN_SESSION_MIN,
    PLAN_MIN_SESSIONS,
    PLAN_MIN_START_WEEKLY_MIN,
    PLAN_PROGRESSION,
    PLAN_RACE_NO_QUALITY_DAYS,
    PLAN_RAMP_START,
    PLAN_RUN_DAYS,
    PLAN_SUPPORT_DEFAULTS,
    PLAN_TAPER_FACTORS,
    PLAN_TAPER_WEEKS,
    PREDICTION_MAX_RATIO,
    PREDICTION_MIN_DISTANCE_M,
    PREDICTION_MIN_RATIO,
    PREDICTION_SEED_MAX_M,
    PREDICTION_SEED_MIN_M,
    RACE_DISTANCES,
    RACE_STATUS_WINDOW_DAYS,
    RACE_WEEKLY_VOLUME_KM,
    RIEGEL_EXPONENT,
    RPE_CALIBRATION_RUNS,
    RPE_LOAD_RATIO_DEFAULT,
    STEPS_SEDENTARY_HIGH,
    STEPS_SEDENTARY_WARN,
    SUPPORT_LOAD_WEIGHTS,
    TSB_FRESH_ABOVE,
    TSB_TIRED_BELOW,
    WEIGHT_LOSS_WARN_PCT_PER_WEEK,
    WORKOUT_LOAD_WEIGHTS,
    WORKOUT_PACES,
    WORKOUT_ZONES,
)
from .dates import local_date, local_today
from .parsers import Activity, TrackPoint


# ---------------------------------------------------------------------------
# Training load
# ---------------------------------------------------------------------------
def pace_zone_minutes(points: list) -> list[float]:
    """Minutes spent in each pace zone (index-aligned with PACE_ZONES)."""
    zones = compute_pace_zones(points)["zones"]
    return [z["time_s"] / 60.0 for z in zones]


def pace_load(points: list) -> float:
    """Pace-based load: sum over zones of (minutes_in_zone x zone_weight).

    Banister-TRIMP analog on pace: harder (faster) zones count more.
    """
    minutes = pace_zone_minutes(points)
    return sum(minutes[i] * PACE_ZONE_WEIGHTS[i] for i in range(len(minutes)))


def _resolve_hr_max(hr_max: Optional[float]) -> float:
    """A usable max HR (bpm): the supplied plausible value, else the default."""
    if (
        hr_max is not None
        and HR_MAX_OVERRIDE_MIN_BPM <= hr_max <= HR_MAX_OVERRIDE_MAX_BPM
    ):
        return float(hr_max)
    return HR_MAX_DEFAULT_BPM


def _step_hr(a: TrackPoint, b: TrackPoint) -> Optional[float]:
    """Mean plausible HR of a step's endpoints; tolerates one missing value."""
    values = [
        p.hr
        for p in (a, b)
        if p.hr is not None and HR_SAMPLE_MIN_BPM <= p.hr <= HR_SAMPLE_MAX_BPM
    ]
    if not values:
        return None
    return sum(values) / len(values)


def _hr_zone_index(pct_hr_max: float) -> Optional[int]:
    for i, z in enumerate(HR_ZONES):
        mn, mx = z["min"], z["max"]
        if (mn is None or pct_hr_max >= mn) and (mx is None or pct_hr_max < mx):
            return i
    return None


def compute_hr_zones(points: list[TrackPoint], hr_max: Optional[float] = None) -> dict:
    """Time and distance per heart-rate zone (%HRmax, Edwards 1993).

    Mirrors ``compute_pace_zones``: each moving step between consecutive GPS
    points is classified by the mean HR of its endpoints (a missing endpoint is
    tolerated) and its moving seconds are added to that zone. Steps without a
    timestamp, without a plausible HR, or longer than ``MAX_MOVING_GAP`` are
    skipped exactly like a non-moving pace step. ``hr_max`` defaults to the
    configured fallback when no profile-derived value is supplied.
    """
    ceiling = _resolve_hr_max(hr_max)
    valid = [p for p in points if p.lat is not None and p.lon is not None]
    zones = [
        {
            "name": z["name"],
            "color": z["color"],
            "min": z["min"],
            "max": z["max"],
            "time_s": 0.0,
            "distance_m": 0.0,
        }
        for z in HR_ZONES
    ]
    total_time = 0.0
    total_distance = 0.0

    for i in range(1, len(valid)):
        a, b = valid[i - 1], valid[i]
        if not is_moving_step(a, b):
            continue
        hr = _step_hr(a, b)
        if hr is None:
            continue
        zi = _hr_zone_index(100.0 * hr / ceiling)
        if zi is None:
            continue
        dt = (b.time - a.time).total_seconds()
        d = step_distance(a, b)
        zones[zi]["time_s"] += dt
        zones[zi]["distance_m"] += d
        total_time += dt
        total_distance += d

    for z in zones:
        z["time_s"] = round(z["time_s"], 1)
        z["distance_m"] = round(z["distance_m"], 1)
        z["percent"] = (
            round(100.0 * z["time_s"] / total_time, 1) if total_time > 0 else 0.0
        )

    return {
        "zones": zones,
        "total_time_s": round(total_time, 1),
        "total_distance_m": round(total_distance, 1),
    }


def hr_zone_minutes(
    points: list[TrackPoint], hr_max: Optional[float] = None
) -> list[float]:
    """Minutes spent in each HR zone (index-aligned with HR_ZONES)."""
    zones = compute_hr_zones(points, hr_max=hr_max)["zones"]
    return [z["time_s"] / 60.0 for z in zones]


def hr_load(points: list[TrackPoint], hr_max: Optional[float] = None) -> float:
    """Heart-rate-based load: minutes in zone x weight (Edwards 1993, weights 1-5)."""
    minutes = hr_zone_minutes(points, hr_max=hr_max)
    return sum(minutes[i] * HR_ZONE_WEIGHTS[i] for i in range(len(minutes)))


def _cached_pace_load(activity: Activity) -> float:
    """Pace load of one activity, cached when a workspace cache is bound."""
    return cache_mod.memo("pace_load", activity.id, lambda: pace_load(activity.points))


def _cached_hr_zones(activity: Activity, hr_max: Optional[float]) -> dict:
    """Heart-rate zones of one activity, keyed by max HR."""
    resolved = _resolve_hr_max(hr_max)
    return cache_mod.memo(
        f"hr_zones:{resolved}",
        activity.id,
        lambda: compute_hr_zones(activity.points, hr_max=hr_max),
    )


def rpe_conversion_factor(activities: list[Activity], rpe_map: dict[str, int]) -> float:
    """Per-athlete RPE-load to pace-load ratio (median once enough runs).

    Uses the runs that carry both an RPE and a usable pace load. With fewer
    than ``RPE_CALIBRATION_RUNS`` such runs the configured fixed ratio applies.
    """
    ratios: list[float] = []
    for activity in activities:
        if not is_running(activity):
            continue
        rpe = rpe_map.get(activity.id)
        if rpe is None:
            continue
        duration_min = cache_mod.stats(activity)["moving_time_s"] / 60.0
        if duration_min <= 0:
            continue
        pace = _cached_pace_load(activity)
        if pace <= 0:
            continue
        ratios.append(rpe * duration_min / pace)
    if len(ratios) >= RPE_CALIBRATION_RUNS:
        factor = float(median(ratios))
        return factor if factor > 0 else RPE_LOAD_RATIO_DEFAULT
    return RPE_LOAD_RATIO_DEFAULT


def activity_load(
    activity: Activity,
    rpe: Optional[int],
    hr_max: Optional[float] = None,
    rpe_factor: Optional[float] = None,
) -> dict:
    """Training load of one activity in one common unit (pace-load units).

    Precedence (ADR-0006): a logged session-RPE wins (RPE x duration,
    Foster 2001); otherwise heart-rate zones when the activity carries usable
    HR samples (Edwards 1993); otherwise pace zones. Duration is moving time
    (minutes). Session-RPE load is divided by ``rpe_factor`` (the athlete's
    calibrated RPE/pace ratio, or the configured default) so an RPE on one run
    does not jump the whole curve. ``hr_max`` is the athlete's max HR for the
    HR zones; it falls back to the configured default when omitted.
    """
    stats = cache_mod.stats(activity)
    duration_min = stats["moving_time_s"] / 60.0
    if not is_running(activity):
        return {
            "source": "none",
            "load": 0.0,
            "rpe": None,
            "duration_min": round(duration_min, 1),
            "pace_load": 0.0,
            "hr_load": 0.0,
            "rpe_load": None,
            "rpe_factor": None,
        }
    pace = _cached_pace_load(activity)
    hr_zones = _cached_hr_zones(activity, hr_max)
    hr_minutes = [z["time_s"] / 60.0 for z in hr_zones["zones"]]
    hr = sum(hr_minutes[i] * HR_ZONE_WEIGHTS[i] for i in range(len(hr_minutes)))
    has_hr = hr_zones["total_time_s"] > 0
    if rpe is not None and duration_min > 0:
        factor = (
            rpe_factor
            if rpe_factor is not None and rpe_factor > 0
            else RPE_LOAD_RATIO_DEFAULT
        )
        raw_rpe_load = rpe * duration_min
        load = raw_rpe_load / factor
        return {
            "source": "rpe",
            "load": round(load, 1),
            "rpe": rpe,
            "duration_min": round(duration_min, 1),
            "pace_load": round(pace, 1),
            "hr_load": round(hr, 1),
            "rpe_load": round(raw_rpe_load, 1),
            "rpe_factor": round(factor, 3),
        }
    if has_hr:
        return {
            "source": "hr",
            "load": round(hr, 1),
            "rpe": None,
            "duration_min": round(duration_min, 1),
            "pace_load": round(pace, 1),
            "hr_load": round(hr, 1),
            "rpe_load": None,
            "rpe_factor": None,
        }
    return {
        "source": "pace",
        "load": round(pace, 1),
        "rpe": None,
        "duration_min": round(duration_min, 1),
        "pace_load": round(pace, 1),
        "hr_load": round(hr, 1),
        "rpe_load": None,
        "rpe_factor": None,
    }


def _activity_date(activity: Activity) -> Optional[date]:
    st = activity.start_time
    if st is None:
        return None
    return local_date(st)


def daily_load_map(
    activities: list[Activity],
    rpe_map: dict[str, int],
    hr_max: Optional[float] = None,
) -> dict[date, dict]:
    """Aggregate activities into a per-day load map (local date of start time).

    Each bucket counts how many activities contributed load from RPE, heart
    rate or pace, so the caller can label the day without guessing.
    """
    daily: dict[date, dict] = {}
    factor = rpe_conversion_factor(activities, rpe_map)
    for a in activities:
        if not is_running(a):
            continue
        d = _activity_date(a)
        if d is None:
            continue
        ld = activity_load(a, rpe_map.get(a.id), hr_max=hr_max, rpe_factor=factor)
        bucket = daily.setdefault(
            d,
            {
                "load": 0.0,
                "activities": 0,
                "rpe_count": 0,
                "pace_count": 0,
                "hr_count": 0,
            },
        )
        bucket["load"] += ld["load"]
        bucket["activities"] += 1
        if ld["source"] == "rpe":
            bucket["rpe_count"] += 1
        elif ld["source"] == "hr":
            bucket["hr_count"] += 1
        else:
            bucket["pace_count"] += 1
    return daily


def _day_source(bucket: dict) -> str:
    """Which source produced a day's total: ``rpe``, ``hr``, ``pace`` or ``mixed``."""
    counts = {
        "rpe": bucket["rpe_count"],
        "hr": bucket.get("hr_count", 0),
        "pace": bucket["pace_count"],
    }
    present = [name for name, count in counts.items() if count > 0]
    if not present:
        return "pace"
    if len(present) > 1:
        return "mixed"
    return present[0]


def full_load_series(
    activities: list[Activity],
    rpe_map: dict[str, int],
    today: Optional[date] = None,
    hr_max: Optional[float] = None,
) -> list[dict]:
    """Continuous daily training-load series (zero-filled), first activity → today.

    ``today`` defaults to the local date; pass it explicitly in tests so the
    series never depends on the wall clock.
    """
    daily = daily_load_map(activities, rpe_map, hr_max=hr_max)
    if not daily:
        return []
    start = min(daily)
    today = today if today is not None else local_today()
    end = max(max(daily), today)

    series: list[dict] = []
    d = start
    while d <= end:
        info = daily.get(d)
        load = info["load"] if info else 0.0
        series.append(
            {
                "date": d.isoformat(),
                "load": round(load, 1),
                "activities": info["activities"] if info else 0,
                "has_rpe": (info["rpe_count"] if info else 0) > 0,
                "source": _day_source(info) if info else None,
            }
        )
        d += timedelta(days=1)
    return series


# ---------------------------------------------------------------------------
# Fitness / fatigue / form (CTL / ATL / TSB)
# ---------------------------------------------------------------------------
def fitness_series(
    activities: list[Activity],
    rpe_map: dict[str, int],
    today: Optional[date] = None,
    hr_max: Optional[float] = None,
    series: Optional[list[dict]] = None,
) -> dict:
    """Coggan Performance Management Chart.

    CTL_today = CTL_yesterday + (TL - CTL_yesterday) / 42
    ATL_today = ATL_yesterday + (TL - ATL_yesterday) / 7
    Form (TSB) = CTL - ATL
    """
    if series is None:
        series = full_load_series(activities, rpe_map, today=today, hr_max=hr_max)
    if not series:
        return {"days": [], "current": None}

    ctl = atl = 0.0
    days: list[dict] = []
    for index, item in enumerate(series):
        tl = item["load"]
        ctl += (tl - ctl) / CTL_TAU_DAYS
        atl += (tl - atl) / ATL_TAU_DAYS
        tsb = ctl - atl
        # Both averages start at zero, so the first weeks say more about the
        # cold start than about the athlete. Report that instead of a band.
        calibrating = index < CTL_CALIBRATION_DAYS
        days.append(
            {
                "date": item["date"],
                "load": item["load"],
                "source": item["source"],
                "ctl": round(ctl, 1),
                "atl": round(atl, 1),
                "tsb": round(tsb, 1),
                "tsb_pct": round(100.0 * tsb / ctl, 1) if ctl > 0 else 0.0,
                "form": "calibrating" if calibrating else _form_band(tsb),
                "calibrating": calibrating,
            }
        )
    return {"days": days, "current": days[-1]}


def _form_band(tsb: float) -> str:
    if tsb > FORM_NEUTRAL_BAND:
        return "fresh"
    if tsb < -FORM_NEUTRAL_BAND:
        return "fatigued"
    return "neutral"


# ---------------------------------------------------------------------------
# Injury risk (ACWR)
# ---------------------------------------------------------------------------
def _rolling_avg(loads: list[float], window: int) -> Optional[float]:
    """Strict windowed average: None until a full window of data is available."""
    if window <= 0 or len(loads) < window:
        return None
    return sum(loads[-window:]) / window


def _acwr_band(acwr: float) -> str:
    for name, lo, hi in ACWR_BANDS:
        if (lo is None or acwr >= lo) and (hi is None or acwr < hi):
            return name
    return "unknown"


def _chronic_average(loads: list[float], index: int) -> Optional[float]:
    """Mean load over days -28..-7, excluding the acute week.

    The chronic window deliberately omits the last seven days: including them
    makes the denominator partly the numerator, which is the mathematical
    coupling criticised by Lolli et al. (2019) and reproduces spurious
    correlations on random data.
    """
    end = index + 1 - ACWR_ACUTE_DAYS
    start = end - ACWR_CHRONIC_DAYS
    if start < 0 or end <= 0:
        return None
    window = loads[start:end]
    if len(window) != ACWR_CHRONIC_DAYS:
        return None
    return sum(window) / ACWR_CHRONIC_DAYS


def acwr_series(
    activities: list[Activity],
    rpe_map: dict[str, int],
    today: Optional[date] = None,
    hr_max: Optional[float] = None,
    series: Optional[list[dict]] = None,
) -> dict:
    """Ratio of recent to longer-term load. Descriptive, not predictive.

    acute   = mean load over the last 7 days
    chronic = mean load over days -28..-7 (the acute week is excluded)
    ratio   = acute / chronic
    """
    if series is None:
        series = full_load_series(activities, rpe_map, today=today, hr_max=hr_max)
    if not series:
        return {"days": [], "current": None}

    loads = [item["load"] for item in series]
    days: list[dict] = []
    last_active: Optional[int] = None
    for index, item in enumerate(series):
        if item["activities"]:
            last_active = index
        gap_days = None if last_active is None else index - last_active

        acute = _rolling_avg(loads[: index + 1], ACWR_ACUTE_DAYS)
        chronic = _chronic_average(loads, index)

        acwr = None
        band = "no_data"
        if acute is not None and chronic is not None and chronic > 0:
            acwr = acute / chronic
            band = _acwr_band(acwr)
        # A layoff is not "ramping down": after ACWR_GAP_DAYS the number stops
        # being interpretable, so it is withheld rather than shown as low.
        if gap_days is not None and gap_days > ACWR_GAP_DAYS:
            acwr = None
            band = "after_gap"

        days.append(
            {
                "date": item["date"],
                "load": item["load"],
                "source": item["source"],
                "acute": round(acute, 1) if acute is not None else None,
                "chronic": round(chronic, 1) if chronic is not None else None,
                "acwr": round(acwr, 2) if acwr is not None else None,
                "band": band,
                "gap_days": gap_days,
            }
        )

    current = next((d for d in reversed(days) if d["acwr"] is not None), None)
    return {"days": days, "current": current}


def load_status(acwr: Optional[dict]) -> dict:
    """Plain-language status of the latest load-change day.

    Returns the last day's band as a stable code and its ratio when that day
    has one, so the UI can translate the status without the API writing
    sentences. An empty series or a day without a ratio carries no factor; the
    codes come from ``ACWR_BANDS`` plus ``after_gap`` and ``no_data``.
    """
    days = (acwr or {}).get("days") or []
    if not days:
        return {"code": "no_data", "factor": None}
    last = days[-1]
    return {"code": last.get("band") or "no_data", "factor": last.get("acwr")}


def tsb_band(tsb: Optional[float]) -> Optional[str]:
    """Plain form band for the pre-race block, or None without a TSB."""
    if tsb is None:
        return None
    if tsb < TSB_TIRED_BELOW:
        return "tired"
    if tsb > TSB_FRESH_ABOVE:
        return "fresh"
    return "neutral"


def race_status(
    plans: list[dict],
    tsb: Optional[float],
    today: Optional[date] = None,
) -> Optional[dict]:
    """Facts of the athlete's next race within ``RACE_STATUS_WINDOW_DAYS``.

    Looks at race plans (stored facts, or the goal description for older rows)
    whose goal date falls between today and ``today + RACE_STATUS_WINDOW_DAYS``
    inclusive, and keeps the soonest. ``tsb`` is the current form supplied by
    the caller from the fitness series; its band is descriptive context, not a
    prediction. Returns None when no race is that close.
    """
    today = today or local_today()
    soonest: Optional[tuple[int, dict]] = None
    for plan in plans:
        facts = _plan_goal_facts(plan)
        if facts["kind"] != "race":
            continue
        goal_text = facts["goal_date"]
        if not goal_text:
            continue
        try:
            goal_date = date.fromisoformat(goal_text[:10])
        except ValueError:
            continue
        days = (goal_date - today).days
        if days < 0 or days > RACE_STATUS_WINDOW_DAYS:
            continue
        if soonest is None or days < soonest[0]:
            soonest = (days, facts)
    if soonest is None:
        return None
    days, facts = soonest
    return {
        "days": days,
        "distance_m": facts["goal_distance_m"],
        "tsb": tsb,
        "tsb_band": tsb_band(tsb),
    }


def _plan_goal_facts(plan: dict) -> dict:
    """Facts for a stored plan row or a plan dict already carrying its data."""
    data = plan.get("data")
    if not isinstance(data, dict):
        data = plan
    return plan_facts(data, plan.get("goal_description") or "")


# ---------------------------------------------------------------------------
# Intensity distribution (80/20)
# ---------------------------------------------------------------------------
def _zone_group_totals(points: list, use_gap: bool = True) -> dict:
    """Group zone time into easy / moderate / hard.

    The distribution is computed on grade-adjusted pace: on a hilly run, raw
    pace puts climbing time in an easier bucket than the effort deserved.
    """
    zones = compute_pace_zones(points, use_gap=use_gap)["zones"]
    groups = {name: {"time_s": 0.0, "distance_m": 0.0} for name in INTENSITY_GROUPS}
    for name, cfg in INTENSITY_GROUPS.items():
        for zi in cfg["zones"]:
            z = zones[zi]
            groups[name]["time_s"] += z["time_s"]
            groups[name]["distance_m"] += z["distance_m"]
    return groups


def _cached_zone_groups(activity: Activity, use_gap: bool = True) -> dict:
    """Easy/moderate/hard totals of one activity, cached per GAP option."""
    return cache_mod.memo(
        f"zone_groups:{use_gap}",
        activity.id,
        lambda: _zone_group_totals(activity.points, use_gap=use_gap),
    )


def load_divergence(
    activities: list[Activity], rpe_map: dict[str, int], limit: int = 5
) -> list[dict]:
    """Runs where the session felt much harder or easier than the pace implies.

    Session-RPE and pace load are different scales, so only large ratios are
    reported: they usually mean heat, fatigue, illness, or a session run at the
    wrong intensity for its purpose.
    """
    flagged = []
    factor = rpe_conversion_factor(activities, rpe_map)
    for activity in activities:
        if not is_running(activity):
            continue
        rpe = rpe_map.get(activity.id)
        if rpe is None or activity.start_time is None:
            continue
        payload = activity_load(activity, rpe, rpe_factor=factor)
        pace_load = payload["pace_load"]
        if pace_load < LOAD_DIVERGENCE_MIN_LOAD:
            continue
        ratio = payload["load"] / pace_load
        if LOAD_DIVERGENCE_LOW <= ratio <= LOAD_DIVERGENCE_HIGH:
            continue
        flagged.append(
            {
                "activity_id": activity.id,
                "name": activity.name,
                "date": local_date(activity.start_time).isoformat(),
                "rpe": rpe,
                "rpe_load": payload["load"],
                "pace_load": pace_load,
                "ratio": round(ratio, 2),
                "direction": "harder" if ratio > 1 else "easier",
            }
        )
    flagged.sort(key=lambda item: item["date"], reverse=True)
    return flagged[:limit]


def project_plan(plan: dict, start_ctl: float) -> dict:
    """Project chronic load through a plan, week by week.

    Each session's load is estimated as duration x WORKOUT_LOAD_WEIGHTS[type];
    the weekly total is spread evenly over seven days and pushed through the
    same CTL recursion used by the chart, so the projection is consistent with
    the number the athlete already reads. It is an estimate, not a promise.
    """
    ctl = start_ctl
    weeks = []
    for week in plan.get("weeks_plan", []):
        weekly = sum(
            (session.get("duration_min") or 0)
            * WORKOUT_LOAD_WEIGHTS.get(session.get("type"), 2.0)
            for session in week.get("sessions", [])
        )
        daily = weekly / 7.0
        for _ in range(7):
            ctl += (daily - ctl) / CTL_TAU_DAYS
        weeks.append(
            {
                "week": week.get("week"),
                "type": week.get("type"),
                "weekly_load": round(weekly),
                "projected_ctl": round(ctl, 1),
            }
        )
    peak = max((w["projected_ctl"] for w in weeks), default=round(start_ctl, 1))
    return {
        "start_ctl": round(start_ctl, 1),
        "weeks": weeks,
        "final_ctl": round(ctl, 1),
        "peak_ctl": peak,
        "method": "session minutes x type weight, spread over 7 days, CTL tau 42",
    }


def performance_profile(activities: list[Activity]) -> dict:
    """Critical speed and durability, both derived from what was recorded.

    Critical speed is fitted to the athlete's own best efforts (d = CS·t + D'),
    which needs no heart rate and no reference table. Durability is the fade
    index of runs long enough to say something: how much the second half slowed
    in grade-adjusted terms.
    """
    best: dict[float, dict] = {}
    for activity in activities:
        if not is_running(activity):
            continue
        for effort in cache_mod.best_efforts(activity):
            distance = effort["distance_m"]
            if distance not in best or effort["time_s"] < best[distance]["time_s"]:
                best[distance] = {
                    "distance_m": distance,
                    "time_s": effort["time_s"],
                    "label": effort["label"],
                }

    fit = critical_speed(list(best.values()))

    runs = []
    for activity in activities:
        if activity.start_time is None or not is_running(activity):
            continue
        fade = fade_index(activity.points, FADE_MIN_DISTANCE_M)
        if not fade:
            continue
        runs.append(
            {
                **fade,
                "date": local_date(activity.start_time).isoformat(),
                "name": activity.name,
                "activity_id": activity.id,
            }
        )
    runs.sort(key=lambda run: run["date"], reverse=True)

    def _mean_fade(items):
        values = [r["fade_pct"] for r in items]
        return round(sum(values) / len(values), 2) if values else None

    recent = runs[:FADE_TREND_RUNS]
    previous = runs[FADE_TREND_RUNS : FADE_TREND_RUNS * 2]
    recent_avg = _mean_fade(recent)
    previous_avg = _mean_fade(previous)
    trend = (
        round(recent_avg - previous_avg, 2)
        if recent_avg is not None and previous_avg is not None
        else None
    )

    return {
        "critical_speed": fit,
        "durability": {
            "runs": runs[:10],
            "min_distance_m": FADE_MIN_DISTANCE_M,
            "recent_avg_fade_pct": recent_avg,
            "previous_avg_fade_pct": previous_avg,
            "trend_pct": trend,
            "runs_compared": [len(recent), len(previous)],
        },
    }


def intensity_distribution(
    activities: list[Activity], today: Optional[date] = None
) -> dict:
    """Time split across easy / moderate / hard (by grade-adjusted pace).

    ``today`` pins the end of the windows (midnight UTC) for callers that must
    stay off the wall clock, such as the coach roster; it defaults to now.
    """
    if today is None:
        today = local_today()

    def _window(days: int) -> dict:
        cutoff = today - timedelta(days=days)
        groups = {name: {"time_s": 0.0, "distance_m": 0.0} for name in INTENSITY_GROUPS}
        for a in activities:
            st = a.start_time
            if st is None or not is_running(a) or local_date(st) < cutoff:
                continue
            g = _cached_zone_groups(a)
            for name in groups:
                groups[name]["time_s"] += g[name]["time_s"]
                groups[name]["distance_m"] += g[name]["distance_m"]
        return _finalize_groups(groups, days)

    return {
        "weekly": _window(INTENSITY_WEEKLY_DAYS),
        "rolling": _window(INTENSITY_ROLLING_DAYS),
        "target": INTENSITY_TARGET,
    }


def _finalize_groups(groups: dict, days: int) -> dict:
    total_time = sum(g["time_s"] for g in groups.values())
    total_dist = sum(g["distance_m"] for g in groups.values())
    out = {}
    for name, g in groups.items():
        out[name] = {
            "time_s": round(g["time_s"], 1),
            "distance_m": round(g["distance_m"], 1),
            "time_pct": round(100.0 * g["time_s"] / total_time, 1)
            if total_time > 0
            else 0.0,
            "distance_pct": round(100.0 * g["distance_m"] / total_dist, 1)
            if total_dist > 0
            else 0.0,
            "color": INTENSITY_GROUPS[name]["color"],
        }
    return {
        "window_days": days,
        "groups": out,
        "total_time_s": round(total_time, 1),
        "total_distance_m": round(total_dist, 1),
    }


# ---------------------------------------------------------------------------
# VO2max & race prediction
# ---------------------------------------------------------------------------
def _vdot(distance_m: float, time_s: float) -> Optional[float]:
    """Daniels' VDOT from a race performance (distance, moving time).

    VO2max estimate using the published VDOT formula (Daniels' Running Formula):
      %VO2max = 0.8 + 0.1894393*e^(-0.012778*t) + 0.2989558*e^(-0.1932605*t)
      VO2     = -4.60 + 0.182258*v + 0.000104*v^2   (v in m/min)
      VDOT    = VO2 / %VO2max
    """
    t_min = time_s / 60.0
    if t_min <= 0 or distance_m <= 0:
        return None
    v = distance_m / t_min  # m/min
    pct = 0.8 + 0.1894393 * exp(-0.012778 * t_min) + 0.2989558 * exp(-0.1932605 * t_min)
    vo2 = -4.60 + 0.182258 * v + 0.000104 * v * v
    if pct <= 0:
        return None
    return vo2 / pct


def _riegel(
    seed_distance_m: float, seed_time_s: float, target_distance_m: float
) -> float:
    """Riegel prediction: T2 = T1 * (D2 / D1)^exponent."""
    return seed_time_s * (target_distance_m / seed_distance_m) ** RIEGEL_EXPONENT


def vo2max_and_predictions(activities: list[Activity]) -> dict:
    """Effective VO2max from recent best efforts + race-time predictions."""
    # All-time best time per reference distance (from per-activity best efforts).
    best: dict[float, dict] = {}
    for a in activities:
        if not is_running(a):
            continue
        for eff in cache_mod.best_efforts(a):
            d = eff["distance_m"]
            if d not in best or eff["time_s"] < best[d]["time_s"]:
                best[d] = {
                    "distance_m": d,
                    "label": eff["label"],
                    "time_s": eff["time_s"],
                    "pace_s_per_km": eff["pace_s_per_km"],
                    "date": a.start_time.isoformat() if a.start_time else None,
                    "activity_id": a.id,
                }

    if not best:
        return {"effective_vo2max": None, "seed": None, "predictions": []}

    # Effective VO2max = highest VDOT across all reference performances.
    perfs = []
    for info in best.values():
        vd = _vdot(info["distance_m"], info["time_s"])
        perfs.append({**info, "vdot": round(vd, 1) if vd is not None else None})

    # Seed from a performance inside the range where the model is fitted. A
    # 400 m effort says almost nothing about a marathon, and vice versa.
    candidates = [
        p
        for p in perfs
        if p["vdot"] is not None
        and PREDICTION_SEED_MIN_M <= p["distance_m"] <= PREDICTION_SEED_MAX_M
    ]
    if not candidates:
        candidates = [
            p
            for p in perfs
            if p["vdot"] is not None and p["distance_m"] >= PREDICTION_MIN_DISTANCE_M
        ]
    seed = max(candidates, key=lambda p: p["vdot"], default=None)
    effective = seed["vdot"] if seed else None

    predictions = []
    if seed is not None:
        for dist_m, label in RACE_DISTANCES:
            pred = _riegel(seed["distance_m"], seed["time_s"], dist_m)
            actual = best.get(dist_m)
            ratio = dist_m / seed["distance_m"]
            reliable = (
                PREDICTION_MIN_RATIO <= ratio <= PREDICTION_MAX_RATIO
                and dist_m >= PREDICTION_MIN_DISTANCE_M
            )
            predictions.append(
                {
                    "label": label,
                    "distance_m": dist_m,
                    "predicted_time_s": round(pred, 1),
                    "predicted_pace_s_per_km": round(pred / (dist_m / 1000.0), 1),
                    "reliable": reliable,
                    "extrapolation": round(ratio, 2),
                    "actual_time_s": round(actual["time_s"], 1) if actual else None,
                    "actual_pace_s_per_km": actual["pace_s_per_km"] if actual else None,
                    "actual_date": actual["date"] if actual else None,
                }
            )

    return {
        "effective_vo2max": effective,
        "seed": seed,
        "performances": perfs,
        "predictions": predictions,
    }


# ---------------------------------------------------------------------------
# Plan generation (periodization)
# ---------------------------------------------------------------------------
def _estimate_recent_weekly_min(activities: list[Activity]) -> Optional[float]:
    """Average weekly moving time (minutes) over the last 28 days."""
    cutoff = local_today() - timedelta(days=28)
    total_s = 0.0
    for a in activities:
        st = a.start_time
        if st is None or not is_running(a) or local_date(st) < cutoff:
            continue
        total_s += cache_mod.stats(a)["moving_time_s"]
    weeks = 4.0
    return total_s / 60.0 / weeks if total_s > 0 else None


def _race_weekly_min(goal_distance_m: float) -> float:
    """Suggested peak weekly volume (minutes) for a race distance.

    Used as a floor so a race plan stays sensible even when the athlete has
    little recent data to infer volume from history.
    """
    closest = min(RACE_WEEKLY_VOLUME_KM, key=lambda d: abs(d - goal_distance_m))
    weekly_km = RACE_WEEKLY_VOLUME_KM[closest]
    return weekly_km * (WORKOUT_PACES["easy"] / 60.0)


def _build_week(
    week_index: int,
    volume_min: float,
    sessions_per_week: int,
    week_type: str | None = None,
) -> dict:
    """Split a week's volume (minutes) into sessions following the 80/20 rule.

    Each session gets an explicit weekday from PLAN_RUN_DAYS: never the rest day,
    the long run on Sunday, and the two hard sessions on different days.
    """
    easy_min = volume_min * PLAN_EASY_FRACTION
    hard_min = volume_min * PLAN_HARD_FRACTION

    hard_count = 1 if sessions_per_week <= 4 else 2
    has_recovery = sessions_per_week >= 4
    recovery_min = round(volume_min * 0.15) if has_recovery else 0

    easy_count = max(1, sessions_per_week - 1 - (1 if has_recovery else 0) - hard_count)
    aerobic = easy_min - recovery_min
    # The long run is always the longest run of the week: it takes the larger
    # of the usual fraction and enough to stay PLAN_LONG_TO_EASY_RATIO above
    # each easy run while keeping the 80/20 split.
    long_min = max(
        volume_min * PLAN_LONG_RUN_FRACTION,
        aerobic * PLAN_LONG_TO_EASY_RATIO / (easy_count + PLAN_LONG_TO_EASY_RATIO),
    )
    easy_each = (aerobic - long_min) / easy_count

    tempo_min = hard_min * (0.5 if hard_count == 2 else 1.0)
    interval_min = hard_min - tempo_min

    sessions: list[dict] = []

    def _add(workout_type: str, minutes: float) -> None:
        minutes = max(PLAN_MIN_SESSION_MIN, round(minutes))
        sessions.append(
            {
                "type": workout_type,
                "duration_min": minutes,
                "distance_km": round(minutes * 60.0 / WORKOUT_PACES[workout_type], 1),
                "zones": WORKOUT_ZONES[workout_type],
                "description": _workout_description(workout_type),
            }
        )

    # Easy sessions first (base), then hard, recovery, long run last.
    for _ in range(easy_count):
        _add("easy", easy_each)
    if hard_count >= 1:
        _add("tempo", tempo_min)
    if hard_count >= 2:
        _add("intervals", interval_min)
    if has_recovery:
        _add("recovery", recovery_min)
    _add("long_run", long_min)

    template = {
        kind: list(days)
        for kind, days in PLAN_RUN_DAYS.get(sessions_per_week, {}).items()
    }
    used: set[int] = set()
    for session in sessions:
        days = [day for day in template.get(session["type"], []) if day not in used]
        day = days[0] if days else next((d for d in range(1, 7) if d not in used), 0)
        used.add(day)
        session["day_offset"] = day
    sessions.sort(key=lambda session: session["day_offset"])

    if week_type is None:
        week_type = "deload" if (week_index + 1) % PLAN_DELOAD_EVERY == 0 else "build"
    return {
        "week": week_index + 1,
        "type": week_type,
        "volume_min": round(volume_min),
        "sessions": sessions,
    }


def _workout_description(workout_type: str) -> str:
    return {
        "recovery": "Recovery run (Z1) — very easy, conversational. Flush out fatigue.",
        "easy": "Easy run (Z2) — aerobic base, conversational pace.",
        "long_run": "Long run (Z2) — build endurance, steady effort.",
        "tempo": "Tempo run (Z3–Z4) — comfortably hard, threshold effort.",
        "intervals": "Intervals (Z4–Z5) — repeat efforts at VO2max pace with recovery.",
        "race": "Race day — goal effort.",
    }[workout_type]


class PlanTooCloseError(ValueError):
    """The race is in the past or before the plan's first possible week."""

    def __init__(self, earliest: date) -> None:
        self.earliest = earliest
        super().__init__(
            f"The race is too close for a plan: pick a date from {earliest.isoformat()}"
        )


def _race_distance_label(goal_distance_m: float) -> str:
    label = next(
        (lbl for d, lbl in RACE_DISTANCES if abs(d - goal_distance_m) < 1), None
    )
    return label or f"{goal_distance_m / 1000:g} km"


def generate_plan(
    activities: list[Activity],
    name: str = "",
    goal_distance_m: Optional[float] = None,
    goal_date: Optional[str] = None,
    weekly_target_m: Optional[float] = None,
    weekly_target_s: Optional[float] = None,
    sessions_per_week: int = PLAN_DEFAULT_SESSIONS,
    start_date: Optional[str] = None,
) -> dict:
    """Generate a periodized plan (weeks -> sessions).

    - Race goal (distance + date) or weekly volume target (distance or time).
    - 80/20 distribution, ~+10% weekly progression, deload every 4th week.
    - A race plan ends on race day with the race itself as its last entry;
      its last weeks are a taper and nothing is planned after the race.
    - Support sessions (strength, mobility, rest) are scheduled as planned
      sessions, reduced during taper weeks and dropped after race day.
    """
    sessions_per_week = max(
        PLAN_MIN_SESSIONS, min(PLAN_MAX_SESSIONS, int(sessions_per_week))
    )
    base_date = local_today()
    if start_date:
        try:
            base_date = datetime.strptime(start_date, "%Y-%m-%d").date()
        except ValueError:
            pass

    anchor = base_date + timedelta(days=(7 - base_date.weekday()) % 7)
    race_date: Optional[date] = None
    start_note: Optional[date] = None
    weeks = PLAN_DEFAULT_WEEKS
    if goal_date:
        try:
            target = datetime.strptime(goal_date, "%Y-%m-%d").date()
        except ValueError:
            target = None
        if target is not None:
            race_monday = target - timedelta(days=target.weekday())
            if target < base_date or race_monday < anchor:
                raise PlanTooCloseError(anchor)
            weeks = (race_monday - anchor).days // 7 + 1
            if weeks > PLAN_MAX_WEEKS:
                anchor = race_monday - timedelta(weeks=PLAN_MAX_WEEKS - 1)
                weeks = PLAN_MAX_WEEKS
                start_note = anchor
            race_date = target

    # 1. Determine peak weekly volume (minutes).
    race_mode = bool(goal_distance_m)
    recent: Optional[float] = None
    usual = _race_weekly_min(goal_distance_m) if race_mode else None
    if weekly_target_s is not None and weekly_target_s > 0:
        peak_ceiling = weekly_target_s / 60.0
    elif weekly_target_m is not None and weekly_target_m > 0:
        peak_ceiling = (weekly_target_m / 1000.0) * (WORKOUT_PACES["easy"] / 60.0)
    else:
        recent = _estimate_recent_weekly_min(activities)
        peak_ceiling = (recent * 1.15) if recent else PLAN_DEFAULT_WEEKLY_MIN
        if race_mode:
            peak_ceiling = max(peak_ceiling, usual or 0.0)

    goal_desc = "Weekly volume target"
    if goal_distance_m:
        label = _race_distance_label(goal_distance_m)
        if goal_date:
            goal_desc = f"Race: {label} on {goal_date}"
        else:
            goal_desc = f"Race: {label}"

    # 2. Weekly volume ramp: +10% per week from a 60% start, capped at peak,
    #    with every 4th week stepped back to PLAN_DELOAD_FACTOR of the previous
    #    build week (a deload is a reduction, not a slower increase).
    plan_weeks = []
    current = peak_ceiling * PLAN_RAMP_START
    if race_mode and recent:
        current = min(current, max(recent, PLAN_MIN_START_WEEKLY_MIN))
    for i in range(weeks):
        is_deload = (i + 1) % PLAN_DELOAD_EVERY == 0
        if not is_deload and i:
            current = min(peak_ceiling, current * PLAN_PROGRESSION)
        volume = current * PLAN_DELOAD_FACTOR if is_deload else current
        plan_weeks.append(_build_week(i, volume, sessions_per_week))

    # 3. Taper: a race plan steps down over its last weeks instead of ending at
    #    peak volume. A volume-only plan has no race to peak for.
    taper_weeks = 0
    if goal_distance_m:
        taper_weeks = min(PLAN_TAPER_WEEKS, max(1, weeks - 1))
        start_index = len(plan_weeks) - taper_weeks
        base_volume = (
            plan_weeks[start_index - 1]["volume_min"]
            if start_index > 0
            else plan_weeks[start_index]["volume_min"]
        )
        factors = list(PLAN_TAPER_FACTORS[-taper_weeks:])
        for offset in range(taper_weeks):
            index = start_index + offset
            factor = factors[min(offset, len(factors) - 1)]
            plan_weeks[index] = _build_week(
                index,
                base_volume * factor,
                sessions_per_week,
                week_type="taper",
            )

    # 4. Absolute dates, so planned runs can appear in the Planner. Weeks are
    #    anchored to the Monday on or after the requested start date (or the
    #    moved anchor when the race is more than PLAN_MAX_WEEKS away).
    for week in plan_weeks:
        for session in week["sessions"]:
            session["date"] = (
                anchor + timedelta(days=7 * (week["week"] - 1) + session["day_offset"])
            ).isoformat()

    # 5. Race week: drop runs on/after race day, the long run, and quality in
    #    the final days; then make the race itself the last entry.
    if goal_distance_m and race_date is not None:
        race_week = plan_weeks[-1]
        race_week["type"] = "taper"
        quality_cutoff = race_date - timedelta(days=PLAN_RACE_NO_QUALITY_DAYS)
        kept = []
        for session in race_week["sessions"]:
            day = date.fromisoformat(session["date"])
            if day >= race_date:
                continue
            if session["type"] == "long_run":
                continue
            if session["type"] in ("tempo", "intervals") and day >= quality_cutoff:
                continue
            kept.append(session)
        kept.append(
            {
                "type": "race",
                "date": race_date.isoformat(),
                "duration_min": None,
                "distance_km": round(goal_distance_m / 1000.0, 1),
                "zones": None,
                "description": _workout_description("race"),
                "day_offset": race_date.weekday(),
            }
        )
        kept.sort(key=lambda session: (session["date"], session["day_offset"]))
        race_week["sessions"] = kept
        race_week["volume_min"] = round(
            sum(session.get("duration_min") or 0 for session in kept)
        )

    # 6. Support sessions with absolute dates. Strength is dropped in taper
    #    weeks; every support session on or after race day is dropped.
    support_sessions: list[dict] = []
    for i in range(weeks):
        if taper_weeks:
            is_taper = i >= weeks - taper_weeks
        else:
            is_taper = weeks > 1 and i == weeks - 1
        for default in PLAN_SUPPORT_DEFAULTS:
            if is_taper and default["kind"] == "strength":
                continue
            session_date = anchor + timedelta(days=7 * i + default["day_offset"])
            if race_date is not None and session_date >= race_date:
                continue
            support_sessions.append(
                {
                    "date": session_date.isoformat(),
                    "time": "",
                    "kind": default["kind"],
                    "title": default["title"],
                    "template_key": default["key"],
                    "duration_min": default["duration_min"],
                    "rpe": default["rpe"],
                    "focus": list(default["focus"]),
                    "status": "planned",
                    "week": i + 1,
                    "source": "plan",
                }
            )

    notes: list[dict] = []
    if start_note is not None:
        notes.append({"code": "starts_on", "date": start_note.isoformat()})
    if race_mode:
        peak_weekly_min = max(week["volume_min"] for week in plan_weeks)
        if recent is None:
            notes.append({"code": "no_history"})
        if recent is not None and usual is not None and peak_weekly_min < usual:
            notes.append(
                {
                    "code": "volume_not_reached",
                    "peak": round(peak_weekly_min),
                    "usual": round(usual),
                }
            )
    else:
        peak_weekly_min = peak_ceiling

    return {
        "name": name.strip() or "Training plan",
        "goal_description": goal_desc,
        "kind": "race" if race_mode else "weekly",
        "goal_distance_m": float(goal_distance_m) if race_mode else None,
        "goal_date": race_date.isoformat() if race_date else None,
        "weekly_target_s": (
            int(round(weekly_target_s)) if weekly_target_s is not None else None
        ),
        "weeks": weeks,
        "sessions_per_week": sessions_per_week,
        "peak_weekly_min": round(peak_weekly_min),
        "start_date": (start_note or base_date).isoformat(),
        "week_anchor": anchor.isoformat(),
        "weeks_plan": plan_weeks,
        "support_sessions": support_sessions,
        "notes": notes,
    }


_PLAN_GOAL = re.compile(
    r"^Race:\s*(?P<label>.+?)(?:\s+on\s+(?P<date>\d{4}-\d{2}-\d{2}))?$"
)


def template_key_for_title(title: Optional[str]) -> str:
    """Stable template key when ``title`` is one of the generator defaults."""
    if not title:
        return ""
    for default in PLAN_SUPPORT_DEFAULTS:
        if default["title"] == title:
            return default["key"]
    return ""


def plan_facts(plan_data: Optional[dict], goal_description: str = "") -> dict:
    """Structured facts of a plan, deriving them for plans saved before #24.

    New plans store ``kind``, ``goal_distance_m``, ``goal_date`` and
    ``weekly_target_s`` directly. Older rows only carry ``goal_description``;
    the race distance and date are recovered from its wording when possible and
    the rest stays null so the UI can still translate what it can.
    """
    data = plan_data or {}
    description = goal_description or data.get("goal_description") or ""
    kind = data.get("kind")
    if kind not in ("race", "weekly"):
        kind = "race" if description.strip().lower().startswith("race:") else "weekly"
    goal_distance_m = data.get("goal_distance_m")
    goal_date = data.get("goal_date")
    if kind == "race" and (goal_distance_m is None or goal_date is None):
        match = _PLAN_GOAL.match(description.strip())
        if match:
            label = match.group("label").strip()
            if goal_distance_m is None:
                for distance, known in RACE_DISTANCES:
                    if known.lower() == label.lower():
                        goal_distance_m = float(distance)
                        break
                else:
                    km = re.fullmatch(r"(\d+(?:\.\d+)?)\s*km", label)
                    if km:
                        goal_distance_m = float(km.group(1)) * 1000.0
            if goal_date is None and match.group("date"):
                goal_date = match.group("date")
    weekly_target_s = data.get("weekly_target_s")
    return {
        "kind": kind,
        "goal_distance_m": (
            float(goal_distance_m) if goal_distance_m is not None else None
        ),
        "goal_date": goal_date or None,
        "weekly_target_s": (
            int(weekly_target_s) if weekly_target_s is not None else None
        ),
    }


# ---------------------------------------------------------------------------
# Public helpers for the API
# ---------------------------------------------------------------------------
def zone_definitions() -> list[dict]:
    """Human-readable pace-zone table (for UI explanations)."""
    return [
        {
            "index": i,
            "name": z["name"],
            "weight": PACE_ZONE_WEIGHTS[i],
            "color": z["color"],
            "min": z["min"],
            "max": z["max"],
        }
        for i, z in enumerate(PACE_ZONES)
    ]


def max_hr_for_profile(profile: Optional[dict], today: Optional[date] = None) -> float:
    """Maximal heart rate (bpm) used to scale the heart-rate zones.

    Priority: a plausible ``max_hr`` override in the profile, then the Tanaka
    et al. (2001) age prediction from ``birth_date`` (208 - 0.7 x age), then
    ``HR_MAX_DEFAULT_BPM`` when neither is usable. Age formulas assume an adult
    range: years outside ``_age_from_birth``'s bounds fall back to the default.
    """
    data = profile or {}
    override = _to_float(data.get("max_hr"))
    if (
        override is not None
        and HR_MAX_OVERRIDE_MIN_BPM <= override <= HR_MAX_OVERRIDE_MAX_BPM
    ):
        return override
    age = _age_from_birth(data.get("birth_date"), today=today)
    if age is not None:
        return HR_MAX_AGE_INTERCEPT - HR_MAX_AGE_COEF * age
    return HR_MAX_DEFAULT_BPM


# ---------------------------------------------------------------------------
# Coach context (compact, privacy-conscious snapshot for the LLM)
# ---------------------------------------------------------------------------
def _to_float(value) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _age_from_birth(
    birth_date: Optional[str], today: Optional[date] = None
) -> Optional[int]:
    if not birth_date:
        return None
    try:
        b = datetime.strptime(str(birth_date)[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    today = today or local_today()
    age = today.year - b.year - ((today.month, today.day) < (b.month, b.day))
    return age if 0 <= age < 130 else None


def _utc_sort_key(activity: Activity):
    return activity.start_time or datetime.min.replace(tzinfo=timezone.utc)


def build_snapshot(
    activities: list[Activity],
    rpe_map: dict[str, int],
    profile: dict,
    weights: list[dict],
    shoes: list[dict],
    goals: list[dict],
    notes: dict[str, str],
    recent_n: int = 10,
    feedback_map: Optional[dict] = None,
    sessions: Optional[list] = None,
    nutrition: Optional[list] = None,
    supplements: Optional[list] = None,
) -> dict:
    """Assemble a compact athlete snapshot for the LLM coach.

    Only derived metrics are sent — never raw GPS coordinates — so the
    athlete's routes and home location are not exposed.
    """
    profile = profile or {}
    notes = notes or {}
    weights = weights or []
    activities = [a for a in activities if is_running(a)]
    feedback_map = feedback_map or {}
    sessions = sessions or []
    nutrition = nutrition or []
    supplements = supplements or []

    # Athlete.
    height = _to_float(profile.get("height_cm"))
    latest_weight = weights[0]["weight_kg"] if weights else None
    bmi = (
        (latest_weight / (height / 100.0) ** 2) if (latest_weight and height) else None
    )
    athlete = {
        "name": profile.get("name") or None,
        "age": _age_from_birth(profile.get("birth_date")),
        "height_cm": height,
        "weight_kg": latest_weight,
        "bmi": round(bmi, 1) if bmi else None,
    }

    # Load series and rolling sums.
    hr_max = max_hr_for_profile(profile)
    series = full_load_series(activities, rpe_map, hr_max=hr_max)
    loads = [d["load"] for d in series]
    last_7d = round(sum(loads[-7:]), 1) if loads else 0.0
    prev_7d = round(sum(loads[-14:-7]), 1) if len(loads) > 7 else 0.0
    last_28d = round(sum(loads[-28:]), 1) if loads else 0.0

    dated = [a.start_time for a in activities if a.start_time]
    last_date = local_date(max(dated)) if dated else None
    days_since = (local_today() - last_date).days if last_date else None

    fit = fitness_series(activities, rpe_map, hr_max=hr_max, series=series)
    cur_fit = fit.get("current") or {}
    acwr = (
        acwr_series(activities, rpe_map, hr_max=hr_max, series=series).get("current")
        or {}
    )
    inten = intensity_distribution(activities)["rolling"]
    vo2 = vo2max_and_predictions(activities)

    # All-time best efforts (compact).
    best: dict[float, dict] = {}
    for a in activities:
        if not is_running(a):
            continue
        for eff in cache_mod.best_efforts(a):
            d = eff["distance_m"]
            if d not in best or eff["time_s"] < best[d]["time_s"]:
                best[d] = {
                    "label": eff["label"],
                    "distance_m": d,
                    "time_s": eff["time_s"],
                    "pace_s_per_km": eff["pace_s_per_km"],
                }
    best_list = sorted(best.values(), key=lambda x: x["distance_m"])

    # Recent activities, most recent first (with post-run feedback).
    recent = []
    for a in sorted(activities, key=_utc_sort_key, reverse=True)[:recent_n]:
        st = cache_mod.stats(a)
        note = notes.get(a.id) or (a.description or "")
        fb = feedback_map.get(a.id) or {}
        recent.append(
            {
                "date": local_date(a.start_time).isoformat() if a.start_time else None,
                "type": a.activity_type,
                "distance_km": round(st["distance_m"] / 1000.0, 2),
                "moving_min": round(st["moving_time_s"] / 60.0, 1),
                "pace_s_per_km": st["avg_pace_s_per_km"],
                "rpe": rpe_map.get(a.id),
                "note": note[:200] if note else "",
                "session_type": fb.get("session_type") or None,
                "surface": fb.get("surface") or None,
                "completed": fb.get("completed") or None,
                "readiness": fb.get("readiness"),
                "sleep_quality": fb.get("sleep_quality"),
                "stress": fb.get("stress"),
                "legs": fb.get("legs"),
                "pain": bool(fb.get("pain")),
                "pain_location": fb.get("pain_location") or None,
                "pain_side": fb.get("pain_side") or None,
                "pain_severity": fb.get("pain_severity"),
                "pain_timing": fb.get("pain_timing") or None,
                "pain_trend": fb.get("pain_trend") or None,
                "is_race": bool(fb.get("is_race")),
            }
        )

    def _avg(field):
        vals = [r[field] for r in recent if isinstance(r.get(field), (int, float))]
        return round(sum(vals) / len(vals), 1) if vals else None

    pain_runs = [r for r in recent if r.get("pain")]
    wellness = {
        "readiness_avg_10": _avg("readiness"),
        "sleep_avg_10": _avg("sleep_quality"),
        "stress_avg_10": _avg("stress"),
        "legs_avg_10": _avg("legs"),
        "pain_runs_10": len(pain_runs),
        "pain_locations_10": sorted(
            {r.get("pain_location") for r in pain_runs if r.get("pain_location")}
        ),
        "pain_worsening_10": sum(
            1 for r in pain_runs if r.get("pain_trend") == "worse"
        ),
    }

    # Support sessions (strength/mobility/cross/rest), rolling windows.
    today = local_today()

    def _within(session, days):
        try:
            sd = date.fromisoformat(session.get("date", ""))
        except (ValueError, TypeError):
            return False
        return 0 <= (today - sd).days < days

    def _support_load(items):
        total = 0.0
        for s in items:
            weight = SUPPORT_LOAD_WEIGHTS.get(s.get("kind", "other"), 0.2)
            total += (s.get("rpe") or 0) * (s.get("duration_min") or 0) * weight
        return round(total, 1)

    support_7 = [s for s in sessions if _within(s, 7) and s.get("status") != "skipped"]
    support_28 = [
        s for s in sessions if _within(s, 28) and s.get("status") != "skipped"
    ]
    support = {
        "sessions_7d": len(support_7),
        "sessions_28d": len(support_28),
        "strength_7d": sum(1 for s in support_7 if s.get("kind") == "strength"),
        "mobility_7d": sum(1 for s in support_7 if s.get("kind") == "mobility"),
        "completed_7d": sum(1 for s in support_7 if s.get("status") == "completed"),
        "planned_7d": sum(1 for s in support_7 if s.get("status") == "planned"),
        "support_load_7d": _support_load(support_7),
        "support_load_28d": _support_load(support_28),
    }

    # Fuel & recovery (optional) and weight trend.
    def _safe_date(value):
        try:
            return date.fromisoformat(str(value)[:10])
        except (ValueError, TypeError):
            return None

    def _weight_trend(items):
        if not items:
            return None
        ordered = sorted(items, key=lambda w: w.get("date", ""))
        latest = ordered[-1]
        latest_date = _safe_date(latest.get("date"))
        if latest_date is None:
            return {"latest_kg": latest.get("weight_kg"), "pct_per_week": None}
        window = [
            w
            for w in ordered
            if _safe_date(w.get("date"))
            and 0 <= (latest_date - _safe_date(w.get("date"))).days <= 28
        ]
        if len(window) < 2:
            return {"latest_kg": latest.get("weight_kg"), "pct_per_week": None}
        first = window[0]
        days = (latest_date - _safe_date(first.get("date"))).days
        if days <= 0 or not first.get("weight_kg"):
            return {"latest_kg": latest.get("weight_kg"), "pct_per_week": None}
        pct = (latest["weight_kg"] - first["weight_kg"]) / first["weight_kg"] * 100
        return {
            "latest_kg": latest.get("weight_kg"),
            "pct_per_week": round(pct * 7 / days, 2),
            "window_days": days,
        }

    nutrition_7 = [
        n
        for n in nutrition
        if _safe_date(n.get("date"))
        and 0 <= (local_today() - _safe_date(n.get("date"))).days < 7
    ]

    def _avg_nut(field):
        vals = [n[field] for n in nutrition_7 if isinstance(n.get(field), (int, float))]
        return round(sum(vals) / len(vals), 1) if vals else None

    def _avg_macro(key):
        vals = [
            (n.get("macros") or {}).get(key)
            for n in nutrition_7
            if isinstance((n.get("macros") or {}).get(key), (int, float))
        ]
        return round(sum(vals) / len(vals)) if vals else None

    supplement_summary = []
    for s in supplements:
        if not s.get("active", True):
            continue
        taken = sum(
            1 for n in nutrition_7 if s.get("id") in (n.get("supplements_taken") or [])
        )
        supplement_summary.append({"name": s.get("name"), "taken_days_7d": taken})

    nutrition_summary = {
        "logs_7d": len(nutrition_7),
        "hydration_avg_l": _avg_nut("hydration_l"),
        "energy_avg": _avg_nut("energy"),
        "appetite_avg": _avg_nut("appetite"),
        "steps_avg_7d": _avg_nut("steps"),
        "calories_avg_7d": _avg_macro("calories"),
        "protein_avg_7d": _avg_macro("protein_g"),
        "carbs_avg_7d": _avg_macro("carbs_g"),
        "fat_avg_7d": _avg_macro("fat_g"),
        "fueling_days_7d": sum(
            1
            for n in nutrition_7
            if n.get("fueling_before")
            or n.get("fueling_during")
            or n.get("fueling_after")
        ),
        "supplements": supplement_summary,
        "weight": _weight_trend(weights),
    }

    shoe_list = []
    for s in shoes:
        total_km = s.get("total_km")
        if total_km is None:
            total_km = (s.get("distance_m") or 0) / 1000.0
        shoe_list.append(
            {
                "name": s.get("name"),
                "km": round(total_km, 1),
                "threshold_km": s.get("threshold_km"),
                "retired": bool(s.get("retired")),
            }
        )

    goal_list = []
    for g in goals:
        p = g.get("progress") or {}
        goal_list.append(
            {
                "period": g.get("period"),
                "metric": g.get("metric"),
                "target": g.get("target"),
                "current": p.get("current"),
                "percent": p.get("percent"),
            }
        )

    # --- new analyses: injury links, divergence, conditions -----------------
    checked_at = local_today()
    activity_dates = {
        a.id: local_date(a.start_time).isoformat() for a in activities if a.start_time
    }
    episode_list = injuries.build_episodes(
        feedback_map, activity_dates, today=checked_at
    )
    linked = injuries.link_sessions_to_episodes(
        episode_list, sessions, today=checked_at
    )
    injury_summary = {
        "episodes": [
            {
                "location": e["location"],
                "side": e["side"],
                "first_date": e["first_date"],
                "last_date": e["last_date"],
                "reports": e["reports"],
                "max_severity": e["max_severity"],
                "active": e["active"],
                "verdict": e.get("verdict"),
            }
            for e in episode_list
        ],
        "links": [
            {
                "location": link["location"],
                "pain_first_date": link["pain_first_date"],
                "session_date": link["session_date"],
                "session_title": link["session_title"],
                "session_rpe": link["session_rpe"],
                "hours_before": link["hours_before"],
                "explanation": link["explanation"],
            }
            for link in linked["links"]
        ],
        "observed_rate": linked["summary"].get("observed_rate"),
        "base_rate": linked["summary"].get("base_rate"),
        "reading": linked["summary"].get("reading"),
    }

    conditions: dict[str, int] = {}
    for fb in feedback_map.values():
        label = fb.get("conditions")
        if label:
            conditions[label] = conditions.get(label, 0) + 1

    sessions_detail = [
        {
            "date": s.get("date"),
            "kind": s.get("kind"),
            "title": s.get("title"),
            "rpe": s.get("rpe"),
            "exercises": [e.get("name") for e in s.get("exercises") or []],
        }
        for s in sorted(sessions, key=lambda x: x.get("date") or "", reverse=True)[:5]
    ]

    snapshot = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "athlete": athlete,
        "goals": goal_list,
        "fitness": {
            "date": cur_fit.get("date"),
            "ctl": cur_fit.get("ctl"),
            "atl": cur_fit.get("atl"),
            "tsb": cur_fit.get("tsb"),
            "form": cur_fit.get("form"),
            "form_pct_of_ctl": cur_fit.get("tsb_pct"),
            "calibrating": cur_fit.get("calibrating"),
        },
        "calibration": {
            "days_required": CTL_CALIBRATION_DAYS,
            "in_calibration": cur_fit.get("calibrating"),
            "meaning": "both averages start at zero; no form band is meaningful yet",
        },
        "load_change": {
            "ratio": acwr.get("acwr"),
            "band": acwr.get("band"),
            "gap_days": acwr.get("gap_days"),
            "meaning": "describes how fast load is changing; it is not a risk score",
        },
        "load": {
            "last_7d": last_7d,
            "prev_7d": prev_7d,
            "last_28d": last_28d,
            "days_since_last_run": days_since,
            "last_activity_date": last_date.isoformat() if last_date else None,
        },
        "acwr": {
            "ratio": acwr.get("acwr"),
            "band": acwr.get("band"),
            "acute_load_7d": acwr.get("acute"),
            "chronic_load_28d": acwr.get("chronic"),
        },
        "intensity_28d": {
            "easy_pct": inten["groups"]["easy"]["time_pct"],
            "moderate_pct": inten["groups"]["moderate"]["time_pct"],
            "hard_pct": inten["groups"]["hard"]["time_pct"],
            "target_pct": {"easy": 80, "moderate": 10, "hard": 10},
            "basis": "grade-adjusted pace",
        },
        "divergence": load_divergence(activities, rpe_map, limit=3),
        "injuries": injury_summary,
        "conditions": conditions,
        "sessions_detail": sessions_detail,
        "wellness": wellness,
        "support": support,
        "nutrition": nutrition_summary,
        "vo2max": {
            "effective": vo2.get("effective_vo2max"),
            "seed_label": (vo2.get("seed") or {}).get("label"),
            "predictions": [
                {
                    "label": p["label"],
                    "predicted_time_s": p["predicted_time_s"],
                    "actual_time_s": p["actual_time_s"],
                }
                for p in vo2.get("predictions", [])
            ],
        },
        "best_efforts": best_list,
        "recent_activities": recent,
        "shoes": shoe_list,
    }
    snapshot["key_facts"] = _key_facts(snapshot)
    snapshot["red_flags"] = [
        {"level": item["level"], "title": item["title"]}
        for item in rule_based_insights(snapshot)
    ]
    return snapshot


def coach_block_reasons(snapshot: dict) -> list[str]:
    """Deterministic red flags that disable the LLM coach for this snapshot.

    ADR-0015: the coach never answers over an active pain episode or a sharp
    load increase. Those situations have deterministic insight cards; the
    model's strongest failure mode in the benchmark was answering anyway.
    Returns stable reason codes for the UI to localise.
    """
    reasons: list[str] = []
    episodes = (snapshot.get("injuries") or {}).get("episodes") or []
    if any(episode.get("active") for episode in episodes):
        reasons.append("active_pain")
    band = (snapshot.get("load_change") or {}).get("band")
    if band == "sharp_increase":
        reasons.append("sharp_increase")
    return reasons


def _key_facts(snapshot: dict) -> list[str]:
    """Unambiguous, pre-formatted facts to reduce LLM misreadings."""
    facts: list[str] = []

    load_change = snapshot.get("load_change") or {}
    if load_change.get("gap_days") is not None and load_change["gap_days"] > 7:
        facts.append(
            f"Load-change ratio is withheld: no activity for "
            f"{load_change['gap_days']} days, so the comparison is meaningless."
        )
    if snapshot.get("calibration", {}).get("in_calibration"):
        facts.append(
            "CTL/ATL are still calibrating (fewer than "
            f"{snapshot['calibration']['days_required']} days of history): do not "
            "describe form as fresh or fatigued."
        )

    injury = snapshot.get("injuries") or {}
    if injury.get("episodes"):
        active = [e for e in injury["episodes"] if e.get("active")]
        facts.append(
            f"{len(injury['episodes'])} pain episode(s), {len(active)} active; "
            f"{len(injury.get('links') or [])} link(s) to a hard session."
        )
        if injury.get("base_rate") is not None:
            facts.append(
                f"Injury links: observed in {injury.get('observed_rate')} of lower-limb "
                f"episodes vs a base rate of {injury['base_rate']} of all days "
                f"({injury.get('reading')}). This is a correlation, not a cause."
            )

    for item in snapshot.get("divergence") or []:
        facts.append(
            f"{item['date']} felt {item['direction']} than the pace suggests: "
            f"RPE {item['rpe']} is {item['ratio']}x the pace-based load."
        )

    if snapshot.get("conditions"):
        summary = ", ".join(f"{k} x{v}" for k, v in snapshot["conditions"].items())
        facts.append(f"Recorded conditions: {summary}.")

    acwr = snapshot.get("acwr") or {}
    if acwr.get("ratio") is not None:
        facts.append(
            f"Load change {acwr['ratio']} ({acwr.get('band')}); "
            f"7-day load {acwr.get('acute_load_7d')}, "
            f"chronic 28-day load {acwr.get('chronic_load_28d')}"
        )

    fit = snapshot.get("fitness") or {}
    if fit.get("tsb") is not None:
        facts.append(
            f"Fitness CTL {fit.get('ctl')}, fatigue ATL {fit.get('atl')}, "
            f"form TSB {fit.get('tsb'):+} ({fit.get('form')})"
        )

    inten = snapshot.get("intensity_28d") or {}
    if inten.get("easy_pct") is not None:
        facts.append(
            f"Intensity last 28 days: {inten['easy_pct']}% easy / "
            f"{inten['moderate_pct']}% moderate / {inten['hard_pct']}% hard "
            "(target 80/10/10)"
        )

    load = snapshot.get("load") or {}
    if load.get("last_7d") is not None:
        facts.append(
            f"Load this week {load['last_7d']} vs previous week {load['prev_7d']}"
        )
        prev = load.get("prev_7d")
        if prev:
            pct = round((load["last_7d"] / prev - 1) * 100)
            facts.append(f"Week-on-week load change: {pct:+d}%")

    vo2 = snapshot.get("vo2max") or {}
    if vo2.get("effective"):
        facts.append(f"Effective VO2max {vo2['effective']} ml/kg/min")

    if load.get("last_activity_date"):
        facts.append(
            f"Last run {load['last_activity_date']} "
            f"({load.get('days_since_last_run')} days ago)"
        )

    nutrition = snapshot.get("nutrition") or {}
    steps = nutrition.get("steps_avg_7d")
    if steps is not None:
        facts.append(f"Daily steps (7-day average): {round(steps)}")

    return facts


def rule_based_insights(snapshot: dict) -> list[dict]:
    """Deterministic coaching observations derived from the snapshot.

    These work offline and double as the red flags handed to the LLM, so the
    model never has to discover them itself.
    """
    insights: list[dict] = []

    load_change = snapshot.get("load_change") or {}
    val, band = load_change.get("ratio"), load_change.get("band")
    if val is not None:
        if band == "sharp_increase":
            insights.append(
                {
                    "level": "warn",
                    "title": "Load rose sharply",
                    "text": f"Your 7-day load is {val:.2f}x the previous 28 days. That is a "
                    "steep change; holding this week steady is usually more productive than "
                    "adding more. This describes the change, not an injury risk.",
                }
            )
        elif band == "ramping_up":
            insights.append(
                {
                    "level": "info",
                    "title": "Load ramping up",
                    "text": f"Your 7-day load is {val:.2f}x the previous 28 days. Reasonable "
                    "during a build — keep increases under ~10% per week.",
                }
            )
        elif band == "ramping_down":
            insights.append(
                {
                    "level": "info",
                    "title": "Load ramping down",
                    "text": f"Your 7-day load is {val:.2f}x the previous 28 days. Fine after a "
                    "race or a deload; rebuild gradually rather than in one big week.",
                }
            )
        elif band == "steady":
            insights.append(
                {
                    "level": "good",
                    "title": "Load steady",
                    "text": f"Your 7-day load is {val:.2f}x the previous 28 days — a stable "
                    "progression.",
                }
            )
    if band == "after_gap":
        insights.append(
            {
                "level": "info",
                "title": "Back after a break",
                "text": "More than a week without training, so the load ratio is withheld. "
                "Restart with easy volume before resuming quality work.",
            }
        )

    fit = snapshot.get("fitness") or {}
    tsb = fit.get("tsb")
    if tsb is not None:
        if tsb < INSIGHT_TSB_FATIGUE:
            insights.append(
                {
                    "level": "warn",
                    "title": "High accumulated fatigue",
                    "text": f"Your form (TSB) is {tsb:+.0f}. Consider an easier day or a recovery "
                    "week before the next hard session.",
                }
            )
        elif tsb > INSIGHT_TSB_FRESH:
            insights.append(
                {
                    "level": "good",
                    "title": "Fresh legs",
                    "text": f"Your form (TSB) is {tsb:+.0f} — a good window for a key workout or a race.",
                }
            )

    inten = snapshot.get("intensity_28d") or {}
    easy, mod, hard = (
        inten.get("easy_pct"),
        inten.get("moderate_pct"),
        inten.get("hard_pct"),
    )
    if easy is not None:
        if mod is not None and mod > INSIGHT_MODERATE_MAX_PCT:
            insights.append(
                {
                    "level": "warn",
                    "title": "Too much grey zone",
                    "text": f"Moderate (Z3) is {mod}% of your time. Polarise more: move some of it "
                    "to easy (Z1–Z2) or hard (Z4–Z6).",
                }
            )
        elif (
            hard is not None
            and hard < INSIGHT_HARD_MIN_PCT
            and easy > INSIGHT_EASY_HIGH_PCT
        ):
            insights.append(
                {
                    "level": "info",
                    "title": "Almost all easy",
                    "text": f"Only {hard}% hard work in the last 28 days. Add one quality session "
                    "(tempo or intervals) to stimulate fitness.",
                }
            )
        elif (
            mod is not None
            and hard is not None
            and INSIGHT_EASY_MIN_PCT <= easy <= INSIGHT_EASY_MAX_PCT
            and mod <= INSIGHT_MODERATE_OK_PCT
        ):
            insights.append(
                {
                    "level": "good",
                    "title": "Polarised like a pro",
                    "text": f"Easy {easy}% / moderate {mod}% / hard {hard}% — close to the 80/20 ideal.",
                }
            )

    load = snapshot.get("load") or {}
    last7, prev7 = load.get("last_7d"), load.get("prev_7d")
    if last7 is not None and prev7 and prev7 > 0:
        ratio = last7 / prev7
        if ratio > 1.3:
            insights.append(
                {
                    "level": "warn",
                    "title": "Big week-on-week jump",
                    "text": f"This week's load is {round((ratio - 1) * 100)}% above last week. Cap "
                    "progression near 10% to stay injury-free.",
                }
            )

    for s in snapshot.get("shoes") or []:
        km, thr = s.get("km"), s.get("threshold_km")
        if km is not None and thr and not s.get("retired") and km >= thr:
            insights.append(
                {
                    "level": "warn",
                    "title": f"Shoe due for replacement: {s.get('name')}",
                    "text": f"{km} km logged against a {thr:.0f} km threshold.",
                }
            )

    days_since = load.get("days_since_last_run")
    if days_since is not None and days_since >= INSIGHT_TRAINING_GAP_DAYS:
        insights.append(
            {
                "level": "info",
                "title": "Training gap",
                "text": f"It has been {days_since} days since your last run. Ease back in with an "
                "easy session before adding intensity.",
            }
        )

    vo2 = snapshot.get("vo2max") or {}
    if vo2.get("effective"):
        insights.append(
            {
                "level": "info",
                "title": "Current aerobic ceiling",
                "text": f"Effective VO2max ≈ {vo2['effective']} ml/kg/min (Daniels VDOT). Use the "
                "race predictor table for goal pacing.",
            }
        )

    # Pain recurrence and prevention work (post-run feedback + support sessions).
    wellness = snapshot.get("wellness") or {}
    pain_runs = wellness.get("pain_runs_10") or 0
    if pain_runs >= INSIGHT_PAIN_RUNS:
        locs = ", ".join(wellness.get("pain_locations_10") or [])
        worsening = wellness.get("pain_worsening_10") or 0
        text = f"Pain was reported in {pain_runs} of your last 10 runs"
        if locs:
            text += f" ({locs})"
        if worsening:
            text += f", worsening in {worsening}"
        text += ". Prioritise mobility/strength and consider an easy week or a professional assessment."
        insights.append({"level": "warn", "title": "Recurring pain", "text": text})

    readiness = wellness.get("readiness_avg_10")
    if readiness is not None and readiness <= INSIGHT_READINESS_LOW:
        insights.append(
            {
                "level": "warn",
                "title": "Low readiness",
                "text": f"Average pre-run readiness is {readiness}/5 over your last runs. "
                "Reduce intensity and protect sleep before adding load.",
            }
        )

    support = snapshot.get("support") or {}
    strength_7d = support.get("strength_7d")
    mobility_7d = support.get("mobility_7d")
    if pain_runs >= 1 and (strength_7d == 0 or mobility_7d == 0):
        insights.append(
            {
                "level": "info",
                "title": "Prevention work is light",
                "text": f"Strength sessions this week: {strength_7d or 0}, mobility: {mobility_7d or 0}. "
                "Add 1–2 short sessions to support the painful area.",
            }
        )
    elif support.get("sessions_7d", 0) >= INSIGHT_SUPPORT_SESSIONS_MIN:
        insights.append(
            {
                "level": "good",
                "title": "Durability work on track",
                "text": f"{support.get('sessions_7d')} support sessions this week "
                f"({strength_7d or 0} strength, {mobility_7d or 0} mobility).",
            }
        )

    # Fuel & recovery (context only — never prescriptive).
    nutrition = snapshot.get("nutrition") or {}
    weight = nutrition.get("weight") or {}
    per_week = weight.get("pct_per_week")
    if per_week is not None and per_week <= -WEIGHT_LOSS_WARN_PCT_PER_WEEK:
        insights.append(
            {
                "level": "warn",
                "title": "Rapid weight loss",
                "text": f"You are losing about {abs(per_week):.1f}% of body weight per week. "
                "Rapid loss can hurt performance and increase injury/illness risk — fuel "
                "adequately and consider professional advice.",
            }
        )

    energy = nutrition.get("energy_avg")
    if energy is not None and energy <= INSIGHT_ENERGY_LOW:
        insights.append(
            {
                "level": "info",
                "title": "Low energy",
                "text": f"Average energy is {energy}/5 this week. Check fueling, hydration and "
                "recovery before adding training load.",
            }
        )

    steps_avg = nutrition.get("steps_avg_7d")
    if steps_avg is not None and steps_avg < STEPS_SEDENTARY_WARN:
        band = (snapshot.get("acwr") or {}).get("band")
        extra = ""
        if band in ("ramping_up", "sharp_increase"):
            extra = " Combined with your rising training load, this raises injury risk."
        level = (
            "warn"
            if (
                steps_avg < STEPS_SEDENTARY_HIGH
                or band in ("ramping_up", "sharp_increase")
            )
            else "info"
        )
        insights.append(
            {
                "level": level,
                "title": "Low daily activity (sedentary)",
                "text": f"Average {round(steps_avg)} steps/day this week. Low daily movement is "
                "associated with higher injury risk; add easy walking on rest days."
                + extra,
            }
        )

    if nutrition.get("logs_7d", 0) >= INSIGHT_NUTRITION_LOGS_MIN:
        rarely = [
            s
            for s in (nutrition.get("supplements") or [])
            if s.get("taken_days_7d", 0) <= INSIGHT_SUPPLEMENT_DAYS_MIN
        ]
        if rarely:
            names = ", ".join(s["name"] for s in rarely)
            insights.append(
                {
                    "level": "info",
                    "title": "Supplement adherence",
                    "text": f"Rarely taken this week: {names}. This is adherence tracking only — "
                    "no efficacy or dosing advice.",
                }
            )

    return insights
