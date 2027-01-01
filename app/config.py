"""Central configuration for the Coach Running application."""

import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# When packaged as a standalone app, keep user data in a writable home folder
# (the bundle itself is read-only on macOS/Windows). In development, use the
# project folder as before.
if getattr(sys, "frozen", False):
    APP_HOME = Path.home() / "CoachRunning"
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
else:
    APP_HOME = BASE_DIR
    RESOURCE_DIR = Path(__file__).resolve().parent

DATA_DIR = APP_HOME / "data"
DATA_RUNNING_DIR = DATA_DIR / "running"
DATA_WORKOUT_DIR = DATA_DIR / "workout"
DATA_NUTRITION_DIR = DATA_DIR / "nutrition"

# SQLite database (notes, goals, and future coaching data)
DB_PATH = APP_HOME / "coach.db"

# Non-secret model registry: base URLs, model names, and the *name* of the env
# var holding each key (never the key itself).
MODELS_FILE = APP_HOME / "models.json"
# Models added from the UI. Kept out of version control: it is user data.
LOCAL_MODELS_FILE = APP_HOME / "models.local.json"
# Where a key entered in the UI is written. Also gitignored, chmod 600.
ENV_FILE = APP_HOME / ".env"

# Folder of static assets served by the web server
STATIC_DIR = RESOURCE_DIR / "static"
# French privacy notice rendered by GET /privacy (issue #19). The Docker image
# copies this file to the same relative path; the app only reads it.
PRIVACY_NOTICE_PATH = BASE_DIR / "docs" / "privacy" / "NOTICE.fr.md"
# Shell files whose content changes must produce a new ?v=<hash> address in
# the served HTML and a new service-worker cache name (issue #21). The hash is
# computed once and refreshed whenever one of the files changes on disk.
STATIC_SHELL_FILES = ("app.js", "i18n.js", "style.css")
STATIC_VERSION_LENGTH = 10


def _load_dotenv() -> None:
    """Load an optional local .env file (KEY=value) without extra dependencies.

    Existing environment variables take precedence, so shell overrides win.
    """
    env_path = APP_HOME / ".env"
    if not env_path.exists():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()

# ---------------------------------------------------------------------------
# Deployment mode (ADR-0010)
# ---------------------------------------------------------------------------
# `local` is the single-user app: one workspace at APP_HOME, no identity.
# `server` is the hosted deployment where a tunnel identity selects a
# workspace. An unknown value is rejected rather than silently treated as
# `local`: a typo must never turn authentication off on a hosted instance.
COACH_MODE = os.environ.get("COACH_MODE", "local").strip().lower()
if COACH_MODE not in ("local", "server"):
    raise ValueError(f"COACH_MODE must be 'local' or 'server', got {COACH_MODE!r}")


def is_server_mode() -> bool:
    """True when the app runs the hosted, multi-user deployment (ADR-0010)."""
    return COACH_MODE == "server"


# IANA time zone used to group activities by local day (app/dates.py). Empty
# means the default: the machine's zone in local mode, Europe/Paris in server
# mode. An unknown name logs a warning and falls back to that default.
COACH_TIMEZONE = os.environ.get("COACH_TIMEZONE", "").strip()


# Where per-identity workspaces live. The folder is unused in local mode: the
# single workspace stays at APP_HOME so existing data keeps its exact paths.
COACH_DATA_ROOT = Path(os.environ.get("COACH_DATA_ROOT") or APP_HOME)
DATA_USERS_DIR = COACH_DATA_ROOT / "users"

# The tunnel authenticates the visitor and forwards the verified address in
# this header. Only `app/tenancy.py` reads it (ADR-0010).
IDENTITY_HEADER = os.environ.get(
    "IDENTITY_HEADER", "Cf-Access-Authenticated-User-Email"
)

# Canonical activity types that feed the running statistics. A file with a
# missing or unrecognised type is `unknown` and still counts as a run, so no
# existing activity loses its numbers when sport classification is added.
RUNNING_ACTIVITY_TYPES = frozenset(
    {"running", "trail_running", "street_running", "track_running", "unknown"}
)

# Speed threshold (m/s) below which a point is considered stationary
MOVING_SPEED_THRESHOLD = 0.3

