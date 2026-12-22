"""Tests for the FIT parser (issue #35), driven by synthetic files only.

The FIT writer in tests/fixtures/make_fit.py renders the same canonical run as
the GPX, TCX and KMZ fixtures, so the acceptance checks compare the FIT and GPX
outputs of one run without any real watch file in the repository.
"""

from __future__ import annotations

import gzip

import pytest

from app import uploads
from app.activity import compute_stats, is_running
from app.parsers import fit as fit_parser
from app.parsers import parse_file
from tests.fixtures.make_fit import fit_bytes, wrap_messages, write_fit
from tests.fixtures.make_gpx import write_gpx
from tests.fixtures.track import LAPS, START, STEP_S, build_run

EXPECTED_POINTS = int(sum(duration for duration, _ in LAPS) / STEP_S)


@pytest.fixture()
def activity(tmp_path):
    return parse_file(write_fit(tmp_path / "synthetic.fit", build_run()))


def test_parses_the_synthetic_run(activity):
    assert activity is not None
    assert len(activity.points) == EXPECTED_POINTS
    assert activity.filename == "synthetic.fit"
    assert activity.name == "synthetic"
    assert activity.id == "fit:2026-04-12T07:30:00"
    assert activity.start_time == START
    first = activity.points[0]
    assert first.lat == pytest.approx(48.8566, abs=1e-6)
    assert first.lon == pytest.approx(2.3522, abs=1e-6)
    assert first.ele == pytest.approx(30.0, abs=0.3)
    assert first.speed == pytest.approx(2.5, abs=1e-3)
    assert first.hr == pytest.approx(140.0)
    assert first.cadence == pytest.approx(80.0)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"header_size": 14},
        {"endian": ">"},
        {"compressed": True},
        {"with_developer_fields": True},
        {"with_unknown_messages": True},
        {"enhanced_fields": False},
    ],
)
def test_file_variants_parse_the_same_points(tmp_path, activity, kwargs):
    other = parse_file(write_fit(tmp_path / "variant.fit", build_run(), **kwargs))

    assert other is not None
    assert len(other.points) == len(activity.points)
    for got, expected in zip(other.points, activity.points):
        assert got.time == expected.time
        assert got.lat == pytest.approx(expected.lat, abs=1e-7)
        assert got.lon == pytest.approx(expected.lon, abs=1e-7)
        assert got.ele == pytest.approx(expected.ele)
        assert got.speed == pytest.approx(expected.speed)
        assert got.hr == expected.hr
        assert got.cadence == expected.cadence


@pytest.mark.parametrize(
    "sport, sub_sport, expected",
    [
        (1, 0, "running"),
        (1, 1, "running"),  # treadmill
        (1, 2, "street_running"),
        (1, 3, "trail_running"),
        (1, 4, "track_running"),
        (2, 0, "cycling"),
        (21, 0, "cycling"),  # e-biking
        (11, 0, "walking"),
        (17, 0, "hiking"),
        (5, 0, "swimming"),
        (6, 0, "other"),  # basketball: known sport, not a running type
    ],
)
def test_fit_sport_is_mapped_to_activity_types(tmp_path, sport, sub_sport, expected):
    activity = parse_file(
        write_fit(tmp_path / "sport.fit", build_run(), sport=sport, sub_sport=sub_sport)
    )

    assert activity.activity_type == expected
    assert is_running(activity) == (
        expected in {"running", "trail_running", "street_running", "track_running"}
    )


def test_sport_message_is_a_fallback_for_the_session(tmp_path):
    activity = parse_file(
        write_fit(
            tmp_path / "no-session.fit",
            build_run(),
            with_session=False,
            with_sport_message=True,
            sport=17,
        )
    )

    assert activity.activity_type == "hiking"


def test_a_file_without_a_sport_is_unknown_and_still_a_run(tmp_path):
    activity = parse_file(
        write_fit(tmp_path / "no-sport.fit", build_run(), with_session=False)
    )

    assert activity.activity_type == "unknown"
    assert is_running(activity) is True


def test_fit_and_gpx_agree_for_the_same_run(tmp_path):
    run = build_run()
    fit_stats = compute_stats(parse_file(write_fit(tmp_path / "run.fit", run)))
    gpx_stats = compute_stats(parse_file(write_gpx(tmp_path / "run.gpx", run)))

    assert fit_stats["distance_m"] == pytest.approx(gpx_stats["distance_m"], rel=0.01)
    assert fit_stats["moving_time_s"] == pytest.approx(
        gpx_stats["moving_time_s"], rel=0.02
    )
    assert fit_stats["avg_hr"] == pytest.approx(gpx_stats["avg_hr"], abs=1.0)


def test_a_treadmill_run_without_gps_keeps_its_points_like_other_formats(tmp_path):
    activity = parse_file(
        write_fit(tmp_path / "treadmill.fit", build_run(), with_gps=False)
    )

    assert activity is not None
    assert len(activity.points) == EXPECTED_POINTS
    assert all(point.lat is None and point.lon is None for point in activity.points)
    # The sensor fields are kept, like a treadmill export from any other format.
    assert all(point.hr is not None for point in activity.points)
    assert compute_stats(activity)["distance_m"] == 0.0
    assert activity.activity_type == "running"


