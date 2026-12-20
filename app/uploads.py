"""Validation and storage for files dropped into the UI.

Kept out of `main.py` so the rules can be tested without importing the FastAPI
app (which opens the database and creates the data folders at import time).

The contract is deliberately strict: a file must belong to a known category,
carry an extension that category's importer understands, be smaller than
`UPLOAD_MAX_BYTES`, and be **parsed successfully by the real importer** before it
replaces anything on disk. A running ZIP is unpacked first: only its GPX, TCX
and KMZ entries are kept, and a hostile member rejects the whole archive.
"""

from __future__ import annotations

import io
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from . import connectors as connectors_mod
from .config import (
    UPLOAD_ALLOWED_EXTENSIONS,
    UPLOAD_DIRECTORIES,
    UPLOAD_MAX_BYTES,
    UPLOAD_ZIP_MAX_BYTES,
    UPLOAD_ZIP_MAX_ENTRIES,
)
from .parsers import parse_file

# Activity formats accepted inside a running archive.
_RUNNING_MEMBER_EXTENSIONS = (".gpx", ".tcx", ".kmz")
_COPY_CHUNK_BYTES = 64 * 1024


class UploadError(Exception):
    """A rejected upload, carrying the HTTP status the API should return."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def check_category(category: str) -> None:
    """Raise unless the category is one the app can import."""
    if category not in UPLOAD_ALLOWED_EXTENSIONS:
        raise UploadError(404, f"Unknown category: {category}")


def sanitize_filename(raw: str) -> str:
    """Reduce a client-supplied name to a bare basename.

    A name containing a path (`../x.kmz`, `dir/x.kmz`) is rejected rather than
    silently cleaned, so a traversal attempt fails loudly.
    """
    candidate = (raw or "").strip()
    name = Path(candidate).name
    if not name or name != candidate or name.startswith("."):
        raise UploadError(400, "Invalid filename")
    return name


def check_extension(category: str, name: str) -> str:
    """Return the lower-case suffix, or raise if the category rejects it."""
    suffix = Path(name).suffix.lower()
    allowed = UPLOAD_ALLOWED_EXTENSIONS[category]
    label = suffix or "no extension"
    if suffix not in allowed:
        raise UploadError(
            415, f"{category} accepts {', '.join(allowed)} (received '{label}')"
        )
    return suffix


def validate_file(category: str, path: Path) -> bool:
    """True if the matching importer can read this file.

    Never raises: an unreadable file is a user mistake to report, not an
    internal error. The caller deletes the temp file either way.
    """
    suffix = path.suffix.lower()
    try:
        if category == "running":
            return parse_file(path) is not None
        if category == "nutrition":
            if suffix == ".zip":
                data = connectors_mod.opennutritracker.read_export(path)
            elif suffix == ".json":
                data = connectors_mod.generic.read_nutrition_json(path)
            else:
                data = connectors_mod.generic.read_nutrition_csv(path)
            return bool(data.get("nutrition") or data.get("weights"))
        if category == "workout":
            if suffix == ".json":
                return bool(connectors_mod.generic.read_workout_json(path))
            return bool(connectors_mod.generic.read_workout_csv(path))
    except Exception:
        # Documented fallback (CODING_STANDARDS rule 9): unreadable -> reject.
        return False
    return False


def rejection_message(category: str, suffix: str) -> str:
    """Explain what the category expected, in user terms."""
    hints = {
        "running": (
            "an OpenTracks KMZ, a GPX, a Garmin TCX activity file, or a ZIP of them"
        ),
        "nutrition": "a nutrition export with daily rows: meals, steps or weight",
        "workout": "a workout export with dated sessions",
    }
    accepted = ", ".join(UPLOAD_ALLOWED_EXTENSIONS[category])
    return (
        f"The file was not recognised as {hints[category]}. "
        f"Accepted extensions: {accepted}."
    )


def _member_filename(raw: str) -> str:
    """Reduce a zip entry name to a bare filename, or reject the archive.

    Members are flattened into the target folder, so any path component is a
    traversal attempt in waiting: absolute paths, `..` and Windows drive names
    are rejected rather than cleaned.
    """
    name = raw.replace("\\", "/").strip()
    path = PurePosixPath(name)
    parts = path.parts
    if not parts or path.is_absolute() or any(part == ".." for part in parts):
        raise UploadError(400, "The archive contains an unsafe path")
    if ":" in parts[0]:
        raise UploadError(400, "The archive contains an unsafe path")
    filename = path.name
    if not filename or filename.startswith("."):
        raise UploadError(400, "The archive contains an unsafe path")
    return filename


def _copy_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo, target: Path) -> int:
    """Stream one member to ``target``, never trusting its declared size."""
    written = 0
    with archive.open(info) as source, target.open("wb") as sink:
        while chunk := source.read(_COPY_CHUNK_BYTES):
            written += len(chunk)
            if written > UPLOAD_MAX_BYTES:
                raise UploadError(400, "An archive entry is too large")
            sink.write(chunk)
    return written


def _extract_running_zip(name: str, body: bytes, target_dir: Path) -> dict:
    """Import the activities of a running archive, all or nothing.

    Only GPX, TCX and KMZ entries are read. Every entry must be a bare
    filename; the entry count and the expanded total are capped, so an archive
    that is valid but hostile is rejected before anything reaches the data
    folder. Validation happens in a temporary folder, so a rejected archive
    leaves the workspace untouched (ADR-0010).
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(body))
    except (zipfile.BadZipFile, OSError) as exc:
        raise UploadError(400, "The archive could not be read") from exc

    with archive:
        entries = [info for info in archive.infolist() if not info.is_dir()]
        if len(entries) > UPLOAD_ZIP_MAX_ENTRIES:
            raise UploadError(
                400,
                f"The archive has more than {UPLOAD_ZIP_MAX_ENTRIES} files",
            )
        if sum(info.file_size for info in entries) > UPLOAD_ZIP_MAX_BYTES:
            raise UploadError(400, "The archive expands beyond the import limit")

        members = []
        for info in entries:
            path = PurePosixPath(info.filename.replace("\\", "/"))
            if "__MACOSX" in path.parts:
                # Finder's metadata folder: not an activity, never imported.
                continue
            filename = _member_filename(info.filename)
            if Path(filename).suffix.lower() in _RUNNING_MEMBER_EXTENSIONS:
                members.append((info, filename))
        if not members:
            raise UploadError(400, "The archive contains no GPX, TCX or KMZ files")

        names = [filename for _, filename in members]
        if len({filename.lower() for filename in names}) != len(names):
            raise UploadError(400, "The archive contains two files with the same name")

        with tempfile.TemporaryDirectory(prefix="coach-upload-") as probe_dir:
            probe = Path(probe_dir)
            expanded = 0
            for info, filename in members:
                extracted = probe / filename
                try:
                    expanded += _copy_member(archive, info, extracted)
                except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
                    raise UploadError(400, "The archive could not be read") from exc
                if expanded > UPLOAD_ZIP_MAX_BYTES:
                    raise UploadError(
                        400, "The archive expands beyond the import limit"
                    )
                if not validate_file("running", extracted):
                    raise UploadError(422, rejection_message("running", ".zip"))

            target_dir.mkdir(parents=True, exist_ok=True)
            replaced = any((target_dir / filename).exists() for filename in names)
            for filename in names:
                temp = target_dir / f".{filename}.upload"
                try:
                    shutil.copyfile(probe / filename, temp)
                    temp.replace(target_dir / filename)
                finally:
                    temp.unlink(missing_ok=True)

    return {
        "category": "running",
        "filename": name,
        "filenames": names,
        "path": target_dir / names[0],
        "bytes": len(body),
        "replaced": replaced,
    }


