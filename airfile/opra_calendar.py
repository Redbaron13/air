"""OPRA 7-business-day deadline helper excluding weekends and NJ holidays (decision 5aA).

Unscheduled closures and declared emergencies are loaded from
``config/opra_closure_days.json``. The loader fails closed: an invalid file
raises ``OpraClosureDaysError`` and is never ignored.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from pathlib import Path
from typing import Any

DEFAULT_HOLIDAYS_PATH = Path(__file__).resolve().parents[1] / "config" / "nj_holidays.json"
DEFAULT_CLOSURES_PATH = Path(__file__).resolve().parents[1] / "config" / "opra_closure_days.json"
DEFAULT_CLOSURES_SCHEMA_PATH = (
    Path(__file__).resolve().parents[1] / "config" / "opra_closure_days.schema.json"
)

CLOSURE_KINDS = frozenset({"closure", "emergency"})
CLOSURE_SCOPES = frozenset({"state", "county", "municipal", "agency"})
AGENCY_LEVELS = frozenset({"state", "county", "municipal"})
REMOTE_WORK_VALUES = frozenset({True, False, "unknown"})
ENTRY_REQUIRED_KEYS = (
    "kind",
    "start_date",
    "end_date",
    "scope",
    "reason",
    "source",
    "remote_work",
    "partial_day",
    "added_by",
    "added_on",
)
ENTRY_ALLOWED_KEYS = frozenset({*ENTRY_REQUIRED_KEYS, "agency"})
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
URL_RE = re.compile(r"^https?://[^\s]+$", re.IGNORECASE)
DOC_EXT_RE = re.compile(r"\.(pdf|html?|docx?|txt|md|eml|msg|rtf)$", re.IGNORECASE)
CITATION_RE = re.compile(
    r"(n\.?\s*j\.?\s*s\.?\s*a\.?|n\.?\s*j\.?\s*a\.?\s*c\.?|"
    r"executive order|\beo\s*(no\.?\s*)?\d+|p\.?\s*l\.?\s*\d{4})",
    re.IGNORECASE,
)
EMERGENCY_CITATION = "N.J.S.A. 47:1A-5(i)(2)"


class OpraClosureDaysError(ValueError):
    """Raised when ``config/opra_closure_days.json`` is missing or invalid."""


def load_nj_holidays(path: Path | None = None) -> dict[str, set[_dt.date]]:
    src = path or DEFAULT_HOLIDAYS_PATH
    if not src.is_file():
        return {}
    raw = json.loads(src.read_text(encoding="utf-8"))
    out: dict[str, set[_dt.date]] = {}
    for yr, dates in (raw.get("holidays") or {}).items():
        out[str(yr)] = {_dt.date.fromisoformat(d) for d in dates}
    return out


def _parse_iso_date(value: Any, field: str, index: int) -> _dt.date:
    if not isinstance(value, str) or not DATE_RE.fullmatch(value):
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: {field} must be YYYY-MM-DD, got {value!r}"
        )
    try:
        return _dt.date.fromisoformat(value)
    except ValueError as exc:
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: {field} is not a real calendar date: {value!r}"
        ) from exc


def _require_nonempty_str(value: Any, field: str, index: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: {field} must be a non-empty string"
        )
    return value


def source_authorizes_skip(source: Any) -> bool:
    """Return True only when source is a URL or document reference, not a placeholder."""
    if not isinstance(source, str):
        return False
    text = source.strip()
    if not text:
        return False
    lowered = text.lower()
    if "to attach" in lowered or "tbd" in lowered:
        return False
    if URL_RE.fullmatch(text):
        return True
    if "/" in text or "\\" in text:
        return True
    if DOC_EXT_RE.search(text):
        return True
    if CITATION_RE.search(text):
        return True
    return False


def _validate_entry(raw: Any, index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: expected an object, got {type(raw).__name__}"
        )
    extra = sorted(set(raw) - ENTRY_ALLOWED_KEYS)
    if extra:
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: unexpected field(s): {', '.join(extra)}"
        )
    missing = [key for key in ENTRY_REQUIRED_KEYS if key not in raw]
    if missing:
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: missing field(s): {', '.join(missing)}"
        )
    kind = raw["kind"]
    if kind not in CLOSURE_KINDS:
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: kind must be 'closure' or 'emergency', got {kind!r}"
        )
    scope = raw["scope"]
    if scope not in CLOSURE_SCOPES:
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: scope must be state, county, municipal, or agency, got {scope!r}"
        )
    start = _parse_iso_date(raw["start_date"], "start_date", index)
    end = _parse_iso_date(raw["end_date"], "end_date", index)
    if end < start:
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: end_date {raw['end_date']} is before start_date {raw['start_date']}"
        )
    added_on = _parse_iso_date(raw["added_on"], "added_on", index)
    reason = _require_nonempty_str(raw["reason"], "reason", index)
    added_by = _require_nonempty_str(raw["added_by"], "added_by", index)
    if not isinstance(raw["source"], str):
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: source must be a string"
        )
    remote_work = raw["remote_work"]
    if remote_work is not True and remote_work is not False and remote_work != "unknown":
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: remote_work must be true, false, or \"unknown\", got {remote_work!r}"
        )
    if not isinstance(raw["partial_day"], bool):
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: partial_day must be a boolean"
        )
    agency = raw.get("agency")
    if scope == "agency":
        if "agency" not in raw:
            raise OpraClosureDaysError(
                f"opra_closure_days.json entry {index}: agency is required when scope is 'agency'"
            )
        agency = _require_nonempty_str(agency, "agency", index)
    elif "agency" in raw:
        raise OpraClosureDaysError(
            f"opra_closure_days.json entry {index}: agency is allowed only when scope is 'agency'"
        )
    return {
        "kind": kind,
        "start_date": start,
        "end_date": end,
        "scope": scope,
        "agency": agency,
        "reason": reason,
        "source": raw["source"],
        "remote_work": remote_work,
        "partial_day": raw["partial_day"],
        "added_by": added_by,
        "added_on": added_on,
        "sourced": source_authorizes_skip(raw["source"]),
    }


def load_opra_closure_days(path: Path | None = None) -> list[dict[str, Any]]:
    """Load and strictly validate closure/emergency entries. Fail closed on any error."""
    src = path or DEFAULT_CLOSURES_PATH
    if not src.is_file():
        raise OpraClosureDaysError(
            f"OPRA closure days file is missing: {src}. Create {DEFAULT_CLOSURES_PATH.name} as []."
        )
    try:
        raw = json.loads(src.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise OpraClosureDaysError(
            f"OPRA closure days file is not valid JSON ({src}): {exc}"
        ) from exc
    if not isinstance(raw, list):
        raise OpraClosureDaysError(
            f"OPRA closure days file must be a JSON array, got {type(raw).__name__} ({src})"
        )
    return [_validate_entry(item, index) for index, item in enumerate(raw)]


def _request_value(request: Any, *keys: str) -> Any:
    if request is None:
        return None
    for key in keys:
        if isinstance(request, dict) and key in request:
            return request[key]
        try:
            return request[key]
        except Exception:
            value = getattr(request, key, None)
            if value is not None:
                return value
    return None


def _request_agency(request: Any) -> str | None:
    value = _request_value(request, "agency")
    if isinstance(value, str) and value:
        return value
    return None


def _request_level(request: Any) -> str | None:
    value = _request_value(request, "level", "agency_level", "agency_scope")
    if isinstance(value, str) and value.strip():
        return value.strip().lower()
    return None


def _entry_covers(entry: dict[str, Any], day: _dt.date) -> bool:
    return entry["start_date"] <= day <= entry["end_date"]


def _scope_status(entry: dict[str, Any], request: Any) -> str:
    """Return 'in', 'out', or 'ambiguous' for whether the entry applies to the request.

    Closures keep strict level matching. A sourced ``kind: emergency`` entry with
    ``scope: state`` applies at every agency level, including a missing level,
    because an emergency never skips days and only flags for human review.
    """
    if entry["kind"] == "emergency" and entry["scope"] == "state":
        return "in"
    level = _request_level(request)
    agency = _request_agency(request)
    if entry["scope"] == "agency":
        if agency is None or agency != entry["agency"]:
            return "out"
        if level is None:
            return "ambiguous"
        return "in"
    if level is None or level not in AGENCY_LEVELS:
        return "ambiguous"
    if level == entry["scope"]:
        return "in"
    return "out"


def _is_weekend_or_holiday(
    day: _dt.date, by_year: dict[str, set[_dt.date]], missing_years: set[int]
) -> tuple[bool, bool]:
    if day.weekday() >= 5:
        return True, False
    year_set = by_year.get(str(day.year))
    if year_set is None:
        missing_years.add(day.year)
        return False, False
    if day in year_set:
        return True, True
    return False, False


def _count_business_days(
    start: _dt.date,
    business_days: int,
    by_year: dict[str, set[_dt.date]],
    skip_dates: set[_dt.date],
) -> tuple[_dt.date, list[str], list[int], list[str]]:
    missing_years: set[int] = set()
    holidays_skipped: list[str] = []
    closures_skipped: list[str] = []
    cur = start
    added = 0
    while added < business_days:
        cur += _dt.timedelta(days=1)
        blocked, is_holiday = _is_weekend_or_holiday(cur, by_year, missing_years)
        if blocked:
            if is_holiday:
                holidays_skipped.append(cur.isoformat())
            continue
        if cur in skip_dates:
            closures_skipped.append(cur.isoformat())
            continue
        added += 1
    return cur, holidays_skipped, sorted(missing_years), closures_skipped


def _window_overlaps(start: _dt.date, deadline: _dt.date, entry: dict[str, Any]) -> bool:
    return start <= entry["end_date"] and deadline >= entry["start_date"]


def add_opra_business_days(
    start: _dt.date,
    business_days: int = 7,
    *,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
    request: Any = None,
) -> dict[str, Any]:
    """Compute statutory OPRA deadline skipping Sat/Sun and configured NJ holidays.

    Auto-skips a sourced, full-day, in-scope closure with ``remote_work`` false.
    Remote-work or partial-day closures return both possible due dates. Emergencies
    never skip days; a sourced emergency that overlaps the window sets
    ``deadline_suspended``. A ``scope: state`` emergency flags every agency level.
    """
    if business_days < 0:
        raise ValueError("business_days must be >= 0")
    by_year = load_nj_holidays(holidays_path)
    entries = load_opra_closure_days(closures_path)

    auto_skip_dates: set[_dt.date] = set()
    uncertain_skip_dates: set[_dt.date] = set()
    dual_reasons: list[str] = []
    unsourced_ignored: list[dict[str, Any]] = []
    ambiguous_entries: list[dict[str, Any]] = []
    emergencies_in_scope: list[dict[str, Any]] = []

    # Expand a generous horizon so classification covers both possible due dates.
    horizon = start + _dt.timedelta(days=max(business_days, 1) * 4 + 31)
    day = start + _dt.timedelta(days=1)
    while day <= horizon:
        for entry in entries:
            if not _entry_covers(entry, day):
                continue
            status = _scope_status(entry, request)
            summary = {
                "kind": entry["kind"],
                "start_date": entry["start_date"].isoformat(),
                "end_date": entry["end_date"].isoformat(),
                "scope": entry["scope"],
                "agency": entry["agency"],
                "reason": entry["reason"],
                "source": entry["source"],
            }
            if not entry["sourced"]:
                if summary not in unsourced_ignored:
                    unsourced_ignored.append(summary)
                continue
            if status == "out":
                continue
            if status == "ambiguous":
                if summary not in ambiguous_entries:
                    ambiguous_entries.append(summary)
                continue
            if entry["kind"] == "emergency":
                if entry not in emergencies_in_scope:
                    emergencies_in_scope.append(entry)
                continue
            blocked, _ = _is_weekend_or_holiday(day, by_year, set())
            if blocked:
                continue
            uncertain = entry["remote_work"] is True or entry["remote_work"] == "unknown" or entry["partial_day"]
            if uncertain:
                uncertain_skip_dates.add(day)
                reasons = []
                if entry["remote_work"] is True:
                    reasons.append("remote_work true")
                elif entry["remote_work"] == "unknown":
                    reasons.append("remote_work unknown")
                if entry["partial_day"]:
                    reasons.append("partial_day true")
                note = (
                    f"{day.isoformat()} closure applies but is not auto-skipped "
                    f"({', '.join(reasons)}); both due dates are returned"
                )
                if note not in dual_reasons:
                    dual_reasons.append(note)
            elif entry["remote_work"] is False and entry["partial_day"] is False:
                auto_skip_dates.add(day)
        day += _dt.timedelta(days=1)

    deadline, holidays_skipped, missing_years, closures_skipped = _count_business_days(
        start, business_days, by_year, auto_skip_dates
    )
    skipped_deadline = None
    counted_deadline = deadline
    dual = False
    if uncertain_skip_dates:
        alt, _, _, _ = _count_business_days(
            start, business_days, by_year, auto_skip_dates | uncertain_skip_dates
        )
        if alt != deadline:
            dual = True
            skipped_deadline = alt
            counted_deadline = deadline

    suspended_reasons: list[str] = []
    windows = [deadline]
    if skipped_deadline is not None:
        windows.append(skipped_deadline)
    for entry in emergencies_in_scope:
        if any(_window_overlaps(start, window_end, entry) for window_end in windows):
            suspended_reasons.append(entry["reason"])

    result: dict[str, Any] = {
        "submitted_on": start.isoformat(),
        "deadline_on": counted_deadline.isoformat(),
        "business_days": business_days,
        "holidays_skipped": holidays_skipped,
        "fallback_weekends_only_years": missing_years,
        "closures_skipped": closures_skipped,
        "deadline_on_without_closure_skip": counted_deadline.isoformat(),
        "deadline_on_with_closure_skip": (
            skipped_deadline.isoformat() if skipped_deadline is not None else counted_deadline.isoformat()
        ),
        "dual_due_dates": dual,
        "dual_due_dates_reason": "; ".join(dual_reasons) if dual else None,
        "deadline_suspended": bool(suspended_reasons),
        "deadline_suspended_citation": EMERGENCY_CITATION if suspended_reasons else None,
        "deadline_suspended_reasons": suspended_reasons,
        "closure_scope_ambiguous": bool(ambiguous_entries),
        "closure_scope_ambiguous_reason": (
            "Request has no agency level; sourced closure/emergency days were not auto-applied"
            if ambiguous_entries
            else None
        ),
        "closure_scope_ambiguous_entries": ambiguous_entries,
        "unsourced_closure_days_ignored": unsourced_ignored,
    }
    return result
