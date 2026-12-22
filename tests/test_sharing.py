"""Tests for coach roster sharing: grants, the allow-listed projection and the
coach roster API (ADR-0014).

HTTP tests go through the ASGI app so the middleware, route gating and guards
are exercised; the projection is also tested directly on synthetic activities
and a ``Store`` without HTTP.
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date, datetime, time, timedelta, timezone

import pytest

from app import config, scan, sharing
from app import main as main_module
from app import roster as roster_mod
from app.config import IDENTITY_HEADER, SHARING_CONSENT_VERSION
from app.dates import local_date, local_today, timezone_for_config
from app.parsers import Activity
from app.store import Store
from app.tenancy import store_for, workspace_for, workspace_id
from tests.asgi_client import Response, request
from tests.builders import daily_activity, make_activity, make_points, speed_for_pace
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.make_nutrition import write_nutrition_csv
from tests.fixtures.track import build_run

# Stores are cached per workspace id for the life of the process, so every
# test below uses its own addresses.

# Keys the coach payload must never contain, anywhere, at any depth.
FORBIDDEN_KEYS = frozenset(
    {
        "id",
        "points",
        "route",
        "routes",
        "route_preview",
        "preview",
        "location",
        "note",
        "notes",
        "weight",
        "weights",
        "nutrition",
        "filename",
        "file",
        "files",
        "description",
        "lat",
        "lon",
        "coordinates",
        "exercise",
        "exercises",
        "session",
        "sessions",
        "pain_location",
        "pain_side",
        "pain_severity",
        "pain_timing",
        "pain_trend",
        "verdict",
        "verdicts",
        "readiness",
        "sleep_quality",
        "stress",
        "legs",
        "conditions",
        "is_race",
    }
)

ROSTER_KEYS = frozenset(
    {
        "grant_id",
        "name",
        "shared_since",
        "last_run",
        "runs_7d",
        "distance_7d_m",
        "ctl",
        "atl",
        "tsb",
        "acwr",
        "acwr_band",
        "easy_share_pct",
        "flags",
    }
)
PAIN_KEYS = frozenset({"pain_flag", "pain_reports_14d"})
ACTIVITY_KEYS = frozenset(
    {"date", "distance_m", "moving_time_s", "avg_pace_s_per_km", "rpe"}
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def headers(identity: str, **extra: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, **extra}


def json_headers(identity: str, **extra: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, "Content-Type": "application/json", **extra}


def recent_gpx(days_ago: int = 1) -> bytes:
    # Local noon, so the activity's local day is always today minus days_ago
    # whatever the wall-clock hour in the configured time zone.
    day = local_today() - timedelta(days=days_ago)
    start = datetime.combine(day, time(12, 0), tzinfo=timezone_for_config())
    start = start.astimezone(timezone.utc).replace(microsecond=0)
    return gpx_text(build_run(start=start)).encode("utf-8")


def upload(identity: str, filename: str, body: bytes | None = None) -> dict:
    response = request(
        "POST",
        "/api/upload/running",
        headers=headers(identity),
        query={"filename": filename},
        body=body if body is not None else recent_gpx(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def set_profile(identity: str, name: str) -> None:
    response = request(
        "PUT",
        "/api/profile",
        headers=json_headers(identity),
        body=json.dumps({"name": name}).encode("utf-8"),
    )
    assert response.status_code == 200, response.text


def activity_id(identity: str) -> str:
    response = request("GET", "/api/activities", headers=headers(identity))
    assert response.status_code == 200, response.text
    return response.json()["activities"][0]["id"]


def set_rpe(identity: str, run_id: str, rpe: int) -> None:
    response = request(
        "PUT",
        f"/api/activities/{run_id}/rpe",
        headers=json_headers(identity),
        body=json.dumps({"rpe": rpe}).encode("utf-8"),
    )
    assert response.status_code == 200, response.text


def set_pain_feedback(identity: str, run_id: str) -> None:
    payload = {
        "pain": True,
        "pain_location": "knee",
        "pain_side": "left",
        "pain_severity": 6,
        "pain_timing": "during",
        "pain_trend": "same",
    }
    response = request(
        "PUT",
        f"/api/activities/{run_id}/feedback",
        headers=json_headers(identity),
        body=json.dumps(payload).encode("utf-8"),
    )
    assert response.status_code == 200, response.text


def create_grant(
    identity: str,
    coach_email: str,
    *,
    share_pain: bool = False,
    consent: object = True,
    extra_headers: dict[str, str] | None = None,
) -> Response:
    body = {"coach_email": coach_email, "share_pain": share_pain, "consent": consent}
    return request(
        "POST",
        "/api/sharing/grants",
        headers=json_headers(identity, **(extra_headers or {})),
        body=json.dumps(body).encode("utf-8"),
    )


def grant_id_of(response: Response) -> str:
    assert response.status_code == 200, response.text
    return response.json()["grant"]["id"]


def list_grants(identity: str) -> list[dict]:
    response = request("GET", "/api/sharing/grants", headers=headers(identity))
    assert response.status_code == 200, response.text
    return response.json()["grants"]


def roster(identity: str) -> list[dict]:
    response = request("GET", "/api/roster", headers=headers(identity))
    assert response.status_code == 200, response.text
    return response.json()["athletes"]


def roster_detail(identity: str, grant_id: str) -> Response:
    return request("GET", f"/api/roster/{grant_id}", headers=headers(identity))


def assert_allow_listed(payload: object) -> None:
    """Recursively refuse a forbidden key or a raw ``[lat, lon]`` pair."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            assert key not in FORBIDDEN_KEYS, f"forbidden key {key!r} in payload"
            assert_allow_listed(value)
    elif isinstance(payload, list):
        if len(payload) == 2 and all(
            isinstance(item, (int, float)) and not isinstance(item, bool)
            for item in payload
        ):
            raise AssertionError(f"raw coordinate pair in payload: {payload!r}")
        for item in payload:
            assert_allow_listed(item)


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


