"""Hosted LLM coach (ADR-0015): allow-list, admin model, deterministic guard.

The hosted coach is one admin-configured local model, opened per identity by
``COACH_LLM_EMAILS``. A deterministic guard refuses to call the model over an
active pain episode or a sharp load increase, and the model registry and wger
stay disabled for everyone.
"""

from __future__ import annotations

import json

import pytest

from app import coach_llm, coaching, config, main
from app.config import IDENTITY_HEADER
from tests.asgi_client import request

OWNER = "owner-coach@example.com"
OTHER = "other-coach@example.com"


@pytest.fixture()
def allow_owner(monkeypatch):
    monkeypatch.setattr(config, "SERVER_LLM_ALLOWED_EMAILS", frozenset({OWNER.lower()}))


def headers(identity: str) -> dict[str, str]:
    return {IDENTITY_HEADER: identity, "Content-Type": "application/json"}


# ---------------------------------------------------------------------------
# Allow-list gating
# ---------------------------------------------------------------------------
def test_the_allowlisted_identity_reaches_the_coach_routes(server_mode, allow_owner):
    response = request("GET", "/api/coaching/chat/status", headers=headers(OWNER))

    assert response.status_code == 200
    assert "models" in response.json()


def test_other_identities_keep_the_404(server_mode, allow_owner):
    for method, path in (
        ("GET", "/api/coaching/chat/status"),
        ("POST", "/api/coaching/chat"),
        ("POST", "/api/coaching/review"),
    ):
        response = request(method, path, headers=headers(OTHER))
        assert response.status_code == 404, (method, path)


def test_an_empty_allowlist_closes_the_coach(server_mode, monkeypatch):
    monkeypatch.setattr(config, "SERVER_LLM_ALLOWED_EMAILS", frozenset())

    response = request("GET", "/api/coaching/chat/status", headers=headers(OWNER))

    assert response.status_code == 404


def test_the_registry_and_wger_stay_closed_for_an_allowed_identity(
    server_mode, allow_owner
):
    for method, path in (
        ("GET", "/api/coaching/models/restore"),
        ("POST", "/api/coaching/models/restore"),
        ("GET", "/api/wger/status"),
    ):
        response = request(method, path, headers=headers(OWNER))
        assert response.status_code == 404, (method, path)


def test_the_index_marks_only_the_allowed_identity(server_mode, allow_owner):
    allowed = request("GET", "/", headers=headers(OWNER)).text
    other = request("GET", "/", headers=headers(OTHER)).text

    assert 'data-mode="server" data-coach="on"' in allowed
    assert 'data-coach="on"' not in other


def test_the_local_index_carries_no_coach_marker(local_mode):
    html = request("GET", "/").text

    assert 'data-coach="on"' not in html


# ---------------------------------------------------------------------------
# Deterministic guard
# ---------------------------------------------------------------------------
def test_coach_block_reasons_reports_active_pain_and_sharp_increase():
    assert coaching.coach_block_reasons({}) == []
    assert (
        coaching.coach_block_reasons(
            {
                "injuries": {"episodes": [{"active": False}]},
                "load_change": {"band": "steady"},
            }
        )
        == []
    )
    assert coaching.coach_block_reasons(
        {"injuries": {"episodes": [{"active": True}]}}
    ) == ["active_pain"]
    assert coaching.coach_block_reasons(
        {"load_change": {"band": "sharp_increase"}}
    ) == ["sharp_increase"]
    assert coaching.coach_block_reasons(
        {
            "injuries": {"episodes": [{"active": True}]},
            "load_change": {"band": "sharp_increase"},
        }
    ) == ["active_pain", "sharp_increase"]


@pytest.mark.parametrize(
    "path, body",
    [
        ("/api/coaching/chat", {"message": "What should I do this week?"}),
        ("/api/coaching/review", {}),
    ],
)
def test_the_guard_refuses_to_call_the_model(
    server_mode, allow_owner, monkeypatch, path, body
):
    snapshot = {
        "injuries": {"episodes": [{"active": True}]},
        "load_change": {"band": "sharp_increase"},
    }
    monkeypatch.setattr(main, "_coach_snapshot", lambda: snapshot)
    called = []
    monkeypatch.setattr(
        coach_llm, "chat", lambda *a, **k: called.append("chat") or "text"
    )
    monkeypatch.setattr(
        coach_llm, "review", lambda *a, **k: called.append("review") or "text"
    )

    response = request(
        "POST",
        path,
        headers=headers(OWNER),
        body=json.dumps(body).encode("utf-8"),
    )

    assert response.status_code == 200
    assert response.json() == {"blocked": ["active_pain", "sharp_increase"]}
    assert called == []