# Maximum time (s) between two points to count as "moving" time
# (ignores large gaps without GPS points)
MAX_MOVING_GAP = 120.0

# Maximum number of [lat, lon] pairs in an activity summary's route_preview.
# Small enough to keep the list payload light, large enough to keep a loop
# recognisable as a thumbnail on Today.
ROUTE_PREVIEW_MAX_POINTS = 24

# ---------------------------------------------------------------------------
# Advanced analysis
# ---------------------------------------------------------------------------

# Reference distances for records / best efforts (meters)
BEST_EFFORT_DISTANCES = [
    (400, "400 m"),
    (1000, "1 km"),
    (1609, "1 mile"),
    (5000, "5 km"),
    (10000, "10 km"),
    (21097, "Half marathon"),
    (42195, "Marathon"),
]

# Pace zones (s/km). Bounds: min <= pace < max.
# Default "standard" zones; adjustable to the athlete's level.
PACE_ZONES = [
    {"name": "Z1 Recovery", "min": 390, "max": None, "color": "#94a3b8"},
    {"name": "Z2 Endurance", "min": 330, "max": 390, "color": "#3b82f6"},
    {"name": "Z3 Tempo", "min": 290, "max": 330, "color": "#10b981"},
    {"name": "Z4 Threshold", "min": 260, "max": 290, "color": "#f59e0b"},
    {"name": "Z5 VO2max", "min": 230, "max": 260, "color": "#f97316"},
    {"name": "Z6 Sprint", "min": 0, "max": 230, "color": "#ef4444"},
]

# Minimum altitude change (m) credited as elevation gain or loss. Altitude is
# smoothed first; a small threshold filters GPS noise. The change is accumulated
# from the last kept altitude, not from the previous sample, so the total is
# independent of the recording rate. One metre matches the reference exports
# best (about 3% below Strava against 11% at 2 m and 17% at 3 m).
ELEVATION_THRESHOLD_M = 1.0

# Grade-Adjusted Pace (GAP).
# The correction uses Minetti et al. (2002), "Energy cost of walking and running
# at extreme slopes", J Appl Physiol: the cost of running per metre rises with
# gradient and is fitted from -45% to +45%. The flat-equivalent speed is
#        v_flat = v * Cr(grade) / Cr(0)
# Grade is computed over at least GAP_WINDOW_M metres: a 1-3 m step carries more
# GPS altitude noise than slope.
GAP_WINDOW_M = 50.0
GAP_MAX_ABS_GRADE = 0.45  # outside Minetti's fitted range the grade is clamped
GAP_FACTOR_MIN = 0.45
GAP_FACTOR_MAX = 4.0

# Matched runs: detection of identical routes.
MATCH_CELL_DEG = 0.0008  # grid cell size (~60-90 m)
MATCH_JACCARD_THRESHOLD = 0.55  # minimum similarity (intersection/union)
MATCH_DISTANCE_RATIO = 0.25  # tolerated distance difference (25%)

# ---------------------------------------------------------------------------
# Coaching — training load & fitness (Banister / Coggan)
# ---------------------------------------------------------------------------

# Session-RPE load (RPE x minutes) and pace load (minutes in zone x weight)
# are different scales: a 60-minute run at RPE 7 is about 2.2x its pace load
# (docs/research/02-session-rpe.md, item 4). Dividing RPE load by this ratio
# expresses both sources in pace-load units. Once an athlete has at least
# RPE_CALIBRATION_RUNS runs carrying both values, the median of their own
# RPE load / pace load replaces the fixed ratio.
RPE_LOAD_RATIO_DEFAULT = 2.2
RPE_CALIBRATION_RUNS = 8

# Pace-zone weights for the pace-based load (Banister-TRIMP analog on pace).
# Zone index i -> weight i+1 (Z1 Recovery = 1 ... Z6 Sprint = 6).
PACE_ZONE_WEIGHTS = [1, 2, 3, 4, 5, 6]

