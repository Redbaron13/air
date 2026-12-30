"""December 11, 2026 rules. These tests do not activate AIRFILE production cutover."""
import contextlib
import hashlib
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import controls
import deletion
from engine import cycle, db, init, stage


class Decisions(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.root = self.base / "state"
        env = patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("AIRFILE_")}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        init(self.root)

    def test_production_reserve_waits_for_paperless_inventory(self):
        with patch.dict(os.environ, {"AIRFILE_MODE": "production"}):
            with self.assertRaisesRegex(ValueError, "Inventory existing Paperless"):
                controls.act(self.root, {"action": "reserve", "key": "sheet"})
            with contextlib.closing(db(self.root)) as c, c:
                c.execute("INSERT INTO settings VALUES('cutover_inventory','reviewed')")
            doc = controls.act(self.root, {"action": "reserve", "key": "sheet"})["doc"]
        with contextlib.closing(db(self.root)) as c:
            self.assertEqual(c.execute("SELECT status FROM labels WHERE doc=?", (doc,)).fetchone()["status"], "reserved")

    def test_reserved_serial_binds_on_verified_scan_only(self):
        doc = controls.act(self.root, {"action": "reserve", "key": "scan-me"})["doc"]
        with contextlib.closing(db(self.root)) as c:
            asn = c.execute("SELECT asn FROM labels WHERE doc=?", (doc,)).fetchone()["asn"]
        src = self.base / "scan"
        src.mkdir()
        (src / "page.txt").write_text("unscanned page")
        stage(self.root, src, "current", "scanner", "unscanned", doc)
        cycle(self.root)
        with contextlib.closing(db(self.root)) as c:
            self.assertIn("verified scan", c.execute("SELECT value FROM settings WHERE key='last_error'").fetchone()[0])
            self.assertEqual(c.execute("SELECT status FROM labels WHERE doc=?", (doc,)).fetchone()["status"], "reserved")
        (src / "page.txt").write_text("scanned page")
        stage(self.root, src, "current", "scanner", "scanned", barcode=f"ASN{asn}")
        cycle(self.root)
        with contextlib.closing(db(self.root)) as c:
            row = c.execute("SELECT status,first_hash FROM labels WHERE doc=?", (doc,)).fetchone()
        self.assertEqual(row["status"], "bound")
        self.assertEqual(len(row["first_hash"]), 64)

    def _member(self, name, text, record_class="scratch"):
        path = self.root / name
        path.write_text(text)
        return {"path": str(path), "sha256": hashlib.sha256(text.encode()).hexdigest(), "record_class": record_class}

    def _register(self, **overrides):
        register = {
            "classes": {
                "scratch": {"retain_until": None, "legal_hold": False, "disposable": True},
                "records": {"retain_until": "2099-01-01", "legal_hold": False, "disposable": False},
                "held": {"retain_until": None, "legal_hold": True, "disposable": False},
            }
        }
        register.update(overrides)
        return register

    def _approvals(self, **overrides):
        votes = {name: "approve" for name in deletion.APPROVERS}
        votes["roK"] = "approve"
        votes.update(overrides)
        return votes

    def test_bot_deletion_requires_full_offsite_readback(self):
        item = self._member("keep.txt", "bytes")
        gate = {"retention_register": self._register(), "kind": "scratch"}
        with patch.dict(os.environ, {"AIRFILE_BOT": "1"}):
            with self.assertRaisesRegex(ValueError, "Deletion blocked"):
                controls.act(self.root, {"action": "retire", "files": [item], "caller": "bot", **gate})
            self.assertTrue(Path(item["path"]).exists())
            weak = {item["sha256"]: {"backup_sha256": item["sha256"], "readback_sha256": item["sha256"], "offsite": False}}
            with self.assertRaisesRegex(ValueError, "Deletion blocked"):
                controls.act(self.root, {"action": "retire", "files": [item], "evidence": weak, "caller": "bot", **gate})
            evidence = {item["sha256"]: {"backup_sha256": item["sha256"], "readback_sha256": item["sha256"], "offsite": True}}
            result = controls.act(self.root, {"action": "retire", "files": [item], "evidence": evidence, "caller": "bot", **gate})
        self.assertEqual(result["path"], "verified-backup")
        self.assertFalse(Path(item["path"]).exists())

    def test_break_glass_is_kevin_only_and_leaves_an_immutable_audit(self):
        item = self._member("gone.txt", "override")
        digest, _rows = deletion.manifest_digest([item])
        request = {
            "action": "retire",
            "files": [item],
            "acknowledgements": list(deletion.WARNINGS),
            "confirmation": deletion.confirmation_phrase(digest),
            "interactive": True,
            "retention_register": self._register(),
            "kind": "scratch",
        }
        with self.assertRaisesRegex(ValueError, "bamadmin"):
            controls.act(self.root, dict(request))
        self.assertTrue(Path(item["path"]).exists())
        env = {k: v for k, v in os.environ.items() if k not in deletion.BOT_ENV}
        import contextlib as _cl
        try:
            import pwd
        except ImportError:
            pwd = None
        with _cl.ExitStack() as _st:
            _st.enter_context(patch.dict(os.environ, env, clear=True))
            _st.enter_context(patch("deletion.getpass.getuser", return_value="bamadmin"))
            if pwd is not None:
                _st.enter_context(patch.object(pwd, "getpwuid", side_effect=lambda _u: type("P", (), {"pw_name": "bamadmin"})()))
            with self.assertRaisesRegex(ValueError, "warning"):
                controls.act(self.root, dict(request, acknowledgements=list(reversed(deletion.WARNINGS))))
            with self.assertRaisesRegex(ValueError, "manifest-bound"):
                controls.act(self.root, dict(request, confirmation="BREAK-GLASS " + ("0" * 64)))
            with self.assertRaisesRegex(ValueError, "interactive"):
                controls.act(self.root, dict(request, via="http"))
            with patch.dict(os.environ, {"AIRFILE_BOT": "1"}):
                with self.assertRaisesRegex(ValueError, "bots or service accounts"):
                    controls.act(self.root, dict(request))
            with _cl.ExitStack() as _st2:
                _st2.enter_context(patch("deletion.getpass.getuser", return_value="www-data"))
                if pwd is not None:
                    _st2.enter_context(patch.object(pwd, "getpwuid", side_effect=lambda _u: type("P", (), {"pw_name": "www-data"})()))
                with self.assertRaisesRegex(ValueError, "bots or service accounts"):
                    controls.act(self.root, dict(request))
            result = controls.act(self.root, dict(request))
        self.assertEqual(result["path"], "break-glass")
        self.assertEqual(result["manifest_sha256"], digest)
        self.assertFalse(Path(item["path"]).exists())
        with contextlib.closing(db(self.root)) as c:
            row = c.execute("SELECT actor,action,manifest_sha256 FROM deletion_audit").fetchone()
            self.assertEqual((row["actor"], row["action"], row["manifest_sha256"]), ("bamadmin", "break-glass", digest))
            with self.assertRaisesRegex(sqlite3.DatabaseError, "immutable"):
                c.execute("UPDATE deletion_audit SET detail='rewritten'")
            with self.assertRaisesRegex(sqlite3.DatabaseError, "immutable"):
                c.execute("DELETE FROM deletion_audit")

    def test_sop09_refuses_missing_register_hold_retention_and_incomplete_approvals(self):
        item = self._member("archive.txt", "keep-me", record_class="records")
        evidence = {item["sha256"]: {"backup_sha256": item["sha256"], "readback_sha256": item["sha256"], "offsite": True}}
        with self.assertRaisesRegex(ValueError, "retention register"):
            controls.act(self.root, {"action": "retire", "files": [item], "evidence": evidence, "kind": "permanent"})
        self.assertTrue(Path(item["path"]).exists())
        held = self._member("held.txt", "held-bytes", record_class="held")
        held_evidence = {held["sha256"]: {"backup_sha256": held["sha256"], "readback_sha256": held["sha256"], "offsite": True}}
        with self.assertRaisesRegex(ValueError, "legal hold"):
            controls.act(self.root, {
                "action": "retire", "files": [held], "evidence": held_evidence, "kind": "permanent",
                "retention_register": self._register(), "approvals": self._approvals(),
            })
        self.assertTrue(Path(held["path"]).exists())
        with self.assertRaisesRegex(ValueError, "retention"):
            controls.act(self.root, {
                "action": "retire", "files": [item], "evidence": evidence, "kind": "permanent",
                "retention_register": self._register(), "approvals": self._approvals(),
            })
        self.assertTrue(Path(item["path"]).exists())
        scratch = self._member("scratch.txt", "scratch-bytes", record_class="scratch")
        scratch_evidence = {scratch["sha256"]: {"backup_sha256": scratch["sha256"], "readback_sha256": scratch["sha256"], "offsite": True}}
        with self.assertRaisesRegex(ValueError, "approv"):
            controls.act(self.root, {
                "action": "retire", "files": [scratch], "evidence": scratch_evidence, "kind": "permanent",
                "retention_register": self._register(),
            })
        with self.assertRaisesRegex(ValueError, "no-go"):
            controls.act(self.root, {
                "action": "retire", "files": [scratch], "evidence": scratch_evidence, "kind": "permanent",
                "retention_register": self._register(), "approvals": self._approvals(Rose="no-go"),
            })
        missing = self._approvals()
        missing.pop("Hector")
        with self.assertRaisesRegex(ValueError, "approv"):
            controls.act(self.root, {
                "action": "retire", "files": [scratch], "evidence": scratch_evidence, "kind": "permanent",
                "retention_register": self._register(), "approvals": missing,
            })
        self.assertTrue(Path(scratch["path"]).exists())

    def test_sop09_permanent_happy_path_requires_register_approvals_and_hashes(self):
        item = self._member("dispose.txt", "dispose-bytes", record_class="scratch")
        evidence = {item["sha256"]: {"backup_sha256": item["sha256"], "readback_sha256": item["sha256"], "offsite": True}}
        result = controls.act(self.root, {
            "action": "retire",
            "files": [item],
            "evidence": evidence,
            "kind": "permanent",
            "retention_register": self._register(),
            "approvals": self._approvals(),
        })
        self.assertEqual(result["path"], "verified-backup")
        self.assertFalse(Path(item["path"]).exists())
        mismatch = self._member("mismatch.txt", "original", record_class="scratch")
        bad = {mismatch["sha256"]: {"backup_sha256": mismatch["sha256"], "readback_sha256": mismatch["sha256"], "offsite": True}}
        Path(mismatch["path"]).write_text("changed")
        with self.assertRaisesRegex(ValueError, "differ from the retirement manifest"):
            controls.act(self.root, {
                "action": "retire",
                "files": [mismatch],
                "evidence": bad,
                "kind": "permanent",
                "retention_register": self._register(),
                "approvals": self._approvals(),
            })
        self.assertTrue(Path(mismatch["path"]).exists())

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
