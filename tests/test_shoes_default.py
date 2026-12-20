"""Regression: the default-shoe routes must not be captured by /api/shoes/{shoe_id}.

Route matching is declaration-ordered; when /api/shoes/{shoe_id} was declared
before /api/shoes/default, a PUT to the latter was parsed as shoe_id="default"
and answered 422.
"""

from __future__ import annotations

import json

from app.config import IDENTITY_HEADER
from tests.asgi_client import request

JSON = {"content-type": "application/json"}


def _headers(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, **JSON}


def _create_shoe(identity: str, name: str) -> int:
    response = request(
        "POST",
        "/api/shoes",
        headers=_headers(identity),
        body=json.dumps({"name": name}).encode(),
    )
    assert response.status_code == 200
    return response.json()["id"]


def test_put_shoes_default_sets_the_default_shoe(server_mode):
    identity = "shoes-default@example.com"
    shoe_id = _create_shoe(identity, "Daily")

    response = request(
        "PUT",
        "/api/shoes/default",
        headers=_headers(identity),
        body=json.dumps({"shoe_id": shoe_id, "auto_assign": True}).encode(),
    )

    assert response.status_code == 200
    assert response.json()["shoe_id"] == shoe_id
    assert response.json()["auto_assign"] is True

    current = request("GET", "/api/shoes/default", headers=_headers(identity))
    assert current.status_code == 200
    assert current.json() == {"shoe_id": shoe_id, "auto_assign": True}


def test_put_shoes_by_id_still_updates_the_shoe(server_mode):
    identity = "shoes-by-id@example.com"
    shoe_id = _create_shoe(identity, "Daily")

    response = request(
        "PUT",
        f"/api/shoes/{shoe_id}",
        headers=_headers(identity),
        body=json.dumps({"name": "Daily II", "threshold_km": 700}).encode(),
    )
    assert response.status_code == 200

    shoes = request("GET", "/api/shoes", headers=_headers(identity)).json()["shoes"]
    assert [shoe["name"] for shoe in shoes] == ["Daily II"]
