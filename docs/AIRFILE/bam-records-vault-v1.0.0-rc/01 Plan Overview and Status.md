---
title: "Plan Overview and Status"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Plan Overview and Status

Back to [[00 Start Here]]

## What AIRFILE is

AIRFILE is Kevin's name for the whole file system on bamnas plus every script, job and rule that fills it: where files land, how they get IDs, where they are stored, how they move to archive and backup, and how they reach clients. (Source: `rok/AIRFILE-Instruction.md` section 1, Dec 2, 2026.)

## The ten standing rules (AIRFILE spec section 1)

1. **Hash first [K].** Every file gets an IntakeTag (UUIDv7) and a SHA-256 before anything else. No ID is minted before the hash check.
2. **Exact duplicates consume no sequence number [K].** A duplicate gets an IntakeTag and a `locations` row pointing at the first copy. Nothing else.
3. **One minting authority [K].** `bamid` backed by `id_service` (Hetzner primary / HP Proxmox standby #1 / `bamnas` standby #2 via `sync.writer_lease` `fencing_epoch`) and Neon PostgreSQL master is the single minting authority. (`svc-ingest` writes intake rows; `bamid` SQLite is replaced as the primary authority.) Exception [K, Dec 21, 2026]: `id_service` handles delegated minting for website PPIDs (Myra oversees) before the full pipeline goes live. See [[19 Website PPID Reference]].
4. **Dry run by default.** Every `bamid` command that changes anything does nothing until `--commit` is given.
5. **Never auto-delete.** No job deletes a source, an original or a record. A source becomes removable only after the copy is verified by hash and, where required, backed up and restore-tested.
6. **Originals are write-once.** Media originals live in `G_OriginalMedia/`. Records live in Paperless. Archives in `A_Archives/` are sealed.
7. **Clouds are one-way [K].** Each cloud has `inbox/` (cloud to NAS) and `outbox/` (NAS to cloud). Never two-way sync.
8. **Copies, not moves, across work areas [K].** Check-out copies from Managed to Active. Check-in creates a new revision in Managed.
9. **Private by default.** Internal IDs never appear on the public site. A WEBID is not access control.
10. **Everything versioned.** The tool, each ID scheme, each registry schema and the spec carry SemVer numbers.

## Kevin's Dec 2 structural decisions (as recorded)

| Decision | Source |
| --- | --- |
| Documents (xlsx, csv, docx, doc, PDF) get a separate Paperless-ngx pipeline and ID scheme | AIRFILE spec sections 3.2.6, 5.1, 5.5; Rose records v2 |
| Archives get their own IDs and separate storage | AIRFILE spec sections 3.2.8, 5.3, 7 |
| One standard script creates IDs and runs dedup and checks (`bamid`) | AIRFILE spec section 4; Draco spec v2.1.4 |
| System named AIRFILE; IDs: IntakeTag UUID, TT-ID (replaced TMP), WEBID (internal-only; was PermID), IVID, DOCID, OPRA IDs, ARC | AIRFILE spec changelog 1.0.0-draft; v1.0.0-rc updates |
| Nothing implemented until AIRFILE is approved | AIRFILE spec header: "Nothing is implemented until Kevin approves." |
| Time Machine share: 2 TB for the whole share | AIRFILE spec 5.13; Rex tree v2.3.1 section 4 |
| Cold tier: Kevin's 5 TB external drive interim (priority 1–4 only); ≥16 TB upgrade recommended for full cold archive | AIRFILE spec 5.4, 5.11; v1.0.0-rc |
| Disaster copy: both an offsite drive (A) and an archive-only cloud copy (B, Backblaze B2 with ≥60–90 day object lock, default) | AIRFILE spec 5.11; Decision 2 [K, Dec 21] |
| Separate intake paths: historical records, historical media, historical archives, full drives, current records, current media | Rex tree v2.3.1 section 3; AIRFILE spec section 5 |
| Current to archive, current to backup, automated backup | AIRFILE spec 5.10, 5.11, 5.12 |
| Cloud intake and upload folders only, never mirrors: Dropbox, OneDrive personal, OneDrive for Business, Seton Hall OneDrive (plus Google, added Dec 2) | Rex tree section 5; AIRFILE spec 5.8 |
| Shared (free naming), Active (free naming), Managed (automated naming); lifecycle Managed to Active to Managed to archives and backups | Rex tree section 1; AIRFILE spec 5.9 |

## Kevin's Dec 11 locked rules (repo `docs/DECISIONS-2026-12-11.md`, merged in PR #16) [V]

- **OPRA Option B:** one OPR per received production (ORQ plus delivery). One copy of each SHA-256 underneath. Two productions of the same bytes get two OPRs, two receipts and one content row. `opra.*` and `priv.place_geo` now live in PostgreSQL (`R_OPRA/_admin/opra.sqlite` superseded as primary).
- **Physical records Option A:** inventory existing Paperless ASNs, including trash, before pairing. In production, pre-reserve serials at label print only after that inventory is recorded as `cutover_inventory`. A reserved serial stays `reserved` until the first verified barcode scan binds it.
- **Deletion gate:** every manifest member needs a backup SHA-256 and a verified offsite restore readback (`offsite: true`) before any source removal. Kevin's manual approval is part of any source removal (AIRFILE rules 5 and 6 and the retention rule; see [[10 Backups and Deletion Gate]]).
- **Break-glass:** only `KevinBaron`, from an interactive session, after three warnings in order, confirming `BREAK-GLASS` plus the short hash slice (first 4 + last 6 chars of the manifest SHA-256, per Dec 21 follow-up item 14). Bots, automation and service accounts cannot use it. Logged in `deletion_audit`, which cannot be updated or deleted. (`bamadmin` is reserved for NAS admin break-glass only.)
- **Brand and location names** may appear as places, descriptions or file names, never as a claim of client or endorsement. Private street addresses, house numbers, GPS, device serials, MAC addresses and setup codes stay excluded.
- **`location_id`:** random 4-character mixed-case alternating code per established place (stored uppercase inside website PPIDs). **`shoot_id`:** `DDY##` in even years, `YDD##` in odd years, **1-hour slots × 4** (max 4 visits/hr + `capture_utc` in DB; NO `mtime` fallback).
- These are "pre-implementation rules" and "do not activate production cutover. `AIRFILE_MODE` stays `pilot` until Kevin approves a paired inventory, a pinned issuer, and the separate operator and restore secrets."

## What is not settled

- All 21 section 13 decisions and N1–N16 were answered by Kevin on Dec 21, 2026 (see [[13 Open Decisions]] and [[14 Decision Log]]).
- Website PPID format, `TT-ID` format (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`, 20 chars, ISO 7064 Mod 37,36), `CLIENT5`, staged `D001`/`V001` registry labels, and the retired `expired` schema for PR #17 `PP-` IDs (including `PP-DOC-...`) are settled in v1.0.0-rc.
- Retention owner is roK, with 8 approvers required for permanent archival destruction (Kevin override after warnings). Rose drafts the retention register; nothing is disposed of until it exists. See [[07 Disposition and Retention]].
- Production cutover & live-host checks remain pending (`SELECT version();` on Neon PostgreSQL, Paperless-ngx live version on `bamnas`). bamnas hardening stays deferred until the project is complete (Kevin, Dec 29, 2026). `AIRFILE_MODE` is still `pilot`.

## Two levels: protocol and BAM media pipeline (Kevin, Dec 21, 1:11 AM ET) [K]

The BAM record management protocol is the larger manager. The BAM media pipeline, with website PP-IDs and pipeline TT-IDs, sits inside it. The NAS-wide and business-wide identifiers for records, papers, files, media, music and other items are a separate registry under the protocol. The two must not conflict; they are two different things. See [[20 Protocol and Pipeline Scope]].

## Status summary (Dec 23, 2026)

| Area | State |
| --- | --- |
| Design | Scrubbed release candidate v1.0.0-rc. Pending Kevin approval & live-host checks. |
| Code | Repo `main` at `b69c88f` (PR #17 merge, Dec 18, 6:55 PM ET). Local pilot only. [V from GitHub commit list] |
| NAS | Unchanged by this design. |
| Retention | Owner (roK) & 8 approvers named; retention register draft pending (Rose). |
| Go-live security gate | bamnas hardening (2FA, vaulting, `rokbot` split, `UGREENlink`) stays deferred until the project is complete. Checklist remains in [[17 Access and Go-Live Security Gate]] and [[23 Deferred Final Tasks]]. |
