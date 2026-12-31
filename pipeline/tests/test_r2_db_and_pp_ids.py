from __future__ import annotations

import hashlib
import json
import os
import threading
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from pipeline.adapters.r2_db import R2DatabaseConnection
from pipeline.adapters.storage import GCSHttpTransport, PurePythonS3Client, build_storage, select_storage
from pipeline.air import derive, group, prep, publish, sync
from pipeline.air.identity import build_compiled_id, build_temp_id
from pipeline.air.journal import Journal
from pipeline.air.paths import journal_path
from pipeline.air.pp_ids import build_pp_id, ensure_pp_prefix, validate_pp_id


class _InMemoryR2Server:
    def __init__(self):
        self.objects: dict[tuple[str, str], bytes] = {}
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def _split(self):
                path = self.path.split("?", 1)[0].lstrip("/")
                parts = path.split("/", 1)
                bucket = parts[0]
                key = parts[1] if len(parts) > 1 else ""
                return bucket, key

            def do_PUT(self):
                assert "AWS4-HMAC-SHA256" in (self.headers.get("Authorization") or "")
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length)
                bucket, key = self._split()
                parent.objects[(bucket, key)] = body
                etag = hashlib.md5(body).hexdigest()
                self.send_response(200)
                self.send_header("ETag", f'"{etag}"')
                self.end_headers()

            def do_GET(self):
                assert "AWS4-HMAC-SHA256" in (self.headers.get("Authorization") or "")
                bucket, key = self._split()
                if "list-type=2" in self.path:
                    items = "".join(
                        f"<Contents><Key>{k}</Key><Size>{len(v)}</Size><ETag>\"ok\"</ETag></Contents>"
                        for (b, k), v in sorted(parent.objects.items())
                        if b == bucket
                    )
                    xml = (
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        f'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">{items}</ListBucketResult>'
                    ).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(xml)))
                    self.end_headers()
                    self.wfile.write(xml)
                    return
                data = parent.objects.get((bucket, key))
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("ETag", f'"{hashlib.md5(data).hexdigest()}"')
                self.end_headers()
                self.wfile.write(data)

            def do_HEAD(self):
                bucket, key = self._split()
                data = parent.objects.get((bucket, key))
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("ETag", f'"{hashlib.md5(data).hexdigest()}"')
                self.end_headers()

        self.httpd = HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.httpd.shutdown()
        self.httpd.server_close()


