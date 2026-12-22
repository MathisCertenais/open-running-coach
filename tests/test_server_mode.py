"""Tests for the hosted mode: identity enforcement, isolation and gating.

Driven through the ASGI app so the middleware is exercised, not bypassed. See
`tests/asgi_client.py` for why the app is not driven through FastAPI's own test
client.
"""

from __future__ import annotations

import html
import io
import json
import re
import zipfile

import pytest

from app import config, tenancy
from app.config import IDENTITY_HEADER
from app.tenancy import workspace_for, workspace_id
from tests.asgi_client import request
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run

# Each test uses its own addresses: stores are cached per workspace id.
ALICE = "isolation-alice@example.com"
BOB = "isolation-bob@example.com"
AUTH = "auth@example.com"
PROFILE_ALICE = "profile-alice@example.com"
PROFILE_BOB = "profile-bob@example.com"
INDEX = "index@example.com"
DOCS = "docs@example.com"
ACCOUNT = "account@example.com"
EXPORT = "export@example.com"
DELETE_WRONG = "delete-wrong@example.com"
DELETE_ACCOUNT = "delete-account@example.com"
DELETE_KEEP = "delete-keep@example.com"
CSRF = "csrf@example.com"
DELETE_ALICE = "delete-alice@example.com"
DELETE_BOB = "delete-bob@example.com"


def alice_headers() -> dict[str, str]:
    return {IDENTITY_HEADER: ALICE}


def bob_headers() -> dict[str, str]:
    return {IDENTITY_HEADER: BOB}


def gpx_bytes() -> bytes:
    return gpx_text(build_run()).encode("utf-8")


def upload(headers: dict[str, str], filename: str) -> dict:
    response = request(
        "POST",
        "/api/upload/running",
        headers=headers,
        query={"filename": filename},
        body=gpx_bytes(),
    )
    assert response.status_code == 200, response.text
    return response.json()


def json_headers(identity: str, **extra: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, "Content-Type": "application/json", **extra}


# ---------------------------------------------------------------------------
# Identity enforcement
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/api/activities", "/api/export/markdown"])
def test_server_mode_without_the_header_is_401(server_mode, path):
    assert request("GET", path).status_code == 401


def test_server_mode_with_an_empty_header_is_401(server_mode):
    headers = {IDENTITY_HEADER: "   "}

    assert request("GET", "/api/activities", headers=headers).status_code == 401


def test_server_mode_with_the_header_serves_the_workspace(server_mode):
    headers = {IDENTITY_HEADER: AUTH}
    activities = request("GET", "/api/activities", headers=headers)

    assert activities.status_code == 200
    assert activities.json()["activities"] == []

    report = request("GET", "/api/export/markdown", headers=headers)
    assert report.status_code == 200
    assert report.headers["content-type"].startswith("text/markdown")


def test_local_mode_needs_no_identity(local_mode):
    response = request("GET", "/api/activities")

    assert response.status_code == 200


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/coaching/chat/status"),
        ("GET", "/api/wger/status"),
        ("POST", "/api/wger/pull"),
        ("GET", "/docs"),
    ],
)
def test_identity_is_checked_before_route_gating(server_mode, method, path):
    """An unauthenticated visitor must not learn which routes are omitted."""
    assert request(method, path).status_code == 401


# ---------------------------------------------------------------------------
# API docs
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_are_not_offered_in_server_mode(server_mode, path):
    headers = {IDENTITY_HEADER: DOCS}

    assert request("GET", path, headers=headers).status_code == 404


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_api_docs_stay_available_in_local_mode(local_mode, path):
    assert request("GET", path).status_code == 200


# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------
def test_an_activity_is_visible_to_its_owner_only(server_mode):
    upload(alice_headers(), "alice-run.gpx")

    alice_activities = request(
        "GET", "/api/activities", headers=alice_headers()
    ).json()["activities"]
    bob_activities = request("GET", "/api/activities", headers=bob_headers()).json()[
        "activities"
    ]

    assert len(alice_activities) == 1
    assert bob_activities == []