# ---------------------------------------------------------------------------
# Isolation without a grant
# ---------------------------------------------------------------------------
def test_a_coach_sees_nothing_without_a_grant(server_mode):
    athlete = "iso-athlete@example.com"
    coach = "iso-coach@example.com"
    upload(athlete, "iso-run.gpx")
    set_profile(athlete, "Alice")

    assert roster(coach) == []
    assert roster_detail(coach, "some-grant-id").status_code == 404
    # The coach's own workspace is untouched and holds no activities.
    own = request("GET", "/api/activities", headers=headers(coach)).json()
    assert own["activities"] == []
    athlete_acts = request("GET", "/api/activities", headers=headers(athlete)).json()
    assert len(athlete_acts["activities"]) == 1


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/sharing/grants"),
        ("POST", "/api/sharing/grants"),
        ("DELETE", "/api/sharing/grants/whatever"),
        ("GET", "/api/roster"),
        ("GET", "/api/roster/whatever"),
    ],
)
def test_new_routes_require_an_identity_in_server_mode(server_mode, method, path):
    response = request(
        method, path, headers={"Content-Type": "application/json"}, body=b"{}"
    )

    assert response.status_code == 401


# ---------------------------------------------------------------------------
# Creating a grant and reading the roster
# ---------------------------------------------------------------------------
def test_create_grant_with_consent_lists_the_athlete_on_the_coach_roster(server_mode):
    athlete = "grant-athlete@example.com"
    coach = "grant-coach@example.com"
    upload(athlete, "grant-run.gpx")
    set_profile(athlete, "Alice")
    set_rpe(athlete, activity_id(athlete), 7)

    created = create_grant(athlete, coach)
    assert created.status_code == 200, created.text
    body = created.json()
    assert set(body) == {"grant", "coach_known"}
    grant = body["grant"]
    assert grant["coach_email"] == coach
    assert grant["share_pain"] is False
    assert grant["consent_version"] == SHARING_CONSENT_VERSION
    assert grant["revoked_at"] is None
    assert grant["active"] is True
    assert grant["last_access_at"] is None
    assert grant["reads"] == 0
    assert body["coach_known"] is False

    athletes = roster(coach)
    assert len(athletes) == 1
    row = athletes[0]
    assert set(row) == ROSTER_KEYS | {"last_access_at"}
    assert row["grant_id"] == grant["id"]
    assert row["name"] == "Alice"
    assert row["shared_since"] == grant["created_at"][:10]
    assert row["last_run"] == (local_today() - timedelta(days=1)).isoformat()
    assert row["runs_7d"] == 1
    assert 2000 < row["distance_7d_m"] < 2500
    assert isinstance(row["ctl"], (int, float))
    assert isinstance(row["atl"], (int, float))
    assert isinstance(row["tsb"], (int, float))
    assert row["acwr"] is None
    assert row["acwr_band"] is None
    assert 0 <= row["easy_share_pct"] <= 100
    assert row["flags"] == []
    assert row["last_access_at"] is not None
    assert "pain_flag" not in row and "pain_reports_14d" not in row
    assert_allow_listed(row)

    detail = roster_detail(coach, grant["id"])
    assert detail.status_code == 200, detail.text
    view = detail.json()
    assert set(view) == {"athlete", "activities"}
    assert set(view["athlete"]) == ROSTER_KEYS
    assert len(view["activities"]) == 1
    run = view["activities"][0]
    assert set(run) == ACTIVITY_KEYS
    assert run["date"] == (local_today() - timedelta(days=1)).isoformat()
    assert run["rpe"] == 7
    assert run["moving_time_s"] > 0
    assert run["avg_pace_s_per_km"] > 0
    assert_allow_listed(view)
    serialized = json.dumps(view)
    assert "route_preview" not in serialized
    assert "grant-run.gpx" not in serialized


def test_coach_known_reports_an_existing_workspace(server_mode):
    athlete = "known-athlete@example.com"
    coach = "known-coach@example.com"
    roster(coach)  # first signed-in request creates the coach's workspace

    created = create_grant(athlete, coach)

    assert created.status_code == 200, created.text
    assert created.json()["coach_known"] is True


