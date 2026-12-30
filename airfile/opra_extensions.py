"""Append-only OPRA extension log. Effective deadline is derived at read time.

Row 0 is the original statutory deadline and is never edited. Agency extensions
and emergency-suspension events are appended. Corrections are new rows.
Business-day math and the 45-day challenge period are pending Thomas's review.
This module is not legal advice.
"""

from __future__ import annotations

import copy
import datetime as _dt
import json
from pathlib import Path
from typing import Any

try:
    from airfile.opra_calendar import add_opra_business_days
except ImportError:  # pragma: no cover - airfile cwd import
    from opra_calendar import add_opra_business_days

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "config" / "opra_extension_log.schema.json"
DATE_RE_OK = "%Y-%m-%d"
EXTENSION_TYPES = frozenset({"storage_archive", "circumstances", "emergency_suspension"})
AGENCY_EXTENSION_TYPES = frozenset({"storage_archive", "circumstances"})
REASON_CATEGORIES = frozenset(
    {"storage", "volume", "redaction", "retrieval", "staffing", "routine_only", "other"}
)
REQUESTER_RESPONSES = frozenset({"none", "consented", "objected"})
NOTICE_METHODS = frozenset({"letter", "email", "portal", "in_person", "other"})
CHALLENGE_CALENDAR_DAYS = 45
STORAGE_BUSINESS_DAY_CAP = 21


class OpraExtensionLogError(ValueError):
    """Raised when an extension log or append request is invalid."""


def _parse_date(value: Any, field: str) -> _dt.date:
    if isinstance(value, _dt.date) and not isinstance(value, _dt.datetime):
        return value
    if not isinstance(value, str):
        raise OpraExtensionLogError(f"{field} must be YYYY-MM-DD")
    try:
        return _dt.date.fromisoformat(value)
    except ValueError as exc:
        raise OpraExtensionLogError(f"{field} must be YYYY-MM-DD, got {value!r}") from exc


def _iso(value: _dt.date | None) -> str | None:
    return None if value is None else value.isoformat()


def notice_file_ref_is_usable(notice_file_ref: Any) -> bool:
    """Return True only for a relative path filed under R_OPRA/records/<ORQ>/."""
    if not isinstance(notice_file_ref, str):
        return False
    text = notice_file_ref.strip()
    if not text:
        return False
    lowered = text.lower()
    if "to attach" in lowered or "tbd" in lowered:
        return False
    path = Path(text)
    if path.is_absolute() or text.startswith("/") or text.startswith("\\"):
        return False
    if ".." in path.parts:
        return False
    return True


def statutory_window_days(commercial_purpose: bool) -> int:
    return 14 if commercial_purpose else 7


def add_calendar_days(start: _dt.date, days: int) -> _dt.date:
    return start + _dt.timedelta(days=days)


def count_opra_business_days(
    start: _dt.date,
    end: _dt.date,
    *,
    request: Any = None,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
) -> int:
    """Count OPRA business days after ``start`` through ``end`` inclusive."""
    if end <= start:
        return 0
    counted = 0
    cursor = start
    while cursor < end:
        cursor += _dt.timedelta(days=1)
        probe = add_opra_business_days(
            cursor - _dt.timedelta(days=1),
            1,
            holidays_path=holidays_path,
            closures_path=closures_path,
            request=request,
        )
        if probe["deadline_on"] == cursor.isoformat():
            counted += 1
    return counted


def add_opra_business_days_from(
    start: _dt.date,
    business_days: int,
    *,
    request: Any = None,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
) -> _dt.date:
    result = add_opra_business_days(
        start,
        business_days,
        holidays_path=holidays_path,
        closures_path=closures_path,
        request=request,
    )
    return _dt.date.fromisoformat(result["deadline_on"])


def new_extension_log(
    request_id: str,
    request_received_date: _dt.date | str,
    *,
    commercial_purpose: bool = False,
    request: Any = None,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
    added_by: str = "system",
    added_on: _dt.date | str | None = None,
) -> dict[str, Any]:
    if not isinstance(request_id, str) or not request_id.strip():
        raise OpraExtensionLogError("request_id is required")
    if not isinstance(commercial_purpose, bool):
        raise OpraExtensionLogError("commercial_purpose must be a boolean")
    received = _parse_date(request_received_date, "request_received_date")
    recorded_on = _parse_date(added_on, "added_on") if added_on is not None else received
    window = statutory_window_days(commercial_purpose)
    computed = add_opra_business_days(
        received,
        window,
        holidays_path=holidays_path,
        closures_path=closures_path,
        request=request,
    )
    original = computed["deadline_on"]
    row0 = {
        "request_id": request_id,
        "extension_seq": 0,
        "row_kind": "original",
        "request_received_date": received.isoformat(),
        "commercial_purpose": commercial_purpose,
        "original_deadline": original,
        "statutory_business_days": window,
        "deadline_calc": computed,
        "added_by": added_by,
        "added_on": recorded_on.isoformat(),
    }
    return {
        "schema": "air-opra-extension-log/v2",
        "request_id": request_id,
        "request": request,
        "rows": [row0],
    }


