"""Per-workspace caching of file-only activity computations (issue #20)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app import activity as activity_mod
from app.config import IDENTITY_HEADER
from tests.asgi_client import request
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run

JSON_HEADERS = {"Content-Type": "application/json"}


def _headers(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity}


def _upload(identity: str, filename: str, body: bytes) -> None:
    response = request(
        "POST",
        "/api/upload/running",
        headers=_headers(identity),
        query={"filename": filename},
        body=body,
    )
    assert response.status_code == 200, response.text


def _fixture_body(**kwargs) -> bytes:
    return gpx_text(build_run(**kwargs)).encode("utf-8")


def _recent_start() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=1)


def _summaries(identity: str) -> list[dict]:
    response = request("GET", "/api/activities", headers=_headers(identity))
    assert response.status_code == 200, response.text
    return response.json()["activities"]


def test_a_second_request_reuses_cached_activity_stats(server_mode, monkeypatch):
    identity = "cache-count@example.com"
    _upload(identity, "run.gpx", _fixture_body())
    assert len(_summaries(identity)) == 1

    calls: list[str] = []
    original = activity_mod.compute_stats

    def spy(activity):
        calls.append(activity.id)
        return original(activity)

    monkeypatch.setattr(activity_mod, "compute_stats", spy)

    for path in (
        "/api/activities",
        "/api/summary",
        "/api/coaching/insights",
        "/api/coaching/fitness",
        "/api/coaching/acwr",
        "/api/coaching/load",
        "/api/coaching/intensity",
        "/api/coaching/vo2max",
        "/api/best-efforts",
        "/api/monthly",
        "/api/heatmap",
        "/api/matched-runs",
    ):
        response = request("GET", path, headers=_headers(identity))
        assert response.status_code == 200, (path, response.text)

    assert calls == []


def test_cached_and_recomputed_coaching_responses_are_identical(server_mode):
    identity = "cache-identical@example.com"
    _upload(
        identity,
        "run.gpx",
        _fixture_body(with_sensors=True, start=_recent_start()),
    )
    activity_id = _summaries(identity)[0]["id"]
    request(
        "PUT",
        f"/api/activities/{activity_id}/rpe",
        headers={**_headers(identity), **JSON_HEADERS},
        body=json.dumps({"rpe": 7}).encode("utf-8"),
    )

    endpoints = (
        "/api/activities",
        "/api/summary",
        "/api/best-efforts",
        "/api/monthly",
        "/api/heatmap",
        "/api/matched-runs",
        "/api/coaching/load",
        "/api/coaching/fitness",
        "/api/coaching/acwr",
        "/api/coaching/intensity",
        "/api/coaching/vo2max",
        "/api/coaching/insights",
    )

    def snapshot() -> dict[str, dict]:
        result = {}
        for path in endpoints:
            response = request("GET", path, headers=_headers(identity))
            assert response.status_code == 200, (path, response.text)
            payload = response.json()
            payload.pop("generated_at", None)
            result[path] = payload
        return result

    cached = snapshot()
    # /api/reload re-reads the workspace and drops the per-activity cache, so
    # the second pass recomputes everything from the files.
    reloaded = request("POST", "/api/reload", headers=_headers(identity))
    assert reloaded.status_code == 200
    recomputed = snapshot()

    assert cached == recomputed


def test_rpe_change_is_reflected_on_the_next_response(server_mode):
    identity = "cache-rpe@example.com"
    _upload(identity, "run.gpx", _fixture_body(start=_recent_start()))
    activity_id = _summaries(identity)[0]["id"]
    before = sum(
        day["load"]
        for day in request(
            "GET", "/api/coaching/load", headers=_headers(identity)
        ).json()["days"]
    )

    saved = request(
        "PUT",
        f"/api/activities/{activity_id}/rpe",
        headers={**_headers(identity), **JSON_HEADERS},
        body=json.dumps({"rpe": 10}).encode("utf-8"),
    )
    assert saved.status_code == 200
    after = sum(
        day["load"]
        for day in request(
            "GET", "/api/coaching/load", headers=_headers(identity)
        ).json()["days"]
    )

    assert after != before


def test_max_heart_rate_change_is_reflected_on_the_next_response(server_mode):
    identity = "cache-hrmax@example.com"
    _upload(
        identity,
        "run.gpx",
        _fixture_body(with_sensors=True, start=_recent_start()),
    )
    first = request("GET", "/api/coaching/load", headers=_headers(identity))
    assert first.status_code == 200

    def set_birth(value: str) -> None:
        response = request(
            "PUT",
            "/api/profile",
            headers={**_headers(identity), **JSON_HEADERS},
            body=json.dumps({"name": "Runner", "birth_date": value}).encode("utf-8"),
        )
        assert response.status_code == 200

    set_birth("1950-01-01")
    older = sum(
        day["load"]
        for day in request(
            "GET", "/api/coaching/load", headers=_headers(identity)
        ).json()["days"]
    )
    set_birth("2010-01-01")
    younger = sum(
        day["load"]
        for day in request(
            "GET", "/api/coaching/load", headers=_headers(identity)
        ).json()["days"]
    )

    # Tanaka (2001): a younger athlete has a higher predicted HRmax, so the
    # same heart-rate samples fall in lower zones and the load differs.
    assert older != younger


def test_file_change_is_reflected_on_the_next_response(server_mode):
    identity = "cache-file@example.com"
    _upload(identity, "run.gpx", _fixture_body())
    first = _summaries(identity)[0]["stats"]["distance_m"]

    # Re-upload the same filename with a longer, different run.
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=2)
    _upload(
        identity,
        "run.gpx",
        _fixture_body(laps=((600.0, 1000.0 / 300),), start=start),
    )
    second = _summaries(identity)[0]["stats"]["distance_m"]

    assert second != first