def test_a_grant_with_pain_opt_in_exposes_only_a_boolean_and_a_count(server_mode):
    athlete = "pain-athlete@example.com"
    coach = "pain-coach@example.com"
    upload(athlete, "pain-run.gpx")
    set_profile(athlete, "Alice")
    set_pain_feedback(athlete, activity_id(athlete))

    grant_id = grant_id_of(create_grant(athlete, coach, share_pain=True))

    row = roster(coach)[0]
    assert row["grant_id"] == grant_id
    assert row["pain_flag"] is True
    assert row["pain_reports_14d"] == 1
    assert row["flags"] == []
    assert_allow_listed(row)
    assert "knee" not in json.dumps(row)

    view = roster_detail(coach, grant_id).json()
    assert view["athlete"]["pain_flag"] is True
    assert view["athlete"]["pain_reports_14d"] == 1
    assert_allow_listed(view)
    assert "knee" not in json.dumps(view)


def test_a_grant_without_pain_opt_in_hides_the_pain_flag(server_mode):
    athlete = "nopain-athlete@example.com"
    coach = "nopain-coach@example.com"
    upload(athlete, "nopain-run.gpx")
    set_pain_feedback(athlete, activity_id(athlete))

    grant_id = grant_id_of(create_grant(athlete, coach, share_pain=False))

    row = roster(coach)[0]
    assert "pain_flag" not in row
    assert "pain_reports_14d" not in row
    assert "recurring_pain" not in row["flags"]
    view = roster_detail(coach, grant_id).json()
    assert "pain_flag" not in view["athlete"]
    assert "pain_reports_14d" not in view["athlete"]
    assert "knee" not in json.dumps(view)


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------
def test_grant_refuses_the_athletes_own_address(server_mode):
    athlete = "self-athlete@example.com"

    response = create_grant(athlete, athlete.upper())

    assert response.status_code == 400
    assert "own address" in response.json()["detail"]
    assert list_grants(athlete) == []


@pytest.mark.parametrize(
    "coach_email",
    [
        "",
        "   ",
        "not-an-email",
        "name@",
        "@example.com",
        "name@domain",
        "name@domain.",
        "name@.domain.com",
        "name@@example.com",
        "name with space@example.com",
        "name@exa mple.com",
        "name@example..com",
    ],
)
def test_grant_refuses_a_malformed_address(server_mode, coach_email):
    athlete = "malformed-athlete@example.com"

    response = create_grant(athlete, coach_email)

    assert response.status_code == 400, coach_email
    assert "email" in response.json()["detail"].lower()
    assert list_grants(athlete) == []


def test_grant_refuses_a_non_string_address(server_mode):
    athlete = "nonstring-athlete@example.com"

    response = request(
        "POST",
        "/api/sharing/grants",
        headers=json_headers(athlete),
        body=json.dumps({"coach_email": 42, "consent": True}).encode("utf-8"),
    )

    assert response.status_code == 400
    assert list_grants(athlete) == []


@pytest.mark.parametrize("consent", [False, None, "true", 1, 0])
def test_grant_requires_explicit_boolean_consent(server_mode, consent):
    athlete = "consent-athlete@example.com"

    response = create_grant(athlete, "consent-coach@example.com", consent=consent)

    assert response.status_code == 400
    assert "consent" in response.json()["detail"].lower()
    assert list_grants(athlete) == []


def test_grant_refuses_a_body_without_consent(server_mode):
    athlete = "noconsent-athlete@example.com"

    response = request(
        "POST",
        "/api/sharing/grants",
        headers=json_headers(athlete),
        body=json.dumps({"coach_email": "noconsent-coach@example.com"}).encode("utf-8"),
    )

    assert response.status_code == 400
    assert list_grants(athlete) == []


def test_grant_refuses_a_non_boolean_share_pain(server_mode):
    athlete = "sharepain-athlete@example.com"

    response = create_grant(athlete, "sharepain-coach@example.com", share_pain="yes")

    assert response.status_code == 400
    assert list_grants(athlete) == []


def test_grant_refuses_a_duplicate_active_grant(server_mode):
    athlete = "dup-athlete@example.com"
    coach = "dup-coach@example.com"
    assert create_grant(athlete, coach).status_code == 200

    duplicate = create_grant(athlete, f"  {coach.upper()}  ")

    assert duplicate.status_code == 400
    assert "already" in duplicate.json()["detail"].lower()
    assert len(list_grants(athlete)) == 1


