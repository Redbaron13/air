---
title: "Features"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Features

Back to [[00 Start Here]]

| Feature | What it does | Rule | State |
| --- | --- | --- | --- |
| Dedup (exact) | SHA-256 (plus Paperless `pdfa_sha256` split) before any ID; duplicate gets IntakeTag and location row, no sequence number | Never auto-delete | Live in local pilot |
| Near-match review | Perceptual hash (Myra S4) or 64-bit difference hash (3.0.0 Compare); human marks Related or Distinct with a reason | Nothing auto-skipped; similar is not duplicate | Same-batch stills only; cross-delivery and video matching open |
| Check-out / check-in | Copies from Managed to `Active/CKO-..._job/`; check-in writes new Managed revisions; conflicts go to review | Originals never checked out; stale reported weekly (V5) | Designed; CKO in code |
| Barcode scanning | Code 39 ASN labels; reserve at print, bind on first verified scan; missing, multiple, void or unknown serial goes to review | Dec 11 Option A | Live in local pilot; scanner label contrast trial not done |
| Restore tests | V1 to V4 hash and restore checks; pack-level `restic check --read-data-subset`; 35-day rule | Copy counts only after a matching restore | Live in local pilot; no offsite restore done |
| Deletion gate | Backup SHA-256 plus offsite restore readback for every member; Kevin-only break-glass (first 4 + last 6 hash slice; `bamadmin` for NAS admin) | Never auto-delete; 8 approvers for permanent archival destruction | Live in local pilot |
| Media-review catalog | Shared SQLite and FTS5 catalog owned by Myra; bots read and append to inbox; Obsidian vault export | Append-only; Myra applies corrections | Live locally; 120 items, 0 PP IDs [V] |
| Review console | Bun `server.ts` on port 3000 for human review | Loopback by default | Partial: some panels simulated, no auth |
| Publishing | `approve-public` needs rights cleared and alt text; publish to R2/S3/GCS under `PPID` (`_1920w`/`_1080p`/`_thumb`/`_proof`); SHA-256 readback receipt | Only approved watermarked derivatives; GPS stripped; `WEBID` internal-only | Built and verified locally; live credentials missing |
| Client delivery | `CLIENT5` (`{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`, 5-digit seq pad always); 30-day signed link; dispatch recorded | Kevin releases; no `WEBID` in client deliveries | Built; external TLS gateway playback not tested |
| Archive and protect | Seal ARC (`ARC-YYYY-NNNNN-C`, ISO 7064 Mod 37,36), Disaster A or Backblaze B2 (≥60–90 day object lock), drill restore | Sealed packages never edited; `cloud_b_allowed = false` default on sensitive classes | Live in local pilot |
| Identifier repository | Self-hosted PostgreSQL 17 on bam-core-02 (HPE backup; `SELECT version();` to verify), `id_service` and AIR primary on bam-core-02 via `sync.writer_lease` `fencing_epoch`, `opra.*` & `priv.place_geo` | PR #17 `PP-` IDs (incl. `PP-DOC-...`) retired into read-only `expired` schema; `TT-ID` (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`) replaces deprecated `TMP`. Permanent ID minting refuses unless a recorded successful restore test exists | Design scrubbed (v1.0.0-rc); live deploy pending |
| Website PPID lookup | Site slots point at a stored PPID; PPID resolves to the file, QC, approval and privacy | Merged format (6-digit `SEQ`, `B`/`A`, 1-hr slots × 4, `_1920w`/`_1080p`/`_thumb`/`_proof`), `id_service` delegated minting (Myra oversees) | Design scrubbed (v1.0.0-rc); no PPIDs issued |
| Bring-live hardening | `tools/secure_and_bring_live.sh` | Run before starting services | Added in PR #17 |
