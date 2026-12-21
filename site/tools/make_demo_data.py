"""Generate a deterministic synthetic GPX training history for the demo screenshots.

Usage:
    python site/tools/make_demo_data.py OUTPUT_DIR [--seed 20261219]

Writes ten weeks of running (4-5 sessions a week: easy, long, recovery, tempo
and interval runs) ending on 2026-12-19 as GPX 1.1 files into OUTPUT_DIR.
Point OUTPUT_DIR at a temporary copy's ``data/running/`` folder; never at the
real ``data/`` folder of a working install.

Everything is procedural: routes are invented loops near Rennes, France
(48.10 N, 1.70 W), times of day, paces and elevation profiles are generated
from the seed. No real activity file, route or personal place is read or
reproduced. The generator is stdlib-only and the fixed seed makes the output
byte-identical across runs.
"""

from __future__ import annotations

import argparse
import math
import random
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

# Invented area south-west of Rennes (latitude, longitude).
CENTER_LAT = 48.1050
CENTER_LON = -1.7050
METERS_PER_DEG_LAT = 111_320.0
METERS_PER_DEG_LON = METERS_PER_DEG_LAT * math.cos(math.radians(CENTER_LAT))

END_DATE = date(2026, 12, 19)
START_DATE = date(2026, 10, 12)  # a Monday, ten weeks before END_DATE
STEP_SECONDS = 10
# Europe/Paris offset: CEST (UTC+2) until the last Sunday of October, CET after.
DST_END = date(2026, 10, 25)

# Pace ranges in seconds per kilometre.
PACE_EASY = (340, 370)  # 5:40 - 6:10 /km
PACE_RECOVERY = (395, 415)  # 6:35 - 6:55 /km (Z1)
PACE_LONG = (345, 380)  # 5:45 - 6:20 /km
PACE_TEMPO = (289, 300)  # 4:49 - 5:00 /km
PACE_INTERVAL = (242, 252)  # 4:02 - 4:12 /km

# Weekday numbers (Monday = 0).
TUE, WED, THU, FRI, SAT, SUN = 1, 2, 3, 4, 5, 6


def _utc_offset_hours(day: date) -> int:
    return 2 if day < DST_END else 1


def _start_utc(day: date, local: time) -> datetime:
    offset = _utc_offset_hours(day)
    naive = datetime.combine(day, local)
    return (naive - timedelta(hours=offset)).replace(tzinfo=timezone.utc)


