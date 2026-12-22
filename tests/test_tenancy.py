"""Tests for the tenancy seam: identity hashing, workspace layout and stores.

The domain modules never learn about identities (ADR-0010); these tests pin the
piece that maps a verified address to a directory and a database.
"""

from __future__ import annotations

import hashlib
import stat

import pytest

from app.config import IDENTITY_HEADER
from app.tenancy import (
    current_identity,
    current_workspace,
    delete_workspace,
    get_store,
    reset_current_identity,
    reset_current_workspace,
    set_current_identity,
    set_current_workspace,
    workspace_for,
    workspace_id,
)
from tests.asgi_client import request
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.track import build_run

# Stores are cached per workspace id for the life of the process, so every test
# below uses its own address.


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------
def test_workspace_id_is_the_hash_of_the_normalised_address():
    assert (
        workspace_id("Runner@Example.com")
        == hashlib.sha256(b"runner@example.com").hexdigest()
    )


def test_workspace_id_ignores_case_and_surrounding_whitespace():
    assert workspace_id("  Runner@Example.COM ") == workspace_id("runner@example.com")


def test_workspace_id_is_stable_across_calls():
    assert workspace_id("same@example.com") == workspace_id("same@example.com")


def test_workspace_id_is_full_hex_and_does_not_contain_the_address():
    identifier = workspace_id("private.person@example.com")

    assert len(identifier) == 64
    assert all(char in "0123456789abcdef" for char in identifier)
    assert "private" not in identifier
    assert "@" not in identifier


def test_different_addresses_get_different_workspaces():
    assert workspace_id("a@example.com") != workspace_id("b@example.com")


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
def test_workspace_for_creates_the_local_mode_layout(server_mode):
    workspace = workspace_for("Layout@Example.com")

    assert workspace.id == workspace_id("layout@example.com")
    assert workspace.root == server_mode / workspace.id
    assert workspace.db_path == workspace.root / "coach.db"
    assert workspace.running_dir == workspace.root / "data" / "running"
    assert workspace.workout_dir == workspace.root / "data" / "workout"
    assert workspace.nutrition_dir == workspace.root / "data" / "nutrition"
    assert workspace.models_file == workspace.root / "models.json"
    assert workspace.env_file == workspace.root / ".env"

    for directory in (
        workspace.running_dir,
        workspace.workout_dir,
        workspace.nutrition_dir,
    ):
        assert directory.is_dir()
        assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert stat.S_IMODE(workspace.root.stat().st_mode) == 0o700


def test_workspace_for_is_idempotent(server_mode):
    first = workspace_for("Layout@Example.com")
    second = workspace_for(" layout@example.com ")

    assert first == second


def test_two_identities_get_two_workspaces(server_mode):
    alice = workspace_for("Layout@Example.com")
    bob = workspace_for("cache-a@example.com")

    assert alice.root != bob.root
    assert alice.db_path != bob.db_path


def test_delete_workspace_is_idempotent(server_mode):
    workspace = workspace_for("Layout@Example.com")

    delete_workspace("layout@example.com")
    assert not workspace.root.exists()

    delete_workspace("layout@example.com")
    assert not workspace.root.exists()


# ---------------------------------------------------------------------------
# Current workspace
# ---------------------------------------------------------------------------
def test_local_mode_uses_the_legacy_paths(local_mode):
    workspace = current_workspace()

    assert workspace.id == "local"
    assert workspace.root == local_mode
    assert workspace.db_path == local_mode / "coach.db"
    assert workspace.running_dir == local_mode / "data" / "running"
    assert workspace.workout_dir == local_mode / "data" / "workout"
    assert workspace.nutrition_dir == local_mode / "data" / "nutrition"


def test_server_mode_without_a_workspace_fails_closed(server_mode):
    with pytest.raises(RuntimeError):
        current_workspace()


def test_the_bound_workspace_wins(server_mode):
    alice = workspace_for("Layout@Example.com")
    token = set_current_workspace(alice)
    try:
        assert current_workspace() == alice
    finally:
        reset_current_workspace(token)

    with pytest.raises(RuntimeError):
        current_workspace()


def test_the_identity_is_bound_and_reset(server_mode):
    assert current_identity() is None

    token = set_current_identity("person@example.com")
    try:
        assert current_identity() == "person@example.com"
    finally:
        reset_current_identity(token)

    assert current_identity() is None