def test_profiles_are_isolated(server_mode):
    payload = json.dumps(
        {"name": "Alice", "height_cm": "170", "birth_date": "1990-01-01"}
    ).encode("utf-8")

    alice = {IDENTITY_HEADER: PROFILE_ALICE, "Content-Type": "application/json"}
    bob = {IDENTITY_HEADER: PROFILE_BOB}
    saved = request("PUT", "/api/profile", headers=alice, body=payload)
    assert saved.status_code == 200

    alice_profile = request("GET", "/api/profile", headers=alice).json()
    bob_profile = request("GET", "/api/profile", headers=bob).json()

    assert alice_profile.get("name") == "Alice"
    assert bob_profile.get("name") != "Alice"


def test_deleting_a_workspace_leaves_the_other_intact(server_mode):
    alice = {IDENTITY_HEADER: DELETE_ALICE}
    bob = {IDENTITY_HEADER: DELETE_BOB}
    upload(alice, "alice-run.gpx")
    upload(bob, "bob-run.gpx")
    alice_root = workspace_for(DELETE_ALICE).root
    bob_root = workspace_for(DELETE_BOB).root

    tenancy.delete_workspace(DELETE_ALICE)

    assert not alice_root.exists()
    assert bob_root.exists()
    survivors = request("GET", "/api/activities", headers=bob).json()["activities"]
    assert len(survivors) == 1
    assert survivors[0]["filename"] == "bob-run.gpx"


# ---------------------------------------------------------------------------
# Disabled in server mode (ADR-0010)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/coaching/chat/status"),
        ("POST", "/api/coaching/models/restore"),
        ("GET", "/api/wger/status"),
        ("POST", "/api/wger/pull"),
    ],
)
def test_secret_bearing_routes_are_404_in_server_mode(server_mode, method, path):
    headers = {IDENTITY_HEADER: "gating@example.com"}

    response = request(method, path, headers=headers)

    assert response.status_code == 404


@pytest.mark.parametrize(
    "path",
    ["/api/coaching/chat/status", "/api/wger/status"],
)
def test_secret_bearing_routes_stay_available_in_local_mode(local_mode, path):
    assert request("GET", path).status_code == 200


# ---------------------------------------------------------------------------
# Account (hosted mode only)
# ---------------------------------------------------------------------------
def test_account_reports_the_signed_in_address(server_mode):
    response = request("GET", "/api/account", headers={IDENTITY_HEADER: ACCOUNT})

    assert response.status_code == 200
    assert response.json() == {
        "email": ACCOUNT,
        "workspace": workspace_id(ACCOUNT)[:8],
    }


def test_account_export_is_a_downloadable_workspace_archive(server_mode):
    headers = {IDENTITY_HEADER: EXPORT}
    upload(headers, "export-run.gpx")

    response = request("GET", "/api/account/export", headers=headers)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["cache-control"] == "no-store"
    assert (
        f"coach-{workspace_id(EXPORT)[:8]}.zip"
        in response.headers["content-disposition"]
    )

    with zipfile.ZipFile(io.BytesIO(response.body)) as archive:
        names = archive.namelist()
    assert "coach.db" in names
    assert any(name.startswith("data/") and not name.endswith("/") for name in names)


def test_account_delete_with_a_wrong_confirmation_changes_nothing(server_mode):
    headers = {IDENTITY_HEADER: DELETE_WRONG}
    upload(headers, "keep-run.gpx")
    root = workspace_for(DELETE_WRONG).root

    response = request(
        "POST",
        "/api/account/delete",
        headers=json_headers(DELETE_WRONG),
        body=json.dumps({"confirm": "someone-else@example.com"}).encode("utf-8"),
    )

    assert response.status_code == 400
    assert root.exists()
    activities = request("GET", "/api/activities", headers=headers).json()
    assert len(activities["activities"]) == 1


def test_account_delete_removes_only_that_workspace(server_mode):
    doomed = {IDENTITY_HEADER: DELETE_ACCOUNT}
    kept = {IDENTITY_HEADER: DELETE_KEEP}
    upload(doomed, "doomed-run.gpx")
    upload(kept, "kept-run.gpx")
    doomed_root = workspace_for(DELETE_ACCOUNT).root
    kept_root = workspace_for(DELETE_KEEP).root

    response = request(
        "POST",
        "/api/account/delete",
        headers=json_headers(DELETE_ACCOUNT),
        body=json.dumps({"confirm": DELETE_ACCOUNT.upper()}).encode("utf-8"),
    )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert not doomed_root.exists()
    assert kept_root.exists()
    survivors = request("GET", "/api/activities", headers=kept).json()["activities"]
    assert len(survivors) == 1
    # The deleted identity's cache is purged, so it starts from an empty dataset.
    assert request("GET", "/api/activities", headers=doomed).json()["activities"] == []