def test_the_guard_also_applies_in_local_mode(local_mode, monkeypatch):
    snapshot = {"load_change": {"band": "sharp_increase"}}
    monkeypatch.setattr(main, "_coach_snapshot", lambda: snapshot)
    called = []
    monkeypatch.setattr(coach_llm, "chat", lambda *a, **k: called.append("chat"))

    response = request(
        "POST",
        "/api/coaching/chat",
        headers={"Content-Type": "application/json"},
        body=json.dumps({"message": "hi"}).encode("utf-8"),
    )

    assert response.json() == {"blocked": ["sharp_increase"]}
    assert called == []


# ---------------------------------------------------------------------------
# Admin model resolution
# ---------------------------------------------------------------------------
@pytest.fixture()
def mini_registry(tmp_path):
    models = tmp_path / "models.json"
    models.write_text(
        json.dumps(
            {
                "default": "albert-qwen",
                "models": [
                    {
                        "id": "albert-qwen",
                        "name": "Albert",
                        "model": "qwen",
                        "apiBase": "https://albert.example/v1",
                        "apiKeyEnv": "ALBERT_TEST_KEY",
                    },
                    {
                        "id": "ollama-local",
                        "name": "Local",
                        "model": "qwen2.5:7b-instruct",
                        "apiBase": "http://127.0.0.1:11434/v1",
                        "apiKeyEnv": "",
                        "tools": 3,
                    },
                    {
                        "id": "gemma-4-31b",
                        "name": "Gemma 4 31B (ragarenn)",
                        "model": "ilaas/gemma-4-31b",
                        "apiBase": "https://ragarenn.example/api",
                        "apiKeyEnv": "GEMMA_TEST_KEY",
                    },
                    {
                        "id": "ollama-mini",
                        "name": "Mini",
                        "model": "gemma3:4b",
                        "apiBase": "http://ollama:11434/v1",
                        "apiKeyEnv": "",
                        "tools": 3,
                        "timeout_s": 300,
                        "serverOnly": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    local = tmp_path / "models.local.json"
    local.write_text(
        json.dumps(
            {
                "models": [
                    {
                        "id": "my-local",
                        "name": "Mine",
                        "model": "m",
                        "apiBase": "https://api.example.com/v1",
                        "apiKeyEnv": "X_KEY",
                    }
                ],
                "hidden": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(coach_llm, "MODELS_FILE", models)
        patch.setattr(coach_llm, "LOCAL_MODELS_FILE", local)
        patch.delenv("ALBERT_TEST_KEY", raising=False)
        patch.delenv("GEMMA_TEST_KEY", raising=False)
        coach_llm.reload_models()
        yield tmp_path
    coach_llm.reload_models()


def test_local_mode_hides_the_server_only_model_but_keeps_it_resolvable(
    mini_registry,
):
    ids = [m["id"] for m in coach_llm.list_models()]

    assert "ollama-mini" not in ids
    assert "ollama-local" in ids
    assert coach_llm.default_model_id() == "ollama-local"
    # The benchmark harness resolves it by id for production parameters.
    mini = coach_llm.find_model("ollama-mini")
    assert mini["tools"] == 3
    assert mini["timeout_s"] == 300.0
    assert coach_llm.find_model("ollama-local")["timeout_s"] is None


def test_server_mode_offers_only_the_admin_model(mini_registry, monkeypatch):
    monkeypatch.setattr(config, "COACH_MODE", "server")
    monkeypatch.setenv("GEMMA_TEST_KEY", "sk-test")
    coach_llm.reload_models()

    assert [m["id"] for m in coach_llm.list_models()] == ["gemma-4-31b"]
    assert coach_llm.default_model_id() == "gemma-4-31b"
    assert coach_llm.llm_configured() is True
    assert coach_llm.find_model("my-local") is None

    monkeypatch.setattr(config, "COACH_MODE", "local")
    coach_llm.reload_models()


def test_the_admin_model_needs_its_key_in_server_mode(mini_registry, monkeypatch):
    monkeypatch.setattr(config, "COACH_MODE", "server")
    coach_llm.reload_models()

    assert [m["id"] for m in coach_llm.list_models()] == ["gemma-4-31b"]
    assert coach_llm.llm_configured() is False

    monkeypatch.setattr(config, "COACH_MODE", "local")
    coach_llm.reload_models()


def test_a_compose_service_name_counts_as_a_local_model():
    assert coach_llm._is_local("http://ollama:11434/v1") is True
    assert coach_llm._is_local("http://127.0.0.1:11434/v1") is True
    assert coach_llm._is_local("https://api.example.com/v1") is False