# Heart-rate zones (% of HRmax) for the heart-rate-based load (ADR-0006).
# Edwards (1993) five-zone summated-HR model, reproduced in Foster et al.
# (2001) as the session-RPE criterion (docs/research/02-session-rpe.md): five
# bands of 50-60 .. 90-100% HRmax with multipliers 1..5. %HRmax is the reference
# because it needs no resting HR (unlike Karvonen %HRR / Banister TRIMP).
# Bounds: min <= pct < max. The top band is open-ended: an age-predicted HRmax
# is an estimate and fit athletes routinely exceed it, so clipping the hardest
# minutes would under-count the session. Values below the first band are
# ignored, not clamped.
HR_ZONES = [
    {"name": "Z1 Very easy", "min": 50.0, "max": 60.0, "color": "#94a3b8"},
    {"name": "Z2 Easy", "min": 60.0, "max": 70.0, "color": "#3b82f6"},
    {"name": "Z3 Moderate", "min": 70.0, "max": 80.0, "color": "#10b981"},
    {"name": "Z4 Hard", "min": 80.0, "max": 90.0, "color": "#f59e0b"},
    {"name": "Z5 Maximal", "min": 90.0, "max": None, "color": "#ef4444"},
]
# Linear weights 1..5 by zone index (Edwards 1993): minutes in zone i x weight
# i+1. Same "minutes x weight" unit as PACE_ZONE_WEIGHTS, so CTL/ATL/ACWR stay
# comparable across sources.
HR_ZONE_WEIGHTS = [1, 2, 3, 4, 5]

# Age-predicted maximal heart rate (bpm): Tanaka et al. (2001), "Age-predicted
# maximal heart rate revisited", J Am Coll Cardiol 37(1):153-156:
#     HRmax = 208 - 0.7 x age
# The fit covers ages 10-100 and sits closer to measured HRmax than 220 - age.
HR_MAX_AGE_INTERCEPT = 208.0
HR_MAX_AGE_COEF = 0.7
# A profile `max_hr` (bpm) overrides the prediction. Values outside this
# plausible range are treated as typos and fall through to the prediction.
HR_MAX_OVERRIDE_MIN_BPM = 100.0
HR_MAX_OVERRIDE_MAX_BPM = 230.0
# Live HR samples outside this range are sensor noise and are ignored.
HR_SAMPLE_MIN_BPM = 30.0
HR_SAMPLE_MAX_BPM = 230.0
# Used when the profile has neither a plausible `max_hr` nor a usable birth
# date: the athlete still gets HR-based load from their HR file, with a less
# accurate reference than a dated profile.
HR_MAX_DEFAULT_BPM = 185.0

# CTL / ATL time constants (days) — Coggan Performance Management Chart.
CTL_TAU_DAYS = 42.0
ATL_TAU_DAYS = 7.0

# Form (TSB) is "fresh" above this, "fatigued" below -this, neutral in between.
FORM_NEUTRAL_BAND = 5.0

# Plain form bands for the pre-race block: TSB below TSB_TIRED_BELOW reads
# "tired", above TSB_FRESH_ABOVE reads "fresh", the range between reads
# "neutral". Descriptive context for the race block, never a prediction.
TSB_TIRED_BELOW = -10.0
TSB_FRESH_ABOVE = 5.0

# Acute:chronic load ratio. Describes how fast load is changing; it is NOT a
# risk prediction (see docs/research/04-acwr.md and issue #5).
ACWR_ACUTE_DAYS = 7
ACWR_CHRONIC_DAYS = 28
# Bands: (name, lower_bound_inclusive, upper_bound_exclusive). None = unbounded.
# The labels describe the change, they do not judge the athlete.
ACWR_BANDS = [
    ("ramping_down", None, 0.8),
    ("steady", 0.8, 1.3),
    ("ramping_up", 1.3, 1.5),
    ("sharp_increase", 1.5, None),
]
# After this many days without a recorded activity the ratio is meaningless
# (a layoff would otherwise read as "ramping down").
ACWR_GAP_DAYS = 7
# How many days ahead a race plan is surfaced as the upcoming race status.
RACE_STATUS_WINDOW_DAYS = 14
# The form band is hidden until the moving averages have enough history to mean
# anything: starting from zero makes a normal athlete look "fatigued" for months.
CTL_CALIBRATION_DAYS = 42

