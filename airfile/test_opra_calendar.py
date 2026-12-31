"""OPRA deadline, holiday, and unscheduled closure/emergency rules. No network."""

from __future__ import annotations

import datetime as _dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
_AIRFILE_DIR = str(Path(__file__).resolve().parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

try:
    from airfile import opra_calendar
except (ImportError, ModuleNotFoundError):
    if _AIRFILE_DIR not in sys.path:
        sys.path.insert(0, _AIRFILE_DIR)
    import opra_calendar  # type: ignore[no-redef]


STATE_NJ = {"agency": "New Jersey Department of Example", "level": "state"}
COUNTY_CAMDEN = {"agency": "Camden County Clerk", "level": "county"}
MUNI_CHERRY = {"agency": "Cherry Hill Township", "level": "municipal"}
NO_LEVEL = {"agency": "New Jersey Department of Example"}
AGENCY_LEVEL = {"agency": "Camden County Clerk", "level": "agency"}
SOURCE = "https://www.nj.gov/example-closure-notice"


def _entry(**overrides):
    row = {
        "kind": "closure",
        "start_date": "2026-12-28",
        "end_date": "2026-12-28",
        "scope": "state",
        "reason": "Synthetic office closure",
        "source": SOURCE,
        "remote_work": False,
        "partial_day": False,
        "added_by": "test",
        "added_on": "2026-12-28",
    }
    row.update(overrides)
    return row


class TestOpraClosureDays(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _write(self, payload) -> Path:
        path = self.dir / "closures.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def _due(self, start: _dt.date, entries, request=None, days: int = 7):
        path = self._write(entries)
        return opra_calendar.add_opra_business_days(
            start, days, closures_path=path, request=request
        )

    def test_default_config_is_empty_array(self) -> None:
        raw = json.loads(opra_calendar.DEFAULT_CLOSURES_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw, [])
        self.assertEqual(opra_calendar.load_opra_closure_days(), [])

    def test_schema_file_exists(self) -> None:
        schema = json.loads(opra_calendar.DEFAULT_CLOSURES_SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["type"], "array")
        self.assertFalse(schema["items"]["additionalProperties"])

    def test_loader_rejects_invalid_json(self) -> None:
        path = self.dir / "bad.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "not valid JSON"):
            opra_calendar.load_opra_closure_days(path)

    def test_loader_rejects_non_array(self) -> None:
        path = self._write({"kind": "closure"})
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "JSON array"):
            opra_calendar.load_opra_closure_days(path)

    def test_loader_rejects_missing_file(self) -> None:
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "missing"):
            opra_calendar.load_opra_closure_days(self.dir / "nope.json")

    def test_loader_rejects_end_before_start(self) -> None:
        path = self._write([_entry(start_date="2026-12-29", end_date="2026-12-28")])
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "before start_date"):
            opra_calendar.load_opra_closure_days(path)

    def test_loader_requires_agency_iff_scope_agency(self) -> None:
        missing = self._write([_entry(scope="agency")])
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "agency is required"):
            opra_calendar.load_opra_closure_days(missing)
        extra = self._write([_entry(scope="state", agency="Should Not Be Here")])
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "agency is allowed only"):
            opra_calendar.load_opra_closure_days(extra)

    def test_loader_rejects_unknown_fields_and_bad_remote_work(self) -> None:
        extra = dict(_entry())
        extra["note"] = "nope"
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "unexpected field"):
            opra_calendar.load_opra_closure_days(self._write([extra]))
        with self.assertRaisesRegex(opra_calendar.OpraClosureDaysError, "remote_work"):
            opra_calendar.load_opra_closure_days(self._write([_entry(remote_work="maybe")]))

    def test_existing_holiday_shape_unchanged_without_closures(self) -> None:
        res = opra_calendar.add_opra_business_days(_dt.date(2026, 5, 22), 7)
        self.assertEqual(res["deadline_on"], "2026-06-03")
        self.assertIn("2026-05-25", res["holidays_skipped"])
        self.assertEqual(res["closures_skipped"], [])
        self.assertFalse(res["dual_due_dates"])
        self.assertFalse(res["deadline_suspended"])

    def test_placeholder_or_empty_source_never_skips(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], STATE_NJ)
        for source in ("", "source to attach", "TBD", "Source TBD later", "not a url"):
            res = self._due(start, [_entry(source=source)], STATE_NJ)
            self.assertEqual(res["deadline_on"], baseline["deadline_on"], source)
            self.assertEqual(res["closures_skipped"], [])
            self.assertTrue(res["unsourced_closure_days_ignored"])

    def test_state_closure_does_not_apply_to_county_or_municipal(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], COUNTY_CAMDEN)
        for request in (COUNTY_CAMDEN, MUNI_CHERRY):
            res = self._due(start, [_entry(scope="state")], request)
            self.assertEqual(res["deadline_on"], baseline["deadline_on"])
            self.assertEqual(res["closures_skipped"], [])
            self.assertFalse(res["closure_scope_ambiguous"])

    def test_state_closure_applies_to_state_agency(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], STATE_NJ)
        res = self._due(start, [_entry(scope="state")], STATE_NJ)
        self.assertIn("2026-12-28", res["closures_skipped"])
        self.assertNotEqual(res["deadline_on"], baseline["deadline_on"])
        self.assertEqual(res["deadline_on"], "2026-12-31")

    def test_county_and_municipal_scopes(self) -> None:
        start = _dt.date(2026, 12, 18)
        county = self._due(start, [_entry(scope="county")], COUNTY_CAMDEN)
        self.assertIn("2026-12-28", county["closures_skipped"])
        muni = self._due(start, [_entry(scope="municipal")], MUNI_CHERRY)
        self.assertIn("2026-12-28", muni["closures_skipped"])
        wrong = self._due(start, [_entry(scope="county")], STATE_NJ)
        self.assertEqual(wrong["closures_skipped"], [])

    def test_agency_scope_requires_exact_agency_match(self) -> None:
        start = _dt.date(2026, 12, 18)
        match = self._due(
            start,
            [_entry(scope="agency", agency="Camden County Clerk")],
            COUNTY_CAMDEN,
        )
        self.assertIn("2026-12-28", match["closures_skipped"])
        miss = self._due(
            start,
            [_entry(scope="agency", agency="Camden County Clerk ")],
            COUNTY_CAMDEN,
        )
        self.assertEqual(miss["closures_skipped"], [])

    def test_missing_agency_level_is_ambiguous_and_does_not_skip(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], NO_LEVEL)
        res = self._due(start, [_entry()], NO_LEVEL)
        self.assertEqual(res["deadline_on"], baseline["deadline_on"])
        self.assertEqual(res["closures_skipped"], [])
        self.assertTrue(res["closure_scope_ambiguous"])
        self.assertIn("no agency level", res["closure_scope_ambiguous_reason"])

    def test_auto_skip_requires_full_day_remote_work_false(self) -> None:
        start = _dt.date(2026, 12, 18)
        res = self._due(start, [_entry(remote_work=False, partial_day=False)], STATE_NJ)
        self.assertIn("2026-12-28", res["closures_skipped"])
        self.assertFalse(res["dual_due_dates"])

    def test_remote_work_true_or_unknown_returns_both_due_dates(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], STATE_NJ)
        skipped = self._due(start, [_entry(remote_work=False)], STATE_NJ)
        for remote in (True, "unknown"):
            res = self._due(start, [_entry(remote_work=remote)], STATE_NJ)
            self.assertTrue(res["dual_due_dates"], remote)
            self.assertEqual(res["deadline_on"], baseline["deadline_on"])
            self.assertEqual(res["deadline_on_without_closure_skip"], baseline["deadline_on"])
            self.assertEqual(res["deadline_on_with_closure_skip"], skipped["deadline_on"])
            self.assertEqual(res["closures_skipped"], [])
            self.assertIn("remote_work", res["dual_due_dates_reason"])

    def test_partial_day_returns_both_due_dates(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], STATE_NJ)
        skipped = self._due(start, [_entry()], STATE_NJ)
        res = self._due(start, [_entry(partial_day=True)], STATE_NJ)
        self.assertTrue(res["dual_due_dates"])
        self.assertEqual(res["deadline_on"], baseline["deadline_on"])
        self.assertEqual(res["deadline_on_with_closure_skip"], skipped["deadline_on"])
        self.assertIn("partial_day", res["dual_due_dates_reason"])

    def test_emergency_never_skips_and_sets_suspended_flag(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], STATE_NJ)
        res = self._due(
            start,
            [_entry(kind="emergency", reason="Declared statewide emergency")],
            STATE_NJ,
        )
        self.assertEqual(res["deadline_on"], baseline["deadline_on"])
        self.assertEqual(res["closures_skipped"], [])
        self.assertTrue(res["deadline_suspended"])
        self.assertEqual(res["deadline_suspended_citation"], "N.J.S.A. 47:1A-5(i)(2)")
        self.assertEqual(res["deadline_suspended_reasons"], ["Declared statewide emergency"])

    def test_state_emergency_flags_every_agency_level(self) -> None:
        start = _dt.date(2026, 12, 18)
        emergency = [_entry(kind="emergency", scope="state", reason="State emergency")]
        for request in (STATE_NJ, COUNTY_CAMDEN, MUNI_CHERRY, AGENCY_LEVEL, NO_LEVEL):
            res = self._due(start, emergency, request)
            self.assertTrue(res["deadline_suspended"], request)
            self.assertEqual(res["deadline_suspended_citation"], "N.J.S.A. 47:1A-5(i)(2)")
            self.assertEqual(res["deadline_suspended_reasons"], ["State emergency"])
            self.assertEqual(res["closures_skipped"], [])
            self.assertFalse(res["closure_scope_ambiguous"], request)

    def test_state_emergency_flags_municipal_request(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], MUNI_CHERRY)
        res = self._due(
            start,
            [_entry(kind="emergency", scope="state", reason="State emergency")],
            MUNI_CHERRY,
        )
        self.assertEqual(res["deadline_on"], baseline["deadline_on"])
        self.assertEqual(res["closures_skipped"], [])
        self.assertTrue(res["deadline_suspended"])
        self.assertEqual(res["deadline_suspended_reasons"], ["State emergency"])

    def test_state_closure_still_does_not_apply_to_municipal(self) -> None:
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], MUNI_CHERRY)
        res = self._due(start, [_entry(scope="state")], MUNI_CHERRY)
        self.assertEqual(res["deadline_on"], baseline["deadline_on"])
        self.assertEqual(res["closures_skipped"], [])
        self.assertFalse(res["deadline_suspended"])
        self.assertFalse(res["dual_due_dates"])

    def test_emergency_out_of_window_does_not_suspend(self) -> None:
        start = _dt.date(2026, 12, 18)
        later = self._due(
            start,
            [_entry(kind="emergency", start_date="2027-02-01", end_date="2027-02-01", reason="Later emergency")],
            STATE_NJ,
        )
        self.assertFalse(later["deadline_suspended"])

    def test_county_emergency_does_not_flag_municipal_request(self) -> None:
        start = _dt.date(2026, 12, 18)
        res = self._due(
            start,
            [_entry(kind="emergency", scope="county", reason="County emergency")],
            MUNI_CHERRY,
        )
        self.assertFalse(res["deadline_suspended"])

    def test_unsourced_emergency_does_not_suspend(self) -> None:
        start = _dt.date(2026, 12, 18)
        res = self._due(
            start,
            [_entry(kind="emergency", source="source to attach", reason="Unsourced emergency")],
            STATE_NJ,
        )
        self.assertFalse(res["deadline_suspended"])
        self.assertEqual(res["closures_skipped"], [])

    def test_dec_28_2026_example_placeholder_emergency_and_remote_state_closure(self) -> None:
        """Dec 28, 2026: placeholder emergency + state closure with remote_work true."""
        start = _dt.date(2026, 12, 18)
        baseline = self._due(start, [], STATE_NJ)
        skipped = self._due(start, [_entry(remote_work=False)], STATE_NJ)
        entries = [
            _entry(
                kind="emergency",
                source="source to attach",
                reason="Example emergency with placeholder source",
                remote_work="unknown",
            ),
            _entry(
                kind="closure",
                source=SOURCE,
                reason="Example state closure with remote work",
                remote_work=True,
            ),
        ]
        res = self._due(start, entries, STATE_NJ)
        self.assertFalse(res["deadline_suspended"])
        self.assertEqual(res["closures_skipped"], [])
        self.assertTrue(res["dual_due_dates"])
        self.assertEqual(res["deadline_on"], baseline["deadline_on"])
        self.assertEqual(res["deadline_on_without_closure_skip"], baseline["deadline_on"])
        self.assertEqual(res["deadline_on_with_closure_skip"], skipped["deadline_on"])
        self.assertNotEqual(
            res["deadline_on_without_closure_skip"],
            res["deadline_on_with_closure_skip"],
        )
        self.assertTrue(res["unsourced_closure_days_ignored"])


if __name__ == "__main__":
    unittest.main()
