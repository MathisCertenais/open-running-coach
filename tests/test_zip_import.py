"""Tests for the running ZIP import path (ADR-0010).

A ZIP is unpacked before the normal importer sees anything: only activity
entries are kept, hostile paths are refused, and a rejected archive leaves the
workspace exactly as it was.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime, timezone

import pytest

from app import config, uploads
from app.config import IDENTITY_HEADER
from tests.asgi_client import request
from tests.fixtures.make_fit import fit_bytes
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


def test_an_unreadable_member_is_skipped_and_counted(tmp_path):
    archive = zip_bytes({"good.gpx": gpx_bytes(), "bad.gpx": b"not xml"})

    stored = store(tmp_path, archive)

    assert stored["filenames"] == ["good.gpx"]
    assert stored["skipped_unreadable"] == 1
    assert stored["skipped_unreadable_names"] == ["bad.gpx"]
    assert sorted(path.name for path in tmp_path.iterdir()) == ["good.gpx"]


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


# ---------------------------------------------------------------------------
# Strava archives: gzip members, per-member skips and reports (issue #16)
# ---------------------------------------------------------------------------
import gzip  # noqa: E402
import re  # noqa: E402


def gz(data: bytes) -> bytes:
    return gzip.compress(data)


def no_gps_gpx() -> bytes:
    return re.sub(
        r'<trkpt lat="[^"]+" lon="[^"]+">', "<trkpt>", gpx_text(build_run())
    ).encode("utf-8")


def test_row1_gpx_and_gz_members_are_both_imported(tmp_path):
    archive = zip_bytes(
        {
            "activities/1.gpx": gpx_bytes(),
            "activities/2.gpx.gz": gz(gpx_bytes()),
            "activities/notes.csv": b"date,value\n",
            "activities/photo.jpg": b"\xff\xd8\xff",
        }
    )

    stored = store(tmp_path, archive)

    assert stored["imported"] == 2
    assert stored["filenames"] == ["1.gpx", "2.gpx"]
    assert (tmp_path / "2.gpx").read_bytes() == gpx_bytes()
    assert sorted(path.name for path in tmp_path.iterdir()) == ["1.gpx", "2.gpx"]


def test_row2_six_hundred_photos_do_not_count_against_the_activity_limit(tmp_path):
    entries = {
        "activities/1.gpx": gpx_bytes(),
        "activities/2.gpx.gz": gz(gpx_bytes()),
    }
    entries.update({f"photos/p{n}.jpg": b"x" for n in range(600)})

    stored = store(tmp_path, zip_bytes(entries))

    assert stored["imported"] == 2
    assert sorted(path.name for path in tmp_path.iterdir()) == ["1.gpx", "2.gpx"]


def test_the_total_entry_cap_is_checked_before_reading(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "UPLOAD_ZIP_MAX_TOTAL_ENTRIES", 2)
    archive = zip_bytes({"run.gpx": gpx_bytes(), "a.jpg": b"x", "b.jpg": b"y"})

    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, archive)

    assert exc.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_row3_a_run_without_gps_is_skipped_and_the_good_run_imported(tmp_path):
    archive = zip_bytes({"good.gpx": gpx_bytes(), "treadmill.gpx": no_gps_gpx()})

    stored = store(tmp_path, archive)

    assert stored["imported"] == 1
    assert stored["filenames"] == ["good.gpx"]
    assert stored["skipped_no_gps"] == 1
    assert sorted(path.name for path in tmp_path.iterdir()) == ["good.gpx"]


def test_row4_fit_members_are_imported_and_gz_members_stored_unzipped(tmp_path):
    second = build_run(start=datetime(2026, 4, 13, 7, 30, tzinfo=timezone.utc))
    archive = zip_bytes(
        {"1.fit": fit_bytes(build_run()), "2.fit.gz": gz(fit_bytes(second))}
    )

    stored = store(tmp_path, archive)

    assert stored["imported"] == 2
    assert stored["filenames"] == ["1.fit", "2.fit"]
    assert "skipped_fit" not in stored
    assert sorted(path.name for path in tmp_path.iterdir()) == ["1.fit", "2.fit"]
    assert uploads.validate_file("running", tmp_path / "1.fit")


def test_a_corrupt_fit_member_is_skipped_and_counted(tmp_path):
    archive = zip_bytes(
        {"good.fit": fit_bytes(build_run()), "bad.fit.gz": gz(b"not a fit file")}
    )

    stored = store(tmp_path, archive)

    assert stored["filenames"] == ["good.fit"]
    assert stored["skipped_unreadable"] == 1
    assert stored["skipped_unreadable_names"] == ["bad.fit"]


def test_a_fit_without_gps_is_skipped_like_a_treadmill_run(tmp_path):
    archive = zip_bytes(
        {
            "good.fit": fit_bytes(build_run()),
            "treadmill.fit": fit_bytes(build_run(), with_gps=False),
        }
    )

    stored = store(tmp_path, archive)

    assert stored["imported"] == 1
    assert stored["filenames"] == ["good.fit"]
    assert stored["skipped_no_gps"] == 1
    assert sorted(path.name for path in tmp_path.iterdir()) == ["good.fit"]


def test_a_tcx_gz_member_is_imported_unzipped(tmp_path):
    archive = zip_bytes({"activities/ride.tcx.gz": gz(tcx_bytes())})

    stored = store(tmp_path, archive)

    assert stored["imported"] == 1
    assert stored["filenames"] == ["ride.tcx"]
    assert (tmp_path / "ride.tcx").read_bytes() == tcx_bytes()


def test_a_single_gpx_gz_file_is_accepted_and_stored_unzipped(tmp_path):
    stored = uploads.store_upload(
        "running", "run.gpx.gz", gz(gpx_bytes()), target_dir=tmp_path
    )

    assert stored["filename"] == "run.gpx"
    assert stored["imported"] == 1
    assert (tmp_path / "run.gpx").read_bytes() == gpx_bytes()


def test_importing_the_same_archive_twice_reports_duplicates(tmp_path):
    archive = zip_bytes({"1.gpx": gpx_bytes()})
    first = store(tmp_path, archive)
    second = store(tmp_path, archive)

    assert first["imported"] == 1
    assert second["imported"] == 0
    assert second["duplicates"] == 1
    assert sorted(path.name for path in tmp_path.iterdir()) == ["1.gpx"]


def test_a_run_already_imported_under_another_name_is_a_duplicate(tmp_path):
    uploads.store_upload("running", "first.gpx", gpx_bytes(), target_dir=tmp_path)

    stored = store(tmp_path, zip_bytes({"renamed.gpx": gpx_bytes()}))

    assert stored["imported"] == 0
    assert stored["duplicates"] == 1
    assert sorted(path.name for path in tmp_path.iterdir()) == ["first.gpx"]


def test_a_gzip_bomb_inside_the_archive_is_stopped_and_nothing_stored(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(uploads, "UPLOAD_ZIP_MAX_BYTES", 10_000)
    archive = zip_bytes(
        {
            "good.gpx": gpx_bytes(),
            "bomb.gpx.gz": gz(b"x" * 100_000),
        }
    )

    with pytest.raises(uploads.UploadError) as exc:
        store(tmp_path, archive)

    assert exc.value.status == 400
    assert list(tmp_path.iterdir()) == []


def test_summary_is_one_short_bilingual_sentence():
    stored = {
        "imported": 42,
        "duplicates": 3,
        "skipped_no_gps": 1,
        "skipped_unreadable": 0,
    }

    english = uploads.running_upload_summary(stored, "en")
    french = uploads.running_upload_summary(stored, "fr")

    assert "42 runs imported" in english
    assert "3 already present" in english
    assert "1 without GPS" in english
    assert "42 courses importées" in french
    assert "3 déjà présentes" in french
    assert "1 sans GPS" in french
    assert len(english) < 200
    assert len(french) < 200


def test_the_success_summary_stays_under_200_characters_for_44_runs():
    stored = {"imported": 44}

    assert len(uploads.running_upload_summary(stored, "en")) < 200
    assert "44 runs imported" in uploads.running_upload_summary(stored, "en")
    assert "44 courses importées" in uploads.running_upload_summary(stored, "fr")


def test_upload_endpoint_reports_counts_and_a_second_import_is_duplicate(
    local_mode, tmp_path
):
    second_run = gpx_text(
        build_run(start=datetime(2026, 4, 13, 7, 30, tzinfo=timezone.utc))
    ).encode("utf-8")
    fit_run = build_run(start=datetime(2026, 4, 14, 7, 30, tzinfo=timezone.utc))
    archive = zip_bytes(
        {
            "1.gpx": gpx_bytes(),
            "2.gpx.gz": gz(second_run),
            "3.fit.gz": gz(fit_bytes(fit_run)),
        }
    )
    first = request(
        "POST",
        "/api/upload/running",
        query={"filename": "season.zip", "lang": "fr"},
        body=archive,
    )
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["imported"] == 3
    assert "skipped_fit" not in body
    assert "3 courses importées" in body["summary"]
    assert "FIT" not in body["summary"]
    assert len(body["summary"]) < 200
    activities = request("GET", "/api/activities").json()["activities"]
    assert len(activities) == 3

    second = request(
        "POST",
        "/api/upload/running",
        query={"filename": "season.zip", "lang": "en"},
        body=archive,
    )
    assert second.status_code == 200, second.text
    assert second.json()["imported"] == 0
    assert second.json()["duplicates"] == 3
    assert len(request("GET", "/api/activities").json()["activities"]) == 3


def test_too_large_upload_message_tells_the_runner_what_to_do(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "UPLOAD_MAX_BYTES", 16)

    with pytest.raises(uploads.UploadError) as english:
        uploads.store_upload("running", "season.zip", b"x" * 32, target_dir=tmp_path)
    with pytest.raises(uploads.UploadError) as french:
        uploads.store_upload(
            "running", "season.zip", b"x" * 32, target_dir=tmp_path, lang="fr"
        )

    assert english.value.status == 413
    assert "Unzip it and import only the activities folder" in english.value.message
    assert "Décompresse-la et importe seulement le dossier activities" in (
        french.value.message
    )


def test_too_large_endpoint_message_is_localized(monkeypatch, local_mode):
    monkeypatch.setattr(uploads, "UPLOAD_MAX_BYTES", 16)

    response = request(
        "POST",
        "/api/upload/running",
        query={"filename": "season.zip", "lang": "fr"},
        body=b"x" * 32,
    )

    assert response.status_code == 413
    assert "Décompresse-la" in response.json()["detail"]