# Intensity distribution (Seiler 2010 polarized training). Groups of pace zones
# (0-based indices): easy = Z1+Z2, moderate = Z3, hard = Z4+Z5+Z6.
INTENSITY_GROUPS = {
    "easy": {"zones": [0, 1], "color": "#3b82f6"},
    "moderate": {"zones": [2], "color": "#10b981"},
    "hard": {"zones": [3, 4, 5], "color": "#f97316"},
}
# Polarized ideal (80/20): ~80% easy; the remaining ~20% should favour hard work
# over the "grey zone" moderate, so we target 80/10/10.
INTENSITY_TARGET = {"easy": 0.80, "moderate": 0.10, "hard": 0.10}
INTENSITY_WEEKLY_DAYS = 7
INTENSITY_ROLLING_DAYS = 28

# VO2max & race prediction.
# Race prediction. Riegel's exponent was fitted over roughly 1.5-42 km, and
# extrapolation degrades quickly in both directions: a 400 m effort says little
# about a marathon, and a marathon says little about a 400 m.
PREDICTION_SEED_MIN_M = 3000.0
PREDICTION_SEED_MAX_M = 25000.0
PREDICTION_MIN_DISTANCE_M = 1500.0
PREDICTION_MIN_RATIO = 0.5
PREDICTION_MAX_RATIO = 4.0

# Riegel exponent: T2 = T1 * (D2 / D1)^RIEGEL_EXPONENT.
RIEGEL_EXPONENT = 1.06
# Target distances for race-time prediction (meters, label).
RACE_DISTANCES = [
    (400, "400 m"),
    (1000, "1 km"),
    (5000, "5 km"),
    (10000, "10 km"),
    (21097, "Half marathon"),
    (42195, "Marathon"),
]

# Plan generation (periodization).
PLAN_PROGRESSION = 1.10  # +10% weekly volume between weeks
PLAN_DELOAD_EVERY = 4  # deload every 4th week
PLAN_DELOAD_FACTOR = 0.6  # deload week = 60% of the previous build week
PLAN_RAMP_START = 0.6  # first week starts at 60% of the peak volume
# Race plans start from the runner's recent volume (never below this floor)
# rather than from 60% of a volume the runner is not doing yet.
PLAN_MIN_START_WEEKLY_MIN = 60.0
PLAN_EASY_FRACTION = 0.80  # 80/20 distribution
PLAN_HARD_FRACTION = 0.20
PLAN_LONG_RUN_FRACTION = 0.28  # long run ≈ 28% of the weekly volume
# The long run must be the longest run of the week: only one easy run can be
# squeezed below it when the ratio leaves the long run at least 25% longer.
PLAN_LONG_TO_EASY_RATIO = 1.25
# Floor used to avoid zero-minute sessions without distorting low-volume weeks.
PLAN_MIN_SESSION_MIN = 1
PLAN_DEFAULT_WEEKS = 12
PLAN_MAX_WEEKS = 24
PLAN_DEFAULT_SESSIONS = 4
PLAN_MIN_SESSIONS = 3
PLAN_MAX_SESSIONS = 6
PLAN_DEFAULT_WEEKLY_MIN = 180.0  # fallback weekly volume (minutes) when no data
# Representative pace (s/km) per workout type, derived from PACE_ZONES midpoints.
WORKOUT_PACES = {
    "recovery": 420,  # Z1 (~7:00/km)
    "easy": 360,  # Z2 (~6:00/km)
    "long_run": 360,  # Z2 (~6:00/km)
    "tempo": 275,  # Z3–Z4 (~4:35/km)
    "intervals": 245,  # Z4–Z5 (~4:05/km)
}
# Pace zone labels per workout type (for the plan UI).
WORKOUT_ZONES = {
    "recovery": "Z1",
    "easy": "Z2",
    "long_run": "Z2",
    "tempo": "Z3–Z4",
    "intervals": "Z4–Z5",
}
# Suggested peak weekly volume (km) per race distance, used as a floor when the
# athlete has too little recent data to infer volume from history.
RACE_WEEKLY_VOLUME_KM = {
    400: 25,
    1000: 25,
    5000: 30,
    10000: 45,
    21097: 60,
    42195: 85,
}

