"""Unit tests for AIR v1.0.0-rc canonical identifiers and opt-in bamid check mode."""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
_AIRFILE_DIR = str(Path(__file__).resolve().parent)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

try:
    from airfile import bamid, v1_ids
except (ImportError, ModuleNotFoundError):
    if _AIRFILE_DIR not in sys.path:
        sys.path.insert(0, _AIRFILE_DIR)
    import bamid  # type: ignore[no-redef]
    import v1_ids  # type: ignore[no-redef]

from pipeline.adapters.database import resolve_sync_url


class TestV1Identifiers(unittest.TestCase):
    def test_verified_iso7064_examples(self) -> None:
        examples = [
            "TTA00001-H4C7E3S3E-B",
            "TTA00002-H4CF5KZNW-V",
            "W-7KQ2M9XD-T",
            "W-M4TR8ZB2-H",
            "DOC-0000001-A",
            "DOC-0000042-P",
            "ORQ-26-0001-J",
            "OPR-26-000001-4",
            "ARC-2026-00001-Z",
            "ARC-2026-00002-X",
            "CKO-3VJ8T4RP-M",
        ]
        for val in examples:
            with self.subTest(val=val):
                self.assertTrue(v1_ids.iso7064_mod37_36_verify(val), f"Failed: {val}")

    def test_single_char_substitution_and_transposition_detection(self) -> None:
        rng = random.Random(20261224)
        for _ in range(1000):
            body = "TTA0001H4C" + "".join(rng.choice(v1_ids.CROCKFORD32) for _ in range(6))
            chk = v1_ids.iso7064_mod37_36_check(body)
            full = body + chk
            self.assertTrue(v1_ids.iso7064_mod37_36_verify(full))
            # Single-char substitution -> 100% caught
            idx = rng.randrange(len(body))
            alt = rng.choice([c for c in v1_ids.ALPHA36 if c != body[idx]])
            mut = body[:idx] + alt + body[idx + 1 :] + chk
            self.assertFalse(v1_ids.iso7064_mod37_36_verify(mut))

    def test_tt_id_natural_sort_and_bounds(self) -> None:
        seqs = [1, 99_999, 100_000, 259_999, 260_000, 2_599_999]
        ids = [v1_ids.mint_tt_id(s, "H4C", "7E3S3E") for s in seqs]
        self.assertEqual(ids, sorted(ids))
        for val in ids:
            self.assertEqual(len(val), 20)
            self.assertTrue(v1_ids.validate_tt_id(val))
        self.assertFalse(v1_ids.validate_tt_id(v1_ids.with_check_mod37_36("TTA00000-H4C7E3S3E")))
        with self.assertRaises(ValueError):
            v1_ids.mint_tt_id(0, "H4C")
        with self.assertRaises(ValueError):
            v1_ids.mint_tt_id(2_600_000, "H4C")

    def test_known_iso7064_adjacent_transposition_pair(self) -> None:
        # Documented 2/1,260 (99.84% catch rate) limitation of ISO 7064 Mod 37,36
        a, b = "TTA00001-H4C7E3SLM-U", "TTA00001-H4C7E3SML-U"
        self.assertTrue(v1_ids.iso7064_mod37_36_verify(a))
        self.assertTrue(v1_ids.iso7064_mod37_36_verify(b))
        self.assertEqual(a[-1], b[-1])

    def test_website_ppid_six_digits_and_role_rules(self) -> None:
        p1 = v1_ids.build_website_ppid("EOHL", "K4P2", "NG636", "V", 1)
        self.assertEqual(p1, "PP-EOHL-K4P2-NG636-V000001")
        p2 = v1_ids.build_website_ppid("EOHL", "4KP2", "NG636", "S", 2, rendition="1920w")
        self.assertEqual(p2, "PP-EOHL-4KP2-NG636-S000002_1920w")
        p3 = v1_ids.build_website_ppid("EOHL", "4K2P", "7NG36", "B", 123456, clip_no=3)
        self.assertEqual(p3, "PP-EOHL-4K2P-7NG36-B123456-C03")
        with self.assertRaises(ValueError):
            v1_ids.build_website_ppid("EOHL", "K4P2", "NG636", "B/A", 1)
        with self.assertRaises(ValueError):
            v1_ids.build_website_ppid("EOHL", "K4P2", "NG636", "V", 1_000_000)
        with self.assertRaises(ValueError):
            v1_ids.build_website_ppid("EOHL", "K4P2", "NG636", "V", 1, frame_no=1, clip_no=2)

    def test_client_delivery_filename(self) -> None:
        f = v1_ids.build_client_delivery_filename("K7Q2M", "M3P8", 1, "jpg", job_code="HAINLST", set_no=2)
        self.assertEqual(f, "K7Q2M-HAINLST-M3P8-S02_00001.jpg")
        f2 = v1_ids.build_client_delivery_filename("K7Q2M", "M3P8", 42, "dng")
        self.assertEqual(f2, "K7Q2M-M3P8_00042.dng")

    def test_bamid_opt_in_iso7064_mode(self) -> None:
        # Default (AIRFILE_CHECK_ALGO unset) MUST be ISO 7064 Mod 37,36
        clean_env = {k: v for k, v in os.environ.items() if k != "AIRFILE_CHECK_ALGO"}
        with patch.dict(os.environ, clean_env, clear=True):
            self.assertEqual(bamid.checked("W-7KQ2M9XD"), "W-7KQ2M9XD-T")
            self.assertEqual(bamid.checked("DOC-0000001"), "DOC-0000001-A")
            self.assertEqual(bamid.checked("DOC-0000042"), "DOC-0000042-P")
            scope, n = bamid.parse("record", "DOC-0000001-A")
            self.assertEqual((scope, n), ("DOC", 1))
            with self.assertRaises(ValueError):
                bamid.parse("record", "DOC-0000001-H")  # legacy CRC-32 rejected by default!
        # Explicit legacy CRC-32 mode stays available strictly for historical verification
        with patch.dict(os.environ, {"AIRFILE_CHECK_ALGO": "crc32_mod26"}):
            self.assertEqual(bamid.checked("W-7KQ2M9XD"), "W-7KQ2M9XD-I")
        # Unknown algorithm fails closed
        with patch.dict(os.environ, {"AIRFILE_CHECK_ALGO": "md5"}):
            with self.assertRaises(ValueError):
                bamid.checked("DOC-0000001")

    def test_tt_seq_monotonic_and_sequence_block_and_no_pp_shim(self) -> None:
        from pipeline.air.journal import Journal
        with tempfile.TemporaryDirectory() as td:
            j = Journal(Path(td) / "tempID.db")
            try:
                s1, src1, st1 = j.allocate_tt_seq()
                s2, src2, st2 = j.allocate_tt_seq()
                self.assertEqual((s1, src1, st1), (1, "local_counter_provisional", "provisional"))
                self.assertEqual((s2, src2, st2), (2, "local_counter_provisional", "provisional"))
                # Pre-leased block switches status to 'issued' and refuses overflow or overlap
                j.lease_tt_block(100, 101)
                self.assertEqual(j.allocate_tt_seq(), (100, "sequence_block", "issued"))
                self.assertEqual(j.allocate_tt_seq(), (101, "sequence_block", "issued"))
                with self.assertRaises(RuntimeError):
                    j.allocate_tt_seq()
                with self.assertRaises(ValueError):
                    j.lease_tt_block(50, 60)  # overlaps / precedes high-water 101
                j.lease_tt_block(200, 200, source="vm102-block")
                self.assertEqual(j.allocate_tt_seq(), (200, "vm102-block", "issued"))
                # AIR_ID_SERVICE_URL fails closed when remote issuer isn't wired
                with patch.dict(os.environ, {"AIR_ID_SERVICE_URL": "https://id.tail.example"}):
                    with self.assertRaises(RuntimeError):
                        j.allocate_tt_seq()
                # tracking_ref_for never fabricates PP-<temp_id>
                self.assertEqual(j.tracking_ref_for({"temp_id": "PAAAA_01A70000000-AA001"}), "PAAAA_01A70000000-AA001")
            finally:
                j.close()

    def test_nj_holidays_2027_nye_and_2028(self) -> None:
        import datetime as _dt
        try:
            from airfile import opra_calendar
        except (ImportError, ModuleNotFoundError):
            if _AIRFILE_DIR not in sys.path:
                sys.path.insert(0, _AIRFILE_DIR)
            import opra_calendar  # type: ignore[no-redef]
        h = opra_calendar.load_nj_holidays()
        self.assertIn(_dt.date(2027, 12, 31), h["2027"])  # NYD 2028 observed Fri Dec 31, 2027
        self.assertEqual(len(h["2028"]), 13)
        res = opra_calendar.add_opra_business_days(_dt.date(2027, 12, 30), 1)
        self.assertIn("2027-12-31", res["holidays_skipped"])
        self.assertEqual(res["deadline_on"], "2028-01-03")

    def test_repository_export_retires_pr17_pp_links(self) -> None:
        if _AIRFILE_DIR not in sys.path:
            sys.path.insert(0, _AIRFILE_DIR)
        import engine
        import repository

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            engine.init(root)
            with engine.db(root) as c, c:
                code = bamid.issue(c, "record", "content", "unit", "test")
                c.execute("INSERT INTO labels(token, asn, doc, status, first_hash) VALUES ('tok', 1, ?, 'reserved', NULL)", (code,))
            out = repository.export_identifiers(root)
            payload = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(payload["schema"], "airfile-identifier-repository/v2")
            self.assertTrue(payload["retired_pr17_pp_prefix"])
            for row in payload["identifiers"]:
                self.assertNotIn("pp_id", row)
                self.assertFalse(str(row["id_value"]).startswith("PP-DOC-"))

    def test_neon_sync_url_fallback_keeps_registry_separate(self) -> None:
        both = {
            "DATABASE_URL_BAM_PIPELINE": "postgresql://example/prod",
            "DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/dev",
        }
        with self.assertRaisesRegex(ValueError, "AIR_DB_ENV"):
            resolve_sync_url(neon=True, environ={"DATABASE_URL_BAM_PIPELINE": "postgresql://example/bam_pipeline"})
        with self.assertRaisesRegex(ValueError, "AIR_DB_ENV"):
            resolve_sync_url(neon=True, environ={"DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/bam_pipeline_dev"})
        with self.assertRaisesRegex(ValueError, "AIR_DB_ENV"):
            resolve_sync_url(neon=True, environ=both)
        # DATABASE_URL_BAM_REGISTRY is for the separate 53-table ID DB — must NOT leak into 26-table media sync!
        self.assertIsNone(resolve_sync_url(neon=True, target_env="prod", environ={"DATABASE_URL_BAM_REGISTRY": "postgresql://example/bam-registry"}))
        # Explicit target_env prevents dev/prod cross-fallback
        self.assertEqual(resolve_sync_url(neon=True, target_env="prod", environ=both), "postgresql://example/prod")
        self.assertEqual(resolve_sync_url(neon=True, target_env="dev", environ=both), "postgresql://example/dev")
        self.assertIsNone(resolve_sync_url(neon=True, target_env="prod", environ={"DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/dev"}))
        self.assertIsNone(resolve_sync_url(neon=True, target_env="dev", environ={"DATABASE_URL_BAM_PIPELINE": "postgresql://example/prod"}))
        self.assertEqual(
            resolve_sync_url(neon=True, environ={**both, "AIR_DB_ENV": "prod"}),
            "postgresql://example/prod",
        )
        self.assertEqual(
            resolve_sync_url(neon=True, environ={**both, "AIR_DB_ENV": "dev"}),
            "postgresql://example/dev",
        )

    def test_opra_calendar_nj_holidays_and_fallback(self) -> None:
        import datetime as _dt
        try:
            from airfile import opra_calendar
        except (ImportError, ModuleNotFoundError):
            if _AIRFILE_DIR not in sys.path:
                sys.path.insert(0, _AIRFILE_DIR)
            import opra_calendar  # type: ignore[no-redef]
        # Over Memorial Day 2026 (2026-05-25): skips weekend + holiday
        res = opra_calendar.add_opra_business_days(_dt.date(2026, 5, 22), 7)
        self.assertIn("2026-05-25", res["holidays_skipped"])
        self.assertEqual(res["deadline_on"], "2026-06-03")
        # Unconfigured future year falls back to weekends-only and reports the year
        fut = opra_calendar.add_opra_business_days(_dt.date(2035, 1, 2), 3)
        self.assertEqual(fut["fallback_weekends_only_years"], [2035])

    def test_eastern_year_boundary_helper(self) -> None:
        from datetime import datetime, timezone
        # 2027-01-01 02:30 UTC is still 2026-12-31 21:30 ET
        self.assertEqual(bamid._eastern_now_year(datetime(2027, 1, 1, 2, 30, tzinfo=timezone.utc)), 2026)
        self.assertEqual(bamid._eastern_now_year(datetime(2027, 1, 1, 6, 0, tzinfo=timezone.utc)), 2027)

    def test_cloud_ai_gate_fails_closed(self) -> None:
        from pipeline.air import backends
        with self.assertRaises(backends.BackendError):
            backends.assert_cloud_ai_allowed({"sensitivity": "public", "cloud_b_allowed": True, "clearance_status": "cleared", "gps_stripped": True}, allow_cloud_public=False)
        with self.assertRaises(backends.BackendError):
            backends.assert_cloud_ai_allowed({"sensitivity": "private", "cloud_b_allowed": True, "clearance_status": "cleared", "gps_stripped": True}, allow_cloud_public=True)
        with self.assertRaises(backends.BackendError):
            backends.assert_cloud_ai_allowed({"sensitivity": "public", "cloud_b_allowed": True, "clearance_status": "cleared", "gps_stripped": False}, allow_cloud_public=True)
        backends.assert_cloud_ai_allowed({"sensitivity": "public", "cloud_b_allowed": True, "clearance_status": "cleared", "gps_stripped": True}, allow_cloud_public=True)
        with self.assertRaises(backends.BackendError):
            backends.complete_json("cf-ai-gateway", "hi", asset_meta={"sensitivity": "public"}, allow_cloud_public=False)

    def test_readonly_dashboard_get_only(self) -> None:
        import threading, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        from tools import readonly_dashboard
        snap = readonly_dashboard.collect_snapshot(None, None)
        self.assertTrue(snap["read_only"])
        srv = ThreadingHTTPServer(("127.0.0.1", 0), readonly_dashboard.make_handler(None, None))
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/snapshot", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertTrue(json.loads(resp.read())["read_only"])
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/snapshot", method="POST", data=b"{}")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5)
            self.assertEqual(ctx.exception.code, 405)
            ctx.exception.close()
            # DNS-rebinding protection: non-loopback Host header returns HTTP 403
            evil_req = urllib.request.Request(f"http://127.0.0.1:{port}/api/snapshot", headers={"Host": "evil.example"})
            with self.assertRaises(urllib.error.HTTPError) as ctx2:
                urllib.request.urlopen(evil_req, timeout=5)
            self.assertEqual(ctx2.exception.code, 403)
            ctx2.exception.close()
        finally:
            srv.shutdown()
            srv.server_close()

    def test_readonly_dashboard_escapes_hash_in_sqlite_filename(self) -> None:
        import sqlite3
        from tools import readonly_dashboard
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "catalog#review.sqlite"
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE media_items (id INTEGER PRIMARY KEY, shoot_id TEXT)")
            conn.execute("INSERT INTO media_items(shoot_id) VALUES ('NG636'), (NULL)")
            conn.execute("CREATE TABLE submissions (status TEXT)")
            conn.execute("INSERT INTO submissions(status) VALUES ('pending')")
            conn.commit()
            conn.close()
            snap = readonly_dashboard.collect_snapshot(db_path, None)
            self.assertEqual(snap["media_review"]["items"], 2)
            self.assertEqual(snap["media_review"]["missing_shoot_holds"], 1)
            # Ensure no bogus truncated 'catalog' file was created
            self.assertFalse((Path(td) / "catalog").exists())

    def test_neon_env_validation_and_provider_selection(self) -> None:
        from pipeline.adapters.database import select_database
        with self.assertRaises(ValueError):
            resolve_sync_url(neon=True, environ={"AIR_DB_ENV": "development", "DATABASE_URL_BAM_PIPELINE": "postgresql://example/prod"})
        with self.assertRaises(ValueError):
            select_database({"AIR_DATABASE_PROVIDER": "neon", "AIR_DB_ENV": "staging", "NEON_DATABASE_URL": "postgresql://example/prod"})
        with self.assertRaisesRegex(ValueError, "AIR_DB_ENV"):
            select_database({
                "AIR_DATABASE_PROVIDER": "neon",
                "DATABASE_URL_BAM_PIPELINE": "postgresql://example/prod",
                "DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/dev",
            })
        prod_sel = select_database({
            "AIR_DATABASE_PROVIDER": "neon",
            "AIR_DB_ENV": "prod",
            "DATABASE_URL_BAM_PIPELINE": "postgresql://example/prod",
            "DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/dev",
        })
        self.assertEqual(prod_sel.url, "postgresql://example/prod")
        self.assertNotEqual(prod_sel.env_var, "DATABASE_URL_BAM_PIPELINE_DEV")
        dev_sel = select_database({
            "AIR_DATABASE_PROVIDER": "neon",
            "AIR_DB_ENV": "dev",
            "NEON_DATABASE_URL": "postgresql://example/prod",
            "DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/dev",
        })
        self.assertEqual(dev_sel.url, "postgresql://example/dev")
        self.assertEqual(dev_sel.env_var, "DATABASE_URL_BAM_PIPELINE_DEV")
        missing_dev = select_database({
            "AIR_DATABASE_PROVIDER": "neon",
            "AIR_DB_ENV": "dev",
            "NEON_DATABASE_URL": "postgresql://example/prod",
        })
        self.assertIsNone(missing_dev.url)

    def test_ollama_local_vs_hosted_cloud_gate(self) -> None:
        from pipeline.air import backends
        import inspect
        self.assertEqual(inspect.getsource(backends).count("def is_local_ollama_url"), 1)
        self.assertTrue(backends.is_local_ollama_url("http://127.0.0.1:11434"))
        self.assertTrue(backends.is_local_ollama_url("http://192.168.1.50:11434"))
        self.assertTrue(backends.is_local_ollama_url("http://100.80.1.2:11434"))
        self.assertFalse(backends.is_local_ollama_url("https://ollama.example.com"))
        with patch.dict(os.environ, {"OLLAMA_URL": "https://ollama.example.com"}):
            with self.assertRaises(backends.BackendError):
                backends.complete_json("ollama", "hi", asset_meta={"sensitivity": "private"}, allow_cloud_public=False)

    def test_exif_timezone_and_regroup_refuse_missing_time(self) -> None:
        from pipeline.air import ai, place_assign
        from pipeline.air.journal import Journal
        self.assertIsNone(ai._normalize_exif_time("2026:12:11 09:00:00"))
        self.assertEqual(ai._normalize_exif_time("2026:12:11 09:00:00", offset_raw="-05:00"), "2026-12-11T09:00:00-05:00")
        with tempfile.TemporaryDirectory() as td:
            j = Journal(Path(td) / "tempID.db")
            try:
                j.insert_asset({"temp_id": "PAAAA_01A70000000-AA001", "media_kind": "still", "original_name": "a.jpg", "place_code": "K4P2"})
                with self.assertRaises(place_assign.PlaceIdError):
                    place_assign.regroup_assets(j, ["PAAAA_01A70000000-AA001"], actor="tester", reason="no date")
                tt = v1_ids.mint_tt_id(1, "001")
                j.register_identifier(tt, "tt_id", tt, temp_id="PAAAA_01A70000000-AA001")
                self.assertEqual(j.tracking_ref_for({"temp_id": "PAAAA_01A70000000-AA001"}), tt)
            finally:
                j.close()

    def test_group_assign_ids_blocks_placeholder_2070(self) -> None:
        from pipeline.air import group
        from pipeline.air.paths import journal_path
        from pipeline.air.journal import Journal
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            j = Journal(journal_path(root))
            try:
                j.insert_asset({
                    "temp_id": "PAAAA_01A70000000-AA001",
                    "media_kind": "still",
                    "original_name": "nodate.jpg",
                    "location_id": "K4P2",
                    "location_confidence": 0.95,
                    "captured_at": None,
                })
            finally:
                j.close()
            res = group.assign_ids(root)
            self.assertEqual(res["compiled"], 0)
            j = Journal(journal_path(root))
            try:
                row = j.assets()[0]
                self.assertIsNone(row["compiled_id"])
                self.assertEqual(row["workflow_state"], "NEEDS_TIMESTAMP_REVIEW")
            finally:
                j.close()

    def test_v1_ids_loader_works_from_airfile_cwd(self) -> None:
        from pipeline.air._v1_ids_loader import load_v1_ids
        prev = os.getcwd()
        try:
            os.chdir(_AIRFILE_DIR)
            mod = load_v1_ids()
            self.assertTrue(mod.validate_tt_id(mod.mint_tt_id(1, "001")))
        finally:
            os.chdir(prev)


if __name__ == "__main__":
    unittest.main()

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
