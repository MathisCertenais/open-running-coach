"""Tests for the running ZIP import path (ADR-0010).

A ZIP is unpacked before the normal importer sees anything: only activity
entries are kept, hostile paths are refused, and a rejected archive leaves the
workspace exactly as it was.
"""

from __future__ import annotations

import io
import zipfile

import pytest

from app import config, uploads
from app.config import IDENTITY_HEADER
from tests.asgi_client import request
from tests.fixtures.make_gpx import gpx_text
from tests.fixtures.make_tcx import tcx_text
from tests.fixtures.track import build_run


def gpx_bytes() -> bytes:
    return gpx_text(build_run()).encode("utf-8")


def tcx_bytes() -> bytes:
    return tcx_text(build_run()).encode("utf-8")


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, payload in entries.items():
            archive.writestr(name, payload)
    return buffer.getvalue()


def store(tmp_path, body: bytes, name: str = "bundle.zip") -> dict:
    return uploads.store_upload("running", name, body, target_dir=tmp_path)


# ---------------------------------------------------------------------------
# The happy path
# ---------------------------------------------------------------------------
def test_a_running_zip_accepts_the_zip_extension():
    assert uploads.check_extension("running", "season.zip") == ".zip"


def test_a_zip_imports_its_gpx_members(tmp_path):
    stored = store(tmp_path, zip_bytes({"activities/morning.gpx": gpx_bytes()}))

    assert stored["filenames"] == ["morning.gpx"]
    assert (tmp_path / "morning.gpx").is_file()
    assert uploads.validate_file("running", tmp_path / "morning.gpx")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["morning.gpx"]


def test_a_zip_imports_several_formats_and_ignores_metadata(tmp_path):
    archive = zip_bytes(
        {
            "run.gpx": gpx_bytes(),
            "ride.tcx": tcx_bytes(),
            "readme.txt": b"not an activity",
            "__MACOSX/._run.gpx": b"metadata",
        }
    )

    stored = store(tmp_path, archive)

    assert stored["filenames"] == ["run.gpx", "ride.tcx"]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["ride.tcx", "run.gpx"]


def test_the_upload_endpoint_imports_a_zip(server_mode):
    headers = {IDENTITY_HEADER: "zip-endpoint@example.com"}
    archive = zip_bytes({"season-run.gpx": gpx_bytes()})

    response = request(
        "POST",
        "/api/upload/running",
        headers=headers,
        query={"filename": "season.zip"},
        body=archive,
    )

    assert response.status_code == 200, response.text
    assert response.json()["summary"] != "files stored, no activity parsed"
    activities = request("GET", "/api/activities", headers=headers).json()["activities"]
    assert len(activities) == 1
    assert activities[0]["filename"] == "season-run.gpx"


# ---------------------------------------------------------------------------
# Hostile archives
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "member",
    ["../evil.gpx", "../../evil.gpx", "/absolute/evil.gpx", "dir/../../evil.gpx"],
)
def test_paths_outside_the_target_are_rejected(tmp_path, member):
    target = tmp_path / "data"

    with pytest.raises(uploads.UploadError) as exc:
        store(target, zip_bytes({member: gpx_bytes()}))

    assert exc.value.status == 400
    assert not target.exists()
    assert not any(tmp_path.rglob("*.gpx"))


def test_a_malformed_archive_is_rejected(tmp_path):
    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, b"this is not a zip file")

    assert exc.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_an_archive_without_activities_is_rejected(tmp_path):
    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, zip_bytes({"notes.txt": b"hello"}))

    assert exc.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_two_members_with_the_same_name_are_rejected(tmp_path):
    archive = zip_bytes({"a/run.gpx": gpx_bytes(), "b/run.gpx": gpx_bytes()})

    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, archive)

    assert exc.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_one_unreadable_member_rejects_the_whole_archive(tmp_path):
    archive = zip_bytes({"good.gpx": gpx_bytes(), "bad.gpx": b"not xml"})

    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, archive)

    assert exc.value.status == 422
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------------
# Caps
# ---------------------------------------------------------------------------
def test_the_entry_count_is_capped(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "UPLOAD_ZIP_MAX_ENTRIES", 2)
    archive = zip_bytes(
        {"a.gpx": gpx_bytes(), "b.gpx": gpx_bytes(), "c.gpx": gpx_bytes()}
    )

    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, archive)

    assert exc.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_the_expanded_size_is_capped(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "UPLOAD_ZIP_MAX_BYTES", 100)

    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, zip_bytes({"run.gpx": gpx_bytes()}))

    assert exc.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_the_default_caps_are_derived_from_the_upload_limit():
    assert config.UPLOAD_ZIP_MAX_ENTRIES > 0
    assert config.UPLOAD_ZIP_MAX_BYTES >= config.UPLOAD_MAX_BYTES
