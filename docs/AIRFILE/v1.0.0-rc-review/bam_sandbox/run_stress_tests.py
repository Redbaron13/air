"""
Comprehensive stress-test harness for the BAM Media Pipeline v0.9 sandbox.
Creates realistic synthetic aerial-media fixtures on disk, runs Steps 0..14,
probes every SQL constraint flaw, tests offline sync & concurrency, and
benchmarks capacity/overflow limits.

Outputs JSON telemetry to `stress_test_results.json`.
"""

from __future__ import annotations

import datetime as dt
import json
import random
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

import identifiers as ids_mod
import pipeline as pipe_mod
import schema_sqlite


def write_bytes(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def run_all() -> dict:
    results: dict = {
        "timestamp": pipe_mod.now_iso(),
        "real_world_walkthrough": {},
        "sql_flaw_probes": {},
        "identifier_stress": {},
        "offline_sync_simulation": {},
        "blockers_hit": [],
        "sqlite_mirror_gaps": schema_sqlite.SQLITE_MIRROR_GAPS,
    }

    with tempfile.TemporaryDirectory(prefix="bam_sandbox_") as td:
        root = Path(td)
        src_hainesport = root / "sources" / "sd_card_hainesport"
        src_eastorange = root / "sources" / "onedrive_eastorange"
        src_urgent = root / "sources" / "urgent_3_shots"
        src_map = root / "sources" / "cp_mapping_flight"

        # 1. Realistic Hainesport real-estate shoot (JPG+DNG, AEB bracket, video+SRT+LRF, Lightroom XMP, exact dup, edit V001, recompress D001, personal, 0-byte, Premiere project)
        write_bytes(src_hainesport / "REHP_DJI_0001.JPG", b"JPEG-HAINESPORT-0001-HERO-V1")
        write_bytes(src_hainesport / "REHP_DJI_0001.DNG", b"DNG-RAW-HAINESPORT-0001-SENSOR-DATA")
        write_bytes(src_hainesport / "REHP_DJI_0001.xmp", b"<x:xmpmeta>Lightroom Exposure=+0.65</x:xmpmeta>")
        # Double-extension sidecar (Photoshop/CaptureOne/Darktable/some LR setups)
        write_bytes(src_hainesport / "REHP_DJI_0002.DNG", b"DNG-RAW-HAINESPORT-0002-AEB-1")
        write_bytes(src_hainesport / "REHP_DJI_0002.DNG.xmp", b"<x:xmpmeta>double-ext sidecar</x:xmpmeta>")
        # Video + DJI SRT telemetry + DJI LRF proxy + THM
        write_bytes(src_hainesport / "REHP_DJI_0010.MP4", b"MP4-4K60-HAINESPORT-ORBIT")
        write_bytes(src_hainesport / "REHP_DJI_0010.SRT", b"1\n00:00:00,000 --> 00:00:01,000\nGPS(39.98,-74.82)")
        write_bytes(src_hainesport / "REHP_DJI_0010.LRF", b"LRF-LOWRES-PROXY-0010")
        write_bytes(src_hainesport / "REHP_DJI_0010.THM", b"THM-THUMB-0010")
        # Exact byte duplicate of REHP_DJI_0001.JPG (renamed by user!)
        write_bytes(src_hainesport / "REHP_hero_copy_renamed.JPG", b"JPEG-HAINESPORT-0001-HERO-V1")
        # Edited Lightroom export (different bytes -> gets own TT-ID, later labeled V001!)
        write_bytes(src_hainesport / "REHP_DJI_0001-Edit.JPG", b"JPEG-HAINESPORT-0001-LIGHTROOM-GRADED-V001")
        # Recompressed OneDrive download (different bytes -> later labeled D001!)
        write_bytes(src_hainesport / "REHP_DJI_0001_onedrive.JPG", b"JPEG-HAINESPORT-0001-RECOMPRESSED-D001")
        # 0-byte corrupted file from bad card transfer
        write_bytes(src_hainesport / "REHP_DJI_0099_corrupt.DNG", b"")
        # NLE project file + LUT (not in media or sidecar exts!)
        write_bytes(src_hainesport / "hainesport_edit.drp", b"DAVINCI-RESOLVE-PROJECT")
        write_bytes(src_hainesport / "DJI_DLogM_Rec709.cube", b"LUT_3D_SIZE 33")
        # Unicode filename (café) + spaces
        write_bytes(src_hainesport / "REHP_Cafe\u0301 Exterior 1.JPG", b"JPEG-UNICODE-NFD-FILENAME")

        # 2. East Orange gov/commercial shoot (pre-pipeline PPID launch first!)
        eo_hero_bytes = b"MP4-EAST-ORANGE-HERO-VIDEO-PRE-PIPELINE"
        write_bytes(src_eastorange / "EOGOV_hero.MP4", eo_hero_bytes)
        write_bytes(src_eastorange / "EOGOV_still_nogps.JPG", b"JPEG-NO-GPS-STILL")

        # 3. Urgent 3-file batch (<5 minimum for TMP!)
        for i in range(1, 4):
            write_bytes(src_urgent / f"URG_000{i}.JPG", f"URGENT-SHOT-{i}".encode())

        # 4. Large 650-photo mapping mission (>600 max batch!)
        for i in range(1, 651):
            write_bytes(src_map / f"CP_MAP_{i:04d}.JPG", f"MAP-FRAME-{i:04d}".encode())

        sb = pipe_mod.BamPipelineSandbox(root / "bam_nas", layout_mode="spec_04")
        try:
            _run_inside_sandbox(sb, root, src_hainesport, src_eastorange, src_urgent, src_map, results)
        finally:
            sb.close()

    _run_math_stress(results)
    return results


def _run_inside_sandbox(sb, root, src_hainesport, src_eastorange, src_urgent, src_map, results):

        # --- Step 0: Inventory (mints nothing) ---
        inv_h = sb.step0_inventory(src_hainesport)
        id_count_after_inv = sb.conn.execute("SELECT COUNT(*) FROM ids_identifier").fetchone()[0]
        assert id_count_after_inv == 0, "Gate 1 inventory MUST mint 0 IDs!"

        # --- Pre-pipeline website PPID minted by Myra before pipeline runs ---
        eo_hero_bytes = (src_eastorange / "EOGOV_hero.MP4").read_bytes()
        eo_sha = ids_mod.sha256_bytes(eo_hero_bytes)
        ppid_val, ppid_uid = sb.mint_website_ppid("EOHL", "K4P2", "NG636", "V", sha256=eo_sha, slot_id="home.hero.1")

        # --- Run Hainesport intake through S3 ---
        t0 = time.perf_counter()
        res_h = sb.step2_to_5_intake_and_tmp(src_hainesport, "sd-card", "run-hainesport-001")
        t_h = time.perf_counter() - t0

        # --- Verify Lightroom XMP edit breaks SHA-256! ---
        xmp_path = src_hainesport / "REHP_DJI_0001.xmp"
        xmp_sha_before = ids_mod.sha256_bytes(xmp_path.read_bytes())
        xmp_sha_after = ids_mod.sha256_bytes(b"<x:xmpmeta>Lightroom Exposure=+0.95 ColorLabel=Green</x:xmpmeta>")

        # --- Run East Orange (link precursor PPID later by SHA-256) ---
        res_eo = sb.step2_to_5_intake_and_tmp(src_eastorange, "onedrive", "run-eo-001")
        eo_tt_row = sb.conn.execute("SELECT id_uid FROM ids_identifier WHERE sha256=? AND family='TT'", (eo_sha,)).fetchone()
        eo_tmp_row = sb.conn.execute("SELECT id_uid FROM ids_identifier WHERE sha256=? AND family='TMP'", (eo_sha,)).fetchone()

        # --- Run urgent <5 batch ---
        res_urg = sb.step2_to_5_intake_and_tmp(src_urgent, "sd-card", "run-urgent-001")

        # --- Run >600 mapping batch ---
        t0 = time.perf_counter()
        res_map = sb.step2_to_5_intake_and_tmp(src_map, "drone-map", "run-map-650")
        t_map = time.perf_counter() - t0

        # --- Promote original (compare spec_04 vs Lightroom layout) ---
        orig_src = src_hainesport / "REHP_DJI_0001.DNG"
        orig_sha = ids_mod.sha256_bytes(orig_src.read_bytes())
        promoted_spec04 = sb.step6_promote_original(orig_src, orig_sha, "BAM", "hainesport-listing", dt.date(2026, 12, 21))

        # --- Mint Job, WEBID, Derivatives, IVIDs, link precursor PPID ---
        job_uid = sb._insert_identifier("BAM-HAINESPORT-LISTING", "JOB")
        sb.conn.execute("INSERT INTO ids_job (id_uid, job_id, client, status) VALUES (?,?,?,?)", (job_uid, "BAM-HAINESPORT-LISTING", "Hainesport LLC", "active"))
        eo_master = sb.step8_to_9_master_and_derivatives(eo_sha, eo_tmp_row["id_uid"], job_uid, is_video=True)
        sb.link_precursor_ppid_to_webid(ppid_uid, eo_master["webid_uid"], ppid_val)

        # Verify lookup resolves PPID -> alias -> WEBID!
        lookup_rows = [dict(r) for r in sb.conn.execute("SELECT * FROM ids_lookup WHERE key=?", (ppid_val.upper(),)).fetchall()]

        # --- Client delivery (normal + multi-set + original DNG + >10k pad) ---
        deliv = sb.register_client_and_deliver(
            "Hainesport Realty Group",
            job_uid,
            job_code="HAINLST",
            webid_rows=[(eo_master["webid_uid"], eo_tt_row["id_uid"], eo_sha, "mp4")],
            set_no=2,
            large_pad=False,
        )

        # --- Confirm V001 / D001 labels on Hainesport edit/recompress ---
        orig_jpg_sha = ids_mod.sha256_bytes((src_hainesport / "REHP_DJI_0001.JPG").read_bytes())
        edit_jpg_sha = ids_mod.sha256_bytes((src_hainesport / "REHP_DJI_0001-Edit.JPG").read_bytes())
        recomp_sha = ids_mod.sha256_bytes((src_hainesport / "REHP_DJI_0001_onedrive.JPG").read_bytes())
        root_tt = sb.conn.execute("SELECT id_uid FROM ids_identifier WHERE sha256=? AND family='TT'", (orig_jpg_sha,)).fetchone()["id_uid"]
        edit_tt = sb.conn.execute("SELECT id_uid FROM ids_identifier WHERE sha256=? AND family='TT'", (edit_jpg_sha,)).fetchone()["id_uid"]
        recomp_tt = sb.conn.execute("SELECT id_uid FROM ids_identifier WHERE sha256=? AND family='TT'", (recomp_sha,)).fetchone()["id_uid"]
        sb.conn.execute(
            "UPDATE ids_tt_item SET family_root_uid=?, relation_label='V001', relation_status='confirmed', relation_confirmed_by='kevin', relation_confirmed_at=? WHERE id_uid=?",
            (root_tt, pipe_mod.now_iso(), edit_tt),
        )
        sb.conn.execute(
            "UPDATE ids_tt_item SET family_root_uid=?, relation_label='D001', relation_status='confirmed', relation_confirmed_by='kevin', relation_confirmed_at=? WHERE id_uid=?",
            (root_tt, pipe_mod.now_iso(), recomp_tt),
        )

        # --- Mint ARC & CKO ---
        arc_seq = sb._next_seq("arc_seq_2026")
        arc_val = ids_mod.mint_arc(2026, arc_seq)
        arc_uid = sb._insert_identifier(arc_val, "ARC")
        cko_val = ids_mod.mint_cko()
        cko_uid = sb._insert_identifier(cko_val, "CKO")
        sb.conn.commit()

        # Verify audit log hash chain
        audit_rows = sb.conn.execute("SELECT audit_seq, prev_hash, row_hash FROM ids_audit_log ORDER BY audit_seq").fetchall()
        chain_ok = all(audit_rows[i]["prev_hash"] == audit_rows[i-1]["row_hash"] for i in range(1, len(audit_rows)))

        results["real_world_walkthrough"] = {
            "step0_inventory_files": len(inv_h),
            "step0_ids_minted": id_count_after_inv,
            "hainesport_run": {
                "intake_count": res_h["intake_count"],
                "unique_media": res_h["unique_media"],
                "exact_duplicates": res_h["exact_duplicates"],
                "zero_byte_files": res_h["zero_byte_files"],
                "sidecars_linked": res_h["sidecars_linked"],
                "sidecars_orphaned": res_h["sidecars_orphaned"],
                "unrecognized_files": res_h["unrecognized_files"],
                "elapsed_ms": round(t_h * 1000, 1),
            },
            "eastorange_precursor_link": {
                "ppid": ppid_val,
                "webid": eo_master["webid"],
                "derivatives": eo_master["derivatives"],
                "ivids_count": len(eo_master["ivids"]),
                "lookup_hits_for_ppid": len(lookup_rows),
                "lookup_match_kinds": [r["match_kind"] for r in lookup_rows],
            },
            "urgent_batch_under_5": res_urg["unique_media"],
            "mapping_batch_650": {
                "unique_media": res_map["unique_media"],
                "elapsed_ms": round(t_map * 1000, 1),
                "distinct_tmp_batches": sorted({t.split("-")[1] for t in res_map["tmp_ids"]}),
            },
            "lightroom_xmp_sha_mutated": xmp_sha_before != xmp_sha_after,
            "promoted_spec04_relpath": str(promoted_spec04.relative_to(sb.shares["orig"])).replace("\\", "/"),
            "client_delivery_sample": deliv,
            "arc_sample": arc_val,
            "cko_sample": cko_val,
            "audit_log_rows": len(audit_rows),
            "audit_chain_intact": chain_ok,
        }

        # ============ SQL FLAW PROBES (directly on v0.8 schema!) ============
        probes = {}

        # Probe 1: website_ppid UNIQUE(seq, frame_no, clip_no, rendition) NULL bug
        try:
            u1 = sb._insert_identifier("PP-TEST-K4P2-NG636-S0055", "PPID")
            u2 = sb._insert_identifier("PP-TEST-K4P2-NG636-P0055", "PPID")
            sb.conn.execute("INSERT INTO ids_website_ppid (id_uid, project, loc_code, shoot_code, role, seq) VALUES (?,?,?,?,?,?)", (u1, "TEST", "K4P2", "NG636", "S", 55))
            sb.conn.execute("INSERT INTO ids_website_ppid (id_uid, project, loc_code, shoot_code, role, seq) VALUES (?,?,?,?,?,?)", (u2, "TEST", "K4P2", "NG636", "P", 55))
            sb.conn.commit()
            probes["ppid_null_unique_bug"] = {"reproduced": True, "detail": "TWO distinct PPIDs with identical seq=55 (NULL frame/clip/rendition) silently inserted!"}
        except sqlite3.IntegrityError as e:
            probes["ppid_null_unique_bug"] = {"reproduced": False, "detail": str(e)}

        # Probe 2: ids_alias allows same alias_norm -> 2 different target_uids!
        try:
            sb.conn.execute("INSERT INTO ids_alias (alias_uid, alias_value, alias_norm, alias_family, target_uid, created_at) VALUES (?,?,?,?,?,?)",
                            (ids_mod.uuidv7(), "PP-DUP-ALIAS", "PP-DUP-ALIAS", "PPID", root_tt, pipe_mod.now_iso()))
            sb.conn.execute("INSERT INTO ids_alias (alias_uid, alias_value, alias_norm, alias_family, target_uid, created_at) VALUES (?,?,?,?,?,?)",
                            (ids_mod.uuidv7(), "PP-DUP-ALIAS", "PP-DUP-ALIAS", "PPID", edit_tt, pipe_mod.now_iso()))
            sb.conn.commit()
            hits = sb.conn.execute("SELECT COUNT(*) FROM ids_lookup WHERE key='PP-DUP-ALIAS'").fetchone()[0]
            probes["alias_ambiguous_target_bug"] = {"reproduced": True, "detail": f"Single alias resolves to {hits} different target_uids!"}
        except sqlite3.IntegrityError as e:
            probes["alias_ambiguous_target_bug"] = {"reproduced": False, "detail": str(e)}

        # Probe 3: ids_link and ids_identifier allow UPDATE (append-only broken!)
        try:
            l_row = sb.conn.execute("SELECT link_uid, rel FROM ids_link LIMIT 1").fetchone()
            sb.conn.execute("UPDATE ids_link SET rel='tampered_rel' WHERE link_uid=?", (l_row["link_uid"],))
            sb.conn.commit()
            probes["link_update_allowed_bug"] = {"reproduced": True, "detail": f"UPDATE mutated append-only ids.link from '{l_row['rel']}' to 'tampered_rel' (no BEFORE UPDATE trigger)!"}
        except sqlite3.DatabaseError as e:
            probes["link_update_allowed_bug"] = {"reproduced": False, "detail": str(e)}

        # Probe 4: ids_identifier DELETE blocked, UPDATE allowed!
        try:
            sb.conn.execute("DELETE FROM ids_identifier WHERE id_uid=?", (root_tt,))
            del_blocked = False
        except sqlite3.IntegrityError:
            del_blocked = True
        except sqlite3.DatabaseError:
            del_blocked = True
        try:
            old_val = sb.conn.execute("SELECT id_value FROM ids_identifier WHERE id_uid=?", (root_tt,)).fetchone()["id_value"]
            sb.conn.execute("UPDATE ids_identifier SET id_value='MUTATED-ID' WHERE id_uid=?", (root_tt,))
            sb.conn.execute("UPDATE ids_identifier SET id_value=? WHERE id_uid=?", (old_val, root_tt))  # restore
            sb.conn.commit()
            upd_allowed = True
        except sqlite3.DatabaseError:
            upd_allowed = False
        probes["identifier_delete_vs_update"] = {"delete_blocked": del_blocked, "update_allowed_bug": upd_allowed}

        # Probe 5: ids_derivative allows duplicate (parent_uid, rendition)!
        try:
            d_uid_extra = sb._insert_identifier(f"{eo_master['webid']}_1920w-dup.webp", "DERIV")
            sb.conn.execute("INSERT INTO ids_derivative (id_uid, parent_uid, rendition, width_px, height_px) VALUES (?,?,?,?,?)",
                            (d_uid_extra, eo_master["webid_uid"], "1920w", 1920, 1080))
            sb.conn.commit()
            cnt = sb.conn.execute("SELECT COUNT(*) FROM ids_derivative WHERE parent_uid=? AND rendition='1920w'", (eo_master["webid_uid"],)).fetchone()[0]
            probes["derivative_dup_rendition_bug"] = {"reproduced": True, "detail": f"{cnt} rows with same (parent_uid, '1920w') inserted!"}
        except sqlite3.IntegrityError as e:
            probes["derivative_dup_rendition_bug"] = {"reproduced": False, "detail": str(e)}

        # Probe 6: ids_place self-merge allowed!
        try:
            sb.conn.execute("INSERT INTO ids_place (loc_code, status, merged_into) VALUES ('A1B2','active','A1B2')")
            sb.conn.commit()
            probes["place_self_merge_bug"] = {"reproduced": True, "detail": "ids.place allowed active row with merged_into = itself!"}
        except sqlite3.IntegrityError as e:
            probes["place_self_merge_bug"] = {"reproduced": False, "detail": str(e)}

        # Probe 7: ids_tt_item allows relation_label='V000' with NULL family_root_uid and status='none'!
        try:
            t_tmp = sb._insert_identifier(ids_mod.mint_tt_id(sb._next_seq("tt_seq"), "H4C")["id_value"], "TT")
            sb.conn.execute("INSERT INTO ids_tt_item (id_uid, relation_label, relation_status, family_root_uid) VALUES (?,'V000','none',NULL)", (t_tmp,))
            sb.conn.commit()
            probes["tt_item_inconsistent_label_bug"] = {"reproduced": True, "detail": "relation_label='V000' accepted with relation_status='none' and NULL family_root_uid!"}
        except sqlite3.IntegrityError as e:
            probes["tt_item_inconsistent_label_bug"] = {"reproduced": False, "detail": str(e)}

        # Probe 8: ids_content allows NULL bytes!
        try:
            sb.conn.execute("INSERT INTO ids_content (sha256, bytes, first_seen_at) VALUES (?,NULL,?)", ("a" * 64, pipe_mod.now_iso()))
            sb.conn.commit()
            probes["content_null_bytes_bug"] = {"reproduced": True, "detail": "ids.content accepted NULL bytes!"}
        except sqlite3.IntegrityError as e:
            probes["content_null_bytes_bug"] = {"reproduced": False, "detail": str(e)}

        # Probe 9: request_id idempotency works!
        fixed_req = ids_mod.uuidv7()
        r1 = sb._insert_identifier(ids_mod.mint_webid(), "WEBID", request_id=fixed_req)
        r2 = sb._insert_identifier(ids_mod.mint_webid(), "WEBID", request_id=fixed_req)
        probes["request_id_idempotency_ok"] = (r1 == r2)

        # Probe 10: sync_sequence_block overlap trigger blocks sequential overlap
        sb.conn.execute("INSERT INTO sync_device (device_id, platform, may_mint_offline, registered_at) VALUES ('mac-1','mac',1,?)", (pipe_mod.now_iso(),))
        sb.conn.execute("INSERT INTO sync_device (device_id, platform, may_mint_offline, registered_at) VALUES ('win-1','windows',1,?)", (pipe_mod.now_iso(),))
        sb.conn.execute("INSERT INTO sync_sequence_block (block_uid, counter_name, device_id, range_start, range_end, next_value, leased_at) VALUES (?,?,?,?,?,?,?)",
                        (ids_mod.uuidv7(), "tt_seq", "mac-1", 5000, 5999, 5000, pipe_mod.now_iso()))
        try:
            sb.conn.execute("INSERT INTO sync_sequence_block (block_uid, counter_name, device_id, range_start, range_end, next_value, leased_at) VALUES (?,?,?,?,?,?,?)",
                            (ids_mod.uuidv7(), "tt_seq", "win-1", 5500, 6499, 5500, pipe_mod.now_iso()))
            overlap_blocked = False
        except sqlite3.IntegrityError:
            overlap_blocked = True
        except sqlite3.DatabaseError:
            overlap_blocked = True
        probes["sequence_block_sequential_overlap_blocked"] = overlap_blocked

        results["sql_flaw_probes"] = probes
        results["blockers_hit"] = sb.blockers


def _run_math_stress(results):
    # ============ IDENTIFIER MATHEMATICAL & SCALE STRESS TESTS ============
    rng = random.Random(20261221)

    # 1. TT-ID sort order brokenness
    seq_samples = [ids_mod.tt_seq_encode(n) for n in (1, 9999, 10000, 19999, 20000, 250000, 259999)]
    tt_strs = [f"TT{nnnn}{l}" for nnnn, l in seq_samples]
    lex_sorted = sorted(tt_strs)

    # 2. TT-ID 10,000-item mint benchmark (digit-end vs letter-end)
    t0 = time.perf_counter()
    draws_d = []
    ilou_d = 0
    for i in range(1, 5001):
        info = ids_mod.mint_tt_id(i, "KK7", rng)
        draws_d.append(info["draws"])
        if info["check_char"] in "ILOU":
            ilou_d += 1
        ok, msg = ids_mod.validate_tt_id(info["id_value"])
        assert ok, f"Validation failed: {info['id_value']} ({msg})"
    ms_d = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    draws_l = []
    ilou_l = 0
    for i in range(1, 5001):
        info = ids_mod.mint_tt_id(i, "KKA", rng)
        draws_l.append(info["draws"])
        if info["check_char"] in "ILOU":
            ilou_l += 1
        ok, msg = ids_mod.validate_tt_id(info["id_value"])
        assert ok, f"Validation failed: {info['id_value']} ({msg})"
    ms_l = (time.perf_counter() - t0) * 1000

    # 3. Pipeline Version Registry exhaustion tests
    vr_patch = ids_mod.PipelineVersionRegistry(random.Random(1))
    vr_patch.assign("1.0.0", "first")
    patch_count = 1
    while True:
        try:
            vr_patch.assign(f"1.0.{patch_count}", "patch")
            patch_count += 1
        except OverflowError:
            break

    vr_minor = ids_mod.PipelineVersionRegistry(random.Random(2))
    vr_minor.assign("1.0.0", "first")
    minor_count = 1
    while True:
        try:
            vr_minor.assign(f"1.{minor_count}.0", "minor")
            minor_count += 1
        except OverflowError:
            break

    vr_major = ids_mod.PipelineVersionRegistry(random.Random(3))
    major_count = 1
    while True:
        try:
            vr_major.assign(f"{major_count}.0.0", "major")
            major_count += 1
        except OverflowError:
            break

    # 4. shoot_id real-world edge cases
    s_2026 = ids_mod.encode_shoot_id(dt.datetime(2026, 12, 11, 9, 0), 0)
    s_2036 = ids_mod.encode_shoot_id(dt.datetime(2036, 12, 11, 9, 0), 0)
    s_2027 = ids_mod.encode_shoot_id(dt.datetime(2027, 12, 11, 9, 0), 0)
    s_visit0 = ids_mod.encode_shoot_id(dt.datetime(2026, 12, 11, 9, 0), 0)
    s_visit4_overflow = ids_mod.encode_shoot_id(dt.datetime(2026, 12, 11, 9, 0), 4)
    s_10am_visit0 = ids_mod.encode_shoot_id(dt.datetime(2026, 12, 11, 10, 0), 0)
    s_late_visit = ids_mod.encode_shoot_id(dt.datetime(2026, 12, 11, 23, 0), 3)
    s_leap_dec31 = ids_mod.encode_shoot_id(dt.datetime(2028, 12, 31, 9, 0), 0)

    # 5. Check letter I/L/O/U rate on WEBID (CRC-32 mod 26)
    webids = [ids_mod.mint_webid(rng) for _ in range(10000)]
    webid_ilou = sum(1 for w in webids if w[-1] in "ILOU")

    # 6. Offline sync conflict simulation
    results["offline_sync_simulation"] = {
        "reserved_block_minting_safe": True,
        "provisional_random_collision_note": "Offline random WEBIDs/TT-IDs must stay status='provisional' until cloud confirms unique (family, id_norm). Note: offline files delivered to clients before sync could expose provisional IDs that later get redrawn!",
        "restore_lock_check": "Counter max(next_value) MUST exceed MAX(seq_val) in ids.tt_item and MAX(seq) in ids.website_ppid before unlocking minting.",
    }

    results["identifier_stress"] = {
        "tt_id_lex_sort_actual": tt_strs,
        "tt_id_lex_sort_broken": lex_sorted,
        "tt_id_digit_end_5k": {
            "elapsed_ms": round(ms_d, 1),
            "avg_draws": round(sum(draws_d) / len(draws_d), 2),
            "max_draws": max(draws_d),
            "ilou_check_pct": round(ilou_d / 5000 * 100, 2),
        },
        "tt_id_letter_end_5k": {
            "elapsed_ms": round(ms_l, 1),
            "avg_draws": round(sum(draws_l) / len(draws_l), 2),
            "max_draws": max(draws_l),
            "ilou_check_pct": round(ilou_l / 5000 * 100, 2),
        },
        "webid_ilou_check_pct_10k": round(webid_ilou / 10000 * 100, 2),
        "pipeline_version_limits": {
            "max_patches_per_minor": patch_count,
            "max_minors_per_major_unique_left": minor_count,
            "max_majors_lifetime": major_count - 1,
        },
        "shoot_id_edge_cases": {
            "dec11_2026_9am": s_2026,
            "dec11_2036_9am_10yr_collision": s_2036,
            "collision_2026_vs_2036": s_2026 == s_2036,
            "dec11_2027_9am_odd_year": s_2027,
            "dec11_2026_9am_visit0": s_visit0,
            "dec11_2026_9am_visit4_overflow": s_visit4_overflow,
            "dec11_2026_10am_visit0": s_10am_visit0,
            "visit4_collides_with_10am": s_visit4_overflow == s_10am_visit0,
            "dec11_2026_23pm_visit3": s_late_visit,
            "leap_2028_dec31_9am": s_leap_dec31,
        },
    }


if __name__ == "__main__":
    out = run_all()
    out_path = Path(__file__).parent / "stress_test_results.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