# ---------------------------------------------------------------------------
# Coaching — optional LLM assistant (opt-in)
# ---------------------------------------------------------------------------
# The coach is only enabled when COACH_LLM_BASE_URL and/or COACH_LLM_API_KEY are
# set. When unset, the app stays fully local and only the deterministic insight
# cards are available. Point the base URL at a local Ollama / LM Studio server
# (e.g. http://127.0.0.1:11434/v1) to keep all data on the machine.
_LLM_BASE_URL_ENV = os.environ.get("COACH_LLM_BASE_URL")
_LLM_API_KEY_ENV = os.environ.get("COACH_LLM_API_KEY")

LLM_BASE_URL = _LLM_BASE_URL_ENV or "https://api.openai.com/v1"
LLM_API_KEY = _LLM_API_KEY_ENV or ""
LLM_MODEL = os.environ.get("COACH_LLM_MODEL", "gpt-4o-mini")
LLM_ENABLED = bool(_LLM_BASE_URL_ENV or _LLM_API_KEY_ENV)
LLM_TIMEOUT_S = float(os.environ.get("COACH_LLM_TIMEOUT_S", "60"))
# How many times the coach may call tools before it must answer.
LLM_MAX_TOOL_ROUNDS = int(os.environ.get("COACH_LLM_MAX_TOOL_ROUNDS", "4"))
LLM_MAX_TOKENS = int(os.environ.get("COACH_LLM_MAX_TOKENS", "900"))
LLM_TEMPERATURE = float(os.environ.get("COACH_LLM_TEMPERATURE", "0.4"))
LLM_HISTORY_TURNS = int(os.environ.get("COACH_LLM_HISTORY_TURNS", "8"))
LLM_CONTEXT_MAX_CHARS = int(os.environ.get("COACH_LLM_CONTEXT_MAX_CHARS", "14000"))
# User-Agent sent with coach requests. urllib defaults to "Python-urllib/3.x",
# which Cloudflare-fronted gateways reject with "error code: 1010" before the
# request ever reaches the model. Any explicit value gets through.
LLM_USER_AGENT = "coach-running/1.0"

# Hosted mode (ADR-0015): the server offers exactly one admin-configured model,
# and only to the addresses listed in COACH_LLM_EMAILS (comma-separated, read
# from the host environment, never git). Empty = coach disabled. The default is
# the remote Gemma 4 31B: the 2014 mini's CPU measured minutes per call on the
# local `ollama-mini` entry, which stays configured for the next host.
SERVER_LLM_MODEL_ID = os.environ.get("COACH_LLM_SERVER_MODEL", "gemma-4-31b")
SERVER_LLM_ALLOWED_EMAILS = frozenset(
    part.strip().lower()
    for part in os.environ.get("COACH_LLM_EMAILS", "").split(",")
    if part.strip()
)


def llm_allowed_for(identity: str) -> bool:
    """True when this identity may use the LLM coach (ADR-0015).

    Local mode has a single owner and no identity: the coach is always offered.
    Hosted mode requires the address to appear in the admin allow-list.
    """
    if not is_server_mode():
        return True
    return (identity or "").strip().lower() in SERVER_LLM_ALLOWED_EMAILS


# ---------------------------------------------------------------------------
# Post-run feedback (subjective enrichment of a run)
# ---------------------------------------------------------------------------
FEEDBACK_SESSION_TYPES = (
    "recovery",
    "easy",
    "long",
    "tempo",
    "intervals",
    "race",
    "other",
)
FEEDBACK_SURFACES = ("road", "trail", "track", "treadmill", "mixed")
FEEDBACK_COMPLETION = ("full", "partial", "aborted")
FEEDBACK_PAIN_LOCATIONS = (
    "knee",
    "shin",
    "calf",
    "achilles",
    "foot",
    "ankle",
    "hip",
    "hamstring",
    "quad",
    "back",
    "other",
)
FEEDBACK_PAIN_SIDES = ("left", "right", "both")
# Conditions during the run. Heat is the most common reason a pace that felt
# hard looks easy on paper.
FEEDBACK_CONDITIONS = ("", "cool", "temperate", "warm", "hot", "humid")
FEEDBACK_PAIN_TIMINGS = ("during", "after", "next_morning", "multiple")
FEEDBACK_PAIN_TRENDS = ("better", "same", "worse")
FEEDBACK_SCALE_MIN = 1
FEEDBACK_SCALE_MAX = 5
FEEDBACK_PAIN_SEVERITY_MAX = 10

