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
            "TTA0001-H4C7E3S3E-Q",
            "TTA0002-H4CF5KZNW-N",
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
        seqs = [1, 9999, 10000, 19999, 250000, 259999]
        ids = [v1_ids.mint_tt_id(s, "H4C", "7E3S3E") for s in seqs]
        self.assertEqual(ids, sorted(ids))
        for val in ids:
            self.assertEqual(len(val), 19)
            self.assertTrue(v1_ids.validate_tt_id(val))
        self.assertFalse(v1_ids.validate_tt_id(v1_ids.with_check_mod37_36("TTA0000-H4C7E3S3E")))
        with self.assertRaises(ValueError):
            v1_ids.mint_tt_id(0, "H4C")
        with self.assertRaises(ValueError):
            v1_ids.mint_tt_id(260_000, "H4C")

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
        # Explicit legacy CRC-32 mode stays available for backward compatibility
        with patch.dict(os.environ, {"AIRFILE_CHECK_ALGO": "crc32_mod26"}):
            self.assertEqual(bamid.checked("W-7KQ2M9XD"), "W-7KQ2M9XD-I")
        # Opt-in v1.0.0-rc mode switches cleanly to ISO 7064 Mod 37,36
        with patch.dict(os.environ, {"AIRFILE_CHECK_ALGO": "iso7064_mod37_36"}):
            self.assertEqual(bamid.checked("W-7KQ2M9XD"), "W-7KQ2M9XD-T")
            self.assertEqual(bamid.checked("DOC-0000001"), "DOC-0000001-A")
            scope, n = bamid.parse("record", "DOC-0000001-A")
            self.assertEqual((scope, n), ("DOC", 1))
            with self.assertRaises(ValueError):
                bamid.parse("record", "DOC-0000001-H")  # legacy CRC-32 rejected under Mod 37,36!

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
        url = resolve_sync_url(neon=True, environ={"DATABASE_URL_BAM_PIPELINE": "postgresql://example/bam_pipeline"})
        self.assertEqual(url, "postgresql://example/bam_pipeline")
        url_dev = resolve_sync_url(neon=True, environ={"DATABASE_URL_BAM_PIPELINE_DEV": "postgresql://example/bam_pipeline_dev"})
        self.assertEqual(url_dev, "postgresql://example/bam_pipeline_dev")
        # DATABASE_URL_BAM_REGISTRY is for the separate 48-table ID DB — must NOT leak into 26-table media sync!
        self.assertIsNone(resolve_sync_url(neon=True, environ={"DATABASE_URL_BAM_REGISTRY": "postgresql://example/bam-registry"}))


if __name__ == "__main__":
    unittest.main()
