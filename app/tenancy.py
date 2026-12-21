"""Per-identity workspaces: one directory, one database, one set of paths.

The domain modules know nothing about deployment modes (ADR-0010). This module
is the seam: it maps a verified email to a directory, exposes the paths of the
workspace the current request belongs to, and caches one SQLite store per
workspace. The raw address never reaches a path, a log line or an error
message: only the first eight hex characters of its hash are logged.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import threading
from contextvars import ContextVar, Token
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from . import config
from .store import Store

logger = logging.getLogger("coach")

# Subfolders of every workspace, in the layout local mode already uses.
_DATA_SUBDIRS = ("running", "workout", "nutrition")


@dataclass(frozen=True)
class Workspace:
    """One athlete's files and database (ADR-0010)."""

    id: str
    root: Path
    db_path: Path
    running_dir: Path
    workout_dir: Path
    nutrition_dir: Path
    models_file: Path
    env_file: Path


def workspace_id(email: str) -> str:
    """Return the workspace id of an address: sha256 of its normal form.

    A hash is pseudonymisation, not anonymisation: someone who knows an address
    can confirm that it has a workspace. That trade-off is recorded in the
    privacy notice and is what allows the local mode to keep its flat layout.
    """
    normalised = email.strip().lower().encode("utf-8")
    return hashlib.sha256(normalised).hexdigest()


def _build_workspace(identifier: str, root: Path) -> Workspace:
    """Lay out a workspace under ``root`` (the paths local mode already uses)."""
    data = root / "data"
    return Workspace(
        id=identifier,
        root=root,
        db_path=root / "coach.db",
        running_dir=data / "running",
        workout_dir=data / "workout",
        nutrition_dir=data / "nutrition",
        models_file=root / "models.json",
        env_file=root / ".env",
    )


def local_workspace() -> Workspace:
    """The single workspace of local mode, rooted at APP_HOME.

    Built on each call from ``APP_HOME`` so it always follows the ``DB_PATH``
    and ``DATA_*`` constants derived from it.
    """
    return _build_workspace("local", config.APP_HOME)


_current: ContextVar[Workspace | None] = ContextVar("coach_workspace", default=None)
_current_identity: ContextVar[str | None] = ContextVar("coach_identity", default=None)


def current_workspace() -> Workspace:
    """Workspace bound to the request being served.

    Falls back to the legacy workspace in local mode. In server mode a request
    without a bound workspace is a bug, and it fails closed rather than reading
    somebody else's data.
    """
    workspace = _current.get()
    if workspace is not None:
        return workspace
    if config.is_server_mode():
        raise RuntimeError("No workspace is bound to this request")
    return local_workspace()


def set_current_workspace(workspace: Workspace) -> Token:
    """Bind ``workspace`` to the current context; returns a reset token."""
    return _current.set(workspace)


def reset_current_workspace(token: Token) -> None:
    """Undo :func:`set_current_workspace` once the request is done."""
    _current.reset(token)


def current_identity() -> str | None:
    """Verified address bound to the request, or None in local mode."""
    return _current_identity.get()


def set_current_identity(identity: str) -> Token:
    """Bind the tunnel identity to the request; returns a reset token."""
    return _current_identity.set(identity)


def reset_current_identity(token: Token) -> None:
    """Undo :func:`set_current_identity` once the request is done."""
    _current_identity.reset(token)


def workspace_exists(identity: str) -> bool:
    """True when the identity already has a workspace directory.

    Creates nothing: the sharing form uses it only as a spelling hint for the
    coach's address (ADR-0014).
    """
    return (config.DATA_USERS_DIR / workspace_id(identity)).is_dir()


def iter_workspaces() -> Iterator[Workspace]:
    """Yield existing workspaces under DATA_USERS_DIR without creating anything.

    Only the directory layout is built; no database is opened and nothing is
    written. A missing DATA_USERS_DIR yields nothing. The roster scan opens
    each ``coach.db`` itself, read-only, and skips the ones that do not exist.
    """
    users_root = config.DATA_USERS_DIR
    if not users_root.is_dir():
        return
    for entry in sorted(users_root.iterdir()):
        if entry.is_dir():
            yield _build_workspace(entry.name, entry)


def workspace_for(identity: str) -> Workspace:
    """Return the identity's workspace, creating its folder on first use.

    There is no registry and no invitation table: the allow-list lives in the
    tunnel policy (ADR-0010). Everything is created 0o700, because the database
    inside holds pain and injury check-ins.
    """
    identifier = workspace_id(identity)
    users_root = config.DATA_USERS_DIR
    root = users_root / identifier
    created = not root.exists()
    directories = [
        users_root,
        root,
        root / "data",
        *(root / "data" / name for name in _DATA_SUBDIRS),
    ]
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)
        os.chmod(directory, 0o700)
    if created:
        logger.info("created workspace %s", identifier[:8])
    return _build_workspace(identifier, root)


class WorkspaceStore:
    """A cached store and the lock that serialises access to it.

    SQLite is opened with ``check_same_thread=False`` because FastAPI serves
    sync handlers from a thread pool. That flag alone is not a concurrency
    strategy: the lock is what makes one connection safe across threads.
    """

    def __init__(self, store: Store) -> None:
        self._store = store
        self.lock = threading.RLock()

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._store, name)
        if not callable(attribute):
            return attribute

        def call(*args: Any, **kwargs: Any) -> Any:
            with self.lock:
                return attribute(*args, **kwargs)

        return call

    def close(self) -> None:
        """Close the connection, waiting for in-flight calls to finish."""
        with self.lock:
            self._store.close()


_stores: dict[str, WorkspaceStore] = {}
_stores_lock = threading.RLock()


def get_store() -> WorkspaceStore:
    """The current workspace's store, opened once and cached per workspace."""
    workspace = current_workspace()
    with _stores_lock:
        store = _stores.get(workspace.id)
        if store is None:
            store = WorkspaceStore(Store(workspace.db_path))
            _stores[workspace.id] = store
        return store


def store_for(identifier: str) -> WorkspaceStore | None:
    """The cached store of an existing workspace, or None when it is gone.

    Shares the ``_stores`` cache and its lock with :func:`get_store`, so the
    roster read sees the same connection the athlete's own requests use. Unlike
    :func:`workspace_for` it never creates a directory or a database: a roster
    request must not resurrect a deleted athlete's workspace (ADR-0014).
    """
    db_path = config.DATA_USERS_DIR / identifier / "coach.db"
    with _stores_lock:
        store = _stores.get(identifier)
        if store is not None:
            return store
        if not db_path.is_file():
            return None
        store = WorkspaceStore(Store(db_path))
        _stores[identifier] = store
        return store


def delete_workspace(identity: str) -> None:
    """Remove an identity's workspace: the whole directory, no tombstone.

    Idempotent: deleting a workspace that does not exist is a no-op, so a
    "delete my account" button can be pressed twice. Closing the cached store
    first lets the directory be removed on every platform.
    """
    identifier = workspace_id(identity)
    with _stores_lock:
        store = _stores.pop(identifier, None)
    if store is not None:
        store.close()
    shutil.rmtree(config.DATA_USERS_DIR / identifier, ignore_errors=True)
    logger.info("deleted workspace %s", identifier[:8])
