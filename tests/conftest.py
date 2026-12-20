"""Shared fixtures for the workspace and deployment-mode tests (ADR-0010)."""

from __future__ import annotations

import pytest

from app import config


@pytest.fixture
def server_mode(tmp_path, monkeypatch):
    """Run the app in hosted mode, with workspaces under a temporary root.

    Each test must use its own identity addresses: stores are cached per
    workspace id for the life of the process.
    """
    users_root = tmp_path / "users"
    monkeypatch.setattr(config, "COACH_MODE", "server")
    monkeypatch.setattr(config, "DATA_USERS_DIR", users_root)
    yield users_root


@pytest.fixture
def local_mode(tmp_path, monkeypatch):
    """Run the app in local mode with APP_HOME redirected out of the repo."""
    monkeypatch.setattr(config, "COACH_MODE", "local")
    monkeypatch.setattr(config, "APP_HOME", tmp_path)
    yield tmp_path
