"""Myra sync audit: Postgres writes must not carry forbidden media or private fields."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pipeline.air.db_payload_guard import (
    DbPayloadRefused,
    assert_safe_for_postgres,
    audit_payload,
    sanitize_payload,
)
from pipeline.air.journal import Journal
from pipeline.air.paths import journal_path
from pipeline.air import sync


def _safe_asset(**overrides):
    row = {
        "temp_id": "PTEST_01A26131521-AA001",
        "media_kind": "still",
        "original_name": "roof.jpg",
        "original_path": "G_OriginalMedia/BAM/2026/26-12/26-12-11/roof.jpg",
        "sha256": "a" * 64,
        "latitude": None,
        "longitude": None,
        "altitude_m": None,
        "resize_path": None,
        "staging_path": "staging/PTEST.jpg",
        "original_store": "originals",
    }
    row.update(overrides)
    return row


class DbPayloadGuardTests(unittest.TestCase):
    def test_nas_relative_path_is_allowed(self):
        payload = {"assets": [_safe_asset()]}
        self.assertEqual(audit_payload(payload), [])
        assert_safe_for_postgres(payload)

    def test_rejects_gps(self):
        payload = {"assets": [_safe_asset(latitude=40.123, longitude=-74.456)]}
        with self.assertRaisesRegex(DbPayloadRefused, "GPS"):
            assert_safe_for_postgres(payload)

    def test_rejects_absolute_and_machine_local_paths(self):
        for path in (
            "/Users/kevin/Pictures/roof.jpg",
            "/home/ubuntu/library/staging/roof.jpg",
            "C:\\Users\\kevin\\roof.jpg",
            "~/Pictures/roof.jpg",
        ):
            with self.subTest(path=path):
                with self.assertRaisesRegex(DbPayloadRefused, "machine-local path"):
                    assert_safe_for_postgres({"assets": [_safe_asset(original_path=path)]})

    def test_rejects_base64_thumbnail_bytes_xmp_serial_onedrive_and_personal_name(self):
        cases = [
            {"thumbnail_bytes": "abc"},
            {"original_bytes": b"\xff\xd8\xff"},
            {"preview": "data:image/jpeg;base64," + ("A" * 80)},
            {"xmp": "<x:xmpmeta>camera</x:xmpmeta>"},
            {"camera_serial": "SN123456"},
            {"onedrive_id": "01ABCDEFITEM"},
            {"personal_name": "Jane Doe"},
        ]
        for extra in cases:
            with self.subTest(extra=list(extra)):
                row = _safe_asset()
                row.update(extra)
                with self.assertRaises(DbPayloadRefused):
                    assert_safe_for_postgres({"assets": [row]})

    def test_sanitize_nulls_gps_and_rewrites_library_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            payload = {
                "assets": [
                    _safe_asset(
                        latitude=40.5,
                        longitude=-74.1,
                        original_path=str(root / "originals" / "roof.jpg"),
                        staging_path=str(root / "staging" / "roof.jpg"),
                    )
                ]
            }
            cleaned = sanitize_payload(payload, library_root=str(root))
            asset = cleaned["assets"][0]
            self.assertIsNone(asset["latitude"])
            self.assertIsNone(asset["longitude"])
            self.assertEqual(asset["original_path"], "originals/roof.jpg")
            self.assertEqual(asset["staging_path"], "staging/roof.jpg")
            self.assertEqual(audit_payload(cleaned), [])

    def test_opra_custodian_name_is_out_of_scope(self):
        payload = {
            "opra.request": [
                {
                    "orq": "ORQ-26-0001-J",
                    "custodian_name": "Jane Custodian",
                    "agency_contact_name": "Alex Agency",
                }
            ]
        }
        self.assertEqual(audit_payload(payload), [])
        assert_safe_for_postgres(payload)
        cleaned = sanitize_payload(payload)
        self.assertEqual(cleaned["opra.request"][0]["custodian_name"], "Jane Custodian")

    def test_priv_place_geo_gps_is_out_of_scope(self):
        payload = {
            "priv.place_geo": [
                {"place_code": "K4P2", "latitude": 40.123, "longitude": -74.456}
            ]
        }
        self.assertEqual(audit_payload(payload), [])
        assert_safe_for_postgres(payload)
        cleaned = sanitize_payload(payload)
        self.assertEqual(cleaned["priv.place_geo"][0]["latitude"], 40.123)

    def test_biz_client_name_is_out_of_scope(self):
        payload = {"biz.item": [{"client_name": "Harbor Client LLC", "nasid": "N-D-A7C3E1-000001-A"}]}
        self.assertEqual(audit_payload(payload), [])
        assert_safe_for_postgres(payload)

    def test_snapshot_from_journal_is_safe_for_postgres(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "Database").mkdir()
            journal = Journal(journal_path(root))
            journal.insert_asset(
                {
                    "temp_id": "PTEST_01A26131521-AA001",
                    "media_kind": "still",
                    "original_name": "roof.jpg",
                    "original_path": str(root / "originals" / "roof.jpg"),
                    "staging_path": str(root / "staging" / "roof.jpg"),
                    "latitude": 40.7,
                    "longitude": -74.2,
                    "altitude_m": 12.0,
                }
            )
            payload = sync.snapshot(journal, library_root=root)
            journal.close()
            self.assertEqual(audit_payload(payload), [])
            asset = payload["assets"][0]
            self.assertIsNone(asset["latitude"])
            self.assertIsNone(asset["longitude"])
            self.assertFalse(str(asset["original_path"]).startswith("/"))
            blob = str(payload)
            self.assertNotIn("40.7", blob)
            self.assertNotIn("-74.2", blob)


if __name__ == "__main__":
    unittest.main()
