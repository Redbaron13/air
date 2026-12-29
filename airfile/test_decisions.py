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

    def _member(self, name, text):
        path = self.root / name
        path.write_text(text)
        return {"path": str(path), "sha256": hashlib.sha256(text.encode()).hexdigest()}

    def test_bot_deletion_requires_full_offsite_readback(self):
        item = self._member("keep.txt", "bytes")
        with patch.dict(os.environ, {"AIRFILE_BOT": "1"}):
            with self.assertRaisesRegex(ValueError, "Deletion blocked"):
                controls.act(self.root, {"action": "retire", "files": [item], "caller": "bot"})
            self.assertTrue(Path(item["path"]).exists())
            weak = {item["sha256"]: {"backup_sha256": item["sha256"], "readback_sha256": item["sha256"], "offsite": False}}
            with self.assertRaisesRegex(ValueError, "Deletion blocked"):
                controls.act(self.root, {"action": "retire", "files": [item], "evidence": weak, "caller": "bot"})
            evidence = {item["sha256"]: {"backup_sha256": item["sha256"], "readback_sha256": item["sha256"], "offsite": True}}
            result = controls.act(self.root, {"action": "retire", "files": [item], "evidence": evidence, "caller": "bot"})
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
