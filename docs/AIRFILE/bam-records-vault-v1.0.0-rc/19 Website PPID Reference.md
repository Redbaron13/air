---
title: "Website PPID Reference"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Website PPID Reference

Back to [[00 Start Here]]

## 1. Kevin's decision (Dec 21, 2026)

- 12:18 AM ET: "The ppid is needed so that i can get the website off the ground before the full bam pipeline runs. I want to be able to store a PPID that the website can use as a reference point for filling in the websites photos and videos and other media correctly." [K]
- 12:19 AM ET: "i know it breaks a rule but in essence it is a precursor to the bam id that will be issued later." [K]

So the PPID is a **precursor ID**:
1. It is issued before the full BAM pipeline runs, so the website can launch first.
2. The website stores and uses it as its reference point to put photos, videos and other media in the right places.
3. Issuing PPIDs outside `bamid` is a knowing, accepted exception to the one-minting-authority rule (AIRFILE rule 3).
4. When the BAM ID (WEBID or other pipeline ID) is issued later, the PPID is kept as a searchable alias linked to that BAM ID.

[R] Limit delegated minting to website PPIDs overseen by Myra before the full pipeline goes live. Once `bamid` / `id_service` is live, new media also receives its `TT-ID` and internal `WEBID` (and `CLIENT5` for client deliveries), and PPIDs remain the public website reference and searchable alias.

Later on Dec 21, Kevin settled the format [K]:

- 1:11 AM ET: merge PPI v1.3 with the Dec 11 location and shoot codes. Keep the Dec 11 format for location and shoot inside the v1.3 layout. He wants v1.3 because of the use it follows for the pipeline, while the PR #17 process (merged Dec 18) serves a different purpose.
- 1:27 AM ET: agreed that the Dec 11 shoot meaning is more detailed and enables closer sorting of files; asked how much going all uppercase would limit the location codes.
- 1:33 AM ET: "that is correct PP- for website and TT for tracking and yes on the uppercases."

## 1.1 Website PPID format, merged (v1.0.0-rc) [K]

```
PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}|-C{NN}][_{RENDITION}]
```

- `LOC` is the Dec 11 `location_id`: 4 characters, alternating letters and digits, written all uppercase, e.g. `K4P2` or `4K2P` (note: `#Aa#` *was* in the Dec 11 patterns, matching `4Kp2`; going forward uppercase digit-first follows `4K2P` [K, Dec 21 follow-up 13]).
- `SHOOT` is the Dec 11 `shoot_id`: 5 characters, `DDY##` in even years and `YDD##` in odd years, using **1-hour slots × 4** (max 4 visits/hr + `capture_utc` in DB, **NO `mtime` fallback**), for example `NG636`. A shoot is one visit, not one site per day.
- `PROJECT`, role letters (`V, S, P, M, B, A, T, E` — **`B` Before / `A` After, no slash**), **6-digit `SEQ` (`000001–999999`)** (raised from 4-digit), frame/clip suffixes (`-F{NN}`, `-C{NN}`), and **unified rendition suffixes (`_1920w` / `_1080p` / `_thumb` / `_proof`)**.
- **Example (illustrative):** `PP-EOHL-K4P2-NG636-V000001`. `K4P2` and `NG636` are the documented Dec 11 examples. They are not verified assignments for East Orange.
- **Location code capacity [V]:** mixed case 540,800 (alternating-only); all uppercase **202,800** with `#AA#` included or **135,200** with alternating-only (`#A#A`, `A#A#`). Uppercase avoids case mix-ups on case-insensitive file systems such as Windows.
- **Minter:** **`id_service` delegated minting** (Myra oversees; Kevin, Dec 21 follow-up item 7). `mint-ppid` is repurposed to mint this merged format via `id_service` and writes the location code in uppercase.
- Full parts table: [[02 Identifiers]] section 3.22.

This replaces the v0.6 recommendation to use PPI v1.3 with `L001` and `YYMMDD` and to keep the Dec 11 codes only in the crosswalk.

## 2. How the website uses PPIDs [P]

```
site slot (page, section, slot_id)
   -> PPID
      -> PP registry row (myra/ppi/media.csv)
         -> stored file: r2_key or path, plus renditions
         -> alt text (from provisional selects), QC status, Kevin approval, privacy flags
         -> parent PPID for frames, clips and edits
```

### 2.1 Site slot map

One row per place on the site where media appears: page, section, slot. Each slot points to one PPID (or a list of PPIDs for a gallery or scrubber). Changing which picture a slot shows is a data change, not a code change.

