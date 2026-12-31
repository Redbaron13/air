"""Retention register enforcement. Draft register 1.0-draft.7 refuses every deletion."""
import contextlib
import hashlib
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import controls
import deletion
from engine import db, init


REPO = Path(__file__).resolve().parents[1]
MASTER = REPO / "config" / "retention-register.json"
PIN = REPO / "config" / "retention-register.pin.json"


class RetentionRegister(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base / "state"
        env = patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("AIRFILE_")}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        init(self.root)

    def _member(self, name, text, record_class, trigger_date="2010-01-01", **extra):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        item = {
            "path": str(path),
            "sha256": hashlib.sha256(text.encode()).hexdigest(),
            "record_class": record_class,
            "trigger_date": trigger_date,
        }
        item.update(extra)
        return item

    def _evidence(self, item):
        return {item["sha256"]: {"backup_sha256": item["sha256"], "readback_sha256": item["sha256"], "offsite": True}}

    def _approvals(self):
        votes = {name: "approve" for name in deletion.APPROVERS}
        votes["roK"] = "approve"
        return votes

    def _fixture_register(self, **class_overrides):
        classes = {
            "scratch_workdir": {
                "legal_hold": False,
                "disposable": True,
                "share": "W_WorkDir/",
                "trigger_event": "later_of_working_copy_created_and_checkin_verified",
                "hold_days": 90,
                "disposition": "destroy",
                "approval_tier": "scratch",
            },
            "bam_bookkeeping": {
                "legal_hold": False,
                "disposable": True,
                "share": "B_BAM/",
                "paths": ["B_BAM/"],
                "trigger_event": "return_for_tax_year_filed",
                "hold_years": 7,
                "disposition": "destroy",
                "approval_tier": "permanent",
            },
            "bam_raw_original_media": {
                "legal_hold": False,
                "disposable": True,
                "share": "G_OriginalMedia/",
                "trigger_event": "none",
                "hold": "permanent",
                "disposition": "permanent",
                "approval_tier": "permanent",
            },
            "bam_corporate_formation": {
                "legal_hold": False,
                "disposable": True,
                "share": "B_BAM/",
                "trigger_event": "none",
                "hold": "permanent",
                "hold_years": None,
                "disposition": "permanent",
                "approval_tier": "permanent",
            },
            "bam_tax_nj_business": {
                "legal_hold": False,
                "disposable": True,
                "share": "B_BAM/",
                "trigger_event": "nj_return_filed",
                "hold_years": 7,
                "disposition": "destroy",
                "approval_tier": "permanent",
                "permanent_for": "Filed NJ returns themselves",
            },
            "bam_insurance_claims": {
                "legal_hold": False,
                "disposable": True,
                "share": "B_BAM/",
                "trigger_event": "claim_closed_including_any_suit_and_all_appeals",
                "hold_years": 7,
                "disposition": "transfer_to_A_Archives",
                "approval_tier": "permanent",
            },
            "bam_client_cois": {
                "legal_hold": False,
                "disposable": True,
                "share": "B_BAM/",
                "trigger_event": "job_closed",
                "hold_years": 7,
                "disposition": "transfer_to_A_Archives",
                "approval_tier": "permanent",
                "conditional": {
                    "if": "tied to an incident, claim or suit",
                    "follow_class": "bam_insurance_claims",
                },
            },
            "litigation_other_matters": {
                "legal_hold": False,
                "disposable": True,
                "share": "K_Personal/",
                "trigger_event": "matter_finally_resolved_all_appeals_ended",
                "hold_years": 7,
                "disposition": "transfer_to_A_Archives",
                "approval_tier": "permanent",
                "permanent_subset": {
                    "document_types": ["complaint", "answer", "pleading"],
                    "kevin_designated_files": True,
                    "refuse_if_document_type_unknown": True,
                    "disposition": "permanent",
                },
            },
            "litigation_repository": {
                "legal_hold": False,
                "disposable": True,
                "share": "K_Personal/",
                "trigger_event": "kevin_marked_obsolete_or_outdated",
                "hold": "permanent_unless_kevin_marks_obsolete_or_outdated",
                "hold_years": 4,
                "disposition": "destroy",
                "approval_tier": "permanent",
                "after_hold": "add_to_removal_queue",
                "auto_delete": False,
                "inherit_source_retention": True,
            },
            "litigation_beacham_v_baron": {
                "legal_hold": True,
                "disposable": True,
                "share": "K_Personal/",
                "trigger_event": "matter_finally_resolved_all_appeals_ended",
                "hold_years": 7,
                "disposition": "permanent",
                "approval_tier": "permanent",
            },
            "bam_client_download_links": {
                "legal_hold": False,
                "disposable": True,
                "share": "T_Transfer/client-links/<job_id>/",
                "paths": ["M_Medialibrary/current/<job_id>/deliveries/"],
                "trigger_event": "link_expired",
                "hold_days": 0,
                "disposition": "destroy",
                "approval_tier": "scratch",
            },
            "bam_deliverable_renditions": {
                "legal_hold": False,
                "disposable": True,
                "share": "M_Medialibrary/",
                "paths": ["M_Medialibrary/current/<job_id>/"],
                "hold_years": None,
                "disposition": "permanent",
                "approval_tier": "permanent",
            },
        }
        classes.update(class_overrides)
        return {
            "version": "test-fixture",
            "status": "test",
            "retention_owner": "roK",
            "permanent_destruction_approvers": list(deletion.APPROVERS),
            "classes": classes,
            "buffer_years": 1,
        }

    def _install_fixture(self, register=None):
        register = register or self._fixture_register()
        path = self.base / "fixture-register.json"
        raw = (json.dumps(register, indent=2) + "\n").encode()
        path.write_bytes(raw)
        digest = hashlib.sha256(raw).hexdigest()
        stacked = contextlib.ExitStack()
        stacked.enter_context(patch.object(deletion, "REGISTER_PATH", path))
        stacked.enter_context(patch.object(deletion, "PINNED_REGISTER_SHA256", digest))
        self.addCleanup(stacked.close)
        return path, digest

    def test_master_register_matches_pin_and_schema_and_is_not_disposable(self):
        raw = MASTER.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        pin = json.loads(PIN.read_text())
        self.assertEqual(digest, pin["sha256"])
        self.assertEqual(digest, deletion.PINNED_REGISTER_SHA256)
        register = json.loads(raw)
        self.assertEqual(register["version"], "1.0-draft.7")
        self.assertEqual(len(register["classes"]), 41)
        self.assertTrue(register["classes"])
        for name, entry in register["classes"].items():
            self.assertIs(entry["disposable"], False, name)
        self.assertIn("litigation_repository", register["classes"])
        self.assertEqual(
            register["classes"]["litigation_repository"]["hold"],
            "permanent_unless_kevin_marks_obsolete_or_outdated",
        )
        for name in ("bam_insurance_claims", "litigation_beacham_v_baron", "litigation_other_matters"):
            self.assertEqual(register["classes"][name]["hold_years"], 7, name)
            self.assertNotIn("buffer_years", register["classes"][name], name)
            self.assertIsInstance(register["classes"][name]["decision"], dict, name)
        self.assertEqual(register["classes"]["opra_requests"]["hold"], "kevin_choice")
        self.assertEqual(register["classes"]["backup_copybackups"]["hold"], "rotation_not_set_rex_to_confirm")
        self.assertEqual(register["classes"]["backup_copybackups"]["rotation_proposed"]["yearly_years"], 10)
        self.assertEqual(register["after_appeals_default"]["years"], 7)
        self.assertIn("scope", register["buffer"])
        schema = json.loads((REPO / "config" / "retention-register.schema.json").read_text())
        self.assertEqual(schema["title"], "AIR retention register")
        self.assertIn("after_appeals_default", schema["properties"])
        self.assertIn("scope", schema["properties"]["buffer"]["properties"])
        deletion._validate_register(register)

    def test_shipped_register_refuses_every_class(self):
        register = json.loads(MASTER.read_text())
        for name in register["classes"]:
            item = self._member(f"{name}.txt", name, name, trigger_date="2000-01-01")
            with self.assertRaisesRegex(ValueError, "not disposable|legal hold|permanent|hold|retention|metadata"):
                controls.act(self.root, {
                    "action": "retire",
                    "files": [item],
                    "evidence": self._evidence(item),
                    "kind": register["classes"][name]["approval_tier"],
                    "approvals": self._approvals(),
                })
            self.assertTrue(Path(item["path"]).exists(), name)

    def test_request_register_is_ignored(self):
        item = self._member("scratch.txt", "scratch", "scratch_workdir")
        fake = self._fixture_register()
        with self.assertRaisesRegex(ValueError, "not disposable"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "scratch",
                "retention_register": fake,
            })
        self.assertTrue(Path(item["path"]).exists())

    def test_hash_mismatch_is_refused(self):
        path, _digest = self._install_fixture()
        path.write_bytes(path.read_bytes() + b" ")
        item = self._member("W_WorkDir/old.txt", "old", "scratch_workdir", trigger_date="2010-01-01")
        with self.assertRaisesRegex(ValueError, "hash"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "scratch",
            })
        self.assertTrue(Path(item["path"]).exists())

    def test_missing_register_file_is_refused(self):
        missing = self.base / "missing-register.json"
        with patch.object(deletion, "REGISTER_PATH", missing):
            item = self._member("gone.txt", "gone", "scratch_workdir")
            with self.assertRaisesRegex(ValueError, "retention register"):
                controls.act(self.root, {
                    "action": "retire",
                    "files": [item],
                    "evidence": self._evidence(item),
                    "kind": "scratch",
                })

    def test_missing_record_class_or_trigger_date_is_refused(self):
        self._install_fixture()
        item = self._member("W_WorkDir/a.txt", "a", "scratch_workdir")
        no_class = dict(item)
        no_class.pop("record_class")
        with self.assertRaisesRegex(ValueError, "record class"):
            controls.act(self.root, {"action": "retire", "files": [no_class], "evidence": self._evidence(item), "kind": "scratch"})
        no_date = dict(item)
        no_date.pop("trigger_date")
        with self.assertRaisesRegex(ValueError, "trigger_date"):
            controls.act(self.root, {"action": "retire", "files": [no_date], "evidence": self._evidence(item), "kind": "scratch"})
        bad_date = dict(item, trigger_date="01/01/2010")
        with self.assertRaisesRegex(ValueError, "trigger_date"):
            controls.act(self.root, {"action": "retire", "files": [bad_date], "evidence": self._evidence(item), "kind": "scratch"})

    def test_hold_not_yet_expired_is_refused_and_later_trigger_stays_held(self):
        self._install_fixture()
        today = date.fromisoformat(deletion._today())
        expired_trigger = date(today.year - 8, today.month, min(today.day, 28)).isoformat()
        recent_trigger = date(today.year - 1, today.month, min(today.day, 28)).isoformat()
        expired = self._member("B_BAM/old-books.txt", "old-books", "bam_bookkeeping", trigger_date=expired_trigger)
        recent = self._member("B_BAM/new-books.txt", "new-books", "bam_bookkeeping", trigger_date=recent_trigger)
        result = controls.act(self.root, {
            "action": "retire",
            "files": [expired],
            "evidence": self._evidence(expired),
            "kind": "permanent",
            "approvals": self._approvals(),
        })
        self.assertEqual(result["path"], "verified-backup")
        self.assertFalse(Path(expired["path"]).exists())
        with self.assertRaisesRegex(ValueError, "retention"):
            controls.act(self.root, {
                "action": "retire",
                "files": [recent],
                "evidence": self._evidence(recent),
                "kind": "permanent",
                "approvals": self._approvals(),
            })
        self.assertTrue(Path(recent["path"]).exists())

    def test_permanent_and_string_holds_are_always_refused(self):
        self._install_fixture()
        permanent = self._member("G_OriginalMedia/raw.dng", "raw", "bam_raw_original_media", trigger_date="2000-01-01")
        with self.assertRaisesRegex(ValueError, "permanent|hold|computable"):
            controls.act(self.root, {
                "action": "retire",
                "files": [permanent],
                "evidence": self._evidence(permanent),
                "kind": "permanent",
                "approvals": self._approvals(),
            })
        formation = self._member("B_BAM/ein.txt", "ein", "bam_corporate_formation", trigger_date="2000-01-01")
        with self.assertRaisesRegex(ValueError, "permanent|hold|computable|null"):
            controls.act(self.root, {
                "action": "retire",
                "files": [formation],
                "evidence": self._evidence(formation),
                "kind": "permanent",
                "approvals": self._approvals(),
            })

    def test_filed_nj_return_under_permanent_for_is_refused(self):
        self._install_fixture()
        item = self._member(
            "B_BAM/nj-return.txt", "nj-return", "bam_tax_nj_business",
            trigger_date="2000-01-01", filed_return=True,
        )
        with self.assertRaisesRegex(ValueError, "permanent"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "permanent",
                "approvals": self._approvals(),
            })

    def test_item_level_legal_hold_is_refused(self):
        self._install_fixture()
        item = self._member(
            "B_BAM/held-books.txt", "held-books", "bam_bookkeeping",
            trigger_date="2000-01-01", legal_hold=True,
        )
        with self.assertRaisesRegex(ValueError, "legal hold"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "permanent",
                "approvals": self._approvals(),
            })

    def test_beacham_class_is_refused_while_on_legal_hold(self):
        self._install_fixture()
        item = self._member(
            "K_Personal/matter.txt", "matter", "litigation_beacham_v_baron",
            trigger_date="2000-01-01",
        )
        with self.assertRaisesRegex(ValueError, "legal hold"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "permanent",
                "approvals": self._approvals(),
            })

    def test_former_misspelled_litigation_key_is_unknown(self):
        self._install_fixture()
        item = self._member(
            "K_Personal/old-key.txt", "old-key", "litigation_beecham_v_baron",
            trigger_date="2000-01-01",
        )
        with self.assertRaisesRegex(ValueError, "missing from the retention register"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "permanent",
                "approvals": self._approvals(),
            })

    def _years_ago(self, today, years):
        try:
            return today.replace(year=today.year - years)
        except ValueError:
            return today.replace(year=today.year - years, month=2, day=28)

    def test_litigation_seven_year_boundary_uses_shipped_class_values(self):
        shipped = json.loads(MASTER.read_text())
        for name in ("bam_insurance_claims", "litigation_beacham_v_baron", "litigation_other_matters"):
            self.assertEqual(shipped["classes"][name]["hold_years"], 7, name)
            self.assertNotIn("buffer_years", shipped["classes"][name], name)
        fixture = self._fixture_register()
        fixture["buffer_years"] = shipped["buffer_years"]
        fixture["buffer"] = shipped["buffer"]
        for name in ("bam_insurance_claims", "litigation_beacham_v_baron", "litigation_other_matters"):
            fixture["classes"][name]["hold_years"] = shipped["classes"][name]["hold_years"]
            fixture["classes"][name].pop("buffer_years", None)
        self._install_fixture(fixture)
        self.assertEqual(fixture["buffer_years"], 1)
        self.assertEqual(fixture["buffer"]["years"], 1)
        register = deletion._retention_register()
        today = date.fromisoformat(deletion._today())
        seventh = self._years_ago(today, 7)
        cases = (
            ("one-year-plus-day", (self._years_ago(today, 1) - timedelta(days=1)).isoformat(), True),
            ("seventh-anniversary", seventh.isoformat(), True),
            ("day-after-seventh", (seventh - timedelta(days=1)).isoformat(), False),
        )
        with contextlib.closing(db(self.root)) as c, c:
            for label, trigger, refused in cases:
                item = self._member(f"K_Personal/{label}.txt", label, "litigation_other_matters", trigger_date=trigger)
                deletion.put_record_metadata(c, {
                    "path": item["path"], "sha256": item["sha256"],
                    "record_class": "litigation_other_matters", "document_type": "correspondence",
                })
                if refused:
                    with self.assertRaisesRegex(ValueError, "retention"):
                        deletion._check_retention([item], register, c)
                else:
                    tiers = deletion._check_retention([item], register, c)
                    self.assertEqual(tiers, ["permanent"])
                    retain_until = deletion._item_retain_until(item, register["classes"]["litigation_other_matters"], register["classes"])
                    eight = deletion._add_years(date.fromisoformat(trigger), 8)
                    self.assertLess(retain_until, eight)
                    self.assertEqual(retain_until, deletion._add_years(date.fromisoformat(trigger), 7))

    def test_per_row_buffer_years_is_refused(self):
        fixture = self._fixture_register()
        fixture["classes"]["litigation_other_matters"]["buffer_years"] = 1
        self._install_fixture(fixture)
        item = self._member("K_Personal/buffered.txt", "buffered", "litigation_other_matters", trigger_date="2000-01-01")
        with self.assertRaisesRegex(ValueError, "hold_years must be the full period"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "permanent",
                "approvals": self._approvals(),
            })
        self.assertTrue(Path(item["path"]).exists())
        shipped = json.loads(MASTER.read_text())
        deletion._validate_register(shipped)

    def test_coi_tied_to_claim_uses_later_of_two_dates(self):
        self._install_fixture()
        today = date.fromisoformat(deletion._today())
        job_closed = date(today.year - 8, today.month, min(today.day, 28)).isoformat()
        claim_closed = today.isoformat()
        item = self._member(
            "B_BAM/coi.txt", "coi", "bam_client_cois",
            trigger_date=job_closed, tied_to_claim=True, claim_trigger_date=claim_closed,
        )
        with self.assertRaisesRegex(ValueError, "retention"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "permanent",
                "approvals": self._approvals(),
            })

    def test_scratch_kind_on_permanent_class_is_refused(self):
        self._install_fixture()
        item = self._member("B_BAM/books.txt", "books", "bam_bookkeeping", trigger_date="2000-01-01")
        with self.assertRaisesRegex(ValueError, "kind|tier|scratch"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "scratch",
            })

    def test_scratch_path_overlapping_permanent_class_is_refused(self):
        self._install_fixture()
        item = self._member(
            "M_Medialibrary/current/job-1/deliveries/link-copy.txt",
            "link-copy",
            "bam_client_download_links",
            trigger_date="2000-01-01",
        )
        with self.assertRaisesRegex(ValueError, "overlap|stricter"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "scratch",
            })

    def test_class_retain_until_and_request_retain_until_are_ignored(self):
        register = self._fixture_register()
        register["classes"]["bam_bookkeeping"]["retain_until"] = "1990-01-01"
        self._install_fixture(register)
        today = date.fromisoformat(deletion._today())
        recent = date(today.year - 1, today.month, min(today.day, 28)).isoformat()
        item = self._member(
            "B_BAM/ignore-until.txt", "ignore-until", "bam_bookkeeping",
            trigger_date=recent, retain_until="1990-01-01",
        )
        with self.assertRaisesRegex(ValueError, "retention"):
            controls.act(self.root, {
                "action": "retire",
                "files": [item],
                "evidence": self._evidence(item),
                "kind": "permanent",
                "approvals": self._approvals(),
                "retain_until": "1990-01-01",
            })

    def test_feb_29_hold_rolls_to_feb_28(self):
        self.assertEqual(deletion._add_years(date(2016, 2, 29), 1), date(2017, 2, 28))
        self.assertEqual(deletion._add_years(date(2016, 2, 29), 4), date(2020, 2, 29))

    def _store(self, item, **meta):
        with contextlib.closing(db(self.root)) as c, c:
            deletion.put_record_metadata(c, {"path": item["path"], "sha256": item["sha256"], **meta})

    def _kevin_session(self):
        env = {k: v for k, v in os.environ.items() if k not in deletion.BOT_ENV}
        stacked = contextlib.ExitStack()
        stacked.enter_context(patch.dict(os.environ, env, clear=True))
        stacked.enter_context(patch("deletion.getpass.getuser", return_value="bamadmin"))
        try:
            import pwd
        except ImportError:
            pwd = None
        if pwd is not None:
            stacked.enter_context(patch.object(pwd, "getpwuid", side_effect=lambda _u: type("P", (), {"pw_name": "bamadmin"})()))
        return stacked

    def test_litigation_permanent_subset_and_unknown_types_are_refused(self):
        self._install_fixture()
        old = "2000-01-01"
        complaint = self._member("K_Personal/complaint.txt", "complaint", "litigation_other_matters", trigger_date=old)
        self._store(complaint, record_class="litigation_other_matters", document_type="complaint")
        with self.assertRaisesRegex(ValueError, "permanent|Complaint|pleading"):
            controls.act(self.root, {"action": "retire", "files": [complaint], "evidence": self._evidence(complaint), "kind": "permanent", "approvals": self._approvals()})
        missing = self._member("K_Personal/missing-type.txt", "missing-type", "litigation_other_matters", trigger_date=old)
        with self.assertRaisesRegex(ValueError, "metadata|missing"):
            controls.act(self.root, {"action": "retire", "files": [missing], "evidence": self._evidence(missing), "kind": "permanent", "approvals": self._approvals()})
        unknown = self._member("K_Personal/unknown-type.txt", "unknown-type", "litigation_other_matters", trigger_date=old)
        self._store(unknown, record_class="litigation_other_matters", document_type="mystery_filing")
        with self.assertRaisesRegex(ValueError, "unknown"):
            controls.act(self.root, {"action": "retire", "files": [unknown], "evidence": self._evidence(unknown), "kind": "permanent", "approvals": self._approvals()})
        designated = self._member("K_Personal/designated.txt", "designated", "litigation_other_matters", trigger_date=old)
        self._store(designated, record_class="litigation_other_matters", document_type="correspondence")
        with self._kevin_session():
            controls.act(self.root, {"action": "retention-keep-forever", "path": designated["path"], "sha256": designated["sha256"], "interactive": True})
        with self.assertRaisesRegex(ValueError, "permanent|Kevin|keep_forever"):
            controls.act(self.root, {"action": "retire", "files": [designated], "evidence": self._evidence(designated), "kind": "permanent", "approvals": self._approvals()})
        known = self._member("K_Personal/letter.txt", "letter", "litigation_other_matters", trigger_date=old)
        self._store(known, record_class="litigation_other_matters", document_type="correspondence")
        result = controls.act(self.root, {"action": "retire", "files": [known], "evidence": self._evidence(known), "kind": "permanent", "approvals": self._approvals()})
        self.assertEqual(result["path"], "verified-backup")

    def test_request_document_type_disagreement_and_class_mismatch_are_refused(self):
        self._install_fixture()
        item = self._member("K_Personal/relabel.txt", "relabel", "litigation_other_matters", trigger_date="2000-01-01", document_type="correspondence")
        self._store(item, record_class="litigation_other_matters", document_type="complaint")
        with self.assertRaisesRegex(ValueError, "disagrees"):
            controls.act(self.root, {"action": "retire", "files": [item], "evidence": self._evidence(item), "kind": "permanent", "approvals": self._approvals()})
        other = self._member("K_Personal/wrong-class.txt", "wrong-class", "bam_bookkeeping", trigger_date="2000-01-01")
        self._store(other, record_class="litigation_other_matters", document_type="complaint")
        with self.assertRaisesRegex(ValueError, "disagrees|class"):
            controls.act(self.root, {"action": "retire", "files": [other], "evidence": self._evidence(other), "kind": "permanent", "approvals": self._approvals()})

    def test_repository_mark_queue_unmark_and_kevin_gate(self):
        self._install_fixture()
        source = self._member("K_Personal/source-letter.txt", "source-letter", "litigation_other_matters", trigger_date="2000-01-01")
        item = self._member("K_Personal/repo-copy.txt", "repo-copy", "litigation_repository", trigger_date="2000-01-01")
        self._store(source, record_class="litigation_other_matters", document_type="correspondence")
        self._store(
            item, record_class="litigation_repository", document_type="correspondence",
            source_record_class="litigation_other_matters", source_trigger_date="2000-01-01",
            source_document_type="correspondence", source_path=source["path"], source_sha256=source["sha256"],
        )
        with self.assertRaisesRegex(ValueError, "permanent|obsolete"):
            controls.act(self.root, {"action": "retire", "files": [item], "evidence": self._evidence(item), "kind": "permanent", "approvals": self._approvals()})
        with self.assertRaisesRegex(ValueError, "bamadmin|interactive|bots"):
            controls.act(self.root, {"action": "retention-mark-obsolete", "path": item["path"], "sha256": item["sha256"], "obsolete_status": "obsolete", "interactive": True})
        with self._kevin_session():
            marked = controls.act(self.root, {
                "action": "retention-mark-obsolete", "path": item["path"], "sha256": item["sha256"],
                "obsolete_status": "obsolete", "interactive": True, "marked_date": "1999-01-01", "marked_by": "Rose",
            })
        self.assertEqual(marked["marked_by"], "Kevin")
        self.assertEqual(marked["marked_date"], deletion._today())
        with self.assertRaisesRegex(ValueError, "retention"):
            controls.act(self.root, {"action": "retire", "files": [item], "evidence": self._evidence(item), "kind": "permanent", "approvals": self._approvals()})
        with contextlib.closing(db(self.root)) as c:
            self.assertEqual(deletion.removal_queue(c), [])
            c.execute("UPDATE retention_record_meta SET marked_date=? WHERE path=?", ("2000-01-01", item["path"]))
            queued = deletion.removal_queue(c)
        self.assertEqual(len(queued), 1)
        self.assertFalse(queued[0]["auto_delete"])
        self.assertTrue(Path(item["path"]).exists())
        with self._kevin_session():
            controls.act(self.root, {"action": "retention-unmark-obsolete", "path": item["path"], "sha256": item["sha256"], "interactive": True})
        with self.assertRaisesRegex(ValueError, "permanent|obsolete"):
            controls.act(self.root, {"action": "retire", "files": [item], "evidence": self._evidence(item), "kind": "permanent", "approvals": self._approvals()})
        with contextlib.closing(db(self.root)) as c:
            self.assertEqual(deletion.removal_queue(c), [])
            with self.assertRaisesRegex(Exception, "immutable"):
                c.execute("DELETE FROM retention_mark_log")

    def test_repository_source_hold_period_permanent_and_unknown_are_refused(self):
        self._install_fixture()
        today = date.fromisoformat(deletion._today())
        recent = today.isoformat()
        cases = (
            ("held-source", {"source_record_class": "litigation_beacham_v_baron", "source_trigger_date": "2000-01-01", "source_document_type": "correspondence"}, "legal hold|permanent"),
            ("recent-source", {"source_record_class": "litigation_other_matters", "source_trigger_date": recent, "source_document_type": "correspondence"}, "retention|period"),
            ("permanent-source", {"source_record_class": "litigation_other_matters", "source_trigger_date": "2000-01-01", "source_document_type": "complaint"}, "permanent"),
            ("unknown-source", {"source_record_class": "", "source_trigger_date": "", "source_document_type": ""}, "unknown"),
            ("repo-source", {"source_record_class": "litigation_repository", "source_trigger_date": "2000-01-01", "source_document_type": "correspondence"}, "litigation_repository|permanent"),
        )
        for label, source, pattern in cases:
            item = self._member(f"K_Personal/{label}.txt", label, "litigation_repository", trigger_date="2000-01-01")
            self._store(item, record_class="litigation_repository", document_type="correspondence", **source)
            with self._kevin_session():
                controls.act(self.root, {"action": "retention-mark-obsolete", "path": item["path"], "sha256": item["sha256"], "obsolete_status": "outdated", "interactive": True})
            with contextlib.closing(db(self.root)) as c, c:
                c.execute("UPDATE retention_record_meta SET marked_date=? WHERE path=?", ("2000-01-01", item["path"]))
            with self.assertRaisesRegex(ValueError, pattern):
                controls.act(self.root, {"action": "retire", "files": [item], "evidence": self._evidence(item), "kind": "permanent", "approvals": self._approvals()})

    def test_filed_nj_return_check_still_refuses(self):
        self._install_fixture()
        item = self._member("B_BAM/nj-return-again.txt", "nj-return-again", "bam_tax_nj_business", trigger_date="2000-01-01", filed_return=True)
        with self.assertRaisesRegex(ValueError, "permanent"):
            controls.act(self.root, {"action": "retire", "files": [item], "evidence": self._evidence(item), "kind": "permanent", "approvals": self._approvals()})

    def test_stored_keep_forever_and_legal_hold_refuse_every_class_and_queue(self):
        self._install_fixture()
        books = self._member("B_BAM/held-books.txt", "held-books", "bam_bookkeeping", trigger_date="2000-01-01")
        self._store(books, record_class="bam_bookkeeping", document_type="invoice", legal_hold=True)
        with self.assertRaisesRegex(ValueError, "legal_hold|keep_forever"):
            controls.act(self.root, {"action": "retire", "files": [books], "evidence": self._evidence(books), "kind": "permanent", "approvals": self._approvals()})
        repo = self._member("K_Personal/held-repo.txt", "held-repo", "litigation_repository", trigger_date="2000-01-01")
        self._store(
            repo, record_class="litigation_repository", document_type="correspondence",
            source_record_class="litigation_other_matters", source_trigger_date="2000-01-01",
            source_document_type="correspondence",
        )
        with self._kevin_session():
            controls.act(self.root, {"action": "retention-keep-forever", "path": repo["path"], "sha256": repo["sha256"], "interactive": True})
            controls.act(self.root, {"action": "retention-mark-obsolete", "path": repo["path"], "sha256": repo["sha256"], "obsolete_status": "obsolete", "interactive": True})
        with contextlib.closing(db(self.root)) as c, c:
            c.execute("UPDATE retention_record_meta SET marked_date=? WHERE path=?", ("2000-01-01", repo["path"]))
            self.assertEqual(deletion.removal_queue(c), [])
        with self.assertRaisesRegex(ValueError, "legal_hold|keep_forever"):
            controls.act(self.root, {"action": "retire", "files": [repo], "evidence": self._evidence(repo), "kind": "permanent", "approvals": self._approvals()})

    def test_same_hash_repository_pair_and_source_lock(self):
        self._install_fixture()
        source = self._member("K_Personal/pair-source.txt", "same-bytes", "litigation_other_matters", trigger_date="2000-01-01")
        repo_path = self.root / "K_Personal/pair-repo.txt"
        repo_path.parent.mkdir(parents=True, exist_ok=True)
        repo_path.write_text("same-bytes")
        repo = {"path": str(repo_path), "sha256": source["sha256"], "record_class": "litigation_repository", "trigger_date": "2000-01-01"}
        self._store(source, record_class="litigation_other_matters", document_type="correspondence")
        self._store(
            repo, record_class="litigation_repository", document_type="correspondence",
            source_record_class="litigation_other_matters", source_trigger_date="2000-01-01",
            source_document_type="correspondence", source_path=source["path"], source_sha256=source["sha256"],
        )
        with self.assertRaisesRegex(ValueError, "permanent|obsolete"):
            controls.act(self.root, {"action": "retire", "files": [repo], "evidence": self._evidence(repo), "kind": "permanent", "approvals": self._approvals()})
        with self.assertRaisesRegex(ValueError, "unmarked|repository"):
            controls.act(self.root, {"action": "retire", "files": [source], "evidence": self._evidence(source), "kind": "permanent", "approvals": self._approvals()})
        stray = self._member("K_Personal/pair-stray.txt", "same-bytes", "litigation_other_matters", trigger_date="2000-01-01")
        with self.assertRaisesRegex(ValueError, "unrecorded|disagrees"):
            controls.act(self.root, {"action": "retire", "files": [stray], "evidence": self._evidence(stray), "kind": "permanent", "approvals": self._approvals()})

    def test_put_record_metadata_is_insert_only(self):
        item = self._member("K_Personal/insert-only.txt", "insert-only", "litigation_other_matters")
        with contextlib.closing(db(self.root)) as c, c:
            with self.assertRaisesRegex(ValueError, "record_class"):
                deletion.put_record_metadata(c, {"path": item["path"], "sha256": item["sha256"]})
            deletion.put_record_metadata(c, {
                "path": item["path"], "sha256": item["sha256"],
                "record_class": "litigation_other_matters", "document_type": "correspondence",
                "obsolete_status": "obsolete", "marked_by": "Kevin", "marked_date": "2000-01-01",
            })
            row = c.execute("SELECT obsolete_status, marked_by FROM retention_record_meta WHERE sha256=?", (item["sha256"],)).fetchone()
            self.assertIsNone(row["obsolete_status"])
            self.assertIsNone(row["marked_by"])
            with self.assertRaisesRegex(ValueError, "insert-only"):
                deletion.put_record_metadata(c, {
                    "path": item["path"], "sha256": item["sha256"],
                    "record_class": "litigation_repository", "document_type": "correspondence",
                })
            deletion.put_record_metadata(c, {
                "path": item["path"], "sha256": item["sha256"],
                "record_class": "litigation_other_matters", "document_type": "correspondence",
                "legal_hold": True,
            })
            held = c.execute("SELECT legal_hold FROM retention_record_meta WHERE sha256=?", (item["sha256"],)).fetchone()
            self.assertEqual(held["legal_hold"], 1)

    def test_mark_requires_exact_repository_row_and_refuses_remark(self):
        self._install_fixture()
        source = self._member("K_Personal/mark-source.txt", "mark-source", "litigation_other_matters", trigger_date="2000-01-01")
        repo = self._member("K_Personal/mark-repo.txt", "mark-repo", "litigation_repository", trigger_date="2000-01-01")
        self._store(source, record_class="litigation_other_matters", document_type="correspondence")
        self._store(repo, record_class="litigation_repository", document_type="correspondence", source_record_class="litigation_other_matters", source_trigger_date="2000-01-01", source_document_type="correspondence")
        with self._kevin_session():
            with self.assertRaisesRegex(ValueError, "litigation_repository"):
                controls.act(self.root, {"action": "retention-mark-obsolete", "path": source["path"], "sha256": source["sha256"], "obsolete_status": "obsolete", "interactive": True})
            controls.act(self.root, {"action": "retention-mark-obsolete", "path": repo["path"], "sha256": repo["sha256"], "obsolete_status": "obsolete", "interactive": True})
            with self.assertRaisesRegex(ValueError, "already marked|re-mark"):
                controls.act(self.root, {"action": "retention-mark-obsolete", "path": repo["path"], "sha256": repo["sha256"], "obsolete_status": "outdated", "interactive": True})

    def test_linked_source_disagreement_and_unevaluated_source_rules_are_refused(self):
        self._install_fixture()
        source = self._member("K_Personal/disagree-source.txt", "disagree-source", "litigation_other_matters", trigger_date="2000-01-01")
        repo = self._member("K_Personal/disagree-repo.txt", "disagree-repo", "litigation_repository", trigger_date="2000-01-01")
        self._store(source, record_class="litigation_other_matters", document_type="invoice")
        self._store(
            repo, record_class="litigation_repository", document_type="correspondence",
            source_record_class="litigation_other_matters", source_trigger_date="2000-01-01",
            source_document_type="correspondence", source_path=source["path"], source_sha256=source["sha256"],
        )
        with self._kevin_session():
            controls.act(self.root, {"action": "retention-mark-obsolete", "path": repo["path"], "sha256": repo["sha256"], "obsolete_status": "obsolete", "interactive": True})
        with contextlib.closing(db(self.root)) as c, c:
            c.execute("UPDATE retention_record_meta SET marked_date=? WHERE path=?", ("2000-01-01", repo["path"]))
        with self.assertRaisesRegex(ValueError, "disagree"):
            controls.act(self.root, {"action": "retire", "files": [repo], "evidence": self._evidence(repo), "kind": "permanent", "approvals": self._approvals()})
        nj = self._member("K_Personal/nj-repo.txt", "nj-repo", "litigation_repository", trigger_date="2000-01-01")
        self._store(
            nj, record_class="litigation_repository", document_type="correspondence",
            source_record_class="bam_tax_nj_business", source_trigger_date="2000-01-01",
            source_document_type="correspondence",
        )
        with self._kevin_session():
            controls.act(self.root, {"action": "retention-mark-obsolete", "path": nj["path"], "sha256": nj["sha256"], "obsolete_status": "obsolete", "interactive": True})
        with contextlib.closing(db(self.root)) as c, c:
            c.execute("UPDATE retention_record_meta SET marked_date=? WHERE path=?", ("2000-01-01", nj["path"]))
        with self.assertRaisesRegex(ValueError, "permanent_for|conditional"):
            controls.act(self.root, {"action": "retire", "files": [nj], "evidence": self._evidence(nj), "kind": "permanent", "approvals": self._approvals()})

    def test_http_desk_cannot_mark_and_controls_commit_writes(self):
        self._install_fixture()
        repo = self._member("K_Personal/http-repo.txt", "http-repo", "litigation_repository", trigger_date="2000-01-01")
        self._store(repo, record_class="litigation_repository", document_type="correspondence", source_record_class="litigation_other_matters", source_trigger_date="2000-01-01", source_document_type="correspondence")
        with self._kevin_session():
            with self.assertRaisesRegex(ValueError, "HTTP|interactive|bamadmin"):
                controls.act(self.root, {
                    "action": "retention-mark-obsolete", "path": repo["path"], "sha256": repo["sha256"],
                    "obsolete_status": "obsolete", "interactive": True, "via": "http",
                })
            controls.act(self.root, {"action": "retention-mark-obsolete", "path": repo["path"], "sha256": repo["sha256"], "obsolete_status": "obsolete", "interactive": True})
        with contextlib.closing(db(self.root)) as c:
            row = c.execute("SELECT obsolete_status, marked_by FROM retention_record_meta WHERE path=?", (str(Path(repo["path"]).resolve()),)).fetchone()
            self.assertEqual(row["obsolete_status"], "obsolete")
            self.assertEqual(row["marked_by"], "Kevin")
