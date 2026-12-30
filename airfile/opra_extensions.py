"""Append-only OPRA extension log. Effective deadline is derived at read time.

Row 0 is the original statutory deadline and is never edited. Agency extensions,
emergency-suspension events, outcomes, and express denials are appended.
Corrections are new rows. Stored rows are never mutated; derived values are
recomputed on read. Thomas signed off on the core math on Dec 30, 2026.
Alert callers must pass as_of. This module is not legal advice.
"""

from __future__ import annotations

import copy
import datetime as _dt
import json
from pathlib import Path
from typing import Any

try:
    from airfile.opra_calendar import add_opra_business_days, load_nj_holidays
except ImportError:  # pragma: no cover - airfile cwd import
    from opra_calendar import add_opra_business_days, load_nj_holidays

SCHEMA_PATH = Path(__file__).resolve().parents[1] / "config" / "opra_extension_log.schema.json"
EXTENSION_TYPES = frozenset({"storage_archive", "circumstances", "emergency_suspension"})
AGENCY_EXTENSION_TYPES = frozenset({"storage_archive", "circumstances"})
REASON_CATEGORIES = frozenset(
    {"storage", "volume", "redaction", "retrieval", "staffing", "routine_only", "other"}
)
REQUESTER_RESPONSES = frozenset({"none", "consented", "objected"})
NOTICE_METHODS = frozenset({"letter", "email", "portal", "in_person", "other"})
CHALLENGE_CALENDAR_DAYS = 45
STORAGE_BUSINESS_DAY_CAP = 21
COMMERCIAL_NOTICE_BUSINESS_DAYS = 7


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


def statutory_window_days(commercial_purpose: bool, daniels_law_review: bool = False) -> int:
    return 14 if commercial_purpose or daniels_law_review else 7


def add_calendar_days(start: _dt.date, days: int) -> _dt.date:
    return start + _dt.timedelta(days=days)


def court_challenge_deadline(
    challenge: _dt.date,
    *,
    holidays_path: Path | None = None,
) -> _dt.date:
    """Informational court date: roll challenge_deadline past weekends and NJ holidays."""
    holidays = load_nj_holidays(holidays_path)
    day = challenge
    while True:
        year_set = holidays.get(str(day.year), set())
        if day.weekday() < 5 and day not in year_set:
            return day
        day += _dt.timedelta(days=1)


def _calendar_clock(
    start: _dt.date,
    business_days: int,
    *,
    request: Any = None,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
) -> dict[str, Any]:
    calc = add_opra_business_days(
        start,
        business_days,
        holidays_path=holidays_path,
        closures_path=closures_path,
        request=request,
    )
    earlier = calc["deadline_on"]
    later = calc.get("deadline_on_with_closure_skip") or earlier
    if calc.get("dual_due_dates"):
        clock = min(earlier, later)
    else:
        clock = earlier
    return {
        "calc": calc,
        "clock": clock,
        "dual_due_dates": bool(calc.get("dual_due_dates")),
        "deadline_suspended": bool(calc.get("deadline_suspended")),
        "fallback_weekends_only_years": list(calc.get("fallback_weekends_only_years") or []),
        "deadline_on_without_closure_skip": calc.get("deadline_on_without_closure_skip"),
        "deadline_on_with_closure_skip": calc.get("deadline_on_with_closure_skip"),
    }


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
        nxt = cursor + _dt.timedelta(days=1)
        probe = _calendar_clock(
            cursor,
            1,
            request=request,
            holidays_path=holidays_path,
            closures_path=closures_path,
        )
        if probe["clock"] == nxt.isoformat():
            counted += 1
        cursor = nxt
    return counted


def add_opra_business_days_from(
    start: _dt.date,
    business_days: int,
    *,
    request: Any = None,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
) -> _dt.date:
    return _parse_date(
        _calendar_clock(
            start,
            business_days,
            request=request,
            holidays_path=holidays_path,
            closures_path=closures_path,
        )["clock"],
        "clock",
    )