def test_grant_requires_a_json_body(server_mode):
    athlete = "form-athlete@example.com"

    response = request(
        "POST",
        "/api/sharing/grants",
        headers={
            IDENTITY_HEADER: athlete,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        body=b"coach_email=form-coach@example.com&consent=true",
    )

    assert response.status_code == 415
    assert list_grants(athlete) == []


@pytest.mark.parametrize("fetch_site", ["cross-site", "same-site"])
def test_grant_refuses_a_cross_site_request(server_mode, fetch_site):
    athlete = "csrf-athlete@example.com"

    response = create_grant(
        athlete,
        "csrf-coach@example.com",
        extra_headers={"Sec-Fetch-Site": fetch_site},
    )

    assert response.status_code == 403
    assert list_grants(athlete) == []


@pytest.mark.parametrize("fetch_site", ["same-origin", "none"])
def test_grant_accepts_a_same_origin_or_absent_fetch_site(server_mode, fetch_site):
    athlete = f"ok-{fetch_site}-athlete@example.com"

    response = create_grant(
        athlete,
        f"ok-{fetch_site}-coach@example.com",
        extra_headers={"Sec-Fetch-Site": fetch_site},
    )

    assert response.status_code == 200, response.text


def test_revoke_refuses_a_cross_site_request_and_unknown_ids(server_mode):
    athlete = "revoke-guard-athlete@example.com"
    grant_id = grant_id_of(create_grant(athlete, "revoke-guard-coach@example.com"))

    cross_site = request(
        "DELETE",
        f"/api/sharing/grants/{grant_id}",
        headers=headers(athlete, **{"Sec-Fetch-Site": "cross-site"}),
    )
    assert cross_site.status_code == 403
    assert list_grants(athlete)[0]["active"] is True

    unknown = request(
        "DELETE", "/api/sharing/grants/no-such-grant", headers=headers(athlete)
    )
    assert unknown.status_code == 404


# ---------------------------------------------------------------------------
# Revocation and re-consent
# ---------------------------------------------------------------------------
def test_revoke_closes_both_roster_routes_on_the_next_request(server_mode):
    athlete = "revoke-athlete@example.com"
    coach = "revoke-coach@example.com"
    upload(athlete, "revoke-run.gpx")
    grant_id = grant_id_of(create_grant(athlete, coach))
    assert len(roster(coach)) == 1
    assert roster_detail(coach, grant_id).status_code == 200

    revoked = request(
        "DELETE",
        f"/api/sharing/grants/{grant_id}",
        headers=headers(athlete, **{"Sec-Fetch-Site": "same-origin"}),
    )

    assert revoked.status_code == 200
    assert revoked.json() == {"ok": True}
    listed = list_grants(athlete)
    assert len(listed) == 1
    assert listed[0]["active"] is False
    assert listed[0]["revoked_at"] is not None
    assert roster(coach) == []
    assert roster_detail(coach, grant_id).status_code == 404

    # Idempotent: revoking again keeps the original revoked_at.
    again = request(
        "DELETE", f"/api/sharing/grants/{grant_id}", headers=headers(athlete)
    )
    assert again.status_code == 200
    assert again.json() == {"ok": True}
    assert list_grants(athlete)[0]["revoked_at"] == listed[0]["revoked_at"]


def test_re_consent_after_a_revoke_creates_a_new_row(server_mode):
    athlete = "reconsent-athlete@example.com"
    coach = "reconsent-coach@example.com"
    upload(athlete, "reconsent-run.gpx")
    first_id = grant_id_of(create_grant(athlete, coach))
    assert (
        request(
            "DELETE", f"/api/sharing/grants/{first_id}", headers=headers(athlete)
        ).status_code
        == 200
    )

    without_consent = create_grant(athlete, coach, consent=False)
    assert without_consent.status_code == 400

    second = create_grant(athlete, coach)
    assert second.status_code == 200, second.text
    second_id = second.json()["grant"]["id"]
    assert second_id != first_id

    listed = {grant["id"]: grant for grant in list_grants(athlete)}
    assert set(listed) == {first_id, second_id}
    assert listed[first_id]["active"] is False
    assert listed[second_id]["active"] is True
    athletes = roster(coach)
    assert len(athletes) == 1
    assert athletes[0]["grant_id"] == second_id
    assert roster_detail(coach, first_id).status_code == 404


# ---------------------------------------------------------------------------
# Another coach
# ---------------------------------------------------------------------------
def test_another_coach_cannot_read_someone_elses_grant(server_mode):
    athlete = "other-athlete@example.com"
    owner_coach = "owner-coach@example.com"
    stranger = "stranger-coach@example.com"
    upload(athlete, "other-run.gpx")
    grant_id = grant_id_of(create_grant(athlete, owner_coach))

    assert roster(stranger) == []
    assert roster_detail(stranger, grant_id).status_code == 404
    assert roster_detail(owner_coach, "unknown-grant-id").status_code == 404
    assert roster_detail(owner_coach, grant_id).status_code == 200


def test_a_coach_request_edits_the_coachs_own_workspace(server_mode):
    athlete = "bind-athlete@example.com"
    coach = "bind-coach@example.com"
    upload(athlete, "bind-run.gpx")
    set_profile(athlete, "Alice")
    grant_id = grant_id_of(create_grant(athlete, coach))

    saved = request(
        "PUT",
        "/api/profile",
        headers=json_headers(coach),
        body=json.dumps({"name": "Coach"}).encode("utf-8"),
    )

    assert saved.status_code == 200
    athlete_profile = request("GET", "/api/profile", headers=headers(athlete)).json()
    assert athlete_profile["name"] == "Alice"
    assert roster_detail(coach, grant_id).json()["athlete"]["name"] == "Alice"


# ---------------------------------------------------------------------------
# Access log
# ---------------------------------------------------------------------------
def test_athlete_listing_shows_last_access_and_counts_reads(server_mode):
    athlete = "access-athlete@example.com"
    coach = "access-coach@example.com"
    upload(athlete, "access-run.gpx")
    grant_id = grant_id_of(create_grant(athlete, coach))

    before = list_grants(athlete)[0]
    assert before["last_access_at"] is None
    assert before["reads"] == 0

    roster(coach)
    after_list = list_grants(athlete)[0]
    assert after_list["reads"] == 1
    assert after_list["last_access_at"] is not None

    assert roster_detail(coach, grant_id).status_code == 200
    roster(coach)
    roster(coach)
    after_reads = list_grants(athlete)[0]
    assert after_reads["reads"] == 4
    assert after_reads["last_access_at"] >= after_list["last_access_at"]

    # One row per grant and per UTC day: first_at, last_at and the count.
    store = store_for(workspace_id(athlete))
    days = store.grant_access_days(grant_id)
    assert len(days) == 1
    assert days[0]["day"] == today_utc().isoformat()
    assert days[0]["reads"] == 4
    assert days[0]["first_at"] <= days[0]["last_at"]


def test_record_access_keeps_one_row_per_utc_day(tmp_path):
    store = Store(tmp_path / "access.db")
    grant = sharing.create_grant(
        store,
        workspace_id("owner@example.com"),
        "coach@example.com",
        False,
        True,
        now=datetime(2026, 3, 1, 8, 0, tzinfo=timezone.utc),
    )
    grant_id = grant["id"]

    sharing.record_access(
        store, grant_id, datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc)
    )
    sharing.record_access(
        store, grant_id, datetime(2026, 3, 1, 11, 30, tzinfo=timezone.utc)
    )
    # 00:30 at UTC+2 is still the previous UTC day.
    sharing.record_access(
        store,
        grant_id,
        datetime(2026, 3, 2, 0, 30, tzinfo=timezone(timedelta(hours=2))),
    )
    sharing.record_access(
        store, grant_id, datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)
    )

    days = store.grant_access_days(grant_id)
    assert [day["day"] for day in days] == ["2026-03-01", "2026-03-02"]
    assert days[0]["first_at"] == "2026-03-01T10:00:00+00:00"
    assert days[0]["last_at"] == "2026-03-01T22:30:00+00:00"
    assert days[0]["reads"] == 3
    assert days[1]["reads"] == 1
    summary = store.grant_access_summary(grant_id)
    assert summary["reads"] == 4
    assert summary["last_access_at"] == "2026-03-02T09:00:00+00:00"