def _require_log(log: Any) -> dict[str, Any]:
    if not isinstance(log, dict) or not isinstance(log.get("rows"), list) or not log["rows"]:
        raise OpraExtensionLogError("extension log must contain row 0")
    row0 = log["rows"][0]
    if row0.get("extension_seq") != 0 or row0.get("row_kind") != "original":
        raise OpraExtensionLogError("row 0 must be the original statutory deadline")
    return log


def _superseded_seqs(rows: list[dict[str, Any]]) -> set[int]:
    superseded: set[int] = set()
    for row in rows[1:]:
        target = row.get("corrects_seq")
        if isinstance(target, int) and target > 0:
            superseded.add(target)
    return superseded


def _agency_extension_count(rows: list[dict[str, Any]], superseded: set[int]) -> int:
    count = 0
    for row in rows[1:]:
        if row.get("extension_seq") in superseded:
            continue
        if row.get("row_kind") == "outcome":
            continue
        if row.get("extension_type") in AGENCY_EXTENSION_TYPES and row.get("moves_deadline"):
            count += 1
    return count


def derive_extension_view(
    log: dict[str, Any],
    *,
    as_of: _dt.date | str | None = None,
) -> dict[str, Any]:
    """Derive original_deadline, current_deadline, status, and flags from the rows."""
    log = _require_log(log)
    rows = log["rows"]
    row0 = rows[0]
    original = row0["original_deadline"]
    superseded = _superseded_seqs(rows)
    current = original
    status = "open"
    deemed_denial_date = None
    challenge_deadline = None
    flags: list[str] = []
    deadline_suspended = False
    agency_count = 0

    for row in rows[1:]:
        seq = row["extension_seq"]
        if seq in superseded or row.get("row_kind") == "outcome":
            if row.get("row_kind") == "outcome" and row.get("agency_met_new_deadline") is False:
                if status != "deemed_denied":
                    status = "deemed_denied"
                    deemed_denial_date = row.get("deemed_denial_date") or current
                    challenge_deadline = add_calendar_days(
                        _parse_date(deemed_denial_date, "deemed_denial_date"),
                        CHALLENGE_CALENDAR_DAYS,
                    ).isoformat()
                    flags.append("deemed_denial")
            continue
        for flag in row.get("review_flags") or []:
            if flag not in flags:
                flags.append(flag)
        if row.get("extension_type") == "emergency_suspension":
            if row.get("notice_file_ref_usable"):
                deadline_suspended = True
            continue
        if status == "deemed_denied":
            continue
        if row.get("deemed_denial"):
            status = "deemed_denied"
            deemed_denial_date = row.get("deemed_denial_date")
            challenge_deadline = row.get("challenge_deadline")
            if "deemed_denial" not in flags:
                flags.append("deemed_denial")
            continue
        if row.get("moves_deadline") and row.get("new_deadline_stated"):
            current = row["new_deadline_stated"]
            agency_count += 1

    as_of_date = _parse_date(as_of, "as_of") if as_of is not None else None
    missed = bool(as_of_date and status != "deemed_denied" and as_of_date > _parse_date(current, "current_deadline"))
    if status == "deemed_denied":
        missed = True
    return {
        "request_id": log["request_id"],
        "original_deadline": original,
        "current_deadline": current,
        "status": status,
        "history": copy.deepcopy(rows),
        "superseded_seqs": sorted(superseded),
        "agency_extension_count": _agency_extension_count(rows, superseded),
        "deadline_suspended": deadline_suspended,
        "deemed_denial_date": deemed_denial_date,
        "challenge_deadline": challenge_deadline,
        "review_flags": flags,
        "deadline_missed": missed,
        "challenge_deadline_pending_review": True,
        "business_day_math_pending_review": True,
    }


def _next_seq(rows: list[dict[str, Any]]) -> int:
    return max(row["extension_seq"] for row in rows) + 1


