"""Location and shoot identifier rules, including catalog reuse and regrouping."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import catalog as C  # noqa: E402
import place_ids as P  # noqa: E402

CLI = ROOT / "bin" / "media-review"


def run(*args, db_dir):
    return subprocess.run([sys.executable, str(CLI), "--db-dir", str(db_dir), *args], capture_output=True, text=True)


class PatternRules(unittest.TestCase):
    def test_type1_and_type2_location_patterns(self):
        for code in ("K4p2", "k4P2", "k4p2", "K4P2"):
            self.assertEqual(P.location_type(code), 1)
            P.validate_location_id(code)
        for code in ("4k2P", "4K2p", "4kP2", "4Kp2"):
            self.assertEqual(P.location_type(code), 2)
            P.validate_location_id(code)
        for code in ("KP42", "42KP", "K42", "AAAA", "12aB", ""):
            self.assertIsNone(P.location_type(code))
            with self.assertRaises(P.PlaceIdError):
                P.validate_location_id(code)

    def test_generated_locations_are_unique_and_patterned(self):
        taken = set()
        for _ in range(200):
            code = P.generate_location_id(taken)
            self.assertIsNotNone(P.location_type(code))
            self.assertNotIn(code, taken)
            taken.add(code)

    def test_day_of_year_codes_and_year_flip(self):
        self.assertEqual(P.day_code(1), "AA")
        self.assertEqual(P.day_code(345), "NG")
        self.assertEqual(P.day_code(365), "OA")
        self.assertEqual(P.day_code(366), "OB")
        dec_2026 = P.parse_capture("2026-12-11T15:00:00Z")
        dec_2027 = P.parse_capture("2027-12-11T15:00:00Z")
        self.assertEqual(dec_2026.timetuple().tm_yday, 345)
        self.assertEqual(P.hour_slot(0, 0), 0)
        self.assertEqual(P.hour_slot(1, 0), 4)
        self.assertEqual(P.hour_slot(9, 0), 36)
        self.assertEqual(P.hour_slot(9, 1), 37)
        self.assertEqual(P.hour_slot(14, 0), 56)
        self.assertEqual(P.hour_slot(23, 0), 92)
        self.assertEqual(P.hour_slot(23, 3), 95)
        self.assertEqual(P.shoot_id_for(dec_2026, 36), "NG636")
        self.assertEqual(P.shoot_id_for(dec_2026, 37), "NG637")
        self.assertEqual(P.shoot_id_for(dec_2026, 56), "NG656")
        self.assertEqual(P.shoot_id_for(dec_2027, 36), "7NG36")
        self.assertEqual(P.shoot_id_for(dec_2027, 37), "7NG37")
        self.assertEqual(P.shoot_id_for(dec_2027, 56), "7NG56")
        with self.assertRaises(P.PlaceIdError):
            P.validate_shoot_id("NG61")
        with self.assertRaises(P.PlaceIdError):
            P.validate_shoot_id("OC636")
        P.validate_shoot_id("NG636")
        P.validate_shoot_id("7NG36")

    def test_same_day_sequences_sort_in_time_order(self):
        start = P.parse_capture("2026-12-11T08:00:00Z")
        moments = [start + __import__("datetime").timedelta(minutes=20 * i) for i in range(10)]
        codes = P.shoot_ids_for_moments(moments)
        self.assertEqual(codes[0], "NG632")
        self.assertEqual(codes[3], "NG636")
        self.assertEqual(codes[4], "NG637")
        self.assertEqual(codes, sorted(codes))
        nine = P.parse_capture("2026-12-11T09:00:00Z")
        fifth = [nine + __import__("datetime").timedelta(minutes=11 * i) for i in range(5)]
        overflow = P.shoot_ids_for_moments(fifth)
        self.assertEqual(overflow, ["NG636", "NG637", "NG638", "NG639", "NG640"])

    def test_resolve_timestamp_never_falls_back_to_mtime_or_ingestion(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "frame.jpg"
            path.write_bytes(b"frame")
            stamp = datetime(2026, 12, 11, 15, 0, tzinfo=timezone.utc).timestamp()
            os.utime(path, (stamp, stamp))
            self.assertIsNone(P.resolve_timestamp(None, str(path), "2020-01-01T00:00:00Z"))
            self.assertIsNone(P.resolve_timestamp(None, str(path) + ".missing", "2026-01-01T00:00:00Z"))
            from_capture = P.resolve_timestamp("2027-12-11T15:00:00Z", str(path), None)
            self.assertEqual(P.shoot_id_for(from_capture, 60), "7NG60")


class CatalogAssignment(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name) / "mr"
        self.assertEqual(run("init", "--owner-myra", db_dir=self.dir).returncode, 0)
        self.paths = C.Paths(self.dir)

    def tearDown(self):
        self._tmp.cleanup()

    def _import(self, rows):
        src = self.dir / "seed.json"
        src.write_text(json.dumps(rows))
        result = C.import_json(self.paths, str(src))
        self.assertFalse(result["invalid"], result)
        return result

    def _items(self):
        conn = sqlite3.connect(self.paths.db)
        conn.row_factory = sqlite3.Row
        try:
            return [dict(row) for row in conn.execute("SELECT * FROM media_items ORDER BY capture_datetime, filename")]
        finally:
            conn.close()

    def test_same_place_reuses_location_and_a_later_visit_gets_the_next_shoot(self):
        self._import([
            {"source_system": "nas", "file_path": "/nas/a.jpg", "filename": "a.jpg", "media_type": "photo",
             "location": "Embark at East Orange Station", "capture_datetime": "2026-06-01T15:00:00Z"},
            {"source_system": "nas", "file_path": "/nas/b.jpg", "filename": "b.jpg", "media_type": "photo",
             "location": "embark at east orange station", "capture_datetime": "2026-06-01T16:30:00Z"},
        ])
        items = self._items()
        self.assertEqual(items[0]["location_id"], items[1]["location_id"])
        moments = [P.parse_capture(row["capture_datetime"]) for row in items]
        self.assertEqual([row["shoot_id"] for row in items], P.shoot_ids_for_moments(moments))
        self.assertEqual(items[0]["file_path"], "/nas/a.jpg")

    def test_same_visit_window_reuses_the_shoot(self):
        self._import([
            {"source_system": "nas", "file_path": "/nas/a.jpg", "filename": "a.jpg", "media_type": "photo",
             "location": "Milltown", "capture_datetime": "2026-07-04T12:00:00Z"},
            {"source_system": "nas", "file_path": "/nas/b.mp4", "filename": "b.mp4", "media_type": "video",
             "location": "Milltown", "capture_datetime": "2026-07-04T12:08:00Z"},
        ])
        items = self._items()
        self.assertEqual(items[0]["location_id"], items[1]["location_id"])
        self.assertEqual(items[0]["shoot_id"], items[1]["shoot_id"])

    def test_new_year_starts_a_new_sequence(self):
        self._import([
            {"source_system": "local", "file_path": "/x/a.jpg", "filename": "a.jpg", "media_type": "photo",
             "location": "ShopRite", "capture_datetime": "2026-12-31T23:00:00Z"},
            {"source_system": "local", "file_path": "/x/b.jpg", "filename": "b.jpg", "media_type": "photo",
             "location": "ShopRite", "capture_datetime": "2027-01-01T00:30:00Z"},
        ])
        items = self._items()
        self.assertEqual(items[0]["location_id"], items[1]["location_id"])
        self.assertEqual(items[0]["shoot_id"], "OA692")
        self.assertEqual(items[1]["shoot_id"], "7AA00")

    def test_regroup_is_audited_and_leaves_the_source_path_unchanged(self):
        self._import([
            {"source_system": "nas", "file_path": "/nas/a.jpg", "filename": "a.jpg", "media_type": "photo",
             "location": "I-280", "capture_datetime": "2026-05-01T10:00:00Z"},
            {"source_system": "nas", "file_path": "/nas/b.jpg", "filename": "b.jpg", "media_type": "photo",
             "location": "I-280", "capture_datetime": "2026-05-02T10:00:00Z"},
        ])
        items = self._items()
        result = C.regroup_items(
            self.paths, [items[1]["item_id"]], shoot_id=items[0]["shoot_id"],
            actor="KevinBaron", reason="same published set",
        )
        self.assertEqual(result["updated"], [items[1]["item_id"]])
        moved = self._items()[1]
        self.assertEqual(moved["location_id"], items[0]["location_id"])
        self.assertEqual(moved["shoot_id"], items[0]["shoot_id"])
        self.assertEqual(moved["file_path"], "/nas/b.jpg")
        conn = sqlite3.connect(self.paths.db)
        try:
            audit = conn.execute("SELECT actor, action, before_json, after_json FROM audit_log WHERE action='regroup'").fetchone()
            self.assertEqual(audit[0], "KevinBaron")
            self.assertNotEqual(json.loads(audit[2])["shoot_id"], json.loads(audit[3])["shoot_id"])
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE audit_log SET note='x'")
        finally:
            conn.close()

    def test_out_of_order_ingestion_sorts_by_capture_day(self):
        self._import([
            {"source_system": "nas", "file_path": "/nas/afternoon.jpg", "filename": "afternoon.jpg", "media_type": "photo",
             "location": "Milltown", "capture_datetime": "2026-12-11T18:00:00Z"},
            {"source_system": "nas", "file_path": "/nas/new-year.jpg", "filename": "new-year.jpg", "media_type": "photo",
             "location": "Milltown", "capture_datetime": "2026-01-01T09:00:00Z"},
            {"source_system": "nas", "file_path": "/nas/morning.jpg", "filename": "morning.jpg", "media_type": "photo",
             "location": "Milltown", "capture_datetime": "2026-12-11T09:00:00Z"},
        ])
        items = self._items()
        self.assertEqual(len({row["location_id"] for row in items}), 1)
        by_code = sorted(items, key=lambda row: row["shoot_id"])
        by_time = sorted(items, key=lambda row: row["capture_datetime"])
        self.assertEqual([row["filename"] for row in by_code], [row["filename"] for row in by_time])
        self.assertEqual([row["shoot_id"] for row in by_time], ["AA636", "NG636", "NG672"])
        self.assertEqual({row["file_path"] for row in items}, {"/nas/afternoon.jpg", "/nas/new-year.jpg", "/nas/morning.jpg"})

    def test_explicit_shoot_without_capture_time_stays_undated_and_goes_to_review(self):
        self._import([
            {"source_system": "nas", "file_path": "/nas/undated.jpg", "filename": "undated.jpg", "media_type": "photo",
             "location": "Milltown", "shoot_id": "NG636"},
        ])
        items = self._items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["shoot_id"], "NG636")
        self.assertIsNone(items[0]["capture_datetime"])
        self.assertEqual(items[0]["review_status"], "needs-recheck")
        self.assertEqual(items[0]["qc_status"], "review")
        conn = sqlite3.connect(self.paths.db)
        try:
            years = [row[0] for row in conn.execute("SELECT year FROM place_shoots")]
            self.assertEqual(years, [])
        finally:
            conn.close()

    def test_cli_regroup_and_merge(self):
        self._import([
            {"source_system": "nas", "file_path": "/nas/a.jpg", "filename": "a.jpg", "media_type": "photo",
             "location": "Milltown", "capture_datetime": "2026-03-01T10:00:00Z"},
            {"source_system": "nas", "file_path": "/nas/b.jpg", "filename": "b.jpg", "media_type": "photo",
             "location": "East Orange", "capture_datetime": "2026-03-01T11:00:00Z"},
        ])
        items = self._items()
        target = next(row for row in items if row["location_label"] == "Milltown")
        source = next(row for row in items if row["location_label"] == "East Orange")
        merged = run(
            "merge-locations", "--owner-myra", "--source", source["location_id"], "--into", target["location_id"],
            "--reason", "one corridor", "--actor", "KevinBaron", "--json", db_dir=self.dir,
        )
        self.assertEqual(merged.returncode, 0, merged.stderr)
        conn = sqlite3.connect(self.paths.db)
        conn.row_factory = sqlite3.Row
        try:
            rows = [dict(row) for row in conn.execute("SELECT location_id, file_path FROM media_items")]
            self.assertTrue(all(row["location_id"] == target["location_id"] for row in rows))
            self.assertEqual({row["file_path"] for row in rows}, {"/nas/a.jpg", "/nas/b.jpg"})
        finally:
            conn.close()
