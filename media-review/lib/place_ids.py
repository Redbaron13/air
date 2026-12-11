"""Place and shoot identifiers for the media-review catalog and the AIR pipeline.

`location_id` is a random 4-character code, unique per established place. It is
not chronological.

* Type 1 (letter-first) matches one of `A#a#`, `a#A#`, `a#a#`, `A#A#`.
  Example: `K4p2`.
* Type 2 (digit-first) matches one of `#a#A`, `#A#a`, `#aA#`, `#Aa#`.
  Example: `4Kp2`.

`shoot_id` is derived from the capture timestamp, not from ingestion order.
Within one calendar year a plain string sort is chronological.

* `DD` encodes the day of year. `day_index = day_of_year - 1`, then
  `DD = chr(65 + day_index // 26) + chr(65 + day_index % 26)`.
  `AA` is 1 January, `NG` is day 345 (11 December in a non-leap year),
  `OA` is day 365, and `OB` is day 366.
* `Y` is `year % 10`.
* `S` counts distinct visits at one location on that date: `1`–`9`, then `A`–`Z`.
* Even years use `DDYS` (`NG61` is the first 11 December 2026 visit).
* Odd years use `YDDS` (`7NG1` is the first 11 December 2027 visit).

Captures at one location within 600 seconds on the same date share a
`shoot_id`. A later visit that day uses the next `S`. Another date uses that
date's `DD` and `S = 1`. Original file bytes are not part of these identifiers.
"""

from __future__ import annotations

import datetime as _dt
import os
import re
import secrets
import string

VISIT_GAP_S = 600.0
_UPPER = string.ascii_uppercase
_LOWER = string.ascii_lowercase
_DIGITS = string.digits

_TYPE1 = (
    re.compile(r"^[A-Z]\d[a-z]\d$"),  # A#a#
    re.compile(r"^[a-z]\d[A-Z]\d$"),  # a#A#
    re.compile(r"^[a-z]\d[a-z]\d$"),  # a#a#
    re.compile(r"^[A-Z]\d[A-Z]\d$"),  # A#A#
)
_TYPE2 = (
    re.compile(r"^\d[a-z]\d[A-Z]$"),  # #a#A
    re.compile(r"^\d[A-Z]\d[a-z]$"),  # #A#a
    re.compile(r"^\d[a-z][A-Z]\d$"),  # #aA#
    re.compile(r"^\d[A-Z][a-z]\d$"),  # #Aa#
)
_DAILY = "123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_SHOOT_EVEN = re.compile(r"^[A-Z]{2}[0-9][1-9A-Z]$")
_SHOOT_ODD = re.compile(r"^[0-9][A-Z]{2}[1-9A-Z]$")
_LEGACY_SHOOT = re.compile(r"^(?:\d{6,8}|\d{4}-\d{2}-\d{2})$")


class PlaceIdError(ValueError):
    """A location or shoot code breaks the December 11 pattern rules."""


def normalize_location_key(label: str) -> str:
    text = (label or "").casefold()
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return re.sub(r"\s+", " ", text)


def location_type(location_id: str) -> int | None:
    if not location_id:
        return None
    if any(pattern.fullmatch(location_id) for pattern in _TYPE1):
        return 1
    if any(pattern.fullmatch(location_id) for pattern in _TYPE2):
        return 2
    return None


def is_legacy_shoot(shoot_id: str | None) -> bool:
    """A date-shaped shoot label from earlier catalog rows. It is not a pattern code."""
    return bool(shoot_id and _LEGACY_SHOOT.fullmatch(shoot_id))


def validate_location_id(location_id: str) -> str:
    if location_type(location_id) is None:
        raise PlaceIdError("location_id must match a type 1 (A#a#, a#A#, a#a#, A#A#) or type 2 (#a#A, #A#a, #aA#, #Aa#) pattern.")
    return location_id


