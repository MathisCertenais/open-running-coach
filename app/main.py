"""FastAPI entry point — exposes the running dashboard and its analyses."""

from __future__ import annotations

import hashlib
import logging
import math
import re
import tempfile
import threading
import time
import zipfile
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.background import BackgroundTask

from . import activity as activity_mod
from . import analysis, coach_llm, coaching, injuries, pacing
from . import cache as cache_mod
from . import connectors as connectors_mod
from . import exercises as exercises_mod
from . import privacy as privacy_mod
from . import report as report_mod
from . import roster as roster_mod
from . import scan as scan_mod
from . import sharing as sharing_mod
from . import uploads as uploads_mod
from .config import (
    DATA_WATCH_SECONDS,
    FEEDBACK_COMPLETION,
    FEEDBACK_CONDITIONS,
    FEEDBACK_PAIN_LOCATIONS,
    FEEDBACK_PAIN_SIDES,
    FEEDBACK_PAIN_TIMINGS,
    FEEDBACK_PAIN_TRENDS,
    FEEDBACK_SESSION_TYPES,
    FEEDBACK_SURFACES,
    IDENTITY_HEADER,
    NUTRITION_ENERGY_MAX,
    NUTRITION_ENERGY_MIN,
    NUTRITION_HYDRATION_MAX_L,
    PLAN_DEFAULT_SESSIONS,
    PRIVACY_NOTICE_PATH,
    ROUTE_PREVIEW_MAX_POINTS,
    SESSION_BODY_AREAS,
    SESSION_KINDS,
    SESSION_STATUS,
    STATIC_DIR,
    STATIC_SHELL_FILES,
    STATIC_VERSION_LENGTH,
    SUPPLEMENT_FREQUENCIES,
    UPLOAD_MAX_BYTES,
    WGER_TOKEN_ENV,
    is_server_mode,
    llm_allowed_for,
)
from .connectors import wger_api
from .dates import local_date, local_today
from .parsers import Activity
from .tenancy import (
    Workspace,
    current_identity,
    current_workspace,
    delete_workspace,
    get_store,
    local_workspace,
    reset_current_identity,
    reset_current_workspace,
    set_current_identity,
    set_current_workspace,
    store_for,
    workspace_for,
    workspace_id,
)

logger = logging.getLogger("coach")

# Routes that need per-user secrets or outbound calls are not offered in server
# mode (ADR-0010, "Disabled in server mode"). Matching the path here keeps the
# gating in one place instead of decorating every handler. The API docs belong
# to the same list: the schema describes routes a hosted visitor cannot use,
# and is not even built in that mode.
#
# Exception (ADR-0015): the coach chat routes are opened per identity when the
# address is in the admin allow-list (COACH_LLM_EMAILS), pointing at the one
# local model configured by the administrator. The model registry and wger
# stay closed: they write .env and accept per-user secrets.
_SERVER_DISABLED_PATHS = frozenset({"/docs", "/redoc", "/openapi.json"})
_SERVER_DISABLED_PREFIXES = ("/api/coaching/models", "/api/wger/")
_SERVER_COACH_PATHS = frozenset(
    {
        "/api/coaching/chat",
        "/api/coaching/chat/status",
        "/api/coaching/review",
    }
)

# Account routes describe a hosted identity: they do not exist for the
# single-user local app. Coach roster sharing does the same (ADR-0014).
_LOCAL_DISABLED_PREFIXES = ("/api/account", "/api/sharing", "/api/roster")

# Which workspace folder an upload category writes to.
_UPLOAD_DIRECTORY_FIELDS = {
    "running": "running_dir",
    "nutrition": "nutrition_dir",
    "workout": "workout_dir",
}


def _watch_data_folder() -> None:
    """Rescan in the background when files appear in data/.

    Makes an auto-exporting recorder (OpenTracks can export after every
    recording) land in the app without anyone pressing reload. Runs in local
    mode only: server mode scans a workspace on first access and after an
    upload instead of re-reading every user's folder every tick (ADR-0010).
    """
    token = set_current_workspace(local_workspace())
    workspace = current_workspace()
    try:
        while True:
            time.sleep(DATA_WATCH_SECONDS)
            try:
                with _lock:
                    if _signatures.get(workspace.id) != _data_signature(workspace):
                        _rescan()
                        logger.info("data folder changed: rescan complete")
            except Exception:  # pragma: no cover - a watcher must never die
                logger.exception("data watcher failed; retrying next tick")
    finally:
        reset_current_workspace(token)


def _ensure_local_folders() -> None:
    """Create the local data folders on a first run (local mode only)."""
    workspace = local_workspace()
    for directory in (
        workspace.running_dir,
        workspace.workout_dir,
        workspace.nutrition_dir,
    ):
        directory.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not is_server_mode():
        _ensure_local_folders()
        if DATA_WATCH_SECONDS > 0:
            thread = threading.Thread(
                target=_watch_data_folder, name="data-watcher", daemon=True
            )
            thread.start()
    yield


app = FastAPI(
    title="Coach Running",
    version="0.3.0",
    lifespan=lifespan,
    # A hosted instance publishes no schema and no interactive docs (ADR-0010).
    docs_url=None if is_server_mode() else "/docs",
    redoc_url=None if is_server_mode() else "/redoc",
    openapi_url=None if is_server_mode() else "/openapi.json",
)


@app.middleware("http")
async def resolve_workspace(request: Request, call_next):
    """Bind each request to a workspace, or refuse it (ADR-0010).

    Local mode binds the legacy workspace so existing paths keep working
    unchanged. Server mode requires the tunnel's identity header; the workspace
    is created on demand and lives only for the duration of the request.
    Identity is checked before route gating: an unauthenticated visitor must not
    learn which route families a deployment omits by comparing 401 and 404.
    """
    if request.url.path == "/healthz":
        # A probe must answer before any identity or database exists.
        return await call_next(request)

    if not is_server_mode():
        if _is_local_disabled(request.url.path):
            return _not_found()
        workspace = local_workspace()
        token = set_current_workspace(workspace)
        cache_token = cache_mod.set_current_cache(_cache_for(workspace.id))
        try:
            return await call_next(request)
        finally:
            cache_mod.reset_current_cache(cache_token)
            reset_current_workspace(token)

    identity = request.headers.get(IDENTITY_HEADER, "").strip()
    if not identity:
        return PlainTextResponse("Authentication required", status_code=401)

    identity_token = set_current_identity(identity)
    try:
        if _is_server_disabled(request.url.path, identity):
            return _not_found()
        workspace = workspace_for(identity)
        token = set_current_workspace(workspace)
        cache_token = cache_mod.set_current_cache(_cache_for(workspace.id))
        try:
            return await call_next(request)
        finally:
            cache_mod.reset_current_cache(cache_token)
            reset_current_workspace(token)
    finally:
        reset_current_identity(identity_token)


def _not_found() -> JSONResponse:
    """The body FastAPI returns for a route that does not exist."""
    return JSONResponse(status_code=404, content={"detail": "Not found"})


def _is_server_disabled(path: str, identity: str = "") -> bool:
    """True for a route this deployment mode does not offer this identity."""
    if path in _SERVER_DISABLED_PATHS or path.startswith(_SERVER_DISABLED_PREFIXES):
        return True
    if path in _SERVER_COACH_PATHS:
        return not llm_allowed_for(identity)
    return False


def _is_local_disabled(path: str) -> bool:
    """True for a route that only the hosted deployment offers."""
    return path.startswith(_LOCAL_DISABLED_PREFIXES)


# In-memory cache of parsed activities, keyed by workspace id, guarded by a
# lock. Server mode keeps one entry per identity; local mode keeps one.
_lock = threading.Lock()
_activities: dict[str, dict[str, Activity]] = {}
_activity_sources: dict[str, dict[str, Path]] = {}
_file_activity_counts: dict[str, dict[Path, int]] = {}
_signatures: dict[str, Optional[tuple]] = {}
_activity_caches: dict[str, cache_mod.ActivityCache] = {}


def _cache_for(workspace_key: str) -> cache_mod.ActivityCache:
    """The per-workspace cache of file-only activity computations."""
    with _lock:
        cache = _activity_caches.get(workspace_key)
        if cache is None:
            cache = cache_mod.ActivityCache()
            _activity_caches[workspace_key] = cache
        return cache


def _data_signature(workspace: Workspace) -> tuple:
    """Signature of a workspace's data folders, to detect file changes."""
    items = []
    for path in scan_mod.iter_running_files(workspace):
        items.append((str(path), path.stat().st_mtime_ns))
    for directory in (workspace.nutrition_dir, workspace.workout_dir):
        if not directory.exists():
            continue
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix.lower() in (".zip", ".csv", ".json"):
                items.append((str(path), path.stat().st_mtime_ns))
    return tuple(sorted(items))