def append_extension(
    log: dict[str, Any],
    entry: dict[str, Any],
    *,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
) -> dict[str, Any]:
    """Append an extension or emergency-suspension row. Never mutates prior rows."""
    log = _require_log(copy.deepcopy(log))
    view = derive_extension_view(log)
    row0 = log["rows"][0]
    request = log.get("request")
    extension_type = entry.get("extension_type")
    if extension_type not in EXTENSION_TYPES:
        raise OpraExtensionLogError(
            "extension_type must be storage_archive, circumstances, or emergency_suspension"
        )
    reason_category = entry.get("reason_category")
    if reason_category not in REASON_CATEGORIES:
        raise OpraExtensionLogError("reason_category is invalid")
    requester_response = entry.get("requester_response", "none")
    if requester_response not in REQUESTER_RESPONSES:
        raise OpraExtensionLogError("requester_response must be none, consented, or objected")
    notice_method = entry.get("notice_method")
    if notice_method not in NOTICE_METHODS:
        raise OpraExtensionLogError("notice_method is invalid")
    notice_received = _parse_date(entry.get("notice_received_date"), "notice_received_date")
    added_on = _parse_date(entry.get("added_on"), "added_on")
    added_by = entry.get("added_by")
    if not isinstance(added_by, str) or not added_by.strip():
        raise OpraExtensionLogError("added_by is required")
    notice_in_writing = entry.get("notice_in_writing")
    if not isinstance(notice_in_writing, bool):
        raise OpraExtensionLogError("notice_in_writing must be a boolean")
    date_certain_given = entry.get("date_certain_given")
    if not isinstance(date_certain_given, bool):
        raise OpraExtensionLogError("date_certain_given must be a boolean")
    stated_reason = entry.get("stated_reason")
    if not isinstance(stated_reason, str) or not stated_reason.strip():
        raise OpraExtensionLogError("stated_reason is required")
    new_deadline_stated = entry.get("new_deadline_stated")
    if new_deadline_stated in ("", None):
        new_deadline = None
    else:
        new_deadline = _parse_date(new_deadline_stated, "new_deadline_stated")
    if date_certain_given and new_deadline is None:
        raise OpraExtensionLogError("date_certain_given requires new_deadline_stated")
    if not date_certain_given:
        new_deadline = None
    corrects_seq = entry.get("corrects_seq")
    if corrects_seq is not None:
        if not isinstance(corrects_seq, int) or corrects_seq < 1:
            raise OpraExtensionLogError("corrects_seq must be a prior extension seq")
        if not any(row.get("extension_seq") == corrects_seq for row in log["rows"][1:]):
            raise OpraExtensionLogError(f"corrects_seq {corrects_seq} is not in the log")
        if corrects_seq == 0:
            raise OpraExtensionLogError("row 0 cannot be corrected by overwrite")

    notice_file_ref = entry.get("notice_file_ref")
    usable_source = notice_file_ref_is_usable(notice_file_ref)
    deadline_before = view["current_deadline"]
    notice_timely = notice_received <= _parse_date(deadline_before, "deadline_before_this_extension")
    business_days_added = None
    within_21bd_cap = None
    if new_deadline is not None:
        business_days_added = count_opra_business_days(
            _parse_date(deadline_before, "deadline_before_this_extension"),
            new_deadline,
            request=request,
            holidays_path=holidays_path,
            closures_path=closures_path,
        )
    if extension_type == "storage_archive" and new_deadline is not None:
        cap_date = add_opra_business_days_from(
            notice_received,
            STORAGE_BUSINESS_DAY_CAP,
            request=request,
            holidays_path=holidays_path,
            closures_path=closures_path,
        )
        within_21bd_cap = new_deadline <= cap_date

    review_flags: list[str] = []
    if not usable_source:
        review_flags.append("pending_source")
    if not notice_in_writing:
        review_flags.append("not_in_writing")
    if not notice_timely:
        review_flags.append("notice_after_deadline")
    if new_deadline is None:
        review_flags.append("no_specific_date")
    if extension_type == "storage_archive" and within_21bd_cap is False:
        review_flags.append("storage_over_21bd")
    if reason_category == "routine_only":
        review_flags.append("routine_only")

    moves_deadline = (
        extension_type in AGENCY_EXTENSION_TYPES
        and usable_source
        and notice_timely
        and new_deadline is not None
        and view["status"] != "deemed_denied"
    )
    deemed_denial = False
    deemed_denial_date = None
    challenge_deadline = None
    if extension_type in AGENCY_EXTENSION_TYPES and usable_source:
        if (not notice_timely) or new_deadline is None:
            deemed_denial = True
            deemed_denial_date = deadline_before if not notice_timely else notice_received.isoformat()
            if not notice_timely:
                deemed_denial_date = deadline_before
            challenge_deadline = add_calendar_days(
                _parse_date(deemed_denial_date, "deemed_denial_date"),
                CHALLENGE_CALENDAR_DAYS,
            ).isoformat()
            review_flags.append("deemed_denial")
            moves_deadline = False

    seq = _next_seq(log["rows"])
    agency_count_after = view["agency_extension_count"] + (1 if moves_deadline else 0)
    if extension_type in AGENCY_EXTENSION_TYPES and agency_count_after >= 3:
        review_flags.append("extension_seq_ge_3")

    row = {
        "request_id": log["request_id"],
        "extension_seq": seq,
        "row_kind": "extension",
        "extension_type": extension_type,
        "request_received_date": row0["request_received_date"],
        "commercial_purpose": row0["commercial_purpose"],
        "original_deadline": row0["original_deadline"],
        "deadline_before_this_extension": deadline_before,
        "notice_received_date": notice_received.isoformat(),
        "notice_method": notice_method,
        "notice_file_ref": notice_file_ref if isinstance(notice_file_ref, str) else None,
        "notice_file_ref_usable": usable_source,
        "notice_timely": notice_timely,
        "notice_in_writing": notice_in_writing,
        "new_deadline_stated": _iso(new_deadline),
        "date_certain_given": date_certain_given,
        "business_days_added": business_days_added,
        "within_21bd_cap": within_21bd_cap,
        "stated_reason": stated_reason,
        "reason_category": reason_category,
        "items_requested_count": entry.get("items_requested_count"),
        "requester_response": requester_response,
        "requester_response_date": entry.get("requester_response_date"),
        "agency_met_new_deadline": None,
        "deemed_denial": deemed_denial,
        "deemed_denial_date": deemed_denial_date,
        "challenge_deadline": challenge_deadline,
        "notes": entry.get("notes"),
        "added_by": added_by,
        "added_on": added_on.isoformat(),
        "corrects_seq": corrects_seq,
        "moves_deadline": moves_deadline,
        "review_flags": review_flags,
        "pending_source": not usable_source,
        "counts_as_agency_extension": extension_type in AGENCY_EXTENSION_TYPES,
    }
    log["rows"].append(row)
    return log


