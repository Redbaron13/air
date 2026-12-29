"""Shared US Eastern (America/New_York) date/year helper (pure stdlib).

Uses ZoneInfo('America/New_York') when system tzdata is installed; falls back to
exact US DST transitions (2nd Sunday March 07:00 UTC -> 1st Sunday November 06:00 UTC)
on minimal environments lacking tzdata (e.g., bare Windows Python).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def eastern_now(now_utc: datetime | None = None) -> datetime:
    dt = now_utc or datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    try:
        return dt.astimezone(ZoneInfo("America/New_York"))
    except ZoneInfoNotFoundError:
        y = dt.year
        mar1 = date(y, 3, 1)
        dst_start = datetime(y, 3, 8 + (6 - mar1.weekday()) % 7, 7, 0, tzinfo=timezone.utc)
        nov1 = date(y, 11, 1)
        dst_end = datetime(y, 11, 1 + (6 - nov1.weekday()) % 7, 6, 0, tzinfo=timezone.utc)
        offset = timedelta(hours=-4 if dst_start <= dt < dst_end else -5)
        return dt.astimezone(timezone(offset))


def eastern_date(now_utc: datetime | None = None) -> date:
    return eastern_now(now_utc).date()


def eastern_year(now_utc: datetime | None = None) -> int:
    return eastern_now(now_utc).year
