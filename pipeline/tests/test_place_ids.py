import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.air.group import group_location
from pipeline.air.identity import build_temp_id
from pipeline.air.journal import Journal
from pipeline.air.paths import journal_path
from pipeline.air.place_assign import regroup_assets
from pipeline.air.place_ids import first_shoot_id, location_type, shoot_order


class PipelinePlaceCodes(unittest.TestCase):
    def test_sequences_sort_chronologically(self):
        self.assertEqual(shoot_order(1, 101)[100], "AB02")
        self.assertEqual(shoot_order(1, 101), sorted(shoot_order(1, 101)))
        self.assertEqual(shoot_order(2, 30), sorted(shoot_order(2, 30)))

    def test_group_location_reuses_one_place_code_and_splits_shoots_by_time(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "Database").mkdir()
            journal = Journal(journal_path(root))
            when = datetime(2026, 8, 1, 15, 0, 0)
            later = datetime(2026, 8, 1, 16, 0, 0)
            for name, stamp in (("one", when), ("two", later)):
                journal.insert_asset({
                    "temp_id": build_temp_id("still", "A1B2", stamp, "AA", 1 if name == "one" else 2),
                    "media_kind": "still",
                    "original_name": f"{name}.jpg",
                    "captured_at": stamp.isoformat(),
                    "latitude": 40.7484,
                    "longitude": -74.0,
                })
            journal.close()
            group_location(root)
            journal = Journal(journal_path(root))
            rows = sorted(journal.assets(), key=lambda row: row["captured_at"])
            self.assertEqual(rows[0]["location_id"], rows[1]["location_id"])
            self.assertTrue(rows[0]["location_id"].startswith("L"))
            self.assertEqual(rows[0]["place_code"], rows[1]["place_code"])
            kind = location_type(rows[0]["place_code"])
            self.assertEqual(rows[0]["shoot_code"], first_shoot_id(kind))
            self.assertNotEqual(rows[0]["shoot_code"], rows[1]["shoot_code"])
            regroup_assets(journal, [rows[1]["temp_id"]], shoot_code=rows[0]["shoot_code"], actor="KevinBaron", reason="one set")
            updated = journal.conn.execute("SELECT shoot_code, original_name FROM assets WHERE temp_id=?", (rows[1]["temp_id"],)).fetchone()
            self.assertEqual(updated["shoot_code"], rows[0]["shoot_code"])
            self.assertEqual(updated["original_name"], "two.jpg")
            audit = journal.conn.execute("SELECT actor, action FROM place_audit").fetchone()
            self.assertEqual((audit["actor"], audit["action"]), ("KevinBaron", "regroup"))
            journal.close()
