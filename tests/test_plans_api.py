"""Structured plan facts and template keys for the UI (issue #24)."""

from __future__ import annotations

import json

from app import coaching
from app.config import IDENTITY_HEADER
from app.store import Store
from app.tenancy import workspace_for
from tests.asgi_client import request

JSON = {"Content-Type": "application/json"}


def _headers(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, **JSON}


def _create(identity: str, payload: dict) -> dict:
    response = request(
        "POST",
        "/api/coaching/plans",
        headers=_headers(identity),
        body=json.dumps(payload).encode("utf-8"),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_generate_plan_exposes_structured_facts():
    race = coaching.generate_plan(
        [],
        goal_distance_m=21097.5,
        goal_date="2027-02-28",
        start_date="2026-12-22",
        sessions_per_week=4,
    )
    assert race["kind"] == "race"
    assert race["goal_distance_m"] == 21097.5
    assert race["goal_date"] == "2027-02-28"
    assert race["weekly_target_s"] is None
    assert race["goal_description"] == "Race: Half marathon on 2027-02-28"

    weekly = coaching.generate_plan(
        [], weekly_target_s=36000, start_date="2026-12-22", sessions_per_week=4
    )
    assert weekly["kind"] == "weekly"
    assert weekly["goal_distance_m"] is None
    assert weekly["goal_date"] is None
    assert weekly["weekly_target_s"] == 36000
    assert weekly["goal_description"] == "Weekly volume target"


def test_generated_support_sessions_carry_a_stable_template_key():
    plan = coaching.generate_plan(
        [], weekly_target_s=36000, start_date="2026-12-22", sessions_per_week=4
    )

    keys = {session["template_key"] for session in plan["support_sessions"]}
    assert keys == {
        "rest_day",
        "strength_lower_core",
        "mobility_hips_ankles",
        "strength_posterior_calves",
        "mobility_calves_feet",
    }
    assert coaching.template_key_for_title("Rest day") == "rest_day"
    assert coaching.template_key_for_title("My own session") == ""


def test_plan_facts_are_derived_for_plans_saved_before_the_structured_fields():
    old_race = coaching.plan_facts(
        {"goal_description": "Race: Half marathon on 2027-02-28"}
    )
    assert old_race == {
        "kind": "race",
        "goal_distance_m": 21097.0,
        "goal_date": "2027-02-28",
        "weekly_target_s": None,
    }

    old_15k = coaching.plan_facts({"goal_description": "Race: 15 km on 2027-03-07"})
    assert old_15k["goal_distance_m"] == 15000.0
    assert old_15k["goal_date"] == "2027-03-07"

    old_weekly = coaching.plan_facts({"goal_description": "Weekly volume target"})
    assert old_weekly == {
        "kind": "weekly",
        "goal_distance_m": None,
        "goal_date": None,
        "weekly_target_s": None,
    }


def test_plan_api_returns_the_facts_in_post_list_and_detail(server_mode):
    identity = "plan-facts@example.com"
    response = _create(
        identity,
        {
            "goal_distance_m": 15000,
            "goal_date": "2027-02-28",
            "start_date": "2026-12-22",
            "sessions_per_week": 4,
        },
    )
    assert response["kind"] == "race"
    assert response["goal_distance_m"] == 15000.0
    assert response["goal_date"] == "2027-02-28"
    assert response["weekly_target_s"] is None
    assert "15 km" in response["goal_description"]
    plan_id = response["id"]

    listed = request("GET", "/api/coaching/plans", headers=_headers(identity)).json()
    row = listed["plans"][0]
    assert row["id"] == plan_id
    assert row["kind"] == "race"
    assert row["goal_distance_m"] == 15000.0
    assert row["goal_date"] == "2027-02-28"
    assert row["weekly_target_s"] is None
    assert row["goal_description"] == response["goal_description"]

    detail = request(
        "GET", f"/api/coaching/plans/{plan_id}", headers=_headers(identity)
    ).json()
    assert detail["kind"] == "race"
    assert detail["data"]["kind"] == "race"
    assert detail["data"]["goal_distance_m"] == 15000.0
    assert detail["data"]["goal_date"] == "2027-02-28"
    assert detail["data"]["weekly_target_s"] is None
    assert all(
        session["template_key"] for session in detail["data"]["support_sessions"]
    )

    sessions = request(
        "GET",
        "/api/sessions",
        headers=_headers(identity),
        query={"plan_id": str(plan_id)},
    ).json()["sessions"]
    assert sessions
    assert all(session["template_key"] for session in sessions)


def test_an_old_saved_plan_gets_derived_facts_and_template_keys(server_mode):
    identity = "plan-old@example.com"
    workspace = workspace_for(identity)
    store = Store(workspace.db_path)
    try:
        plan_id = store.add_plan(
            "Training plan",
            "Race: 15 km on 2027-03-07",
            4,
            {
                "goal_description": "Race: 15 km on 2027-03-07",
                "weeks_plan": [],
                "support_sessions": [
                    {"title": "Rest day", "date": "2027-03-01", "kind": "rest"}
                ],
                "notes": [],
            },
        )
    finally:
        store.close()

    detail = request(
        "GET", f"/api/coaching/plans/{plan_id}", headers=_headers(identity)
    ).json()
    assert detail["kind"] == "race"
    assert detail["goal_distance_m"] == 15000.0
    assert detail["goal_date"] == "2027-03-07"
    assert detail["weekly_target_s"] is None
    assert detail["data"]["support_sessions"][0]["template_key"] == "rest_day"
    listed = request("GET", "/api/coaching/plans", headers=_headers(identity)).json()
    assert listed["plans"][0]["kind"] == "race"
    assert listed["plans"][0]["goal_date"] == "2027-03-07"


def test_editing_a_default_session_title_clears_its_template_key(server_mode):
    identity = "plan-session-title@example.com"
    plan = _create(
        identity,
        {
            "weekly_target_s": 36000,
            "start_date": "2026-12-22",
            "sessions_per_week": 4,
        },
    )
    assert plan["kind"] == "weekly"
    assert plan["weekly_target_s"] == 36000
    sessions = request("GET", "/api/sessions", headers=_headers(identity)).json()[
        "sessions"
    ]
    rest = next(
        session for session in sessions if session["template_key"] == "rest_day"
    )

    updated = request(
        "PUT",
        f"/api/sessions/{rest['id']}",
        headers=_headers(identity),
        body=json.dumps(
            {
                "date": rest["date"],
                "kind": rest["kind"],
                "title": "Mon repos perso",
                "status": "planned",
            }
        ).encode("utf-8"),
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "Mon repos perso"
    assert updated.json()["template_key"] == ""