def store_upload(
    category: str,
    raw_filename: str,
    body: bytes,
    target_dir: Path | None = None,
) -> dict:
    """Validate an upload and atomically place it in its data folder.

    Returns a dict describing what was stored; raises :class:`UploadError` when
    the file is rejected. The file is written to a hidden temp path in the same
    directory first, so a rejected upload never replaces a good file, and the
    final move is atomic on the same filesystem.

    ``target_dir`` is the folder of the workspace the request belongs to; it
    defaults to the local-mode folder, which keeps the pre-tenancy behaviour.
    """
    check_category(category)
    name = sanitize_filename(raw_filename)
    suffix = check_extension(category, name)

    if not body:
        raise UploadError(400, "Empty file")
    if len(body) > UPLOAD_MAX_BYTES:
        raise UploadError(413, "File is too large")

    folder = target_dir or UPLOAD_DIRECTORIES[category]

    if category == "running" and suffix == ".zip":
        return _extract_running_zip(name, body, folder)

    # Validate in a temporary file that carries the real extension, outside the
    # data folder, so a rejected upload never appears in a scan and parsers see
    # the extension they dispatch on.
    with tempfile.TemporaryDirectory(prefix="coach-upload-") as probe_dir:
        probe = Path(probe_dir) / name
        probe.write_bytes(body)
        if not validate_file(category, probe):
            raise UploadError(422, rejection_message(category, suffix))

    folder.mkdir(parents=True, exist_ok=True)
    target = folder / name
    temp = folder / f".{name}.upload"
    replaced = target.exists()

    try:
        temp.write_bytes(body)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)

    return {
        "category": category,
        "filename": name,
        "path": target,
        "bytes": len(body),
        "replaced": replaced,
    }
