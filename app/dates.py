"""Local-day helpers: one calendar date per activity everywhere in the app.

Days, weeks and months are grouped in the athlete's local time zone instead of
UTC, so a run just after midnight in France stays on its real day and "today"
changes at local midnight. ``COACH_TIMEZONE`` selects an IANA zone; it defaults
to the machine's zone in local mode and ``Europe/Paris`` in server mode. A
timestamp that carries its own non-UTC offset keeps the date of that offset:
the run happened there.
"""

from __future__ import annotations

import logging
import os
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import config

logger = logging.getLogger("coach")

_ZONE_CACHE: dict[tuple[str, str | None], tzinfo] = {}
_WARNED: set[str] = set()


def _zone_from_system() -> tzinfo:
    """Resolve the machine's zone, preferring its IANA name when available."""
    env_name = (os.environ.get("TZ") or "").strip().lstrip(":")
    if env_name:
        try:
            return ZoneInfo(env_name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    try:
        target = Path("/etc/localtime").resolve()
        marker = "/zoneinfo/"
        if marker in str(target):
            return ZoneInfo(str(target).split(marker, 1)[1])
    except (OSError, ZoneInfoNotFoundError, ValueError):
        pass
    try:
        name = Path("/etc/timezone").read_text(encoding="utf-8").strip()
        if name:
            return ZoneInfo(name)
    except (OSError, ZoneInfoNotFoundError, ValueError):
        pass
    local = datetime.now().astimezone().tzinfo
    return local or timezone.utc


def timezone_for_config() -> tzinfo:
    """The configured athlete time zone, with the documented default fallback."""
    name = (os.environ.get("COACH_TIMEZONE") or config.COACH_TIMEZONE or "").strip()
    default_kind = "Europe/Paris" if config.is_server_mode() else "system"
    key = (name, default_kind)
    cached = _ZONE_CACHE.get(key)
    if cached is not None:
        return cached

    if default_kind == "Europe/Paris":
        default_zone: tzinfo = ZoneInfo("Europe/Paris")
    else:
        default_zone = _zone_from_system()

    if not name:
        zone = default_zone
    else:
        try:
            zone = ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            if name not in _WARNED:
                logger.warning(
                    "Invalid COACH_TIMEZONE %r; falling back to the %s zone",
                    name,
                    default_kind,
                )
                _WARNED.add(name)
            zone = default_zone
    _ZONE_CACHE[key] = zone
    return zone


def local_date(moment: datetime) -> date:
    """Calendar date of a timestamp in the athlete's time zone.

    A timestamp carrying its own non-UTC offset keeps the date of that offset.
    Naive timestamps are treated as UTC, matching the parsers.
    """
    if moment.tzinfo is not None:
        offset = moment.utcoffset()
        if offset is not None and offset != timedelta(0):
            return moment.date()
    else:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone_for_config()).date()


def local_today() -> date:
    """Today's calendar date in the athlete's time zone."""
    return local_date(datetime.now(timezone.utc))
