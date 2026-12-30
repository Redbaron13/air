"""OPRA extension log v2. No network. Business-day math pending Thomas's review."""

from __future__ import annotations

import copy
import datetime as _dt
import sys
import unittest
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
_AIRFILE_DIR = str(Path(__file__).resolve().parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

try:
    from airfile import opra_calendar, opra_extensions
except (ImportError, ModuleNotFoundError):
    if _AIRFILE_DIR not in sys.path:
        sys.path.insert(0, _AIRFILE_DIR)
    import opra_calendar  # type: ignore[no-redef]
    import opra_extensions  # type: ignore[no-redef]


REQUEST = {"agency": "New Jersey Department of Example", "level": "state"}
RECEIVED = _dt.date(2026, 12, 18)
NOTICE_REF = "2026-12-22_extension-letter.pdf"


def _base_entry(**overrides):
    row = {
        "extension_type": "circumstances",
        "notice_received_date": "2026-12-22",
        "notice_method": "letter",
        "notice_file_ref": NOTICE_REF,
        "notice_in_writing": True,
        "new_deadline_stated": "2027-01-08",
        "date_certain_given": True,
        "stated_reason": "Need more time to retrieve the requested emails.",
        "reason_category": "retrieval",
        "items_requested_count": 4,
        "requester_response": "none",
        "requester_response_date": None,
        "notes": None,
        "added_by": "rose",
        "added_on": "2026-12-22",
        "corrects_seq": None,
    }
    row.update(overrides)
    return row


class TestOpraExtensionLog(unittest.TestCase):
    def _log(self, commercial: bool = False):
        return opra_extensions.new_extension_log(
            "ORQ-26-0001-J",
            RECEIVED,
            commercial_purpose=commercial,
            request=REQUEST,
            added_by="rose",
            added_on="2026-12-18",
        )

    def test_schema_file_exists(self) -> None:
        schema = opra_extensions.load_extension_log_schema()
        self.assertEqual(schema["properties"]["schema"]["const"], "air-opra-extension-log/v2")

    def test_two_extensions_effective_is_second_history_kept(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-05",
                new_deadline_stated="2027-01-15",
                added_on="2027-01-05",
                notice_file_ref="2027-01-05_second-extension.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["original_deadline"], original)
        self.assertEqual(view["current_deadline"], "2027-01-15")
        self.assertEqual(len(view["history"]), 3)
        self.assertEqual([row["extension_seq"] for row in view["history"]], [0, 1, 2])
        self.assertEqual(view["history"][0]["original_deadline"], original)
        self.assertEqual(view["agency_extension_count"], 2)

    def test_correction_supersedes_row_history_intact(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                new_deadline_stated="2027-01-12",
                stated_reason="Corrected date certain.",
                corrects_seq=1,
                notice_file_ref="2026-12-22_extension-correction.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(len(view["history"]), 3)
        self.assertIn(1, view["superseded_seqs"])
        self.assertEqual(view["history"][1]["new_deadline_stated"], "2027-01-08")
        self.assertEqual(view["current_deadline"], "2027-01-12")
        self.assertEqual(view["history"][2]["corrects_seq"], 1)

    def test_original_never_mutated(self) -> None:
        log = self._log()
        row0 = copy.deepcopy(log["rows"][0])
        log = opra_extensions.append_extension(log, _base_entry())
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-05",
                new_deadline_stated="2027-01-15",
                added_on="2027-01-05",
                notice_file_ref="2027-01-05_second-extension.pdf",
            ),
        )
        self.assertEqual(log["rows"][0], row0)
        self.assertEqual(log["rows"][0]["original_deadline"], row0["original_deadline"])

    def test_unsourced_row_does_not_move_deadline(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(log, _base_entry(notice_file_ref=None))
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["current_deadline"], original)
        self.assertTrue(view["history"][1]["pending_source"])
        self.assertIn("pending_source", view["review_flags"])
        self.assertEqual(len(view["history"]), 2)

    def test_late_notice_deemed_denial_not_cured_by_later_notice(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2026-12-31",
                new_deadline_stated="2027-01-08",
                added_on="2026-12-31",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["status"], "deemed_denied")
        self.assertEqual(view["deemed_denial_date"], original)
        first_challenge = view["challenge_deadline"]
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-04",
                new_deadline_stated="2027-01-15",
                added_on="2027-01-04",
                notice_file_ref="2027-01-04_later-notice.pdf",
            ),
        )
        later = opra_extensions.derive_extension_view(log)
        self.assertEqual(later["status"], "deemed_denied")
        self.assertEqual(later["deemed_denial_date"], original)
        self.assertEqual(later["challenge_deadline"], first_challenge)
        self.assertEqual(later["current_deadline"], original)
        self.assertEqual(len(later["history"]), 3)

    def test_vague_date_deemed_denial(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(
            log,
            _base_entry(new_deadline_stated=None, date_certain_given=False),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["status"], "deemed_denied")
        self.assertIn("no_specific_date", view["review_flags"])
        self.assertIsNotNone(view["deemed_denial_date"])

    def test_storage_over_21_business_days_flag(self) -> None:
        log = self._log()
        notice = _dt.date(2026, 12, 22)
        cap = opra_extensions.add_opra_business_days_from(notice, 21, request=REQUEST)
        too_late = cap + _dt.timedelta(days=1)
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="storage_archive",
                reason_category="storage",
                notice_received_date=notice.isoformat(),
                new_deadline_stated=too_late.isoformat(),
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertFalse(view["history"][1]["within_21bd_cap"])
        self.assertIn("storage_over_21bd", view["review_flags"])

    def test_commercial_fourteen_day_window(self) -> None:
        ordinary = self._log(commercial=False)
        commercial = self._log(commercial=True)
        seven = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)["deadline_on"]
        fourteen = opra_calendar.add_opra_business_days(RECEIVED, 14, request=REQUEST)["deadline_on"]
        self.assertEqual(ordinary["rows"][0]["original_deadline"], seven)
        self.assertEqual(commercial["rows"][0]["original_deadline"], fourteen)
        self.assertEqual(commercial["rows"][0]["statutory_business_days"], 14)
        self.assertNotEqual(seven, fourteen)

    def test_third_extension_flag(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-05",
                new_deadline_stated="2027-01-15",
                added_on="2027-01-05",
                notice_file_ref="2027-01-05_second-extension.pdf",
            ),
        )
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-12",
                new_deadline_stated="2027-01-22",
                added_on="2027-01-12",
                notice_file_ref="2027-01-12_third-extension.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["agency_extension_count"], 3)
        self.assertIn("extension_seq_ge_3", view["review_flags"])
        self.assertEqual(view["current_deadline"], "2027-01-22")

    def test_routine_only_flag(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(reason_category="routine_only"))
        view = opra_extensions.derive_extension_view(log)
        self.assertIn("routine_only", view["review_flags"])

    def test_emergency_suspension_not_counted_as_extension(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="emergency_suspension",
                reason_category="other",
                stated_reason="Declared emergency; deadline suspended for review.",
                notice_file_ref="2026-12-28_emergency-notice.pdf",
                notice_received_date="2026-12-28",
                new_deadline_stated=None,
                date_certain_given=False,
                added_on="2026-12-28",
            ),
        )
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-05",
                new_deadline_stated="2027-01-15",
                added_on="2027-01-05",
                notice_file_ref="2027-01-05_second-extension.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["agency_extension_count"], 2)
        self.assertNotIn("extension_seq_ge_3", view["review_flags"])
        self.assertTrue(view["deadline_suspended"])
        self.assertEqual(view["history"][0]["original_deadline"], original)
        calc = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)
        self.assertEqual(calc["deadline_on"], original)
        self.assertFalse(calc["deadline_suspended"])

    def test_challenge_deadline_forty_five_calendar_days(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2026-12-31",
                added_on="2026-12-31",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        expected = (_dt.date.fromisoformat(original) + _dt.timedelta(days=45)).isoformat()
        self.assertEqual(view["challenge_deadline"], expected)
        self.assertTrue(view["challenge_deadline_pending_review"])
        self.assertTrue(view["business_day_math_pending_review"])

    def test_missed_deadline_uses_current_deadline(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        self.assertFalse(opra_extensions.missed_deadline_check(log, "2027-01-08"))
        self.assertTrue(opra_extensions.missed_deadline_check(log, "2027-01-09"))

    def test_closure_and_emergency_logic_unaffected(self) -> None:
        before = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)
        log = self._log()
        opra_extensions.append_extension(log, _base_entry())
        after = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)
        self.assertEqual(before, after)
        self.assertEqual(after["deadline_on"], "2026-12-30")


if __name__ == "__main__":
    unittest.main()
