"""Location and shoot identifier rules, including catalog reuse and regrouping."""
import json
import sqlite3
import subprocess
import sys
import unittest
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

    def test_type1_shoot_flow_sorts_in_assignment_order(self):
        codes = P.shoot_order(1, 120)
        self.assertEqual(codes[0], "AA01")
        self.assertEqual(codes[98], "AA99")
        self.assertEqual(codes[99], "AB01")
        self.assertEqual(codes, sorted(codes))
        self.assertEqual(len(codes), len(set(codes)))

    def test_type2_shoot_flow_sorts_in_assignment_order(self):
        codes = P.shoot_order(2, 26 * 26 + 2)
        self.assertEqual(codes[0], "01AA")
        self.assertEqual(codes[1], "01AB")
        self.assertEqual(codes[26 * 26 - 1], "01ZZ")
        self.assertEqual(codes[26 * 26], "02AA")
        self.assertEqual(codes, sorted(codes))
        self.assertEqual(len(codes), len(set(codes)))

    def test_shoot_pattern_must_match_its_location(self):
        P.validate_shoot_id("AA02", "K4p2")
        P.validate_shoot_id("01AB", "4Kp2")
        with self.assertRaises(P.PlaceIdError):
            P.validate_shoot_id("01AA", "K4p2")
        with self.assertRaises(P.PlaceIdError):
            P.validate_shoot_id("AA01", "4Kp2")
        with self.assertRaises(P.PlaceIdError):
            P.validate_shoot_id("AA00", "A1B2")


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
        kind = P.location_type(items[0]["location_id"])
        self.assertEqual(items[0]["shoot_id"], P.first_shoot_id(kind))
        self.assertEqual(items[1]["shoot_id"], P.next_shoot_id([items[0]["shoot_id"]], kind))
        self.assertNotEqual(Path("/nas/a.jpg").name, "")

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
        kind = P.location_type(items[0]["location_id"])
        self.assertEqual(items[0]["location_id"], items[1]["location_id"])
        self.assertEqual(items[0]["shoot_id"], P.first_shoot_id(kind))
        self.assertEqual(items[1]["shoot_id"], P.first_shoot_id(kind))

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