# ---------------------------------------------------------------------------
# Deletion, export and local mode
# ---------------------------------------------------------------------------
def test_deleting_the_athlete_workspace_empties_the_roster(server_mode):
    athlete = "delete-share-athlete@example.com"
    coach = "delete-share-coach@example.com"
    upload(athlete, "delete-share-run.gpx")
    grant_id = grant_id_of(create_grant(athlete, coach))
    assert len(roster(coach)) == 1
    athlete_root = config.DATA_USERS_DIR / workspace_id(athlete)

    deleted = request(
        "POST",
        "/api/account/delete",
        headers=json_headers(athlete),
        body=json.dumps({"confirm": athlete}).encode("utf-8"),
    )

    assert deleted.status_code == 200
    assert not athlete_root.exists()
    assert roster(coach) == []
    assert roster_detail(coach, grant_id).status_code == 404
    # The roster read must not recreate the deleted workspace.
    assert not athlete_root.exists()


def test_account_export_contains_the_grant(server_mode, tmp_path):
    athlete = "export-share-athlete@example.com"
    coach = "export-share-coach@example.com"
    upload(athlete, "export-share-run.gpx")
    grant_id = grant_id_of(create_grant(athlete, coach))
    assert roster_detail(coach, grant_id).status_code == 200

    response = request("GET", "/api/account/export", headers=headers(athlete))
    assert response.status_code == 200, response.text

    exported = tmp_path / "exported.db"
    with zipfile.ZipFile(io.BytesIO(response.body)) as archive:
        assert "coach.db" in archive.namelist()
        exported.write_bytes(archive.read("coach.db"))
    store = Store(exported)
    try:
        grants = store.list_grants()
        assert [grant["coach_email"] for grant in grants] == [coach]
        assert grants[0]["consent_version"] == SHARING_CONSENT_VERSION
        assert store.grant_access_summary(grant_id)["reads"] == 1
    finally:
        store.close()


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/sharing/grants"),
        ("POST", "/api/sharing/grants"),
        ("DELETE", "/api/sharing/grants/some-id"),
        ("GET", "/api/roster"),
        ("GET", "/api/roster/some-id"),
    ],
)
def test_new_routes_are_404_in_local_mode(local_mode, method, path):
    response = request(
        method,
        path,
        headers={"Content-Type": "application/json"},
        body=b'{"coach_email": "coach@example.com", "consent": true}',
    )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Read-only guarantee on the athlete's workspace
