"""OPRA extension log v2. No network. Core math signed off by Thomas on Dec 30, 2026."""

from __future__ import annotations

import copy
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
    from airfile import opra_calendar, opra_extensions
except (ImportError, ModuleNotFoundError):
    if _AIRFILE_DIR not in sys.path:
        sys.path.insert(0, _AIRFILE_DIR)
    import opra_calendar  # type: ignore[no-redef]
    import opra_extensions  # type: ignore[no-redef]


REQUEST = {"agency": "New Jersey Department of Example", "level": "state"}
RECEIVED = _dt.date(2026, 12, 18)
NOTICE_REF = "2026-12-22_extension-letter.pdf"
RESPONSE_REF = "2026-12-29_agency-response.pdf"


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
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _closures(self, entries) -> Path:
        path = self.dir / "closures.json"
        path.write_text(json.dumps(entries), encoding="utf-8")
        return path

    def _log(self, commercial: bool = False, closures_path: Path | None = None, received=RECEIVED):
        return opra_extensions.new_extension_log(
            "ORQ-26-0001-J",
            received,
            commercial_purpose=commercial,
            request=REQUEST,
            closures_path=closures_path,
            added_by="rose",
            added_on=received.isoformat() if isinstance(received, _dt.date) else received,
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
        self.assertEqual(view["agency_extension_count"], 2)

    def test_correction_reevaluated_in_original_position(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        stored_first = copy.deepcopy(log["rows"][1])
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
                new_deadline_stated="2027-01-12",
                stated_reason="Corrected date certain.",
                corrects_seq=1,
                notice_file_ref="2026-12-22_extension-correction.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(log["rows"][1], stored_first)
        self.assertEqual(len(view["history"]), 4)
        self.assertIn(1, view["superseded_seqs"])
        self.assertEqual(view["history"][1]["new_deadline_stated"], "2027-01-08")
        # Second extension is recomputed from the corrected first deadline.
        second = next(row for row in view["derived_history"] if row.get("evaluated_at_seq") == 2)
        self.assertEqual(second["deadline_before_this_extension"], "2027-01-12")
        self.assertEqual(view["current_deadline"], "2027-01-15")

    def test_original_never_mutated(self) -> None:
        log = self._log()
        row0 = copy.deepcopy(log["rows"][0])
        log = opra_extensions.append_extension(log, _base_entry())
        self.assertEqual(log["rows"][0], row0)

    def test_unsourced_row_does_not_move_deadline(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(log, _base_entry(notice_file_ref=None))
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["current_deadline"], original)
        self.assertIn("pending_source", view["review_flags"])

    def test_late_notice_deemed_denial_not_cured_by_later_notice(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(
            log,
            _base_entry(notice_received_date="2026-12-31", added_on="2026-12-31"),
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

    def test_vague_date_deemed_denial_on_notice_date(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(
            log,
            _base_entry(new_deadline_stated=None, date_certain_given=False),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["status"], "deemed_denied")
        self.assertEqual(view["deemed_denial_date"], "2026-12-22")
        self.assertIn("no_specific_date", view["review_flags"])

    def test_silence_after_original_deadline_is_deemed_denial(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        open_view = opra_extensions.derive_extension_view(log, as_of=original)
        self.assertEqual(open_view["status"], "open")
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertEqual(view["status"], "deemed_denied")
        self.assertEqual(view["deemed_denial_date"], original)
        self.assertEqual(
            view["challenge_deadline"],
            (_dt.date.fromisoformat(original) + _dt.timedelta(days=45)).isoformat(),
        )

    def test_on_time_response_against_row_0_is_not_denied(self) -> None:
        log = self._log()
        log = opra_extensions.record_agency_outcome(
            log,
            0,
            True,
            added_by="rose",
            added_on="2026-12-29",
            response_date="2026-12-29",
            notice_file_ref=RESPONSE_REF,
        )
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertEqual(view["status"], "answered")
        self.assertIsNone(view["deemed_denial_date"])
        self.assertFalse(view["deadline_missed"])

    def test_storage_cap_date_and_earlier_clock(self) -> None:
        log = self._log(received=_dt.date(2026, 12, 1))
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="storage_archive",
                reason_category="storage",
                notice_received_date="2026-12-08",
                new_deadline_stated="2027-01-20",
                added_on="2026-12-08",
                notice_file_ref="2026-12-08_storage-notice.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        derived = view["derived_history"][1]
        self.assertEqual(derived["storage_cap_date"], "2027-01-08")
        self.assertEqual(derived["new_deadline_stated"], "2027-01-20")
        self.assertEqual(view["current_deadline"], "2027-01-08")
        self.assertIn("storage_over_21bd", view["review_flags"])

    def test_later_storage_notice_anchored_to_first(self) -> None:
        log = self._log(received=_dt.date(2026, 12, 1))
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="storage_archive",
                reason_category="storage",
                notice_received_date="2026-12-03",
                new_deadline_stated="2027-01-06",
                added_on="2026-12-03",
                notice_file_ref="2026-12-03_storage-notice.pdf",
            ),
        )
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="storage_archive",
                reason_category="storage",
                notice_received_date="2026-12-08",
                new_deadline_stated="2027-01-22",
                added_on="2026-12-08",
                notice_file_ref="2026-12-08_second-storage.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        first_cap = opra_extensions.add_opra_business_days_from(
            _dt.date(2026, 12, 3), 21, request=REQUEST
        ).isoformat()
        self.assertEqual(view["storage_cap_date"], first_cap)
        self.assertEqual(view["current_deadline"], first_cap)
        self.assertIn("later_storage_notice", view["review_flags"])
        self.assertEqual(view["derived_history"][2]["new_deadline_stated"], "2027-01-22")

    def test_outcome_rejects_unsourced_superseded_and_noncurrent(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(notice_file_ref=None))
        with self.assertRaisesRegex(opra_extensions.OpraExtensionLogError, "unsourced"):
            opra_extensions.record_agency_outcome(
                log,
                1,
                True,
                added_by="rose",
                added_on="2026-12-29",
                response_date="2026-12-29",
                notice_file_ref=RESPONSE_REF,
            )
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
        with self.assertRaisesRegex(opra_extensions.OpraExtensionLogError, "not the current"):
            opra_extensions.record_agency_outcome(
                log, 1, False, added_by="rose", added_on="2027-01-16", notice_file_ref=RESPONSE_REF
            )
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-05",
                new_deadline_stated="2027-01-16",
                added_on="2027-01-06",
                corrects_seq=2,
                notice_file_ref="2027-01-05_second-correction.pdf",
            ),
        )
        with self.assertRaisesRegex(opra_extensions.OpraExtensionLogError, "superseded"):
            opra_extensions.record_agency_outcome(
                log, 2, False, added_by="rose", added_on="2027-01-16", notice_file_ref=RESPONSE_REF
            )
        log = opra_extensions.record_agency_outcome(
            log, 3, False, added_by="rose", added_on="2027-01-17", notice_file_ref=RESPONSE_REF
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["status"], "deemed_denied")
        self.assertEqual(view["deemed_denial_date"], view["current_deadline"])

    def test_dual_dates_use_earlier_clock_and_flag(self) -> None:
        closures = self._closures(
            [
                {
                    "kind": "closure",
                    "start_date": "2026-12-22",
                    "end_date": "2026-12-22",
                    "scope": "state",
                    "reason": "Remote-work closure",
                    "source": "https://www.nj.gov/example-closure-notice",
                    "remote_work": True,
                    "partial_day": False,
                    "added_by": "test",
                    "added_on": "2026-12-22",
                }
            ]
        )
        log = self._log(closures_path=closures)
        calc = opra_calendar.add_opra_business_days(
            RECEIVED, 7, request=REQUEST, closures_path=closures
        )
        self.assertTrue(calc["dual_due_dates"])
        earlier = min(calc["deadline_on"], calc["deadline_on_with_closure_skip"])
        self.assertEqual(log["rows"][0]["original_deadline"], earlier)
        view = opra_extensions.derive_extension_view(log)
        self.assertTrue(view["dual_due_dates"])
        self.assertIn("dual_due_dates", view["review_flags"])

    def test_suspension_blocks_deemed_denial(self) -> None:
        closures = self._closures(
            [
                {
                    "kind": "emergency",
                    "start_date": "2026-12-28",
                    "end_date": "2026-12-31",
                    "scope": "state",
                    "reason": "Declared emergency",
                    "source": "https://www.nj.gov/example-emergency",
                    "remote_work": False,
                    "partial_day": False,
                    "added_by": "test",
                    "added_on": "2026-12-28",
                }
            ]
        )
        log = self._log(closures_path=closures)
        self.assertTrue(log["rows"][0]["deadline_suspended"])
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertNotEqual(view["status"], "deemed_denied")
        self.assertIn("deadline_suspended", view["review_flags"])
        self.assertIn("deemed_denial_blocked_by_suspension", view["review_flags"])

        log = self._log()
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="emergency_suspension",
                reason_category="other",
                stated_reason="Declared emergency.",
                notice_file_ref="2026-12-28_emergency-notice.pdf",
                notice_received_date="2026-12-28",
                new_deadline_stated=None,
                date_certain_given=False,
                added_on="2026-12-28",
            ),
        )
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertTrue(view["deadline_suspended"])
        self.assertNotEqual(view["status"], "deemed_denied")
        self.assertIn("deemed_denial_blocked_by_suspension", view["review_flags"])

    def test_express_denial_and_earlier_clock_when_both_exist(self) -> None:
        log = self._log()
        log = opra_extensions.record_express_denial(
            log,
            "2026-12-10",
            notice_file_ref=None,
            added_by="rose",
            added_on="2026-12-10",
        )
        unsourced = opra_extensions.derive_extension_view(log)
        self.assertNotEqual(unsourced["status"], "denied")
        self.assertIn("pending_source", unsourced["review_flags"])
        self.assertIsNone(unsourced["challenge_deadline"])

        log = self._log()
        log = opra_extensions.record_express_denial(
            log,
            "2026-12-10",
            notice_file_ref="2026-12-10_denial-letter.pdf",
            added_by="rose",
            added_on="2026-12-10",
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertEqual(view["status"], "denied")
        self.assertEqual(view["express_denial_date"], "2026-12-10")
        self.assertEqual(view["challenge_deadline"], "2027-01-24")
        self.assertEqual(view["court_challenge_deadline"], "2027-01-25")

        log = opra_extensions.append_extension(
            log,
            _base_entry(notice_received_date="2026-12-31", added_on="2026-12-31"),
        )
        both = opra_extensions.derive_extension_view(log)
        self.assertEqual(both["express_denial_date"], "2026-12-10")
        self.assertIsNotNone(both["deemed_denial_date"])
        self.assertEqual(both["denial_date"], "2026-12-10")
        self.assertEqual(both["challenge_deadline"], "2027-01-24")
        self.assertIn("deemed_and_express_denial", both["review_flags"])
        self.assertEqual(len(both["history"]), 3)

    def test_commercial_notice_after_business_day_7_flag(self) -> None:
        log = self._log(commercial=True)
        day7 = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)["deadline_on"]
        day14 = log["rows"][0]["original_deadline"]
        self.assertNotEqual(day7, day14)
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                notice_received_date="2027-01-04",
                new_deadline_stated="2027-01-15",
                added_on="2027-01-04",
            ),
        )
        view = opra_extensions.derive_extension_view(log)
        self.assertIn("commercial_notice_after_7bd", view["review_flags"])
        self.assertEqual(view["current_deadline"], "2027-01-15")
        self.assertEqual(view["status"], "open")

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
        self.assertIn("storage_over_21bd", view["review_flags"])
        self.assertEqual(view["current_deadline"], cap.isoformat())

    def test_commercial_fourteen_day_window(self) -> None:
        ordinary = self._log(commercial=False)
        commercial = self._log(commercial=True)
        seven = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)["deadline_on"]
        fourteen = opra_calendar.add_opra_business_days(RECEIVED, 14, request=REQUEST)["deadline_on"]
        self.assertEqual(ordinary["rows"][0]["original_deadline"], seven)
        self.assertEqual(commercial["rows"][0]["original_deadline"], fourteen)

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

    def test_routine_only_flag(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(reason_category="routine_only"))
        view = opra_extensions.derive_extension_view(log)
        self.assertIn("routine_only", view["review_flags"])

    def test_emergency_suspension_not_counted_as_extension(self) -> None:
        log = self._log()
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

    def test_challenge_deadline_forty_five_calendar_days(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.append_extension(
            log,
            _base_entry(notice_received_date="2026-12-31", added_on="2026-12-31"),
        )
        view = opra_extensions.derive_extension_view(log)
        expected = (_dt.date.fromisoformat(original) + _dt.timedelta(days=45)).isoformat()
        self.assertEqual(view["challenge_deadline"], expected)
        self.assertFalse(view["challenge_deadline_pending_review"])
        self.assertFalse(view["business_day_math_pending_review"])

    def test_missed_deadline_uses_current_deadline(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        self.assertFalse(opra_extensions.missed_deadline_check(log, "2027-01-08"))
        self.assertTrue(opra_extensions.missed_deadline_check(log, "2027-01-09"))

    def test_silence_after_extended_deadline_and_unsourced_only_extension(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(log, _base_entry(new_deadline_stated="2027-01-08"))
        view = opra_extensions.derive_extension_view(log, as_of="2027-01-09")
        self.assertEqual(view["status"], "deemed_denied")
        self.assertEqual(view["deemed_denial_date"], "2027-01-08")
        self.assertEqual(view["current_deadline"], "2027-01-08")

        unsourced = self._log()
        original = unsourced["rows"][0]["original_deadline"]
        unsourced = opra_extensions.append_extension(unsourced, _base_entry(notice_file_ref=None))
        missed = opra_extensions.derive_extension_view(unsourced, as_of="2026-12-31")
        self.assertEqual(missed["status"], "deemed_denied")
        self.assertEqual(missed["deemed_denial_date"], original)
        self.assertEqual(missed["current_deadline"], original)

    def test_as_of_missing_flag(self) -> None:
        view = opra_extensions.derive_extension_view(self._log())
        self.assertIn("as_of_missing", view["review_flags"])
        dated = opra_extensions.derive_extension_view(self._log(), as_of="2026-12-18")
        self.assertNotIn("as_of_missing", dated["review_flags"])

    def test_express_denial_during_suspension_starts_clock(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="emergency_suspension",
                reason_category="other",
                stated_reason="Declared emergency.",
                notice_file_ref="2026-12-28_emergency-notice.pdf",
                notice_received_date="2026-12-28",
                new_deadline_stated=None,
                date_certain_given=False,
                added_on="2026-12-28",
            ),
        )
        log = opra_extensions.record_express_denial(
            log,
            "2026-12-29",
            notice_file_ref="2026-12-29_denial-letter.pdf",
            added_by="rose",
            added_on="2026-12-29",
        )
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertEqual(view["status"], "denied")
        self.assertEqual(view["express_denial_date"], "2026-12-29")
        self.assertEqual(
            view["challenge_deadline"],
            (_dt.date(2026, 12, 29) + _dt.timedelta(days=45)).isoformat(),
        )
        self.assertTrue(view["deadline_suspended"])

    def test_suspension_end_resumes_normal_rules(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="emergency_suspension",
                reason_category="other",
                stated_reason="Declared emergency.",
                notice_file_ref="2026-12-28_emergency-notice.pdf",
                notice_received_date="2026-12-28",
                new_deadline_stated=None,
                date_certain_given=False,
                added_on="2026-12-28",
            ),
        )
        blocked = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertNotEqual(blocked["status"], "deemed_denied")
        self.assertEqual(
            blocked["earliest_possible_challenge_deadline"],
            (_dt.date.fromisoformat(blocked["current_deadline"]) + _dt.timedelta(days=45)).isoformat(),
        )
        log = opra_extensions.record_suspension_end(
            log,
            "2027-01-08",
            notice_file_ref="2027-01-04_suspension-end.pdf",
            added_by="rose",
            added_on="2027-01-04",
        )
        resumed = opra_extensions.derive_extension_view(log, as_of="2027-01-05")
        self.assertFalse(resumed["deadline_suspended"])
        self.assertEqual(resumed["current_deadline"], "2027-01-08")
        self.assertEqual(resumed["status"], "open")
        missed = opra_extensions.derive_extension_view(log, as_of="2027-01-09")
        self.assertEqual(missed["status"], "deemed_denied")
        self.assertEqual(missed["deemed_denial_date"], "2027-01-08")

    def test_late_express_denial_also_records_deemed_denial(self) -> None:
        log = self._log()
        original = log["rows"][0]["original_deadline"]
        log = opra_extensions.record_express_denial(
            log,
            "2026-12-31",
            notice_file_ref="2026-12-31_late-denial.pdf",
            added_by="rose",
            added_on="2026-12-31",
        )
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertEqual(view["express_denial_date"], "2026-12-31")
        self.assertEqual(view["deemed_denial_date"], original)
        self.assertEqual(view["denial_date"], original)
        self.assertIn("deemed_and_express_denial", view["review_flags"])
        self.assertEqual(
            view["challenge_deadline"],
            (_dt.date.fromisoformat(original) + _dt.timedelta(days=45)).isoformat(),
        )

    def test_on_time_outcome_does_not_clear_existing_denial(self) -> None:
        log = self._log()
        log = opra_extensions.record_express_denial(
            log,
            "2026-12-10",
            notice_file_ref="2026-12-10_denial-letter.pdf",
            added_by="rose",
            added_on="2026-12-10",
        )
        before = opra_extensions.derive_extension_view(log, as_of="2026-12-10")
        log = opra_extensions.record_agency_outcome(
            log,
            0,
            True,
            added_by="rose",
            added_on="2026-12-11",
            response_date="2026-12-11",
            notice_file_ref=RESPONSE_REF,
        )
        after = opra_extensions.derive_extension_view(log, as_of="2026-12-31")
        self.assertEqual(after["status"], "denied")
        self.assertEqual(after["challenge_deadline"], before["challenge_deadline"])
        self.assertEqual(after["express_denial_date"], "2026-12-10")
        self.assertIn("outcome_does_not_clear_denial", after["review_flags"])

    def test_late_suspension_does_not_block_prior_deemed_denial(self) -> None:
        log = self._log(received=_dt.date(2026, 12, 1))
        self.assertEqual(log["rows"][0]["original_deadline"], "2026-12-10")
        with self.assertRaisesRegex(opra_extensions.OpraExtensionLogError, "active suspension"):
            opra_extensions.record_suspension_end(
                log,
                "2027-02-15",
                notice_file_ref="2027-02-15_suspension-end.pdf",
                added_by="rose",
                added_on="2027-02-15",
            )
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="emergency_suspension",
                reason_category="other",
                stated_reason="Emergency notice after the deadline.",
                notice_file_ref="2026-12-20_emergency-notice.pdf",
                notice_received_date="2026-12-20",
                new_deadline_stated=None,
                date_certain_given=False,
                added_on="2026-12-20",
            ),
        )
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-21")
        self.assertEqual(view["status"], "deemed_denied")
        self.assertEqual(view["deemed_denial_date"], "2026-12-10")
        self.assertTrue(view["deadline_suspended"])

    def test_earliest_possible_challenge_survives_resume_and_later_denial(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="emergency_suspension",
                reason_category="other",
                stated_reason="Declared emergency.",
                notice_file_ref="2026-12-28_emergency-notice.pdf",
                notice_received_date="2026-12-28",
                new_deadline_stated=None,
                date_certain_given=False,
                added_on="2026-12-28",
            ),
        )
        active = opra_extensions.derive_extension_view(log, as_of="2026-12-29")
        expected = (_dt.date.fromisoformat(active["current_deadline"]) + _dt.timedelta(days=45)).isoformat()
        self.assertEqual(active["earliest_possible_challenge_deadline"], expected)
        log = opra_extensions.record_suspension_end(
            log,
            "2027-01-08",
            notice_file_ref="2027-01-04_suspension-end.pdf",
            added_by="rose",
            added_on="2027-01-04",
        )
        resumed = opra_extensions.derive_extension_view(log, as_of="2027-01-05")
        self.assertEqual(resumed["earliest_possible_challenge_deadline"], expected)
        log = opra_extensions.record_express_denial(
            log,
            "2027-01-06",
            notice_file_ref="2027-01-06_denial-letter.pdf",
            added_by="rose",
            added_on="2027-01-06",
        )
        later = opra_extensions.derive_extension_view(log, as_of="2027-01-06")
        self.assertEqual(later["earliest_possible_challenge_deadline"], expected)
        self.assertEqual(later["status"], "denied")

    def test_commercial_day_8_to_14_notice_with_and_without_period_notice(self) -> None:
        def build(with_period_notice: bool):
            log = opra_extensions.new_extension_log(
                "ORQ-26-0001-J",
                _dt.date(2026, 12, 1),
                commercial_purpose=True,
                request=REQUEST,
                added_by="rose",
                added_on="2026-12-01",
            )
            if with_period_notice:
                log = opra_extensions.record_commercial_period_notice(
                    log,
                    "2026-12-08",
                    notice_file_ref="2026-12-08_fourteen-day-notice.pdf",
                    added_by="rose",
                    added_on="2026-12-08",
                )
            return opra_extensions.append_extension(
                log,
                _base_entry(
                    notice_received_date="2026-12-15",
                    new_deadline_stated="2027-01-29",
                    added_on="2026-12-15",
                    notice_file_ref="2026-12-15_extension.pdf",
                ),
            )

        without = opra_extensions.derive_extension_view(build(False), as_of="2026-12-15")
        self.assertEqual(without["current_deadline"], "2027-01-29")
        self.assertEqual(without["status"], "open")
        self.assertIn("commercial_notice_after_7bd", without["review_flags"])
        self.assertIn("fourteen_day_notice_missing_by_day7", without["review_flags"])
        self.assertEqual(without["earliest_possible_challenge_deadline"], "2027-01-24")

        with_notice = opra_extensions.derive_extension_view(build(True), as_of="2026-12-15")
        self.assertEqual(with_notice["current_deadline"], "2027-01-29")
        self.assertEqual(with_notice["status"], "open")
        self.assertIn("commercial_notice_after_7bd", with_notice["review_flags"])
        self.assertNotIn("fourteen_day_notice_missing_by_day7", with_notice["review_flags"])
        self.assertEqual(with_notice["earliest_possible_challenge_deadline"], "2027-02-04")

    def test_daniels_law_review_uses_fourteen_day_window(self) -> None:
        log = opra_extensions.new_extension_log(
            "ORQ-26-0001-J",
            _dt.date(2026, 12, 1),
            daniels_law_review=True,
            request=REQUEST,
            added_by="rose",
            added_on="2026-12-01",
        )
        fourteen = opra_calendar.add_opra_business_days(
            _dt.date(2026, 12, 1), 14, request=REQUEST
        )["deadline_on"]
        self.assertEqual(log["rows"][0]["original_deadline"], fourteen)
        self.assertTrue(log["rows"][0]["fourteen_day_request"])

    def test_met_outcome_requires_response_date(self) -> None:
        log = self._log()
        with self.assertRaisesRegex(opra_extensions.OpraExtensionLogError, "response_date"):
            opra_extensions.record_agency_outcome(
                log,
                0,
                True,
                added_by="rose",
                added_on="2026-12-29",
                notice_file_ref=RESPONSE_REF,
            )

    def test_alert_view_requires_as_of(self) -> None:
        log = self._log()
        with self.assertRaisesRegex(opra_extensions.OpraExtensionLogError, "as_of"):
            opra_extensions.alert_deadline_view(log, None)
        view = opra_extensions.alert_deadline_view(log, "2026-12-18")
        self.assertNotIn("as_of_missing", view["review_flags"])

    def test_orphaned_suspension_end_is_ignored_and_flagged(self) -> None:
        log = self._log()
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="emergency_suspension",
                reason_category="other",
                stated_reason="Declared emergency.",
                notice_file_ref="2026-12-28_emergency-notice.pdf",
                notice_received_date="2026-12-28",
                new_deadline_stated=None,
                date_certain_given=False,
                added_on="2026-12-28",
            ),
        )
        log = opra_extensions.record_suspension_end(
            log,
            "2027-01-08",
            notice_file_ref="2027-01-04_suspension-end.pdf",
            added_by="rose",
            added_on="2027-01-04",
        )
        log = opra_extensions.append_extension(
            log,
            _base_entry(
                extension_type="circumstances",
                stated_reason="Correction removes the suspension.",
                corrects_seq=1,
                notice_received_date="2026-12-22",
                new_deadline_stated="2027-01-08",
                notice_file_ref="2026-12-22_correction.pdf",
            ),
        )
        view = opra_extensions.derive_extension_view(log, as_of="2026-12-29")
        self.assertIn("orphaned_suspension_end", view["review_flags"])
        self.assertEqual(view["current_deadline"], "2027-01-08")

    def test_closure_and_emergency_logic_unaffected(self) -> None:
        before = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)
        log = self._log()
        opra_extensions.append_extension(log, _base_entry())
        after = opra_calendar.add_opra_business_days(RECEIVED, 7, request=REQUEST)
        self.assertEqual(before, after)
        self.assertEqual(after["deadline_on"], "2026-12-30")


if __name__ == "__main__":
    unittest.main()
