"""Tests for the coaching models: load, fitness/fatigue/form, ACWR, intensity,
VO2max and plan generation.

Dates are always passed explicitly (``today=``, ``start_date=``) so the suite
never depends on the wall clock or on the machine's time zone.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone

import pytest

from app import coaching
from app.analysis import compute_pace_zones
from app.config import (
    ACWR_ACUTE_DAYS,
    ATL_TAU_DAYS,
    CTL_TAU_DAYS,
    FORM_NEUTRAL_BAND,
    HR_MAX_DEFAULT_BPM,
    HR_ZONE_WEIGHTS,
    IDENTITY_HEADER,
    PACE_ZONE_WEIGHTS,
    PLAN_DELOAD_EVERY,
    PLAN_DELOAD_FACTOR,
    PLAN_MAX_SESSIONS,
    PLAN_MIN_SESSIONS,
    PLAN_PROGRESSION,
    PLAN_TAPER_FACTORS,
    RIEGEL_EXPONENT,
)
from app.dates import local_today, timezone_for_config
from app.parsers import parse_file
from app.tenancy import workspace_id
from tests.asgi_client import request
from tests.builders import (
    daily_activity,
    make_activity,
    make_hr_points,
    make_points,
    speed_for_pace,
)
from tests.fixtures.make_gpx import write_gpx
from tests.fixtures.make_tcx import write_tcx
from tests.fixtures.track import build_run

TODAY = date(2026, 3, 30)


def at(day: date, hour: int = 6) -> datetime:
    """A UTC timestamp on a given day."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=timezone.utc)


def zone_mixed_points():
    """Ten minutes in Z1, ten in Z3, ten in Z5."""
    return make_points(
        [
            (600, speed_for_pace(400)),  # Z1 Recovery
            (600, speed_for_pace(300)),  # Z3 Tempo
            (600, speed_for_pace(250)),  # Z5 VO2max
        ]
    )


# ---------------------------------------------------------------------------
# Pace-based load
# ---------------------------------------------------------------------------
def test_pace_zone_minutes_attributes_time_to_the_right_zone():
    minutes = coaching.pace_zone_minutes(zone_mixed_points())

    assert len(minutes) == len(PACE_ZONE_WEIGHTS)
    assert minutes[0] == pytest.approx(10.0, abs=0.1)  # Z1
    assert minutes[2] == pytest.approx(10.0, abs=0.1)  # Z3
    assert minutes[4] == pytest.approx(10.0, abs=0.1)  # Z5
    assert minutes[1] == pytest.approx(0.0, abs=0.1)
    assert minutes[3] == pytest.approx(0.0, abs=0.1)
    assert minutes[5] == pytest.approx(0.0, abs=0.1)
    assert sum(minutes) == pytest.approx(30.0, abs=0.2)


def test_pace_load_is_the_weighted_sum_of_zone_minutes():
    points = zone_mixed_points()
    minutes = coaching.pace_zone_minutes(points)
    expected = sum(m * w for m, w in zip(minutes, PACE_ZONE_WEIGHTS))

    assert coaching.pace_load(points) == pytest.approx(expected)


def test_pace_load_scales_linearly_with_duration():
    single = make_points([(600, speed_for_pace(300))])
    double = make_points([(1200, speed_for_pace(300))])

    assert coaching.pace_load(double) == pytest.approx(
        2 * coaching.pace_load(single), rel=0.01
    )


def test_pace_load_is_strictly_higher_in_a_faster_zone():
    easy = coaching.pace_load(make_points([(600, speed_for_pace(400))]))
    hard = coaching.pace_load(make_points([(600, speed_for_pace(250))]))

    assert hard > easy


# ---------------------------------------------------------------------------
# Session-RPE
# ---------------------------------------------------------------------------
def test_session_rpe_overrides_the_pace_based_load():
    activity = daily_activity(at(TODAY))

    with_rpe = coaching.activity_load(activity, 5)
    without_rpe = coaching.activity_load(activity, None)

    assert with_rpe["source"] == "rpe"
    # RPE x 60 minutes, divided by the default 2.2 RPE/pace ratio.
    assert with_rpe["rpe_load"] == pytest.approx(5 * 60, abs=1)
    assert with_rpe["load"] == pytest.approx(5 * 60 / 2.2, abs=1)
    assert without_rpe["source"] == "pace"
    assert without_rpe["load"] > 0


def test_activity_load_reports_both_sources_for_transparency():
    payload = coaching.activity_load(daily_activity(at(TODAY)), 7)

    assert payload["rpe"] == 7
    assert payload["duration_min"] == pytest.approx(60.0, abs=0.5)
    assert payload["pace_load"] > 0


def test_zero_duration_activity_falls_back_to_pace_load():
    # An activity with no movement has no session length to multiply by RPE.
    activity = make_activity([], activity_id="empty")

    payload = coaching.activity_load(activity, 8)

    assert payload["source"] == "pace"
    assert payload["duration_min"] == 0


# ---------------------------------------------------------------------------
# Heart-rate zones and HR-based load (ADR-0006)
# ---------------------------------------------------------------------------
def hr_zone_mixed_points():
    """Ten minutes each at 55%, 75% and 95% of a 200 bpm HRmax."""
    return make_hr_points(
        [
            (600, speed_for_pace(400), 110),  # Z1
            (600, speed_for_pace(300), 150),  # Z3
            (600, speed_for_pace(250), 190),  # Z5
        ]
    )


def test_hr_zone_minutes_attributes_time_to_the_right_zone():
    minutes = coaching.hr_zone_minutes(hr_zone_mixed_points(), hr_max=200)

    assert len(minutes) == len(HR_ZONE_WEIGHTS)
    assert minutes[0] == pytest.approx(10.0, abs=0.1)  # Z1
    assert minutes[2] == pytest.approx(10.0, abs=0.1)  # Z3
    assert minutes[4] == pytest.approx(10.0, abs=0.1)  # Z5
    assert minutes[1] == pytest.approx(0.0, abs=0.1)
    assert minutes[3] == pytest.approx(0.0, abs=0.1)
    assert sum(minutes) == pytest.approx(30.0, abs=0.2)


