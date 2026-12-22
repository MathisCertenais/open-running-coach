"""Validation and storage for files dropped into the UI.

Kept out of `main.py` so the rules can be tested without importing the FastAPI
app (which opens the database and creates the data folders at import time).

The contract is deliberately strict: a file must belong to a known category,
carry an extension that category's importer understands, be smaller than
`UPLOAD_MAX_BYTES`, and be **parsed successfully by the real importer** before it
replaces anything on disk. A running ZIP is unpacked first: GPX, TCX, KMZ and
gzip-compressed GPX/TCX entries are read, FIT files are counted as unsupported,
and unreadable or GPS-less activity members are skipped and counted while
security problems (unsafe paths, duplicate names, caps, unreadable archive)
reject the whole archive.

User-facing rejection messages are available in English (default) and French
(``lang="fr"``, ADR-0011); the tests pin the English wording.
"""

from __future__ import annotations

import gzip
import io
import shutil
import tempfile
import zipfile
import zlib
from pathlib import Path, PurePosixPath

from . import connectors as connectors_mod
from .config import (
    UPLOAD_ALLOWED_EXTENSIONS,
    UPLOAD_DIRECTORIES,
    UPLOAD_MAX_BYTES,
    UPLOAD_ZIP_MAX_BYTES,
    UPLOAD_ZIP_MAX_ENTRIES,
    UPLOAD_ZIP_MAX_TOTAL_ENTRIES,
)
from .parsers import Activity, parse_file
from .scan import fingerprint_activity

# Activity formats accepted inside a running archive (gzip variants decompress
# to their plain extension before validation and storage).
_RUNNING_ACTIVITY_EXTENSIONS = (".gpx", ".tcx", ".kmz")
_GZIP_ACTIVITY_SUFFIXES = (".gpx.gz", ".tcx.gz")
_FIT_SUFFIXES = (".fit", ".fit.gz")
_COPY_CHUNK_BYTES = 64 * 1024

_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "unknown_category": "Unknown category: {category}",
        "invalid_filename": "Invalid filename",
        "no_extension": "no extension",
        "extension_rejected": "{category} accepts {allowed} (received '{label}')",
        "unsafe_path": "The archive contains an unsafe path",
        "entry_too_large": "An archive entry is too large",
        "archive_unreadable": "The archive could not be read",
        "archive_too_many_files": "The archive has more than {limit} files",
        "archive_too_large": "The archive expands beyond the import limit",
        "archive_no_activities": "The archive contains no GPX, TCX or KMZ files",
        "archive_duplicate_names": "The archive contains two files with the same name",
        "empty_file": "Empty file",
        "file_too_large": (
            "File is too large. Unzip it and import only the activities folder, "
            "in several ZIP files."
        ),
        "rejected": (
            "The file was not recognised as {hint}. Accepted extensions: {accepted}."
        ),
        "hint_running": (
            "an OpenTracks KMZ, a GPX, a Garmin TCX activity file, or a ZIP of them"
        ),
        "hint_nutrition": "a nutrition export with daily rows: meals, steps or weight",
        "hint_workout": "a workout export with dated sessions",
    },
    "fr": {
        "unknown_category": "Catégorie inconnue : {category}",
        "invalid_filename": "Nom de fichier invalide",
        "no_extension": "sans extension",
        "extension_rejected": "{category} accepte {allowed} (reçu '{label}')",
        "unsafe_path": "L'archive contient un chemin non sûr",
        "entry_too_large": "Une entrée de l'archive est trop volumineuse",
        "archive_unreadable": "L'archive n'a pas pu être lue",
        "archive_too_many_files": "L'archive contient plus de {limit} fichiers",
        "archive_too_large": "L'archive dépasse la limite d'import",
        "archive_no_activities": "L'archive ne contient aucun fichier GPX, TCX ou KMZ",
        "archive_duplicate_names": "L'archive contient deux fichiers du même nom",
        "empty_file": "Fichier vide",
        "file_too_large": (
            "Fichier trop volumineux. Décompresse-la et importe seulement le "
            "dossier activities, en plusieurs ZIP."
        ),
        "rejected": (
            "Le fichier n'a pas été reconnu comme {hint}. "
            "Extensions acceptées : {accepted}."
        ),
        "hint_running": (
            "une activité OpenTracks KMZ, un GPX, un fichier d'activité Garmin TCX "
            "ou un ZIP de ceux-ci"
        ),
        "hint_nutrition": (
            "un export nutrition avec des lignes quotidiennes : repas, pas ou poids"
        ),
        "hint_workout": "un export de séances datées",
    },
}

