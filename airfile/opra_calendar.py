"""OPRA 7-business-day deadline helper excluding weekends and NJ holidays (decision 5aA)."""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any

DEFAULT_HOLIDAYS_PATH = Path(__file__).resolve().parents[1] / "config" / "nj_holidays.json"


def load_nj_holidays(path: Path | None = None) -> dict[str, set[_dt.date]]:
    src = path or DEFAULT_HOLIDAYS_PATH
    if not src.is_file():
        return {}
    raw = json.loads(src.read_text(encoding="utf-8"))
    out: dict[str, set[_dt.date]] = {}
    for yr, dates in (raw.get("holidays") or {}).items():
        out[str(yr)] = {_dt.date.fromisoformat(d) for d in dates}
    return out


def add_opra_business_days(
    start: _dt.date,
    business_days: int = 7,
    *,
    holidays_path: Path | None = None,
) -> dict[str, Any]:
    """Compute statutory OPRA deadline skipping Sat/Sun and configured NJ holidays."""
    if business_days < 0:
        raise ValueError("business_days must be >= 0")
    by_year = load_nj_holidays(holidays_path)
    missing_years: set[int] = set()
    skipped: list[str] = []
    cur = start
    added = 0
    while added < business_days:
        cur += _dt.timedelta(days=1)
        if cur.weekday() >= 5:
            continue
        year_set = by_year.get(str(cur.year))
        if year_set is None:
            missing_years.add(cur.year)
        elif cur in year_set:
            skipped.append(cur.isoformat())
            continue
        added += 1
    return {
        "submitted_on": start.isoformat(),
        "deadline_on": cur.isoformat(),
        "business_days": business_days,
        "holidays_skipped": skipped,
        "fallback_weekends_only_years": sorted(missing_years),
    }
