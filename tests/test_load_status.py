"""Load status and pre-race status facts on GET /api/coaching/acwr."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app import coaching
from app import main as main_module
from app.config import (
    IDENTITY_HEADER,
    RACE_STATUS_WINDOW_DAYS,
    TSB_FRESH_ABOVE,
    TSB_TIRED_BELOW,
)
from app.store import Store
from app.tenancy import workspace_for
from tests.asgi_client import request
from tests.builders import daily_activity

TODAY = date(2026, 3, 30)


def at(day: date, hour: int = 6) -> datetime:
    """A UTC timestamp on a given day."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


def race_plan(goal_date: str, distance_m: float = 21097.0) -> dict:
    """A plan carrying the stored #24 facts, as the plans API returns it."""
    return {
        "kind": "race",
        "goal_date": goal_date,
        "goal_distance_m": distance_m,
        "weekly_target_s": None,
        "goal_description": f"Race: Half marathon on {goal_date}",
        "data": {
            "kind": "race",
            "goal_date": goal_date,
            "goal_distance_m": distance_m,
            "weekly_target_s": None,
        },
    }


def old_race_plan(goal_date: str) -> dict:
    """A plan saved before #24: only the English goal sentence carries it."""
    description = f"Race: Half marathon on {goal_date}"
    return {
        "goal_description": description,
        "data": {"goal_description": description, "weeks_plan": []},
    }


def weekly_plan() -> dict:
    return {
        "kind": "weekly",
        "goal_date": None,
        "goal_distance_m": None,
        "weekly_target_s": 36000,
        "goal_description": "Weekly volume target",
        "data": {"kind": "weekly", "weekly_target_s": 36000},
    }


# ---------------------------------------------------------------------------
# Load status
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "band, acwr",
    [
        ("ramping_down", 0.75),
        ("steady", 1.0),
        ("ramping_up", 1.4),
        ("sharp_increase", 1.8),
        ("after_gap", None),
        ("no_data", None),
    ],
)
def test_load_status_reports_the_last_day_band_and_ratio(band, acwr):
    payload = {
        "days": [
            {"date": "2026-03-29", "band": "ramping_down", "acwr": 0.7},
            {"date": "2026-03-30", "band": band, "acwr": acwr},
        ],
        "current": None,
    }

    assert coaching.load_status(payload) == {"code": band, "factor": acwr}


@pytest.mark.parametrize("payload", [None, {}, {"days": [], "current": None}])
def test_load_status_without_days_is_no_data(payload):
    assert coaching.load_status(payload) == {"code": "no_data", "factor": None}


def test_load_status_matches_the_acwr_series_states():
    constant = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"run-{n}")
        for n in range(40)
    ]
    after_gap = [
        daily_activity(at(TODAY - timedelta(days=30 - n)), activity_id=f"q-{n}")
        for n in range(21)
    ]
    early = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"e-{n}")
        for n in range(3)
    ]

    steady = coaching.acwr_series(constant, {}, today=TODAY)
    status = coaching.load_status(steady)
    assert status["code"] == "steady"
    assert status["factor"] == pytest.approx(1.0, abs=0.02)
    assert status["factor"] == steady["days"][-1]["acwr"]

    gap = coaching.load_status(coaching.acwr_series(after_gap, {}, today=TODAY))
    assert gap == {"code": "after_gap", "factor": None}

    empty = coaching.load_status(coaching.acwr_series(early, {}, today=TODAY))
    assert empty == {"code": "no_data", "factor": None}


# ---------------------------------------------------------------------------
# Race status
# ---------------------------------------------------------------------------
def test_race_status_reports_a_race_within_the_window():
    plans = [race_plan((TODAY + timedelta(days=10)).isoformat())]

    assert coaching.race_status(plans, tsb=2.0, today=TODAY) == {
        "days": 10,
        "distance_m": 21097.0,
        "tsb": 2.0,
        "tsb_band": "neutral",
    }