# ---------------------------------------------------------------------------
def _store_snapshot(db_path) -> dict:
    """Every persisted table a roster read must leave untouched."""
    store = Store(db_path)
    try:
        return {
            "profile": store.get_profile(),
            "notes": store.all_notes(),
            "rpe": store.all_rpe(),
            "feedback": store.all_feedback(),
            "shoes": store.list_shoes(),
            "shoe_map": store.activity_shoe_map(),
            "weights": store.list_weights(),
            "goals": store.list_goals(),
            "plans": store.list_plans(),
            "sessions": store.list_sessions(),
            "nutrition": store.list_nutrition(),
            "supplements": store.list_supplements(),
            "grants": store.list_grants(),
        }
    finally:
        store.close()


def test_a_roster_read_never_writes_to_the_athlete_workspace(server_mode, monkeypatch):
    athlete = "readonly-athlete@example.com"
    coach = "readonly-coach@example.com"
    workspace = workspace_for(athlete)
    start = datetime.now(timezone.utc).replace(
        hour=8, minute=0, second=0, microsecond=0
    ) - timedelta(days=1)
    (workspace.running_dir / "readonly-run.gpx").write_text(
        gpx_text(build_run(start=start)), encoding="utf-8"
    )
    # An unimported nutrition export: a rescan would import it.
    write_nutrition_csv(workspace.nutrition_dir / "waistline.csv")

    store = Store(workspace.db_path)
    try:
        store.set_profile(
            {
                "name": "Bob",
                "auto_assign_shoe": "1",
                "default_shoe_id": str(store.add_shoe("Daily", "", 600.0)),
            }
        )
        store.set_note("some-activity", "private note")
        store.add_weight("2026-03-01", 72.0)
        grant = sharing.create_grant(store, workspace.id, coach, False, True, now=start)
        grant_id = grant["id"]
    finally:
        store.close()

    def _boom() -> None:
        raise AssertionError("the roster must never trigger a rescan")

    monkeypatch.setattr(main_module, "_rescan", _boom)

    def data_files() -> dict:
        return {
            str(path.relative_to(workspace.root)): (
                path.stat().st_size,
                path.stat().st_mtime_ns,
            )
            for path in sorted(workspace.root.rglob("*"))
            if path.is_file() and path.name != "coach.db"
        }

    files_before = data_files()
    snapshot_before = _store_snapshot(workspace.db_path)

    row = roster(coach)[0]
    assert row["name"] == "Bob"
    assert row["runs_7d"] == 1
    assert roster_detail(coach, grant_id).status_code == 200

    # No file created or touched in the athlete's workspace (the database is
    # excluded because the access log is written into it, by design).
    assert data_files() == files_before
    # Every table other than grant_access is byte-for-byte the same content:
    # no connector import, no auto-shoe assignment, no note or profile write.
    assert _store_snapshot(workspace.db_path) == snapshot_before
    store = Store(workspace.db_path)
    try:
        assert store.activity_shoe_map() == {}
        assert store.list_nutrition() == []
        days = store.grant_access_days(grant_id)
    finally:
        store.close()
    assert len(days) == 1
    assert days[0]["reads"] == 2


def test_scan_activities_reads_files_without_creating_a_database(server_mode):
    workspace = workspace_for("scan-only@example.com")
    start = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(days=1)
    (workspace.running_dir / "scan-run.gpx").write_text(
        gpx_text(build_run(start=start)), encoding="utf-8"
    )

    activities = scan.scan_activities(workspace)

    assert len(activities) == 1
    assert not workspace.db_path.exists()


# ---------------------------------------------------------------------------
# Roster ordering
# ---------------------------------------------------------------------------
def _write_run_files(workspace, days: list[int], step_s: float = 60.0) -> None:
    # Anchor on local days at 08:00 local time so the activity's local date is
    # exactly today minus ``offset``, whatever the UTC/local day boundary.
    tz = timezone_for_config()
    today_local = local_today()
    for offset in days:
        day_local = datetime.combine(
            today_local - timedelta(days=offset), time(8, 0), tzinfo=tz
        )
        day = day_local.astimezone(timezone.utc)
        (workspace.running_dir / f"run-{offset}.gpx").write_text(
            gpx_text(build_run(start=day, step_s=step_s)), encoding="utf-8"
        )


def test_roster_orders_flagged_athletes_first(server_mode):
    flagged_athlete = "order-flagged@example.com"
    quiet_athlete = "order-quiet@example.com"
    coach = "order-coach@example.com"

    flagged_ws = workspace_for(flagged_athlete)
    _write_run_files(flagged_ws, list(range(35)))
    store = Store(flagged_ws.db_path)
    try:
        store.set_profile({"name": "Zoe"})
        parsed = scan.scan_activities(flagged_ws)
        for act in parsed.values():
            offset = (local_today() - local_date(act.start_time)).days
            store.set_rpe(act.id, 8 if offset <= 6 else 4)
        sharing.create_grant(store, flagged_ws.id, coach, False, True)
    finally:
        store.close()

    quiet_ws = workspace_for(quiet_athlete)
    _write_run_files(quiet_ws, [1])
    store = Store(quiet_ws.db_path)
    try:
        store.set_profile({"name": "Aaron"})
        sharing.create_grant(store, quiet_ws.id, coach, False, True)
    finally:
        store.close()

    athletes = roster(coach)

    assert [row["name"] for row in athletes] == ["Zoe", "Aaron"]
    assert athletes[0]["flags"] == ["sharp_increase"]
    assert athletes[0]["acwr_band"] == "sharp_increase"
    assert athletes[0]["acwr"] == pytest.approx(2.0, abs=0.05)
    assert athletes[1]["flags"] == []


