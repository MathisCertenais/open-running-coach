"""Parser for FIT activity files (Garmin, Coros, Wahoo, Polar, Strava originals).

A minimal reader of the FIT binary protocol on the standard library: header and
CRC, definition and data messages, compressed timestamps, `record` points and
`session` sport. Developer fields and any other message are skipped. Field
numbers, base types, the FIT epoch (1989-12-31T00:00:00Z), semicircles and the
CRC-16/ARC (poly 0xA001, init 0, over header and data) follow the Garmin FIT
Protocol / Profile.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from ..config import FIT_MAX_RECORDS, UPLOAD_MAX_BYTES
from .model import Activity, TrackPoint, _normalize_type, derive_id

_FIT_EPOCH = datetime(1989, 12, 31, tzinfo=timezone.utc)
_SEMICIRCLES_PER_DEGREE = (1 << 31) / 180.0
_TIMESTAMP_MASK = 0x1F  # 5-bit rollover for compressed timestamps

# Global message numbers the reader understands; every other message is skipped.
_MSG_FILE_ID = 0
_MSG_SPORT = 12
_MSG_SESSION = 18
_MSG_RECORD = 20

_FIELD_TIMESTAMP = 253

# Definition base-type byte (low 5 bits) -> (struct code, size, invalid sentinel).
# A sentinel means "no value". String, float and byte types are skipped: none of
# the fields read here uses them. Structures that do not match their base type
# size are skipped too (arrays or unexpected field definitions).
_BASE_TYPES: dict[int, tuple[str, int, int]] = {
    0: ("B", 1, 0xFF),  # enum
    1: ("b", 1, 0x7F),  # sint8
    2: ("B", 1, 0xFF),  # uint8
    3: ("h", 2, 0x7FFF),  # sint16
    4: ("H", 2, 0xFFFF),  # uint16
    5: ("i", 4, 0x7FFFFFFF),  # sint32
    6: ("I", 4, 0xFFFFFFFF),  # uint32
    10: ("B", 1, 0x00),  # uint8z
    11: ("H", 2, 0x0000),  # uint16z
    12: ("I", 4, 0x00000000),  # uint32z
    14: ("q", 8, 0x7FFFFFFFFFFFFFFF),  # sint64
    15: ("Q", 8, 0xFFFFFFFFFFFFFFFF),  # uint64
    16: ("Q", 8, 0x0000000000000000),  # uint64z
}

# Fields worth unpacking per message. Record field 5 (cumulative distance) is
# not read: TrackPoint has no distance attribute and the app derives distance
# from positions and speed, as it does for GPX and TCX.
_WANTED_FIELDS: dict[int, frozenset[int]] = {
    _MSG_RECORD: frozenset({0, 1, 2, 3, 4, 6, 52, 53, 73, 78}),
    _MSG_SESSION: frozenset({2, 5, 6}),
    _MSG_SPORT: frozenset({0, 1}),
    _MSG_FILE_ID: frozenset({4}),
}

# FIT sport enum, mapped onto the shared activity types through _normalize_type.
_SPORTS = {
    1: "running",
    2: "cycling",
    5: "swimming",
    11: "walking",
    17: "hiking",
    21: "cycling",  # e-biking counts as cycling, not as running statistics
}
_RUNNING_SUB_SPORTS = {
    2: "street_running",
    3: "trail_running",
    4: "track_running",
}


class _FitError(Exception):
    """A FIT file failed validation or could not be decoded."""


@dataclass(frozen=True)
class _FieldDef:
    num: int
    size: int
    base_id: int


@dataclass(frozen=True)
class _Definition:
    mesg_num: int
    endian: str
    fields: tuple[_FieldDef, ...]
    dev_bytes: int


def _crc16(data: bytes) -> int:
    """FIT CRC-16: reflected 0xA001, initial value 0 (Garmin FIT SDK)."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def _check_header_and_crc(data: bytes) -> tuple[int, int]:
    """Validate the FIT header, size and file CRC; return (header_size, data_size)."""
    if len(data) < 12:
        raise _FitError("truncated header")
    header_size = data[0]
    if header_size < 12 or header_size > len(data):
        raise _FitError("invalid header size")
    if data[8:12] != b".FIT":
        raise _FitError("missing .FIT signature")
    data_size = struct.unpack_from("<I", data, 4)[0]
    if header_size >= 14:
        header_crc = struct.unpack_from("<H", data, 12)[0]
        # Some devices write 0 to mean "header CRC not computed".
        if header_crc != 0 and header_crc != _crc16(data[:12]):
            raise _FitError("header CRC mismatch")
    needed = header_size + data_size + 2
    if len(data) < needed:
        raise _FitError("truncated file")
    if len(data) > needed:
        raise _FitError("unexpected trailing bytes")
    stored_crc = struct.unpack_from("<H", data, needed - 2)[0]
    # The file CRC covers the header as stored and the data records; a 14-byte
    # header's CRC bytes are part of the header and therefore included.
    if _crc16(data[: header_size + data_size]) != stored_crc:
        raise _FitError("file CRC mismatch")
    return header_size, data_size