_RUNNING_SUMMARY: dict[str, dict[str, str]] = {
    "en": {
        "imported_one": "{n} run imported",
        "imported_other": "{n} runs imported",
        "duplicates_one": "{n} already present",
        "duplicates_other": "{n} already present",
        "fit_one": "{n} FIT file skipped (format not supported yet)",
        "fit_other": "{n} FIT files skipped (format not supported yet)",
        "no_gps_one": "{n} without GPS",
        "no_gps_other": "{n} without GPS",
        "unreadable_one": "{n} unreadable file",
        "unreadable_other": "{n} unreadable files",
        "nothing": "No activity imported.",
    },
    "fr": {
        "imported_one": "{n} course importée",
        "imported_other": "{n} courses importées",
        "duplicates_one": "{n} déjà présente",
        "duplicates_other": "{n} déjà présentes",
        "fit_one": "{n} fichier FIT ignoré (format pas encore pris en charge)",
        "fit_other": "{n} fichiers FIT ignorés (format pas encore pris en charge)",
        "no_gps_one": "{n} sans GPS",
        "no_gps_other": "{n} sans GPS",
        "unreadable_one": "{n} fichier illisible",
        "unreadable_other": "{n} fichiers illisibles",
        "nothing": "Aucune activité importée.",
    },
}

_CATEGORY_LABELS: dict[str, dict[str, str]] = {
    "en": {"running": "running", "nutrition": "nutrition", "workout": "workout"},
    "fr": {"running": "course", "nutrition": "nutrition", "workout": "renforcement"},
}


