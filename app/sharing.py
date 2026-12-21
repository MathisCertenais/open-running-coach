"""Athlete-owned coach grants and the only cross-workspace read (ADR-0014).

The athlete's own operations (create, list, revoke) take the athlete's
``Store``. The coach's side is a read-only scan of every workspace's ``grants``
table, opened with a read-only SQLite connection so a roster request can never
create, migrate or write into an athlete's database. Only the daily access log
is written, through ``record_access``, once a grant has been resolved.
"""

from __future__ import annotations

import logging
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .config import GRANT_ID_BYTES, SHARING_CONSENT_VERSION
from .store import Store
from .tenancy import Workspace, iter_workspaces, workspace_exists, workspace_id

logger = logging.getLogger("coach")

# RFC 5321 caps a forward path at 254 characters; anything longer is malformed.
_EMAIL_MAX_LENGTH = 254
# Plain `local@domain.tld` form: one @, no whitespace, dotted domain labels.
_EMAIL_RE = re.compile(
    r"^[a-z0-9._%+-]+@[a-z0-9](?:[a-z0-9-]*[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$"
)


class SharingError(ValueError):
    """A grant request that breaks the sharing rules.

    The message is user-facing: the API returns it as the 400 detail.
    """


@dataclass(frozen=True)
class GrantRef:
    """One active grant and the workspace that owns the shared data."""

    workspace: Workspace
    grant: dict


def normalise_email(value: object) -> str:
    """Validate and normalise a coach address, or raise :class:`SharingError`.

    The normal form is trimmed and lower-cased, the same form
    ``tenancy.workspace_id`` hashes.
    """
    if not isinstance(value, str):
        raise SharingError("Enter the coach's email address")
    email = value.strip().lower()
    if not email or len(email) > _EMAIL_MAX_LENGTH or not _EMAIL_RE.fullmatch(email):
        raise SharingError("Enter a valid email address, like name@example.com")
    return email


def _grant_view(store: Store, grant: dict) -> dict:
    """The athlete-facing shape of one grant row, with its access summary."""
    access = store.grant_access_summary(grant["id"])
    return {
        "id": grant["id"],
        "coach_email": grant["coach_email"],
        "share_pain": grant["share_pain"],
        "consent_version": grant["consent_version"],
        "created_at": grant["created_at"],
        "revoked_at": grant["revoked_at"],
        "active": grant["revoked_at"] is None,
        "last_access_at": access["last_access_at"],
        "reads": access["reads"],
    }


def create_grant(
    store: Store,
    owner_workspace_id: str,
    coach_email: object,
    share_pain: object = False,
    consent: object = None,
    now: Optional[datetime] = None,
) -> dict:
    """Record a grant for a named coach address after explicit consent.

    Refuses without ``consent: True`` (a boolean, not a truthy string), on a
    malformed address, on the athlete's own address, and on a duplicate active
    grant for the same address. A revoked grant is never re-enabled: creating
    again after a revoke inserts a new row with a new id.
    """
    if consent is not True:
        raise SharingError("Consent is required to share with a coach")
    if not isinstance(share_pain, bool):
        raise SharingError("share_pain must be true or false")
    email = normalise_email(coach_email)
    coach_id = workspace_id(email)
    if coach_id == owner_workspace_id:
        raise SharingError("You cannot share with your own address")
    if store.active_grant_for_coach(coach_id) is not None:
        raise SharingError("This coach already has an active grant; revoke it first")
    created = now or datetime.now(timezone.utc)
    grant_id = secrets.token_urlsafe(GRANT_ID_BYTES)
    store.add_grant(
        grant_id,
        email,
        coach_id,
        share_pain,
        SHARING_CONSENT_VERSION,
        created.astimezone(timezone.utc).isoformat(),
    )
    grant = store.get_grant(grant_id)
    return _grant_view(store, grant)


def list_grants(store: Store) -> list[dict]:
    """The athlete's own grants, active and revoked, with their last read."""
    return [_grant_view(store, grant) for grant in store.list_grants()]


def revoke_grant(store: Store, grant_id: str, now: Optional[datetime] = None) -> bool:
    """Revoke one of the athlete's grants; False when the id is unknown.

    Idempotent: revoking an already revoked grant keeps its original
    ``revoked_at`` and still answers True.
    """
    grant = store.get_grant(grant_id)
    if grant is None:
        return False
    if grant["revoked_at"] is None:
        moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        store.revoke_grant(grant_id, moment.isoformat())
    return True


def record_access(store: Store, grant_id: str, when: Optional[datetime] = None) -> str:
    """Log one read for the grant's UTC day and return the timestamp written.

    One row per grant per UTC day: ``first_at`` stays the first read of the
    day, ``last_at`` moves to this read and ``reads`` is incremented.
    """
    moment = (when or datetime.now(timezone.utc)).astimezone(timezone.utc)
    stamp = moment.isoformat()
    store.touch_grant_access(grant_id, moment.date().isoformat(), stamp)
    return stamp


def coach_known(coach_email: str) -> bool:
    """Whether a workspace directory exists for the address (a spelling hint)."""
    return workspace_exists(coach_email)


def _active_grants_in(
    db_path: Path, coach_id: str, grant_id: Optional[str] = None
) -> list[dict]:
    """Read active grants from one workspace database, read-only.

    ``mode=ro`` guarantees the roster scan can never create, migrate or write
    into an athlete's database. A missing database, a database that predates
    the grants table or an unreadable file yields no grants instead of failing
    the whole roster; the workspace id prefix (never an address) is logged.
    """
    if not db_path.is_file():
        return []
    workspace_prefix = db_path.parent.name[:8]
    try:
        conn = sqlite3.connect(f"{db_path.as_uri()}?mode=ro", uri=True)
    except sqlite3.Error:
        logger.warning("roster scan skipped unreadable workspace %s", workspace_prefix)
        return []
    try:
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'grants'"
        ).fetchone()
        if has_table is None:
            return []
        sql = (
            "SELECT id, coach_email, coach_id, share_pain, consent_version, "
            "created_at, revoked_at FROM grants "
            "WHERE coach_id = ? AND revoked_at IS NULL"
        )
        params: list[str] = [coach_id]
        if grant_id is not None:
            sql += " AND id = ?"
            params.append(grant_id)
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error:
        logger.warning("roster scan skipped unreadable grants in %s", workspace_prefix)
        return []
    finally:
        conn.close()
    return [
        {
            "id": row[0],
            "coach_email": row[1],
            "coach_id": row[2],
            "share_pain": bool(row[3]),
            "consent_version": row[4],
            "created_at": row[5],
            "revoked_at": row[6],
        }
        for row in rows
    ]


def iter_active_grants(coach_id: str) -> list[GrantRef]:
    """Every active grant held by one coach address, across all workspaces.

    One indexed query per existing workspace, recomputed on each call: there
    is no cross-request cache, so a revocation is effective on the next
    request in the same process (ADR-0014).
    """
    found: list[GrantRef] = []
    for workspace in iter_workspaces():
        for grant in _active_grants_in(workspace.db_path, coach_id):
            found.append(GrantRef(workspace=workspace, grant=grant))
    return found


def find_active_grant(coach_id: str, grant_id: str) -> Optional[GrantRef]:
    """The active grant with this id held by this coach, or None."""
    for workspace in iter_workspaces():
        grants = _active_grants_in(workspace.db_path, coach_id, grant_id=grant_id)
        if grants:
            return GrantRef(workspace=workspace, grant=grants[0])
    return None