# ---------------------------------------------------------------------------
# Truncated, corrupt, malformed or oversized files are refused
# ---------------------------------------------------------------------------
def test_a_corrupt_data_byte_is_rejected(tmp_path):
    data = bytearray(fit_bytes(build_run()))
    data[40] ^= 0xFF
    broken = tmp_path / "corrupt.fit"
    broken.write_bytes(bytes(data))

    assert parse_file(broken) is None


def test_a_corrupt_header_crc_is_rejected(tmp_path):
    data = bytearray(fit_bytes(build_run(), header_size=14))
    data[12] ^= 0xFF
    broken = tmp_path / "corrupt-header.fit"
    broken.write_bytes(bytes(data))

    assert parse_file(broken) is None


def test_a_truncated_file_is_rejected(tmp_path):
    data = fit_bytes(build_run())
    truncated = tmp_path / "truncated.fit"
    truncated.write_bytes(data[:-10])

    assert parse_file(truncated) is None


def test_trailing_bytes_are_rejected(tmp_path):
    data = fit_bytes(build_run())
    extra = tmp_path / "extra.fit"
    extra.write_bytes(data + b"\x00\x01")

    assert parse_file(extra) is None


@pytest.mark.parametrize(
    "payload",
    [b"", b"not a fit file", b"\x0c\x00\x00\x00\x00\x00\x00\x00FIT!", b"\x00" * 20],
)
def test_garbage_is_rejected(tmp_path, payload):
    broken = tmp_path / "garbage.fit"
    broken.write_bytes(payload)

    assert parse_file(broken) is None


@pytest.mark.parametrize(
    "body",
    [
        b"\x00",  # data message with no definition
        b"\x40\x00\x02\x00\x00\x00",  # unknown architecture
        b"\x40\x00\x00\x14\x00\x02\x00\x04",  # definition cut mid-fields
        b"\x80",  # compressed timestamp without a definition
        bytes(
            [
                0x40,
                0x00,
                0x00,
                0x14,
                0x00,
                0x01,
                253,
                4,
                0x86,  # record definition with one uint32 timestamp
                0x00,
                0x01,
                0x02,  # truncated data message
            ]
        ),
    ],
)
def test_malformed_message_streams_are_rejected(tmp_path, body):
    broken = tmp_path / "malformed.fit"
    broken.write_bytes(wrap_messages(body))

    assert parse_file(broken) is None


def test_an_oversized_file_is_rejected(tmp_path, monkeypatch):
    path = write_fit(tmp_path / "run.fit", build_run())
    monkeypatch.setattr(fit_parser, "UPLOAD_MAX_BYTES", path.stat().st_size - 1)

    assert parse_file(path) is None


def test_a_file_with_too_many_records_is_rejected(tmp_path, monkeypatch):
    path = write_fit(tmp_path / "run.fit", build_run())
    monkeypatch.setattr(fit_parser, "FIT_MAX_RECORDS", 10)

    assert parse_file(path) is None


# ---------------------------------------------------------------------------
# Upload integration
# ---------------------------------------------------------------------------
def test_a_single_fit_file_is_accepted_and_stored(tmp_path):
    body = fit_bytes(build_run())

    stored = uploads.store_upload("running", "watch.fit", body, target_dir=tmp_path)

    assert stored["filename"] == "watch.fit"
    assert stored["imported"] == 1
    assert (tmp_path / "watch.fit").read_bytes() == body


def test_a_single_fit_gz_file_is_stored_unzipped(tmp_path):
    body = fit_bytes(build_run())

    stored = uploads.store_upload(
        "running", "watch.fit.gz", gzip.compress(body), target_dir=tmp_path
    )

    assert stored["filename"] == "watch.fit"
    assert stored["imported"] == 1
    assert (tmp_path / "watch.fit").read_bytes() == body


def test_a_corrupt_fit_upload_is_refused_with_a_clear_message(tmp_path):
    with pytest.raises(uploads.UploadError) as exc:
        uploads.store_upload("running", "watch.fit", b"not a fit file", tmp_path)

    assert exc.value.status == 422
    assert "FIT" in exc.value.message
    assert list(tmp_path.iterdir()) == []


def test_a_corrupt_fit_upload_message_is_french_when_requested(tmp_path):
    with pytest.raises(uploads.UploadError) as exc:
        uploads.store_upload(
            "running", "watch.fit", b"not a fit file", tmp_path, lang="fr"
        )

    assert exc.value.status == 422
    assert "FIT" in exc.value.message
    assert "Extensions acceptées" in exc.value.message


def test_an_oversized_fit_upload_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(uploads, "UPLOAD_MAX_BYTES", 16)

    with pytest.raises(uploads.UploadError) as exc:
        uploads.store_upload("running", "watch.fit", b"x" * 32, target_dir=tmp_path)

    assert exc.value.status == 413
    assert list(tmp_path.iterdir()) == []