# ---------------------------------------------------------------------------
# Stores
# ---------------------------------------------------------------------------
def test_a_store_is_cached_per_workspace(server_mode):
    alice = workspace_for("Layout@Example.com")
    bob = workspace_for("cache-b@example.com")

    alice_token = set_current_workspace(alice)
    try:
        alice_store = get_store()
        assert get_store() is alice_store
        assert alice_store.db_path == alice.db_path
    finally:
        reset_current_workspace(alice_token)

    bob_token = set_current_workspace(bob)
    try:
        bob_store = get_store()
        assert bob_store is not alice_store
        assert bob_store.db_path == bob.db_path
    finally:
        reset_current_workspace(bob_token)


def test_deleting_a_workspace_drops_its_cached_store(server_mode):
    alice = workspace_for("cache-a@example.com")
    token = set_current_workspace(alice)
    try:
        store = get_store()
        assert store.db_path == alice.db_path
    finally:
        reset_current_workspace(token)

    delete_workspace("cache-a@example.com")

    assert not alice.root.exists()
    # A fresh request reopens a store in a fresh directory.
    token = set_current_workspace(workspace_for("cache-a@example.com"))
    try:
        assert get_store() is not store
    finally:
        reset_current_workspace(token)


# ---------------------------------------------------------------------------
# Per-workspace activity cache (issue #20)
# ---------------------------------------------------------------------------


def _upload_gpx(identity: str, filename: str, body: bytes) -> None:
    response = request(
        "POST",
        "/api/upload/running",
        headers={IDENTITY_HEADER: identity},
        query={"filename": filename},
        body=body,
    )
    assert response.status_code == 200, response.text


def _distance(identity: str) -> float:
    response = request("GET", "/api/activities", headers={IDENTITY_HEADER: identity})
    assert response.status_code == 200, response.text
    return response.json()["activities"][0]["stats"]["distance_m"]


def test_two_users_never_share_cached_activity_values(server_mode):
    # Same start time gives both files the same parsed activity id, so a cache
    # keyed by id but shared across workspaces would leak one user's numbers.
    short = gpx_text(build_run(laps=((300.0, 1000.0 / 300),))).encode("utf-8")
    long = gpx_text(build_run()).encode("utf-8")
    _upload_gpx("cache-isolation-a@example.com", "same-id.gpx", short)
    _upload_gpx("cache-isolation-b@example.com", "same-id.gpx", long)

    alice = _distance("cache-isolation-a@example.com")
    bob = _distance("cache-isolation-b@example.com")

    assert alice != bob
    assert _distance("cache-isolation-a@example.com") == alice


def test_deleting_an_account_clears_its_activity_cache(server_mode):
    identity = "cache-deleted@example.com"
    _upload_gpx(identity, "run.gpx", gpx_text(build_run()).encode("utf-8"))
    before = _distance(identity)

    deleted = request(
        "POST",
        "/api/account/delete",
        headers={IDENTITY_HEADER: identity, "Content-Type": "application/json"},
        body=('{"confirm": "' + identity + '"}').encode("utf-8"),
    )
    assert deleted.status_code == 200

    # The same activity id returns in the recreated workspace with a shorter
    # run: a surviving cache entry would still report the old distance.
    different = gpx_text(build_run(laps=((300.0, 1000.0 / 300),))).encode("utf-8")
    _upload_gpx(identity, "run.gpx", different)
    after = _distance(identity)

    assert after != before


# ---------------------------------------------------------------------------
# Deleting or excluding a run across workspaces (issue #36)
# ---------------------------------------------------------------------------
def _activity_id(identity: str) -> str:
    response = request("GET", "/api/activities", headers={IDENTITY_HEADER: identity})
    assert response.status_code == 200, response.text
    return response.json()["activities"][0]["id"]


def test_user_b_cannot_delete_or_exclude_user_a_run(server_mode):
    alice = "run-owner-a@example.com"
    bob = "run-owner-b@example.com"
    body = gpx_text(build_run()).encode("utf-8")
    _upload_gpx(alice, "alice-run.gpx", body)
    run_id = _activity_id(alice)
    source = workspace_for(alice).running_dir / "alice-run.gpx"

    deleted = request(
        "DELETE", f"/api/activities/{run_id}", headers={IDENTITY_HEADER: bob}
    )
    assert deleted.status_code == 404

    excluded = request(
        "PUT",
        f"/api/activities/{run_id}/excluded",
        headers={IDENTITY_HEADER: bob, "Content-Type": "application/json"},
        body=b'{"excluded": true}',
    )
    assert excluded.status_code == 404
    assert source.is_file()
    assert _distance(alice) > 0
    assert (
        request("GET", "/api/activities", headers={IDENTITY_HEADER: bob}).json()[
            "activities"
        ]
        == []
    )