### 2.2 Resolving a PPID

| Step | Lookup | Result |
| --- | --- | --- |
| 1 | Slot -> PPID | From the slot map assignment |
| 2 | PPID -> registry row | `pp_id` in `myra/ppi/media.csv` |
| 3 | Row -> file | `r2_key` (or a local path while nothing is on R2), `r2_web_keys` / `size_variant` for renditions |
| 4 | Row -> checks | `qc_status = pass`, `kevin_approved = y`, `privacy_flags` empty or handled |
| 5 | Row -> text | Alt text from the selects file (`alt_text`), captions if any |
| 6 | Fallback | If any check fails or no PPID is assigned, the slot keeps its current `/media/` file |

Only show the file when QC passed and Kevin approved it, matching the PPI v1.3 QC gate and the draft site resolver.

### 2.3 Frames, clips and edits

- A frame pulled from a video is `-F{NN}`, a clip is `-C{NN}`, and an edited render is role `E`. Each keeps `parent_pp_id` pointing at the parent video or source files (PPI v1.3).
- Derived items inherit the parent's Dec 11 location and shoot codes. An `E` built from several shoots takes its earliest shoot and lists all parents in the registry.
- Renditions keep the parent's full PPID and use the unified suffix **`_1920w` / `_1080p` / `_thumb` / `_proof`**, for example `PP-EOHL-K4P2-NG636-S000002_1920w.webp` (illustrative).

### 2.4 When the pipeline later issues BAM IDs

- The PPID is never renamed or deleted. It becomes a searchable alias linked to the internal **`WEBID`** (never exposed publicly or in client deliveries), **`CLIENT5`** (for client deliveries), and **`TT-ID`** (pipeline tracking) by SHA-256.
- Site slots keep pointing at the PPID, so no slot changes when the pipeline goes live.
- The crosswalk records PPID, SHA-256, BAM ID, and, in v0.7, the pipeline TT-ID for the same file. The Dec 11 `location_id` and `shoot_id` are now inside the PPID itself, so they no longer need a separate crosswalk mapping as v0.6 proposed.

## 3. What already exists (checked Dec 21, 2026, read only) [V]

| Item | What it is | Built or planned |
| --- | --- | --- |
| `myra/ppi/media.csv` | PP registry master, columns `pp_id, project, loc_id, shoot_id, role, seq, parent_pp_id, variant_of, size_variant, original_filename, original_source_path, src_id, capture_datetime, gps_lat, gps_lon, gps_status, width_px, height_px, bytes, sha256, qc_status, qc_reason, privacy_flags, kevin_approved, r2_key, live_on_site, notes` | Schema built; **0 data rows, no PPIDs minted** |
| `myra/ppi/locations.csv`, `shoots.csv` | Location and shoot tables | Headers only |
| `myra/ppi/provisional-selects-v1.csv` | 72 selected files with project slug, role, slated use, export path, planned R2 key, R2 status, approval state, alt text | Built as a handoff; all `r2_status` "not uploaded"; no PPID column |
| `myra/site-placement-v1.json` | Draft slot map by Myra, Uni to confirm: 35 slots across 11 pages, with `page`, `section`, `slot_id`, `proposed_asset`, `pp_id`, `r2_key`, `planned_r2_key`, `status`, and links to Uni's slot IDs | Draft. Every `pp_id` and `r2_key` is null. Statuses: 17 ready-internal, 9 pending-kevin, 6 placeholder, 1 parked-kevin, 1 cut, 1 pending-cody |
| `myra/site-media-map-v1.md` | Myra's site media map: nine sets, pending Kevin list, alt text | Draft, internal |
| `uni/site-photo-map/slot-list-merged-v1.csv` | Uni's merged live slot list (151 IDs per the placement meta) | Built as a list |
| `/workspace/site-media-map/` | Working copies and generators for the map revisions r4 to r7 | Working files |
| GitHub `Redbaron13/bam-site-media-map` PR #1 (draft, Dec 9) | "Temporary alignment layer": `data/slots.csv` with 150 slots (116 live, 33 Myra targets, 1 new), `data/ppi-media.csv` headers only, resolver and public rules, `REPORT.md` (44 slots assigned to a select, 106 unassigned) | Draft PR, not merged, nothing deploys |
| GitHub `Redbaron13/baron-aerial-web` PR #23 (draft, Dec 10) | "Place site media by slot, with R2 gated off": pages ask for media by slot ID; resolver in `src/content/media-map/resolve.ts` | Draft PR, not merged |
| Live and staging site | Serves images from its own `/media/` folder and repo assets | No PPID lookup in production |