# ---------------------------------------------------------------------------
# Support sessions (strength, mobility, cross-training, rest)
# ---------------------------------------------------------------------------
SESSION_KINDS = ("strength", "mobility", "cross", "rest", "physio", "other")
SESSION_STATUS = ("planned", "completed", "skipped")
SESSION_BODY_AREAS = (
    # lower body
    "glutes",
    "quads",
    "hamstrings",
    "calves",
    "achilles",
    "hip",
    "hip_flexors",
    "adductors",
    "abductors",
    "ankle",
    "foot",
    # core / trunk
    "core",
    "obliques",
    "back",
    # upper body
    "chest",
    "shoulders",
    "biceps",
    "triceps",
    "forearms",
    "lats",
    "neck",
)
# Relative load weight per kind: support_load = RPE x minutes x weight.
# Kept separate from the running load so ACWR stays running-only.
SUPPORT_LOAD_WEIGHTS = {
    "strength": 0.6,
    "mobility": 0.2,
    "cross": 0.8,
    "rest": 0.0,
    "physio": 0.2,
    "other": 0.4,
}
# Taper: the last weeks before a race cut volume while keeping some intensity.
# Factors are relative to the last build week, so the plan steps down rather
# than simply flattening.
PLAN_TAPER_WEEKS = 2
PLAN_TAPER_FACTORS = (0.75, 0.55)
# Tempo and interval sessions are dropped in this many days before the race
# (the race week taper keeps easy/recovery time only).
PLAN_RACE_NO_QUALITY_DAYS = 3

# Which weekday each running session gets (0 = Monday). Day 0 is the rest day
# and day 6 the long run; the two hard sessions never share a day. An easy run
# may share a day with mobility or strength — that is normal practice.
PLAN_RUN_DAYS = {
    3: {"easy": [1], "tempo": [3], "long_run": [6]},
    4: {"easy": [1], "tempo": [3], "recovery": [5], "long_run": [6]},
    5: {"easy": [1], "intervals": [2], "tempo": [4], "recovery": [5], "long_run": [6]},
    6: {
        "easy": [1, 3],
        "intervals": [2],
        "tempo": [4],
        "recovery": [5],
        "long_run": [6],
    },
}

# Default support sessions inserted by the plan generator (day_offset 0 = Mon).
PLAN_SUPPORT_DEFAULTS = (
    {
        "key": "rest_day",
        "kind": "rest",
        "day_offset": 0,
        "duration_min": 0,
        "rpe": 0,
        "title": "Rest day",
        "focus": (),
    },
    {
        "key": "strength_lower_core",
        "kind": "strength",
        "day_offset": 1,
        "duration_min": 45,
        "rpe": 6,
        "title": "Strength: lower body + core",
        "focus": ("glutes", "core", "hamstrings"),
    },
    {
        "key": "mobility_hips_ankles",
        "kind": "mobility",
        "day_offset": 2,
        "duration_min": 20,
        "rpe": 2,
        "title": "Mobility: hips + ankles",
        "focus": ("hip", "ankle"),
    },
    {
        "key": "strength_posterior_calves",
        "kind": "strength",
        "day_offset": 4,
        "duration_min": 40,
        "rpe": 5,
        "title": "Strength: posterior chain + calves",
        "focus": ("glutes", "calves", "back"),
    },
    {
        "key": "mobility_calves_feet",
        "kind": "mobility",
        "day_offset": 5,
        "duration_min": 20,
        "rpe": 2,
        "title": "Mobility: calves + feet",
        "focus": ("calves", "foot"),
    },
)

# ---------------------------------------------------------------------------
# Fuel & recovery (optional daily check-in)
# ---------------------------------------------------------------------------
NUTRITION_ENERGY_MIN = 1
NUTRITION_ENERGY_MAX = 5
NUTRITION_HYDRATION_MAX_L = 10.0
SUPPLEMENT_FREQUENCIES = (
    "daily",
    "5x_week",
    "3x_week",
    "2x_week",
    "weekly",
    "as_needed",
)
# A weight loss faster than this (% of body weight per week) is flagged.
WEIGHT_LOSS_WARN_PCT_PER_WEEK = 1.0
# Daily steps: below these thresholds the athlete is considered sedentary.
STEPS_SEDENTARY_WARN = 5000
STEPS_SEDENTARY_HIGH = 2500

