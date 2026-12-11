"""Public titles, file names, and metadata labels.

Brand and location names are allowed when the caller labels them as a place,
a description, or a file name. They must not be presented as a client
relationship or an endorsement. Private street addresses, house numbers, GPS
coordinates, device serials, MAC addresses, and setup codes stay out.
"""
from __future__ import annotations

import re

ROLES = {"place", "description", "filename"}

_HOUSE = re.compile(
    r"\b\d{1,6}\s+[A-Za-z0-9.'-]+(?:\s+[A-Za-z0-9.'-]+){0,5}\s+"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Boulevard|Blvd|Court|Ct|Way|Place|Pl|Terrace|Ter|Circle|Cir)\b",
    re.IGNORECASE,
)
_UNIT = re.compile(r"\b(?:house|apt|apartment|unit)\s+#?\s*\d{1,6}\b", re.IGNORECASE)
_GPS = re.compile(r"\b-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}\b")
_MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
_SERIAL = re.compile(
    r"\b(?:camera|device)?\s*serial(?:\s*(?:no\.?|number))?\s*[:#]?\s*[A-Z0-9-]{4,}\b|\bS/?N\s*[:#]?\s*[A-Z0-9-]{4,}\b",
    re.IGNORECASE,
)
_SETUP = re.compile(r"\b(?:setup|pairing)\s+code\b", re.IGNORECASE)
_ENDORSE = re.compile(
    r"\b(?:our client|client status|endorsed by|official partner|sponsored by|paid partnership)\b",
    re.IGNORECASE,
)
_PRIVATE = (_HOUSE, _UNIT, _GPS, _MAC, _SERIAL, _SETUP)


def validate_public_text(text: str, *, role: str) -> str:
    if role not in ROLES:
        raise ValueError(
            "Brand and location names are permitted in titles, file names, and metadata only when labeled as places, and must not imply client status or endorsement."
        )
    if not isinstance(text, str) or not text.strip():
        raise ValueError("A public name is required.")
    cleaned = text.strip()
    if any(pattern.search(cleaned) for pattern in _PRIVATE):
        raise ValueError(
            "Private street addresses, house numbers, GPS metadata, and device serials, MACs, or setup codes are excluded."
        )
    if _ENDORSE.search(cleaned):
        raise ValueError("Names must not imply client status or endorsement.")
    return cleaned


def place_title(name: str) -> str:
    """A brand or location name that is explicitly labeled as a place."""
    return validate_public_text(name, role="place")
