"""Persistence for notes, goals, profile, weight, shoes, RPE and plans."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class Store:
    """Small SQLite access layer, with no external dependency."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _ensure_column(self, table: str, column: str, ddl: str) -> None:
        """Add a column to an existing table (idempotent migration)."""
        existing = {row[1] for row in self._conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS notes (
                    activity_id TEXT PRIMARY KEY,
                    note        TEXT NOT NULL DEFAULT '',
                    updated_at  TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS goals (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    period     TEXT NOT NULL,   -- weekly | monthly | yearly
                    metric     TEXT NOT NULL,   -- distance | time | elevation
                    target     REAL NOT NULL,   -- canonical unit (m, s, m)
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS profile (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS weights (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    date       TEXT NOT NULL,
                    weight_kg  REAL NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS shoes (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    name         TEXT NOT NULL,
                    notes        TEXT NOT NULL DEFAULT '',
                    threshold_km REAL NOT NULL DEFAULT 600,
                    initial_km   REAL NOT NULL DEFAULT 0,
                    retired      INTEGER NOT NULL DEFAULT 0,
                    created_at   TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_shoe (
                    activity_id TEXT PRIMARY KEY,
                    shoe_id     INTEGER NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_exclusions (
                    activity_id TEXT PRIMARY KEY,
                    excluded_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_rpe (
                    activity_id TEXT PRIMARY KEY,
                    rpe         INTEGER NOT NULL,
                    updated_at  TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS plans (
                    id               INTEGER PRIMARY KEY AUTOINCREMENT,
                    name             TEXT NOT NULL,
                    goal_description TEXT NOT NULL DEFAULT '',
                    weeks            INTEGER NOT NULL,
                    data             TEXT NOT NULL,
                    created_at       TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_feedback (
                    activity_id   TEXT PRIMARY KEY,
                    session_type  TEXT NOT NULL DEFAULT '',
                    surface       TEXT NOT NULL DEFAULT '',
                    completed     TEXT NOT NULL DEFAULT '',
                    readiness     INTEGER,
                    sleep_quality INTEGER,
                    stress        INTEGER,
                    legs          INTEGER,
                    pain          INTEGER NOT NULL DEFAULT 0,
                    pain_location TEXT NOT NULL DEFAULT '',
                    pain_side     TEXT NOT NULL DEFAULT '',
                    pain_severity INTEGER,
                    pain_timing   TEXT NOT NULL DEFAULT '',
                    pain_trend    TEXT NOT NULL DEFAULT '',
                    is_race       INTEGER NOT NULL DEFAULT 0,
                    extra         TEXT NOT NULL DEFAULT '{}'
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    date         TEXT NOT NULL,
                    time         TEXT NOT NULL DEFAULT '',
                    kind         TEXT NOT NULL,
                    title        TEXT NOT NULL DEFAULT '',
                    template_key TEXT NOT NULL DEFAULT '',
                    duration_min INTEGER,
                    rpe          INTEGER,
                    focus        TEXT NOT NULL DEFAULT '[]',
                    notes        TEXT NOT NULL DEFAULT '',
                    status       TEXT NOT NULL DEFAULT 'completed',
                    source       TEXT NOT NULL DEFAULT 'manual',
                    plan_id      INTEGER,
                    created_at   TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS session_exercises (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id INTEGER NOT NULL,
                    name       TEXT NOT NULL,
                    sets       INTEGER,
                    reps       INTEGER,
                    weight_kg  REAL,
                    duration_s INTEGER,
                    notes      TEXT NOT NULL DEFAULT '',
                    position   INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_session_exercises_session
                ON session_exercises (session_id, position)
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS injury_verdicts (
                    location        TEXT NOT NULL,
                    side            TEXT NOT NULL DEFAULT '',
                    pain_first_date TEXT NOT NULL,
                    verdict         TEXT NOT NULL,
                    updated_at      TEXT NOT NULL,
                    PRIMARY KEY (location, side, pain_first_date)
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS supplements (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    name       TEXT NOT NULL,
                    dose       TEXT NOT NULL DEFAULT '',
                    frequency  TEXT NOT NULL DEFAULT 'daily',
                    active     INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS nutrition_log (
                    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                    date               TEXT NOT NULL UNIQUE,
                    hydration_l        REAL,
                    energy             INTEGER,
                    appetite           INTEGER,
                    steps              INTEGER,
                    fueling_before     INTEGER NOT NULL DEFAULT 0,
                    fueling_during     INTEGER NOT NULL DEFAULT 0,
                    fueling_after      INTEGER NOT NULL DEFAULT 0,
                    fueling_notes      TEXT NOT NULL DEFAULT '',
                    supplements_taken  TEXT NOT NULL DEFAULT '[]',
                    notes              TEXT NOT NULL DEFAULT '',
                    macros             TEXT NOT NULL DEFAULT '{}',
                    created_at         TEXT NOT NULL
                )
                """
            )
            self._ensure_column(
                "activity_feedback", "conditions", "TEXT NOT NULL DEFAULT ''"
            )
            # Kilometres already run before the pair was added (issue #39).
            self._ensure_column("shoes", "initial_km", "REAL NOT NULL DEFAULT 0")
            # Stable template key for plan-generated support sessions (#24).
            self._ensure_column("sessions", "template_key", "TEXT NOT NULL DEFAULT ''")
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS file_imports (
                    path        TEXT PRIMARY KEY,
                    kind        TEXT NOT NULL,
                    mtime_ns    INTEGER NOT NULL,
                    size        INTEGER NOT NULL,
                    imported_at TEXT NOT NULL
                )
                """
            )
            # Lightweight migrations for databases created before these columns.
            self._ensure_column("nutrition_log", "macros", "TEXT NOT NULL DEFAULT '{}'")
            self._ensure_column("nutrition_log", "steps", "INTEGER")
            # Coach roster sharing (ADR-0014): additive, so existing databases
            # gain the tables on their next open with no backfill.
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS grants (
                    id              TEXT PRIMARY KEY,
                    coach_email     TEXT NOT NULL,
                    coach_id        TEXT NOT NULL,
                    share_pain      INTEGER NOT NULL DEFAULT 0,
                    consent_version TEXT NOT NULL,
                    created_at      TEXT NOT NULL,
                    revoked_at      TEXT
                )
                """
            )
            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_grants_coach ON grants (coach_id)
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS grant_access (
                    grant_id  TEXT NOT NULL,
                    day       TEXT NOT NULL,
                    first_at  TEXT NOT NULL,
                    last_at   TEXT NOT NULL,
                    reads     INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (grant_id, day)
                )
                """
            )

    def _ensure_column(self, table: str, column: str, ddl: str) -> None:
        cols = [
            r["name"]
            for r in self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        ]
        if column not in cols:
            with self._conn:
                self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")

    # ------------------------------------------------------------------
    # Notes
    # ------------------------------------------------------------------
    def get_note(self, activity_id: str) -> str:
        row = self._conn.execute(
            "SELECT note FROM notes WHERE activity_id = ?", (activity_id,)
        ).fetchone()
        return row["note"] if row else ""

    def set_note(self, activity_id: str, note: str) -> None:
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO notes (activity_id, note, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(activity_id) DO UPDATE SET
                    note = excluded.note,
                    updated_at = excluded.updated_at
                """,
                (activity_id, note, updated_at),
            )

    def all_notes(self) -> dict[str, str]:
        rows = self._conn.execute("SELECT activity_id, note FROM notes").fetchall()
        return {r["activity_id"]: r["note"] for r in rows}

    # ------------------------------------------------------------------
    # Activity exclusions and per-activity cleanup
    # ------------------------------------------------------------------
    def excluded_activity_ids(self) -> set[str]:
        """Activity ids the athlete excluded from every running aggregate."""
        rows = self._conn.execute(
            "SELECT activity_id FROM activity_exclusions"
        ).fetchall()
        return {row["activity_id"] for row in rows}

    def set_activity_excluded(self, activity_id: str, excluded: bool) -> None:
        """Exclude or re-include one activity; reversible, keyed by id."""
        with self._conn:
            if excluded:
                self._conn.execute(
                    """
                    INSERT INTO activity_exclusions (activity_id, excluded_at)
                    VALUES (?, ?)
                    ON CONFLICT(activity_id) DO UPDATE SET
                        excluded_at = excluded.excluded_at
                    """,
                    (activity_id, datetime.now(timezone.utc).isoformat()),
                )
            else:
                self._conn.execute(
                    "DELETE FROM activity_exclusions WHERE activity_id = ?",
                    (activity_id,),
                )

    def delete_activity_data(self, activity_id: str) -> None:
        """Remove every row attached to an activity after its file is deleted."""
        with self._conn:
            for table in (
                "notes",
                "activity_rpe",
                "activity_feedback",
                "activity_shoe",
                "activity_exclusions",
            ):
                self._conn.execute(
                    f"DELETE FROM {table} WHERE activity_id = ?", (activity_id,)
                )

    # ------------------------------------------------------------------
    # Goals
    # ------------------------------------------------------------------
    def add_goal(self, period: str, metric: str, target: float) -> int:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO goals (period, metric, target, created_at) VALUES (?, ?, ?, ?)",
                (period, metric, target, created_at),
            )
        return cur.lastrowid

    def update_goal(
        self, goal_id: int, period: str, metric: str, target: float
    ) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE goals SET period = ?, metric = ?, target = ? WHERE id = ?",
                (period, metric, target, goal_id),
            )

    def delete_goal(self, goal_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM goals WHERE id = ?", (goal_id,))

    def list_goals(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT id, period, metric, target, created_at FROM goals ORDER BY id"
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Profile
    # ------------------------------------------------------------------
    def get_profile(self) -> dict[str, str]:
        # Positional access rather than r["key"]: it works whether the row
        # factory is Row or a bare tuple, and cannot raise a confusing
        # "tuple index out of range" under concurrent use.
        rows = self._conn.execute("SELECT key, value FROM profile").fetchall()
        return {row[0]: row[1] for row in rows}

    def set_profile(self, values: dict[str, str]) -> None:
        with self._conn:
            for key, value in values.items():
                self._conn.execute(
                    """
                    INSERT INTO profile (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, str(value)),
                )

    # ------------------------------------------------------------------
    # Weight
    # ------------------------------------------------------------------
    def add_weight(self, date: str, weight_kg: float) -> int:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO weights (date, weight_kg, created_at) VALUES (?, ?, ?)",
                (date, weight_kg, created_at),
            )
        return cur.lastrowid

    def delete_weight(self, weight_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM weights WHERE id = ?", (weight_id,))

    def list_weights(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT id, date, weight_kg FROM weights ORDER BY date DESC, id DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Shoes
    # ------------------------------------------------------------------
    def add_shoe(
        self, name: str, notes: str, threshold_km: float, initial_km: float = 0.0
    ) -> int:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO shoes (
                    name, notes, threshold_km, initial_km, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (name, notes, threshold_km, initial_km, created_at),
            )
        return cur.lastrowid

    def update_shoe(
        self,
        shoe_id: int,
        name: str,
        notes: str,
        threshold_km: float,
        retired: int,
        initial_km: float | None = None,
    ) -> None:
        with self._conn:
            if initial_km is None:
                self._conn.execute(
                    """
                    UPDATE shoes SET
                        name = ?, notes = ?, threshold_km = ?, retired = ?
                    WHERE id = ?
                    """,
                    (name, notes, threshold_km, retired, shoe_id),
                )
            else:
                self._conn.execute(
                    """
                    UPDATE shoes SET
                        name = ?, notes = ?, threshold_km = ?, initial_km = ?,
                        retired = ?
                    WHERE id = ?
                    """,
                    (name, notes, threshold_km, initial_km, retired, shoe_id),
                )

    def delete_shoe(self, shoe_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM shoes WHERE id = ?", (shoe_id,))
            self._conn.execute(
                "DELETE FROM activity_shoe WHERE shoe_id = ?", (shoe_id,)
            )

    def list_shoes(self) -> list[dict]:
        rows = self._conn.execute(
            """
            SELECT id, name, notes, threshold_km, initial_km, retired, created_at
            FROM shoes ORDER BY id
            """
        ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Activity -> shoe assignment
    # ------------------------------------------------------------------
    def set_activity_shoe(self, activity_id: str, shoe_id: int | None) -> None:
        with self._conn:
            if shoe_id is None:
                self._conn.execute(
                    "DELETE FROM activity_shoe WHERE activity_id = ?", (activity_id,)
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO activity_shoe (activity_id, shoe_id) VALUES (?, ?)
                    ON CONFLICT(activity_id) DO UPDATE SET shoe_id = excluded.shoe_id
                    """,
                    (activity_id, shoe_id),
                )

    def get_activity_shoe(self, activity_id: str) -> int | None:
        row = self._conn.execute(
            "SELECT shoe_id FROM activity_shoe WHERE activity_id = ?", (activity_id,)
        ).fetchone()
        return row["shoe_id"] if row else None

    def activity_shoe_map(self) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT activity_id, shoe_id FROM activity_shoe"
        ).fetchall()
        return {r["activity_id"]: r["shoe_id"] for r in rows}

    # ------------------------------------------------------------------
    # RPE (session Rating of Perceived Exertion, Foster 1-10 scale)
    # ------------------------------------------------------------------
    def get_rpe(self, activity_id: str) -> Optional[int]:
        row = self._conn.execute(
            "SELECT rpe FROM activity_rpe WHERE activity_id = ?", (activity_id,)
        ).fetchone()
        return row["rpe"] if row else None

    def set_rpe(self, activity_id: str, rpe: Optional[int]) -> None:
        updated_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            if rpe is None:
                self._conn.execute(
                    "DELETE FROM activity_rpe WHERE activity_id = ?", (activity_id,)
                )
            else:
                self._conn.execute(
                    """
                    INSERT INTO activity_rpe (activity_id, rpe, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(activity_id) DO UPDATE SET
                        rpe = excluded.rpe,
                        updated_at = excluded.updated_at
                    """,
                    (activity_id, rpe, updated_at),
                )

    def all_rpe(self) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT activity_id, rpe FROM activity_rpe"
        ).fetchall()
        return {r["activity_id"]: r["rpe"] for r in rows}

    # ------------------------------------------------------------------
    # Plans
    # ------------------------------------------------------------------
    def add_plan(self, name: str, goal_description: str, weeks: int, data: dict) -> int:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO plans (name, goal_description, weeks, data, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (name, goal_description, weeks, json.dumps(data), created_at),
            )
        return cur.lastrowid

    def get_plan(self, plan_id: int) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT id, name, goal_description, weeks, data, created_at FROM plans WHERE id = ?",
            (plan_id,),
        ).fetchone()
        if row is None:
            return None
        plan = dict(row)
        plan["data"] = json.loads(plan["data"])
        return plan

    def list_plans(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT id, name, goal_description, weeks, created_at FROM plans ORDER BY id DESC"
        ).fetchall()
        return [dict(r) for r in rows]

    def delete_plan(self, plan_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM sessions WHERE plan_id = ?", (plan_id,))
            self._conn.execute("DELETE FROM plans WHERE id = ?", (plan_id,))

    # ------------------------------------------------------------------
    # Activity feedback (post-run subjective enrichment)
    # ------------------------------------------------------------------
    def get_feedback(self, activity_id: str) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT * FROM activity_feedback WHERE activity_id = ?", (activity_id,)
        ).fetchone()
        return self._feedback_row(row) if row else None

    def set_feedback(self, activity_id: str, data: dict) -> None:
        values = (
            activity_id,
            data.get("session_type", "") or "",
            data.get("surface", "") or "",
            data.get("completed", "") or "",
            data.get("readiness"),
            data.get("sleep_quality"),
            data.get("stress"),
            data.get("legs"),
            1 if data.get("pain") else 0,
            data.get("pain_location", "") or "",
            data.get("pain_side", "") or "",
            data.get("pain_severity"),
            data.get("pain_timing", "") or "",
            data.get("pain_trend", "") or "",
            1 if data.get("is_race") else 0,
            json.dumps(data.get("extra") or {}),
            data.get("conditions", "") or "",
        )
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO activity_feedback (
                    activity_id, session_type, surface, completed, readiness,
                    sleep_quality, stress, legs, pain, pain_location, pain_side,
                    pain_severity, pain_timing, pain_trend, is_race, extra,
                    conditions
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(activity_id) DO UPDATE SET
                    session_type=excluded.session_type,
                    surface=excluded.surface,
                    completed=excluded.completed,
                    readiness=excluded.readiness,
                    sleep_quality=excluded.sleep_quality,
                    stress=excluded.stress,
                    legs=excluded.legs,
                    pain=excluded.pain,
                    pain_location=excluded.pain_location,
                    pain_side=excluded.pain_side,
                    pain_severity=excluded.pain_severity,
                    pain_timing=excluded.pain_timing,
                    pain_trend=excluded.pain_trend,
                    conditions=excluded.conditions,
                    is_race=excluded.is_race,
                    extra=excluded.extra
                """,
                values,
            )

    def all_feedback(self) -> dict[str, dict]:
        rows = self._conn.execute("SELECT * FROM activity_feedback").fetchall()
        return {r["activity_id"]: self._feedback_row(r) for r in rows}

    @staticmethod
    def _feedback_row(row) -> dict:
        data = {k: row[k] for k in row.keys() if k != "activity_id"}
        try:
            data["extra"] = json.loads(data.get("extra") or "{}")
        except (ValueError, TypeError):
            data["extra"] = {}
        data["pain"] = bool(data.get("pain"))
        data["is_race"] = bool(data.get("is_race"))
        data["activity_id"] = row["activity_id"]
        return data

    # ------------------------------------------------------------------
    # Support sessions (strength, mobility, cross-training, rest)
    # ------------------------------------------------------------------
    def add_session(self, data: dict) -> int:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO sessions (
                    date, time, kind, title, template_key, duration_min, rpe,
                    focus, notes, status, source, plan_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.get("date", ""),
                    data.get("time", "") or "",
                    data.get("kind", "other"),
                    data.get("title", "") or "",
                    data.get("template_key", "") or "",
                    data.get("duration_min"),
                    data.get("rpe"),
                    json.dumps(data.get("focus") or []),
                    data.get("notes", "") or "",
                    data.get("status", "completed") or "completed",
                    data.get("source", "manual") or "manual",
                    data.get("plan_id"),
                    created_at,
                ),
            )
        if data.get("exercises") is not None:
            self.set_session_exercises(cur.lastrowid, data["exercises"])
        return cur.lastrowid

    def update_session(self, session_id: int, data: dict) -> None:
        with self._conn:
            self._conn.execute(
                """
                UPDATE sessions SET
                    date = ?, time = ?, kind = ?, title = ?, duration_min = ?,
                    rpe = ?, focus = ?, notes = ?, status = ?,
                    template_key = COALESCE(?, template_key)
                WHERE id = ?
                """,
                (
                    data.get("date", ""),
                    data.get("time", "") or "",
                    data.get("kind", "other"),
                    data.get("title", "") or "",
                    data.get("duration_min"),
                    data.get("rpe"),
                    json.dumps(data.get("focus") or []),
                    data.get("notes", "") or "",
                    data.get("status", "completed") or "completed",
                    data.get("template_key"),
                    session_id,
                ),
            )
        if data.get("exercises") is not None:
            self.set_session_exercises(session_id, data["exercises"])

    # ------------------------------------------------------------------
    # Session exercises
    # ------------------------------------------------------------------
    def set_session_exercises(self, session_id: int, exercises: list[dict]) -> None:
        """Replace the exercise list of a session, preserving order."""
        with self._conn:
            self._conn.execute(
                "DELETE FROM session_exercises WHERE session_id = ?", (session_id,)
            )
            for position, exercise in enumerate(exercises):
                name = (exercise.get("name") or "").strip()
                if not name:
                    continue
                self._conn.execute(
                    """
                    INSERT INTO session_exercises (
                        session_id, name, sets, reps, weight_kg, duration_s,
                        notes, position
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id,
                        name,
                        exercise.get("sets"),
                        exercise.get("reps"),
                        exercise.get("weight_kg"),
                        exercise.get("duration_s"),
                        exercise.get("notes", "") or "",
                        position,
                    ),
                )

    def list_session_exercises(self, session_id: int) -> list[dict]:
        rows = self._conn.execute(
            """
            SELECT * FROM session_exercises
            WHERE session_id = ? ORDER BY position, id
            """,
            (session_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def exercises_by_session(self) -> dict[int, list[dict]]:
        """All exercises, grouped by session id (one query)."""
        rows = self._conn.execute(
            "SELECT * FROM session_exercises ORDER BY position, id"
        ).fetchall()
        grouped: dict[int, list[dict]] = {}
        for row in rows:
            grouped.setdefault(row["session_id"], []).append(dict(row))
        return grouped

    # ------------------------------------------------------------------
    # Injury verdicts
    # ------------------------------------------------------------------
    def set_injury_verdict(
        self, location: str, side: str, pain_first_date: str, verdict: str
    ) -> None:
        """Record whether the athlete finds a link plausible.

        An empty verdict clears it. Stored per episode so the heuristic can be
        tuned later against the athlete's own judgement.
        """
        with self._conn:
            if not verdict:
                self._conn.execute(
                    """
                    DELETE FROM injury_verdicts
                    WHERE location = ? AND side = ? AND pain_first_date = ?
                    """,
                    (location, side, pain_first_date),
                )
                return
            self._conn.execute(
                """
                INSERT INTO injury_verdicts
                    (location, side, pain_first_date, verdict, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(location, side, pain_first_date) DO UPDATE SET
                    verdict = excluded.verdict, updated_at = excluded.updated_at
                """,
                (
                    location,
                    side,
                    pain_first_date,
                    verdict,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def injury_verdicts(self) -> dict[tuple[str, str, str], str]:
        rows = self._conn.execute(
            "SELECT location, side, pain_first_date, verdict FROM injury_verdicts"
        ).fetchall()
        return {(r[0], r[1], r[2]): r[3] for r in rows}

    def delete_orphan_exercises(self) -> None:
        """Drop exercises whose session no longer exists."""
        with self._conn:
            self._conn.execute(
                """
                DELETE FROM session_exercises
                WHERE session_id NOT IN (SELECT id FROM sessions)
                """
            )

    def delete_session(self, session_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._conn.execute(
                "DELETE FROM session_exercises WHERE session_id = ?", (session_id,)
            )

    def get_session(self, session_id: int) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT * FROM sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not row:
            return None
        session = self._session_row(row)
        session["exercises"] = self.list_session_exercises(session_id)
        return session

    def list_sessions(
        self,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        plan_id: Optional[int] = None,
    ) -> list[dict]:
        clauses = []
        params: list = []
        if date_from:
            clauses.append("date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("date <= ?")
            params.append(date_to)
        if plan_id is not None:
            clauses.append("plan_id = ?")
            params.append(plan_id)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM sessions {where} ORDER BY date, time, id", params
        ).fetchall()
        exercises = self.exercises_by_session()
        sessions = []
        for row in rows:
            session = self._session_row(row)
            session["exercises"] = exercises.get(session["id"], [])
            sessions.append(session)
        return sessions

    def delete_sessions_for_plan(self, plan_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM sessions WHERE plan_id = ?", (plan_id,))
        self.delete_orphan_exercises()

    @staticmethod
    def _session_row(row) -> dict:
        data = dict(row)
        try:
            data["focus"] = json.loads(data.get("focus") or "[]")
        except (ValueError, TypeError):
            data["focus"] = []
        return data

    # ------------------------------------------------------------------
    # Supplements
    # ------------------------------------------------------------------
    def add_supplement(self, name: str, dose: str, frequency: str) -> int:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO supplements (name, dose, frequency, active, created_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (name, dose, frequency, created_at),
            )
        return cur.lastrowid

    def list_supplements(self) -> list[dict]:
        rows = self._conn.execute(
            "SELECT id, name, dose, frequency, active FROM supplements ORDER BY id"
        ).fetchall()
        return [self._supplement_row(r) for r in rows]

    def update_supplement(
        self, supplement_id: int, name: str, dose: str, frequency: str, active: bool
    ) -> None:
        with self._conn:
            self._conn.execute(
                "UPDATE supplements SET name = ?, dose = ?, frequency = ?, active = ? WHERE id = ?",
                (name, dose, frequency, 1 if active else 0, supplement_id),
            )

    def delete_supplement(self, supplement_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM supplements WHERE id = ?", (supplement_id,))

    @staticmethod
    def _supplement_row(row) -> dict:
        data = dict(row)
        data["active"] = bool(data.get("active"))
        return data

    # ------------------------------------------------------------------
    # Nutrition log (daily fuel & recovery check-in)
    # ------------------------------------------------------------------
    def upsert_nutrition(self, date_str: str, data: dict) -> Optional[dict]:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO nutrition_log (
                    date, hydration_l, energy, appetite, steps, fueling_before,
                    fueling_during, fueling_after, fueling_notes,
                    supplements_taken, notes, macros, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    hydration_l=excluded.hydration_l,
                    energy=excluded.energy,
                    appetite=excluded.appetite,
                    steps=excluded.steps,
                    fueling_before=excluded.fueling_before,
                    fueling_during=excluded.fueling_during,
                    fueling_after=excluded.fueling_after,
                    fueling_notes=excluded.fueling_notes,
                    supplements_taken=excluded.supplements_taken,
                    notes=excluded.notes,
                    macros=excluded.macros
                """,
                (
                    date_str,
                    data.get("hydration_l"),
                    data.get("energy"),
                    data.get("appetite"),
                    data.get("steps"),
                    1 if data.get("fueling_before") else 0,
                    1 if data.get("fueling_during") else 0,
                    1 if data.get("fueling_after") else 0,
                    data.get("fueling_notes", "") or "",
                    json.dumps(data.get("supplements_taken") or []),
                    data.get("notes", "") or "",
                    json.dumps(data.get("macros") or {}),
                    created_at,
                ),
            )
        return self.get_nutrition(date_str)

    def get_nutrition(self, date_str: str) -> Optional[dict]:
        row = self._conn.execute(
            "SELECT * FROM nutrition_log WHERE date = ?", (date_str,)
        ).fetchone()
        return self._nutrition_row(row) if row else None

    def upsert_nutrition_macros(
        self, date_str: str, macros: dict, steps: Optional[int] = None
    ) -> None:
        """Set only macros/steps for a day, preserving manual check-in fields."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO nutrition_log (date, macros, steps, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                    macros = excluded.macros,
                    steps = COALESCE(excluded.steps, nutrition_log.steps)
                """,
                (
                    date_str,
                    json.dumps(macros or {}),
                    steps,
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def list_nutrition(
        self, date_from: Optional[str] = None, date_to: Optional[str] = None
    ) -> list[dict]:
        clauses = []
        params: list = []
        if date_from:
            clauses.append("date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("date <= ?")
            params.append(date_to)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM nutrition_log {where} ORDER BY date DESC", params
        ).fetchall()
        return [self._nutrition_row(r) for r in rows]

    def delete_nutrition(self, record_id: int) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM nutrition_log WHERE id = ?", (record_id,))

    @staticmethod
    def _nutrition_row(row) -> dict:
        data = dict(row)
        try:
            data["supplements_taken"] = json.loads(
                data.get("supplements_taken") or "[]"
            )
        except (ValueError, TypeError):
            data["supplements_taken"] = []
        try:
            data["macros"] = json.loads(data.get("macros") or "{}")
        except (ValueError, TypeError):
            data["macros"] = {}
        for key in ("fueling_before", "fueling_during", "fueling_after"):
            data[key] = bool(data.get(key))
        return data

    # ------------------------------------------------------------------
    # Imported files (connectors) and weight upsert
    # ------------------------------------------------------------------
    def is_file_imported(self, path: str, mtime_ns: int, size: int) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM file_imports WHERE path = ? AND mtime_ns = ? AND size = ?",
            (path, mtime_ns, size),
        ).fetchone()
        return row is not None

    def mark_file_imported(
        self, path: str, kind: str, mtime_ns: int, size: int
    ) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO file_imports (path, kind, mtime_ns, size, imported_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    kind=excluded.kind,
                    mtime_ns=excluded.mtime_ns,
                    size=excluded.size,
                    imported_at=excluded.imported_at
                """,
                (path, kind, mtime_ns, size, datetime.now(timezone.utc).isoformat()),
            )

    def upsert_weight(self, date_str: str, weight_kg: float) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM weights WHERE date = ?", (date_str,))
            self._conn.execute(
                "INSERT INTO weights (date, weight_kg, created_at) VALUES (?, ?, ?)",
                (date_str, weight_kg, datetime.now(timezone.utc).isoformat()),
            )

    def delete_sessions_by_source(self, source: str) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM sessions WHERE source = ?", (source,))
        self.delete_orphan_exercises()

    # ------------------------------------------------------------------
    # Coach roster grants (ADR-0014)
    # ------------------------------------------------------------------
    def add_grant(
        self,
        grant_id: str,
        coach_email: str,
        coach_id: str,
        share_pain: bool,
        consent_version: str,
        created_at: str,
    ) -> None:
        """Insert a grant row for one coach address."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO grants (
                    id, coach_email, coach_id, share_pain, consent_version,
                    created_at, revoked_at
                ) VALUES (?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    grant_id,
                    coach_email,
                    coach_id,
                    1 if share_pain else 0,
                    consent_version,
                    created_at,
                ),
            )

    def get_grant(self, grant_id: str) -> Optional[dict]:
        """One grant row by id, active or revoked."""
        row = self._conn.execute(
            """
            SELECT id, coach_email, coach_id, share_pain, consent_version,
                   created_at, revoked_at
            FROM grants WHERE id = ?
            """,
            (grant_id,),
        ).fetchone()
        return self._grant_row(row) if row else None

    def list_grants(self) -> list[dict]:
        """All grant rows: active first, newest first."""
        rows = self._conn.execute(
            """
            SELECT id, coach_email, coach_id, share_pain, consent_version,
                   created_at, revoked_at
            FROM grants
            ORDER BY (revoked_at IS NOT NULL), created_at DESC, rowid DESC
            """
        ).fetchall()
        return [self._grant_row(row) for row in rows]

    def active_grant(self, grant_id: str) -> Optional[dict]:
        """One active (not revoked) grant by id, or None."""
        row = self._conn.execute(
            """
            SELECT id, coach_email, coach_id, share_pain, consent_version,
                   created_at, revoked_at
            FROM grants WHERE id = ? AND revoked_at IS NULL
            """,
            (grant_id,),
        ).fetchone()
        return self._grant_row(row) if row else None

    def active_grant_for_coach(self, coach_id: str) -> Optional[dict]:
        """The most recent active grant for a coach address, or None."""
        row = self._conn.execute(
            """
            SELECT id, coach_email, coach_id, share_pain, consent_version,
                   created_at, revoked_at
            FROM grants
            WHERE coach_id = ? AND revoked_at IS NULL
            ORDER BY created_at DESC, rowid DESC LIMIT 1
            """,
            (coach_id,),
        ).fetchone()
        return self._grant_row(row) if row else None

    def revoke_grant(self, grant_id: str, revoked_at: str) -> bool:
        """Set revoked_at on an active grant; False when none was active."""
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE grants SET revoked_at = ?
                WHERE id = ? AND revoked_at IS NULL
                """,
                (revoked_at, grant_id),
            )
        return cur.rowcount > 0

    def touch_grant_access(self, grant_id: str, day: str, at: str) -> None:
        """Upsert the grant's access row for one UTC day and count the read."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO grant_access (grant_id, day, first_at, last_at, reads)
                VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(grant_id, day) DO UPDATE SET
                    last_at = excluded.last_at,
                    reads = grant_access.reads + 1
                """,
                (grant_id, day, at, at),
            )

    def grant_access_summary(self, grant_id: str) -> dict:
        """Last read timestamp and total read count of one grant."""
        row = self._conn.execute(
            """
            SELECT MAX(last_at), COALESCE(SUM(reads), 0)
            FROM grant_access WHERE grant_id = ?
            """,
            (grant_id,),
        ).fetchone()
        return {"last_access_at": row[0], "reads": int(row[1] or 0)}

    def grant_access_days(self, grant_id: str) -> list[dict]:
        """The daily access rows of one grant, oldest day first."""
        rows = self._conn.execute(
            """
            SELECT day, first_at, last_at, reads
            FROM grant_access WHERE grant_id = ? ORDER BY day
            """,
            (grant_id,),
        ).fetchall()
        return [
            {
                "day": row[0],
                "first_at": row[1],
                "last_at": row[2],
                "reads": int(row[3]),
            }
            for row in rows
        ]

    @staticmethod
    def _grant_row(row) -> dict:
        # Positional access so the row factory (Row or tuple) cannot surprise
        # the caller, the same convention as get_profile.
        return {
            "id": row[0],
            "coach_email": row[1],
            "coach_id": row[2],
            "share_pain": bool(row[3]),
            "consent_version": row[4],
            "created_at": row[5],
            "revoked_at": row[6],
        }

    def close(self) -> None:
        self._conn.close()