def _read_field(block: bytes, endian: str, base_id: int) -> Optional[int]:
    """Decode one scalar field, or return None for invalid/unhandled values."""
    spec = _BASE_TYPES.get(base_id)
    if spec is None:
        return None
    code, size, invalid = spec
    if len(block) != size:
        return None
    value: int = struct.unpack(endian + code, block)[0]
    return None if value == invalid else value


def _read_definition(
    data: bytes, pos: int, end: int, header: int
) -> tuple[_Definition, int]:
    """Parse a definition message (architecture, fields, developer field sizes)."""
    if pos + 5 > end:
        raise _FitError("truncated definition message")
    architecture = data[pos + 1]
    if architecture not in (0, 1):
        raise _FitError("unknown architecture")
    endian = "<" if architecture == 0 else ">"
    mesg_num, num_fields = struct.unpack_from(endian + "HB", data, pos + 2)
    pos += 5
    if pos + 3 * num_fields > end:
        raise _FitError("truncated definition fields")
    fields: list[_FieldDef] = []
    for _ in range(num_fields):
        fields.append(
            _FieldDef(num=data[pos], size=data[pos + 1], base_id=data[pos + 2] & 0x1F)
        )
        pos += 3
    dev_bytes = 0
    if header & 0x20:  # developer data flag: definitions and payload are skipped
        if pos >= end:
            raise _FitError("truncated developer field definitions")
        num_dev = data[pos]
        pos += 1
        if pos + 3 * num_dev > end:
            raise _FitError("truncated developer field definitions")
        for _ in range(num_dev):
            dev_bytes += data[pos + 1]
            pos += 3
    return _Definition(mesg_num, endian, tuple(fields), dev_bytes), pos


def _read_data_message(
    data: bytes, pos: int, end: int, definition: _Definition
) -> tuple[dict[int, Any], int]:
    """Decode the fields the reader needs and skip every other byte."""
    wanted = _WANTED_FIELDS.get(definition.mesg_num, frozenset())
    values: dict[int, Any] = {}
    for field in definition.fields:
        if pos + field.size > end:
            raise _FitError("truncated data message")
        if field.num == _FIELD_TIMESTAMP or field.num in wanted:
            value = _read_field(
                data[pos : pos + field.size], definition.endian, field.base_id
            )
            if value is not None:
                values[field.num] = value
        pos += field.size
    if pos + definition.dev_bytes > end:
        raise _FitError("truncated developer fields")
    return values, pos + definition.dev_bytes


def _fit_time(raw: Optional[int]) -> Optional[datetime]:
    if raw is None:
        return None
    return _FIT_EPOCH + timedelta(seconds=raw)


def _semicircles_to_degrees(raw: Optional[int], limit: float) -> Optional[float]:
    if raw is None:
        return None
    degrees = raw / _SEMICIRCLES_PER_DEGREE
    if abs(degrees) > limit:
        return None
    return degrees


def _cadence(values: dict[int, Any]) -> Optional[float]:
    """Cadence in rpm, preferring cadence256 and tolerating fractional values."""
    cadence256 = values.get(52)
    if cadence256 is not None:
        return cadence256 / 256.0
    base = values.get(4)
    fractional = values.get(53)
    if base is None and fractional is None:
        return None
    value = float(base) if base is not None else 0.0
    if fractional is not None:
        value += fractional / 128.0
    return value


def _record_point(values: dict[int, Any], timestamp_raw: Optional[int]) -> TrackPoint:
    lat = _semicircles_to_degrees(values.get(0), 90.0)
    lon = _semicircles_to_degrees(values.get(1), 180.0)
    altitude = values.get(78)
    if altitude is None:
        altitude = values.get(2)
    ele = altitude / 5.0 - 500.0 if altitude is not None else None
    hr_raw = values.get(3)
    # 0 means "no reading" on most watches and is rejected by compute_stats too.
    hr = float(hr_raw) if hr_raw else None
    speed_raw = values.get(73)
    if speed_raw is None:
        speed_raw = values.get(6)
    speed = speed_raw / 1000.0 if speed_raw is not None else None
    return TrackPoint(
        lat=lat,
        lon=lon,
        ele=ele,
        time=_fit_time(timestamp_raw),
        speed=speed,
        hr=hr,
        cadence=_cadence(values),
    )


