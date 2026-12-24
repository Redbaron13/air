---
title: "Media and BAM Pipeline"
version: 0.9.1
date: 2026-12-21
status: "Revised v0.9.1 — aligned with Lightroom, sidecars, SQL v0.9.1"
owner: roK
---

# Media and BAM Pipeline

Back to [[00 Start Here]]

## Place in the protocol (Kevin, Dec 21, 1:11 AM ET) [K]

The BAM media pipeline sits inside the full BAM record management protocol. Website PP-IDs and pipeline TT-IDs belong here. The NAS-wide and business-wide identifiers for records, papers, files, media, music and other items are a separate registry under the protocol. See [[20 Protocol and Pipeline Scope]].

## Two media layers

1. **AIRFILE custody layer** (`airfile/`): copy-only intake, SHA-256 content-addressed store, TMP aliases, receipts, archive and backup. Originals are never changed.
2. **AIR analysis pipeline** (`pipeline/air/`): working copies for EXIF, AI description, grouping, compiled IDs, derivatives and website manifests.
3. **Myra media-review catalog** (`media-review/`): shared bot review catalog, owned by Myra.

## Myra stages S0 to S10 (Revised v0.9.1)

| Stage | What | Writes |
| --- | --- | --- |
| S0 | Source survey | Inventory (path, size, mtime, count). No copy |
| S1 | Copy to inbox | `N_MediaPipeliNe/01-inbox/{source}/{run_id}/` (wait for `.ready` marker). Source untouched |
| S2 | Hash and exact-dup check | `SHA-256` (`content_id`). **Quarantine 0-byte files** (`content_state='quarantined'`). Check `EXISTS(ids.identifier WHERE family IN ('TT','TMP'))` — **NOT** `ids.content` alone — so precursor PPID stubs never suppress real first-run TT-ID minting! |
| S3 | Metadata, `TT-ID`, and sidecars | Mint **`TT-ID`** (single pre-master ID; `TMP` deprecated for new runs in v0.9.1!). Link `.xmp`, `.srt`, `.lrf`, `.thm`, `.aae`, `.cube`, and LR `manifest.json` in **`ids.sidecar`** (handles double-ext `DJI_0002.DNG.xmp`). Route `.drp`/`.prproj`/`.psd` to project folders. Group AEB/pano/mapping via `mission_set_id` |
| S4 | Similarity check | Near-duplicate candidates. Nothing auto-skipped; auto-confirm `V###` when Lightroom JSON manifest provides `parent_tt_id` |
| S5 | Review | Side by side (or Lightroom Pick/Label signals): `approved`, `corrected`, `rejected`, `held` (`ids.review_queue`) |
| S6 | Promote original | Copy to **`G_OriginalMedia/`** preserving real Lightroom layout (verified by read-only audit before enabling!), mount **read-only** over SMB for Lightroom, verify SHA-256. Default stop for historical backlog & `personal` |
| S7 | Classify and filter | `BAM`/`PER` (`ids.tt_item.classification`), `job_id`, `sensitivity`, `cloud_b_allowed` |
| S8 | WEBID on finished master | Internal-only `WEBID` (ISO 7064 Mod 37,36) including client-only work |
| S9 | Derivatives, IVIDs, selects, delivery sets | `M_Medialibrary/` — stripped WebP (`_1920w` unified suffix), default IVIDs (`00,03,04,07,09,20,25,29`), `CLIENT5-...` delivery crosswalk |
| S10 | Archive and backup | `ARC` package; Disaster B **≥60–90 day object lock** |

See [[27 Lightroom Classic and Creative Software Integration]] for full `.lrcat`, XMP snapshot, Virtual Copy DAG, and Publish Service manifest rules.

Personal media stops at S6 unless Kevin says otherwise. Historical and full-drive intake stop at S6 by default.

## AIR analysis flow (repo README)

`prep init` then `prep scan` (mint PP ID and temp_id, keyframes) then `ai exif` and `describe` / `reason` / `validate` then human review then `group location/shots/overlap` then `case` and `id` (compiled ID) then `derive` (watermarked WebP) then `manifest` then `approve-public` then `publish` to R2/S3/GCS with SHA-256 readback, then sync to PostgreSQL.

Known blockers: no vision model connected (backend `skip`), so no automatic alt text; photos without GPS get no location, so grouping, derivatives and the manifest come out empty. See [[11 Pipeline Processing Status]].

## Filename prefixes (Dec 15)

Kevin renamed files in OneDrive `BAM Copy of Export\Transfer` with category prefixes. Observed in the Dec 15 inventory (`/workspace/staging/hero-v7-pack/incoming/INVENTORY.md`):

| Prefix | Meaning as recorded |
| --- | --- |
| `REHP_` | Hainesport real estate (some lower case `rehp_`) |
| `REINS_` | Real estate inspection or insurance |
| `CP_` | Construction progress |
| `runb_` | Rutgers / New Brunswick |
| `STT_` | Streets and transit |
| `INSP_` | Inspection |
| `UINS_` | Utilities inspection; the inventory notes "Kevin's key says UTTINSP" |
| `hyperss_`, `stt_hyper` | Hyperlapse |
| `PANO_` | Panorama |
| `REOT_` | Real estate, other (meaning not given) |
| east-orange-gov group | Recorded as a group; the exact prefix text was not confirmed [U] |

The folder held 107 JPEG stills, mostly preview size, 98 unique images. The original key message was not found as a file, so the list above comes from the inventory that applied it [U for exact key wording]. These prefixes are source filenames. They do not replace any ID; the inventory run should record them as a category hint. See [[12 Media Inventory Run (Gate 1)]].

Kevin's storage rule (Dec 9, PPI v1.3): originals stay exactly where they are with their current names; only copies are modified and renamed.

## Dec 11 naming and privacy

Brand and location names may appear as places. Private street addresses, house numbers, GPS, serials, MACs and setup codes stay excluded. Rendered derivatives drop GPS and serial tags.
