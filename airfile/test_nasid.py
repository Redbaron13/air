"""Unit tests for locked NASID & CATID v1.0 (airfile/nasid.py + tools/catid_admin.py)."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parents[1])
_AIRFILE = str(Path(__file__).resolve().parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    from airfile import nasid
except (ImportError, ModuleNotFoundError):
    if _AIRFILE not in sys.path:
        sys.path.insert(0, _AIRFILE)
    import nasid  # type: ignore[no-redef]


class TestNasidAndCatid(unittest.TestCase):
    def test_nasid_format_check_digit_and_bounds(self) -> None:
        nid, uid = nasid.mint_nasid("D", 1)
        self.assertEqual(len(nid), 19)
        self.assertTrue(nid.startswith("N-D-"))
        self.assertTrue(nasid.validate_nasid(nid))
        self.assertEqual(nid[4:10], nasid.tail6_uuid7(uid))
        # Flip last check digit -> rejected
        bad = nid[:-1] + ("0" if nid[-1] != "0" else "1")
        self.assertFalse(nasid.validate_nasid(bad))
        with self.assertRaises(ValueError):
            nasid.mint_nasid("D", 0)
        with self.assertRaises(ValueError):
            nasid.mint_nasid("D", 1_000_000)

    def test_catid_normalization_and_reserved_prefixes(self) -> None:
        self.assertEqual(nasid.normalize_catid("shu", "INDL 7550")[0], "SHU-INDL7550")
        self.assertEqual(nasid.normalize_catid("kb", "tax ty25")[0], "KB-TAX-TY25")
        self.assertEqual(nasid.normalize_catid("bam", "TAX-GEN")[0], "BAM-TAX-GEN")
        self.assertEqual(nasid.normalize_catid("wbrb", "mkt")[0], "WBRB-MKT")
        with self.assertRaises(ValueError):
            nasid.normalize_catid("OPR", "FIN")  # reserved OPRA prefix
        with self.assertRaises(ValueError):
            nasid.normalize_catid("DOC", "GEN")  # reserved DOCID prefix

    def test_hybrid_m1_originals_tagged_and_m2_max_path_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            reg = nasid.NasRegistry(root / "nas.sqlite")
            try:
                # Starter owners include RBR, WBRB, RU & EDU; V_Ventures holds RBR/WBRB/OPH/EST
                owners_by_code = {o["owner_code"]: o for o in reg.list_owners()}
                self.assertTrue({"KB", "BAM", "RBR", "WBRB", "SHU", "RU", "EDU", "OPH", "EST"} <= set(owners_by_code))
                self.assertEqual(owners_by_code["RBR"]["default_nas_share"], "V_Ventures")
                self.assertEqual(owners_by_code["OPH"]["default_nas_share"], "V_Ventures")
                self.assertEqual(owners_by_code["RU"]["default_nas_share"], "E_Education")
                self.assertEqual(owners_by_code["EDU"]["default_nas_share"], "E_Education")

                # Canonical default_nas_folder populated (Decision 2A)
                cats_by_id = {c["catid"]: c for c in reg.list_catids()}
                self.assertEqual(cats_by_id["KB-TAX-TY25"]["default_nas_folder"], "K_Personal/Taxes/TY25")
                self.assertEqual(cats_by_id["SHU-FIN"]["default_nas_folder"], "E_Education/SetonHall/Finance")
                self.assertEqual(cats_by_id["RU-GEN"]["default_nas_folder"], "E_Education/Rutgers/General")
                self.assertEqual(cats_by_id["OPH-GEN"]["default_nas_folder"], "V_Ventures/OPRAHouse/General")

                # Add course CATID via editable admin API
                reg.upsert_catid("SHU", "INDL 7550", "Law & Tech Seminar", default_nas_folder="E_Education/SetonHall/INDL7550")

                pdf = root / "SHU-Tuition-Receipt-2025.pdf"
                pdf.write_bytes(b"%PDF-1.4 synthetic receipt")
                # Untapped/untagged M1 original MUST be rejected
                with self.assertRaises(ValueError):
                    reg.register_original(pdf, nas_share="E_Education", nas_rel_path="SHU-Tuition-Receipt-2025.pdf", catids=[])

                # Multi-CATID tagging (1 file -> 1 NASID, 2 CATIDs!)
                item = reg.register_original(
                    pdf,
                    nas_share="E_Education",
                    nas_rel_path="SetonHall/SHU-Tuition-Receipt-2025.pdf",
                    catids=["SHU-FIN", "KB-TAX-TY25"],
                    tax_year=2025,
                    filing_date="2026-04-14",
                )
                self.assertTrue(item["nasid"].startswith("N-D-"))
                self.assertTrue(item["nasid"].endswith("-000001-" + item["nasid"][-1]))
                self.assertEqual(item["catids"], ["SHU-FIN", "KB-TAX-TY25"])
                self.assertFalse(item["cloud_b_allowed"])  # FIN + TAX-TY25 block external Cloud AI / public R2
                self.assertFalse(item["cloud_ai_allowed"])
                self.assertTrue(item["backup_b2_required"])  # Policy: ALL durable files require encrypted B2 backup
                self.assertFalse(item["backup_b2_encrypted"])  # Status: false until snapshot is verified!
                verified = reg.mark_backup_verified(item["nasid"], True)
                self.assertTrue(verified["backup_b2_encrypted"])
                self.assertTrue(pdf.exists())  # M1 keeps original filename untouched
                sidecar = root / "SHU-Tuition-Receipt-2025.pdf.air.json"
                self.assertTrue(sidecar.is_file())
                self.assertEqual(json.loads(sidecar.read_text("utf-8"))["nasid"], item["nasid"])

                # Per-file-type counters stay independent (S starts at 000001)
                csv_f = root / "expenses.csv"
                csv_f.write_bytes(b"a,b\n1,2\n")
                s_item = reg.register_original(csv_f, nas_share="K_Personal", nas_rel_path="Taxes/expenses.csv", catids=["KB-TAX-TY25"])
                self.assertIn("-000001-", s_item["nasid"])
                self.assertTrue(s_item["nasid"].startswith("N-S-"))

                # Lookup works by NASID, CATID, SHA-256, or filename
                self.assertEqual(len(reg.lookup("KB-TAX-TY25")), 2)
                self.assertEqual(reg.lookup(item["sha256"])[0]["nasid"], item["nasid"])
                self.assertEqual(reg.lookup("Tuition-Receipt")[0]["nasid"], item["nasid"])

                # Deactivating a CATID preserves existing tagged lookup
                reg.set_catid_active("SHU-INDL7550", False)
                self.assertNotIn("SHU-INDL7550", {c["catid"] for c in reg.list_catids()})
                self.assertIn("SHU-INDL7550", {c["catid"] for c in reg.list_catids(include_inactive=True)})

                # M2 managed copy filename preserves __<NASID><ext> within 240 chars
                long_name = "A" * 180 + ".pdf"
                long_dir = "C:/Shares/E_Education/SetonHall/INDL7550/Readings/Fall2026/Week01"
                copy_name = nasid.managed_copy_filename(long_name, item["nasid"], target_dir=long_dir, max_path=240)
                self.assertTrue(copy_name.endswith(f"__{item['nasid']}.pdf"))
                self.assertLessEqual(len(long_dir) + 1 + len(copy_name), 240)

                # create_managed_copy_file verifies SHA-256 readback & stores managed_copy_path
                m2_dir = root / "nas_root" / "E_Education" / "SetonHall" / "Finance"
                m2 = nasid.create_managed_copy_file(reg, item["nasid"], pdf, m2_dir)
                self.assertTrue(m2["managed_copy_path"].endswith(f"__{item['nasid']}.pdf"))
                self.assertTrue(Path(m2["managed_copy_path"]).is_file())

                # Decision 5B-Link: create lightweight link in secondary CATID folder (KB-TAX-TY25)
                sec = nasid.create_secondary_links(reg, item["nasid"], root / "nas_root")
                self.assertEqual(sec["count"], 1)
                self.assertEqual(sec["links"][0]["catid"], "KB-TAX-TY25")
                link_info = sec["links"][0]
                self.assertIn(link_info["method"], {"symlink", "airlink_json"})
                lp = Path(link_info["path"])
                if link_info["method"] == "symlink":
                    self.assertEqual(lp.resolve(), Path(m2["managed_copy_path"]).resolve())
                else:
                    ptr_data = json.loads(lp.read_text(encoding="utf-8"))
                    self.assertEqual(ptr_data["nasid"], item["nasid"])
                    self.assertEqual(ptr_data["sha256"], item["sha256"])
                    self.assertEqual(
                        (root / "nas_root" / ptr_data["canonical_m2_rel_path"]).resolve(),
                        Path(m2["managed_copy_path"]).resolve(),
                    )

                # FIN-only regression test: even if a FIN CATID requests cloud_b_allowed=True,
                # SENSITIVE_SCOPES forces false on BOTH register_original() and attach_catid().
                reg.upsert_catid("BAM", "FIN", "BAM Fin", default_cloud_b_allowed=True)
                fin_f = root / "statement.pdf"
                fin_f.write_bytes(b"%PDF-1.4 fin-only")
                fin_item = reg.register_original(fin_f, nas_share="B_BAM", nas_rel_path="Finance/statement.pdf", catids=["BAM-FIN"])
                self.assertFalse(fin_item["cloud_b_allowed"])
                mkt_f = root / "promo.pdf"
                mkt_f.write_bytes(b"%PDF-1.4 promo")
                mkt_item = reg.register_original(mkt_f, nas_share="B_BAM", nas_rel_path="Marketing/promo.pdf", catids=["BAM-MKT"])
                self.assertTrue(mkt_item["cloud_b_allowed"])
                retagged = reg.attach_catid(mkt_item["nasid"], "BAM-FIN")
                self.assertFalse(retagged["cloud_b_allowed"])

                # write_os_metadata never mutates file bytes / SHA-256
                before = pdf.read_bytes()
                nasid.write_os_metadata(pdf, item["nasid"], item["catids"])
                self.assertEqual(pdf.read_bytes(), before)

                # reconcile_moves updates nas_rel_path by SHA-256 without duplicate NASID
                moved_dir = root / "share_root" / "Taxes" / "2025"
                moved_dir.mkdir(parents=True)
                moved_file = moved_dir / "expenses-renamed.csv"
                moved_file.write_bytes(csv_f.read_bytes())
                rec = nasid.reconcile_moves(reg, "K_Personal", root / "share_root")
                self.assertEqual(rec["count"], 1)
                self.assertEqual(reg.lookup(s_item["nasid"])[0]["nas_rel_path"], "Taxes/2025/expenses-renamed.csv")
            finally:
                reg.close()

    def test_container_sniffer_and_eastern_time_and_legacy_parse(self) -> None:
        import struct, zipfile
        from datetime import datetime, timezone
        try:
            from airfile import bamid, container_sniff, eastern_time
        except (ImportError, ModuleNotFoundError):
            import bamid, container_sniff, eastern_time  # type: ignore[no-redef]
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            plain_zip = p / "plain.zip"
            with zipfile.ZipFile(plain_zip, "w") as zf:
                zf.writestr("a.txt", "hello")
            self.assertFalse(container_sniff.sniff_container(plain_zip)["encrypted"])
            enc_zip = p / "enc.zip"
            enc_zip.write_bytes(b"PK\x03\x04\x14\x00\x01\x00" + b"\x00" * 30)
            self.assertTrue(container_sniff.sniff_container(enc_zip)["encrypted"])
            enc_pdf = p / "enc.pdf"
            enc_pdf.write_bytes(b"%PDF-1.7\n1 0 obj << /Encrypt 2 0 R >>\n")
            self.assertTrue(container_sniff.sniff_container(enc_pdf)["encrypted"])
            plain_pdf = p / "plain.pdf"
            plain_pdf.write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog >>\n")
            self.assertFalse(container_sniff.sniff_container(plain_pdf)["encrypted"])
        # Summer EDT (July 1 03:30 UTC == June 30 23:30 EDT)
        self.assertEqual(eastern_time.eastern_date(datetime(2026, 7, 1, 3, 30, tzinfo=timezone.utc)).isoformat(), "2026-06-30")
        # Winter EST (Jan 1 02:30 UTC == Dec 31 21:30 EST)
        self.assertEqual(eastern_time.eastern_year(datetime(2027, 1, 1, 2, 30, tzinfo=timezone.utc)), 2026)
        # bamid.parse rejects legacy CRC-32 by default, accepts only with explicit allow_legacy=True
        with self.assertRaises(ValueError):
            bamid.parse("record", "DOC-0000001-H")
        self.assertEqual(bamid.parse("record", "DOC-0000001-A"), ("DOC", 1))
        # Verify explicit allow_legacy only when env requests legacy algo
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {"AIRFILE_CHECK_ALGO": "crc32_mod26"}):
            self.assertEqual(bamid.parse("record", "DOC-0000001-H", allow_legacy=True), ("DOC", 1))

    def test_catid_admin_host_and_csrf_guards(self) -> None:
        from tools import catid_admin
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "nas.sqlite"
            srv = ThreadingHTTPServer(("127.0.0.1", 0), catid_admin.make_handler(db, csrf_token="tok-test"))
            port = srv.server_address[1]
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/catids", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertIn("WBRB", {o["owner_code"] for o in json.loads(resp.read())["owners"]})
                # Non-loopback Host blocked
                evil = urllib.request.Request(f"http://127.0.0.1:{port}/api/catids", headers={"Host": "evil.example"})
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(evil, timeout=5)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()
                # Missing CSRF rejected on POST
                bad_post = urllib.request.Request(
                    f"http://127.0.0.1:{port}/catid",
                    method="POST",
                    data=urllib.parse.urlencode({"owner_code": "SHU", "scope_code": "LAWS6012", "label": "Torts"}).encode(),
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx2:
                    urllib.request.urlopen(bad_post, timeout=5)
                self.assertEqual(ctx2.exception.code, 403)
                ctx2.exception.close()
            finally:
                srv.shutdown()
                srv.server_close()

    def test_scaffold_nas_folders_dry_run_and_apply(self) -> None:
        from tools import scaffold_nas_folders
        folders = scaffold_nas_folders.collect_folders()
        self.assertIn("K_Personal/Taxes/TY25", folders)
        self.assertIn("V_Ventures/OPRAHouse/General", folders)
        self.assertIn("E_Education/Rutgers/General", folders)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            dry = scaffold_nas_folders.scaffold(root, folders, apply=False)
            self.assertEqual(len(dry["planned"]), len(folders))
            self.assertFalse((root / "K_Personal/Taxes/TY25").exists())
            applied = scaffold_nas_folders.scaffold(root, folders, apply=True)
            self.assertEqual(len(applied["created"]), len(folders))
            self.assertTrue((root / "V_Ventures/WBRB/Projects").is_dir())
            # Protected share check
            reg = nasid.NasRegistry(root / "bad.sqlite")
            try:
                reg.upsert_catid("KB", "BADTEST", "Bad", default_nas_folder="R_OPRA/Nope")
            finally:
                reg.close()
            with self.assertRaises(ValueError):
                scaffold_nas_folders.collect_folders(root / "bad.sqlite")
            # Path traversal and absolute paths rejected
            for bad_path in ("../escape", "K_Personal/../../R_OPRA/secret", "/etc/passwd"):
                with self.assertRaises(ValueError):
                    scaffold_nas_folders.scaffold(root, [bad_path], apply=False)


if __name__ == "__main__":
    unittest.main()
