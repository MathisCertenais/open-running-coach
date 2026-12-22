"""Synthetic FIT writer for the parser tests.

Builds an activity file from the canonical synthetic run (``track.py``): header,
file_id, session, record messages and trailing CRC, using the Garmin FIT profile
field numbers and base types. Options cover the shapes the reader must tolerate:
12- or 14-byte header, big-endian definitions, compressed timestamp headers,
developer fields, skipped messages and treadmill runs without positions.
"""

from __future__ import annotations

import struct
from datetime import datetime, timezone
from pathlib import Path

from .track import Run, Sample

FIT_EPOCH = datetime(1989, 12, 31)  # naive UTC: FIT timestamps are UTC seconds

# Base type bytes as stored in a field definition (0x80 = endian-aware type).
ENUM = 0x00
UINT8 = 0x02
UINT16 = 0x84
SINT32 = 0x85
UINT32 = 0x86

# Invalid sentinel per struct format, written when a sample has no value.
_INVALID = {"B": 0xFF, "H": 0xFFFF, "I": 0xFFFFFFFF, "i": 0x7FFFFFFF}

# (field number, base type byte, struct format)
_FILE_ID_FIELDS = [(0, ENUM, "B"), (4, UINT32, "I")]
_SESSION_FIELDS = [(2, UINT32, "I"), (5, ENUM, "B"), (6, ENUM, "B")]
_SPORT_FIELDS = [(0, ENUM, "B"), (1, ENUM, "B")]
_EVENT_FIELDS = [(253, UINT32, "I"), (0, ENUM, "B"), (1, ENUM, "B")]
_UNKNOWN_FIELDS = [(2, UINT16, "H"), (3, SINT32, "i")]


def fit_timestamp(dt: datetime) -> int:
    """Convert a UTC datetime to FIT seconds since 1989-12-31T00:00:00Z."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return int((dt - FIT_EPOCH).total_seconds())


def semicircles(degrees: float) -> int:
    """Convert degrees to FIT semicircles (2^31 per 180 degrees)."""
    return round(degrees * (1 << 31) / 180.0)


def fit_crc(data: bytes) -> int:
    """FIT CRC-16 (reflected poly 0xA001, init 0)."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def _pack(endian: str, fmt: str, value: int | None) -> bytes:
    return struct.pack(endian + fmt, _INVALID[fmt] if value is None else value)


def _definition(
    local_num: int,
    mesg_num: int,
    fields: list[tuple[int, int, str]],
    endian: str,
    developer_fields: tuple[tuple[int, int, int], ...] = (),
) -> bytes:
    header = 0x40 | local_num | (0x20 if developer_fields else 0)
    out = bytearray([header, 0x00, 0 if endian == "<" else 1])
    out += struct.pack(endian + "HB", mesg_num, len(fields))
    for num, base_type, fmt in fields:
        out += bytes([num, struct.calcsize(fmt), base_type])
    if developer_fields:
        out.append(len(developer_fields))
        for num, size, dev_index in developer_fields:
            out += bytes([num, size, dev_index])
    return bytes(out)


def _data(
    local_num: int,
    fields: list[tuple[int, int, str]],
    values: list[int | None],
    endian: str,
    *,
    developer_payload: bytes = b"",
    compressed_offset: int | None = None,
) -> bytes:
    header = (
        0x80 | (local_num << 5) | compressed_offset
        if compressed_offset is not None
        else local_num
    )
    out = bytearray([header])
    for (_, _, fmt), value in zip(fields, values):
        out += _pack(endian, fmt, value)
    out += developer_payload
    return bytes(out)


def _record_fields(
    *, with_timestamp: bool, with_gps: bool, enhanced_fields: bool
) -> list[tuple[int, int, str]]:
    fields: list[tuple[int, int, str]] = []
    if with_timestamp:
        fields.append((253, UINT32, "I"))
    if with_gps:
        fields += [(0, SINT32, "i"), (1, SINT32, "i")]
    fields.append((2, UINT16, "H"))
    if enhanced_fields:
        fields.append((78, UINT32, "I"))
    fields += [
        (3, UINT8, "B"),
        (4, UINT8, "B"),
        (5, UINT32, "I"),
        (6, UINT16, "H"),
    ]
    if enhanced_fields:
        fields.append((73, UINT32, "I"))
    return fields


