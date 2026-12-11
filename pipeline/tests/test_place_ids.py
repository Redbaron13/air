import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline.air.group import group_location
from pipeline.air.identity import build_temp_id
from pipeline.air.journal import Journal
from pipeline.air.paths import journal_path
from pipeline.air.place_assign import regroup_assets
from pipeline.air.place_ids import day_code, parse_capture, shoot_id_for, shoot_ids_for_moments


class PipelinePlaceCodes(unittest.TestCase):
    def test_day_codes_and_year_flip_sort_chronologically(self):
        self.assertEqual(day_code(1), "AA")
        self.assertEqual(day_code(345), "NG")
        self.assertEqual(day_code(365), "OA")
        self.assertEqual(day_code(366), "OB")
        moments = [
            parse_capture("2026-12-11T18:00:00Z"),
            parse_capture("2026-01-01T09:00:00Z"),
            parse_capture("2026-12-11T09:00:00Z"),
            parse_capture("2027-12-11T09:00:00Z"),
        ]
        codes = shoot_ids_for_moments(moments)
        self.assertEqual(codes, ["NG672", "AA636", "NG636", "7NG36"])
        ordered = [code for _, code in sorted(zip(moments, codes), key=lambda item: item[0]) if not code[0].isdigit()]
        self.assertEqual(ordered, ["AA636", "NG636", "NG672"])
        self.assertEqual(shoot_id_for(parse_capture("2026-12-11T09:00:00Z"), 36), "NG636")
        self.assertEqual(shoot_id_for(parse_capture("2026-12-11T14:00:00Z"), 56), "NG656")
        self.assertEqual(shoot_id_for(parse_capture("2027-12-11T09:00:00Z"), 36), "7NG36")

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
            self.assertEqual(rows[0]["shoot_code"], shoot_id_for(when, when.hour * 4))
            self.assertEqual(rows[1]["shoot_code"], shoot_id_for(later, later.hour * 4))
            regroup_assets(journal, [rows[1]["temp_id"]], shoot_code=rows[0]["shoot_code"], actor="KevinBaron", reason="one set")
            updated = journal.conn.execute("SELECT shoot_code, original_name FROM assets WHERE temp_id=?", (rows[1]["temp_id"],)).fetchone()
            self.assertEqual(updated["shoot_code"], rows[0]["shoot_code"])
            self.assertEqual(updated["original_name"], "two.jpg")
            audit = journal.conn.execute("SELECT actor, action FROM place_audit").fetchone()
            self.assertEqual((audit["actor"], audit["action"]), ("KevinBaron", "regroup"))
            journal.close()