### How the draft resolver works (PR #23) [V from code]

- Each slot has an assignment with `refKind` of `pp_id` or `source_filename`, and a `refId`.
- It serves R2 only when `MEDIA_SOURCE=r2`, `R2_PUBLIC_BASE` is set, and the PPI row has both `r2_key` and `kevin_approved`. Otherwise it falls back to the provisional path, planned key or current asset.
- The PPI columns it reads are `pp_id`, `r2_key`, `kevin_approved`, `original_filename`. It does not read `qc_status`, `privacy_flags` or `parent_pp_id`.

### Gaps between what exists and the design above

1. No PPIDs exist yet, so every slot still points at a filename or planned key.
2. Myra's placement JSON uses its own slot IDs (for example `home-hero-video`) and links to Uni's IDs (for example `home.hero.1`). The site PR uses Uni-style IDs. One slot ID list should be agreed (Myra's map says to use the IDs in Draco's `bam-site-media-map`).
3. The draft resolver does not check QC or privacy flags. [R] Add `qc_status = pass` and a privacy check before serving.
4. Rendition keys differ: PPI v1.3 plans `pp/{PROJECT}/web/{PPI}_w{width}.webp`; PR #23 names keys by slot ID, `test/renditions/<slot-id>/image-w1280.webp`. [R] Key renditions by PPID so a slot swap does not rename files. New open item N12.
5. Bucket name differs: PPI v1.3 mentions `bam-display`; PR #23 names the private bucket `bam-website-media`. Rex to confirm.
6. Alt text lives in the selects file, not the registry.

## 4. Website PPID format and the PR #17 PP- IDs (v1.0.0-rc)

**Decided by Kevin, Dec 21, 1:11 to 1:33 AM ET [K]:** website PPIDs use the merged format in section 1.1. `PP-` is for the website. `TT` is for pipeline tracking.

- **PR #17 PP- IDs** (`PP-<PROJECT>-<PLACE>-<SHOOT>-<KIND><SEQ4>-<TAIL6>`) are retired into the read-only **`expired` schema** in Neon PostgreSQL plus a dated export [K, Dec 21, N15]. *(Note: PR #17 sample `3UO5` was 4 chars vs `<TAIL6>`.)* They are not used for website slots or for pipeline tracking. Pipeline tracking uses `TT-ID` (`TT{L}{NNNN}-{VVV}{RRRRRR}-{C}`, 19 chars, ISO 7064 Mod 37,36; [[02 Identifiers]] section 3.23).
- **`mint-ppid`** is repurposed to mint the merged website PPID format via **`id_service` delegated minting** (Myra oversees), writing location codes in uppercase. media-review RULES.md still says "Never mint or fill `pp_id` ... until Kevin approves PPI v1.3" [V]. Myra owns that file; it should be updated to name the merged format before minting starts.
- **PR #17 `PP-` link label on AIRFILE codes** (`PP-DOC-...`): **explicitly retired** into the read-only `expired` schema [K, Dec 21, N15].
- **Checked Dec 21, read only [V]:** 0 of 120 media-review items have a `pp_id`, and `myra/ppi/media.csv` has 0 data rows.

### 4.1 TT-IDs and the website

`TT-ID` (`TT{L}{NNNN}-{VVV}{RRRRRR}-{C}`, 19 chars, ISO 7064 Mod 37,36, natural A–Z sort, `259,999` cap, rollover `TT{L}{NNNNN}` at 80%) tracks every item run through the BAM media pipeline. It is internal and never a website slot reference. Duplicates and versions (`D001`/`V001`) are stored in a registry column per the approved staged approach ([[02 Identifiers]] section 3.24). The BAM media pipeline sits inside the full protocol; see [[20 Protocol and Pipeline Scope]].

## 5. What minting waits on

- The format is decided (section 1.1). Still needed before minting:
  - Kevin's go-ahead to start issuing (and final v1.0.0-rc sign-off), and Myra updating `RULES.md` to the merged format.
  - New Dec 11 `location_id` and `shoot_id` codes assigned in the new PostgreSQL tables (N16 [K]).
  - `mint-ppid` repurposed in code to call `id_service` for the merged format.
- If files go to R2: the R2 token from Kevin, Rex's bucket and prefix, and Cody's OK on bucket privacy.
- No PPIDs or TT-IDs were minted for this revision.