def record_agency_outcome(
    log: dict[str, Any],
    extension_seq: int,
    agency_met_new_deadline: bool,
    *,
    added_by: str,
    added_on: _dt.date | str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Append an outcome event. Prior rows stay unchanged."""
    log = _require_log(copy.deepcopy(log))
    if not isinstance(agency_met_new_deadline, bool):
        raise OpraExtensionLogError("agency_met_new_deadline must be a boolean")
    target = next((row for row in log["rows"] if row.get("extension_seq") == extension_seq), None)
    if target is None or target.get("row_kind") != "extension":
        raise OpraExtensionLogError(f"extension_seq {extension_seq} is not an extension row")
    view = derive_extension_view(log)
    added = _parse_date(added_on, "added_on")
    deemed_denial_date = None
    challenge_deadline = None
    if agency_met_new_deadline is False:
        deemed_denial_date = target.get("new_deadline_stated") or view["current_deadline"]
        challenge_deadline = add_calendar_days(
            _parse_date(deemed_denial_date, "deemed_denial_date"),
            CHALLENGE_CALENDAR_DAYS,
        ).isoformat()
    log["rows"].append(
        {
            "request_id": log["request_id"],
            "extension_seq": _next_seq(log["rows"]),
            "row_kind": "outcome",
            "outcome_for_seq": extension_seq,
            "agency_met_new_deadline": agency_met_new_deadline,
            "deemed_denial_date": deemed_denial_date,
            "challenge_deadline": challenge_deadline,
            "original_deadline": log["rows"][0]["original_deadline"],
            "notes": notes,
            "added_by": added_by,
            "added_on": added.isoformat(),
        }
    )
    return log


def missed_deadline_check(log: dict[str, Any], as_of: _dt.date | str) -> bool:
    """Missed-deadline checks use current_deadline derived from the log."""
    return bool(derive_extension_view(log, as_of=as_of)["deadline_missed"])


def load_extension_log_schema(path: Path | None = None) -> dict[str, Any]:
    src = path or SCHEMA_PATH
    return json.loads(src.read_text(encoding="utf-8"))