def _gpx_time(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------
# Route geometry
# ---------------------------------------------------------------------------
class LoopRoute:
    """A closed, star-shaped loop around the invented centre, scaled to a length."""

    def __init__(self, rng: random.Random, loop_length_m: float):
        self.loop_length = loop_length_m
        # A few harmonics keep the loop free of self-intersections (r > 0).
        a1, a2, a3 = (
            rng.uniform(0.05, 0.12),
            rng.uniform(0.03, 0.07),
            rng.uniform(0.01, 0.04),
        )
        p1, p2, p3 = rng.uniform(0, 6.28), rng.uniform(0, 6.28), rng.uniform(0, 6.28)
        aspect = rng.uniform(0.78, 1.0)
        radius = rng.uniform(500.0, 950.0)
        rotation = rng.uniform(0, 6.28)
        self.center_lat = CENTER_LAT + rng.uniform(-0.018, 0.018)
        self.center_lon = CENTER_LON + rng.uniform(-0.025, 0.025)

        raw: list[tuple[float, float]] = []
        count = 240
        for k in range(count):
            theta = 2.0 * math.pi * k / count
            r = radius * (
                1.0
                + a1 * math.sin(2 * theta + p1)
                + a2 * math.sin(3 * theta + p2)
                + a3 * math.sin(5 * theta + p3)
            )
            east, north = r * math.cos(theta), r * math.sin(theta) * aspect
            east, north = (
                east * math.cos(rotation) - north * math.sin(rotation),
                east * math.sin(rotation) + north * math.cos(rotation),
            )
            raw.append((east, north))

        # Perimeter of the raw polygon, then uniform scale so it matches the target.
        perimeter = 0.0
        for i in range(count):
            x1, y1 = raw[i]
            x2, y2 = raw[(i + 1) % count]
            perimeter += math.hypot(x2 - x1, y2 - y1)
        scale = loop_length_m / perimeter
        self.vertices = [(x * scale, y * scale) for x, y in raw]
        self.cumulative = [0.0]
        for i in range(count):
            x1, y1 = self.vertices[i]
            x2, y2 = self.vertices[(i + 1) % count]
            self.cumulative.append(self.cumulative[-1] + math.hypot(x2 - x1, y2 - y1))

    def position(self, distance_m: float) -> tuple[float, float]:
        """Latitude/longitude at `distance_m` along the loop (wraps around)."""
        s = distance_m % self.loop_length
        count = len(self.vertices)
        # Binary search for the segment containing s.
        lo, hi = 0, count
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if self.cumulative[mid] <= s:
                lo = mid
            else:
                hi = mid
        x1, y1 = self.vertices[lo]
        x2, y2 = self.vertices[(lo + 1) % count]
        seg = self.cumulative[lo + 1] - self.cumulative[lo]
        f = (s - self.cumulative[lo]) / seg if seg > 0 else 0.0
        east = x1 + (x2 - x1) * f
        north = y1 + (y2 - y1) * f
        lat = self.center_lat + north / METERS_PER_DEG_LAT
        lon = self.center_lon + east / METERS_PER_DEG_LON
        return lat, lon


def _build_hills(
    total_distance_m: float, rng: random.Random
) -> list[tuple[float, float, float, float]]:
    """Return (start_m, climb_m, descent_m, height_m) bumps along the route.

    Short 4-5% hills spread over the run: light elevation (roughly 25-70 m of
    climb) that the app's 1 m elevation-gain threshold still registers, and
    that stays plausible for the Rennes outskirts.
    """
    total_km = total_distance_m / 1000.0
    target_gain = rng.uniform(24.0, 36.0) + total_km * rng.uniform(1.8, 2.5)
    hill_count = max(1, round(total_distance_m / 2800.0))
    # The app smooths altitude over five samples, which shaves the peaks: aim a
    # little higher than the target gain.
    per_hill = target_gain * 1.12 / hill_count
    hills: list[tuple[float, float, float, float]] = []
    slot = total_distance_m / hill_count
    for i in range(hill_count):
        height = per_hill * rng.uniform(0.85, 1.15)
        grade = rng.uniform(0.045, 0.055)
        climb = height / grade
        descent = climb * rng.uniform(0.85, 1.15)
        # Centre the hill in its slot so hills never overlap.
        pos = i * slot + (slot - (climb + descent)) / 2.0 + rng.uniform(-30.0, 30.0)
        pos = max(80.0, pos)
        hills.append((pos, climb, descent, height))
    return hills


def _elevation_m(
    distance_m: float,
    base: float,
    hills: list[tuple[float, float, float, float]],
) -> float:
    """Piecewise-linear rolling terrain: short climbs and descents between flats."""
    ele = base
    for start, climb, descent, height in hills:
        if distance_m < start:
            break
        if distance_m < start + climb:
            ele += height * (distance_m - start) / climb
        elif distance_m < start + climb + descent:
            ele += height * (1.0 - (distance_m - start - climb) / descent)
    return ele


# ---------------------------------------------------------------------------
# Session plans
# ---------------------------------------------------------------------------
def _segments(
    kind: str, rng: random.Random, week_index: int
) -> list[tuple[float, float]]:
    """Return (distance_m, pace_s_per_km) blocks for a session."""
    progress = week_index / 9.0  # gradual build over the ten weeks

    def pace(lo: float, hi: float) -> float:
        return rng.uniform(lo, hi)

    if kind == "easy":
        dist = (8500.0 + 2500.0 * progress) * rng.uniform(0.92, 1.08)
        return [(dist, pace(*PACE_EASY))]

    if kind == "recovery":
        dist = rng.uniform(6000.0, 7000.0)
        return [(dist, pace(*PACE_RECOVERY))]

    if kind == "long":
        dist = (14000.0 + 5000.0 * progress) * rng.uniform(0.94, 1.06)
        return [(dist, pace(*PACE_LONG))]

    if kind == "tempo":
        warm = rng.uniform(1800.0, 2200.0)
        tempo = (4000.0 + 1500.0 * progress) * rng.uniform(0.92, 1.05)
        cool = rng.uniform(1500.0, 1900.0)
        return [
            (warm, pace(*PACE_EASY)),
            (tempo, pace(*PACE_TEMPO)),
            (cool, pace(*PACE_EASY)),
        ]

    # intervals: warm-up, N x 1000 m at interval pace with 400 m jog, cool-down
    reps = 6 if week_index >= 2 else 5
    blocks: list[tuple[float, float]] = [
        (rng.uniform(1800.0, 2200.0), pace(*PACE_EASY))
    ]
    for _ in range(reps):
        blocks.append((1000.0, pace(*PACE_INTERVAL)))
        blocks.append((400.0, pace(372.0, 386.0)))
    blocks.append((rng.uniform(1400.0, 1800.0), pace(*PACE_EASY)))
    return blocks


def _session_label(kind: str, rng: random.Random) -> str:
    labels = {
        "easy": ["Morning easy run", "Easy run", "Aerobic easy run"],
        "recovery": ["Recovery run", "Easy shakeout", "Recovery jog"],
        "long": ["Sunday long run", "Long run", "Weekend long run"],
        "tempo": ["Tempo run", "Threshold tempo", "Tempo effort"],
        "intervals": ["Interval session", "Track intervals", "1000 m repeats"],
    }
    return rng.choice(labels[kind])


def _session_time(kind: str, rng: random.Random) -> time:
    if kind == "long":
        return (
            time(8, rng.randint(45, 59))
            if rng.random() < 0.5
            else time(8, rng.randint(30, 44))
        )
    if kind == "recovery":
        return time(8, rng.randint(30, 50))
    if kind == "intervals":
        return (
            time(7, rng.randint(5, 25))
            if rng.random() < 0.6
            else time(18, rng.randint(15, 35))
        )
    if kind == "tempo":
        return (
            time(18, rng.randint(15, 35))
            if rng.random() < 0.55
            else time(7, rng.randint(10, 30))
        )
    return (
        time(7, rng.randint(5, 30))
        if rng.random() < 0.6
        else time(18, rng.randint(15, 40))
    )


def _write_gpx(
    path: Path,
    name: str,
    start: datetime,
    route: LoopRoute,
    blocks: list[tuple[float, float]],
    rng: random.Random,
) -> tuple[float, float, int, float]:
    """Write one GPX file; return (distance_m, moving_s, points, elevation_gain_m)."""
    total_distance = sum(d for d, _ in blocks)

    base_ele = rng.uniform(32.0, 48.0)
    hills = _build_hills(total_distance, rng)
    phase = rng.uniform(0, 6.28)
    # Small sinusoidal pace drift so splits are not perfectly flat, kept inside
    # the intended zone: easy runs must stay slower than 330 s/km.
    drift_amp = 0.012

    points: list[tuple[float, float, float, datetime, float]] = []
    s = 0.0
    t = 0.0
    block_idx = 0
    block_end = blocks[0][0]
    while s <= total_distance + 1e-6:
        while block_idx < len(blocks) - 1 and s >= block_end:
            block_idx += 1
            block_end += blocks[block_idx][0]
        block_pace = blocks[block_idx][1]
        # Gentle drift, bounded so it never crosses the pace-zone boundary.
        drift = 1.0 + drift_amp * math.sin(2.0 * math.pi * s / 1800.0 + phase)
        pace = block_pace * drift
        lat, lon = route.position(s)
        ele = _elevation_m(s, base_ele, hills)
        # GPS altitude noise is filtered by the app's smoothing window.
        ele += rng.uniform(-0.15, 0.15)
        speed = 1000.0 / pace
        stamp = start + timedelta(seconds=round(t))
        points.append((lat, lon, round(ele, 2), stamp, round(speed, 2)))
        s += speed * STEP_SECONDS
        t += STEP_SECONDS

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<gpx version="1.1" creator="make_demo_data.py" '
        'xmlns="http://www.topografix.com/GPX/1/1">',
        "  <metadata>",
        f"    <name>{name}</name>",
        "  </metadata>",
        "  <trk>",
        f"    <name>{name}</name>",
        "    <type>running</type>",
        "    <trkseg>",
    ]
    for lat, lon, ele, stamp, speed in points:
        lines.append(
            f'      <trkpt lat="{lat:.6f}" lon="{lon:.6f}">'
            f"<ele>{ele:.2f}</ele>"
            f"<time>{_gpx_time(stamp)}</time>"
            f"<extensions><speed>{speed:.2f}</speed></extensions>"
            "</trkpt>"
        )
    lines += ["    </trkseg>", "  </trk>", "</gpx>", ""]
    path.write_text("\n".join(lines), encoding="utf-8")

    # Elevation gain on the same 5-point smoothing the app applies, for the summary.
    raw_ele = [p[2] for p in points]
    smoothed = []
    for i in range(len(raw_ele)):
        lo, hi = max(0, i - 2), min(len(raw_ele), i + 3)
        smoothed.append(sum(raw_ele[lo:hi]) / (hi - lo))
    gain = sum(
        max(0.0, smoothed[i] - smoothed[i - 1])
        for i in range(1, len(smoothed))
        if abs(smoothed[i] - smoothed[i - 1]) >= 1.0
    )
    return total_distance, t, len(points), gain