class UploadError(Exception):
    """A rejected upload, carrying the HTTP status the API should return."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class _UnreadableMember(Exception):
    """A single activity member could not be decompressed or parsed."""


def _lang(value: str | None) -> str:
    return "fr" if (value or "").strip().lower().startswith("fr") else "en"


def _msg(lang: str, key: str, **params: object) -> str:
    table = _MESSAGES[_lang(lang)]
    text = table[key]
    return text.format(**params) if params else text


def too_large_message(lang: str = "en") -> str:
    """The localized guidance shown when an upload exceeds the size limit."""
    return _msg(lang, "file_too_large")


def check_category(category: str, lang: str = "en") -> None:
    """Raise unless the category is one the app can import."""
    if category not in UPLOAD_ALLOWED_EXTENSIONS:
        raise UploadError(404, _msg(lang, "unknown_category", category=category))


def sanitize_filename(raw: str, lang: str = "en") -> str:
    """Reduce a client-supplied name to a bare basename.

    A name containing a path (`../x.kmz`, `dir/x.kmz`) is rejected rather than
    silently cleaned, so a traversal attempt fails loudly.
    """
    candidate = (raw or "").strip()
    name = Path(candidate).name
    if not name or name != candidate or name.startswith("."):
        raise UploadError(400, _msg(lang, "invalid_filename"))
    return name


def _matching_extension(name: str, allowed) -> str | None:
    lower = name.lower()
    for ext in sorted(allowed, key=len, reverse=True):
        if lower.endswith(ext):
            return ext
    return None


def check_extension(category: str, name: str, lang: str = "en") -> str:
    """Return the lower-case suffix, or raise if the category rejects it."""
    allowed = UPLOAD_ALLOWED_EXTENSIONS[category]
    matched = _matching_extension(name, allowed)
    if matched is not None:
        return matched
    suffix = Path(name).suffix.lower()
    label = suffix or _msg(lang, "no_extension")
    category_label = _CATEGORY_LABELS[_lang(lang)].get(category, category)
    raise UploadError(
        415,
        _msg(
            lang,
            "extension_rejected",
            category=category_label,
            allowed=", ".join(allowed),
            label=label,
        ),
    )


def _has_usable_points(activity: Activity) -> bool:
    return any(
        point.lat is not None and point.lon is not None for point in activity.points
    )


def _parse_gzip_probe(path: Path, data: bytes) -> Activity | None:
    with tempfile.TemporaryDirectory(prefix="coach-gzip-") as probe_dir:
        name = path.name[:-3] if path.name.lower().endswith(".gz") else path.name
        probe = Path(probe_dir) / name
        probe.write_bytes(data)
        return parse_file(probe)


def _decompress_gzip_bytes(body: bytes, lang: str) -> bytes:
    chunks: list[bytes] = []
    total = 0
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as source:
            while chunk := source.read(_COPY_CHUNK_BYTES):
                total += len(chunk)
                if total > UPLOAD_ZIP_MAX_BYTES:
                    raise UploadError(400, _msg(lang, "archive_too_large"))
                chunks.append(chunk)
    except UploadError:
        raise
    except (gzip.BadGzipFile, EOFError, OSError, zlib.error) as exc:
        raise UploadError(422, rejection_message("running", ".gpx.gz", lang)) from exc
    return b"".join(chunks)


def validate_file(category: str, path: Path) -> bool:
    """True if the matching importer can read this file.

    Never raises: an unreadable file is a user mistake to report, not an
    internal error. The caller deletes the temp file either way.
    """
    suffix = path.suffix.lower()
    try:
        if category == "running":
            lower = path.name.lower()
            if lower.endswith(_GZIP_ACTIVITY_SUFFIXES):
                return (
                    _parse_gzip_probe(
                        path, _decompress_gzip_bytes(path.read_bytes(), "en")
                    )
                    is not None
                )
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


def rejection_message(category: str, suffix: str, lang: str = "en") -> str:
    """Explain what the category expected, in user terms."""
    hints = {
        "running": _msg(lang, "hint_running"),
        "nutrition": _msg(lang, "hint_nutrition"),
        "workout": _msg(lang, "hint_workout"),
    }
    accepted = ", ".join(UPLOAD_ALLOWED_EXTENSIONS[category])
    return _msg(lang, "rejected", hint=hints[category], accepted=accepted)


def _member_filename(raw: str, lang: str = "en") -> str:
    """Reduce a zip entry name to a bare filename, or reject the archive.

    Members are flattened into the target folder, so any path component is a
    traversal attempt in waiting: absolute paths, `..` and Windows drive names
    are rejected rather than cleaned.
    """
    name = raw.replace("\\", "/").strip()
    path = PurePosixPath(name)
    parts = path.parts
    if not parts or path.is_absolute() or any(part == ".." for part in parts):
        raise UploadError(400, _msg(lang, "unsafe_path"))
    if ":" in parts[0]:
        raise UploadError(400, _msg(lang, "unsafe_path"))
    filename = path.name
    if not filename or filename.startswith("."):
        raise UploadError(400, _msg(lang, "unsafe_path"))
    return filename


def _copy_member(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    target: Path,
    lang: str = "en",
) -> int:
    """Stream one member to ``target``, never trusting its declared size."""
    written = 0
    with archive.open(info) as source, target.open("wb") as sink:
        while chunk := source.read(_COPY_CHUNK_BYTES):
            written += len(chunk)
            if written > UPLOAD_MAX_BYTES:
                raise UploadError(400, _msg(lang, "entry_too_large"))
            sink.write(chunk)
    return written


def _copy_gzip_member(
    archive: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    target: Path,
    already_expanded: int,
    lang: str = "en",
) -> int:
    """Stream one gzip member's decompressed bytes, bounded by the archive cap."""
    written = 0
    try:
        with archive.open(info) as raw, target.open("wb") as sink:
            with gzip.GzipFile(fileobj=raw) as source:
                while chunk := source.read(_COPY_CHUNK_BYTES):
                    written += len(chunk)
                    if already_expanded + written > UPLOAD_ZIP_MAX_BYTES:
                        raise UploadError(400, _msg(lang, "archive_too_large"))
                    sink.write(chunk)
    except UploadError:
        target.unlink(missing_ok=True)
        raise
    except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
        target.unlink(missing_ok=True)
        raise _UnreadableMember() from exc
    return written


def _activity_member_kind(filename: str) -> str | None:
    lower = filename.lower()
    if lower.endswith(_FIT_SUFFIXES):
        return "fit"
    if lower.endswith(_GZIP_ACTIVITY_SUFFIXES):
        return "gzip"
    if Path(filename).suffix.lower() in _RUNNING_ACTIVITY_EXTENSIONS:
        return "plain"
    return None


def _existing_fingerprints(folder: Path, exclude_name: str | None = None) -> set[tuple]:
    seen: set[tuple] = set()
    if not folder.exists():
        return seen
    for path in sorted(folder.iterdir()):
        if not path.is_file() or path.name == exclude_name:
            continue
        if path.suffix.lower() not in _RUNNING_ACTIVITY_EXTENSIONS:
            continue
        activity = parse_file(path)
        if activity is not None and _has_usable_points(activity):
            seen.add(fingerprint_activity(activity))
    return seen