def new_extension_log(
    request_id: str,
    request_received_date: _dt.date | str,
    *,
    commercial_purpose: bool = False,
    daniels_law_review: bool = False,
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
    if not isinstance(daniels_law_review, bool):
        raise OpraExtensionLogError("daniels_law_review must be a boolean")
    received = _parse_date(request_received_date, "request_received_date")
    recorded_on = _parse_date(added_on, "added_on") if added_on is not None else received
    window = statutory_window_days(commercial_purpose, daniels_law_review)
    clock = _calendar_clock(
        received,
        window,
        request=request,
        holidays_path=holidays_path,
        closures_path=closures_path,
    )
    row0 = {
        "request_id": request_id,
        "extension_seq": 0,
        "row_kind": "original",
        "request_received_date": received.isoformat(),
        "commercial_purpose": commercial_purpose,
        "daniels_law_review": daniels_law_review,
        "fourteen_day_request": window == 14,
        "original_deadline": clock["clock"],
        "statutory_business_days": window,
        "deadline_calc": clock["calc"],
        "dual_due_dates": clock["dual_due_dates"],
        "deadline_suspended": clock["deadline_suspended"],
        "fallback_weekends_only_years": clock["fallback_weekends_only_years"],
        "added_by": added_by,
        "added_on": recorded_on.isoformat(),
    }
    return {
        "schema": "air-opra-extension-log/v2",
        "request_id": request_id,
        "request": request,
        "holidays_path": str(holidays_path) if holidays_path else None,
        "closures_path": str(closures_path) if closures_path else None,
        "rows": [row0],
    }


def _require_log(log: Any) -> dict[str, Any]:
    if not isinstance(log, dict) or not isinstance(log.get("rows"), list) or not log["rows"]:
        raise OpraExtensionLogError("extension log must contain row 0")
    row0 = log["rows"][0]
    if row0.get("extension_seq") != 0 or row0.get("row_kind") != "original":
        raise OpraExtensionLogError("row 0 must be the original statutory deadline")
    return log


def _paths(log: dict[str, Any]) -> tuple[Path | None, Path | None]:
    holidays = Path(log["holidays_path"]) if log.get("holidays_path") else None
    closures = Path(log["closures_path"]) if log.get("closures_path") else None
    return holidays, closures


def _next_seq(rows: list[dict[str, Any]]) -> int:
    return max(row["extension_seq"] for row in rows) + 1


def _add_flag(flags: list[str], flag: str) -> None:
    if flag not in flags:
        flags.append(flag)


def _correction_target_map(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """Map an original seq to the latest correction row that replaces its position."""
    by_seq = {row["extension_seq"]: row for row in rows}
    latest: dict[int, dict[str, Any]] = {}
    for row in rows[1:]:
        target = row.get("corrects_seq")
        if not isinstance(target, int):
            continue
        root = target
        seen = set()
        while True:
            prior = by_seq.get(root)
            if prior is None or not isinstance(prior.get("corrects_seq"), int):
                break
            if root in seen:
                break
            seen.add(root)
            root = prior["corrects_seq"]
        latest[root] = row
    return latest


def _superseded_seqs(rows: list[dict[str, Any]]) -> set[int]:
    superseded: set[int] = set()
    for row in rows[1:]:
        target = row.get("corrects_seq")
        if isinstance(target, int) and target > 0:
            superseded.add(target)
    return superseded


def _challenge_pair(denial: _dt.date, holidays_path: Path | None) -> tuple[str, str]:
    challenge = add_calendar_days(denial, CHALLENGE_CALENDAR_DAYS)
    court = court_challenge_deadline(challenge, holidays_path=holidays_path)
    return challenge.isoformat(), court.isoformat()


def _replay(
    log: dict[str, Any],
    *,
    as_of: _dt.date | None = None,
) -> dict[str, Any]:
    log = _require_log(log)
    rows = log["rows"]
    row0 = rows[0]
    request = log.get("request")
    holidays_path, closures_path = _paths(log)
    original = row0["original_deadline"]
    current = original
    status = "open"
    flags: list[str] = []
    calendar_suspended = bool(row0.get("deadline_suspended") or (row0.get("deadline_calc") or {}).get("deadline_suspended"))
    event_suspended = False
    dual_due_dates = bool(row0.get("dual_due_dates") or (row0.get("deadline_calc") or {}).get("dual_due_dates"))
    fallback_years = list(
        row0.get("fallback_weekends_only_years")
        or (row0.get("deadline_calc") or {}).get("fallback_weekends_only_years")
        or []
    )
    if dual_due_dates:
        _add_flag(flags, "dual_due_dates")
    if fallback_years:
        _add_flag(flags, "fallback_weekends_only_years")
    if as_of is None:
        _add_flag(flags, "as_of_missing")
    answered_on_time = False
    deemed_dates: list[str] = []
    express_dates: list[str] = []
    blocked_deemed_dates: list[str] = []
    first_storage_notice: _dt.date | None = None
    first_storage_cap: str | None = None
    agency_count = 0
    first_circumstances_seen = False
    commercial_candidates: list[str] = []
    suspension_deadline_in_effect: str | None = original if calendar_suspended else None
    agency_notice_by_day7 = False
    derived_rows: list[dict[str, Any]] = [copy.deepcopy(row0)]
    replacements = _correction_target_map(rows)
    superseded = _superseded_seqs(rows)

    def suspended() -> bool:
        return calendar_suspended or event_suspended

    def apply_denial(kind: str, denial_date: str) -> None:
        nonlocal status
        if kind == "deemed" and suspended():
            blocked_deemed_dates.append(denial_date)
            _add_flag(flags, "deemed_denial_blocked_by_suspension")
            _add_flag(flags, "deadline_suspended")
            return
        if kind == "deemed":
            deemed_dates.append(denial_date)
        else:
            express_dates.append(denial_date)
        status = "denied" if express_dates and not deemed_dates else (
            "deemed_denied" if deemed_dates and not express_dates else "denied"
        )
        if deemed_dates:
            _add_flag(flags, "deemed_denial")
        if express_dates:
            _add_flag(flags, "express_denial")
        if deemed_dates and express_dates:
            _add_flag(flags, "deemed_and_express_denial")

    def evaluate_extension(row: dict[str, Any], position_seq: int) -> dict[str, Any]:
        nonlocal current, agency_count, first_storage_notice, first_storage_cap
        nonlocal event_suspended, first_circumstances_seen, dual_due_dates
        nonlocal suspension_deadline_in_effect, agency_notice_by_day7
        derived = copy.deepcopy(row)
        notice_received = _parse_date(row["notice_received_date"], "notice_received_date")
        usable = notice_file_ref_is_usable(row.get("notice_file_ref"))
        deadline_before = current
        notice_timely = notice_received <= _parse_date(deadline_before, "deadline_before")
        if usable:
            day7_seen = _calendar_clock(
                _parse_date(row0["request_received_date"], "request_received_date"),
                COMMERCIAL_NOTICE_BUSINESS_DAYS,
                request=request,
                holidays_path=holidays_path,
                closures_path=closures_path,
            )["clock"]
            if notice_received <= _parse_date(day7_seen, "day7"):
                agency_notice_by_day7 = True
        new_deadline = None
        if row.get("date_certain_given") and row.get("new_deadline_stated"):
            new_deadline = _parse_date(row["new_deadline_stated"], "new_deadline_stated")
        business_days_added = None
        cap_date = None
        within_21 = None
        cap_clock = None
        if new_deadline is not None:
            business_days_added = count_opra_business_days(
                _parse_date(deadline_before, "deadline_before"),
                new_deadline,
                request=request,
                holidays_path=holidays_path,
                closures_path=closures_path,
            )
        review_flags: list[str] = []
        if not usable:
            review_flags.append("pending_source")
        if not row.get("notice_in_writing"):
            review_flags.append("not_in_writing")
        if not notice_timely:
            review_flags.append("notice_after_deadline")
        if new_deadline is None:
            review_flags.append("no_specific_date")
        if row.get("reason_category") == "routine_only":
            review_flags.append("routine_only")

        extension_type = row.get("extension_type")
        if extension_type == "storage_archive" and usable and notice_timely:
            anchor = first_storage_notice or notice_received
            cap_clock = _calendar_clock(
                anchor,
                STORAGE_BUSINESS_DAY_CAP,
                request=request,
                holidays_path=holidays_path,
                closures_path=closures_path,
            )
            cap_date = cap_clock["clock"]
            if cap_clock["dual_due_dates"]:
                dual_due_dates = True
                review_flags.append("dual_due_dates")
            if cap_clock["deadline_suspended"]:
                review_flags.append("deadline_suspended")
            for year in cap_clock["fallback_weekends_only_years"]:
                if year not in fallback_years:
                    fallback_years.append(year)
            if first_storage_notice is None:
                first_storage_notice = notice_received
                first_storage_cap = cap_date
            elif notice_received != first_storage_notice or position_seq != row.get("extension_seq"):
                review_flags.append("later_storage_notice")
            if new_deadline is not None:
                within_21 = new_deadline <= _parse_date(cap_date, "storage_cap_date")
                if within_21 is False:
                    review_flags.append("storage_over_21bd")

        received = _parse_date(row0["request_received_date"], "request_received_date")
        day7 = _calendar_clock(
            received,
            COMMERCIAL_NOTICE_BUSINESS_DAYS,
            request=request,
            holidays_path=holidays_path,
            closures_path=closures_path,
        )["clock"]
        fourteen_day = bool(row0.get("fourteen_day_request") or row0.get("commercial_purpose") or row0.get("daniels_law_review"))
        day14 = row0["original_deadline"] if fourteen_day else day7
        kept_after_day7 = False
        if extension_type == "storage_archive":
            window_end = day14 if fourteen_day else day7
            notice_timely = notice_received <= _parse_date(window_end, "storage_window") and notice_received <= _parse_date(deadline_before, "deadline_before")
        elif extension_type == "circumstances" and not first_circumstances_seen:
            first_circumstances_seen = True
            if notice_received <= _parse_date(day7, "day7"):
                notice_timely = True
            elif (
                fourteen_day
                and notice_received <= _parse_date(day14, "day14")
                and notice_received <= _parse_date(deadline_before, "deadline_before")
            ):
                notice_timely = True
                kept_after_day7 = True
                review_flags.append("commercial_notice_after_7bd")
                commercial_candidates.append(day14)
            else:
                notice_timely = False
        elif extension_type == "circumstances":
            notice_timely = notice_received <= _parse_date(deadline_before, "deadline_before")

        moves = False
        deemed = False
        deemed_date = None
        if extension_type == "emergency_suspension":
            if usable:
                if (
                    not answered_on_time
                    and notice_received > _parse_date(deadline_before, "deadline_before")
                    and status not in {"deemed_denied", "denied", "answered"}
                ):
                    apply_denial("deemed", deadline_before)
                event_suspended = True
                suspension_deadline_in_effect = deadline_before
                _add_flag(flags, "deadline_suspended")
        elif extension_type in AGENCY_EXTENSION_TYPES and usable:
            if (not notice_timely) or new_deadline is None:
                deemed = True
                deemed_date = deadline_before if not notice_timely else notice_received.isoformat()
                apply_denial("deemed", deemed_date)
            elif status not in {"deemed_denied", "denied"}:
                moves = True
                effective_new = new_deadline
                if extension_type == "storage_archive" and first_storage_cap:
                    cap = _parse_date(first_storage_cap, "storage_cap_date")
                    if effective_new > cap:
                        effective_new = cap
                current = effective_new.isoformat()
                agency_count += 1
                if agency_count >= 3:
                    review_flags.append("extension_seq_ge_3")

        derived.update(
            {
                "deadline_before_this_extension": deadline_before,
                "notice_file_ref_usable": usable,
                "notice_timely": notice_timely,
                "new_deadline_stated": _iso(new_deadline),
                "business_days_added": business_days_added,
                "storage_cap_date": cap_date,
                "within_21bd_cap": within_21,
                "moves_deadline": moves,
                "deemed_denial": deemed and not suspended(),
                "deemed_denial_date": deemed_date if deemed and not suspended() else None,
                "review_flags": review_flags,
                "pending_source": not usable,
                "evaluated_at_seq": position_seq,
                "dual_due_dates": bool(cap_clock["dual_due_dates"]) if cap_clock else False,
                "deadline_suspended": bool(cap_clock["deadline_suspended"]) if cap_clock else False,
                "fallback_weekends_only_years": (
                    cap_clock["fallback_weekends_only_years"] if cap_clock else []
                ),
            }
        )
        if deemed and suspended():
            derived["deemed_denial"] = False
            _add_flag(flags, "deemed_denial_blocked_by_suspension")
        for flag in review_flags:
            _add_flag(flags, flag)
        return derived

    # Replay original positions, substituting the latest correction for that position.
    position_rows = [row for row in rows[1:] if not isinstance(row.get("corrects_seq"), int)]
    for row in position_rows:
        seq = row["extension_seq"]
        effective = replacements.get(seq, row)
        kind = effective.get("row_kind")
        if kind == "extension" or row.get("row_kind") == "extension":
            source = effective if effective.get("row_kind") == "extension" else row
            derived_rows.append(evaluate_extension(source, seq))
            continue
        if row.get("row_kind") == "outcome" or effective.get("row_kind") == "outcome":
            outcome = effective if effective.get("row_kind") == "outcome" else row
            derived_rows.append(copy.deepcopy(outcome))
            target_seq = outcome.get("outcome_for_seq")
            target = next((item for item in rows if item.get("extension_seq") == target_seq), None)
            usable = notice_file_ref_is_usable(outcome.get("notice_file_ref"))
            response_date = outcome.get("response_date")
            if not usable:
                _add_flag(flags, "pending_source")
                continue
            if outcome.get("agency_met_new_deadline") is True:
                already_denied = status in {"deemed_denied", "denied"} or bool(deemed_dates or express_dates)
                if not response_date:
                    _add_flag(flags, "response_date_missing")
                elif _parse_date(response_date, "response_date") <= _parse_date(current, "current"):
                    if already_denied:
                        _add_flag(flags, "outcome_does_not_clear_denial")
                    else:
                        answered_on_time = True
                        status = "answered"
                else:
                    _add_flag(flags, "late_response")
            elif outcome.get("agency_met_new_deadline") is False:
                denial = current
                apply_denial("deemed", denial)
            continue
        if row.get("row_kind") == "express_denial" or effective.get("row_kind") == "express_denial":
            denial_row = effective if effective.get("row_kind") == "express_denial" else row
            derived_rows.append(copy.deepcopy(denial_row))
            if notice_file_ref_is_usable(denial_row.get("notice_file_ref")):
                express_date = denial_row["denial_date"]
                apply_denial("express", express_date)
                if (
                    not answered_on_time
                    and _parse_date(express_date, "denial_date") > _parse_date(current, "current_deadline")
                ):
                    apply_denial("deemed", current)
            else:
                _add_flag(flags, "pending_source")
            continue
        if row.get("row_kind") == "suspension_end" or effective.get("row_kind") == "suspension_end":
            end_row = effective if effective.get("row_kind") == "suspension_end" else row
            derived_rows.append(copy.deepcopy(end_row))
            if not suspended():
                _add_flag(flags, "orphaned_suspension_end")
            elif notice_file_ref_is_usable(end_row.get("notice_file_ref")):
                calendar_suspended = False
                event_suspended = False
                if end_row.get("resumed_deadline"):
                    current = end_row["resumed_deadline"]
            else:
                _add_flag(flags, "pending_source")
            continue
        if row.get("row_kind") == "commercial_period_notice" or effective.get("row_kind") == "commercial_period_notice":
            notice_row = effective if effective.get("row_kind") == "commercial_period_notice" else row
            derived_rows.append(copy.deepcopy(notice_row))
            if notice_file_ref_is_usable(notice_row.get("notice_file_ref")):
                day7_seen = _calendar_clock(
                    _parse_date(row0["request_received_date"], "request_received_date"),
                    COMMERCIAL_NOTICE_BUSINESS_DAYS,
                    request=request,
                    holidays_path=holidays_path,
                    closures_path=closures_path,
                )["clock"]
                if _parse_date(notice_row["notice_date"], "notice_date") <= _parse_date(day7_seen, "day7"):
                    agency_notice_by_day7 = True
            else:
                _add_flag(flags, "pending_source")
            continue
        derived_rows.append(copy.deepcopy(effective))

    # Silence: as_of after the current deadline, unanswered, whether or not extensions exist.
    if (
        as_of is not None
        and as_of > _parse_date(current, "current_deadline")
        and not answered_on_time
        and status != "answered"
    ):
        apply_denial("deemed", current)

    denial_candidates = deemed_dates + express_dates
    denial_date = min(denial_candidates) if denial_candidates else None
    challenge = None
    court = None
    if denial_date and status in {"deemed_denied", "denied"}:
        challenge, court = _challenge_pair(_parse_date(denial_date, "denial_date"), holidays_path)
    fourteen_day = bool(row0.get("fourteen_day_request") or row0.get("commercial_purpose") or row0.get("daniels_law_review"))
    day7 = _calendar_clock(
        _parse_date(row0["request_received_date"], "request_received_date"),
        COMMERCIAL_NOTICE_BUSINESS_DAYS,
        request=request,
        holidays_path=holidays_path,
        closures_path=closures_path,
    )["clock"]
    if fourteen_day and not agency_notice_by_day7:
        _add_flag(flags, "fourteen_day_notice_missing_by_day7")
        commercial_candidates.append(day7)
    candidate_dates: list[str] = []
    if suspension_deadline_in_effect:
        candidate_dates.append(suspension_deadline_in_effect)
    candidate_dates.extend(blocked_deemed_dates)
    candidate_dates.extend(commercial_candidates)
    if denial_date:
        candidate_dates.append(denial_date)
    earliest_possible = None
    if candidate_dates:
        earliest_possible = add_calendar_days(
            _parse_date(min(candidate_dates), "candidate_date"),
            CHALLENGE_CALENDAR_DAYS,
        ).isoformat()

    missed = False
    if as_of is not None:
        if status in {"deemed_denied", "denied"}:
            missed = True
        elif status != "answered" and as_of > _parse_date(current, "current_deadline"):
            missed = True

    if suspended():
        _add_flag(flags, "deadline_suspended")

    return {
        "request_id": log["request_id"],
        "original_deadline": original,
        "current_deadline": current,
        "status": status,
        "history": copy.deepcopy(rows),
        "derived_history": derived_rows,
        "superseded_seqs": sorted(superseded),
        "agency_extension_count": agency_count,
        "deadline_suspended": suspended(),
        "dual_due_dates": dual_due_dates,
        "fallback_weekends_only_years": fallback_years,
        "deemed_denial_date": min(deemed_dates) if deemed_dates else None,
        "express_denial_date": min(express_dates) if express_dates else None,
        "denial_date": denial_date,
        "challenge_deadline": challenge,
        "court_challenge_deadline": court,
        "earliest_possible_challenge_deadline": earliest_possible,
        "review_flags": flags,
        "deadline_missed": missed,
        "answered_on_time": answered_on_time,
        "storage_cap_date": first_storage_cap,
        "challenge_deadline_pending_review": False,
        "business_day_math_pending_review": False,
        "commercial_window_signed_off": True,
    }


def derive_extension_view(
    log: dict[str, Any],
    *,
    as_of: _dt.date | str | None = None,
) -> dict[str, Any]:
    """Derive deadlines and flags. Alert callers must pass as_of."""
    as_of_date = _parse_date(as_of, "as_of") if as_of is not None else None
    return _replay(log, as_of=as_of_date)


def append_extension(
    log: dict[str, Any],
    entry: dict[str, Any],
    *,
    holidays_path: Path | None = None,
    closures_path: Path | None = None,
) -> dict[str, Any]:
    """Append an extension or emergency-suspension row. Never mutates prior rows."""
    log = _require_log(copy.deepcopy(log))
    if holidays_path is not None:
        log["holidays_path"] = str(holidays_path)
    if closures_path is not None:
        log["closures_path"] = str(closures_path)
    view = derive_extension_view(log)
    row0 = log["rows"][0]
    extension_type = entry.get("extension_type")
    if extension_type not in EXTENSION_TYPES:
        raise OpraExtensionLogError(
            "extension_type must be storage_archive, circumstances, or emergency_suspension"
        )
    if entry.get("reason_category") not in REASON_CATEGORIES:
        raise OpraExtensionLogError("reason_category is invalid")
    requester_response = entry.get("requester_response", "none")
    if requester_response not in REQUESTER_RESPONSES:
        raise OpraExtensionLogError("requester_response must be none, consented, or objected")
    if entry.get("notice_method") not in NOTICE_METHODS:
        raise OpraExtensionLogError("notice_method is invalid")
    notice_received = _parse_date(entry.get("notice_received_date"), "notice_received_date")
    added_on = _parse_date(entry.get("added_on"), "added_on")
    added_by = entry.get("added_by")
    if not isinstance(added_by, str) or not added_by.strip():
        raise OpraExtensionLogError("added_by is required")
    if not isinstance(entry.get("notice_in_writing"), bool):
        raise OpraExtensionLogError("notice_in_writing must be a boolean")
    if not isinstance(entry.get("date_certain_given"), bool):
        raise OpraExtensionLogError("date_certain_given must be a boolean")
    stated_reason = entry.get("stated_reason")
    if not isinstance(stated_reason, str) or not stated_reason.strip():
        raise OpraExtensionLogError("stated_reason is required")
    new_deadline_stated = entry.get("new_deadline_stated")
    if new_deadline_stated in ("", None):
        new_deadline = None
    else:
        new_deadline = _parse_date(new_deadline_stated, "new_deadline_stated")
    if entry.get("date_certain_given") and new_deadline is None:
        raise OpraExtensionLogError("date_certain_given requires new_deadline_stated")
    if not entry.get("date_certain_given"):
        new_deadline = None
    corrects_seq = entry.get("corrects_seq")
    if corrects_seq is not None:
        if not isinstance(corrects_seq, int) or corrects_seq < 1:
            raise OpraExtensionLogError("corrects_seq must be a prior extension seq")
        if not any(row.get("extension_seq") == corrects_seq for row in log["rows"][1:]):
            raise OpraExtensionLogError(f"corrects_seq {corrects_seq} is not in the log")

    notice_file_ref = entry.get("notice_file_ref")
    seq = _next_seq(log["rows"])
    row = {
        "request_id": log["request_id"],
        "extension_seq": seq,
        "row_kind": "extension",
        "extension_type": extension_type,
        "request_received_date": row0["request_received_date"],
        "commercial_purpose": row0["commercial_purpose"],
        "original_deadline": row0["original_deadline"],
        "deadline_before_this_extension": view["current_deadline"],
        "notice_received_date": notice_received.isoformat(),
        "notice_method": entry.get("notice_method"),
        "notice_file_ref": notice_file_ref if isinstance(notice_file_ref, str) else None,
        "notice_in_writing": entry.get("notice_in_writing"),
        "new_deadline_stated": _iso(new_deadline),
        "date_certain_given": entry.get("date_certain_given"),
        "stated_reason": stated_reason,
        "reason_category": entry.get("reason_category"),
        "items_requested_count": entry.get("items_requested_count"),
        "requester_response": requester_response,
        "requester_response_date": entry.get("requester_response_date"),
        "agency_met_new_deadline": None,
        "notes": entry.get("notes"),
        "added_by": added_by,
        "added_on": added_on.isoformat(),
        "corrects_seq": corrects_seq,
    }
    log["rows"].append(row)
    return log


def _current_target_seq(log: dict[str, Any]) -> int:
    view = derive_extension_view(log)
    superseded = set(view["superseded_seqs"])
    current_seq = 0
    replacements = _correction_target_map(log["rows"])
    for row in log["rows"][1:]:
        if isinstance(row.get("corrects_seq"), int):
            continue
        effective = replacements.get(row["extension_seq"], row)
        if effective.get("row_kind") != "extension":
            continue
        if effective.get("extension_type") not in AGENCY_EXTENSION_TYPES:
            continue
        if not notice_file_ref_is_usable(effective.get("notice_file_ref")):
            continue
        derived = next(
            (item for item in view["derived_history"] if item.get("evaluated_at_seq") == row["extension_seq"]),
            None,
        )
        if derived and derived.get("moves_deadline"):
            current_seq = effective["extension_seq"]
    if view["agency_extension_count"] == 0:
        return 0
    return current_seq


def record_agency_outcome(
    log: dict[str, Any],
    extension_seq: int,
    agency_met_new_deadline: bool,
    *,
    added_by: str,
    added_on: _dt.date | str,
    notes: str | None = None,
    notice_file_ref: str | None = None,
    response_date: _dt.date | str | None = None,
) -> dict[str, Any]:
    """Append an outcome event. Prior rows stay unchanged."""
    log = _require_log(copy.deepcopy(log))
    if not isinstance(agency_met_new_deadline, bool):
        raise OpraExtensionLogError("agency_met_new_deadline must be a boolean")
    view = derive_extension_view(log)
    superseded = set(view["superseded_seqs"])
    if extension_seq in superseded:
        raise OpraExtensionLogError(f"extension_seq {extension_seq} is superseded")
    target = next((row for row in log["rows"] if row.get("extension_seq") == extension_seq), None)
    if target is None:
        raise OpraExtensionLogError(f"extension_seq {extension_seq} is not in the log")
    if extension_seq == 0:
        if target.get("row_kind") != "original":
            raise OpraExtensionLogError("row 0 must be the original statutory deadline")
    elif target.get("row_kind") != "extension":
        raise OpraExtensionLogError(f"extension_seq {extension_seq} is not an extension row")
    elif not notice_file_ref_is_usable(target.get("notice_file_ref")):
        raise OpraExtensionLogError(f"extension_seq {extension_seq} is unsourced")
    current_seq = _current_target_seq(log)
    # A correction row is current when it is the effective replacement.
    replacements = _correction_target_map(log["rows"])
    effective_current = current_seq
    for root, corr in replacements.items():
        if corr.get("extension_seq") == current_seq or root == current_seq:
            effective_current = corr["extension_seq"] if corr.get("moves_deadline") or True else current_seq
    if extension_seq not in {current_seq, effective_current, 0 if view["agency_extension_count"] == 0 else -1}:
        # Allow the correction seq that currently controls the deadline.
        controlling = None
        for item in view["derived_history"]:
            if item.get("moves_deadline"):
                controlling = item.get("extension_seq")
        if extension_seq != controlling and not (extension_seq == 0 and view["agency_extension_count"] == 0):
            raise OpraExtensionLogError(
                f"extension_seq {extension_seq} is not the current deadline row"
            )
    added = _parse_date(added_on, "added_on")
    if agency_met_new_deadline and response_date is None:
        raise OpraExtensionLogError("response_date is required when agency_met_new_deadline is true")
    responded = _parse_date(response_date, "response_date") if response_date is not None else None
    log["rows"].append(
        {
            "request_id": log["request_id"],
            "extension_seq": _next_seq(log["rows"]),
            "row_kind": "outcome",
            "outcome_for_seq": extension_seq,
            "agency_met_new_deadline": agency_met_new_deadline,
            "current_deadline_at_outcome": view["current_deadline"],
            "response_date": responded.isoformat() if responded else None,
            "notice_file_ref": notice_file_ref,
            "original_deadline": log["rows"][0]["original_deadline"],
            "notes": notes,
            "added_by": added_by,
            "added_on": added.isoformat(),
        }
    )
    return log


def record_express_denial(
    log: dict[str, Any],
    denial_date: _dt.date | str,
    *,
    notice_file_ref: str | None,
    added_by: str,
    added_on: _dt.date | str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Append an express denial. Unsourced rows are stored and flagged only."""
    log = _require_log(copy.deepcopy(log))
    denied = _parse_date(denial_date, "denial_date")
    added = _parse_date(added_on, "added_on")
    if not isinstance(added_by, str) or not added_by.strip():
        raise OpraExtensionLogError("added_by is required")
    log["rows"].append(
        {
            "request_id": log["request_id"],
            "extension_seq": _next_seq(log["rows"]),
            "row_kind": "express_denial",
            "denial_date": denied.isoformat(),
            "notice_file_ref": notice_file_ref,
            "original_deadline": log["rows"][0]["original_deadline"],
            "notes": notes,
            "added_by": added_by,
            "added_on": added.isoformat(),
        }
    )
    return log


def record_suspension_end(
    log: dict[str, Any],
    resumed_deadline: _dt.date | str,
    *,
    notice_file_ref: str | None,
    added_by: str,
    added_on: _dt.date | str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Append a sourced event that ends a suspension and sets the resumed deadline."""
    log = _require_log(copy.deepcopy(log))
    if not derive_extension_view(log).get("deadline_suspended"):
        raise OpraExtensionLogError("suspension_end requires an active suspension")
    resumed = _parse_date(resumed_deadline, "resumed_deadline")
    added = _parse_date(added_on, "added_on")
    if not isinstance(added_by, str) or not added_by.strip():
        raise OpraExtensionLogError("added_by is required")
    log["rows"].append(
        {
            "request_id": log["request_id"],
            "extension_seq": _next_seq(log["rows"]),
            "row_kind": "suspension_end",
            "resumed_deadline": resumed.isoformat(),
            "notice_file_ref": notice_file_ref,
            "original_deadline": log["rows"][0]["original_deadline"],
            "notes": notes,
            "added_by": added_by,
            "added_on": added.isoformat(),
        }
    )
    return log


def record_commercial_period_notice(
    log: dict[str, Any],
    notice_date: _dt.date | str,
    *,
    notice_file_ref: str | None,
    added_by: str,
    added_on: _dt.date | str,
    notes: str | None = None,
) -> dict[str, Any]:
    """Append a sourced notice that the agency invoked the 14-day period."""
    log = _require_log(copy.deepcopy(log))
    noticed = _parse_date(notice_date, "notice_date")
    added = _parse_date(added_on, "added_on")
    if not isinstance(added_by, str) or not added_by.strip():
        raise OpraExtensionLogError("added_by is required")
    log["rows"].append(
        {
            "request_id": log["request_id"],
            "extension_seq": _next_seq(log["rows"]),
            "row_kind": "commercial_period_notice",
            "notice_date": noticed.isoformat(),
            "notice_file_ref": notice_file_ref,
            "original_deadline": log["rows"][0]["original_deadline"],
            "notes": notes,
            "added_by": added_by,
            "added_on": added.isoformat(),
        }
    )
    return log


def alert_deadline_view(log: dict[str, Any], as_of: _dt.date | str) -> dict[str, Any]:
    """Alert view. as_of is required."""
    if as_of is None:
        raise OpraExtensionLogError("as_of is required for deadline alerts")
    return derive_extension_view(log, as_of=as_of)


def missed_deadline_check(log: dict[str, Any], as_of: _dt.date | str) -> bool:
    """Missed-deadline checks use current_deadline derived from the log. as_of is required."""
    if as_of is None:
        raise OpraExtensionLogError("as_of is required for deadline alerts")
    return bool(alert_deadline_view(log, as_of)["deadline_missed"])


def load_extension_log_schema(path: Path | None = None) -> dict[str, Any]:
    src = path or SCHEMA_PATH
    return json.loads(src.read_text(encoding="utf-8"))