def test_hr_load_is_the_weighted_sum_of_zone_minutes():
    points = hr_zone_mixed_points()
    minutes = coaching.hr_zone_minutes(points, hr_max=200)
    expected = sum(m * w for m, w in zip(minutes, HR_ZONE_WEIGHTS))

    assert coaching.hr_load(points, hr_max=200) == pytest.approx(expected)
    assert coaching.hr_load(points, hr_max=200) == pytest.approx(90.0, abs=0.5)


def test_hr_zones_return_the_same_shape_as_pace_zones():
    points = hr_zone_mixed_points()
    pace = compute_pace_zones(points)
    hr = coaching.compute_hr_zones(points, hr_max=200)

    assert set(hr) == set(pace)
    for key in pace["zones"][0]:
        assert key in hr["zones"][0]


def test_hr_zones_ignore_an_activity_without_heart_rate():
    points = make_points([(600, speed_for_pace(300))])

    payload = coaching.compute_hr_zones(points, hr_max=200)

    assert payload["total_time_s"] == 0.0
    assert all(z["time_s"] == 0.0 for z in payload["zones"])


def test_hr_below_the_first_band_and_above_the_sensor_range_are_ignored():
    points = make_hr_points(
        [
            (600, speed_for_pace(300), 90),  # 45% of 200 -> below Z1
            (600, speed_for_pace(300), 250),  # above HR_SAMPLE_MAX_BPM
        ]
    )

    payload = coaching.compute_hr_zones(points, hr_max=200)

    assert payload["total_time_s"] == 0.0


def test_hr_above_the_reference_max_lands_in_the_top_zone():
    # The top band is open-ended: a true HRmax can beat the age prediction.
    points = make_hr_points([(600, speed_for_pace(300), 210)])

    minutes = coaching.hr_zone_minutes(points, hr_max=200)

    assert minutes[4] == pytest.approx(10.0, abs=0.1)


def test_hr_zones_need_timestamps():
    points = make_hr_points([(600, speed_for_pace(300), 150)])
    for point in points:
        point.time = None

    payload = coaching.compute_hr_zones(points, hr_max=200)

    assert payload["total_time_s"] == 0.0


def test_a_gap_longer_than_the_moving_gap_is_not_counted():
    points = make_hr_points([(10, speed_for_pace(300), 150)])
    gap = [points[0], points[-1]]
    gap[1].time = gap[0].time + timedelta(seconds=300)

    payload = coaching.compute_hr_zones(gap, hr_max=200)

    assert payload["total_time_s"] == 0.0


def test_one_missing_hr_on_a_step_is_tolerated():
    points = make_hr_points([(600, speed_for_pace(300), 150)])
    for index, point in enumerate(points):
        if index % 2:
            point.hr = None

    minutes = coaching.hr_zone_minutes(points, hr_max=200)

    assert minutes[2] == pytest.approx(10.0, abs=0.2)


def test_max_hr_override_wins_over_the_birth_date():
    profile = {"max_hr": "192", "birth_date": "1996-03-01"}

    assert coaching.max_hr_for_profile(profile, today=date(2026, 3, 1)) == 192.0


def test_max_hr_uses_tanaka_from_the_birth_date():
    profile = {"birth_date": "1996-03-01"}

    assert coaching.max_hr_for_profile(profile, today=date(2026, 3, 1)) == (
        pytest.approx(187.0)
    )


def test_max_hr_falls_back_to_the_default_without_a_usable_profile():
    today = date(2026, 3, 1)

    assert coaching.max_hr_for_profile({}, today=today) == HR_MAX_DEFAULT_BPM
    # A typo'd override does not poison the reference: the birth date is used.
    assert coaching.max_hr_for_profile(
        {"max_hr": "999", "birth_date": "1996-03-01"}, today=today
    ) == pytest.approx(187.0)


def test_activity_with_hr_uses_hr_zones_as_its_load_source():
    activity = make_activity(hr_zone_mixed_points(), activity_id="hr-run")

    payload = coaching.activity_load(activity, None, hr_max=200)

    assert payload["source"] == "hr"
    assert payload["load"] == pytest.approx(90.0, abs=0.5)
    assert payload["hr_load"] == payload["load"]
    assert payload["pace_load"] > 0


def test_activity_without_hr_still_uses_pace():
    activity = daily_activity(at(TODAY))

    payload = coaching.activity_load(activity, None)

    assert payload["source"] == "pace"
    assert payload["load"] == payload["pace_load"]
    assert payload["hr_load"] == 0


def test_session_rpe_still_overrides_the_hr_source():
    activity = make_activity(hr_zone_mixed_points(), activity_id="hr-run")

    payload = coaching.activity_load(activity, 5, hr_max=200)

    assert payload["source"] == "rpe"
    assert payload["rpe_load"] == pytest.approx(5 * 30, abs=1)
    assert payload["load"] == pytest.approx(5 * 30 / 2.2, abs=1)
    assert payload["hr_load"] == pytest.approx(90.0, abs=0.5)
    assert payload["pace_load"] > 0


def test_activity_with_unusable_hr_falls_back_to_pace():
    points = make_hr_points([(600, speed_for_pace(300), 90)])  # 45% of 200
    activity = make_activity(points, activity_id="low-hr")

    payload = coaching.activity_load(activity, None, hr_max=200)

    assert payload["source"] == "pace"
    assert payload["load"] > 0


def test_a_gpx_file_with_hr_uses_hr_zones(tmp_path):
    activity = parse_file(write_gpx(tmp_path / "run.gpx", build_run()))

    payload = coaching.activity_load(activity, None, hr_max=185)

    assert payload["source"] == "hr"
    assert payload["hr_load"] > 0


def test_a_tcx_file_with_hr_uses_hr_zones(tmp_path):
    activity = parse_file(write_tcx(tmp_path / "run.tcx", build_run()))

    payload = coaching.activity_load(activity, None, hr_max=185)

    assert payload["source"] == "hr"