def _record_values(
    sample: Sample,
    timestamp: int,
    cumulative_m: float,
    *,
    with_timestamp: bool,
    with_gps: bool,
    enhanced_fields: bool,
) -> list[int | None]:
    values: list[int | None] = []
    if with_timestamp:
        values.append(timestamp)
    if with_gps:
        values += [semicircles(sample.lat), semicircles(sample.lon)]
    altitude = round((sample.ele + 500.0) * 5.0)
    values.append(altitude)
    if enhanced_fields:
        values.append(altitude)
    values += [
        round(sample.hr) if sample.hr is not None else None,
        round(sample.cadence) if sample.cadence is not None else None,
        round(cumulative_m * 100.0),
        round(sample.speed * 1000.0),
    ]
    if enhanced_fields:
        values.append(round(sample.speed * 1000.0))
    return values


def wrap_messages(body: bytes, header_size: int = 12) -> bytes:
    """Wrap raw message bytes in a valid FIT header and trailing CRC."""
    if header_size not in (12, 14):
        raise ValueError("FIT header size is 12 or 14")
    header = struct.pack("<BBHI", header_size, 0x20, 0x08A2, len(body)) + b".FIT"
    if header_size == 14:
        header += struct.pack("<H", fit_crc(header))
    payload = header + body
    return payload + struct.pack("<H", fit_crc(payload))


def fit_bytes(
    run: Run,
    *,
    header_size: int = 12,
    endian: str = "<",
    compressed: bool = False,
    enhanced_fields: bool = True,
    with_gps: bool = True,
    with_session: bool = True,
    with_file_id: bool = True,
    with_sport_message: bool = False,
    with_developer_fields: bool = False,
    with_unknown_messages: bool = True,
    sport: int = 1,
    sub_sport: int = 0,
) -> bytes:
    """Render the synthetic run as FIT bytes."""
    body = bytearray()
    start = fit_timestamp(run.start)

    if with_file_id:
        body += _definition(0, 0, _FILE_ID_FIELDS, endian)
        body += _data(0, _FILE_ID_FIELDS, [4, start], endian)  # type = activity
    if with_session:
        body += _definition(1, 18, _SESSION_FIELDS, endian)
        body += _data(1, _SESSION_FIELDS, [start, sport, sub_sport], endian)
    if with_sport_message:
        body += _definition(4, 12, _SPORT_FIELDS, endian)
        body += _data(4, _SPORT_FIELDS, [sport, sub_sport], endian)
    if with_unknown_messages:
        # event (21) and an unknown global message: both must be skipped.
        body += _definition(5, 21, _EVENT_FIELDS, endian)
        body += _data(5, _EVENT_FIELDS, [start, 0, 0], endian)
        body += _definition(6, 999, _UNKNOWN_FIELDS, endian)
        body += _data(6, _UNKNOWN_FIELDS, [42, -7], endian)

    developer_fields = ((1, 4, 0),) if with_developer_fields else ()
    developer_payload = b"\x01\x02\x03\x04" if with_developer_fields else b""
    full_fields = _record_fields(
        with_timestamp=True, with_gps=with_gps, enhanced_fields=enhanced_fields
    )
    compressed_fields = _record_fields(
        with_timestamp=False, with_gps=with_gps, enhanced_fields=enhanced_fields
    )
    body += _definition(2, 20, full_fields, endian, developer_fields)
    if compressed:
        body += _definition(3, 20, compressed_fields, endian, developer_fields)

    samples = run.samples
    cumulative_m = 0.0
    for index, sample in enumerate(samples):
        if index > 0:
            dt = (sample.t - samples[index - 1].t).total_seconds()
            cumulative_m += samples[index - 1].speed * dt
        timestamp = fit_timestamp(sample.t)
        values = _record_values(
            sample,
            timestamp,
            cumulative_m,
            with_timestamp=True,
            with_gps=with_gps,
            enhanced_fields=enhanced_fields,
        )
        if compressed and index > 0:
            body += _data(
                3,
                compressed_fields,
                _record_values(
                    sample,
                    timestamp,
                    cumulative_m,
                    with_timestamp=False,
                    with_gps=with_gps,
                    enhanced_fields=enhanced_fields,
                ),
                endian,
                developer_payload=developer_payload,
                compressed_offset=timestamp & 0x1F,
            )
        else:
            body += _data(
                2,
                full_fields,
                values,
                endian,
                developer_payload=developer_payload,
            )

    return wrap_messages(bytes(body), header_size=header_size)


def write_fit(path: Path, run: Run, **kwargs: object) -> Path:
    """Write a synthetic FIT file and return it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(fit_bytes(run, **kwargs))
    return path