# ---------------------------------------------------------------------------
# File uploads (drag and drop into the UI)
# ---------------------------------------------------------------------------
# Each data folder only accepts the formats its importer understands, so a file
# can never land somewhere nothing will read it.
UPLOAD_ALLOWED_EXTENSIONS = {
    # A ZIP bundles a season exported at once (ADR-0010); the archive is
    # unpacked and only the activity formats inside it are kept. Strava keeps
    # some activities as gzip-compressed GPX/TCX/FIT; those are accepted too and
    # stored unzipped.
    "running": (
        ".kmz",
        ".gpx",
        ".gpx.gz",
        ".tcx",
        ".tcx.gz",
        ".fit",
        ".fit.gz",
        ".zip",
    ),
    "nutrition": (".csv", ".json", ".zip"),
    "workout": (".csv", ".json"),
}
UPLOAD_DIRECTORIES = {
    "running": DATA_RUNNING_DIR,
    "nutrition": DATA_NUTRITION_DIR,
    "workout": DATA_WORKOUT_DIR,
}
# Refuse anything larger than this: an activity export is a few MB at most, and
# reading an unbounded body into memory would be a denial-of-service vector.
UPLOAD_MAX_BYTES = 50 * 1024 * 1024
# ZIP archives are unpacked in memory-bounded fashion. GPX text compresses
# well, so the expanded total is allowed to exceed the compressed cap, but only
# by a fixed factor: an archive must not expand into a disk-filling bomb.
UPLOAD_ZIP_MAX_BYTES = 4 * UPLOAD_MAX_BYTES
# One archive is a season of exports, not a backup: a few hundred activity
# files. Photos and other non-activity members are counted only against the
# higher total cap, checked before any member is read.
UPLOAD_ZIP_MAX_ENTRIES = 500
UPLOAD_ZIP_MAX_TOTAL_ENTRIES = 20_000
# FIT records are only a few bytes each, so a file under UPLOAD_MAX_BYTES could
# otherwise expand into millions of track points in memory. Real activities
# stay far below this (a 24-hour file at 1 Hz is about 86,000 points).
FIT_MAX_RECORDS = 2_000_000

# ---------------------------------------------------------------------------
# Injury episodes and exercise correlation
# ---------------------------------------------------------------------------
# Two pain reports in the same place, less than this many days apart, belong to
# the same episode.
INJURY_EPISODE_GAP_DAYS = 21
# An episode with no report for this long is considered settled.
INJURY_ACTIVE_DAYS = 14
# How far back to look for a strength session that could explain a pain report.
INJURY_LOOKBACK_HOURS = 48
# Only sessions at least this hard are considered (1-10 RPE).
INJURY_SESSION_MIN_RPE = 7

# ---------------------------------------------------------------------------
# Automatic import
# ---------------------------------------------------------------------------
# How often the server looks for new files in data/. Set to 0 to disable the
# watcher and keep the manual reload button only. Ten seconds is imperceptible
# for a sync tool and costs one directory stat per folder.
DATA_WATCH_SECONDS = 10

# ---------------------------------------------------------------------------
# wger REST API (opt-in pull, never called by the server)
# ---------------------------------------------------------------------------
# wger (https://wger.de, AGPL, self-hostable) stores weight, nutrition and
# strength training behind a documented API at /api/v2/. `python -m
# app.connectors.wger_api` pulls it once, on demand, and writes ordinary export
# files into data/ that the usual connectors import (ADR-0004). The running app
# still talks to nobody but the map tiles and the configured AI coach (ADR-0005).
WGER_BASE_URL = "https://wger.de"
# A self-hosted instance is selected by setting this variable, not by editing
# the code.
WGER_BASE_URL_ENV = "WGER_BASE_URL"
# Name of the variable holding the personal API token (wger -> User settings ->
# API key). Read from the environment; never stored, logged or written to disk.
WGER_TOKEN_ENV = "WGER_TOKEN"
# wger paginates at 20 elements by default; a multi-year diary is a handful of
# requests at this page size instead of hundreds.
WGER_PAGE_LIMIT = 200
# Ingredients are resolved with ?id__in=, which puts the ids in the URL. Beyond
# this the URL gets long and the server slow, so the ids are batched.
WGER_INGREDIENT_BATCH = 50
WGER_TIMEOUT_S = 30.0

