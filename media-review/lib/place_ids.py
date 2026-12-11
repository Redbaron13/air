"""Place and shoot identifiers for the media-review catalog and the AIR pipeline.

`location_id` is a random 4-character code, unique per established place. It is
not chronological.

* Type 1 (letter-first) matches one of `A#a#`, `a#A#`, `a#a#`, `A#A#`.
  Example: `K4p2`.
* Type 2 (digit-first) matches one of `#a#A`, `#A#a`, `#aA#`, `#Aa#`.
  Example: `4Kp2`.

`shoot_id` is a 4-character code that increases inside one location and one
calendar year. String sort matches assignment order.

* A type 1 location uses `AA##`, starting at `AA01`. The number runs `01`–`99`,
  then the letters advance: `AA99` is followed by `AB01`.
* A type 2 location uses `##AA`, starting at `01AA`. The letters run `AA`–`ZZ`,
  then the number advances: `01ZZ` is followed by `02AA`.

The same `shoot_id` may be used at another location, or again in another year
at this location. It is unique for one location within one calendar year.
A visit reuses a shoot when capture times are within 600 seconds, the same
window the AIR pipeline uses to split visits. Original file bytes are not
part of these identifiers.
"""

from __future__ import annotations

import datetime as _dt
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
_SHOOT_TYPE1 = re.compile(r"^[A-Z]{2}\d{2}$")
_SHOOT_TYPE2 = re.compile(r"^\d{2}[A-Z]{2}$")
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


def validate_shoot_id(shoot_id: str, location_id: str) -> str:
    kind = location_type(validate_location_id(location_id))
    if kind == 1 and _SHOOT_TYPE1.fullmatch(shoot_id or "") and not shoot_id.endswith("00"):
        return shoot_id
    if kind == 2 and _SHOOT_TYPE2.fullmatch(shoot_id or "") and not shoot_id.startswith("00"):
        return shoot_id
    expected = "AA##" if kind == 1 else "##AA"
    raise PlaceIdError(f"shoot_id {shoot_id!r} is not a {expected} code for this location_id.")


def _increment_letters(pair: str) -> str:
    first, second = pair
    if second != "Z":
        return first + chr(ord(second) + 1)
    if first == "Z":
        raise PlaceIdError("shoot sequence exhausted")
    return chr(ord(first) + 1) + "A"


def first_shoot_id(kind: int) -> str:
    if kind == 1:
        return "AA01"
    if kind == 2:
        return "01AA"
    raise PlaceIdError("location type must be 1 or 2")


def next_shoot_id(existing: list[str] | set[str], kind: int) -> str:
    """Next code after the lexicographic maximum. That maximum is the latest shoot."""
    codes = sorted(code for code in existing if code)
    if not codes:
        return first_shoot_id(kind)
    last = codes[-1]
    validate_shoot_id(last, "A0a0" if kind == 1 else "0Aa0")
    if kind == 1:
        letters, number = last[:2], int(last[2:])
        if number < 99:
            return f"{letters}{number + 1:02d}"
        return f"{_increment_letters(letters)}01"
    number, letters = int(last[:2]), last[2:]
    if letters != "ZZ":
        return f"{number:02d}{_increment_letters(letters)}"
    if number >= 99:
        raise PlaceIdError("shoot sequence exhausted")
    return f"{number + 1:02d}AA"


def shoot_order(kind: int, count: int) -> list[str]:
    codes: list[str] = []
    for _ in range(count):
        codes.append(next_shoot_id(codes, kind))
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