class PpIdsAndR2DatabaseTests(unittest.TestCase):
    def test_pp_id_hard_encodes_prefix_and_rejects_invalid(self):
        pp = build_pp_id("still", project="north-munn", place="K4p2", shoot="NG636", seq=7, sha256="abcdef123456")
        self.assertTrue(pp.startswith("PP-"))
        self.assertEqual(validate_pp_id(pp), pp)
        self.assertEqual(ensure_pp_prefix("L000123"), "PP-L000123")
        self.assertEqual(ensure_pp_prefix("PP-EXISTING"), "PP-EXISTING")
        with self.assertRaises(ValueError):
            validate_pp_id("TMP-1234")

    def test_prep_group_id_derive_persist_pp_ids_to_repository(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "input" / "east-orange").mkdir(parents=True)
            img = root / "input" / "east-orange" / "DJI_0001.JPG"
            Image.new("RGB", (120, 90), (40, 120, 200)).save(img, "JPEG")

            res = prep.scan(root)
            self.assertEqual(res["assets"], 1)
            repo_file = Path(res["identifier_repository"])
            self.assertTrue(repo_file.is_file())
            repo_data = json.loads(repo_file.read_text(encoding="utf-8"))
            from airfile.v1_ids import validate_tt_id
            kinds = {row["id_kind"] for row in repo_data["identifiers"]}
            self.assertIn("tt_id", kinds)
            self.assertNotIn("pp_id", kinds)
            self.assertIn("temp_id", kinds)
            tt_rows = [row for row in repo_data["identifiers"] if row["id_kind"] == "tt_id"]
            self.assertTrue(all(len(r["id_value"]) == 20 and validate_tt_id(r["id_value"]) for r in tt_rows))

            journal = Journal(journal_path(root))
            asset = journal.assets()[0]
            self.assertIsNone(asset["pp_id"])
            self.assertIsNone(asset["captured_at"])
            self.assertEqual(asset["workflow_state"], "NEEDS_TIMESTAMP_REVIEW")
            journal.update_asset(
                asset["temp_id"],
                captured_at="2026-12-11T15:00:00Z",
                latitude=40.76,
                longitude=-74.21,
                alt_text="Roof inspection",
                rights_status="cleared",
                approval_state="APPROVED",
            )
            journal.close()

            group.group_location(root)
            group.assign_ids(root)
            derive.derive(root, "Baron Aerial Media")

            journal = Journal(journal_path(root))
            try:
                all_ids = journal.identifiers()
                id_kinds = {row["id_kind"] for row in all_ids}
                self.assertTrue({"tt_id", "temp_id", "location_id", "place_code", "shoot_code", "compiled_id", "copy_id"} <= id_kinds)
                journal.export_identifier_repository(root)
            finally:
                journal.close()
            exported = json.loads((root / "exports" / "identifier-repository.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(exported["count"], 7)

    def test_r2_sigv4_publish_records_and_verifies_in_db(self):
        with TemporaryDirectory() as folder, _InMemoryR2Server() as srv:
            root = Path(folder)
            (root / "originals").mkdir(parents=True)
            (root / "Database").mkdir(parents=True)
            (root / "exports").mkdir(parents=True)
            orig = root / "originals" / "master.jpg"
            Image.new("RGB", (64, 48), (15, 80, 140)).save(orig, "JPEG")

            when = datetime(2026, 12, 11, 9, 0, 0)
            temp_id = build_temp_id("still", "R2T1", when, "AA", 1)
            pp_id = build_pp_id("still", project="TEST", place="K4P2", shoot="NG636", seq=1, sha256="deadbeef")
            compiled = build_compiled_id(when, 1, "LR2TEST", "still", "A01", "R2T1")
            journal = Journal(journal_path(root))
            journal.insert_asset(
                {
                    "temp_id": temp_id,
                    "pp_id": pp_id,
                    "media_kind": "still",
                    "original_name": "master.jpg",
                    "original_store": str(orig),
                    "sha256": hashlib.sha256(orig.read_bytes()).hexdigest(),
                    "compiled_id": compiled,
                    "location_id": "LR2TEST",
                    "captured_at": when.isoformat(),
                    "alt_text": "Commercial roof overview",
                    "rights_status": "cleared",
                    "approval_state": "APPROVED",
                    "workflow_state": "IDENTIFIED",
                }
            )
            journal.close()
            derive.derive(root, "Baron Aerial Media")

            journal = Journal(journal_path(root))
            copies = journal.query("SELECT * FROM asset_copies")
            journal.close()
            self.assertEqual(len(copies), 4)
            for c in copies:
                publish.approve_copy(root, c["copy_id"], c["sha256"], "Approved public still")

            env = {
                "AIR_STORAGE_PROVIDER": "s3",
                "R2_ENDPOINT": f"http://127.0.0.1:{srv.port}",
                "R2_BUCKET": "air-public-test",
                "R2_ACCESS_KEY_ID": "test-access",
                "R2_SECRET_ACCESS_KEY": "test-secret",
                "R2_REGION": "auto",
            }
            with patch.dict(os.environ, env, clear=False):
                conn = R2DatabaseConnection(
                    storage_client=PurePythonS3Client(
                        endpoint_url=env["R2_ENDPOINT"],
                        aws_access_key_id=env["R2_ACCESS_KEY_ID"],
                        aws_secret_access_key=env["R2_SECRET_ACCESS_KEY"],
                    )
                )
                health_before = conn.health_check(root, probe_remote=True)
                self.assertTrue(health_before["sqlite"]["reachable"])
                self.assertTrue(health_before["storage"]["reachable"])
                self.assertTrue(health_before["ready_for_remote_publish"])

                result = publish.publish(root)
                self.assertEqual(result["status"], "uploaded")
                self.assertEqual(result["public_objects"], 4)
                self.assertEqual(result["private_originals"], 0)
                self.assertEqual(result["recorded"], 4)
                self.assertTrue(all(k.startswith("bam/web/stills/") for (_, k) in srv.objects))

                verify_res = conn.verify_publications(root)
                self.assertEqual(verify_res["status"], "ok")
                self.assertEqual(verify_res["verified"], 4)

                # Snapshot includes publication_records and identifier_registry
                journal = Journal(journal_path(root))
                snap = sync.snapshot(journal, library_root=root)
                journal.close()
                self.assertEqual(len(snap["publication_records"]), 4)
                self.assertEqual(len(snap["public_copy_approvals"]), 4)
                self.assertGreaterEqual(len(snap["identifier_registry"]), 4)

                # Tamper remote bytes and ensure verify_publications catches it
                first_key = next(iter(srv.objects))
                srv.objects[first_key] = b"tampered"
                bad_verify = conn.verify_publications(root)
                self.assertEqual(bad_verify["status"], "mismatch")
                self.assertEqual(len(bad_verify["mismatches"]), 1)

    def test_gcs_http_transport_selection(self):
        sel = select_storage({"AIR_STORAGE_PROVIDER": "gcs", "GCS_BUCKET": "bam-gcs-test", "GCS_BEARER_TOKEN": "tok-123"})
        store = build_storage(sel)
        self.assertIsInstance(store.transport, GCSHttpTransport)

from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