# ---------------------------------------------------------------------------
# Load interpretation
# ---------------------------------------------------------------------------
# Session-RPE load and pace-based load are different scales. A ratio outside
# this band means the athlete found the session much harder (or easier) than the
# pace alone suggests: heat, fatigue, illness, or a bad day.
LOAD_DIVERGENCE_LOW = 0.7
LOAD_DIVERGENCE_HIGH = 1.4
# Ignore trivial sessions, where the ratio is meaningless.
LOAD_DIVERGENCE_MIN_LOAD = 15.0

# Rough load weight per running workout type, used only to project a plan:
# session load = duration_min x weight. Ordered like the pace-zone weights.
WORKOUT_LOAD_WEIGHTS = {
    "recovery": 1.0,
    "easy": 2.0,
    "long_run": 2.0,
    "tempo": 4.0,
    "intervals": 5.0,
    "race": 5.0,
}

# ---------------------------------------------------------------------------
# Critical speed and durability
# ---------------------------------------------------------------------------
# Performances used to fit the speed-duration model d = CS*t + D'. Very short
# efforts are dominated by acceleration, very long ones by fuelling.
CRITICAL_SPEED_MIN_S = 120.0
CRITICAL_SPEED_MAX_S = 3600.0
# A run must be at least this long before a fade index means anything.
FADE_MIN_DISTANCE_M = 8000.0
# Runs compared to report a trend.
FADE_TREND_RUNS = 5

# ---------------------------------------------------------------------------
# Insight thresholds (rule_based_insights)
# ---------------------------------------------------------------------------
# These were inline in the coaching module. Keeping them here means the advice
# and the panel that explains it read from one source.
INSIGHT_TSB_FATIGUE = -20.0
INSIGHT_TSB_FRESH = 15.0
INSIGHT_MODERATE_MAX_PCT = 25.0
INSIGHT_MODERATE_OK_PCT = 15.0
INSIGHT_HARD_MIN_PCT = 5.0
INSIGHT_EASY_MIN_PCT = 70.0
INSIGHT_EASY_MAX_PCT = 88.0
INSIGHT_EASY_HIGH_PCT = 85.0
INSIGHT_WEEKLY_LOAD_INCREASE = 1.3
INSIGHT_TRAINING_GAP_DAYS = 7
INSIGHT_PAIN_RUNS = 2
INSIGHT_READINESS_LOW = 2.5
INSIGHT_ENERGY_LOW = 2.0
INSIGHT_NUTRITION_LOGS_MIN = 3
INSIGHT_SUPPLEMENT_DAYS_MIN = 1
INSIGHT_SUPPORT_SESSIONS_MIN = 3

# ---------------------------------------------------------------------------
# Coach roster sharing (ADR-0014)
# ---------------------------------------------------------------------------
# Opaque grant ids: secrets.token_urlsafe(GRANT_ID_BYTES). The id is the only
# handle a coach ever holds, so it must not be guessable.
GRANT_ID_BYTES = 16
# Version of the consent wording the athlete accepts when creating a grant.
# Change it whenever the list of shared fields or the notice sentence changes:
# the grant records the version the athlete actually agreed to.
SHARING_CONSENT_VERSION = "2026-12-21"
# Window of the roster row's run count and distance ("runs_7d", "distance_7d_m").
ROSTER_WINDOW_DAYS = 7
# Number of recent activity rows in the coach's athlete view.
ROSTER_ACTIVITY_LIMIT = 10
# Window of the opt-in pain flag: "reported pain in the last N days".
PAIN_FLAG_DAYS = 14
# Pain reports inside that window that raise the recurring-pain flag.
PAIN_FLAG_RECURRING_REPORTS = 2