def _week_plan(week_index: int) -> list[tuple[int, str]]:
    """Sessions of one week. Even weeks have 4 runs, odd weeks have 5."""
    if week_index % 2 == 0:
        return [(TUE, "easy"), (THU, "tempo"), (SAT, "recovery"), (SUN, "long")]
    return [
        (TUE, "easy"),
        (WED, "intervals"),
        (FRI, "tempo"),
        (SAT, "recovery"),
        (SUN, "long"),
    ]


def generate(output_dir: Path, seed: int = 20261219) -> dict:
    """Write all GPX files into `output_dir` and return a summary dict."""
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    sessions: list[dict] = []

    monday = START_DATE
    while monday <= END_DATE:
        week_index = (monday - START_DATE).days // 7
        for weekday, kind in _week_plan(week_index):
            day = monday + timedelta(days=weekday)
            if day > END_DATE:
                continue
            start = _start_utc(day, _session_time(kind, rng))
            blocks = _segments(kind, rng, week_index)
            total_distance = sum(d for d, _ in blocks)
            loop_length = (
                total_distance if total_distance <= 12000.0 else total_distance / 2.0
            )
            route = LoopRoute(rng, loop_length)
            name = _session_label(kind, rng)
            filename = f"{day.isoformat()}-{kind}-run.gpx"
            distance_m, moving_s, point_count, gain = _write_gpx(
                output_dir / filename, name, start, route, blocks, rng
            )
            sessions.append(
                {
                    "file": filename,
                    "kind": kind,
                    "date": day.isoformat(),
                    "distance_km": round(distance_m / 1000.0, 2),
                    "moving_s": round(moving_s, 1),
                    "pace_s_per_km": round(moving_s / (distance_m / 1000.0), 1),
                    "elevation_gain_m": round(gain, 1),
                    "points": point_count,
                }
            )
        monday += timedelta(days=7)

    total_km = sum(s["distance_km"] for s in sessions)
    total_s = sum(s["moving_s"] for s in sessions)
    kinds: dict[str, int] = {}
    for s in sessions:
        kinds[s["kind"]] = kinds.get(s["kind"], 0) + 1
    return {
        "count": len(sessions),
        "total_km": round(total_km, 1),
        "total_hours": round(total_s / 3600.0, 1),
        "start": sessions[0]["date"],
        "end": sessions[-1]["date"],
        "kinds": kinds,
        "sessions": sessions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "output_dir", type=Path, help="Folder to write the GPX files into"
    )
    parser.add_argument(
        "--seed", type=int, default=20261219, help="Random seed (default: 20261219)"
    )
    args = parser.parse_args()
    summary = generate(args.output_dir, args.seed)
    print(
        f"Wrote {summary['count']} runs ({summary['total_km']} km, "
        f"{summary['total_hours']} h) from {summary['start']} to {summary['end']} "
        f"into {args.output_dir}"
    )
    print(
        "Sessions: "
        + ", ".join(f"{k}={v}" for k, v in sorted(summary["kinds"].items()))
    )


if __name__ == "__main__":
    main()
