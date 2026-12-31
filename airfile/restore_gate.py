"""Fail-closed restore-test gate for permanent ID minting.

Minting a permanent ID refuses unless a recorded successful restore test
exists. The record path comes from AIR_RESTORE_TEST_RECORD. A missing,
unreadable, unsuccessful, or stale record refuses. Default is refuse.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_MAX_AGE_DAYS = 35
SUCCESS_STATUSES = frozenset({"success", "ok", "passed"})


class RestoreTestRequired(ValueError):
    """Permanent ID mint refused because no successful restore test is recorded."""


def _parse_timestamp(value: str) -> datetime:
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    stamp = datetime.fromisoformat(text)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(timezone.utc)


def load_restore_test_record(path: str | Path) -> dict:
    record_path = Path(path)
    if not record_path.is_file():
        raise RestoreTestRequired(
            f"Permanent ID mint refused: restore-test record is missing at {record_path}."
        )
    try:
        payload = json.loads(record_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RestoreTestRequired(
            f"Permanent ID mint refused: restore-test record is unreadable ({exc})."
        ) from exc
    if not isinstance(payload, dict):
        raise RestoreTestRequired("Permanent ID mint refused: restore-test record must be a JSON object.")
    return payload


def restore_test_ok(record: dict, *, now: datetime | None = None, max_age_days: int = DEFAULT_MAX_AGE_DAYS) -> None:
    status = str(record.get("status") or "").strip().lower()
    if status not in SUCCESS_STATUSES:
        raise RestoreTestRequired(
            "Permanent ID mint refused: restore-test record is not a successful restore "
            f"(status={record.get('status')!r})."
        )
    stamp_raw = record.get("tested_at") or record.get("timestamp")
    if not stamp_raw:
        raise RestoreTestRequired(
            "Permanent ID mint refused: restore-test record has no tested_at timestamp."
        )
    try:
        tested_at = _parse_timestamp(str(stamp_raw))
    except ValueError as exc:
        raise RestoreTestRequired(
            f"Permanent ID mint refused: restore-test timestamp is invalid ({stamp_raw!r})."
        ) from exc
    current = now or datetime.now(timezone.utc)
    if tested_at > current + timedelta(minutes=5):
        raise RestoreTestRequired(
            "Permanent ID mint refused: restore-test timestamp is in the future."
        )
    if current - tested_at > timedelta(days=max_age_days):
        raise RestoreTestRequired(
            "Permanent ID mint refused: restore-test record is older than "
            f"{max_age_days} days (tested_at={tested_at.isoformat()})."
        )


def require_successful_restore_test(*, environ=None, now: datetime | None = None) -> dict:
    """Refuse permanent ID minting unless a current successful restore test is recorded."""
    env = os.environ if environ is None else environ
    path = (env.get("AIR_RESTORE_TEST_RECORD") or "").strip()
    if not path:
        raise RestoreTestRequired(
            "Permanent ID mint refused: AIR_RESTORE_TEST_RECORD is unset. "
            "A recorded successful restore test is required (fail-closed default)."
        )
    max_age_raw = (env.get("AIR_RESTORE_TEST_MAX_AGE_DAYS") or "").strip()
    try:
        max_age_days = int(max_age_raw) if max_age_raw else DEFAULT_MAX_AGE_DAYS
    except ValueError as exc:
        raise RestoreTestRequired(
            f"Permanent ID mint refused: AIR_RESTORE_TEST_MAX_AGE_DAYS is invalid ({max_age_raw!r})."
        ) from exc
    if max_age_days < 1:
        raise RestoreTestRequired(
            "Permanent ID mint refused: AIR_RESTORE_TEST_MAX_AGE_DAYS must be at least 1."
        )
    record = load_restore_test_record(path)
    restore_test_ok(record, now=now, max_age_days=max_age_days)
    return record


def write_restore_test_record(path: str | Path, *, status: str = "success", tested_at: str | None = None, detail: str = "") -> Path:
    record_path = Path(path)
    record_path.parent.mkdir(parents=True, exist_ok=True)
    stamp = tested_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    payload = {
        "status": status,
        "tested_at": stamp,
        "tool": "pgbackrest",
        "detail": detail,
    }
    record_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return record_path


def install_unit_test_restore_record() -> str:
    """Write a successful restore-test fixture for suites that mint permanent IDs.

    Production minting still fail-closes unless AIR_RESTORE_TEST_RECORD points at
    a real successful restore test. Tests that assert the gate itself must not
    call this helper.
    """
    existing = (os.environ.get("AIR_RESTORE_TEST_RECORD") or "").strip()
    if existing and Path(existing).is_file():
        try:
            require_successful_restore_test()
            return existing
        except RestoreTestRequired:
            pass
    folder = Path(tempfile.mkdtemp(prefix="air-restore-test-"))
    path = folder / "restore-test.json"
    write_restore_test_record(path, detail="unit-test fixture; not a live restore")
    os.environ["AIR_RESTORE_TEST_RECORD"] = str(path)
    return str(path)