def _sport_name(sport: Optional[int], sub_sport: Optional[int]) -> str:
    if sport is None or sport == 0:
        return "unknown"
    if sport == 1:
        return _RUNNING_SUB_SPORTS.get(sub_sport or 0, "running")
    return _SPORTS.get(sport, "other")


def _consume_message(
    mesg_num: int,
    values: dict[int, Any],
    timestamp_raw: Optional[int],
    points: list[TrackPoint],
    session: dict[int, Any],
    sport_message: dict[int, Any],
    file_id: dict[int, Any],
) -> None:
    if mesg_num == _MSG_RECORD:
        has_position = 0 in values or 1 in values
        if timestamp_raw is None and not has_position:
            return
        if len(points) >= FIT_MAX_RECORDS:
            raise _FitError("too many record points")
        points.append(_record_point(values, timestamp_raw))
    elif mesg_num == _MSG_SESSION:
        session.update(values)
    elif mesg_num == _MSG_SPORT:
        sport_message.update(values)
    elif mesg_num == _MSG_FILE_ID:
        file_id.update(values)


def _parse_fit(data: bytes, path: Path) -> Activity:
    header_size, data_size = _check_header_and_crc(data)
    pos = header_size
    end = header_size + data_size
    definitions: dict[int, _Definition] = {}
    last_timestamp: Optional[int] = None
    points: list[TrackPoint] = []
    session: dict[int, Any] = {}
    sport_message: dict[int, Any] = {}
    file_id: dict[int, Any] = {}

    while pos < end:
        header = data[pos]
        pos += 1
        if header & 0x80:
            # Compressed timestamp header: 2 bits of local type, 5 bits of
            # seconds offset relative to the last timestamp seen.
            local_num = (header >> 5) & 0x03
            offset = header & _TIMESTAMP_MASK
            definition = definitions.get(local_num)
            if definition is None:
                raise _FitError("compressed timestamp without a definition")
            values, pos = _read_data_message(data, pos, end, definition)
            timestamp_raw = values.pop(_FIELD_TIMESTAMP, None)
            if timestamp_raw is not None:
                last_timestamp = timestamp_raw
            if last_timestamp is None:
                ts_raw = None
            else:
                ts_raw = (last_timestamp & ~_TIMESTAMP_MASK) + offset
                if offset < (last_timestamp & _TIMESTAMP_MASK):
                    ts_raw += _TIMESTAMP_MASK + 1
                last_timestamp = ts_raw
            _consume_message(
                definition.mesg_num,
                values,
                ts_raw,
                points,
                session,
                sport_message,
                file_id,
            )
            continue
        if header & 0x40:
            local_num = header & 0x0F
            definition, pos = _read_definition(data, pos, end, header)
            definitions[local_num] = definition
            continue
        local_num = header & 0x0F
        definition = definitions.get(local_num)
        if definition is None:
            raise _FitError("data message without a definition")
        values, pos = _read_data_message(data, pos, end, definition)
        timestamp_raw = values.pop(_FIELD_TIMESTAMP, None)
        if timestamp_raw is not None:
            last_timestamp = timestamp_raw
        _consume_message(
            definition.mesg_num,
            values,
            timestamp_raw,
            points,
            session,
            sport_message,
            file_id,
        )

    if not points:
        raise _FitError("no record points")

    if 5 in session or 6 in session:
        sport = session.get(5)
        sub_sport = session.get(6)
    elif 0 in sport_message or 1 in sport_message:
        sport = sport_message.get(0)
        sub_sport = sport_message.get(1)
    else:
        sport = sub_sport = None
    activity_type_raw = _sport_name(sport, sub_sport)

    session_start = _fit_time(session.get(2))
    if session_start is None:
        session_start = _fit_time(file_id.get(4))
    first_time = next((p.time for p in points if p.time is not None), session_start)

    return Activity(
        id=derive_id("fit", first_time),
        filename=path.name,
        name=path.stem,
        description=None,
        activity_type=_normalize_type(activity_type_raw),
        activity_type_raw=activity_type_raw,
        points=points,
        segments=[points],
        markers=[],
    )


def parse_fit(path: Path) -> Optional[Activity]:
    """Parse a FIT file into an Activity, or return None if invalid."""
    try:
        with path.open("rb") as handle:
            data = handle.read(UPLOAD_MAX_BYTES + 1)
        if len(data) > UPLOAD_MAX_BYTES:
            raise _FitError("file exceeds the upload size limit")
        return _parse_fit(data, path)
    except (_FitError, OSError):
        return None
