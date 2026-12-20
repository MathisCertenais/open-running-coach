"""Tests for the route_preview field of activity summaries.

The Today view draws each recent run as a small inline SVG thumbnail from the
summary's route_preview: an evenly downsampled list of at most 24 [lat, lon]
pairs, or [] when the activity has no usable coordinates.
"""

from __future__ import annotations

from app.config import IDENTITY_HEADER
from tests.asgi_client import request
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run

ROUTE_USER = "route-preview@example.com"
NO_COORDS_USER = "route-preview-no-coords@example.com"


def _upload_gpx(identity: str, filename: str, body: bytes) -> None:
    response = request(
        "POST",
        "/api/upload/running",
        headers={IDENTITY_HEADER: identity},
        query={"filename": filename},
        body=body,
    )
    assert response.status_code == 200, response.text


def _summaries(identity: str) -> list[dict]:
    response = request("GET", "/api/activities", headers={IDENTITY_HEADER: identity})
    assert response.status_code == 200, response.text
    return response.json()["activities"]


def test_route_preview_is_present_and_bounded_on_every_summary(server_mode):
    run = build_run()
    _upload_gpx(ROUTE_USER, "route-preview.gpx", gpx_text(run).encode("utf-8"))

    activities = _summaries(ROUTE_USER)

    assert len(activities) == 1
    summary = activities[0]
    assert "route_preview" in summary
    preview = summary["route_preview"]
    assert isinstance(preview, list)
    assert 2 <= len(preview) <= 24
    for pair in preview:
        assert isinstance(pair, list) and len(pair) == 2
        assert all(isinstance(value, (int, float)) for value in pair)
        assert pair == [round(pair[0], 5), round(pair[1], 5)]
    # Both endpoints of the track are kept, rounded to 5 decimals.
    samples = run.samples
    assert preview[0] == [round(samples[0].lat, 5), round(samples[0].lon, 5)]
    assert preview[-1] == [round(samples[-1].lat, 5), round(samples[-1].lon, 5)]


def test_route_preview_is_empty_for_an_activity_without_coordinates(server_mode):
    # Trackpoints without lat/lon attributes: the parser keeps the points with
    # None coordinates, so the activity exists but draws no route.
    body = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">'
        "<trk><name>Indoor run</name><trkseg>"
        "<trkpt><time>2026-04-12T07:30:00Z</time></trkpt>"
        "<trkpt><time>2026-04-12T07:30:10Z</time></trkpt>"
        "</trkseg></trk></gpx>"
    ).encode("utf-8")
    _upload_gpx(NO_COORDS_USER, "no-coords.gpx", body)

    activities = _summaries(NO_COORDS_USER)

    assert len(activities) == 1
    assert activities[0]["route_preview"] == []