def test_a_file_without_hr_uses_pace_zones(tmp_path):
    run = build_run(with_sensors=False)
    activity = parse_file(write_gpx(tmp_path / "run.gpx", run))

    payload = coaching.activity_load(activity, None, hr_max=185)

    assert payload["source"] == "pace"


def test_daily_source_is_hr_when_the_run_has_hr():
    activity = daily_activity(at(TODAY), hr=150)

    series = coaching.full_load_series([activity], {}, today=TODAY, hr_max=200)

    assert series[-1]["source"] == "hr"


def test_daily_source_is_mixed_when_rpe_and_hr_runs_share_a_day():
    morning = daily_activity(at(TODAY, 6), activity_id="morning", hr=150)
    evening = daily_activity(at(TODAY, 18), activity_id="evening", hr=150)

    series = coaching.full_load_series(
        [morning, evening], {"morning": 5}, today=TODAY, hr_max=200
    )

    assert series[-1]["source"] == "mixed"
    assert series[-1]["activities"] == 2


def test_hr_support_keeps_the_fitness_and_acwr_series_shape():
    pace_run = daily_activity(at(TODAY), activity_id="pace")
    hr_run = daily_activity(at(TODAY), activity_id="hr", hr=150)

    fit_pace = coaching.fitness_series([pace_run], {}, today=TODAY)["current"]
    fit_hr = coaching.fitness_series([hr_run], {}, today=TODAY, hr_max=200)["current"]
    acwr_pace = coaching.acwr_series([pace_run], {}, today=TODAY)["days"][-1]
    acwr_hr = coaching.acwr_series([hr_run], {}, today=TODAY, hr_max=200)["days"][-1]

    # Pace-only numbers are unchanged: 60 min in Z3 (weight 3).
    assert fit_pace["load"] == pytest.approx(180.0, abs=0.5)
    assert fit_pace["source"] == "pace"
    assert set(fit_pace) == set(fit_hr)
    # HR run: 60 min at 75% HRmax = Z3, weight 3 -> same shape, HR source.
    assert fit_hr["load"] == pytest.approx(180.0, abs=0.5)
    assert fit_hr["source"] == "hr"
    assert set(acwr_pace) == set(acwr_hr)
    assert acwr_hr["source"] == "hr"
    assert acwr_hr["load"] == fit_hr["load"]


def test_coaching_routes_carry_the_hr_source(server_mode):
    email = "hr-runner@example.test"
    root = server_mode / workspace_id(email)
    running = root / "data"
    running.mkdir(parents=True, exist_ok=True)
    tz = timezone_for_config()
    now = datetime.combine(local_today(), time(12, 0), tzinfo=tz)
    now = now.astimezone(timezone.utc).replace(microsecond=0)
    write_gpx(running / "run.gpx", build_run(start=now))
    headers = {IDENTITY_HEADER: email}
    profile = json.dumps(
        {"name": "HR Runner", "height_cm": "175", "birth_date": "1996-03-01"}
    ).encode("utf-8")
    saved = request(
        "PUT",
        "/api/profile",
        headers={**headers, "Content-Type": "application/json"},
        body=profile,
    )
    assert saved.status_code == 200

    load = request("GET", "/api/coaching/load", headers=headers).json()
    fitness = request("GET", "/api/coaching/fitness", headers=headers).json()
    acwr = request("GET", "/api/coaching/acwr", headers=headers).json()

    assert load["current"]["source"] == "hr"
    assert load["days"][-1]["source"] == "hr"
    assert fitness["days"][-1]["source"] == "hr"
    assert "source" in acwr["days"][-1]


# ---------------------------------------------------------------------------
# Daily series and load source labelling
# ---------------------------------------------------------------------------
def test_daily_source_is_pace_when_no_rpe_is_logged():
    activity = daily_activity(at(TODAY))

    series = coaching.full_load_series([activity], {}, today=TODAY)

    assert series[-1]["source"] == "pace"
    assert series[-1]["has_rpe"] is False


def test_daily_source_is_mixed_when_a_day_has_both_kinds():
    morning = daily_activity(at(TODAY, 6), activity_id="morning")
    evening = daily_activity(at(TODAY, 18), activity_id="evening")

    series = coaching.full_load_series([morning, evening], {"morning": 5}, today=TODAY)

    assert series[-1]["source"] == "mixed"
    assert series[-1]["activities"] == 2


def test_daily_source_is_null_on_a_rest_day():
    activity = daily_activity(at(TODAY - timedelta(days=3)))

    series = coaching.full_load_series([activity], {activity.id: 5}, today=TODAY)

    rest_days = [d for d in series if d["activities"] == 0]
    assert rest_days
    assert all(d["source"] is None for d in rest_days)
    assert all(d["load"] == 0 for d in rest_days)


# ---------------------------------------------------------------------------
# CTL / ATL / TSB (Coggan performance management chart)
# ---------------------------------------------------------------------------
def test_first_day_uses_the_time_constants_directly():
    activity = daily_activity(at(TODAY))
    load = coaching.activity_load(activity, 5)["load"]

    current = coaching.fitness_series([activity], {activity.id: 5}, today=TODAY)[
        "current"
    ]

    assert current["ctl"] == pytest.approx(load / CTL_TAU_DAYS, abs=0.2)
    assert current["atl"] == pytest.approx(load / ATL_TAU_DAYS, abs=0.2)


def test_constant_load_converges_to_that_load():
    activities = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"run-{n}")
        for n in range(150)
    ]

    current = coaching.fitness_series(
        activities, {a.id: 5 for a in activities}, today=TODAY
    )["current"]

    # Calibrated to the pace load (60 min in Z3 = 180): after 150 days CTL is
    # within 3% of it and ATL within 1%.
    assert current["ctl"] == pytest.approx(180, rel=0.03)
    assert current["atl"] == pytest.approx(180, rel=0.01)
    assert abs(current["tsb"]) < 15


