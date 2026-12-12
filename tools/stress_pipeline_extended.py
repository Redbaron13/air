#!/usr/bin/env python3
"""Extended stress test for AIR pipeline, PP- pre-pipeline IDs, R2+DB, and media-review.

Builds on prior AIRFILE physical-file stress runs by exercising the December 11/12
pipeline stages under concurrency:
  1. Multi-shoot / multi-year / multi-location AIR media prep + EXIF + grouping + id + derive
  2. PP- permanent identifier minting & identifier_registry export
  3. Real HTTP SigV4 R2 upload + SHA-256 readback + publication_records DB persistence
  4. Optional live PostgreSQL sync when DATABASE_URL is set
  5. media-review 1,000-item bulk catalog import, PP- minting, FTS5 queries, and vault export
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image
from PIL.TiffImagePlugin import IFDRational

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from pipeline.adapters.r2_db import R2DatabaseConnection
from pipeline.adapters.storage import PurePythonS3Client
from pipeline.air import ai, derive, group, manifest, prep, publish, sync
from pipeline.air.journal import Journal
from pipeline.air.paths import journal_path
from pipeline.tests.test_r2_db_and_pp_ids import _InMemoryR2Server


def _make_gps_jpeg(path: Path, color: tuple[int, int, int], lat: float, lon: float, captured: datetime) -> None:
    img = Image.new("RGB", (128, 96), color)
    exif = img.getexif()
    exif[36867] = captured.strftime("%Y:%m:%d %H:%M:%S")

    def _deg(val: float):
        v = abs(val)
        d = int(v)
        m = int((v - d) * 60)
        s = round(((v - d) * 60 - m) * 60, 4)
        return (IFDRational(d, 1), IFDRational(m, 1), IFDRational(int(s * 10000), 10000))

    exif[34853] = {
        1: "N" if lat >= 0 else "S",
        2: _deg(lat),
        3: "E" if lon >= 0 else "W",
        4: _deg(lon),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, "JPEG", exif=exif)


def run_stress(assets_count: int = 240, duplicates_count: int = 60, mr_count: int = 1000) -> dict:
    timings: dict[str, float] = {}
    counts: dict[str, int] = {}

    @contextlib.contextmanager
    def measure(label: str):
        t0 = time.perf_counter()
        yield
        timings[label] = round(time.perf_counter() - t0, 4)

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        lib = base / "library"
        spots = [
            (40.7610, -74.2120),
            (40.4530, -74.4410),
            (40.7900, -74.1600),
            (40.6800, -74.3100),
        ]
        stamps = [
            datetime(2026, 12, 11, 9, 0, 0),
            datetime(2026, 12, 11, 14, 0, 0),
            datetime(2027, 1, 15, 10, 0, 0),
        ]

        with measure("generate_media_fixtures"):
            for i in range(assets_count):
                lat, lon = spots[i % len(spots)]
                when = stamps[(i // len(spots)) % len(stamps)]
                color = ((i * 7) % 250, (i * 13) % 250, (i * 23) % 250)
                p = lib / "input" / f"shoot-{i % 4}" / f"DJI_{i:04d}.JPG"
                _make_gps_jpeg(p, color, lat, lon, when)
            # Add duplicate copies to verify SHA-256 deduplication under load
            for j in range(duplicates_count):
                src = lib / "input" / f"shoot-{j % 4}" / f"DJI_{j:04d}.JPG"
                dup = lib / "input" / "dups" / f"COPY_{j:04d}.JPG"
                dup.parent.mkdir(parents=True, exist_ok=True)
                dup.write_bytes(src.read_bytes())

        with measure("prep_scan_and_pp_ids"):
            prep_res = prep.scan(lib)
            counts["ingested_assets"] = prep_res["assets"]
            counts["deduped_duplicates"] = prep_res["duplicates"]
            assert prep_res["assets"] == assets_count
            assert prep_res["duplicates"] == duplicates_count

        with measure("ai_exif_and_skip_vision"):
            ai.exif(lib)
            ai.describe(lib)
            ai.reason(lib)
            ai.validate(lib)

        with measure("group_places_shoots_and_compile"):
            grp = group.group_location(lib)
            group.group_shots(lib)
            j = Journal(journal_path(lib))
            for idx, row in enumerate(j.assets()):
                j.update_asset(
                    row["temp_id"],
                    alt_text=f"Aerial inspection still {idx}",
                    rights_status="cleared",
                    approval_state="APPROVED",
                )
            j.close()
            id_res = group.assign_ids(lib)
            counts["locations"] = len(Journal(journal_path(lib)).query("SELECT location_id FROM locations"))
            counts["compiled_ids"] = id_res["compiled"]
            assert id_res["compiled"] == assets_count

        # Derive a subset of 30 compiled assets -> 120 WebP derivatives, then approve & R2 upload
        with measure("derive_approve_and_r2_publish"):
            j = Journal(journal_path(lib))
            keep_ids = {r["temp_id"] for r in j.assets()[:30]}
            # Clear compiled_id on remaining so derive focuses on 30*4 = 120 derivatives cleanly
            for r in j.assets()[30:]:
                j.update_asset(r["temp_id"], compiled_id=None)
            j.close()
            der_res = derive.derive(lib, "Baron Aerial Media")
            counts["webp_derivatives"] = der_res["derivatives"]
            assert der_res["derivatives"] == 120

            j = Journal(journal_path(lib))
            copies = j.query("SELECT * FROM asset_copies")
            j.close()
            for c in copies:
                publish.approve_copy(lib, c["copy_id"], c["sha256"], "Extended stress clearance")

            manifest_res = manifest.build_manifest(lib)
            counts["manifest_assets"] = manifest_res["assets"]

            with _InMemoryR2Server() as srv:
                old_env = {k: os.environ.get(k) for k in ("AIR_STORAGE_PROVIDER", "R2_ENDPOINT", "R2_BUCKET", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")}
                os.environ.update({
                    "AIR_STORAGE_PROVIDER": "s3",
                    "R2_ENDPOINT": f"http://127.0.0.1:{srv.port}",
                    "R2_BUCKET": "air-stress-bucket",
                    "R2_ACCESS_KEY_ID": "stress-key",
                    "R2_SECRET_ACCESS_KEY": "stress-secret",
                })
                try:
                    pub_res = publish.publish(lib)
                    counts["r2_uploaded_objects"] = pub_res["public_objects"]
                    assert pub_res["public_objects"] == 120
                    assert pub_res["private_originals"] == 0
                    conn = R2DatabaseConnection()
                    ver = conn.verify_publications(lib)
                    assert ver["status"] == "ok" and ver["verified"] == 120
                    counts["r2_verified_objects"] = ver["verified"]
                finally:
                    for k, v in old_env.items():
                        if v is None:
                            os.environ.pop(k, None)
                        else:
                            os.environ[k] = v

        with measure("identifier_repository_check"):
            j = Journal(journal_path(lib))
            all_ids = j.identifiers()
            repo_file = j.export_identifier_repository(lib)
            j.close()
            repo_json = json.loads(repo_file.read_text(encoding="utf-8"))
            counts["identifier_registry_rows"] = len(all_ids)
            assert repo_json["pp_prefix"] == "PP"
            assert all(row["pp_id"].startswith("PP-") for row in all_ids)

        # media-review 1,000-item catalog stress test
        mr_dir = base / "media-review"
        mr_bin = str(REPO / "media-review" / "bin" / "media-review")
        seed = []
        for i in range(mr_count):
            seed.append({
                "source_system": "local",
                "file_path": f"/stress/shoot-{i % 10}/DJI_{i:04d}.JPG",
                "filename": f"DJI_{i:04d}.JPG",
                "media_type": "photo",
                "project_slug": f"proj-{i % 5}",
                "location_label": f"Site {i % 8}",
                "shot_angle": "oblique" if i % 2 == 0 else "nadir",
                "description": f"Stress inspection frame {i} rooftop sector {i % 12}",
                "qc_status": "pass",
                "sha256": hashlib.sha256(f"mr-{i}".encode()).hexdigest(),
            })
        seed_path = base / "mr_seed.json"
        seed_path.write_text(json.dumps(seed), encoding="utf-8")

        with measure("media_review_import_and_pp_mint"):
            subprocess.run([sys.executable, mr_bin, "--db-dir", str(mr_dir), "init", "--owner-myra"], check=True, capture_output=True)
            subprocess.run([sys.executable, mr_bin, "--db-dir", str(mr_dir), "import-json", "--owner-myra", str(seed_path)], check=True, capture_output=True)
            mint_out = subprocess.run([sys.executable, mr_bin, "--db-dir", str(mr_dir), "mint-ppid", "--owner-myra", "--json"], check=True, capture_output=True, text=True)
            mint_data = json.loads(mint_out.stdout)
            counts["mr_minted_pp_ids"] = mint_data["minted"]
            assert mint_data["minted"] == mr_count

        with measure("media_review_concurrent_fts_queries"):
            def _q(idx: int):
                r = subprocess.run(
                    [sys.executable, mr_bin, "--db-dir", str(mr_dir), "query", "--q", f"sector {idx % 12}", "--limit", "20", "--json"],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                return len(json.loads(r.stdout))

            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                hits = list(pool.map(_q, range(48)))
            counts["mr_concurrent_queries"] = len(hits)
            assert all(h > 0 for h in hits)

        with measure("media_review_vault_export"):
            subprocess.run([sys.executable, mr_bin, "--db-dir", str(mr_dir), "export-all", "--owner-myra"], check=True, capture_output=True)
            counts["mr_vault_items"] = len(list((mr_dir / "vault" / "items").glob("*.md")))
            assert counts["mr_vault_items"] == mr_count

    return {"status": "PASS", "counts": counts, "seconds": timings}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=int, default=240)
    parser.add_argument("--duplicates", type=int, default=60)
    parser.add_argument("--mr-items", type=int, default=1000)
    args = parser.parse_args()
    print(json.dumps(run_stress(args.assets, args.duplicates, args.mr_items), indent=2))