def _rescan() -> None:
    """(Re)parse the current workspace's files and import external exports."""
    workspace = current_workspace()
    store = get_store()
    # The parse itself is read-only and shared with the coach roster; the
    # cache, connector imports, auto-shoe and signature stay owner-only here.
    scanned = scan_mod.scan_workspace(workspace)
    parsed = scanned.activities
    _activities[workspace.id] = parsed
    _activity_sources[workspace.id] = scanned.sources
    _file_activity_counts[workspace.id] = scanned.file_activity_counts
    cached = _activity_caches.get(workspace.id)
    if cached is not None:
        cached.clear()

    # Import external domains (only new/changed files are processed).
    connectors_mod.import_nutrition_dir(store, workspace.nutrition_dir)
    connectors_mod.import_workout_dir(store, workspace.workout_dir)

    _apply_auto_shoe(parsed)

    _signatures[workspace.id] = _data_signature(workspace)


def _apply_auto_shoe(activities: dict[str, Activity]) -> int:
    """Assign the default shoe to activities that have none.

    Only runs when the athlete enabled it, so the app never quietly attributes
    mileage to a pair they did not choose. Returns how many were assigned.
    """
    store = get_store()
    profile = store.get_profile()
    if profile.get("auto_assign_shoe") != "1":
        return 0
    raw = profile.get("default_shoe_id") or ""
    if not raw.isdigit():
        return 0
    shoe_id = int(raw)
    if not any(shoe["id"] == shoe_id for shoe in store.list_shoes()):
        return 0

    assigned = store.activity_shoe_map()
    count = 0
    for activity in activities.values():
        if not activity_mod.is_running(activity):
            continue
        if activity.id in assigned:
            continue
        store.set_activity_shoe(activity.id, shoe_id)
        count += 1
    return count


def _ensure_fresh() -> dict[str, Activity]:
    """Rescan the current workspace if its files changed, then return the cache."""
    workspace = current_workspace()
    with _lock:
        if _signatures.get(workspace.id) != _data_signature(workspace):
            _rescan()
        return _activities.get(workspace.id, {})


def _excluded_ids() -> set[str]:
    """Activity ids excluded from every running aggregate (issue #36)."""
    return get_store().excluded_activity_ids()


def _running_activities() -> list[Activity]:
    """Sorted activities that feed running statistics.

    Excluded runs stay in the list and detail but are ignored by every
    aggregate computed from this helper (issue #36).
    """
    excluded = _excluded_ids()
    return [
        a
        for a in _sorted_activities()
        if activity_mod.is_running(a) and a.id not in excluded
    ]


def _sorted_activities() -> list[Activity]:
    epoch = datetime.min.replace(tzinfo=timezone.utc)

    def sort_key(a: Activity):
        st = a.start_time
        if st is None:
            return (epoch, a.name)
        return (st.astimezone(timezone.utc), a.name)

    acts = list(_ensure_fresh().values())
    acts.sort(key=sort_key, reverse=True)
    return acts


def _effective_note(act: Activity) -> str:
    store = get_store()
    db_note = store.get_note(act.id)
    if db_note:
        return db_note
    return act.description or ""


def _summaries() -> list[dict]:
    store = get_store()
    notes = store.all_notes()
    excluded = store.excluded_activity_ids()
    result = []
    for act in _sorted_activities():
        stats = cache_mod.stats(act)
        note = notes.get(act.id, "") or act.description or ""
        summary = activity_mod.to_summary(act, note, stats)
        summary["route_preview"] = cache_mod.route_preview(
            act, ROUTE_PREVIEW_MAX_POINTS
        )
        summary["excluded"] = act.id in excluded
        result.append(summary)
    return result


def _global_summary() -> dict:
    total_dist = 0.0
    total_time = 0.0
    total_gain = 0.0
    count = 0
    for act in _running_activities():
        stats = cache_mod.stats(act)
        total_dist += stats["distance_m"]
        total_time += stats["moving_time_s"]
        total_gain += stats["elevation_gain_m"]
        count += 1
    return {
        "activities": count,
        "distance_m": round(total_dist),
        "moving_time_s": round(total_time),
        "elevation_gain_m": round(total_gain),
    }


def _activity_analysis(act: Activity) -> dict:
    """Compute all advanced analyses for an activity."""
    return {
        "splits": analysis.compute_splits(act.points),
        "laps": analysis.compute_laps(act),
        "zones": analysis.compute_pace_zones(act.points),
        "gap": analysis.compute_gap(act.points),
        "best_efforts": cache_mod.best_efforts(act),
    }


def _shoe_by_id(shoe_id: int) -> Optional[dict]:
    store = get_store()
    for shoe in store.list_shoes():
        if shoe["id"] == shoe_id:
            return shoe
    return None


def _activity_shoe_info(activity_id: str) -> Optional[dict]:
    store = get_store()
    shoe_id = store.get_activity_shoe(activity_id)
    if shoe_id is None:
        return None
    shoe = _shoe_by_id(shoe_id)
    if shoe is None:
        return None
    return {"id": shoe["id"], "name": shoe["name"]}


def _shoes_with_mileage() -> list[dict]:
    """List shoes with assigned-run mileage plus the starting kilometres."""
    store = get_store()
    mapping = store.activity_shoe_map()
    dist: dict[int, float] = {}
    count: dict[int, int] = {}
    for act in _running_activities():
        shoe_id = mapping.get(act.id)
        if shoe_id is not None:
            stats = cache_mod.stats(act)
            dist[shoe_id] = dist.get(shoe_id, 0.0) + stats["distance_m"]
            count[shoe_id] = count.get(shoe_id, 0) + 1

    result = []
    for shoe in store.list_shoes():
        assigned_m = round(dist.get(shoe["id"], 0.0), 1)
        initial_km = round(float(shoe.get("initial_km") or 0.0), 1)
        result.append(
            {
                **shoe,
                "initial_km": initial_km,
                "distance_m": assigned_m,
                "mileage_km": round(assigned_m / 1000.0, 1),
                "total_km": round(initial_km + assigned_m / 1000.0, 1),
                "activities_count": count.get(shoe["id"], 0),
            }
        )
    return result


# ---------------------------------------------------------------------------
# Endpoints — activities
# ---------------------------------------------------------------------------
@app.get("/api/summary")
def api_summary() -> dict:
    return _global_summary()


@app.get("/api/activities")
def api_activities() -> dict:
    return {"summary": _global_summary(), "activities": _summaries()}


@app.get("/api/activities/{activity_id}")
def api_activity_detail(activity_id: str) -> dict:
    store = get_store()
    acts = _ensure_fresh()
    act = acts.get(activity_id)
    if act is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    stats = cache_mod.stats(act)
    note = _effective_note(act)
    detail = activity_mod.to_detail(act, note, stats)
    detail["analysis"] = _activity_analysis(act)
    detail["shoe"] = _activity_shoe_info(act.id)
    detail["rpe"] = store.get_rpe(act.id)
    detail["feedback"] = store.get_feedback(act.id)
    detail["excluded"] = act.id in store.excluded_activity_ids()
    running = _running_activities()
    rpe_map = _rpe_map()
    detail["load"] = coaching.activity_load(
        act,
        rpe_map.get(act.id),
        hr_max=_hr_max(),
        rpe_factor=coaching.rpe_conversion_factor(running, rpe_map),
    )
    return detail


class NotePayload(BaseModel):
    note: str


@app.put("/api/activities/{activity_id}/note")
def api_update_note(activity_id: str, payload: NotePayload) -> dict:
    store = get_store()
    acts = _ensure_fresh()
    act = acts.get(activity_id)
    if act is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    note = payload.note.strip()
    store.set_note(activity_id, note)
    return {"id": activity_id, "note": note, "has_note": bool(note)}