def test_fatigue_drains_faster_than_fitness():
    activities = [daily_activity(at(TODAY - timedelta(days=10)), activity_id="one")]

    days = coaching.fitness_series(activities, {activities[0].id: 8}, today=TODAY)[
        "days"
    ]

    peak = days[0]
    last = days[-1]
    # Both decay after the session, but fatigue loses a much larger share of its
    # peak than fitness does (time constants 7 vs 42 days).
    assert last["atl"] / peak["atl"] < last["ctl"] / peak["ctl"]
    assert last["atl"] < peak["atl"]
    assert last["ctl"] < peak["ctl"]


def test_form_is_calibrating_until_it_has_enough_history():
    activity = daily_activity(at(TODAY), activity_id="one")

    series = coaching.fitness_series([activity], {"one": 5}, today=TODAY)

    assert series["current"]["calibrating"] is True
    assert series["current"]["form"] == "calibrating"


def test_form_leaves_calibration_after_the_configured_window():
    activities = [
        daily_activity(at(TODAY - timedelta(days=50 - n)), activity_id=f"run-{n}")
        for n in range(51)
    ]

    series = coaching.fitness_series(activities, {}, today=TODAY)
    current = series["current"]

    assert current["calibrating"] is False
    assert current["form"] in {"fresh", "neutral", "fatigued"}


def test_form_band_thresholds():
    assert coaching._form_band(FORM_NEUTRAL_BAND + 1) == "fresh"
    assert coaching._form_band(FORM_NEUTRAL_BAND) == "neutral"
    assert coaching._form_band(0) == "neutral"
    assert coaching._form_band(-FORM_NEUTRAL_BAND) == "neutral"
    assert coaching._form_band(-FORM_NEUTRAL_BAND - 1) == "fatigued"


# ---------------------------------------------------------------------------
# ACWR (Gabbett 2016)
# ---------------------------------------------------------------------------
def test_rolling_average_requires_a_full_window():
    assert (
        coaching._rolling_avg([10.0] * (ACWR_ACUTE_DAYS - 1), ACWR_ACUTE_DAYS) is None
    )
    assert coaching._rolling_avg(
        [10.0] * ACWR_ACUTE_DAYS, ACWR_ACUTE_DAYS
    ) == pytest.approx(10.0)


@pytest.mark.parametrize(
    "acwr, expected",
    [
        (0.0, "ramping_down"),
        (0.79, "ramping_down"),
        (0.8, "steady"),
        (1.0, "steady"),
        (1.29, "steady"),
        (1.3, "ramping_up"),
        (1.49, "ramping_up"),
        (1.5, "sharp_increase"),
        (2.5, "sharp_increase"),
    ],
)
def test_acwr_bands_follow_the_configured_thresholds(acwr, expected):
    assert coaching._acwr_band(acwr) == expected


def test_acwr_is_empty_before_a_full_chronic_window():
    activities = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"run-{n}")
        for n in range(3)
    ]

    series = coaching.acwr_series(activities, {}, today=TODAY)

    assert series["current"] is None
    assert all(day["band"] == "no_data" for day in series["days"])


def test_acwr_is_one_when_the_load_is_constant():
    activities = [
        daily_activity(at(TODAY - timedelta(days=n)), activity_id=f"run-{n}")
        for n in range(40)
    ]

    current = coaching.acwr_series(
        activities, {a.id: 5 for a in activities}, today=TODAY
    )["current"]

    assert current is not None
    assert current["acwr"] == pytest.approx(1.0, abs=0.02)
    assert current["band"] == "steady"


def test_acwr_flags_a_sudden_load_increase():
    # Four quiet weeks, then one hard week. The chronic window is the 28 days
    # *before* the hard week, so it must be fully covered by the quiet block.
    quiet = [
        daily_activity(
            at(TODAY - timedelta(days=34 - n)),
            rpe=5,
            duration_s=1200,
            activity_id=f"q{n}",
        )
        for n in range(28)
    ]
    hard = [
        daily_activity(
            at(TODAY - timedelta(days=6 - n)),
            rpe=5,
            duration_s=3600,
            activity_id=f"h{n}",
        )
        for n in range(7)
    ]

    current = coaching.acwr_series(quiet + hard, {}, today=TODAY)["current"]

    assert current is not None
    assert current["acwr"] == pytest.approx(3.0, abs=0.1)
    assert current["band"] == "sharp_increase"


def test_acwr_excludes_the_acute_week_from_the_baseline():
    # 28 quiet days at 100, then a week at 300: a coupled baseline (which
    # includes the acute week) would read 1.8, the uncoupled one reads 3.0.
    activities = [
        daily_activity(
            at(TODAY - timedelta(days=34 - n)),
            rpe=5,
            duration_s=1200,
            activity_id=f"q{n}",
        )
        for n in range(28)
    ] + [
        daily_activity(
            at(TODAY - timedelta(days=6 - n)),
            rpe=5,
            duration_s=3600,
            activity_id=f"h{n}",
        )
        for n in range(7)
    ]

    current = coaching.acwr_series(activities, {}, today=TODAY)["current"]

    coupled = 300 / ((21 * 100 + 7 * 300) / 28)
    assert current["acwr"] == pytest.approx(3.0, abs=0.1)
    assert current["acwr"] != pytest.approx(coupled, abs=0.2)


def test_acwr_is_suppressed_after_a_training_gap():
    # Training ends ten days before "today": long enough to stop reading.
    activities = [
        daily_activity(at(TODAY - timedelta(days=30 - n)), activity_id=f"run-{n}")
        for n in range(21)
    ]

    current = coaching.acwr_series(
        activities, {a.id: 5 for a in activities}, today=TODAY
    )
    last = current["days"][-1]

    assert last["gap_days"] > 7
    assert last["acwr"] is None
    assert last["band"] == "after_gap"


# ---------------------------------------------------------------------------
# Intensity distribution (Seiler 2010)
# ---------------------------------------------------------------------------
def test_zone_groups_map_z1_z2_to_easy_z3_to_moderate_and_z4_z6_to_hard():
    groups = coaching._zone_group_totals(zone_mixed_points())

    assert groups["easy"]["time_s"] == pytest.approx(600, abs=10)  # Z1
    assert groups["moderate"]["time_s"] == pytest.approx(600, abs=10)  # Z3
    assert groups["hard"]["time_s"] == pytest.approx(600, abs=10)  # Z5


