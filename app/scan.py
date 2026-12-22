"""Read-only scanning of a workspace's running files (ADR-0014).

Extracted from the owner's rescan so that the coach roster can parse an
athlete's files without side effects. Nothing here writes a file, a database
row or a cache entry: connector imports, the auto-shoe rule and the parsed
activity cache stay in ``app.main._rescan``, which calls this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timezone
from pathlib import Path

from . import activity as activity_mod
from .activity import is_running
from .parsers import SUPPORTED_EXTENSIONS, Activity, parse_file
from .tenancy import Workspace


def iter_running_files(workspace: Workspace) -> list[Path]:
    """Running files from the workspace's running folder (and its data root)."""
    files = []
    for directory in (workspace.running_dir, workspace.root / "data"):
        if not directory.exists():
            continue
        for ext in SUPPORTED_EXTENSIONS:
            files.extend(directory.glob("*" + ext))
    return sorted(
        {p.resolve() for p in files if p.is_file()},
        key=lambda p: (p.parent.name, p.name),
    )


def fingerprint_activity(act: Activity) -> tuple:
    """Fingerprint used to dedupe the same run imported from multiple sources.

    Keyed on the first/last GPS timestamps (points with coordinates — stable
    across formats) plus a coarse distance bucket. Moving time and the raw
    start/end (which can include no-coordinate markers) are intentionally
    avoided.
    """
    stats = activity_mod.compute_stats(act)
    times = [
        p.time
        for p in act.points
        if p.lat is not None and p.lon is not None and p.time is not None
    ]

    def stamp(t):
        return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") if t else None

    return (
        stamp(times[0]) if times else None,
        stamp(times[-1]) if times else None,
        round(stats["distance_m"] / 200.0),  # ~200 m buckets
    )


def parse_activities(path: Path) -> list[Activity]:
    """All activities a single source file yields.

    The current parsers return one activity per file; the list shape lets a
    caller detect a file that holds several without changing each parser, and
    keeps deletion from removing siblings the athlete did not select.
    """
    act = parse_file(path)
    if act is None or not act.points:
        return []
    return [act]


@dataclass
class WorkspaceScan:
    """Parsed activities plus where each one came from."""

    activities: dict[str, Activity]
    sources: dict[str, Path]
    file_activity_counts: dict[Path, int]


def _quality(act: Activity) -> int:
    """Richness score used to keep the best copy of a duplicated run."""
    score = len(act.points)
    score += len(act.segments) * 1000
    if any(p.hr is not None for p in act.points):
        score += 500
    if any(p.cadence is not None for p in act.points):
        score += 200
    return score


def scan_workspace(workspace: Workspace) -> WorkspaceScan:
    """Parse and dedupe a workspace's running files, keeping source paths."""
    pairs: list[tuple[Activity, Path]] = []
    file_activity_counts: dict[Path, int] = {}
    for path in iter_running_files(workspace):
        parsed = parse_activities(path)
        file_activity_counts[path] = len(parsed)
        for act in parsed:
            pairs.append((act, path))

    # Dedupe by fingerprint, keeping the richest copy of each run.
    best: dict[tuple, tuple[Activity, Path]] = {}
    for act, path in pairs:
        # A non-running file must never collapse into a running one with the
        # same fingerprint (or replace it as the richer copy).
        key = (fingerprint_activity(act), is_running(act))
        prev = best.get(key)
        if prev is None or _quality(act) > _quality(prev[0]):
            best[key] = (act, path)
    activities = {act.id: act for act, _path in best.values()}
    sources = {act.id: path for act, path in best.values()}
    return WorkspaceScan(
        activities=activities,
        sources=sources,
        file_activity_counts=file_activity_counts,
    )


def scan_activities(workspace: Workspace) -> dict[str, Activity]:
    """Parse and dedupe a workspace's running files, read-only.

    Returns the parsed activities keyed by content id. No store, no connector
    import, no auto-shoe rule and no cache write: the owner's rescan and the
    coach roster both call this, and only the owner's path adds its side
    effects afterwards.
    """
    return scan_workspace(workspace).activities