@app.delete("/api/activities/{activity_id}")
async def api_delete_activity(activity_id: str, request: Request) -> dict:
    """Delete one run: its source file, then its notes, RPE, feedback and shoe.

    Same-origin guarded like account deletion. The path never comes from the
    activity id: it is the source recorded by the workspace scan and is checked
    to sit inside the workspace before it is removed. A file that yields more
    than one activity is refused so the other runs are never lost.
    """
    _require_same_origin(request)
    if request.headers.get("content-type", "").strip():
        _require_json_content_type(request)
    workspace = current_workspace()
    acts = _ensure_fresh()
    if activity_id not in acts:
        raise HTTPException(status_code=404, detail="Activity not found")
    source = _activity_sources.get(workspace.id, {}).get(activity_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    resolved = source.resolve()
    running_root = workspace.running_dir.resolve()
    data_root = (workspace.root / "data").resolve()
    if resolved.parent not in (running_root, data_root) or not resolved.is_file():
        raise HTTPException(status_code=404, detail="Activity not found")
    count = _file_activity_counts.get(workspace.id, {}).get(source, 1)
    if count > 1:
        raise HTTPException(
            status_code=400,
            detail=(
                "This source file contains more than one activity: "
                "exclude this run from statistics instead"
            ),
        )
    resolved.unlink()
    store = get_store()
    store.delete_activity_data(activity_id)
    with _lock:
        acts.pop(activity_id, None)
        _activity_sources.get(workspace.id, {}).pop(activity_id, None)
        _file_activity_counts.get(workspace.id, {}).pop(source, None)
        cached = _activity_caches.get(workspace.id)
        if cached is not None:
            cached.clear()
        _signatures.pop(workspace.id, None)
    return {"ok": True}


@app.put("/api/activities/{activity_id}/excluded")
async def api_set_activity_excluded(activity_id: str, request: Request) -> dict:
    """Exclude or re-include a run in the running aggregates (reversible)."""
    _require_json_content_type(request)
    _require_same_origin(request)
    payload = await _json_object(request)
    excluded = payload.get("excluded")
    if not isinstance(excluded, bool):
        raise HTTPException(status_code=400, detail="excluded must be a boolean")
    acts = _ensure_fresh()
    if activity_id not in acts:
        raise HTTPException(status_code=404, detail="Activity not found")
    get_store().set_activity_excluded(activity_id, excluded)
    return {"ok": True, "excluded": excluded}


# ---------------------------------------------------------------------------
# Endpoints — global analyses
# ---------------------------------------------------------------------------
@app.get("/api/heatmap")
def api_heatmap() -> dict:
    return {"points": analysis.heatmap_points(_running_activities())}


@app.get("/api/best-efforts")
def api_best_efforts() -> dict:
    """All-time best efforts over reference distances."""
    best: dict[str, dict] = {}
    for act in _running_activities():
        for eff in cache_mod.best_efforts(act):
            key = eff["label"]
            if key not in best or eff["time_s"] < best[key]["time_s"]:
                best[key] = {
                    "label": eff["label"],
                    "distance_m": eff["distance_m"],
                    "time_s": eff["time_s"],
                    "pace_s_per_km": eff["pace_s_per_km"],
                    "activity_id": act.id,
                    "date": act.start_time.isoformat() if act.start_time else None,
                    "note": _effective_note(act),
                }
    ordered = sorted(best.values(), key=lambda x: x["distance_m"])
    return {"best_efforts": ordered}


@app.get("/api/matched-runs")
def api_matched_runs() -> dict:
    groups = analysis.matched_runs(_running_activities())
    result = []
    for group in groups:
        members = []
        for act in group:
            stats = cache_mod.stats(act)
            members.append(
                {
                    "id": act.id,
                    "filename": act.filename,
                    "date": act.start_time.isoformat() if act.start_time else None,
                    "note": _effective_note(act),
                    "distance_m": stats["distance_m"],
                    "moving_time_s": stats["moving_time_s"],
                    "pace_s_per_km": stats["avg_pace_s_per_km"],
                    "elevation_gain_m": stats["elevation_gain_m"],
                }
            )
        result.append(members)
    return {"groups": result}


@app.get("/api/monthly")
def api_monthly() -> dict:
    return {"months": analysis.monthly_stats(_running_activities())}


# ---------------------------------------------------------------------------
# Endpoints — goals
# ---------------------------------------------------------------------------
def _period_bounds(period: str, now: Optional[datetime] = None) -> tuple[date, date]:
    today = local_date(now) if now is not None else local_today()
    if period == "weekly":
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=7)
    elif period == "yearly":
        start = date(today.year, 1, 1)
        end = date(today.year + 1, 1, 1)
    else:  # monthly
        start = today.replace(day=1)
        if today.month == 12:
            end = date(today.year + 1, 1, 1)
        else:
            end = date(today.year, today.month + 1, 1)
    return start, end


def _metric_value(stats: dict, metric: str) -> float:
    return {
        "distance": stats["distance_m"],
        "time": stats["moving_time_s"],
        "elevation": stats["elevation_gain_m"],
    }.get(metric, 0.0)


def _goal_progress(goal: dict, activities: list[Activity]) -> dict:
    start, end = _period_bounds(goal["period"])
    current = 0.0
    for act in activities:
        st = act.start_time
        if st is None:
            continue
        day = local_date(st)
        if start <= day < end:
            current += _metric_value(cache_mod.stats(act), goal["metric"])
    target = goal["target"]
    return {
        "current": round(current, 1),
        "target": target,
        "percent": round(100.0 * current / target, 1) if target > 0 else 0.0,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
    }


@app.get("/api/goals")
def api_goals() -> dict:
    store = get_store()
    activities = _running_activities()
    goals = []
    for g in store.list_goals():
        goals.append({**g, "progress": _goal_progress(g, activities)})
    return {"goals": goals}


class GoalPayload(BaseModel):
    period: str
    metric: str
    target: float


@app.post("/api/goals")
def api_create_goal(payload: GoalPayload) -> dict:
    store = get_store()
    if payload.period not in ("weekly", "monthly", "yearly"):
        raise HTTPException(status_code=400, detail="Invalid period")
    if payload.metric not in ("distance", "time", "elevation"):
        raise HTTPException(status_code=400, detail="Invalid metric")
    goal_id = store.add_goal(payload.period, payload.metric, payload.target)
    return {
        "id": goal_id,
        "period": payload.period,
        "metric": payload.metric,
        "target": payload.target,
    }


@app.put("/api/goals/{goal_id}")
def api_update_goal(goal_id: int, payload: GoalPayload) -> dict:
    store = get_store()
    store.update_goal(goal_id, payload.period, payload.metric, payload.target)
    return {"id": goal_id}


@app.delete("/api/goals/{goal_id}")
def api_delete_goal(goal_id: int) -> dict:
    store = get_store()
    store.delete_goal(goal_id)
    return {"deleted": goal_id}


# ---------------------------------------------------------------------------
# Endpoints — profile / weight / shoes
# ---------------------------------------------------------------------------
class ProfilePayload(BaseModel):
    """Athlete profile fields; height and birth date are optional (issue #19).

    HR zones fall back to the configured max-HR default when the birth date is
    absent, and BMI stays null without a height, so neither is required.
    """

    name: str = ""
    height_cm: Optional[str] = None
    birth_date: Optional[str] = None


@app.get("/api/profile")
def api_profile() -> dict:
    store = get_store()
    return store.get_profile()


@app.put("/api/profile")
def api_update_profile(payload: ProfilePayload) -> dict:
    store = get_store()
    store.set_profile(
        {
            "name": payload.name.strip(),
            "height_cm": (payload.height_cm or "").strip(),
            "birth_date": (payload.birth_date or "").strip(),
        }
    )
    return store.get_profile()


class WeightPayload(BaseModel):
    date: str
    weight_kg: float


@app.get("/api/weights")
def api_weights() -> dict:
    store = get_store()
    weights = store.list_weights()
    return {
        "weights": weights,
        "current_weight_kg": weights[0]["weight_kg"] if weights else None,
    }


@app.post("/api/weights")
def api_add_weight(payload: WeightPayload) -> dict:
    store = get_store()
    weight_id = store.add_weight(payload.date, payload.weight_kg)
    return {"id": weight_id, "date": payload.date, "weight_kg": payload.weight_kg}


@app.delete("/api/weights/{weight_id}")
def api_delete_weight(weight_id: int) -> dict:
    store = get_store()
    store.delete_weight(weight_id)
    return {"deleted": weight_id}


class ShoePayload(BaseModel):
    name: str
    notes: str = ""
    threshold_km: float = 600.0
    initial_km: float = 0.0


class ShoeUpdatePayload(BaseModel):
    name: str
    notes: str = ""
    threshold_km: float = 600.0
    initial_km: Optional[float] = None
    retired: bool = False


def _validate_shoe_initial_km(value: Optional[float]) -> None:
    """Refuse a negative, NaN or infinite starting mileage (issue #39)."""
    if value is None:
        return
    if not math.isfinite(value) or value < 0:
        raise HTTPException(status_code=400, detail="initial_km must be a number >= 0")


@app.get("/api/shoes")
def api_shoes() -> dict:
    return {"shoes": _shoes_with_mileage()}


@app.post("/api/shoes")
def api_add_shoe(payload: ShoePayload) -> dict:
    store = get_store()
    _validate_shoe_initial_km(payload.initial_km)
    shoe_id = store.add_shoe(
        payload.name.strip(),
        payload.notes.strip(),
        payload.threshold_km,
        payload.initial_km,
    )
    return {"id": shoe_id}


class DefaultShoePayload(BaseModel):
    shoe_id: Optional[int] = None
    auto_assign: bool = False


# /api/shoes/default is declared BEFORE /api/shoes/{shoe_id}: route matching is
# declaration-ordered, so a PUT to "default" would otherwise be parsed as an int
# shoe id and rejected with 422.
@app.get("/api/shoes/default")
def api_default_shoe() -> dict:
    store = get_store()
    profile = store.get_profile()
    raw = profile.get("default_shoe_id") or ""
    return {
        "shoe_id": int(raw) if raw.isdigit() else None,
        "auto_assign": profile.get("auto_assign_shoe") == "1",
    }


@app.put("/api/shoes/default")
def api_set_default_shoe(payload: DefaultShoePayload) -> dict:
    """Choose the shoe assigned to new runs, and whether to assign it at all."""
    store = get_store()
    if payload.shoe_id is not None:
        if not any(s["id"] == payload.shoe_id for s in store.list_shoes()):
            raise HTTPException(status_code=404, detail="Shoe not found")
    store.set_profile(
        {
            "default_shoe_id": str(payload.shoe_id) if payload.shoe_id else "",
            "auto_assign_shoe": "1" if payload.auto_assign else "0",
        }
    )
    assigned = _apply_auto_shoe(_ensure_fresh())
    return {
        "shoe_id": payload.shoe_id,
        "auto_assign": payload.auto_assign,
        "assigned": assigned,
    }


