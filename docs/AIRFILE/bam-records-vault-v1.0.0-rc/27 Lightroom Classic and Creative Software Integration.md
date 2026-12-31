---
title: "Lightroom Classic and Creative Software Integration"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — aligned with AIRFILE spec & SQL DDL"
owner: roK
---

# Lightroom Classic and Creative Software Integration

Back to [[00 Start Here]]. Related: [[04 Media and BAM Pipeline]], [[22 Identifier Database Design]], [[26 Revised AIRFILE Specification (BAM Media Pipeline)]], [[28 v0.9.1 Revision Rationale and Change Summary]].

## 1. Purpose

Earlier vault drafts (v0.8–v0.9) treated **Adobe Lightroom Classic** as an unspecified folder reader of `G_OriginalMedia` and made **zero** provision for `.lrcat` catalogs, `.xmp` sidecars, Virtual Copies, DNG conversion, DJI `.LRF`/`.THM`/`.SRT` sidecars, HDR/AEB brackets, panorama sets, NLE projects, LUTs, or photogrammetry missions.

This specification integrates Lightroom Classic and Baron Aerial Media's broader creative toolchain **as first-class citizens** without violating immutable original custody.

---

## 2. Core Design Rule: Read-Only Originals, Catalog-Driven Edits

1. **Preserve the real `G_OriginalMedia` folder layout.** Run a read-only audit of `bamnas` **and** Kevin's macOS `.lrcat` catalog before any S6 promotion. Do **not** restructure existing `YYYY/YY-MM/YY-MM-DD/` folders into `{BAM|PER}/YYYY/YYYY-MM-DD_{job}/` — that breaks existing Lightroom folder pointers and fragments the catalog. Store `BAM` / `PER` / `job_id` classification in the **database (`ids.tt_item.classification`)** and **Lightroom Collections / Smart Collections**.
2. **Mount `G_OriginalMedia` read-only over SMB** for Lightroom Classic.
3. **Disable "Automatically write changes into XMP"** in Lightroom Catalog Settings (`Metadata` tab).
   - **Why:** Writing `.xmp` directly into write-once `G_OriginalMedia` either fails with permission errors or silently mutates SHA-256 hashes (verified in sandbox: `xmp_sha_before != xmp_sha_after`).
   - All edits, star ratings, picks, color labels, crops, and keywords live inside the local **`.lrcat` catalog** (SSD-fast, never opened over SMB!).
4. **Back up the `.lrcat` catalog nightly** (compressed zip with SHA-256 sidecar) to `C_CopyBackups/lightroom/` and Disaster B (Backblaze B2). Exclude `*.lrdata` / `*Smart Previews.lrdata` (rebuildable cache).
5. **Versioned XMP snapshots only at milestones:** Export `.xmp` sidecars to `M_Medialibrary/current/<job_id>/xmp/<TT-ID>_r<NN>.xmp` and register them in **`ids.sidecar`** (`revision_no = 1, 2, ...`). Original DNG/JPG bytes in `G_OriginalMedia` remain untouched forever.

---

## 3. Lightroom Triage Signals → Pipeline Fields

Use Lightroom Classic's fast keyboard triage directly instead of forcing Kevin to re-triage thousands of frames in a separate web UI:

| Lightroom Signal | Key | Pipeline Field / Action |
| :--- | :---: | :--- |
| **Flag: Pick** | `P` | `qc_status = 'pass'` (candidate for export/review) |
| **Flag: Reject** | `X` | `qc_status = 'fail'` (never published; retained per policy) |
| **Unflagged** | `U` | `qc_status = 'not-checked'` |
| **Green Label** | `8` | Website candidate → queues for PPID assignment |
| **Blue Label** | `9` | Client deliverable select → queues for delivery set |
| **Red Label** | `6` | Privacy / compliance hold (faces, plates, house numbers, sensitive sign) |
| **Yellow Label** | `7` | Personal (`classification = 'personal'`, stops at S6) |
| **Purple Label** | — | Inspection / mapping / archival raw (`mission_set` member) |
| **Star Rating (1–5)** | `1–5` | Editorial rank inside `M_Medialibrary` (e.g., 5 = hero candidate) |

---

## 4. Lightroom Classic Publish Service & JSON Manifest Sidecar

Build a lightweight **Lightroom Classic Publish Service** (Lua SDK plugin or post-process Export Action) that:

1. Exports finished renders (16:9 website master, 9:16 social crop, client proof, or full-res master) into:
   `N_MediaPipeliNe/01-inbox/current/lightroom-export/<export-key>.partial/`
   and renames atomically to `.ready/` once all files finish writing (prevents S1 reading half-written files).
2. Embeds **safe IPTC/XMP identifiers** (using `exiftool` or LR Export Metadata Preset):
   - **Public / Website Exports:** `xmp:Identifier` = `<PPID>` (no `WEBID`, no GPS, no camera serial, no drone MAC, no private street address).
   - **Client Exports:** Filename `{CLIENT5}-[{JOB}-]{DELIV4}_{SEQ}.{ext}`, `xmp:Identifier` = client filename, GPS stripped by preset (optional opt-in for inspection/mapping clients).
   - **Internal Masters (TIF/PSD/full-res JPG):** `xmp:Identifier` = `<TT-ID>`, `dc:Source` = `<parent_TT-ID>`, `iptc:JobIdentifier` = `<job_id>`.
3. Writes an accompanying **`manifest.json`** (`sidecar_kind = 'json_manifest'`) alongside every export batch:

```json
{
  "schema_version": "1.0",
  "export_source": "lightroom-classic",
  "catalog_name": "BAM-Master-2026.lrcat",
  "job_id": "BAM-HAINESPORT-LISTING",
  "exports": [
    {
      "output_filename": "REHP_DJI_0001-Hero16x9.tif",
      "output_sha256": "<64-hex>",
      "parent_tt_id": "TTA00001-H4C7E3S3E-B",
      "parent_sha256": "<64-hex>",
      "is_virtual_copy": true,
      "virtual_copy_name": "Web Hero 16x9",
      "relation_hint": "V",
      "lr_pick": "pick",
      "lr_label": "green",
      "lr_rating": 5,
      "gps_stripped": true,
      "xmp_snapshot": "REHP_DJI_0001-Hero16x9.xmp"
    }
  ]
}
```

**Why this is transformative:** Because Lightroom emits `parent_tt_id` + `parent_sha256` + `relation_hint: "V"` directly from the export event, the pipeline **automatically confirms `V001`/`V002` lineage in `ids.tt_item`** (using `parent_tt_uid` for branching Virtual Copy DAGs) — eliminating manual guessing in the S5 review queue!

---

## 5. Handling DNG Conversion & Virtual Copies

- **DNG conversion:** Never replace an original camera RAW/DNG in `G_OriginalMedia` with a Lossy DNG or re-saved DNG. Converting changes SHA-256 bytes; if created for space saving, it goes into `M_Medialibrary` as a child `V###` derivative of the original `TT-ID`.
- **Virtual Copies & Stacks:** Track each exported Virtual Copy via `ids.tt_item.parent_tt_uid` (forming a true tree/DAG instead of a flat `family_root_uid`). Example:
  - `DJI_0001.DNG` → `root_tt`
  - Virtual Copy A (16:9 Web Master) → `V001` (`parent_tt_uid = root_tt`)
  - Virtual Copy B (9:16 Social Crop from A) → `V002` (`parent_tt_uid = V001`)

---

## 6. Broader Creative & Aerial File Routing Matrix

Earlier v0.9 sent `.drp` and `.cube` files into the review queue as unrecognized errors (verified in sandbox). In v0.9.1, intake explicitly classifies and routes every aerial/creative artifact:

| Artifact / Extension | Example | Pipeline Handling |
| :--- | :--- | :--- |
| Still Photos & RAW | `.jpg`, `.jpeg`, `.dng`, `.heic`, `.tif`, `.tiff`, `.png` | Full intake → `TT-ID` → S6 `G_OriginalMedia` |
| Video Masters | `.mp4`, `.mov`, `.prores`, `.braw` | Full intake → `TT-ID` → S6 `G_OriginalMedia` |
| **DJI Telemetry Sidecars** | `.srt` | **`ids.sidecar` (`kind='srt'`)** — parse GPS/timestamp for `location_id` & `shoot_id` on videos! |
| **DJI Proxies & Thumbs** | `.lrf`, `.thm` | **`ids.sidecar` (`kind='lrf'|'thm'`)** — no `TT-ID`, linked to parent video; rebuildable proxy |
| **Lightroom / Adobe Sidecars** | `.xmp`, `.aae` (Apple) | **`ids.sidecar` (`kind='xmp'|'aae'`)** — versioned snapshots in `M_Medialibrary/` |
| **Double-ext Sidecars** | `DJI_0002.DNG.xmp` | Match stripped inner stem (`DJI_0002`), link in `ids.sidecar` |
| **NLE / Design Projects** | `.drp`, `.prproj`, `.fcpxml`, `.aep`, `.psd`, `.psb` | Route to `W_WorkDir/` or `M_Medialibrary/current/<job_id>/projects/` (NOT media review queue!) |
| **Color LUTs** | `.cube`, `.3dl` | Route to `M_Medialibrary/_shared/luts/` or job `projects/` (`ids.sidecar kind='cube'`) |
| **AEB / HDR Brackets** | 3–5 frames ±EV within ~2s | Group via `ids.tt_item.mission_set_id` (no redundant individual QC prompts) |
| **Panorama Source Frames** | `PANO_0001..0035/` | Group via `mission_set_id`; promote originals; stitched pano gets role `P` / `E` |
| **Photogrammetry Missions** | 300–1,500 nadir/oblique frames (DroneDeploy / Pix4D / WebODM) | Group via `mission_set_id`; **bypass individual QC & TMP 600-cap**; link final GeoTIFF/mesh (`M` role) & client `set_id` to the mission set |
| **0-byte / Truncated Files** | Corrupt card transfer (`bytes = 0`) | **Quarantine immediately** (`content_state='quarantined'`); never mint ID or dedup against empty SHA-256 |

---

## 7. Lightroom Classic Setup Checklist (Before Pilot)

- [ ] Complete read-only `bamnas` `G_OriginalMedia` + macOS `.lrcat` audit (record real path structure & verify Mac mounts SMB share read-only).
- [ ] Verify `"Automatically write changes into XMP"` is **unchecked** in Lightroom Catalog Settings.
- [ ] Create Smart Collections matching `BAM`, `PER`, `Green (Web)`, `Blue (Client)`, `Red (Privacy Hold)`.
- [ ] Configure automated nightly `.lrcat` zip backup (with SHA-256) to `C_CopyBackups/lightroom/` + Disaster B.
- [ ] Test one real DJI shoot through the Export Action / Publish Service JSON manifest into `N_MediaPipeliNe/01-inbox/current/lightroom-export/` and confirm automatic `V001` linkage in `ids.tt_item`.
