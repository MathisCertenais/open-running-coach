"""Deleting and excluding a single run (issue #36)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timedelta, timezone

from app.config import IDENTITY_HEADER
from app.tenancy import workspace_for
from tests.asgi_client import request
from tests.builders import make_activity, make_points, speed_for_pace
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run

JSON = {"Content-Type": "application/json"}


def _headers(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity}


def _json(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, **JSON}


def _recent_gpx(days_ago: int = 1, **kwargs) -> bytes:
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=days_ago)
    return gpx_text(build_run(start=start, **kwargs)).encode("utf-8")


def _upload(identity: str, filename: str, body: bytes) -> dict:
    response = request(
        "POST",
        "/api/upload/running",
        headers=_headers(identity),
        query={"filename": filename},
        body=body,
    )
    assert response.status_code == 200, response.text
    return response.json()


def _activities(identity: str) -> list[dict]:
    response = request("GET", "/api/activities", headers=_headers(identity))
    assert response.status_code == 200, response.text
    return response.json()["activities"]


def _create_shoe(identity: str, name: str = "Daily", initial_km: float = 0.0) -> int:
    response = request(
        "POST",
        "/api/shoes",
        headers=_json(identity),
        body=json.dumps({"name": name, "initial_km": initial_km}).encode("utf-8"),
    )
    assert response.status_code == 200, response.text
    return response.json()["id"]


def _assign_shoe(identity: str, activity_id: str, shoe_id: int | None) -> None:
    response = request(
        "PUT",
        f"/api/activities/{activity_id}/shoe",
        headers=_json(identity),
        body=json.dumps({"shoe_id": shoe_id}).encode("utf-8"),
    )
    assert response.status_code == 200, response.text


def _figures(identity: str) -> dict:
    endpoints = (
        "/api/summary",
        "/api/monthly",
        "/api/best-efforts",
        "/api/heatmap",
        "/api/matched-runs",
        "/api/coaching/load",
        "/api/coaching/fitness",
        "/api/coaching/acwr",
        "/api/coaching/intensity",
        "/api/coaching/vo2max",
        "/api/coaching/insights",
        "/api/shoes",
        "/api/export/markdown",
    )
    result = {}
    for path in endpoints:
        response = request("GET", path, headers=_headers(identity))
        assert response.status_code == 200, (path, response.text)
        if path == "/api/export/markdown":
            result[path] = response.text
        elif path == "/api/coaching/insights":
            payload = response.json()
            payload.pop("generated_at", None)
            result[path] = payload
        else:
            result[path] = response.json()
    return result


def test_deleting_a_run_removes_file_metadata_and_makes_it_closed(server_mode):
    identity = "delete-run@example.com"
    body = _recent_gpx()
    _upload(identity, "run.gpx", body)
    activity_id = _activities(identity)[0]["id"]
    shoe_id = _create_shoe(identity)

    request(
        "PUT",
        f"/api/activities/{activity_id}/note",
        headers=_json(identity),
        body=json.dumps({"note": "private"}).encode("utf-8"),
    )
    request(
        "PUT",
        f"/api/activities/{activity_id}/rpe",
        headers=_json(identity),
        body=json.dumps({"rpe": 6}).encode("utf-8"),
    )
    request(
        "PUT",
        f"/api/activities/{activity_id}/feedback",
        headers=_json(identity),
        body=json.dumps({"pain": True, "pain_location": "knee"}).encode("utf-8"),
    )
    _assign_shoe(identity, activity_id, shoe_id)

    source = workspace_for(identity).running_dir / "run.gpx"
    assert source.is_file()
    response = request(
        "DELETE", f"/api/activities/{activity_id}", headers=_headers(identity)
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert not source.exists()
    assert _activities(identity) == []

    export = request("GET", "/api/account/export", headers=_headers(identity))
    with zipfile.ZipFile(io.BytesIO(export.body)) as archive:
        names = archive.namelist()
    assert "data/running/run.gpx" not in names

    # Re-importing the same file creates the same activity id: its notes, RPE,
    # feedback and shoe assignment must not come back.
    _upload(identity, "run.gpx", body)
    detail = request(
        "GET", f"/api/activities/{activity_id}", headers=_headers(identity)
    ).json()
    assert detail["id"] == activity_id
    assert detail["note"] != "private"
    assert detail["rpe"] is None
    assert detail["feedback"] is None
    assert detail["shoe"] is None


def test_figures_after_deleting_the_only_run_match_the_empty_start(server_mode):
    identity = "delete-figures@example.com"
    before_import = _figures(identity)
    _upload(identity, "run.gpx", _recent_gpx())
    activity_id = _activities(identity)[0]["id"]
    assert _figures(identity) != before_import

    deleted = request(
        "DELETE", f"/api/activities/{activity_id}", headers=_headers(identity)
    )
    assert deleted.status_code == 200

    assert _figures(identity) == before_import


def test_a_crafted_id_cannot_delete_a_file_outside_the_workspace(server_mode, tmp_path):
    identity = "delete-crafted@example.com"
    _upload(identity, "run.gpx", _recent_gpx())
    workspace = workspace_for(identity)
    outside = tmp_path / "outside.gpx"
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=3)
    outside.write_text(gpx_text(build_run(start=start)), encoding="utf-8")
    (workspace.running_dir / "link.gpx").symlink_to(outside)

    activities = _activities(identity)
    linked = next(item for item in activities if item["filename"] == "outside.gpx")

    for activity_id in (linked["id"], "../outside.gpx", "..%2Foutside.gpx"):
        response = request(
            "DELETE", f"/api/activities/{activity_id}", headers=_headers(identity)
        )
        assert response.status_code == 404
    assert outside.is_file()


def test_a_file_holding_several_activities_is_not_deleted(server_mode, monkeypatch):
    from app import scan as scan_mod

    identity = "delete-multi@example.com"
    real = scan_mod.parse_activities
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=4)

    def two_activities(path):
        activities = real(path)
        if not activities:
            return activities
        second = make_activity(
            make_points([(600.0, speed_for_pace(300))], start=start),
            activity_id="second-from-file",
            name="Second",
        )
        return [activities[0], second]

    monkeypatch.setattr(scan_mod, "parse_activities", two_activities)
    _upload(identity, "shared.gpx", _recent_gpx())

    activities = _activities(identity)
    assert len(activities) == 2
    source = workspace_for(identity).running_dir / "shared.gpx"

    response = request(
        "DELETE",
        f"/api/activities/{activities[0]['id']}",
        headers=_headers(identity),
    )

    assert response.status_code == 400
    assert "exclude" in response.json()["detail"].lower()
    assert source.is_file()
    assert len(_activities(identity)) == 2


def test_excluding_a_run_matches_not_having_it_and_is_reversible(server_mode):
    identity = "exclude-run@example.com"
    _upload(identity, "first.gpx", _recent_gpx(days_ago=1))
    first_id = _activities(identity)[0]["id"]
    shoe_id = _create_shoe(identity, initial_km=100.0)
    _assign_shoe(identity, first_id, shoe_id)
    baseline = _figures(identity)

    _upload(
        identity, "second.gpx", _recent_gpx(days_ago=2, laps=((900.0, 1000.0 / 300),))
    )
    second = next(item for item in _activities(identity) if item["id"] != first_id)
    _assign_shoe(identity, second["id"], shoe_id)
    with_both = _figures(identity)
    assert with_both != baseline

    excluded = request(
        "PUT",
        f"/api/activities/{second['id']}/excluded",
        headers=_json(identity),
        body=json.dumps({"excluded": True}).encode("utf-8"),
    )
    assert excluded.status_code == 200
    assert excluded.json() == {"ok": True, "excluded": True}

    listed = {item["id"]: item for item in _activities(identity)}
    assert listed[second["id"]]["excluded"] is True
    assert listed[first_id]["excluded"] is False
    detail = request(
        "GET", f"/api/activities/{second['id']}", headers=_headers(identity)
    ).json()
    assert detail["excluded"] is True
    assert _figures(identity) == baseline

    restored = request(
        "PUT",
        f"/api/activities/{second['id']}/excluded",
        headers=_json(identity),
        body=json.dumps({"excluded": False}).encode("utf-8"),
    )
    assert restored.status_code == 200
    assert restored.json() == {"ok": True, "excluded": False}
    listed = {item["id"]: item for item in _activities(identity)}
    assert listed[second["id"]]["excluded"] is False
    assert _figures(identity) == with_both


def test_excluded_endpoint_validates_the_body_and_guards_origin(server_mode):
    identity = "exclude-guards@example.com"
    _upload(identity, "run.gpx", _recent_gpx())
    activity_id = _activities(identity)[0]["id"]

    bad_bool = request(
        "PUT",
        f"/api/activities/{activity_id}/excluded",
        headers=_json(identity),
        body=json.dumps({"excluded": "yes"}).encode("utf-8"),
    )
    assert bad_bool.status_code == 400

    cross_site = request(
        "PUT",
        f"/api/activities/{activity_id}/excluded",
        headers={**_json(identity), "Sec-Fetch-Site": "cross-site"},
        body=json.dumps({"excluded": True}).encode("utf-8"),
    )
    assert cross_site.status_code == 403

    not_json = request(
        "PUT",
        f"/api/activities/{activity_id}/excluded",
        headers={
            IDENTITY_HEADER: identity,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        body=b"excluded=true",
    )
    assert not_json.status_code == 415

    cross_delete = request(
        "DELETE",
        f"/api/activities/{activity_id}",
        headers={**_headers(identity), "Sec-Fetch-Site": "cross-site"},
    )
    assert cross_delete.status_code == 403
    assert len(_activities(identity)) == 1