@app.put("/api/shoes/{shoe_id}")
def api_update_shoe(shoe_id: int, payload: ShoeUpdatePayload) -> dict:
    store = get_store()
    _validate_shoe_initial_km(payload.initial_km)
    store.update_shoe(
        shoe_id,
        payload.name.strip(),
        payload.notes.strip(),
        payload.threshold_km,
        1 if payload.retired else 0,
        payload.initial_km,
    )
    return {"id": shoe_id}


@app.delete("/api/shoes/{shoe_id}")
def api_delete_shoe(shoe_id: int) -> dict:
    store = get_store()
    store.delete_shoe(shoe_id)
    return {"deleted": shoe_id}


class ActivityShoePayload(BaseModel):
    shoe_id: Optional[int] = None


@app.put("/api/activities/{activity_id}/shoe")
def api_set_activity_shoe(activity_id: str, payload: ActivityShoePayload) -> dict:
    store = get_store()
    acts = _ensure_fresh()
    if activity_id not in acts:
        raise HTTPException(status_code=404, detail="Activity not found")
    store.set_activity_shoe(activity_id, payload.shoe_id)
    return {"activity_id": activity_id, "shoe": _activity_shoe_info(activity_id)}


# ---------------------------------------------------------------------------
# Endpoints — RPE (session rating of perceived exertion)
# ---------------------------------------------------------------------------
class RpePayload(BaseModel):
    rpe: Optional[int] = None  # 0-10 (Foster CR-10); None clears the value


@app.put("/api/activities/{activity_id}/rpe")
def api_set_activity_rpe(activity_id: str, payload: RpePayload) -> dict:
    store = get_store()
    acts = _ensure_fresh()
    if activity_id not in acts:
        raise HTTPException(status_code=404, detail="Activity not found")
    rpe = payload.rpe
    if rpe is not None and not (0 <= rpe <= 10):
        raise HTTPException(status_code=400, detail="RPE must be between 1 and 10")
    store.set_rpe(activity_id, rpe)
    return {"activity_id": activity_id, "rpe": rpe}


# ---------------------------------------------------------------------------
# Endpoints — post-run feedback (subjective enrichment)
# ---------------------------------------------------------------------------
class FeedbackPayload(BaseModel):
    session_type: str = ""
    surface: str = ""
    completed: str = ""
    readiness: Optional[int] = None
    sleep_quality: Optional[int] = None
    stress: Optional[int] = None
    legs: Optional[int] = None
    pain: bool = False
    pain_location: str = ""
    pain_side: str = ""
    pain_severity: Optional[int] = None
    pain_timing: str = ""
    pain_trend: str = ""
    conditions: str = ""
    is_race: bool = False
    rpe: Optional[int] = None


def _check_enum(name: str, value: str, allowed) -> None:
    if value and value not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid {name}: {value}")


def _validate_feedback(payload: FeedbackPayload) -> None:
    _check_enum("session_type", payload.session_type, FEEDBACK_SESSION_TYPES)
    _check_enum("surface", payload.surface, FEEDBACK_SURFACES)
    _check_enum("conditions", payload.conditions, FEEDBACK_CONDITIONS)
    _check_enum("completed", payload.completed, FEEDBACK_COMPLETION)
    _check_enum("pain_location", payload.pain_location, FEEDBACK_PAIN_LOCATIONS)
    _check_enum("pain_side", payload.pain_side, FEEDBACK_PAIN_SIDES)
    _check_enum("pain_timing", payload.pain_timing, FEEDBACK_PAIN_TIMINGS)
    _check_enum("pain_trend", payload.pain_trend, FEEDBACK_PAIN_TRENDS)
    for name, value in (
        ("readiness", payload.readiness),
        ("sleep_quality", payload.sleep_quality),
        ("stress", payload.stress),
        ("legs", payload.legs),
    ):
        if value is not None and not (1 <= value <= 5):
            raise HTTPException(
                status_code=400, detail=f"{name} must be between 1 and 5"
            )
    if payload.pain_severity is not None and not (0 <= payload.pain_severity <= 10):
        raise HTTPException(
            status_code=400, detail="pain_severity must be between 0 and 10"
        )
    if payload.rpe is not None and not (0 <= payload.rpe <= 10):
        raise HTTPException(status_code=400, detail="rpe must be between 0 and 10")


@app.get("/api/activities/{activity_id}/feedback")
def api_get_feedback(activity_id: str) -> dict:
    store = get_store()
    acts = _ensure_fresh()
    if activity_id not in acts:
        raise HTTPException(status_code=404, detail="Activity not found")
    return {
        "feedback": store.get_feedback(activity_id),
        "rpe": store.get_rpe(activity_id),
    }


@app.put("/api/activities/{activity_id}/feedback")
def api_set_feedback(activity_id: str, payload: FeedbackPayload) -> dict:
    store = get_store()
    acts = _ensure_fresh()
    if activity_id not in acts:
        raise HTTPException(status_code=404, detail="Activity not found")
    _validate_feedback(payload)
    store.set_feedback(activity_id, payload.model_dump(exclude={"rpe"}))
    store.set_rpe(activity_id, payload.rpe)
    return {
        "feedback": store.get_feedback(activity_id),
        "rpe": store.get_rpe(activity_id),
    }


# ---------------------------------------------------------------------------
# Endpoints — support sessions (strength, mobility, cross-training, rest)
# ---------------------------------------------------------------------------
class ExercisePayload(BaseModel):
    name: str
    sets: Optional[int] = None
    reps: Optional[int] = None
    weight_kg: Optional[float] = None
    duration_s: Optional[int] = None
    notes: str = ""


class SessionPayload(BaseModel):
    date: str
    time: str = ""
    kind: str = "other"
    title: str = ""
    duration_min: Optional[int] = None
    rpe: Optional[int] = None
    focus: list[str] = []
    notes: str = ""
    status: str = "completed"
    exercises: list[ExercisePayload] = []


