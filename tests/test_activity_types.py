"""Non-running activities are stored and shown but never feed running numbers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app import coaching
from app.activity import is_running
from app.config import IDENTITY_HEADER
from app.dates import local_today
from tests.asgi_client import request
from tests.builders import make_activity, make_points, speed_for_pace
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run


def _start(days_ago: int) -> datetime:
    """A fixed mid-morning UTC timestamp on the local day ``days_ago`` back.

    Anchored on the local day, never on the wall clock: two uploads for the same
    day must carry the same timestamp (and therefore the same activity id).
    """
    day = local_today() - timedelta(days=days_ago)
    return datetime(day.year, day.month, day.day, 10, 0, tzinfo=timezone.utc)


def gpx_run(days_ago: int, strava_type: str = "9") -> bytes:
    start = _start(days_ago)
    return gpx_text(build_run(start=start), strava_type=strava_type).encode("utf-8")


def gpx_ride(days_ago: int = 4) -> bytes:
    start = _start(days_ago)
    ride = build_run(laps=((3600.0, 24.0 / 3.6),), start=start)
    return gpx_text(ride, strava_type="cycling").encode("utf-8")


def upload(identity: str, filename: str, body: bytes) -> None:
    response = request(
        "POST",
        "/api/upload/running",
        headers={IDENTITY_HEADER: identity},
        query={"filename": filename},
        body=body,
    )
    assert response.status_code == 200, response.text


def get(identity: str, path: str) -> dict:
    response = request("GET", path, headers={IDENTITY_HEADER: identity})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    "activity_type, expected",
    [
        ("running", True),
        ("trail_running", True),
        ("street_running", True),
        ("track_running", True),
        ("unknown", True),
        ("cycling", False),
        ("walking", False),
        ("hiking", False),
        ("swimming", False),
        ("other", False),
    ],
)
def test_is_running_accepts_the_four_running_types_and_unknown(activity_type, expected):
    activity = make_activity([], activity_type=activity_type)

    assert is_running(activity) is expected


def test_a_ride_has_no_training_load():
    points = make_points([(600, speed_for_pace(150))])
    ride = make_activity(points, activity_type="cycling")

    assert coaching.activity_load(ride, None)["load"] == 0.0
    assert coaching.activity_load(ride, 7)["load"] == 0.0


def test_importing_a_ride_changes_no_running_number(server_mode):
    runner = "types-runner@example.com"
    rider = "types-rider@example.com"
    for day in (1, 2, 3):
        upload(runner, f"run-{day}.gpx", gpx_run(day))
        upload(rider, f"run-{day}.gpx", gpx_run(day))
    upload(rider, "ride.gpx", gpx_ride())

    for path in (
        "/api/summary",
        "/api/coaching/vo2max",
        "/api/coaching/acwr",
        "/api/coaching/fitness",
        "/api/coaching/load",
        "/api/best-efforts",
        "/api/monthly",
        "/api/heatmap",
    ):
        assert get(rider, path) == get(runner, path), path

    activities = get(rider, "/api/activities")["activities"]
    ride = next(a for a in activities if a["activity_type"] == "cycling")
    assert ride["is_running"] is False
    assert ride["activity_type_raw"] == "cycling"


def test_best_efforts_ignore_a_non_running_activity():
    from app.analysis import compute_best_efforts

    points = make_points([(1250, speed_for_pace(240))])
    ride = make_activity(points, activity_type="cycling")

    assert compute_best_efforts(ride) == []
