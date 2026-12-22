"""Per-athlete calibration of session-RPE load against pace load (issue #37)."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app import coaching
from app.config import (
    IDENTITY_HEADER,
    RPE_CALIBRATION_RUNS,
    RPE_LOAD_RATIO_DEFAULT,
)
from tests.asgi_client import request
from tests.builders import daily_activity
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run

TODAY = date(2026, 3, 30)


def at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 6, tzinfo=timezone.utc)


def test_rpe_load_uses_the_fixed_ratio_before_calibration():
    activity = daily_activity(at(TODAY), activity_id="one")

    payload = coaching.activity_load(activity, 5)

    assert payload["load"] == pytest.approx(5 * 60 / RPE_LOAD_RATIO_DEFAULT, abs=1)
    assert payload["rpe_factor"] == RPE_LOAD_RATIO_DEFAULT
    assert coaching.rpe_conversion_factor([activity], {"one": 5}) == (
        RPE_LOAD_RATIO_DEFAULT
    )


def test_rpe_conversion_uses_the_athletes_median_after_eight_runs():
    activities = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"run-{n}")
        for n in range(RPE_CALIBRATION_RUNS)
    ]
    # Pace load is 180 and raw RPE load is 300 for RPE 5: ratio 300/180.
    rpe_map = {activity.id: 5 for activity in activities}

    factor = coaching.rpe_conversion_factor(activities, rpe_map)

    assert factor == pytest.approx(300 / 180)
    payload = coaching.activity_load(activities[0], 5, rpe_factor=factor)
    assert payload["load"] == pytest.approx(180, abs=0.5)


def test_calibration_is_a_median_not_a_mean():
    activities = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"run-{n}")
        for n in range(9)
    ]
    rpe_map = {activity.id: 5 for activity in activities}
    rpe_map[activities[-1].id] = 10  # one outlier: ratio 600/180 = 3.33

    factor = coaching.rpe_conversion_factor(activities, rpe_map)

    assert factor == pytest.approx(300 / 180)


def test_adding_a_usual_rpe_to_one_run_barely_moves_the_load_ratio():
    activities = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"run-{n}")
        for n in range(40)
    ]
    baseline = coaching.acwr_series(activities, {}, today=TODAY)["current"]["acwr"]
    with_rpe = coaching.acwr_series(activities, {activities[0].id: 7}, today=TODAY)[
        "current"
    ]["acwr"]

    assert baseline == pytest.approx(1.0, abs=0.02)
    assert abs(with_rpe - baseline) < 0.05


def test_a_clearly_harder_rpe_still_raises_the_load():
    activity = daily_activity(at(TODAY), activity_id="run-1")

    usual = coaching.activity_load(activity, 7)
    hard = coaching.activity_load(activity, 10)

    assert hard["load"] > usual["load"]
    assert hard["rpe_load"] == pytest.approx(10 * 60)


def test_the_activity_detail_reports_the_load_and_its_source(server_mode):
    identity = "rpe-source@example.com"
    headers = {IDENTITY_HEADER: identity}
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=1)
    body = gpx_text(build_run(start=start, with_sensors=False)).encode("utf-8")
    uploaded = request(
        "POST",
        "/api/upload/running",
        headers=headers,
        query={"filename": "run.gpx"},
        body=body,
    )
    assert uploaded.status_code == 200, uploaded.text
    run_id = request("GET", "/api/activities", headers=headers).json()["activities"][0][
        "id"
    ]

    pace_detail = request("GET", f"/api/activities/{run_id}", headers=headers).json()
    assert pace_detail["load"]["source"] == "pace"

    saved = request(
        "PUT",
        f"/api/activities/{run_id}/rpe",
        headers={**headers, "Content-Type": "application/json"},
        body=json.dumps({"rpe": 7}).encode("utf-8"),
    )
    assert saved.status_code == 200, saved.text
    rpe_detail = request("GET", f"/api/activities/{run_id}", headers=headers).json()
    assert rpe_detail["load"]["source"] == "rpe"
    assert rpe_detail["load"]["load"] > 0
