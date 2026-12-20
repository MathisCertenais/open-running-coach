"""The home KPI labelled 7-day average only covers the last seven calendar days."""

from __future__ import annotations

import json
from datetime import date, timedelta

from app.config import IDENTITY_HEADER
from tests.asgi_client import request

JSON = {"content-type": "application/json"}


def _headers(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, **JSON}


def _day(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


def _log_steps(identity: str, days_ago: int, steps: int) -> None:
    response = request(
        "PUT",
        f"/api/nutrition/{_day(days_ago)}",
        headers=_headers(identity),
        body=json.dumps({"steps": steps}).encode(),
    )
    assert response.status_code == 200


def test_steps_7d_avg_uses_the_seven_day_window_and_skips_empty_days(server_mode):
    identity = "steps-window@example.com"
    _log_steps(identity, 0, 8000)
    _log_steps(identity, 2, 12000)
    _log_steps(identity, 6, 16000)  # oldest day inside the window
    _log_steps(identity, 7, 99999)  # just outside the window: ignored
    _log_steps(identity, 30, 50000)  # old log: ignored

    body = request("GET", "/api/nutrition", headers=_headers(identity)).json()

    # Days without a recorded count are not zero-step days: (8000+12000+16000)/3.
    assert body["steps_7d_avg"] == 12000
    assert len(body["logs"]) == 5


def test_steps_7d_avg_is_null_when_no_recent_step_log_exists(server_mode):
    identity = "steps-old-only@example.com"
    _log_steps(identity, 8, 9000)

    body = request("GET", "/api/nutrition", headers=_headers(identity)).json()

    assert body["steps_7d_avg"] is None