def day_code(day_of_year: int) -> str:
    if not 1 <= int(day_of_year) <= 366:
        raise PlaceIdError("day of year must be 1 through 366")
    index = int(day_of_year) - 1
    return chr(65 + index // 26) + chr(65 + index % 26)


def day_of_year_from_code(code: str) -> int:
    if len(code) != 2 or not code.isalpha() or not code.isupper():
        raise PlaceIdError("day code must be two uppercase letters")
    index = (ord(code[0]) - 65) * 26 + (ord(code[1]) - 65)
    if not 0 <= index <= 365:
        raise PlaceIdError("day code is outside AA..OB")
    return index + 1


def sequence_char(number: int) -> str:
    if not 1 <= int(number) <= len(_DAILY):
        raise PlaceIdError("daily shoot sequence runs from 1 through Z")
    return _DAILY[int(number) - 1]


def shoot_id_for(when: _dt.datetime, sequence: str) -> str:
    if sequence not in _DAILY:
        raise PlaceIdError("daily shoot sequence runs from 1 through Z")
    stamp = when.astimezone(_dt.timezone.utc) if when.tzinfo else when
    dd = day_code(stamp.timetuple().tm_yday)
    year_digit = str(stamp.year % 10)
    if stamp.year % 2 == 0:
        return f"{dd}{year_digit}{sequence}"
    return f"{year_digit}{dd}{sequence}"


def validate_shoot_id(shoot_id: str, location_id: str | None = None) -> str:
    """Accept a DDYS or YDDS code. The place code is a separate pattern."""
    del location_id
    if _SHOOT_EVEN.fullmatch(shoot_id or ""):
        day_of_year_from_code(shoot_id[:2])
        return shoot_id
    if _SHOOT_ODD.fullmatch(shoot_id or ""):
        day_of_year_from_code(shoot_id[1:3])
        return shoot_id
    raise PlaceIdError("shoot_id must be DDYS in an even year or YDDS in an odd year")


def shoot_ids_for_moments(moments: list[_dt.datetime]) -> list[str]:
    """One code per moment. String order inside a year follows capture time."""
    groups: list[list[int]] = []
    for index, stamp in sorted(enumerate(moments), key=lambda item: item[1]):
        placed = False
        for group in groups:
            other = moments[group[0]]
            if stamp.date() == other.date() and any(
                abs((stamp - moments[member]).total_seconds()) <= VISIT_GAP_S for member in group
            ):
                group.append(index)
                placed = True
                break
        if not placed:
            groups.append([index])
    groups.sort(key=lambda group: min(moments[index] for index in group))
    day_count: dict[_dt.date, int] = {}
    codes = [""] * len(moments)
    for group in groups:
        stamp = min(moments[index] for index in group)
        day_count[stamp.date()] = day_count.get(stamp.date(), 0) + 1
        code = shoot_id_for(stamp, sequence_char(day_count[stamp.date()]))
        for index in group:
            codes[index] = code
    return codes


def _random_location(rng) -> str:
    kind = rng.randrange(2) + 1
    templates = (
        (
            lambda: rng.choice(_UPPER) + rng.choice(_DIGITS) + rng.choice(_LOWER) + rng.choice(_DIGITS),
            lambda: rng.choice(_LOWER) + rng.choice(_DIGITS) + rng.choice(_UPPER) + rng.choice(_DIGITS),
            lambda: rng.choice(_LOWER) + rng.choice(_DIGITS) + rng.choice(_LOWER) + rng.choice(_DIGITS),
            lambda: rng.choice(_UPPER) + rng.choice(_DIGITS) + rng.choice(_UPPER) + rng.choice(_DIGITS),
        )
        if kind == 1
        else (
            lambda: rng.choice(_DIGITS) + rng.choice(_LOWER) + rng.choice(_DIGITS) + rng.choice(_UPPER),
            lambda: rng.choice(_DIGITS) + rng.choice(_UPPER) + rng.choice(_DIGITS) + rng.choice(_LOWER),
            lambda: rng.choice(_DIGITS) + rng.choice(_LOWER) + rng.choice(_UPPER) + rng.choice(_DIGITS),
            lambda: rng.choice(_DIGITS) + rng.choice(_UPPER) + rng.choice(_LOWER) + rng.choice(_DIGITS),
        )
    )
    return rng.choice(templates)()


def generate_location_id(taken: set[str], rng=None) -> str:
    random = rng or secrets.SystemRandom()
    for _ in range(10000):
        code = _random_location(random)
        if code not in taken and location_type(code) is not None:
            return code
    raise PlaceIdError("could not generate a unique location_id")


def parse_capture(value: str | None) -> _dt.datetime | None:
    if not value or not str(value).strip():
        return None
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = _dt.datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_dt.timezone.utc)
    return parsed.astimezone(_dt.timezone.utc)


def resolve_timestamp(capture: str | None, file_path: str | None = None, ingested_at: str | None = None) -> _dt.datetime:
    """Capture metadata wins. Otherwise use the file mtime, then the ingestion time."""
    parsed = parse_capture(capture)
    if parsed is not None:
        return parsed
    if file_path:
        try:
            mtime = os.stat(file_path).st_mtime
        except OSError:
            mtime = None
        if mtime is not None:
            return _dt.datetime.fromtimestamp(mtime, _dt.timezone.utc)
    parsed = parse_capture(ingested_at)
    if parsed is not None:
        return parsed
    return _dt.datetime.now(_dt.timezone.utc)


def calendar_year(value: str | None) -> int | None:
    parsed = parse_capture(value)
    if parsed is None:
        return None
    return parsed.year


def same_visit(left: str | None, right: str | None, gap_s: float = VISIT_GAP_S) -> bool:
    a, b = parse_capture(left), parse_capture(right)
    if a is None or b is None or a.year != b.year:
        return False
    return abs((a - b).total_seconds()) <= gap_s
