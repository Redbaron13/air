---
title: "Media Inventory Run (Gate 1)"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Media Inventory Run (Gate 1)

Back to [[00 Start Here]]

## Where this comes from

The Dec 8 AIRFILE 3.0.0 cutover plan defines Gate 1, "Scope and inventory", lead KB: "Choose the first camera card and one historical delivery. Identify general, private, client and public classes. Record drives, mount IDs, current writers, barcode stock/voids, Paperless ASNs, issued BAMIDs and existing media IDs." Evidence: "Dated inventory and two read-only comparison manifests. Sign the alias policy on p. 8. Source originals stay available."

Kevin approved Gate 1 read-only inventory + website candidate list on Dec 21, 9:29 AM ET (N10 [K]). The run mints nothing.

## Scope [K, Dec 21, N10]

- **Read-only and copy-only.** No source is moved, renamed or deleted.
- **Pilot mode.** `AIRFILE_MODE` stays `pilot`. No permanent IDs (no production `TT-ID`, `DOCID`, `WEBID`, `PPID`; `TMP` deprecated) are issued. Training letters Y and Z only if any ID is needed for a test.
- **Start from the inventories already done:**
  - Myra's OneDrive inventory, Dec 9: 4,293 files, 216.87 GB (2,733 photos, 1,134 DNG, 385 videos, 38 SRT). Coverage gaps listed, for example `/Website/Web-Ready-Assets-To_R2/02-commercial-real-estate` (3,708 items not listed).
  - roK's iCloud and PC inventory, Dec 9: iCloud Photos, iCloud Drive, local media on BAM10LPC. About 99 percent of iCloud files were cloud-only, so metadata is blank for those. Mac offline, Lightroom catalogs not checked.
  - Dec 15 Transfer folder: 107 JPEG stills, 98 unique, with Kevin's prefixes.
  - Myra's media-review catalog: 120 items, 0 with `pp_id` [V Dec 21].
- **Add** Kevin's Dec 15 prefixes as a category hint and the OneDrive `BAM Copy of Export\Transfer` folder as a source.
- **Record** for each file: source path, size, SHA-256 where the bytes can be read, type, capture date and its source, class (general, private, client, public), duplicate group, existing IDs or aliases, prefix.
- **Log** every checked photo or video in Myra's media-review catalog (Kevin's Dec 11 rule), through Myra.

## Output

A dated inventory, two read-only comparison manifests, and a list of gaps (cloud-only files, unlisted folders, missing hashes). Duplicates found by filename and size are marked probable, not verified, until SHA-256 is read.

## Does not

- Issue permanent IDs before the ID decisions are settled (decision 1).

- Remove or retire any source.
- Change the NAS or cloud accounts.

## Feeding website PPIDs [K, N10]

The run can also list website candidates for Myra: each candidate with its source path, SHA-256, project, QC and privacy state. `id_service` (Myra overseeing) can then mint website PPIDs in the merged format (Dec 11 `LOC` uppercase, `SHOOT` 1-hr × 4, 6-digit `SEQ`, `B`/`A`, `_1920w`/`_1080p`/`_thumb`/`_proof`) from that list once Kevin gives the go-ahead. The run itself stays read-only and mints nothing. See [[19 Website PPID Reference]] and [[13 Open Decisions]] N10.
