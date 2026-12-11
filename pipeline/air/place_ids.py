"""The December 11 place and shoot codes. The rules live in the media-review catalog."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[2] / "media-review" / "lib" / "place_ids.py"
_SPEC = importlib.util.spec_from_file_location("media_review_place_ids", _PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"place id rules are missing at {_PATH}")
_MODULE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MODULE)

VISIT_GAP_S = _MODULE.VISIT_GAP_S
PlaceIdError = _MODULE.PlaceIdError
calendar_year = _MODULE.calendar_year
first_shoot_id = _MODULE.first_shoot_id
generate_location_id = _MODULE.generate_location_id
is_legacy_shoot = _MODULE.is_legacy_shoot
location_type = _MODULE.location_type
next_shoot_id = _MODULE.next_shoot_id
normalize_location_key = _MODULE.normalize_location_key
parse_capture = _MODULE.parse_capture
same_visit = _MODULE.same_visit
shoot_order = _MODULE.shoot_order
validate_location_id = _MODULE.validate_location_id
validate_shoot_id = _MODULE.validate_shoot_id