def test_account_delete_refuses_a_cross_site_request(server_mode):
    headers = json_headers(CSRF, **{"Sec-Fetch-Site": "cross-site"})

    response = request(
        "POST",
        "/api/account/delete",
        headers=headers,
        body=json.dumps({"confirm": CSRF}).encode("utf-8"),
    )

    assert response.status_code == 403
    assert workspace_for(CSRF).root.exists()


def test_account_delete_requires_a_json_body(server_mode):
    response = request(
        "POST",
        "/api/account/delete",
        headers={
            IDENTITY_HEADER: DELETE_ACCOUNT,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        body=f"confirm={DELETE_ACCOUNT}".encode("utf-8"),
    )

    assert response.status_code == 415
    assert workspace_for(DELETE_ACCOUNT).root.exists()


@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/api/account"),
        ("GET", "/api/account/export"),
        ("POST", "/api/account/delete"),
    ],
)
def test_account_routes_are_404_in_local_mode(local_mode, method, path):
    response = request(
        method,
        path,
        headers={"Content-Type": "application/json"},
        body=b'{"confirm": "local@example.com"}',
    )

    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Health and the served page
# ---------------------------------------------------------------------------
def test_healthz_needs_no_identity_and_touches_no_workspace(server_mode):
    response = request("GET", "/healthz")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert not server_mode.exists()


def test_healthz_answers_in_local_mode(local_mode):
    response = request("GET", "/healthz")

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_the_index_states_the_server_mode(server_mode):
    html = request("GET", "/", headers={IDENTITY_HEADER: INDEX}).text

    assert 'data-mode="server"' in html


def test_the_index_states_the_local_mode(local_mode):
    html = request("GET", "/").text

    assert 'data-mode="local"' in html
    # The running file picker accepts exactly the formats the backend imports.
    match = re.search(r'id="file-running"[^>]*\baccept="([^"]+)"', html)
    assert match is not None
    assert set(match.group(1).split(",")) == set(
        config.UPLOAD_ALLOWED_EXTENSIONS["running"]
    )


# ---------------------------------------------------------------------------
# Privacy notice and optional profile fields (issue #19)
# ---------------------------------------------------------------------------
def test_the_privacy_notice_is_served_as_a_french_html_page(server_mode):
    response = request(
        "GET", "/privacy", headers={IDENTITY_HEADER: "privacy@example.com"}
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers.get("cache-control") == "no-cache"
    page = response.text
    visible = html.unescape(page)
    assert '<html lang="fr">' in page
    assert "<script" not in page.lower()
    for heading in (
        "Qui est responsable",
        "Ce qui est enregistré",
        "Où c'est stocké",
        "Combien de temps",
        "Tes droits",
        "Supprimer",
    ):
        assert heading in visible
    assert '<a href="https://mathiscertenais.com/fr/contact/">' in page
    assert "<strong>données de santé</strong>" in page
    assert "<li>" in page


def test_the_privacy_notice_is_harmless_in_local_mode(local_mode):
    response = request("GET", "/privacy")

    assert response.status_code == 200
    assert '<html lang="fr">' in response.text


def test_the_profile_accepts_missing_or_null_height_and_birth_date(server_mode):
    identity = "optional-profile@example.com"
    headers = json_headers(identity)

    saved = request(
        "PUT",
        "/api/profile",
        headers=headers,
        body=json.dumps({"name": "Alice"}).encode("utf-8"),
    )
    assert saved.status_code == 200
    assert saved.json()["height_cm"] == ""
    assert saved.json()["birth_date"] == ""

    with_nulls = request(
        "PUT",
        "/api/profile",
        headers=headers,
        body=json.dumps(
            {"name": "Alice", "height_cm": None, "birth_date": None}
        ).encode("utf-8"),
    )
    assert with_nulls.status_code == 200

    for path in (
        "/api/coaching/load",
        "/api/coaching/fitness",
        "/api/coaching/acwr",
        "/api/coaching/intensity",
        "/api/coaching/vo2max",
        "/api/coaching/insights",
        "/api/export/markdown",
        "/report",
    ):
        response = request("GET", path, headers=headers)
        assert response.status_code == 200, (path, response.text)