def test_finalize_groups_reports_percentages_that_sum_to_one_hundred():
    result = coaching._finalize_groups(
        coaching._zone_group_totals(zone_mixed_points()), 28
    )

    total = sum(g["time_pct"] for g in result["groups"].values())

    assert total == pytest.approx(100.0, abs=0.2)
    assert result["window_days"] == 28


def test_finalize_groups_survives_an_empty_window():
    empty = {
        name: {"time_s": 0.0, "distance_m": 0.0}
        for name in ("easy", "moderate", "hard")
    }

    result = coaching._finalize_groups(empty, 7)

    assert all(g["time_pct"] == 0.0 for g in result["groups"].values())
    assert result["total_time_s"] == 0.0


def test_intensity_distribution_returns_weekly_and_rolling_windows():
    points = zone_mixed_points()

    result = coaching.intensity_distribution([make_activity(points)])

    assert result["weekly"]["window_days"] == 7
    assert result["rolling"]["window_days"] == 28
    assert set(result["target"]) == {"easy", "moderate", "hard"}


# ---------------------------------------------------------------------------
# VO2max and race prediction
# ---------------------------------------------------------------------------
def test_riegel_uses_the_published_exponent():
    assert coaching._riegel(5000, 1200, 5000) == pytest.approx(1200)
    assert coaching._riegel(5000, 1200, 10000) == pytest.approx(
        1200 * 2**RIEGEL_EXPONENT
    )


def test_riegel_slows_down_over_longer_distances():
    marathon = coaching._riegel(5000, 1200, 42195)

    # 20:00 for 5 km predicts about 3h12 for a marathon (Riegel, exponent 1.06).
    assert marathon == pytest.approx(11510, abs=60)
    assert marathon / 42195 > 1200 / 5000


def test_vdot_improves_as_the_time_improves():
    faster = coaching._vdot(5000, 1200)
    slower = coaching._vdot(5000, 1800)

    assert faster > slower > 0


def test_vdot_for_a_20_minute_5k_is_in_the_daniels_range():
    vdot = coaching._vdot(5000, 1200)

    # Daniels' table: 5 km in 19:57 corresponds to VDOT 50, so 20:00 sits just
    # under 50. A result near 46 would mean the %VO2max term is wrong.
    assert 49.0 <= vdot <= 51.0


def test_vdot_rejects_invalid_input():
    assert coaching._vdot(0, 1200) is None
    assert coaching._vdot(5000, 0) is None
    assert coaching._vdot(-1, -1) is None


def test_vo2max_uses_the_best_effort_as_the_seed():
    # A 5.2 km effort so that a 5 km best effort exists inside it.
    points = make_points([(1250, speed_for_pace(240))])
    activity = make_activity(points)

    result = coaching.vo2max_and_predictions([activity])

    assert result["effective_vo2max"] == pytest.approx(49.8, abs=1.5)
    assert result["seed"]["distance_m"] == pytest.approx(5000, rel=0.05)
    labels = [p["label"] for p in result["predictions"]]
    assert "5K" in labels or "5 km" in labels


def test_vo2max_is_empty_without_activities():
    assert coaching.vo2max_and_predictions([])["effective_vo2max"] is None


# ---------------------------------------------------------------------------
# Plan generation (periodisation)
# ---------------------------------------------------------------------------
def make_plan(**kwargs):
    kwargs.setdefault("weekly_target_s", 36000)  # 600 minutes per week
    kwargs.setdefault("sessions_per_week", 4)
    kwargs.setdefault("start_date", "2026-03-02")
    return coaching.generate_plan([], **kwargs)


def test_plan_respects_the_session_count_bounds():
    plan = make_plan(sessions_per_week=4)

    for week in plan["weeks_plan"]:
        assert PLAN_MIN_SESSIONS <= len(week["sessions"]) <= PLAN_MAX_SESSIONS


def test_plan_clamps_out_of_range_session_counts():
    assert make_plan(sessions_per_week=1)["sessions_per_week"] == PLAN_MIN_SESSIONS
    assert make_plan(sessions_per_week=12)["sessions_per_week"] == PLAN_MAX_SESSIONS


def test_plan_progresses_by_about_ten_percent_before_a_deload():
    plan = make_plan()
    volumes = [w["volume_min"] for w in plan["weeks_plan"]]

    assert volumes[1] / volumes[0] == pytest.approx(PLAN_PROGRESSION, rel=0.05)
    deload_index = PLAN_DELOAD_EVERY - 1
    assert plan["weeks_plan"][deload_index]["type"] == "deload"
    assert volumes[deload_index] < volumes[deload_index - 1]


def test_plan_never_exceeds_the_peak_volume():
    plan = make_plan()

    assert all(w["volume_min"] <= plan["peak_weekly_min"] for w in plan["weeks_plan"])


def test_deload_week_matches_the_configured_factor():
    plan = make_plan()
    volumes = [w["volume_min"] for w in plan["weeks_plan"]]
    index = PLAN_DELOAD_EVERY - 1

    assert plan["weeks_plan"][index]["type"] == "deload"
    # A deload steps back to a fixed fraction of the previous build week.
    assert volumes[index] / volumes[index - 1] == pytest.approx(
        PLAN_DELOAD_FACTOR, abs=0.02
    )


def test_plan_length_comes_from_the_goal_date():
    plan = make_plan(goal_distance_m=21097.5, goal_date="2026-05-25")

    # The race Monday 2026-05-25 opens week 13 counted from Monday 2026-03-02.
    assert plan["weeks"] == 13


def test_plan_schedules_support_sessions_with_dates():
    plan = make_plan()

    assert plan["support_sessions"]
    assert all("date" in s for s in plan["support_sessions"])
    assert plan["support_sessions"][0]["date"] == plan["start_date"]


def test_taper_week_drops_strength_sessions():
    plan = make_plan()
    last_week = plan["weeks"]

    kinds = [s["kind"] for s in plan["support_sessions"] if s["week"] == last_week]

    assert "strength" not in kinds
    assert kinds  # mobility and rest remain


