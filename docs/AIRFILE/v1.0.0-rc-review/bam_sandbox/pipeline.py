"""
Sandboxed end-to-end BAM Media Pipeline runner (Steps 0 through 14 / S0..S10).
Operates strictly inside a temp/sandbox root directory mirroring:
  N_MediaPipeliNe/
  G_OriginalMedia/
  M_Medialibrary/
  K_Personal/
  A_Archives/
  T_Transfer/

Logs every blocker/workaround encountered dynamically so our report cites
exact empirical evidence from running the real workflow.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import shutil
import sqlite3
import unicodedata
from pathlib import Path
from typing import Optional

import identifiers as ids_mod
import schema_sqlite


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class BamPipelineSandbox:
    def __init__(self, root: Path, layout_mode: str = "spec_04", seed_version: str = "H4C"):
        self.root = Path(root)
        self.layout_mode = layout_mode  # 'spec_04' or 'lightroom_kevin'
        self.shares = {
            "inbox_current": self.root / "N_MediaPipeliNe" / "01-inbox" / "current",
            "inbox_hist": self.root / "N_MediaPipeliNe" / "01-inbox" / "historical",
            "orig": self.root / "G_OriginalMedia",
            "lib": self.root / "M_Medialibrary",
            "personal": self.root / "K_Personal",
            "archives": self.root / "A_Archives",
            "transfer": self.root / "T_Transfer",
            "admin": self.root / "N_MediaPipeliNe" / "admin",
        }
        for p in self.shares.values():
            p.mkdir(parents=True, exist_ok=True)

        self.db_path = self.shares["admin"] / "identifier_registry.sqlite"
        self.conn = schema_sqlite.init_db(self.db_path)
        self.blockers: list[dict] = []
        self.ver_reg = ids_mod.PipelineVersionRegistry()
        self.active_version_id = seed_version
        self._seed_metadata()

    def log_blocker(self, code: str, stage: str, issue: str, workaround: str):
        self.blockers.append({
            "code": code,
            "stage": stage,
            "issue": issue,
            "workaround": workaround,
        })

    def _seed_metadata(self):
        ts = now_iso()
        formats = [
            ("TT", "1.0.0", ids_mod.TT_REGEX.pattern, "TT-ID v0.9", "active"),
            ("TMP", "1.0.0", r"^TMP-[A-Za-z][0-9]{4}-[A-Za-z]{2}-[0-9]{2}[A-Z][0-9]{2}-[A-Z0-9]{4}-[0-9][A-Z][0-9]{4}[A-Z]$", "TMP v0.9", "active"),
            ("WEBID", "1.0.0", r"^W-[0-9A-HJ-NP-TV-Z]{8}-[A-Z]$", "WEBID v0.9", "active"),
            ("PPID", "1.0.0", ids_mod.PPID_REGEX.pattern, "Merged Website PPID v0.9", "active"),
            ("IVID", "1.0.0", r"^W-[0-9A-HJ-NP-TV-Z]{8}-[A-Z]_IV[0-9]{2}$", "IVID v0.9", "active"),
            ("DERIV", "1.0.0", r"^W-[0-9A-HJ-NP-TV-Z]{8}-[A-Z]_.+$", "Derivative v0.9", "active"),
            ("JOB", "1.0.0", r"^(BAM|PER)-.+$", "Job ID", "active"),
            ("DSET", "1.0.0", r"^(BAM|PER)-.+_D[0-9]{2}$", "Delivery set", "active"),
            ("CKO", "1.0.0", r"^CKO-[0-9A-HJ-NP-TV-Z]{8}-[A-Z]$", "Check-out ID", "active"),
            ("ARC", "1.0.0", r"^ARC-[0-9]{4}-[0-9]{5}-[A-Z]$", "Archive ID", "active"),
            ("DOCID", "1.0.0", r"^DOC-[0-9]{7}-[A-Z]$", "Document ID", "active"),
        ]
        for fam, ver, rx, desc, st in formats:
            self.conn.execute(
                "INSERT OR IGNORE INTO ids_id_format (family, format_version, pattern_regex, description, status, effective_from, approved_by) VALUES (?,?,?,?,?,?,?)",
                (fam, ver, rx, desc, st, ts, "sandbox-init"),
            )
        counters = [
            ("tt_seq", "TT", 1, 259_999, 0),
            ("ppid_seq", "PPID", 1, 9_999, 0),
            ("tmp_seq", "TMP", 1, 99_999, 0),
            ("arc_seq_2026", "ARC", 1, 99_999, 0),
            ("doc_seq", "DOCID", 1, 9_999_999, 0),
        ]
        for name, fam, nv, mv, tr in counters:
            self.conn.execute(
                "INSERT OR IGNORE INTO ids_counter (counter_name, family, next_value, max_value, warn_at_pct, training, updated_at) VALUES (?,?,?,?,?,?,?)",
                (name, fam, nv, mv, 80, tr, ts),
            )
        # Seed pipeline version 1.0.0
        self.conn.execute(
            "INSERT OR IGNORE INTO ids_pipeline_version (semver, change_type, version_id, middle_char, assigned_at, assigned_by, note) VALUES (?,?,?,?,?,?,?)",
            ("1.0.0", "first", self.active_version_id, self.active_version_id[1], ts, "sandbox", "Initial pipeline release"),
        )
        self.conn.commit()

    def _format_id(self, family: str) -> int:
        row = self.conn.execute("SELECT format_id FROM ids_id_format WHERE family=? AND status='active'", (family,)).fetchone()
        return row["format_id"]

    def _next_seq(self, counter_name: str) -> int:
        row = self.conn.execute("SELECT next_value, max_value FROM ids_counter WHERE counter_name=?", (counter_name,)).fetchone()
        val = row["next_value"]
        if row["max_value"] is not None and val > row["max_value"]:
            raise OverflowError(f"Counter {counter_name} exhausted at {row['max_value']}!")
        self.conn.execute(
            "UPDATE ids_counter SET next_value=?, updated_at=? WHERE counter_name=?",
            (val + 1, now_iso(), counter_name),
        )
        return val

    def _audit(self, actor: str, action: str, target_uid: Optional[str], after: dict):
        # Compute prev_hash chain in application layer (since v0.8 SQL lacks trigger!)
        prev = self.conn.execute("SELECT row_hash FROM ids_audit_log ORDER BY audit_seq DESC LIMIT 1").fetchone()
        prev_hash = prev["row_hash"] if prev else "0" * 64
        payload = json.dumps({"prev": prev_hash, "actor": actor, "action": action, "target": target_uid, "after": after}, sort_keys=True)
        row_hash = ids_mod.sha256_bytes(payload.encode("utf-8"))
        self.conn.execute(
            "INSERT INTO ids_audit_log (at, actor, action, target_uid, after_json, prev_hash, row_hash) VALUES (?,?,?,?,?,?,?)",
            (now_iso(), actor, action, target_uid, json.dumps(after), prev_hash, row_hash),
        )

    def _insert_identifier(
        self,
        id_value: str,
        family: str,
        sha256: Optional[str] = None,
        minted_by: str = "id_service",
        device_id: str = "hetzner-primary",
        request_id: Optional[str] = None,
        status: str = "active",
    ) -> str:
        req = request_id or ids_mod.uuidv7()
        # Idempotency check
        existing = self.conn.execute("SELECT id_uid FROM ids_identifier WHERE request_id=?", (req,)).fetchone()
        if existing:
            return existing["id_uid"]
        uid = ids_mod.uuidv7()
        self.conn.execute(
            """INSERT INTO ids_identifier
               (id_uid, id_value, id_norm, family, format_id, sha256, status, minted_by, minted_at, device_id, request_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (uid, id_value, id_value.upper(), family, self._format_id(family), sha256, status, minted_by, now_iso(), device_id, req),
        )
        self._audit(minted_by, f"mint_{family}", uid, {"id_value": id_value, "sha256": sha256})
        return uid

    def _add_link(self, from_uid: str, to_uid: str, rel: str, created_by: str = "id_service") -> str:
        luid = ids_mod.uuidv7()
        self.conn.execute(
            "INSERT INTO ids_link (link_uid, from_uid, to_uid, rel, created_at, created_by) VALUES (?,?,?,?,?,?)",
            (luid, from_uid, to_uid, rel, now_iso(), created_by),
        )
        return luid

    # ---------------- Pipeline Stages ----------------

    def step0_inventory(self, source_dir: Path) -> list[dict]:
        """Gate 1: read-only, mints nothing."""
        rows = []
        dec15_prefixes = ("REHP_", "rehp_", "REINS_", "CP_", "runb_", "STT_", "INSP_", "UINS_", "hyperss_", "stt_hyper", "PANO_", "REOT_")
        for f in sorted(source_dir.rglob("*")):
            if not f.is_file():
                continue
            st = f.stat()
            hint = next((p for p in dec15_prefixes if f.name.startswith(p)), None)
            rows.append({
                "path": str(f),
                "name": f.name,
                "ext": f.suffix.lower(),
                "bytes": st.st_size,
                "mtime": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat(timespec="seconds"),
                "category_hint": hint,
            })
        return rows

    def step2_to_5_intake_and_tmp(
        self,
        source_dir: Path,
        source_name: str,
        run_id: str,
        lldl: str = "KQ7P",
        device_id: str = "hetzner-primary",
        media_exts: tuple[str, ...] = (".jpg", ".jpeg", ".dng", ".mp4", ".mov", ".tif", ".tiff", ".heic", ".png", ".psd"),
        sidecar_exts: tuple[str, ...] = (".xmp", ".srt", ".lrf", ".thm"),
    ) -> dict:
        """
        Runs S1 (copy to inbox + IntakeTag), S2 (SHA-256 + exact dup check),
        TT-ID assignment (first run only), and S3 (TMP + companion_of sidecars).
        """
        inbox_run = self.shares["inbox_current"] / source_name / run_id
        inbox_run.mkdir(parents=True, exist_ok=True)
        files = sorted(f for f in source_dir.rglob("*") if f.is_file())
        media_files = [f for f in files if f.suffix.lower() in media_exts]
        sidecar_files = [f for f in files if f.suffix.lower() in sidecar_exts]
        other_files = [f for f in files if f.suffix.lower() not in media_exts + sidecar_exts]

        # Batch sizing check (spec 4.5: batch 5..600)
        if 0 < len(media_files) < 5:
            self.log_blocker(
                "TMP_BATCH_UNDER_5", "S3",
                f"Batch has {len(media_files)} media files (<5 minimum; spec waits up to 24h).",
                "Bypassed 24h wait in sandbox so urgent small shoots are testable.",
            )
        elif len(media_files) > 600:
            self.log_blocker(
                "TMP_BATCH_OVER_600", "S3",
                f"Batch has {len(media_files)} media files (>600 max; >676 overflows AA..ZZ pos!).",
                "Chunked into sub-batches of 600.",
            )

        summary = {
            "run_id": run_id,
            "intake_count": 0,
            "unique_media": 0,
            "exact_duplicates": 0,
            "zero_byte_files": 0,
            "sidecars_linked": 0,
            "sidecars_orphaned": 0,
            "unrecognized_files": [f.name for f in other_files],
            "case_collisions": [],
            "tt_ids": [],
            "tmp_ids": [],
            "media_map": {},  # stem_lower -> (sha256, tt_uid, tmp_uid)
        }

        seen_rel_lower: dict[str, str] = {}
        batch_no = 1
        pos_idx = 0
        today_yymdd = f"26{ids_mod.TMP_MONTH_MAP[12]}21"

        for f in files:
            rel = f.relative_to(source_dir)
            rel_norm = unicodedata.normalize("NFC", str(rel).replace("\\", "/"))
            if rel_norm.lower() in seen_rel_lower and seen_rel_lower[rel_norm.lower()] != rel_norm:
                summary["case_collisions"].append((seen_rel_lower[rel_norm.lower()], rel_norm))
            seen_rel_lower[rel_norm.lower()] = rel_norm

            # S1 copy to inbox (never touch source!)
            dst = inbox_run / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dst)
            intake_tag = ids_mod.uuidv7()
            data = dst.read_bytes()
            sha = ids_mod.sha256_bytes(data)
            summary["intake_count"] += 1

            if len(data) == 0:
                summary["zero_byte_files"] += 1
                self.log_blocker(
                    "ZERO_BYTE_CONTENT", "S2",
                    f"0-byte file {f.name} hashes to empty SHA-256 ({sha[:12]}...) and v0.8 SQL accepts it!",
                    "Recorded in content table and flagged to review_queue so the defect is surfaced.",
                )

            existing_content = self.conn.execute("SELECT sha256, bytes FROM ids_content WHERE sha256=?", (sha,)).fetchone()
            existing_ingested = self.conn.execute(
                "SELECT 1 FROM ids_identifier WHERE sha256=? AND family IN ('TT','TMP') LIMIT 1", (sha,)
            ).fetchone()
            if existing_content is not None and existing_ingested is None and existing_content["bytes"] is None:
                self.log_blocker(
                    "PRECURSOR_POISONS_EXACT_DUP_CHECK", "S2",
                    f"Pre-pipeline PPID already registered {sha[:12]}... in `ids.content`, causing a naive S2 `EXISTS(ids.content)` check to falsely skip minting TT-ID and TMP on the file's real first pipeline arrival!",
                    "Checked `EXISTS(ids_identifier WHERE family IN ('TT','TMP'))` instead of `ids_content` alone, and backfilled `bytes` & `mime_type` on the stub content row.",
                )
                self.conn.execute(
                    "UPDATE ids_content SET bytes=?, mime_type=? WHERE sha256=?",
                    (len(data), f.suffix.lower().lstrip("."), sha),
                )
                is_exact_dup = False
            else:
                is_exact_dup = existing_content is not None
            if existing_content is None:
                self.conn.execute(
                    "INSERT INTO ids_content (sha256, bytes, mime_type, first_seen_at) VALUES (?,?,?,?)",
                    (sha, len(data), f.suffix.lower().lstrip("."), now_iso()),
                )
            self.conn.execute(
                "INSERT INTO ids_intake (intake_tag, sha256, source_path, source_system, device_id, received_at, duplicate_of) VALUES (?,?,?,?,?,?,?)",
                (intake_tag, sha, rel_norm, source_name, device_id, now_iso(), sha if is_exact_dup else None),
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO ids_file_location (sha256, storage, path, device_id, verified_at, status) VALUES (?,?,?,?,?,?)",
                (sha, "inbox", f"{source_name}/{run_id}/{rel_norm}", device_id, now_iso(), "present"),
            )

            # Skip minting TT-ID / TMP for sidecars here; link them in second pass
            if f.suffix.lower() in sidecar_exts:
                continue

            if is_exact_dup:
                summary["exact_duplicates"] += 1
                # Link intake as duplicate of existing content's TT-ID (no new seq!)
                existing_tt = self.conn.execute(
                    "SELECT id_uid FROM ids_identifier WHERE sha256=? AND family='TT' LIMIT 1", (sha,)
                ).fetchone()
                if existing_tt:
                    summary["media_map"][f.stem.lower()] = (sha, existing_tt["id_uid"], None)
                continue

            if f.suffix.lower() not in media_exts:
                # Non-media file in media inbox (e.g., .drp, .prproj, .txt, .json)
                self.conn.execute(
                    "INSERT INTO ids_review_queue (review_uid, intake_tag, reason, state, opened_at) VALUES (?,?,?,?,?)",
                    (ids_mod.uuidv7(), intake_tag, f"unrecognized-ext:{f.suffix.lower()}", "open", now_iso()),
                )
                continue

            # Assign TT-ID (first run only)
            tt_seq = self._next_seq("tt_seq")
            tt_info = ids_mod.mint_tt_id(tt_seq, self.active_version_id)
            tt_uid = self._insert_identifier(tt_info["id_value"], "TT", sha256=sha, device_id=device_id)
            self.conn.execute(
                """INSERT INTO ids_tt_item
                   (id_uid, first_run_id, pipeline_stage, seq_val, seq_letter, version_id, check_char, random_part, relation_status)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (tt_uid, run_id, "S3", tt_info["seq_val"], tt_info["seq_letter"],
                 tt_info["version_id"], tt_info["check_char"], tt_info["random_part"], "none"),
            )
            summary["tt_ids"].append(tt_info)

            # Assign TMP (does NOT rename file!)
            if pos_idx >= 600:
                batch_no += 1
                pos_idx = 0
            p1, p2 = divmod(pos_idx, 26)
            pos_str = ids_mod.ALPHA26[p1] + ids_mod.ALPHA26[p2]
            batch_str = f"A{batch_no:04d}"
            tmp_seq = self._next_seq("tmp_seq")
            tmp_val = ids_mod.mint_tmp(batch_str, pos_str, today_yymdd, lldl, tmp_seq, "N")
            tmp_uid = self._insert_identifier(tmp_val, "TMP", sha256=sha, device_id=device_id)
            self.conn.execute(
                "INSERT INTO ids_tmp_id (id_uid, batch, position, training) VALUES (?,?,?,0)",
                (tmp_uid, batch_str, pos_str),
            )
            pos_idx += 1
            summary["tmp_ids"].append(tmp_val)
            summary["unique_media"] += 1
            summary["media_map"][f.stem.lower()] = (sha, tt_uid, tmp_uid)

            if len(data) == 0:
                self.conn.execute(
                    "INSERT INTO ids_review_queue (review_uid, subject_uid, intake_tag, reason, state, opened_at) VALUES (?,?,?,?,?,?)",
                    (ids_mod.uuidv7(), tt_uid, intake_tag, "zero-byte-corrupt", "open", now_iso()),
                )

        # Second pass: link sidecars (.xmp, .srt, .lrf, .thm) via companion_of
        # Notice real-world snag: Lightroom writes `DJI_0001.xmp` for `DJI_0001.DNG` AND `DJI_0001.JPG`
        # AND Photoshop/CaptureOne writes `DJI_0001.DNG.xmp`!
        for sc in sidecar_files:
            stem = sc.stem.lower()
            # Handle double-extension sidecar like DJI_0001.DNG.xmp
            alt_stem = Path(sc.stem).stem.lower() if "." in sc.stem else stem
            sc_sha = ids_mod.sha256_bytes(sc.read_bytes())
            target = summary["media_map"].get(stem) or summary["media_map"].get(alt_stem)
            if target and target[2]:
                # Note v0.8 SQL bug: ids_link requires BOTH from_uid and to_uid to be rows in ids_identifier!
                # Sidecars do NOT get a TMP or TT-ID per spec 4.5 ("media only, not companions").
                # We have to mint an identifier wrapper row OR fail the FK constraint!
                try:
                    sc_uid = self._insert_identifier(f"SC-{sc_sha[:12].upper()}", "TMP", sha256=sc_sha, status="provisional")
                    self._add_link(sc_uid, target[2], "companion_of", "pipeline_s3")
                    summary["sidecars_linked"] += 1
                    if not hasattr(self, "_sc_blocker_logged"):
                        self._sc_blocker_logged = True
                        self.log_blocker(
                            "SIDECAR_FK_MISMATCH", "S3",
                            "Spec says sidecars get NO TMP/TT-ID and link via `companion_of`, but `ids.link.from_uid` has a FOREIGN KEY to `ids.identifier(id_uid)`!",
                            "Minted provisional `SC-<sha12>` wrapper row under family TMP in sandbox so `companion_of` FK succeeds. Real schema needs a `sidecar` family or nullable/intake FK!",
                        )
                except Exception as exc:
                    summary["sidecars_orphaned"] += 1
                    self.log_blocker("SIDECAR_LINK_FAIL", "S3", str(exc), "Skipped")
            else:
                summary["sidecars_orphaned"] += 1

        self.conn.commit()
        return summary

    def step6_promote_original(self, src_path: Path, sha256: str, classification: str, job_slug: str, capture_date: dt.date) -> Path:
        """
        S6 Promote original to G_OriginalMedia/ (write-once, verify SHA-256).
        Supports comparing `spec_04` layout vs Kevin's Lightroom layout!
        """
        if self.layout_mode == "spec_04":
            dest_dir = self.shares["orig"] / classification / f"{capture_date.year:04d}" / f"{capture_date.isoformat()}_{job_slug}"
        else:
            dest_dir = self.shares["orig"] / f"{capture_date.year:04d}" / capture_date.strftime("%y-%m") / capture_date.strftime("%y-%m-%d")
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src_path.name
        if not dest.exists():
            shutil.copy2(src_path, dest)
        verify_sha = ids_mod.sha256_bytes(dest.read_bytes())
        assert verify_sha == sha256, f"SHA-256 mismatch after promote: {dest}"
        rel = str(dest.relative_to(self.shares["orig"])).replace("\\", "/")
        self.conn.execute(
            "INSERT OR IGNORE INTO ids_file_location (sha256, storage, path, device_id, verified_at, status) VALUES (?,?,?,?,?,?)",
            (sha256, "g_originalmedia", rel, "bamnas", now_iso(), "present"),
        )
        self.conn.commit()
        return dest

    def step8_to_9_master_and_derivatives(self, sha256: str, tmp_uid: str, job_uid: str, is_video: bool = False) -> dict:
        """S8: Mint WEBID, retire TMP. S9: Derivatives + IVIDs (default render set)."""
        webid = ids_mod.mint_webid()
        w_uid = self._insert_identifier(webid, "WEBID", sha256=sha256)
        self.conn.execute("INSERT INTO ids_webid (id_uid, job_uid, finished_at) VALUES (?,?,?)", (w_uid, job_uid, now_iso()))
        self.conn.execute("UPDATE ids_tmp_id SET promoted_to=? WHERE id_uid=?", (w_uid, tmp_uid))
        self.conn.execute("UPDATE ids_identifier SET status='retired', retired_at=?, retired_reason='promoted_to_webid' WHERE id_uid=?", (now_iso(), tmp_uid))
        self._add_link(tmp_uid, w_uid, "promoted_to")

        derivs = []
        for rend, ext, w, h in [("1920w", "webp", 1920, 1080), ("thumb", "webp", 400, 225), ("proof", "jpg", 1200, 675)]:
            d_val = ids_mod.mint_derivative(webid, rend, ext)
            d_uid = self._insert_identifier(d_val, "DERIV", sha256=None)
            self.conn.execute("INSERT INTO ids_derivative (id_uid, parent_uid, rendition, width_px, height_px) VALUES (?,?,?,?,?)", (d_uid, w_uid, rend, w, h))
            self._add_link(d_uid, w_uid, "derivative_of")
            derivs.append(d_val)

        ivids = []
        if is_video:
            # Default render set per spec 4.6: 00, 03, 04, 07, 09, 20, 25, 29
            for code in (0, 3, 4, 7, 9, 20, 25, 29):
                iv_val = ids_mod.mint_ivid(webid, code)
                iv_uid = self._insert_identifier(iv_val, "IVID", sha256=None)
                self.conn.execute("INSERT INTO ids_ivid (id_uid, webid_uid, iv_code, timestamp_ms, frame_number) VALUES (?,?,?,?,?)", (iv_uid, w_uid, f"IV{code:02d}", code * 1000, code * 30))
                self._add_link(iv_uid, w_uid, "interval_of")
                ivids.append(iv_val)
        self.conn.commit()
        return {"webid": webid, "webid_uid": w_uid, "derivatives": derivs, "ivids": ivids}

    def mint_website_ppid(self, project: str, loc_code: str, shoot_code: str, role: str, sha256: Optional[str] = None, slot_id: Optional[str] = None) -> tuple[str, str]:
        seq = self._next_seq("ppid_seq")
        ppid = ids_mod.mint_ppid(project, loc_code, shoot_code, role, seq)
        if sha256 is not None:
            exists = self.conn.execute("SELECT 1 FROM ids_content WHERE sha256=?", (sha256,)).fetchone()
            if not exists:
                self.log_blocker(
                    "PPID_PRECURSOR_CONTENT_FK", "Step 12 (Pre-pipeline)",
                    "Pre-pipeline PPID mint with sha256 fails `FOREIGN KEY (sha256) REFERENCES ids.content(sha256)` because the pipeline has not ingested the file into `ids.content` yet!",
                    "Auto-registered a minimal `ids.content` stub row (bytes=NULL) so precursor PPID can store its SHA-256 for later linking — which in turn relies on `ids.content.bytes` being nullable!",
                )
                self.conn.execute(
                    "INSERT INTO ids_content (sha256, bytes, mime_type, first_seen_at) VALUES (?,NULL,?,?)",
                    (sha256, "unknown-precursor", now_iso()),
                )
        uid = self._insert_identifier(ppid, "PPID", sha256=sha256, minted_by="myra")
        self.conn.execute(
            """INSERT INTO ids_website_ppid
               (id_uid, project, loc_code, shoot_code, role, seq, qc_status, kevin_approved, live_on_site)
               VALUES (?,?,?,?,?,?,'pass',1,1)""",
            (uid, project.upper(), loc_code.upper(), shoot_code.upper(), role.upper(), seq),
        )
        if slot_id:
            self.conn.execute("INSERT OR IGNORE INTO ids_site_slot (slot_id, page, section, status) VALUES (?,?,?,?)", (slot_id, "home", "hero", "active"))
            self.conn.execute("INSERT INTO ids_site_slot_assignment (slot_id, position, ppid_uid, assigned_at, assigned_by) VALUES (?,?,?,?,?)", (slot_id, 1, uid, now_iso(), "myra"))
        self.conn.commit()
        return ppid, uid

    def link_precursor_ppid_to_webid(self, ppid_uid: str, webid_uid: str, ppid_value: str):
        self.conn.execute(
            "INSERT INTO ids_alias (alias_uid, alias_value, alias_norm, alias_family, target_uid, relation, created_at, status) VALUES (?,?,?,?,?,?,?,?)",
            (ids_mod.uuidv7(), ppid_value, ppid_value.upper(), "PPID", webid_uid, "precursor_of", now_iso(), "active"),
        )
        self._add_link(ppid_uid, webid_uid, "promoted_to", "id_service")
        self.conn.commit()

    def register_client_and_deliver(self, client_name: str, job_uid: str, job_code: Optional[str], webid_rows: list[tuple[str, str, str, str]], set_no: Optional[int] = None, large_pad: bool = False) -> dict:
        """
        Step 13: Client delivery with 5-char Crockford client code + 4-char deliv4.
        webid_rows: list of (webid_uid, tt_uid, sha256, ext)
        """
        cc = ids_mod.mint_client_code()
        self.conn.execute("INSERT INTO ids_client (client_code, client_name, intake_date) VALUES (?,?,?)", (cc, client_name, now_iso()))
        dno = self.conn.execute("SELECT COALESCE(MAX(delivery_no),0)+1 AS n FROM ids_delivery_set WHERE job_uid=?", (job_uid,)).fetchone()["n"]
        job_id_str = self.conn.execute("SELECT job_id FROM ids_job WHERE id_uid=?", (job_uid,)).fetchone()["job_id"]
        dset_id = f"{job_id_str}_D{dno:02d}"
        dset_uid = self._insert_identifier(dset_id, "DSET")
        self.conn.execute("INSERT INTO ids_delivery_set (id_uid, job_uid, delivery_no, delivered_at) VALUES (?,?,?,?)", (dset_uid, job_uid, dno, now_iso()))

        deliv4 = ids_mod.rand_crockford(4)
        pad = 5 if large_pad else 4
        expiry = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=30)).isoformat(timespec="seconds")
        delivered = []
        for idx, (w_uid, t_uid, sha, ext) in enumerate(webid_rows, start=1):
            fname = ids_mod.mint_client_delivery_filename(cc, deliv4, idx, ext, job_code=job_code, set_no=set_no, pad=pad)
            self.conn.execute(
                """INSERT INTO ids_client_delivery
                   (delivery_uid, client_code, client_deliv_id, seq, set_id, job_code, delivery_set_id, link_expiry, originals_flag)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (ids_mod.uuidv7(), cc, fname, idx, f"S{set_no:02d}" if set_no else None, job_code, dset_uid, expiry, 1 if ext.lower() == "dng" else 0),
            )
            # Crosswalk alias row linking client filename -> WEBID
            self.conn.execute(
                "INSERT INTO ids_alias (alias_uid, alias_value, alias_norm, alias_family, target_uid, relation, created_at, status) VALUES (?,?,?,?,?,?,?,?)",
                (ids_mod.uuidv7(), fname, fname.upper(), "CLIENT_DELIV", w_uid, "delivered_as", now_iso(), "active"),
            )
            self._add_link(w_uid, dset_uid, "delivered_in")
            delivered.append(fname)
        self.conn.commit()
        return {"client_code": cc, "delivery_set": dset_id, "expiry": expiry, "files": delivered}

    def close(self):
        self.conn.close()
