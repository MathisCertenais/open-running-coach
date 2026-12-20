"""Tests for the tenancy seam: identity hashing, workspace layout and stores.

The domain modules never learn about identities (ADR-0010); these tests pin the
piece that maps a verified address to a directory and a database.
"""

from __future__ import annotations

import hashlib
import stat

import pytest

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