def test_race_status_includes_race_day_as_zero_days():
    plans = [race_plan(TODAY.isoformat(), distance_m=10000.0)]

    assert coaching.race_status(plans, tsb=None, today=TODAY) == {
        "days": 0,
        "distance_m": 10000.0,
        "tsb": None,
        "tsb_band": None,
    }


def test_race_status_includes_the_last_day_of_the_window():
    last = (TODAY + timedelta(days=RACE_STATUS_WINDOW_DAYS)).isoformat()

    status = coaching.race_status([race_plan(last)], tsb=0.0, today=TODAY)

    assert status is not None
    assert status["days"] == RACE_STATUS_WINDOW_DAYS


def test_race_status_ignores_races_beyond_the_window_or_in_the_past():
    beyond = (TODAY + timedelta(days=RACE_STATUS_WINDOW_DAYS + 1)).isoformat()
    past = (TODAY - timedelta(days=1)).isoformat()
    plans = [race_plan(beyond), race_plan(past)]

    assert coaching.race_status(plans, tsb=0.0, today=TODAY) is None


def test_race_status_ignores_weekly_plans_and_races_without_a_date():
    plans = [
        weekly_plan(),
        {"kind": "race", "goal_date": None, "goal_distance_m": 10000.0},
    ]

    assert coaching.race_status(plans, tsb=0.0, today=TODAY) is None


def test_race_status_picks_the_soonest_race():
    plans = [
        race_plan((TODAY + timedelta(days=12)).isoformat(), distance_m=42195.0),
        race_plan((TODAY + timedelta(days=4)).isoformat(), distance_m=5000.0),
    ]

    status = coaching.race_status(plans, tsb=0.0, today=TODAY)

    assert status is not None
    assert status["days"] == 4
    assert status["distance_m"] == 5000.0


def test_race_status_falls_back_to_the_goal_description_of_old_plans():
    goal = (TODAY + timedelta(days=7)).isoformat()

    status = coaching.race_status([old_race_plan(goal)], tsb=None, today=TODAY)

    assert status is not None
    assert status["days"] == 7
    assert status["distance_m"] == 21097.0


def test_race_status_without_plans_is_none():
    assert coaching.race_status([], tsb=3.0, today=TODAY) is None


@pytest.mark.parametrize(
    "tsb, expected",
    [
        (TSB_TIRED_BELOW - 0.1, "tired"),
        (TSB_TIRED_BELOW, "neutral"),
        (0.0, "neutral"),
        (TSB_FRESH_ABOVE, "neutral"),
        (TSB_FRESH_ABOVE + 0.1, "fresh"),
        (None, None),
    ],
)
def test_race_status_form_band_thresholds(tsb, expected):
    plan = race_plan((TODAY + timedelta(days=3)).isoformat())

    status = coaching.race_status([plan], tsb=tsb, today=TODAY)

    assert status is not None
    assert status["tsb"] == tsb
    assert status["tsb_band"] == expected


# ---------------------------------------------------------------------------
# API route
# ---------------------------------------------------------------------------
def test_acwr_route_exposes_status_and_race_status(server_mode, monkeypatch):
    identity = "load-status@example.test"
    monkeypatch.setattr(main_module, "local_today", lambda: TODAY)
    monkeypatch.setattr(coaching, "local_today", lambda: TODAY)
    workspace = workspace_for(identity)
    goal_date = (TODAY + timedelta(days=10)).isoformat()
    store = Store(workspace.db_path)
    try:
        store.add_plan(
            "Half marathon plan",
            f"Race: Half marathon on {goal_date}",
            3,
            {
                "kind": "race",
                "goal_date": goal_date,
                "goal_distance_m": 21097.0,
                "goal_description": f"Race: Half marathon on {goal_date}",
            },
        )
    finally:
        store.close()

    response = request("GET", "/api/coaching/acwr", headers={IDENTITY_HEADER: identity})
    assert response.status_code == 200, response.text
    payload = response.json()

    assert payload["days"] == []
    assert payload["current"] is None
    assert payload["status"] == {"code": "no_data", "factor": None}
    assert payload["race_status"] == {
        "days": 10,
        "distance_m": 21097.0,
        "tsb": None,
        "tsb_band": None,
    }
