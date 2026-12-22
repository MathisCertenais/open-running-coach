"""Tests for local-day grouping (COACH_TIMEZONE) across the app."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app import coach_tools, coaching, config, roster
from app.analysis import monthly_stats
from app.dates import local_date
from app.store import Store
from tests.asgi_client import request
from tests.builders import daily_activity, make_activity, make_points
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run


@pytest.fixture
def paris(monkeypatch):
    monkeypatch.setattr(config, "COACH_TIMEZONE", "Europe/Paris")


def test_local_date_uses_paris_for_a_summer_utc_timestamp(paris):
    assert local_date(datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc)) == date(
        2026, 8, 1
    )


def test_local_date_uses_paris_winter_offset(paris):
    assert local_date(datetime(2026, 1, 31, 23, 30, tzinfo=timezone.utc)) == date(
        2026, 2, 1
    )


def test_local_date_keeps_a_timestamp_own_non_utc_offset(paris):
    moment = datetime(2026, 7, 31, 23, 30, tzinfo=timezone(timedelta(hours=-4)))

    assert local_date(moment) == date(2026, 7, 31)


def test_coach_timezone_utc_keeps_the_utc_date(monkeypatch):
    monkeypatch.setattr(config, "COACH_TIMEZONE", "UTC")

    assert local_date(datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc)) == date(
        2026, 7, 31
    )


def test_an_invalid_timezone_warns_and_falls_back(caplog, monkeypatch):
    monkeypatch.setattr(config, "COACH_TIMEZONE", "Not/AZone")
    with caplog.at_level(logging.WARNING, logger="coach"):
        result = local_date(datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc))

    assert isinstance(result, date)
    assert "Invalid COACH_TIMEZONE" in caplog.text


def test_monthly_stats_groups_by_the_local_month(paris):
    points = make_points(
        [(60, 3.0)], start=datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc)
    )

    months = monthly_stats([make_activity(points)])

    assert months[0]["month"] == "2026-08"


def test_load_series_puts_the_run_on_its_local_day(paris):
    activity = daily_activity(
        datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc), activity_id="late-run"
    )

    series = coaching.full_load_series(
        [activity], {"late-run": 5}, today=date(2026, 8, 2)
    )

    by_date = {day["date"]: day for day in series}
    assert by_date["2026-08-01"]["activities"] == 1
    assert by_date["2026-08-01"]["load"] > 0
    assert min(by_date) == "2026-08-01"


def test_plan_recent_volume_uses_local_days(paris, monkeypatch):
    activity = daily_activity(
        datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc), activity_id="late-run"
    )
    monkeypatch.setattr(coaching, "local_today", lambda: date(2026, 8, 2))

    plan = coaching.generate_plan(
        [activity], goal_date=None, weekly_target_s=None, sessions_per_week=4
    )

    # The 60-minute run is inside the last 28 local days: its smoothed weekly
    # volume (15 min) sets the peak at 17, not the 180-min default.
    assert plan["peak_weekly_min"] == 17


def test_coach_tools_report_the_local_date(paris):
    moment = datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc)
    activity = daily_activity(moment, activity_id="late-run")

    result = coach_tools.dispatch(
        "search_activities", {}, {"activities": [activity], "rpe": {}}
    )

    assert result["activities"][0]["date"] == "2026-08-01"


def test_roster_uses_the_local_date(paris, tmp_path):
    store = Store(tmp_path / "roster.db")
    moment = datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc)
    activity = daily_activity(moment, activity_id="late-run")
    grant = {
        "id": "grant-1",
        "created_at": "2026-07-01T10:00:00+00:00",
        "share_pain": False,
    }

    view = roster.athlete_view([activity], store, date(2026, 8, 2), grant)

    assert view["activities"][0]["date"] == "2026-08-01"


def test_the_month_table_endpoint_uses_the_configured_timezone(
    local_mode, paris, monkeypatch
):
    start = datetime(2026, 7, 31, 22, 30, tzinfo=timezone.utc)
    body = gpx_text(build_run(start=start)).encode("utf-8")
    uploaded = request(
        "POST",
        "/api/upload/running",
        query={"filename": "late-run.gpx"},
        body=body,
    )
    assert uploaded.status_code == 200, uploaded.text

    months = request("GET", "/api/monthly").json()["months"]

    assert [month["month"] for month in months] == ["2026-08"]


def test_no_direct_utc_date_conversion_remains_in_app():
    root = Path(__file__).resolve().parents[1] / "app"
    offenders = []
    for path in root.rglob("*.py"):
        if path.name == "dates.py":
            continue
        if "astimezone(timezone.utc).date()" in path.read_text(encoding="utf-8"):
            offenders.append(str(path.relative_to(root)))
    assert offenders == []