def _running_result(
    *,
    filename: str,
    bytes_len: int,
    imported: int = 0,
    duplicates: int = 0,
    skipped_no_gps: int = 0,
    skipped_fit: int = 0,
    skipped_unreadable: int = 0,
    skipped_unreadable_names: list[str] | None = None,
    filenames: list[str] | None = None,
    path: Path | None = None,
    replaced: bool = False,
) -> dict:
    return {
        "category": "running",
        "filename": filename,
        "filenames": filenames or [],
        "path": path,
        "bytes": bytes_len,
        "replaced": replaced,
        "imported": imported,
        "duplicates": duplicates,
        "skipped_no_gps": skipped_no_gps,
        "skipped_fit": skipped_fit,
        "skipped_unreadable": skipped_unreadable,
        "skipped_unreadable_names": (skipped_unreadable_names or [])[:5],
    }


def _extract_running_zip(
    name: str, body: bytes, target_dir: Path, lang: str = "en"
) -> dict:
    """Import the activities of a running archive.

    Security problems reject the whole archive before anything reaches the data
    folder: unsafe paths, duplicate activity names, entry and expanded-size
    caps, an unreadable archive. A single activity member that cannot be parsed
    or has no usable GPS is skipped and counted; FIT files are counted as
    unsupported rather than rejecting the archive.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(body))
    except (zipfile.BadZipFile, OSError) as exc:
        raise UploadError(400, _msg(lang, "archive_unreadable")) from exc

    with archive:
        entries = [info for info in archive.infolist() if not info.is_dir()]
        if len(entries) > UPLOAD_ZIP_MAX_TOTAL_ENTRIES:
            raise UploadError(
                400,
                _msg(
                    lang,
                    "archive_too_many_files",
                    limit=UPLOAD_ZIP_MAX_TOTAL_ENTRIES,
                ),
            )

        activity_members: list[tuple[zipfile.ZipInfo, str, str]] = []
        for info in entries:
            path = PurePosixPath(info.filename.replace("\\", "/"))
            if "__MACOSX" in path.parts:
                # Finder's metadata folder: not an activity, never imported.
                continue
            filename = _member_filename(info.filename, lang)
            kind = _activity_member_kind(filename)
            if kind is None:
                continue
            output_name = (
                filename[:-3]
                if kind == "gzip" and filename.lower().endswith(".gz")
                else filename
            )
            activity_members.append((info, output_name, kind))

        if not activity_members:
            raise UploadError(400, _msg(lang, "archive_no_activities"))
        if len(activity_members) > UPLOAD_ZIP_MAX_ENTRIES:
            raise UploadError(
                400,
                _msg(lang, "archive_too_many_files", limit=UPLOAD_ZIP_MAX_ENTRIES),
            )

        read_members = [
            (info, output_name, kind)
            for info, output_name, kind in activity_members
            if kind != "fit"
        ]
        names = [output_name for _, output_name, _ in read_members]
        if len({filename.lower() for filename in names}) != len(names):
            raise UploadError(400, _msg(lang, "archive_duplicate_names"))
        if sum(info.file_size for info, _, _ in read_members) > UPLOAD_ZIP_MAX_BYTES:
            raise UploadError(400, _msg(lang, "archive_too_large"))

        duplicates = skipped_no_gps = skipped_fit = skipped_unreadable = 0
        unreadable_names: list[str] = []
        seen = _existing_fingerprints(target_dir)
        accepted: list[tuple[Path, str]] = []

        with tempfile.TemporaryDirectory(prefix="coach-upload-") as probe_dir:
            probe = Path(probe_dir)
            expanded = 0
            for info, output_name, kind in activity_members:
                if kind == "fit":
                    skipped_fit += 1
                    continue
                extracted = probe / output_name
                try:
                    if kind == "gzip":
                        expanded += _copy_gzip_member(
                            archive, info, extracted, expanded, lang
                        )
                    else:
                        expanded += _copy_member(archive, info, extracted, lang)
                        if expanded > UPLOAD_ZIP_MAX_BYTES:
                            raise UploadError(400, _msg(lang, "archive_too_large"))
                except _UnreadableMember:
                    skipped_unreadable += 1
                    if len(unreadable_names) < 5:
                        unreadable_names.append(output_name)
                    continue
                except UploadError:
                    raise
                except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
                    raise UploadError(400, _msg(lang, "archive_unreadable")) from exc

                activity = parse_file(extracted)
                if activity is None:
                    skipped_unreadable += 1
                    if len(unreadable_names) < 5:
                        unreadable_names.append(output_name)
                    continue
                if not _has_usable_points(activity):
                    skipped_no_gps += 1
                    continue
                fingerprint = fingerprint_activity(activity)
                if fingerprint in seen:
                    duplicates += 1
                    continue
                accepted.append((extracted, output_name))

            stored_names = [output_name for _, output_name in accepted]
            replaced = False
            if accepted:
                target_dir.mkdir(parents=True, exist_ok=True)
                replaced = any(
                    (target_dir / output_name).exists() for output_name in stored_names
                )
                for temp_path, output_name in accepted:
                    temp = target_dir / f".{output_name}.upload"
                    try:
                        shutil.copyfile(temp_path, temp)
                        temp.replace(target_dir / output_name)
                    finally:
                        temp.unlink(missing_ok=True)

    return _running_result(
        filename=name,
        bytes_len=len(body),
        imported=len(accepted),
        duplicates=duplicates,
        skipped_no_gps=skipped_no_gps,
        skipped_fit=skipped_fit,
        skipped_unreadable=skipped_unreadable,
        skipped_unreadable_names=unreadable_names,
        filenames=stored_names,
        path=target_dir / stored_names[0] if stored_names else None,
        replaced=replaced,
    )


def _store_running_single(
    name: str,
    suffix: str,
    body: bytes,
    folder: Path,
    lang: str = "en",
) -> dict:
    stored_name = name[:-3] if suffix in _GZIP_ACTIVITY_SUFFIXES else name
    payload = (
        _decompress_gzip_bytes(body, lang)
        if suffix in _GZIP_ACTIVITY_SUFFIXES
        else body
    )
    with tempfile.TemporaryDirectory(prefix="coach-upload-") as probe_dir:
        probe = Path(probe_dir) / stored_name
        probe.write_bytes(payload)
        activity = parse_file(probe)
        if activity is None:
            raise UploadError(422, rejection_message("running", suffix, lang))
        fingerprint = fingerprint_activity(activity)
        if fingerprint in _existing_fingerprints(folder, exclude_name=stored_name):
            return _running_result(
                filename=stored_name,
                bytes_len=len(body),
                duplicates=1,
            )

    folder.mkdir(parents=True, exist_ok=True)
    target = folder / stored_name
    temp = folder / f".{stored_name}.upload"
    replaced = target.exists()
    try:
        temp.write_bytes(payload)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return _running_result(
        filename=stored_name,
        bytes_len=len(body),
        imported=1,
        filenames=[stored_name],
        path=target,
        replaced=replaced,
    )


def _running_summary(stored: dict, lang: str = "en") -> str:
    strings = _RUNNING_SUMMARY[_lang(lang)]
    parts: list[str] = []

    def add(count: int, key: str) -> None:
        if not count:
            return
        form = "one" if count == 1 else "other"
        parts.append(strings[f"{key}_{form}"].format(n=count))

    add(int(stored.get("imported") or 0), "imported")
    add(int(stored.get("duplicates") or 0), "duplicates")
    add(int(stored.get("skipped_fit") or 0), "fit")
    add(int(stored.get("skipped_no_gps") or 0), "no_gps")
    add(int(stored.get("skipped_unreadable") or 0), "unreadable")
    if not parts:
        return strings["nothing"]
    return ". ".join(parts) + "."


def running_upload_summary(stored: dict, lang: str = "en") -> str:
    """One short sentence (EN/FR) describing what a running upload did."""
    return _running_summary(stored, lang)


def store_upload(
    category: str,
    raw_filename: str,
    body: bytes,
    target_dir: Path | None = None,
    lang: str = "en",
) -> dict:
    """Validate an upload and atomically place it in its data folder.

    Returns a dict describing what was stored; raises :class:`UploadError` when
    the file is rejected. The file is written to a hidden temp path in the same
    directory first, so a rejected upload never replaces a good file, and the
    final move is atomic on the same filesystem.

    ``target_dir`` is the folder of the workspace the request belongs to; it
    defaults to the local-mode folder, which keeps the pre-tenancy behaviour.
    ``lang`` selects the language of the rejection message (English default).
    """
    check_category(category, lang)
    name = sanitize_filename(raw_filename, lang)
    suffix = check_extension(category, name, lang)

    if not body:
        raise UploadError(400, _msg(lang, "empty_file"))
    if len(body) > UPLOAD_MAX_BYTES:
        raise UploadError(413, _msg(lang, "file_too_large"))

    folder = target_dir or UPLOAD_DIRECTORIES[category]

    if category == "running":
        if suffix == ".zip":
            return _extract_running_zip(name, body, folder, lang)
        return _store_running_single(name, suffix, body, folder, lang)

    # Validate in a temporary file that carries the real extension, outside the
    # data folder, so a rejected upload never appears in a scan and parsers see
    # the extension they dispatch on.
    with tempfile.TemporaryDirectory(prefix="coach-upload-") as probe_dir:
        probe = Path(probe_dir) / name
        probe.write_bytes(body)
        if not validate_file(category, probe):
            raise UploadError(422, rejection_message(category, suffix, lang))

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
