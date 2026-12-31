"""Unit tests for the shared media-review catalog. Always run against a temp --db-dir."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "media-review"
sys.path.insert(0, str(ROOT / "lib"))
import catalog as C  # noqa: E402


def run(*args, db_dir):
    return subprocess.run([sys.executable, str(CLI), "--db-dir", str(db_dir), *args],
                          capture_output=True, text=True)


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name) / "mr"
        r = run("init", "--owner-myra", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.paths = C.Paths(self.dir)
        self.db = self.dir / "media_review.db"

    def tearDown(self):
        self._tmp.cleanup()

    def submit(self, bot="uni", name="DJI_0001.JPG", **extra):
        args = ["submit-new", "--bot", bot, "--source-system", "onedrive",
                "--file-path", extra.pop("file_path", f"/media/{name}"), "--filename", name,
                "--media-type", extra.pop("media_type", "photo")]
        for k, v in extra.items():
            args += ["--" + k.replace("_", "-"), str(v)]
        return run(*args, "--json", db_dir=self.dir)

    def count(self, table):
        c = sqlite3.connect(self.db)
        try:
            return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        finally:
            c.close()

    def add_item(self, **kw):
        r = self.submit(**kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run("ingest-inbox", "--owner-myra", "--auto-approve-new", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        c = sqlite3.connect(self.db)
        try:
            return c.execute("SELECT item_id FROM media_items WHERE filename = ?",
                             (kw.get("name", "DJI_0001.JPG"),)).fetchone()[0]
        finally:
            c.close()


class TestInit(Base):
    def test_layout_and_wal(self):
        for sub in C.SUBDIRS:
            self.assertTrue((self.dir / sub).is_dir(), sub)
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        self.assertEqual(c.execute("SELECT unlocked FROM write_gate").fetchone()[0], 0)
        c.close()

    def test_new_items_default_cloud_blocked(self):
        self.add_item()
        c = sqlite3.connect(self.db)
        try:
            row = c.execute("SELECT ownership, cloud_ok FROM media_items").fetchone()
        finally:
            c.close()
        self.assertIsNone(row[0])
        self.assertEqual(row[1], 0)

    def test_init_idempotent(self):
        self.add_item()
        r = run("init", "--owner-myra", db_dir=self.dir)
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.count("media_items"), 1)

    def test_owner_flag_required(self):
        for cmd in (["init"], ["ingest-inbox"], ["review-queue"], ["export-all"],
                    ["approve-submission", "x"], ["reject-submission", "x", "--note", "n"],
                    ["import-json", "x.json"]):
            r = run(*cmd, db_dir=self.dir)
            self.assertEqual(r.returncode, 4, cmd)


class TestGuards(Base):
    def test_direct_update_and_insert_abort(self):
        item_id = self.add_item()
        c = sqlite3.connect(self.db, isolation_level=None)
        with self.assertRaises(sqlite3.DatabaseError) as e:
            c.execute("UPDATE media_items SET description = 'hacked' WHERE item_id = ?", (item_id,))
        self.assertIn("read-only", str(e.exception))
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("INSERT INTO media_items(item_id, source_system, file_path, filename, media_type, "
                      "reviewed_by_bot, reviewed_at, updated_by, updated_at) VALUES "
                      "('x','nas','/a','a','photo','b','t','b','t')")
        with self.assertRaises(sqlite3.DatabaseError) as e:
            c.execute("DELETE FROM media_items WHERE item_id = ?", (item_id,))
        self.assertIn("cannot be deleted", str(e.exception))
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("INSERT INTO review_notes(note_id, item_id, bot, note, created_at) VALUES ('n', ?, 'b', 'x', 't')",
                      (item_id,))
        # unlocking with a different actor does not open the gate
        c.execute("UPDATE write_gate SET unlocked = 1, actor = 'uni'")
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("UPDATE media_items SET description = 'hacked'")
        c.execute("UPDATE write_gate SET unlocked = 0, actor = NULL")
        self.assertEqual(c.execute("SELECT description FROM media_items").fetchone()[0], "")
        c.close()

    def test_gate_relocked_after_owner_write(self):
        self.add_item()
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT unlocked, actor FROM write_gate").fetchone(), (0, None))
        c.close()

    def test_gate_relocked_after_failed_owner_write(self):
        conn = C.connect_rw(self.paths)
        with self.assertRaises(RuntimeError):
            with C.owner_write(conn):
                self.assertEqual(conn.execute("SELECT unlocked FROM write_gate").fetchone()["unlocked"], 1)
                raise RuntimeError("boom")
        self.assertEqual(conn.execute("SELECT unlocked FROM write_gate").fetchone()["unlocked"], 0)
        conn.close()

    def test_audit_log_immutable(self):
        self.add_item()
        self.assertGreater(self.count("audit_log"), 0)
        c = sqlite3.connect(self.db)
        with self.assertRaises(sqlite3.DatabaseError) as e:
            c.execute("UPDATE audit_log SET note = 'x'")
        self.assertIn("immutable", str(e.exception))
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("DELETE FROM audit_log")
        c.close()

    def test_ro_connection_cannot_write(self):
        conn = C.connect_ro(self.paths)
        with self.assertRaises(sqlite3.OperationalError):
            conn.execute("INSERT INTO submissions(id, submission_type, submitted_by_bot, submitted_at, payload_json) "
                         "VALUES ('a','new','b','t','{}')")
        conn.close()

    def test_unique_partial_indexes(self):
        self.add_item(name="a.jpg", sha256="a" * 64, src_id="od-1")
        conn = C.connect_rw(self.paths)
        with C.owner_write(conn):
            pass
        # two rows with NULL sha256/src_id are allowed
        self.add_item(name="b.jpg")
        self.add_item(name="c.jpg")
        self.assertEqual(self.count("media_items"), 3)
        r = self.submit(name="d.jpg", sha256="A" * 64)
        self.assertEqual(r.returncode, 3)


class TestSubmit(Base):
    def test_submit_new_writes_inbox_only(self):
        r = self.submit(project="north-munn", shoot="261109", shot_angle="oblique")
        self.assertEqual(r.returncode, 0, r.stderr)
        files = list((self.dir / "inbox/findings").glob("*.json"))
        self.assertEqual(len(files), 1)
        self.assertRegex(files[0].name, r"^\d{8}T\d{12}Z_uni_[0-9a-f]{8}\.json$")
        self.assertEqual(self.count("media_items"), 0)
        self.assertEqual(self.count("submissions"), 0)

    def test_pending_finding_visible_in_query_and_blocks_dup(self):
        self.submit(name="DJI_0002.MP4", media_type="video", description="orbit over the water tower")
        r = run("query", "--q", "water tower", "--json", db_dir=self.dir)
        rows = json.loads(r.stdout)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "pending_inbox")
        r = self.submit(bot="rex", name="DJI_0002.MP4", media_type="video")
        self.assertEqual(r.returncode, 3)
        self.assertIn("waiting in inbox", r.stderr)

    def test_duplicate_in_catalog_refused(self):
        item_id = self.add_item(name="DJI_0003.JPG", src_id="od-3")
        r = self.submit(name="copy.jpg", src_id="od-3")
        self.assertEqual(r.returncode, 3)
        self.assertIn(item_id, r.stderr)
        self.assertIn("submit-correction", r.stderr)

    def test_place_names_allowed_and_private_addresses_rejected(self):
        for location in ("Milltown", "ShopRite", "Embark at East Orange Station", "I-280"):
            r = self.submit(name=f"{location}.jpg", file_path=f"/media/{location}.jpg", location=location)
            self.assertEqual(r.returncode, 0, r.stderr)
        for location in ("12 Main Street", "40.7484, -73.9857", "ShopRite, our client"):
            r = self.submit(location=location)
            self.assertEqual(r.returncode, 2, location)
            self.assertIn("error:", r.stderr)

    def test_validation(self):
        r = self.submit(shot_angle="sideways")
        self.assertEqual(r.returncode, 2)
        r = self.submit(media_type="gif")
        self.assertEqual(r.returncode, 2)
        r = self.submit(sha256="xyz")
        self.assertEqual(r.returncode, 2)
        r = self.submit(metadata_json="{bad")
        self.assertEqual(r.returncode, 2)

    def test_same_filename_warns_and_is_not_auto_approved(self):
        item_id = self.add_item(name="DJI_0009.JPG")
        r = self.submit(bot="rex", name="DJI_0009.JPG", file_path="/elsewhere/DJI_0009.JPG")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(item_id, json.loads(r.stdout)["warning"])
        rep = json.loads(run("ingest-inbox", "--owner-myra", "--auto-approve-new", "--json", db_dir=self.dir).stdout)
        self.assertEqual(rep["left_pending"][0]["reason"], "same filename elsewhere")
        self.assertEqual(self.count("media_items"), 1)

    def test_aliases(self):
        r = run("submit-new", "--bot", "myra", "--source-system", "nas", "--source-path", "/nas/x.jpg",
                "--media-type", "still", "--view-type", "nadir", "--privacy-status", "cleared",
                db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(next((self.dir / "inbox/findings").glob("*.json")).read_text())
        self.assertEqual(data["payload"]["file_path"], "/nas/x.jpg")
        self.assertEqual(data["payload"]["filename"], "x.jpg")
        self.assertEqual(data["payload"]["media_type"], "photo")
        self.assertEqual(data["payload"]["shot_angle"], "nadir")
        self.assertEqual(data["payload"]["clearance_status"], "cleared")

    def test_submit_correction(self):
        item_id = self.add_item()
        r = run("submit-correction", "--bot", "cody", "--target", item_id, "--reason", "faces visible",
                "--patch", '{"clearance_status": "needs-blur", "review_note": "two faces"}', "--json",
                db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(list((self.dir / "inbox/corrections").glob("*.json"))), 1)
        for bad in ('[1]', '{"item_id": "x"}', '{"qc_status": "great"}', '{}', 'nope'):
            r = run("submit-correction", "--bot", "cody", "--target", item_id, "--reason", "r",
                    "--patch", bad, db_dir=self.dir)
            self.assertEqual(r.returncode, 2, bad)
        r = run("submit-correction", "--bot", "cody", "--target", "missing", "--reason", "r",
                "--patch", '{"qc_status": "fail"}', db_dir=self.dir)
        self.assertEqual(r.returncode, 2)
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT clearance_status FROM media_items").fetchone()[0], "unchecked")
        c.close()


class TestOwnerFlow(Base):
    def test_ingest_without_auto_then_approve(self):
        self.submit()
        r = run("ingest-inbox", "--owner-myra", "--json", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(json.loads(r.stdout)["ingested"]), 1)
        self.assertEqual(self.count("media_items"), 0)
        self.assertEqual(len(list((self.dir / "inbox/processed").glob("*.json"))), 1)
        self.assertEqual(len(list((self.dir / "inbox/findings").glob("*.json"))), 0)
        q = json.loads(run("review-queue", "--owner-myra", "--json", db_dir=self.dir).stdout)
        self.assertEqual(len(q), 1)
        r = run("approve-submission", "--owner-myra", q[0]["id"][:8], "--json", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.count("media_items"), 1)
        r = run("approve-submission", "--owner-myra", q[0]["id"], db_dir=self.dir)
        self.assertEqual(r.returncode, 2)

    def test_correction_approve_and_notes_fts(self):
        item_id = self.add_item(description="rooftop")
        run("submit-correction", "--bot", "cody", "--target", item_id, "--reason", "plate",
            "--patch", '{"clearance_status": "needs-blur", "review_note": "license plate zqx"}', db_dir=self.dir)
        run("ingest-inbox", "--owner-myra", db_dir=self.dir)
        q = json.loads(run("review-queue", "--owner-myra", "--json", db_dir=self.dir).stdout)
        self.assertEqual(q[0]["submission_type"], "correction")
        r = run("approve-submission", "--owner-myra", q[0]["id"], "--note", "ok", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        got = json.loads(run("get", item_id, "--json", db_dir=self.dir).stdout)
        self.assertEqual(got["clearance_status"], "needs-blur")
        self.assertEqual(got["review_notes"][0]["bot"], "cody")
        rows = json.loads(run("query", "--q", "zqx", "--json", db_dir=self.dir).stdout)
        self.assertEqual([x["item_id"] for x in rows], [item_id])
        c = sqlite3.connect(self.db)
        before, after = c.execute("SELECT before_json, after_json FROM audit_log WHERE action='update'").fetchone()
        self.assertEqual(json.loads(before)["clearance_status"], "unchecked")
        self.assertEqual(json.loads(after)["clearance_status"], "needs-blur")
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("UPDATE review_notes SET note = 'x'")
        c.close()

    def test_reject(self):
        self.submit()
        run("ingest-inbox", "--owner-myra", db_dir=self.dir)
        sid = json.loads(run("review-queue", "--owner-myra", "--json", db_dir=self.dir).stdout)[0]["id"]
        r = run("reject-submission", "--owner-myra", sid, "--note", "duplicate angle", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        c = sqlite3.connect(self.db)
        self.assertEqual(c.execute("SELECT status FROM submissions").fetchone()[0], "rejected")
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("UPDATE submissions SET status = 'approved'")
        with self.assertRaises(sqlite3.DatabaseError):
            c.execute("DELETE FROM submissions")
        c.close()
        self.assertEqual(self.count("media_items"), 0)

    def test_auto_approve_leaves_duplicates_pending(self):
        self.add_item(name="a.jpg", src_id="s1")
        # bypass submit-new duplicate check by dropping a file directly
        (self.dir / "inbox/findings/manual.json").write_text(json.dumps({
            "submission_id": "m1", "submitted_by_bot": "x", "submitted_at": C.utc_now(),
            "payload": {"source_system": "nas", "file_path": "/other/a.jpg", "filename": "a2.jpg",
                        "media_type": "photo", "src_id": "s1"}}))
        r = run("ingest-inbox", "--owner-myra", "--auto-approve-new", "--json", db_dir=self.dir)
        rep = json.loads(r.stdout)
        self.assertEqual(len(rep["left_pending"]), 1)
        self.assertEqual(self.count("media_items"), 1)

    def test_bad_inbox_file_reported(self):
        (self.dir / "inbox/findings/broken.json").write_text("{not json")
        r = run("ingest-inbox", "--owner-myra", "--json", db_dir=self.dir)
        self.assertEqual(r.returncode, 5)
        self.assertEqual(len(json.loads(r.stdout)["errors"]), 1)
        self.assertTrue((self.dir / "inbox/findings/broken.json").exists())

    def test_import_json(self):
        src = self.dir / "seed.json"
        src.write_text(json.dumps([
            {"source_system": "onedrive", "source_path": "/od/1.jpg", "filename": "1.jpg", "media_type": "still",
             "project": "milltown", "view_type": "nadir", "location": "Milltown", "added_by_bot": "myra"},
            {"source_system": "onedrive", "file_path": "/od/1.jpg", "filename": "1-copy.jpg", "media_type": "photo"},
            {"source_system": "onedrive", "file_path": "/od/2.mp4", "filename": "2.mp4", "media_type": "video",
             "shot_angle": "orbit", "review_note": "keeper"},
            {"source_system": "mars", "file_path": "/od/3.jpg", "filename": "3.jpg", "media_type": "photo"},
        ]))
        r = run("import-json", "--owner-myra", str(src), "--json", db_dir=self.dir)
        rep = json.loads(r.stdout)
        self.assertEqual(len(rep["inserted"]), 2)
        self.assertEqual(len(rep["duplicates"]), 1)
        self.assertEqual(len(rep["invalid"]), 1)
        self.assertEqual(r.returncode, 5)
        self.assertEqual(self.count("media_items"), 2)
        self.assertEqual(self.count("review_notes"), 1)


class TestQuery(Base):
    def setUp(self):
        super().setUp()
        src = self.dir / "seed.json"
        src.write_text(json.dumps([
            {"source_system": "onedrive", "file_path": "/od/North Munn/DJI_0179.MP4", "filename": "DJI_0179.MP4",
             "media_type": "video", "project_slug": "north-munn", "shoot_id": "261109", "loc_id": "L001",
             "location_label": "North Munn Avenue", "shot_angle": "orbit", "description": "antenna orbit",
             "pp_id": "PP-NM-L001-261109-V01", "clearance_status": "cleared", "client_status": "self-initiated",
             "qc_status": "pass", "src_id": "od-179"},
            {"source_system": "box-staging", "file_path": "/workspace/staging/hero-v5-pack/07-milltown/M01.jpg",
             "filename": "M01.jpg", "media_type": "photo", "project_slug": "hero-v5", "shoot_id": "261201",
             "location_label": "Milltown", "shot_angle": "nadir", "description": "water tower from above",
             "clearance_status": "needs-cody", "tags": "watertower, seal"},
        ]))
        run("import-json", "--owner-myra", str(src), db_dir=self.dir)

    def q(self, *args):
        r = run("query", *args, "--json", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_filters(self):
        self.assertEqual(len(self.q()), 2)
        self.assertEqual([r["filename"] for r in self.q("--q", "antenna")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--q", "DJI_0179")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--q", "PP-NM-L001")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--q", "watertower")], ["M01.jpg"])
        self.assertEqual([r["filename"] for r in self.q("--shoot", "2611")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--location", "milltown")], ["M01.jpg"])
        self.assertEqual([r["filename"] for r in self.q("--location", "L001")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--ppid", "PP-NM")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--path", "07-milltown")], ["M01.jpg"])
        self.assertEqual([r["filename"] for r in self.q("--src-id", "od-179")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--project", "north")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--shot-angle", "nadir")], ["M01.jpg"])
        self.assertEqual([r["filename"] for r in self.q("--qc-status", "pass")], ["DJI_0179.MP4"])
        self.assertEqual([r["filename"] for r in self.q("--clearance-status", "needs-cody")], ["M01.jpg"])
        self.assertEqual([r["filename"] for r in self.q("--client-status", "self-initiated")], ["DJI_0179.MP4"])
        self.assertEqual(len(self.q("--q", "orbit", "--shoot", "261201")), 0)

    def test_fts_injection_safe(self):
        for bad in ['"', 'a" OR b', "NEAR(", "*", "()"]:
            r = run("query", "--q", bad, "--json", db_dir=self.dir)
            self.assertIn(r.returncode, (0, 2), bad)

    def test_get(self):
        for key in ("od-179", "PP-NM-L001-261109-V01", "/od/North Munn/DJI_0179.MP4"):
            r = run("get", key, "--json", db_dir=self.dir)
            self.assertEqual(r.returncode, 0, key)
            self.assertEqual(json.loads(r.stdout)["filename"], "DJI_0179.MP4")
        self.assertEqual(run("get", "nope", db_dir=self.dir).returncode, 1)

    def test_stats(self):
        st = json.loads(run("stats", "--json", db_dir=self.dir).stdout)
        self.assertEqual(st["media_items"], 2)
        self.assertEqual(st["by_shot_angle"], {"nadir": 1, "orbit": 1})


class TestExport(Base):
    def test_empty_export(self):
        r = run("export-all", "--owner-myra", db_dir=self.dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.dir / "vault/_Index.md").exists())
        self.assertTrue((self.dir / "vault/Corrections-Queue.md").exists())
        self.assertEqual((self.dir / "exports/media_items.csv").read_text().strip().count("\n"), 0)
        self.assertEqual(json.loads((self.dir / "exports/notion-sync-payload.json").read_text())["row_count"], 0)
        self.assertEqual(self.count("sync_log"), 3)

    def test_vault_deterministic_and_stale_removed(self):
        item_id = self.add_item(project="north-munn", shoot="261109", description="roof | pipe")
        run("export-all", "--owner-myra", db_dir=self.dir)
        v = self.dir / "vault"
        item_md = (v / "items" / f"{item_id}.md").read_text()
        self.assertIn("[[shoots/north-munn-261109]]", item_md)
        self.assertIn(f"item_id: \"{item_id}\"", item_md)
        shoot_md = (v / "shoots/north-munn-261109.md").read_text()
        self.assertIn(f"[[items/{item_id}\\|DJI_0001.JPG]]", shoot_md)
        self.assertIn("roof \\| pipe", shoot_md)
        self.assertIn("[[shoots/north-munn-261109]]", (v / "_Index.md").read_text())
        snap1 = {p.relative_to(v).as_posix(): p.read_text() for p in v.rglob("*.md")}
        run("export-all", "--owner-myra", db_dir=self.dir)
        snap2 = {p.relative_to(v).as_posix(): p.read_text() for p in v.rglob("*.md")}
        strip = lambda d: {k: "\n".join(l for l in t.splitlines() if not l.startswith(("generated_at:", "Last exported")))
                           for k, t in d.items()}
        self.assertEqual(strip(snap1), strip(snap2))
        # stale files removed
        (v / "items/stale.md").write_text("x")
        (v / "shoots/stale.md").write_text("x")
        run("submit-correction", "--bot", "uni", "--target", item_id, "--reason", "wrong angle",
            "--patch", '{"shot_angle": "nadir"}', db_dir=self.dir)
        run("export-all", "--owner-myra", db_dir=self.dir)
        self.assertFalse((v / "items/stale.md").exists())
        self.assertFalse((v / "shoots/stale.md").exists())
        self.assertIn("wrong angle", (v / "Corrections-Queue.md").read_text())
        csv_text = (self.dir / "exports/media_items.csv").read_text()
        self.assertTrue(csv_text.startswith("item_id,src_id,sha256,pp_id"))
        notion = json.loads((self.dir / "exports/notion-sync-payload.json").read_text())
        self.assertEqual(notion["pages"][0]["properties"]["kevin_approved"], False)


if __name__ == "__main__":
    unittest.main()
