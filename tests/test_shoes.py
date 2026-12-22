"""Shoe starting kilometres, editing and total mileage (issue #39)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from app import report
from app.coach_tools import dispatch
from app.config import IDENTITY_HEADER
from app.store import Store
from tests.asgi_client import request
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run

JSON = {"Content-Type": "application/json"}


def _headers(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, **JSON}


def _create(identity: str, **fields) -> int:
    payload = {"name": "Daily", **fields}
    response = request(
        "POST",
        "/api/shoes",
        headers=_headers(identity),
        body=json.dumps(payload).encode("utf-8"),
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _shoes(identity: str) -> list[dict]:
    response = request("GET", "/api/shoes", headers={IDENTITY_HEADER: identity})
    assert response.status_code == 200, response.text
    return response.json()["shoes"]


def _upload_ten_km(identity: str) -> str:
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=1)
    body = gpx_text(build_run(laps=((3000.0, 1000.0 / 300),), start=start)).encode(
        "utf-8"
    )
    uploaded = request(
        "POST",
        "/api/upload/running",
        headers={IDENTITY_HEADER: identity},
        query={"filename": "ten-km.gpx"},
        body=body,
    )
    assert uploaded.status_code == 200, uploaded.text
    listed = request("GET", "/api/activities", headers={IDENTITY_HEADER: identity})
    return listed.json()["activities"][0]["id"]


def _assign(identity: str, activity_id: str, shoe_id: int) -> None:
    response = request(
        "PUT",
        f"/api/activities/{activity_id}/shoe",
        headers=_headers(identity),
        body=json.dumps({"shoe_id": shoe_id}).encode("utf-8"),
    )
    assert response.status_code == 200, response.text


def test_an_existing_database_opens_with_zero_starting_kilometres(tmp_path):
    db_path = tmp_path / "old.db"
    connection = sqlite3.connect(db_path)
    connection.execute(
        """
        CREATE TABLE shoes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            threshold_km REAL NOT NULL DEFAULT 600,
            retired INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "INSERT INTO shoes (name, threshold_km, created_at) VALUES ('Old', 600, '2026-01-01')"
    )
    connection.commit()
    connection.close()

    store = Store(db_path)
    try:
        assert store.list_shoes()[0]["initial_km"] == 0
    finally:
        store.close()


def test_starting_kilometres_count_in_the_total(server_mode):
    identity = "shoe-initial@example.com"
    shoe_id = _create(identity, initial_km=400, threshold_km=600)
    shoe = _shoes(identity)[0]
    assert shoe["initial_km"] == 400
    assert shoe["total_km"] == 400
    assert shoe["mileage_km"] == 0
    assert shoe["distance_m"] == 0

    run_id = _upload_ten_km(identity)
    _assign(identity, run_id, shoe_id)

    shoe = _shoes(identity)[0]
    assert shoe["initial_km"] == 400
    assert shoe["total_km"] == pytest.approx(410, abs=0.2)
    assert shoe["mileage_km"] == pytest.approx(10, abs=0.2)
    assert shoe["distance_m"] == pytest.approx(10_000, abs=200)
    assert shoe["activities_count"] == 1


def test_the_replacement_warning_includes_starting_kilometres(server_mode):
    identity = "shoe-warning@example.com"
    _create(identity, name="Half worn", initial_km=400, threshold_km=600)
    before = request(
        "GET", "/api/coaching/insights", headers={IDENTITY_HEADER: identity}
    ).json()["insights"]
    assert not any("Half worn" in item["title"] for item in before)

    _create(identity, name="Already there", initial_km=600, threshold_km=600)
    after = request(
        "GET", "/api/coaching/insights", headers={IDENTITY_HEADER: identity}
    ).json()["insights"]
    assert any("Already there" in item["title"] for item in after)


def test_editing_a_pair_updates_its_starting_kilometres(server_mode):
    identity = "shoe-edit@example.com"
    shoe_id = _create(identity, notes="old", initial_km=400, threshold_km=600)

    response = request(
        "PUT",
        f"/api/shoes/{shoe_id}",
        headers=_headers(identity),
        body=json.dumps(
            {
                "name": "Renamed",
                "notes": "new",
                "threshold_km": 700,
                "initial_km": 500,
                "retired": False,
            }
        ).encode("utf-8"),
    )
    assert response.status_code == 200, response.text
    shoe = _shoes(identity)[0]
    assert shoe["name"] == "Renamed"
    assert shoe["notes"] == "new"
    assert shoe["threshold_km"] == 700
    assert shoe["initial_km"] == 500
    assert shoe["total_km"] == 500

    # An older client that omits initial_km must not reset the stored value.
    response = request(
        "PUT",
        f"/api/shoes/{shoe_id}",
        headers=_headers(identity),
        body=json.dumps({"name": "Renamed II", "threshold_km": 700}).encode("utf-8"),
    )
    assert response.status_code == 200
    assert _shoes(identity)[0]["initial_km"] == 500


@pytest.mark.parametrize("field", ["initial_km"])
@pytest.mark.parametrize("bad", [-1, -0.5, float("nan"), float("inf")])
def test_invalid_starting_kilometres_are_refused(server_mode, field, bad):
    identity = f"shoe-bad-{field}-{bad}@example.com".replace("+", "p")
    response = request(
        "POST",
        "/api/shoes",
        headers=_headers(identity),
        body=('{"name": "Bad", "' + field + '": ' + json.dumps(bad) + "}").encode(
            "utf-8"
        ),
    )
    assert response.status_code in (400, 422)

    shoe_id = _create(identity)
    updated = request(
        "PUT",
        f"/api/shoes/{shoe_id}",
        headers=_headers(identity),
        body=('{"name": "Bad", "' + field + '": ' + json.dumps(bad) + "}").encode(
            "utf-8"
        ),
    )
    assert updated.status_code in (400, 422)


def test_non_numeric_starting_kilometres_are_refused(server_mode):
    identity = "shoe-non-numeric@example.com"
    response = request(
        "POST",
        "/api/shoes",
        headers=_headers(identity),
        body=b'{"name": "Bad", "initial_km": "many"}',
    )
    assert response.status_code in (400, 422)


def test_the_report_and_coach_tools_use_total_kilometres():
    data = {
        "profile": {"name": "Runner"},
        "shoes": [
            {
                "name": "Daily",
                "distance_m": 10_000,
                "initial_km": 400,
                "total_km": 410,
                "threshold_km": 600,
            }
        ],
    }
    markdown = report.markdown(report.build(data))
    page = report.html(report.build(data))
    assert "Daily: 410 / 600 km" in markdown
    assert "Daily — 410 / 600 km" in page

    result = dispatch(
        "get_shoes",
        {},
        {
            "shoes": [
                {
                    "id": 1,
                    "name": "Daily",
                    "notes": "",
                    "threshold_km": 600,
                    "retired": False,
                    "distance_m": 10_000,
                    "initial_km": 400,
                    "total_km": 410,
                    "activities_count": 1,
                }
            ]
        },
    )
    assert result["shoes"][0]["distance_km"] == 410