def test_plan_names_its_goal():
    plan = make_plan(goal_distance_m=42195, goal_date="2026-06-01")

    assert "marathon" in plan["goal_description"].lower()
    assert plan["name"] == "Training plan"


# ---------------------------------------------------------------------------
# Load divergence and plan projection
# ---------------------------------------------------------------------------
def test_divergence_flags_a_run_that_felt_harder_than_the_pace():
    activity = daily_activity(at(TODAY), activity_id="hard-feeling")

    flagged = coaching.load_divergence([activity], {"hard-feeling": 10})

    assert len(flagged) == 1
    assert flagged[0]["direction"] == "harder"
    assert flagged[0]["ratio"] > 1.4


def test_divergence_ignores_a_run_that_matches_its_pace():
    activity = daily_activity(at(TODAY), activity_id="honest")

    # A 60-minute tempo run carries a pace load of about 180: RPE 7/2.2 matches.
    assert coaching.load_divergence([activity], {"honest": 7}) == []


def test_divergence_ignores_runs_without_rpe():
    activity = daily_activity(at(TODAY), activity_id="no-rpe")

    assert coaching.load_divergence([activity], {}) == []


def test_projection_raises_chronic_load_through_a_plan():
    plan = make_plan()

    projection = coaching.project_plan(plan, 20.0)

    assert len(projection["weeks"]) == plan["weeks"]
    assert projection["start_ctl"] == 20.0
    assert projection["final_ctl"] > projection["start_ctl"]
    assert projection["peak_ctl"] >= projection["final_ctl"] - 0.2


def test_projection_dips_on_deload_weeks():
    plan = make_plan()

    weeks = coaching.project_plan(plan, 40.0)["weeks"]
    builds = [w for w in weeks if w["type"] == "build"]
    deloads = [w for w in weeks if w["type"] == "deload"]

    assert builds and deloads
    assert max(w["weekly_load"] for w in builds) > max(
        w["weekly_load"] for w in deloads
    )


# ---------------------------------------------------------------------------
# Race taper
# ---------------------------------------------------------------------------
def race_plan():
    return coaching.generate_plan(
        [],
        goal_distance_m=21097.5,
        goal_date="2026-05-31",
        start_date="2026-03-02",
        sessions_per_week=5,
    )


def test_a_race_plan_tapers():
    plan = race_plan()
    weeks = plan["weeks_plan"]

    assert weeks[-1]["type"] == "taper"
    assert weeks[-2]["type"] == "taper"
    assert weeks[-1]["volume_min"] < weeks[-2]["volume_min"] < weeks[-3]["volume_min"]


def test_the_taper_uses_the_configured_factors():
    plan = race_plan()
    weeks = plan["weeks_plan"]
    base = weeks[-3]["volume_min"]

    assert weeks[-2]["volume_min"] / base == pytest.approx(
        PLAN_TAPER_FACTORS[0], rel=0.02
    )
    # The race week is the configured factor minus the dropped long run and
    # the quality session in the final days: about 0.30 of the peak, not 0.55.
    race_week = weeks[-1]
    remaining = sum(s.get("duration_min") or 0 for s in race_week["sessions"])
    assert race_week["volume_min"] == remaining
    assert remaining / base == pytest.approx(0.30, abs=0.03)


def test_a_volume_plan_has_no_taper():
    plan = make_plan()

    assert all(week["type"] != "taper" for week in plan["weeks_plan"])


def test_taper_keeps_the_quality_sessions():
    plan = race_plan()
    types = {session["type"] for session in plan["weeks_plan"][-1]["sessions"]}

    assert "intervals" in types or "tempo" in types


# ---------------------------------------------------------------------------
# Planned running days
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("sessions", [3, 4, 5, 6])
def test_planned_runs_never_land_on_the_rest_day(sessions):
    plan = make_plan(sessions_per_week=sessions)

    for week in plan["weeks_plan"]:
        offsets = [session["day_offset"] for session in week["sessions"]]
        assert 0 not in offsets
        assert len(offsets) == len(set(offsets))
        assert all(session.get("date") for session in week["sessions"])


def test_the_long_run_is_on_sunday():
    plan = make_plan(sessions_per_week=5)

    for week in plan["weeks_plan"]:
        long_run = next(s for s in week["sessions"] if s["type"] == "long_run")
        assert long_run["day_offset"] == 6


def test_hard_sessions_are_on_different_days():
    plan = make_plan(sessions_per_week=6)

    for week in plan["weeks_plan"]:
        days = {s["type"]: s["day_offset"] for s in week["sessions"]}
        assert days["tempo"] != days["intervals"]


def test_planned_dates_advance_one_week():
    plan = make_plan(sessions_per_week=4)
    first = plan["weeks_plan"][0]["sessions"][0]["date"]
    second = plan["weeks_plan"][1]["sessions"][0]["date"]

    delta = date.fromisoformat(second) - date.fromisoformat(first)
    assert delta.days == 7


def test_planned_runs_start_at_the_plan_start_date():
    plan = make_plan(sessions_per_week=4)
    first_day = min(s["date"] for s in plan["weeks_plan"][0]["sessions"])

    assert first_day >= plan["start_date"]
    assert (
        date.fromisoformat(first_day) - date.fromisoformat(plan["start_date"])
    ).days <= 6


# ---------------------------------------------------------------------------
# Race prediction validity
# ---------------------------------------------------------------------------
def test_the_seed_prefers_a_performance_in_the_fitted_range():
    short = make_activity(
        make_points([(120, speed_for_pace(180))]), activity_id="short"
    )
    proper = make_activity(
        make_points([(1250, speed_for_pace(240))]), activity_id="proper"
    )

    result = coaching.vo2max_and_predictions([short, proper])

    assert result["seed"] is not None
    assert result["seed"]["distance_m"] >= 5000