# ---------------------------------------------------------------------------
# Direct tests of app/sharing.py
# ---------------------------------------------------------------------------
def test_create_grant_normalises_the_address_and_records_consent(tmp_path):
    store = Store(tmp_path / "sharing.db")
    owner = workspace_id("owner@example.com")

    grant = sharing.create_grant(store, owner, "  Coach@Example.COM ", False, True)

    assert grant["coach_email"] == "coach@example.com"
    assert grant["consent_version"] == SHARING_CONSENT_VERSION
    assert grant["share_pain"] is False
    assert grant["active"] is True
    row = store.get_grant(grant["id"])
    assert row["coach_id"] == workspace_id("coach@example.com")
    assert store.active_grant_for_coach(row["coach_id"])["id"] == grant["id"]
    assert store.active_grant(grant["id"])["id"] == grant["id"]

    with pytest.raises(sharing.SharingError):
        sharing.create_grant(store, owner, "coach@example.com", False, True)
    with pytest.raises(sharing.SharingError):
        sharing.create_grant(store, owner, "owner@example.com", False, True)


# ---------------------------------------------------------------------------
# Direct tests of app/roster.py on synthetic activities and a Store
# ---------------------------------------------------------------------------
TODAY = date(2026, 3, 20)
GRANT_NO_PAIN = {
    "id": "grant-1",
    "created_at": "2026-03-01T10:00:00+00:00",
    "share_pain": False,
}
GRANT_PAIN = {**GRANT_NO_PAIN, "share_pain": True}


def _store(tmp_path) -> Store:
    return Store(tmp_path / "roster.db")


def _run(offset: int, activity_id: str) -> Activity:
    start = datetime(2026, 3, 20, 8, 0, tzinfo=timezone.utc) - timedelta(days=offset)
    return daily_activity(start, activity_id=activity_id)


def _easy_run(offset: int, activity_id: str) -> Activity:
    start = datetime(2026, 3, 20, 8, 0, tzinfo=timezone.utc) - timedelta(days=offset)
    points = make_points([(3600.0, speed_for_pace(400))], start=start, step_s=60.0)
    return make_activity(points, activity_id=activity_id)


def test_roster_row_has_only_the_allow_listed_keys(tmp_path):
    store = _store(tmp_path)
    store.set_profile({"name": "Alice"})
    activities = [_run(1, "run-1"), _run(2, "run-2"), _run(10, "run-10")]

    row = roster_mod.roster_row(activities, store, TODAY, GRANT_NO_PAIN)

    assert set(row) == ROSTER_KEYS
    assert row["grant_id"] == "grant-1"
    assert row["name"] == "Alice"
    assert row["shared_since"] == "2026-03-01"
    assert row["last_run"] == "2026-03-19"
    assert row["runs_7d"] == 2
    assert row["distance_7d_m"] == pytest.approx(24000.0, abs=1.0)
    assert isinstance(row["ctl"], float)
    assert isinstance(row["atl"], float)
    assert isinstance(row["tsb"], float)
    assert row["acwr"] is None
    assert row["acwr_band"] is None
    assert 0 <= row["easy_share_pct"] <= 100
    assert row["flags"] == []
    assert_allow_listed(row)


def test_roster_row_defaults_the_name_to_athlete(tmp_path):
    store = _store(tmp_path)

    row = roster_mod.roster_row([_run(1, "run-1")], store, TODAY, GRANT_NO_PAIN)

    assert row["name"] == "Athlete"


def test_roster_row_is_empty_without_activities(tmp_path):
    store = _store(tmp_path)

    row = roster_mod.roster_row([], store, TODAY, GRANT_NO_PAIN)

    assert row["last_run"] is None
    assert row["runs_7d"] == 0
    assert row["distance_7d_m"] == 0.0
    assert row["ctl"] is None
    assert row["atl"] is None
    assert row["tsb"] is None
    assert row["acwr"] is None
    assert row["acwr_band"] is None
    assert row["easy_share_pct"] == 0.0
    assert row["flags"] == []


def test_roster_row_omits_pain_fields_without_opt_in(tmp_path):
    store = _store(tmp_path)
    activities = [_run(1, "run-1"), _run(2, "run-2")]
    for act in activities:
        store.set_feedback(
            act.id,
            {
                "pain": True,
                "pain_location": "knee",
                "pain_side": "left",
                "pain_severity": 7,
            },
        )

    row = roster_mod.roster_row(activities, store, TODAY, GRANT_NO_PAIN)

    assert set(row) == ROSTER_KEYS
    assert "recurring_pain" not in row["flags"]
    assert_allow_listed(row)


