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
* `##` is the hour in steps of 4: `hour * 4`, from `00` at midnight through `92` at 11 PM.
  The first visit in that hour uses that base. The next three visits in the same
  hour use `base + 1`, `base + 2`, and `base + 3` (11 PM therefore ends at `95`).
* Even years are `DDY##`. 11 December 2026 at 9:00, first visit, is `NG636`.
  The next visit that hour is `NG637`. The first visit at 14:00 is `NG656`.
* Odd years are `YDD##`. 11 December 2027 at 9:00, first visit, is `7NG36`.

A fifth distinct visit in one hour takes the next unused two-digit slot from
`00` through `99`. If every slot is already used, assignment stops with an
error. Captures within 600 seconds on the same date share a code. Original
file bytes are not part of these identifiers.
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
_SHOOT_EVEN = re.compile(r"^[A-Z]{2}[0-9][0-9]{2}$")
_SHOOT_ODD = re.compile(r"^[0-9][A-Z]{2}[0-9]{2}$")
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


def hour_slot(hour: int, index_in_hour: int, used: set[int] | None = None) -> int:
    """Base slot is hour*4. The first four visits use base through base+3. A fifth takes the next free slot."""
    if not 0 <= int(hour) <= 23:
        raise PlaceIdError("hour must be 0 through 23")
    taken = used or set()
    base = int(hour) * 4
    if int(index_in_hour) < 4:
        preferred = base + int(index_in_hour)
        if preferred not in taken and preferred <= 99:
            return preferred
    start = min(99, base + max(int(index_in_hour), 4))
    for slot in list(range(start, 100)) + list(range(0, start)):
        if slot not in taken:
            return slot
    raise PlaceIdError("no unused 2-digit shoot slot remains on this day (00-99)")


def shoot_id_for(when: _dt.datetime, slot: int) -> str:
    if not 0 <= int(slot) <= 99:
        raise PlaceIdError("hour slot must be 00 through 99")
    stamp = when.astimezone(_dt.timezone.utc) if when.tzinfo else when
    dd = day_code(stamp.timetuple().tm_yday)
    year_digit = str(stamp.year % 10)
    digits = f"{int(slot):02d}"
    if stamp.year % 2 == 0:
        return f"{dd}{year_digit}{digits}"
    return f"{year_digit}{dd}{digits}"


def validate_shoot_id(shoot_id: str, location_id: str | None = None) -> str:
    """Accept a 5-character DDY## or YDD## code. The place code is a separate 4-character pattern."""
    del location_id
    if _SHOOT_EVEN.fullmatch(shoot_id or ""):
        day_of_year_from_code(shoot_id[:2])
        return shoot_id
    if _SHOOT_ODD.fullmatch(shoot_id or ""):
        day_of_year_from_code(shoot_id[1:3])
        return shoot_id
    raise PlaceIdError("shoot_id must be DDY## in an even year or YDD## in an odd year")


def shoot_ids_for_moments(moments: list[_dt.datetime]) -> list[str]:
    """One code per moment. Inside one year, plain text order follows capture time down to the hour."""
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
    used: dict[_dt.date, set[int]] = {}
    hour_count: dict[tuple[_dt.date, int], int] = {}
    codes = [""] * len(moments)
    for group in groups:
        stamp = min(moments[index] for index in group)
        day = stamp.date()
        key = (day, stamp.hour)
        index_in_hour = hour_count.get(key, 0)
        hour_count[key] = index_in_hour + 1
        slot = hour_slot(stamp.hour, index_in_hour, used.setdefault(day, set()))
        used[day].add(slot)
        code = shoot_id_for(stamp, slot)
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