def test_extrapolated_predictions_are_flagged():
    activity = make_activity(
        make_points([(1250, speed_for_pace(240))]), activity_id="five-k"
    )

    result = coaching.vo2max_and_predictions([activity])
    by_label = {p["label"]: p for p in result["predictions"]}

    ten_k = next(p for label, p in by_label.items() if "10" in label)
    marathon = next(p for label, p in by_label.items() if "arathon" in label)
    assert ten_k["reliable"] is True
    assert marathon["reliable"] is False
    assert marathon["extrapolation"] > 4


def test_short_predictions_are_flagged_too():
    activity = make_activity(
        make_points([(1250, speed_for_pace(240))]), activity_id="five-k"
    )

    result = coaching.vo2max_and_predictions([activity])
    four_hundred = next(p for p in result["predictions"] if p["distance_m"] == 400)

    assert four_hundred["reliable"] is False


def test_plan_weeks_are_anchored_to_monday():
    # A Sunday start must not shift the weekday semantics: day 0 stays Monday.
    plan = coaching.generate_plan(
        [], weekly_target_s=36000, start_date="2026-10-25", sessions_per_week=4
    )
    anchor = date.fromisoformat(plan["week_anchor"])

    assert anchor.weekday() == 0
    long_run = next(
        s for s in plan["weeks_plan"][0]["sessions"] if s["type"] == "long_run"
    )
    assert date.fromisoformat(long_run["date"]).weekday() == 6
    for support in plan["support_sessions"]:
        assert support["date"] >= plan["week_anchor"]


# ---------------------------------------------------------------------------
# Long run vs easy runs (issue #15)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("volume", [120, 180, 300, 420])
@pytest.mark.parametrize("sessions", [3, 4, 5, 6])
def test_long_run_is_at_least_20pct_longer_than_each_easy_run(volume, sessions):
    week = coaching._build_week(0, float(volume), sessions, week_type="build")
    by_type = {}
    for session in week["sessions"]:
        by_type.setdefault(session["type"], []).append(session["duration_min"])
    long_min = by_type["long_run"][0]
    for easy_min in by_type.get("easy", []):
        assert long_min >= easy_min * 1.20 - 1e-6, (volume, sessions, by_type)


@pytest.mark.parametrize("volume", [120, 180, 300, 420])
@pytest.mark.parametrize("sessions", [3, 4, 5, 6])
def test_week_sessions_sum_to_the_weekly_volume(volume, sessions):
    week = coaching._build_week(0, float(volume), sessions, week_type="build")
    total = sum(session["duration_min"] for session in week["sessions"])

    assert abs(total - volume) <= sessions  # within 1 minute per session


@pytest.mark.parametrize("volume", [120, 180, 300, 420])
@pytest.mark.parametrize("sessions", [3, 4, 5, 6])
def test_build_week_keeps_the_80_20_split(volume, sessions):
    week = coaching._build_week(0, float(volume), sessions, week_type="build")
    durations = {}
    for session in week["sessions"]:
        durations[session["type"]] = (
            durations.get(session["type"], 0) + session["duration_min"]
        )
    total = sum(durations.values())
    hard = durations.get("tempo", 0) + durations.get("intervals", 0)
    hard_pct = 100.0 * hard / total

    assert hard_pct == pytest.approx(20.0, abs=2.0)


# ---------------------------------------------------------------------------
# Race-day calendar and race week (issue #13)
# ---------------------------------------------------------------------------
START = "2026-12-22"  # Tuesday


def race_plan_for(goal_date: str, goal_distance_m: float = 21097.5, sessions: int = 4):
    return coaching.generate_plan(
        [],
        goal_distance_m=goal_distance_m,
        goal_date=goal_date,
        start_date=START,
        sessions_per_week=sessions,
    )


@pytest.mark.parametrize(
    "goal_date, goal_distance_m, expected_start",
    [
        ("2027-02-28", 21097.5, "2026-12-22"),  # half, Sunday
        ("2027-01-30", 21097.5, "2026-12-22"),  # half, Saturday
        ("2027-01-03", 10000.0, "2026-12-22"),  # 10 km, Sunday, 1 week
        ("2027-10-03", 42195.0, "2027-04-19"),  # marathon, capped to 24 weeks
    ],
)
def test_last_item_is_the_race_on_race_day_and_nothing_comes_after(
    goal_date, goal_distance_m, expected_start
):
    plan = race_plan_for(goal_date, goal_distance_m)
    race_day = date.fromisoformat(goal_date)

    last_week = plan["weeks_plan"][-1]
    assert last_week["type"] == "taper"
    assert last_week["sessions"][-1]["type"] == "race"
    assert last_week["sessions"][-1]["date"] == goal_date
    assert last_week["volume_min"] >= 0
    assert not any(s["type"] == "long_run" for s in last_week["sessions"])
    assert plan["start_date"] == expected_start
    if goal_date == "2027-10-03":
        assert plan["weeks"] == 24
        assert plan["weeks_plan"][-1]["sessions"][-1]["date"] == "2027-10-03"
        assert any(note["code"] == "starts_on" for note in plan["notes"])
    # Nothing planned after race day, sessions or support.
    for week in plan["weeks_plan"]:
        for session in week["sessions"]:
            assert date.fromisoformat(session["date"]) <= race_day
    for support in plan["support_sessions"]:
        assert date.fromisoformat(support["date"]) < race_day


@pytest.mark.parametrize(
    "goal_date, goal_distance_m",
    [("2026-12-25", 10000.0), ("2026-11-01", 10000.0)],
)
def test_a_past_or_too_close_race_is_refused(goal_date, goal_distance_m):
    with pytest.raises(coaching.PlanTooCloseError) as exc:
        race_plan_for(goal_date, goal_distance_m)

    assert exc.value.earliest == date(2026, 12, 28)


def test_the_last_taper_week_has_no_long_run_and_drops_quality_near_the_race():
    plan = race_plan_for("2027-02-28", 21097.5, sessions=5)
    race_week = plan["weeks_plan"][-1]
    types = [session["type"] for session in race_week["sessions"]]

    assert "long_run" not in types
    assert types[-1] == "race"
    # No tempo or intervals in the 3 days before 2027-02-28.
    for session in race_week["sessions"][:-1]:
        if session["type"] in {"tempo", "intervals"}:
            assert date.fromisoformat(session["date"]) < date(2027, 2, 28) - timedelta(
                days=3
            )