def _validate_session(payload: SessionPayload) -> None:
    _check_enum("kind", payload.kind, SESSION_KINDS)
    _check_enum("status", payload.status, SESSION_STATUS)
    if payload.duration_min is not None and payload.duration_min < 0:
        raise HTTPException(status_code=400, detail="duration_min must be >= 0")
    if payload.rpe is not None and not (0 <= payload.rpe <= 10):
        raise HTTPException(status_code=400, detail="rpe must be between 0 and 10")
    for area in payload.focus or []:
        if area not in SESSION_BODY_AREAS:
            raise HTTPException(status_code=400, detail=f"Invalid focus area: {area}")
    for exercise in payload.exercises or []:
        if not exercise.name.strip():
            raise HTTPException(status_code=400, detail="Exercise name is required")
        for value, label in (
            (exercise.sets, "sets"),
            (exercise.reps, "reps"),
            (exercise.duration_s, "duration_s"),
        ):
            if value is not None and value < 0:
                raise HTTPException(status_code=400, detail=f"{label} must be >= 0")
    try:
        datetime.strptime(payload.date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date")


def _with_muscles(session: dict) -> dict:
    """Attach muscle groups and the default-template key to a session."""
    for exercise in session.get("exercises") or []:
        exercise["muscles"] = exercises_mod.classify_exercise(exercise["name"])[
            "muscles"
        ]
    if not session.get("template_key"):
        key = coaching.template_key_for_title(session.get("title"))
        if key:
            session["template_key"] = key
    return session


@app.get("/api/sessions")
def api_sessions(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    plan_id: Optional[int] = None,
) -> dict:
    store = get_store()
    sessions = store.list_sessions(date_from, date_to, plan_id)
    return {"sessions": [_with_muscles(session) for session in sessions]}


@app.post("/api/sessions")
def api_add_session(payload: SessionPayload) -> dict:
    store = get_store()
    _validate_session(payload)
    data = payload.model_dump()
    data["template_key"] = coaching.template_key_for_title(payload.title)
    session_id = store.add_session(data)
    return _with_muscles(store.get_session(session_id))


@app.put("/api/sessions/{session_id}")
def api_update_session(session_id: int, payload: SessionPayload) -> dict:
    store = get_store()
    _validate_session(payload)
    existing = store.get_session(session_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Session not found")
    data = payload.model_dump()
    if payload.title == existing.get("title") and existing.get("template_key"):
        data["template_key"] = existing["template_key"]
    else:
        data["template_key"] = coaching.template_key_for_title(payload.title)
    store.update_session(session_id, data)
    return _with_muscles(store.get_session(session_id))


@app.delete("/api/sessions/{session_id}")
def api_delete_session(session_id: int) -> dict:
    store = get_store()
    store.delete_session(session_id)
    return {"deleted": session_id}


# ---------------------------------------------------------------------------
# Endpoints — injuries
# ---------------------------------------------------------------------------
class InjuryVerdictPayload(BaseModel):
    location: str
    side: str = ""
    first_date: str
    verdict: str = ""


@app.get("/api/injuries")
def api_injuries() -> dict:
    """Injury episodes derived from post-run pain reports, plus session links."""
    store = get_store()
    activities = _running_activities()
    dates = {
        activity.id: local_date(activity.start_time).isoformat()
        for activity in activities
        if activity.start_time
    }
    episodes = injuries.build_episodes(store.all_feedback(), dates)
    linked = injuries.link_sessions_to_episodes(
        episodes,
        store.list_sessions(),
        today=local_today(),
        verdicts=store.injury_verdicts(),
    )
    return {"episodes": episodes, **linked}


@app.put("/api/injuries/verdict")
def api_set_injury_verdict(payload: InjuryVerdictPayload) -> dict:
    """Record the athlete's own judgement on a suggested link."""
    store = get_store()
    _check_enum("verdict", payload.verdict, ("", "plausible", "coincidence"))
    store.set_injury_verdict(
        payload.location, payload.side, payload.first_date, payload.verdict
    )
    return {
        "location": payload.location,
        "side": payload.side,
        "first_date": payload.first_date,
        "verdict": payload.verdict,
    }


# ---------------------------------------------------------------------------
# Endpoints — fuel & recovery (optional daily check-in + supplements)
# ---------------------------------------------------------------------------
class NutritionPayload(BaseModel):
    hydration_l: Optional[float] = None
    energy: Optional[int] = None
    appetite: Optional[int] = None
    steps: Optional[int] = None
    fueling_before: bool = False
    fueling_during: bool = False
    fueling_after: bool = False
    fueling_notes: str = ""
    supplements_taken: list[int] = []
    notes: str = ""


def _validate_nutrition(payload: NutritionPayload) -> None:
    if payload.hydration_l is not None and not (
        0 <= payload.hydration_l <= NUTRITION_HYDRATION_MAX_L
    ):
        raise HTTPException(status_code=400, detail="hydration_l out of range")
    for name, value in (("energy", payload.energy), ("appetite", payload.appetite)):
        if value is not None and not (
            NUTRITION_ENERGY_MIN <= value <= NUTRITION_ENERGY_MAX
        ):
            raise HTTPException(
                status_code=400, detail=f"{name} must be between 1 and 5"
            )
    if payload.steps is not None and not (0 <= payload.steps <= 100000):
        raise HTTPException(
            status_code=400, detail="steps must be between 0 and 100000"
        )


def _steps_7d_average(logs: list[dict], today: Optional[str] = None) -> Optional[int]:
    """Mean daily steps over the last seven calendar days.

    Only days with a recorded count are averaged (a day without a log is not a
    zero-step day), and older logs are ignored even when they hold large values.
    """
    end = datetime.strptime(today, "%Y-%m-%d").date() if today else local_today()
    start = end - timedelta(days=6)
    values: list[int] = []
    for log in logs:
        raw_date = log.get("date")
        steps = log.get("steps")
        if not raw_date or steps is None:
            continue
        try:
            day = datetime.strptime(raw_date, "%Y-%m-%d").date()
        except ValueError:
            continue
        if start <= day <= end:
            values.append(int(steps))
    if not values:
        return None
    return int(sum(values) / len(values) + 0.5)


@app.get("/api/nutrition")
def api_nutrition(
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
) -> dict:
    store = get_store()
    return {
        "logs": store.list_nutrition(date_from, date_to),
        "steps_7d_avg": _steps_7d_average(store.list_nutrition()),
    }


@app.put("/api/nutrition/{date}")
def api_upsert_nutrition(date: str, payload: NutritionPayload) -> dict:
    store = get_store()
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date")
    _validate_nutrition(payload)
    record = store.upsert_nutrition(date, payload.model_dump())
    return record or {}


@app.delete("/api/nutrition/{record_id}")
def api_delete_nutrition(record_id: int) -> dict:
    store = get_store()
    store.delete_nutrition(record_id)
    return {"deleted": record_id}


class SupplementPayload(BaseModel):
    name: str
    dose: str = ""
    frequency: str = "daily"
    active: bool = True


def _validate_supplement(payload: SupplementPayload) -> None:
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Supplement name is required")
    if payload.frequency not in SUPPLEMENT_FREQUENCIES:
        raise HTTPException(status_code=400, detail="Invalid frequency")


@app.get("/api/supplements")
def api_supplements() -> dict:
    store = get_store()
    return {"supplements": store.list_supplements()}


@app.post("/api/supplements")
def api_add_supplement(payload: SupplementPayload) -> dict:
    store = get_store()
    _validate_supplement(payload)
    supplement_id = store.add_supplement(
        payload.name.strip(), payload.dose.strip(), payload.frequency
    )
    return {"id": supplement_id}


@app.put("/api/supplements/{supplement_id}")
def api_update_supplement(supplement_id: int, payload: SupplementPayload) -> dict:
    store = get_store()
    _validate_supplement(payload)
    store.update_supplement(
        supplement_id,
        payload.name.strip(),
        payload.dose.strip(),
        payload.frequency,
        payload.active,
    )
    return {"id": supplement_id}


@app.delete("/api/supplements/{supplement_id}")
def api_delete_supplement(supplement_id: int) -> dict:
    store = get_store()
    store.delete_supplement(supplement_id)
    return {"deleted": supplement_id}


# ---------------------------------------------------------------------------
# Endpoints — coaching
# ---------------------------------------------------------------------------
def _rpe_map() -> dict[str, int]:
    store = get_store()
    return store.all_rpe()


def _hr_max() -> float:
    """The athlete's max heart rate for the HR-zone load source."""
    return coaching.max_hr_for_profile(get_store().get_profile())


@app.get("/api/coaching/load")
def api_coaching_load() -> dict:
    activities = _running_activities()
    rpe_map = _rpe_map()
    series = coaching.full_load_series(activities, rpe_map, hr_max=_hr_max())
    return {
        "days": series,
        "zones": coaching.zone_definitions(),
        "current": series[-1] if series else None,
        "divergence": coaching.load_divergence(activities, rpe_map),
    }


@app.get("/api/coaching/fitness")
def api_coaching_fitness() -> dict:
    return coaching.fitness_series(_running_activities(), _rpe_map(), hr_max=_hr_max())


@app.get("/api/coaching/acwr")
def api_coaching_acwr() -> dict:
    activities = _running_activities()
    rpe_map = _rpe_map()
    hr_max = _hr_max()
    series = coaching.full_load_series(activities, rpe_map, hr_max=hr_max)
    payload = coaching.acwr_series(activities, rpe_map, hr_max=hr_max, series=series)
    fitness = coaching.fitness_series(activities, rpe_map, hr_max=hr_max, series=series)
    current = fitness.get("current")
    tsb = current["tsb"] if current is not None else None
    store = get_store()
    plans = []
    for row in store.list_plans():
        full = store.get_plan(row["id"])
        if full is not None:
            plans.append(full)
    payload["status"] = coaching.load_status(payload)
    payload["race_status"] = coaching.race_status(plans, tsb, today=local_today())
    return payload


@app.get("/api/coaching/intensity")
def api_coaching_intensity() -> dict:
    data = coaching.intensity_distribution(_running_activities())
    data["basis"] = "grade-adjusted pace"
    return data


@app.get("/api/coaching/vo2max")
def api_coaching_vo2max() -> dict:
    activities = _running_activities()
    return {
        **coaching.vo2max_and_predictions(activities),
        **coaching.performance_profile(activities),
    }


@app.get("/api/coaching/planned-runs")
def api_planned_runs(
    date_from: Optional[str] = None, date_to: Optional[str] = None
) -> dict:
    """The most recent plan's running sessions, with their calendar dates.

    Kept out of /api/sessions: a planned run is not a support session, and the
    Planner needs it as a distinct kind of entry.
    """
    store = get_store()
    plans = store.list_plans()
    if not plans:
        return {"plan_id": None, "runs": []}
    plan = store.get_plan(plans[0]["id"]) or {}
    data = plan.get("data") or {}
    runs = []
    for week in data.get("weeks_plan") or []:
        for session in week.get("sessions") or []:
            day = session.get("date")
            if not day:
                continue
            if date_from and day < date_from:
                continue
            if date_to and day > date_to:
                continue
            runs.append(
                {
                    "date": day,
                    "type": session.get("type"),
                    "duration_min": session.get("duration_min"),
                    "distance_km": session.get("distance_km"),
                    "zones": session.get("zones"),
                    "week": week.get("week"),
                }
            )
    runs.sort(key=lambda run: run["date"])
    return {"plan_id": plan.get("id"), "runs": runs}


def _plan_with_facts(plan: dict) -> dict:
    """Return a plan with the structured facts and template keys for the UI.

    Plans saved before issue #24 only carry their English goal sentence; the
    facts derived from it are added on the response without changing the
    stored row, and default-titled support sessions get their template key.
    """
    data = plan.get("data")
    facts = coaching.plan_facts(
        data if isinstance(data, dict) else None,
        plan.get("goal_description") or "",
    )
    result = {**plan, **facts}
    if isinstance(data, dict):
        enriched = {**data, **facts}
        supports = enriched.get("support_sessions")
        if isinstance(supports, list):
            enriched["support_sessions"] = [
                {
                    **session,
                    "template_key": session.get("template_key")
                    or coaching.template_key_for_title(session.get("title")),
                }
                for session in supports
            ]
        result["data"] = enriched
    return result


@app.get("/api/coaching/plans")
def api_coaching_plans() -> dict:
    store = get_store()
    plans = []
    for row in store.list_plans():
        full = store.get_plan(row["id"]) or {}
        facts = coaching.plan_facts(full.get("data"), row.get("goal_description") or "")
        plans.append({**row, **facts})
    return {"plans": plans}


@app.get("/api/coaching/plans/{plan_id}")
def api_coaching_plan(plan_id: int) -> dict:
    store = get_store()
    plan = store.get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return _plan_with_facts(plan)


class PlanPayload(BaseModel):
    name: str = ""
    goal_distance_m: Optional[float] = None
    goal_date: Optional[str] = None
    weekly_target_m: Optional[float] = None
    weekly_target_s: Optional[float] = None
    sessions_per_week: int = PLAN_DEFAULT_SESSIONS
    start_date: Optional[str] = None


@app.post("/api/coaching/plans")
def api_coaching_generate_plan(payload: PlanPayload, lang: str = "en") -> dict:
    store = get_store()
    activities = _running_activities()
    rpe_map = _rpe_map()
    try:
        data = coaching.generate_plan(
            activities,
            name=payload.name,
            goal_distance_m=payload.goal_distance_m,
            goal_date=payload.goal_date,
            weekly_target_m=payload.weekly_target_m,
            weekly_target_s=payload.weekly_target_s,
            sessions_per_week=payload.sessions_per_week,
            start_date=payload.start_date,
        )
    except coaching.PlanTooCloseError as exc:
        earliest = exc.earliest.isoformat()
        if report_mod.resolve_lang(lang) == "fr":
            detail = (
                "La course est trop proche pour un plan : choisis une date "
                f"à partir du {earliest}"
            )
        else:
            detail = f"The race is too close for a plan: pick a date from {earliest}"
        raise HTTPException(status_code=400, detail=detail) from exc
    current = coaching.fitness_series(activities, rpe_map, hr_max=_hr_max())["current"]
    data["projection"] = coaching.project_plan(data, current["ctl"] if current else 0.0)
    plan_id = store.add_plan(
        data["name"], data["goal_description"], data["weeks"], data
    )
    # Materialize the plan's support sessions so they appear in the planner.
    for session in data.get("support_sessions", []):
        store.add_session({**session, "source": "plan", "plan_id": plan_id})
    return {**data, "id": plan_id}


@app.delete("/api/coaching/plans/{plan_id}")
def api_coaching_delete_plan(plan_id: int) -> dict:
    store = get_store()
    store.delete_plan(plan_id)
    return {"deleted": plan_id}


# ---------------------------------------------------------------------------
# Endpoints — coaching assistant (optional LLM)
# ---------------------------------------------------------------------------
def _coach_snapshot() -> dict:
    """Assemble the compact athlete snapshot used by the coach endpoints."""
    store = get_store()
    acts = _running_activities()
    goals = [{**g, "progress": _goal_progress(g, acts)} for g in store.list_goals()]
    return coaching.build_snapshot(
        acts,
        _rpe_map(),
        store.get_profile(),
        store.list_weights(),
        _shoes_with_mileage(),
        goals,
        store.all_notes(),
        feedback_map=store.all_feedback(),
        sessions=store.list_sessions(),
        nutrition=store.list_nutrition(),
        supplements=store.list_supplements(),
    )


def _coach_tool_context() -> dict:
    """Data the coach's read-only tools may query, built once per request."""
    store = get_store()
    return {
        "activities": _running_activities(),
        "rpe": _rpe_map(),
        "hr_max": coaching.max_hr_for_profile(store.get_profile()),
        "feedback": store.all_feedback(),
        "notes": store.all_notes(),
        "sessions": store.list_sessions(),
        "weights": store.list_weights(),
        "nutrition": store.list_nutrition(),
        "shoes": _shoes_with_mileage(),
        "plans": [store.get_plan(row["id"]) for row in store.list_plans()[:10]],
        "verdicts": store.injury_verdicts(),
    }


@app.get("/api/coaching/insights")
def api_coaching_insights() -> dict:
    snapshot = _coach_snapshot()
    return {
        "insights": coaching.rule_based_insights(snapshot),
        "generated_at": snapshot["generated_at"],
    }


@app.get("/api/coaching/chat/status")
def api_coaching_chat_status() -> dict:
    return {
        "configured": coach_llm.llm_configured(),
        "models": coach_llm.list_models(),
        "default": coach_llm.default_model_id(),
        "hidden": coach_llm.hidden_model_ids(),
    }


class ModelPayload(BaseModel):
    name: str
    model: str
    apiBase: str
    apiKey: str = ""
    chatPath: str = ""
    # JSON object of extra headers, e.g. {"x-opencode-session": "{session}"}.
    headers: str = ""


@app.post("/api/coaching/models")
def api_add_model(payload: ModelPayload) -> dict:
    """Register a model from the UI.

    The key is written to the local .env and never returned: the response only
    says whether the model is configured.
    """
    try:
        return coach_llm.add_model(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.put("/api/coaching/models/{model_id}")
def api_update_model(model_id: str, payload: ModelPayload) -> dict:
    """Edit any model. A shipped entry becomes a local override."""
    try:
        updated = coach_llm.update_model(model_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if updated is None:
        raise HTTPException(status_code=404, detail="Model not found")
    return updated


@app.post("/api/coaching/models/restore")
def api_restore_models() -> dict:
    """Bring back the shipped models that were deleted locally."""
    return {"restored": coach_llm.restore_hidden_models()}


@app.delete("/api/coaching/models/{model_id}")
def api_remove_model(model_id: str) -> dict:
    """Delete any model. Shipped entries are hidden, not removed from git."""
    if not coach_llm.remove_model(model_id):
        raise HTTPException(status_code=404, detail="Model not found")
    return {"removed": model_id}


class CoachChatPayload(BaseModel):
    message: str
    history: list[dict] = []
    model: Optional[str] = None


@app.post("/api/coaching/chat")
def api_coaching_chat(payload: CoachChatPayload) -> dict:
    if not coach_llm.llm_configured(payload.model):
        raise HTTPException(status_code=503, detail="This AI model is not configured.")
    message = (payload.message or "").strip()
    if not message:
        raise HTTPException(status_code=400, detail="Empty message.")
    snapshot = _coach_snapshot()
    blocked = coaching.coach_block_reasons(snapshot)
    if blocked:
        return {"blocked": blocked}
    try:
        reply = coach_llm.chat(
            snapshot,
            payload.history,
            message,
            payload.model,
            tool_context=_coach_tool_context(),
        )
    except coach_llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"reply": reply}


class CoachReviewPayload(BaseModel):
    model: Optional[str] = None


@app.post("/api/coaching/review")
def api_coaching_review(payload: Optional[CoachReviewPayload] = None) -> dict:
    model_id = payload.model if payload else None
    if not coach_llm.llm_configured(model_id):
        raise HTTPException(status_code=503, detail="This AI model is not configured.")
    snapshot = _coach_snapshot()
    blocked = coaching.coach_block_reasons(snapshot)
    if blocked:
        return {"blocked": blocked}
    try:
        review = coach_llm.review(snapshot, model_id)
    except coach_llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    return {"review": review}


# ---------------------------------------------------------------------------
# Race-day pacing
# ---------------------------------------------------------------------------
@app.post("/api/coaching/pacing")
async def api_coaching_pacing(
    request: Request, target_time_s: int, step_m: int = 200
) -> dict:
    """Build a constant-effort pacing plan from a course GPX.

    The course is parsed in memory and discarded: a route is not an activity and
    must not appear in the log.
    """
    if not 300 <= target_time_s <= 86_400:
        raise HTTPException(
            status_code=400, detail="Target time must be between 5 minutes and 24 hours"
        )
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="Empty course file")
    if len(body) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Course file is too large")

    handle = tempfile.NamedTemporaryFile(suffix=".gpx", delete=False)
    try:
        handle.write(body)
        handle.close()
        points = pacing.read_route(Path(handle.name))
        if len(points) < 2:
            raise HTTPException(
                status_code=422,
                detail="No track or route points found in the file",
            )
        plan = pacing.build_plan(
            points, target_time_s, step_m=max(50, min(1000, step_m))
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Could not read the course: {exc}")
    finally:
        Path(handle.name).unlink(missing_ok=True)

    return plan


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------
def _report_data() -> dict:
    """Assemble everything the report renders (see app/report.py)."""
    store = get_store()
    activities = _running_activities()
    rpe_map = _rpe_map()
    dates = {
        activity.id: local_date(activity.start_time).isoformat()
        for activity in activities
        if activity.start_time
    }
    episodes = injuries.build_episodes(store.all_feedback(), dates)
    linked = injuries.link_sessions_to_episodes(
        episodes,
        store.list_sessions(),
        today=local_today(),
        verdicts=store.injury_verdicts(),
    )

    totals = {"activities": len(activities)}
    for activity in activities:
        stats = cache_mod.stats(activity)
        for key in ("distance_m", "moving_time_s", "elevation_gain_m"):
            totals[key] = totals.get(key, 0.0) + stats[key]

    hr_max = coaching.max_hr_for_profile(store.get_profile())
    current = (
        coaching.fitness_series(activities, rpe_map, hr_max=hr_max)["current"] or {}
    )
    intensity = coaching.intensity_distribution(activities)["rolling"]["groups"]
    dated = [a.start_time for a in activities if a.start_time]

    return report_mod.build(
        {
            "generated": local_today().isoformat(),
            "profile": store.get_profile(),
            "totals": totals,
            "window": {
                "start": local_date(min(dated)).isoformat() if dated else None,
                "end": local_date(max(dated)).isoformat() if dated else None,
            },
            "load": current,
            "intensity": intensity,
            "injuries": {**linked, "episodes": episodes},
            "sessions": store.list_sessions(),
            "shoes": _shoes_with_mileage(),
        }
    )


@app.get("/api/export/markdown")
def api_export_markdown(lang: str = "en") -> PlainTextResponse:
    """Download the report as Markdown (for a coach, a physio, or an archive)."""
    text = report_mod.markdown(_report_data(), lang=report_mod.resolve_lang(lang))
    filename = f"training-report-{local_today().isoformat()}.md"
    return PlainTextResponse(
        text,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.get("/report")
def report_page(lang: str = "en") -> HTMLResponse:
    """Print-styled report: the browser's Save as PDF produces the document."""
    return HTMLResponse(
        report_mod.html(_report_data(), lang=report_mod.resolve_lang(lang))
    )


# ---------------------------------------------------------------------------
# Uploads (drag and drop)
# ---------------------------------------------------------------------------
@app.post("/api/upload/{category}")
async def api_upload(
    category: str, filename: str, request: Request, lang: str = "en"
) -> dict:
    """Store an uploaded file in the matching data/ folder and import it.

    The file is sent as a raw request body rather than multipart/form-data, so
    the runtime keeps its two dependencies (python-multipart is not needed).
    All validation lives in app/uploads.py. ``lang=fr`` localises the rejection
    messages and the summary shown by the UI (ADR-0011).
    """
    fr = report_mod.resolve_lang(lang) == "fr"
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > UPLOAD_MAX_BYTES:
        raise HTTPException(
            status_code=413,
            detail=uploads_mod.too_large_message(lang),
        )

    body = await request.body()
    workspace = current_workspace()
    # An unknown category is rejected by uploads.py before the folder matters.
    target_dir = None
    if category in _UPLOAD_DIRECTORY_FIELDS:
        target_dir = getattr(workspace, _UPLOAD_DIRECTORY_FIELDS[category])
    try:
        stored = uploads_mod.store_upload(
            category, filename, body, target_dir=target_dir, lang=lang
        )
    except uploads_mod.UploadError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)

    name = stored["filename"]
    if category == "running":
        _ensure_fresh()
        summary = uploads_mod.running_upload_summary(stored, lang)
    elif category == "nutrition":
        stats = connectors_mod.import_nutrition_dir(
            get_store(), workspace.nutrition_dir
        )
        summary = (
            f"{stats['logs']} jour(s) de nutrition, {stats['weights']} poids"
            if fr
            else f"{stats['logs']} day(s) of nutrition, {stats['weights']} weight(s)"
        )
    else:
        stats = connectors_mod.import_workout_dir(get_store(), workspace.workout_dir)
        summary = (
            f"{stats['sessions']} séance(s)"
            if fr
            else f"{stats['sessions']} session(s)"
        )

    response = {
        "category": category,
        "filename": name,
        "bytes": stored["bytes"],
        "replaced": stored["replaced"],
        "summary": summary,
    }
    if category == "running":
        for key in (
            "imported",
            "duplicates",
            "skipped_no_gps",
            "skipped_unreadable",
            "skipped_unreadable_names",
        ):
            response[key] = stored.get(key, 0)
    return response


# ---------------------------------------------------------------------------
# wger (opt-in REST pull)
# ---------------------------------------------------------------------------
@app.get("/api/wger/status")
def api_wger_status() -> dict:
    """Whether a wger API token is configured.

    Only the presence of the token is reported: the value never leaves the
    server, the same rule the AI model keys follow.
    """
    return {
        "configured": wger_api.token_from_env() is not None,
        "base_url": wger_api.base_url_from_env(),
    }


@app.post("/api/wger/pull")
def api_wger_pull() -> dict:
    """Pull weight, nutrition and strength sessions from wger, once.

    This is the only outbound request the app makes on the athlete's behalf and
    it happens only when they press the button (ADR-0009). It reads, writes the
    usual export files and imports them through the file connectors, so the
    result is identical to dropping the same JSON by hand (ADR-0004).
    """
    token = wger_api.token_from_env()
    if token is None:
        raise HTTPException(
            status_code=503,
            detail=(
                f"No wger API token. Put {WGER_TOKEN_ENV} in .env "
                "(wger -> User settings -> API key) and restart the app."
            ),
        )
    try:
        return connectors_mod.import_wger(get_store(), token)
    except wger_api.WgerError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Account (hosted mode only)
# ---------------------------------------------------------------------------
def _identity_or_404() -> str:
    """The verified identity of the request; a bug in local mode, not a 401."""
    identity = current_identity()
    if identity is None:
        raise HTTPException(status_code=404, detail="Not found")
    return identity


@app.get("/api/account")
def api_account() -> dict:
    """The signed-in address and the handle of its workspace (no raw path)."""
    identity = _identity_or_404()
    return {"email": identity, "workspace": current_workspace().id[:8]}


def _write_workspace_archive(workspace: Workspace, target: Path) -> None:
    """Write the workspace's database and data files into one ZIP archive."""
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.write(workspace.db_path, arcname="coach.db")
        data_root = workspace.root / "data"
        for path in sorted(data_root.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=str(path.relative_to(workspace.root)))


@app.get("/api/account/export")
def api_account_export() -> FileResponse:
    """Download this workspace as one ZIP, built for this request only.

    The archive is temporary and removed after it has been sent, and is never
    cached by a proxy: it holds the athlete's health data.
    """
    workspace = current_workspace()
    get_store()  # open (and create) coach.db before it is archived
    handle = tempfile.NamedTemporaryFile(
        prefix="coach-export-", suffix=".zip", delete=False
    )
    handle.close()
    archive_path = Path(handle.name)
    try:
        _write_workspace_archive(workspace, archive_path)
    except BaseException:
        archive_path.unlink(missing_ok=True)
        raise
    return FileResponse(
        archive_path,
        media_type="application/zip",
        filename=f"coach-{workspace.id[:8]}.zip",
        headers={"Cache-Control": "no-store"},
        background=BackgroundTask(archive_path.unlink, missing_ok=True),
    )


def _require_json_content_type(request: Request) -> None:
    """Refuse a state-changing request whose body is not declared as JSON."""
    content_type = request.headers.get("content-type", "").lower()
    if not content_type.startswith("application/json"):
        raise HTTPException(status_code=415, detail="A JSON body is required")


def _require_same_origin(request: Request) -> None:
    """Refuse a state-changing request a browser marks as cross-site.

    There is no CSRF token layer, and the tunnel's session cookie may be
    SameSite=None, so a form or fetch from another site could otherwise reach
    a state-changing route. A missing header is allowed for non-browser
    clients, which cannot be driven by a third-party page.
    """
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site.strip().lower() not in (
        "same-origin",
        "none",
    ):
        raise HTTPException(status_code=403, detail="Cross-site request refused")


async def _json_object(request: Request) -> dict:
    """Decode a JSON object body, refusing invalid JSON or a non-object."""
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    return payload


@app.post("/api/account/delete")
async def api_account_delete(request: Request) -> dict:
    """Delete this identity's workspace: the directory and the cached store.

    It accepts only a JSON content type (a cross-origin form cannot send one
    without a CORS preflight it will not get) and refuses any Sec-Fetch-Site
    other than same-origin/none (see ``_require_same_origin``).
    """
    identity = _identity_or_404()
    _require_json_content_type(request)
    _require_same_origin(request)
    payload = await _json_object(request)
    confirm = payload.get("confirm")
    if not isinstance(confirm, str) or (
        confirm.strip().lower() != identity.strip().lower()
    ):
        raise HTTPException(
            status_code=400, detail="The confirmation does not match your address"
        )

    delete_workspace(identity)
    # A deleted workspace must not keep serving its parsed activity cache.
    with _lock:
        key = workspace_id(identity)
        _activities.pop(key, None)
        _activity_sources.pop(key, None)
        _file_activity_counts.pop(key, None)
        _signatures.pop(key, None)
        _activity_caches.pop(key, None)
    return {"ok": True}


# ---------------------------------------------------------------------------
# Coach roster sharing (hosted mode only, ADR-0014)
# ---------------------------------------------------------------------------
@app.get("/api/sharing/grants")
def api_sharing_grants() -> dict:
    """The athlete's own grants, active and revoked, with their last read."""
    _identity_or_404()
    return {"grants": sharing_mod.list_grants(get_store())}


@app.post("/api/sharing/grants")
async def api_sharing_create_grant(request: Request) -> dict:
    """Create a grant for a named coach address after explicit consent.

    Same-origin guard as /api/account/delete: a JSON content type and a
    Sec-Fetch-Site check of same-origin/none.
    """
    _identity_or_404()
    _require_json_content_type(request)
    _require_same_origin(request)
    payload = await _json_object(request)
    try:
        grant = sharing_mod.create_grant(
            get_store(),
            current_workspace().id,
            payload.get("coach_email"),
            payload.get("share_pain", False),
            payload.get("consent"),
        )
    except sharing_mod.SharingError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "grant": grant,
        "coach_known": sharing_mod.coach_known(grant["coach_email"]),
    }


@app.delete("/api/sharing/grants/{grant_id}")
def api_sharing_revoke_grant(grant_id: str, request: Request) -> dict:
    """Revoke one of the caller's own grants; idempotent once revoked.

    A DELETE carries no body, so the POST's JSON content-type check does not
    apply; the Sec-Fetch-Site check still does, the same anti-CSRF rule as
    /api/account/delete. A cross-origin form cannot issue DELETE and a
    cross-origin fetch would need a preflight it will not get.
    """
    _identity_or_404()
    _require_same_origin(request)
    if not sharing_mod.revoke_grant(get_store(), grant_id):
        raise HTTPException(status_code=404, detail="Grant not found")
    return {"ok": True}


@app.get("/api/roster")
def api_roster() -> dict:
    """The active grants held by the caller, one roster row per athlete.

    Recomputed from the workspaces on every request (no cross-request cache),
    so a revocation is effective on the next request without a restart.
    """
    identity = _identity_or_404()
    coach_id = workspace_id(identity)
    today = local_today()
    athletes = []
    for found in sharing_mod.iter_active_grants(coach_id):
        store = store_for(found.workspace.id)
        if store is None:
            # The athlete's workspace vanished between the scan and the open.
            continue
        excluded = store.excluded_activity_ids()
        activities = [
            activity
            for activity in scan_mod.scan_activities(found.workspace).values()
            if activity_mod.is_running(activity) and activity.id not in excluded
        ]
        row = roster_mod.roster_row(activities, store, today, found.grant)
        row["last_access_at"] = sharing_mod.record_access(store, found.grant["id"])
        athletes.append(row)
    athletes.sort(
        key=lambda row: (not row["flags"], row["name"].casefold(), row["grant_id"])
    )
    return {"athletes": athletes}


@app.get("/api/roster/{grant_id}")
def api_roster_athlete(grant_id: str) -> dict:
    """One athlete's allow-listed view for an active grant held by the caller.

    Unknown grant, revoked grant and someone else's grant all answer 404, so
    the route is not an oracle for who granted whom (ADR-0014).
    """
    identity = _identity_or_404()
    found = sharing_mod.find_active_grant(workspace_id(identity), grant_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Not found")
    store = store_for(found.workspace.id)
    if store is None:
        raise HTTPException(status_code=404, detail="Not found")
    excluded = store.excluded_activity_ids()
    activities = [
        activity
        for activity in scan_mod.scan_activities(found.workspace).values()
        if activity_mod.is_running(activity) and activity.id not in excluded
    ]
    today = local_today()
    view = roster_mod.athlete_view(activities, store, today, found.grant)
    sharing_mod.record_access(store, found.grant["id"])
    return view


# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------
@app.get("/privacy", include_in_schema=False)
def privacy_page() -> HTMLResponse:
    """Serve the French privacy notice as a JavaScript-free HTML page."""
    try:
        markdown = PRIVACY_NOTICE_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise HTTPException(status_code=404, detail="Privacy notice not found") from exc
    return HTMLResponse(
        privacy_mod.render_notice(markdown),
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/healthz")
def healthz() -> dict:
    """Liveness probe: no identity and no workspace, in both modes (ADR-0010)."""
    return {"ok": True}


# ---------------------------------------------------------------------------
# PWA: web app manifest and service worker (ADR-0013)
# ---------------------------------------------------------------------------
# The share target accepts the files Android hands to an installed PWA. The
# service worker reads the multipart payload and forwards each file as a raw
# body to /api/upload/running, so python-multipart stays unnecessary.
_WEB_MANIFEST: dict = {
    "name": "Coach Running",
    "short_name": "Coach",
    "description": (
        "Running dashboard and coaching: import GPX, TCX, KMZ or FIT activities, "
        "track training load and follow your plan."
    ),
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "orientation": "portrait",
    "theme_color": "#0b0e11",
    "background_color": "#0b0e11",
    "icons": [
        {
            "src": "/static/icons/icon-192.png",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/static/icons/icon-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/static/icons/icon-512-maskable.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
    ],
    "share_target": {
        "action": "/share-target",
        "method": "POST",
        "enctype": "multipart/form-data",
        "params": {
            "files": [
                {
                    "name": "files",
                    "accept": [
                        ".kmz",
                        ".gpx",
                        ".tcx",
                        ".fit",
                        ".zip",
                        "application/vnd.google-earth.kmz",
                        "application/gpx+xml",
                        "application/xml",
                        "application/zip",
                    ],
                }
            ]
        },
    },
}


@app.get("/manifest.webmanifest", include_in_schema=False)
def web_manifest() -> JSONResponse:
    """Serve the PWA manifest at a stable root path."""
    return JSONResponse(_WEB_MANIFEST, media_type="application/manifest+json")


_STATIC_ASSET_URL = re.compile(r"(/static/[^\"'?#\s]+\.(?:css|js))(?:\?[^\"'#\s]*)?")
_shell_version_state: dict[str, object] = {"key": None, "version": ""}


def _shell_version() -> str:
    """Short hash of the shell CSS/JS files (issue #21).

    Recomputed only when one of the files changes on disk (path, mtime or
    size), so a release that edits app.js, i18n.js or style.css gets a new
    address without restarting the process.
    """
    files = [STATIC_DIR / name for name in STATIC_SHELL_FILES]
    key = tuple(
        (
            str(path),
            path.stat().st_mtime_ns if path.is_file() else None,
            path.stat().st_size if path.is_file() else None,
        )
        for path in files
    )
    if _shell_version_state["key"] == key:
        return str(_shell_version_state["version"])
    digest = hashlib.sha256()
    for path in files:
        digest.update(path.name.encode("utf-8"))
        if path.is_file():
            digest.update(path.read_bytes())
    version = digest.hexdigest()[:STATIC_VERSION_LENGTH]
    _shell_version_state["key"] = key
    _shell_version_state["version"] = version
    return version


def _with_version(html: str, version: str) -> str:
    """Give every CSS/JS asset under /static/ a ?v=<version> address."""
    return _STATIC_ASSET_URL.sub(lambda m: f"{m.group(1)}?v={version}", html)


class _NoCacheStaticFiles(StaticFiles):
    """StaticFiles that tells browsers to revalidate scripts and styles.

    The ETag stays, so an unchanged file still costs only a short 304; a new
    address (?v=<hash>) always fetches the new bytes (issue #21).
    """

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        if path.lower().endswith((".js", ".css")):
            response.headers["Cache-Control"] = "no-cache"
        return response


@app.get("/sw.js", include_in_schema=False)
def service_worker() -> Response:
    """Serve the service worker from the root so its default scope is ``/``.

    The shell version is injected so the worker's cache name changes with the
    shell files and its precache matches the versioned addresses in the HTML.
    """
    source = (STATIC_DIR / "sw.js").read_text(encoding="utf-8")
    source = source.replace("__SHELL_VERSION__", _shell_version())
    return Response(
        source,
        media_type="text/javascript",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/api/data-version")
def api_data_version() -> dict:
    """Cheap fingerprint of the current workspace, polled by the UI."""
    workspace = current_workspace()
    version = hashlib.sha1(repr(_data_signature(workspace)).encode()).hexdigest()[:12]
    return {"version": version, "watcher_seconds": DATA_WATCH_SECONDS}


@app.post("/api/reload")
def api_reload() -> dict:
    workspace = current_workspace()
    with _lock:
        _rescan()
    return {"activities": len(_activities.get(workspace.id, {}))}


@app.get("/")
def index(request: Request, lang: str = "en") -> HTMLResponse:
    """Serve the single page, stamped with the deployment mode (ADR-0010).

    The frontend needs the mode to hide the coach and connector surfaces, and a
    data attribute on the document costs neither an endpoint nor a build step.
    ``data-coach="on"`` marks a hosted identity allowed to use the local coach
    (ADR-0015). ``?lang=fr`` stamps ``<html lang="fr">`` server-side so the
    language is testable without executing JavaScript (ADR-0011); the script
    resolves the browser and stored choice at runtime.
    """
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = _with_version(html, _shell_version())
    if is_server_mode():
        html = html.replace('data-mode="local"', 'data-mode="server"', 1)
        identity = request.headers.get(IDENTITY_HEADER, "")
        if llm_allowed_for(identity):
            html = html.replace(
                'data-mode="server"', 'data-mode="server" data-coach="on"', 1
            )
    if report_mod.resolve_lang(lang) == "fr":
        html = html.replace('<html lang="en"', '<html lang="fr"', 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


app.mount("/static", _NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static")