def test_roster_row_counts_pain_reports_in_the_window_with_opt_in(tmp_path):
    store = _store(tmp_path)
    recent = [_run(1, "recent-1"), _run(5, "recent-5"), _run(13, "recent-13")]
    old = [_run(20, "old-20")]
    for act in recent + old:
        store.set_feedback(
            act.id,
            {
                "pain": True,
                "pain_location": "knee",
                "pain_side": "left",
                "pain_severity": 7,
            },
        )

    row = roster_mod.roster_row(recent + old, store, TODAY, GRANT_PAIN)

    assert set(row) == ROSTER_KEYS | PAIN_KEYS
    assert row["pain_flag"] is True
    assert row["pain_reports_14d"] == 3
    assert "recurring_pain" in row["flags"]
    assert_allow_listed(row)
    assert "knee" not in json.dumps(row)


def test_roster_row_pain_flag_is_false_without_a_recent_report(tmp_path):
    store = _store(tmp_path)
    activities = [_run(1, "run-1"), _run(20, "run-20")]
    store.set_feedback(activities[1].id, {"pain": True, "pain_location": "knee"})

    row = roster_mod.roster_row(activities, store, TODAY, GRANT_PAIN)

    assert row["pain_flag"] is False
    assert row["pain_reports_14d"] == 0
    assert "recurring_pain" not in row["flags"]


def test_roster_row_flags_a_sharp_increase_in_load(tmp_path):
    store = _store(tmp_path)
    activities = []
    for offset in range(35):
        act = _run(offset, f"run-{offset}")
        rpe = 8 if offset <= 6 else 4
        store.set_rpe(act.id, rpe)
        activities.append(act)

    row = roster_mod.roster_row(activities, store, TODAY, GRANT_NO_PAIN)

    assert row["acwr"] == pytest.approx(2.0, abs=0.05)
    assert row["acwr_band"] == "sharp_increase"
    assert row["flags"] == ["sharp_increase"]


def test_roster_row_easy_share_is_the_rolling_intensity_share(tmp_path):
    store = _store(tmp_path)
    activities = [_easy_run(2, "easy"), _run(2, "moderate")]

    row = roster_mod.roster_row(activities, store, TODAY, GRANT_NO_PAIN)

    # One 60-minute easy run (400 s/km, Z1) and one 60-minute moderate run
    # (300 s/km, Z3): half the rolling time is easy.
    assert row["easy_share_pct"] == pytest.approx(50.0, abs=1.0)


def test_athlete_view_lists_recent_runs_without_identifiers(tmp_path):
    store = _store(tmp_path)
    store.set_profile({"name": "Alice"})
    count = config.ROSTER_ACTIVITY_LIMIT + 3
    activities = [_run(offset, f"run-{offset}") for offset in range(count)]
    newest = max(activities, key=lambda act: act.start_time)
    store.set_rpe(newest.id, 8)

    view = roster_mod.athlete_view(activities, store, TODAY, GRANT_NO_PAIN)

    assert set(view) == {"athlete", "activities"}
    assert set(view["athlete"]) == ROSTER_KEYS
    rows = view["activities"]
    assert len(rows) == config.ROSTER_ACTIVITY_LIMIT
    assert [row["date"] for row in rows] == sorted(
        (row["date"] for row in rows), reverse=True
    )
    assert rows[0]["date"] == "2026-03-20"
    assert rows[0]["rpe"] == 8
    for row in rows:
        assert set(row) == ACTIVITY_KEYS
        assert row["distance_m"] > 0
        assert row["moving_time_s"] > 0
        assert row["avg_pace_s_per_km"] > 0
    assert_allow_listed(view)
    assert "run-0" not in json.dumps(view)


def test_athlete_view_without_activities_is_empty(tmp_path):
    store = _store(tmp_path)

    view = roster_mod.athlete_view([], store, TODAY, GRANT_PAIN)

    assert view["activities"] == []
    assert set(view["athlete"]) == ROSTER_KEYS | PAIN_KEYS
    assert view["athlete"]["last_run"] is None


def test_excluded_runs_are_ignored_by_the_coach_roster(server_mode):
    athlete = "excluded-athlete@example.com"
    coach = "excluded-coach@example.com"
    upload(athlete, "excluded-run.gpx")
    set_profile(athlete, "Alice")
    grant_id = grant_id_of(create_grant(athlete, coach))
    assert roster(coach)[0]["runs_7d"] == 1

    excluded = request(
        "PUT",
        f"/api/activities/{activity_id(athlete)}/excluded",
        headers=json_headers(athlete),
        body=b'{"excluded": true}',
    )
    assert excluded.status_code == 200, excluded.text

    row = roster(coach)[0]
    assert row["runs_7d"] == 0
    assert row["distance_7d_m"] == 0
    assert row["last_run"] is None
    assert roster_detail(coach, grant_id).json()["activities"] == []