def test_an_unusual_goal_distance_is_labelled_in_km():
    plan = race_plan_for("2027-02-28", 15000.0)

    assert "15 km" in plan["goal_description"]


def test_race_plan_api_refuses_too_close_in_english_and_french(local_mode):
    for lang, expected in (
        ("en", "The race is too close for a plan: pick a date from"),
        ("fr", "La course est trop proche pour un plan : choisis une date à partir du"),
    ):
        response = request(
            "POST",
            "/api/coaching/plans",
            query={"lang": lang},
            headers={"Content-Type": "application/json"},
            body=json.dumps(
                {
                    "goal_distance_m": 10000,
                    "goal_date": "2026-11-01",
                    "sessions_per_week": 4,
                }
            ).encode("utf-8"),
        )

        assert response.status_code == 400, response.text
        assert expected in response.json()["detail"]


def test_race_plan_api_labels_a_15_km_goal(local_mode):
    response = request(
        "POST",
        "/api/coaching/plans",
        headers={"Content-Type": "application/json"},
        body=json.dumps(
            {
                "goal_distance_m": 15000,
                "goal_date": "2027-02-28",
                "start_date": "2026-12-22",
                "sessions_per_week": 4,
            }
        ).encode("utf-8"),
    )

    assert response.status_code == 200, response.text
    assert "15 km" in response.json()["goal_description"]
    assert response.json()["weeks_plan"][-1]["sessions"][-1]["type"] == "race"


# ---------------------------------------------------------------------------
# Starting volume from recent training (issue #14)
# ---------------------------------------------------------------------------
PLAN_TODAY = date(2026, 12, 22)


@pytest.fixture
def plan_clock(monkeypatch):
    monkeypatch.setattr(coaching, "local_today", lambda: PLAN_TODAY)


def recent_runs(weekly_min: float):
    """28 daily runs averaging ``weekly_min`` minutes per week."""
    per_day_s = weekly_min * 60.0 / 7.0
    return [
        daily_activity(
            at(PLAN_TODAY - timedelta(days=n)),
            duration_s=per_day_s,
            step_s=60.0,
            activity_id=f"recent-{n}",
        )
        for n in range(28)
    ]


def test_week_one_starts_from_a_70_minute_runner_not_the_race_floor(plan_clock):
    plan = coaching.generate_plan(
        recent_runs(70),
        goal_distance_m=21097.5,
        goal_date="2027-02-28",
        start_date="2026-12-22",
        sessions_per_week=4,
    )

    assert plan["weeks_plan"][0]["volume_min"] <= 75
    assert plan["weeks_plan"][0]["volume_min"] == 70
    assert plan["peak_weekly_min"] == 113
    note = next(n for n in plan["notes"] if n["code"] == "volume_not_reached")
    assert note["peak"] == 113
    assert note["usual"] == round(coaching._race_weekly_min(21097.5))
    assert not any(n["code"] == "no_history" for n in plan["notes"])


def test_marathon_with_70_minute_runner_notes_the_unreached_volume(plan_clock):
    plan = coaching.generate_plan(
        recent_runs(70),
        goal_distance_m=42195,
        goal_date="2027-04-11",
        start_date="2026-12-22",
        sessions_per_week=4,
    )

    assert plan["weeks_plan"][0]["volume_min"] <= 75
    assert plan["peak_weekly_min"] == 165
    note = next(n for n in plan["notes"] if n["code"] == "volume_not_reached")
    assert note["peak"] == 165
    assert note["usual"] == round(coaching._race_weekly_min(42195))


def test_ramp_never_grows_more_than_progression_between_build_weeks(plan_clock):
    for goal_date, distance in (("2027-02-28", 21097.5), ("2027-04-11", 42195)):
        plan = coaching.generate_plan(
            recent_runs(70),
            goal_distance_m=distance,
            goal_date=goal_date,
            start_date="2026-12-22",
            sessions_per_week=4,
        )
        builds = [w for w in plan["weeks_plan"] if w["type"] == "build"]
        for previous, current in zip(builds, builds[1:]):
            assert (
                current["volume_min"] <= previous["volume_min"] * PLAN_PROGRESSION + 1
            )


def test_a_400_minute_runner_does_not_start_above_their_current_volume(plan_clock):
    plan = coaching.generate_plan(
        recent_runs(400),
        goal_distance_m=42195,
        goal_date="2027-04-11",
        start_date="2026-12-22",
        sessions_per_week=4,
    )

    assert plan["weeks_plan"][0]["volume_min"] <= 400


def test_no_recent_run_keeps_todays_volumes_and_adds_a_note(plan_clock):
    plan = coaching.generate_plan(
        [],
        goal_distance_m=21097.5,
        goal_date="2027-02-28",
        start_date="2026-12-22",
        sessions_per_week=4,
    )

    # 60% of the half-marathon weekly floor (360 min) as before this change.
    assert plan["weeks_plan"][0]["volume_min"] == 216
    assert [note["code"] for note in plan["notes"]] == ["no_history"]


def test_weekly_target_plans_are_unchanged(plan_clock):
    plan = coaching.generate_plan(
        recent_runs(70),
        weekly_target_s=36000,
        start_date="2026-12-22",
        sessions_per_week=4,
    )

    assert plan["weeks_plan"][0]["volume_min"] == 360
    assert plan["peak_weekly_min"] == 600
    assert plan["notes"] == []


# ---------------------------------------------------------------------------
# Optional profile fields (issue #19)
# ---------------------------------------------------------------------------
def test_snapshot_degrades_without_height_or_birth_date():
    snapshot = coaching.build_snapshot(
        [],
        {},
        {"name": "Alice"},
        [{"date": "2026-03-01", "weight_kg": 70.0}],
        [],
        [],
        {},
    )

    assert snapshot["athlete"]["age"] is None
    assert snapshot["athlete"]["height_cm"] is None
    assert snapshot["athlete"]["bmi"] is None
    assert coaching.max_hr_for_profile({"name": "Alice"}) == 185.0
