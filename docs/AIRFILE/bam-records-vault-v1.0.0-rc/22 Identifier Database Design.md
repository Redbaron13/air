---
title: "Identifier Database Design"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — aligned with PostgreSQL 15+ SQL DDL (53 tables, 6 schemas)"
owner: roK
---

# Identifier Database Design

Back to [[00 Start Here]]. Related: [[02 Identifiers]], [[09 Automated ID and File Creation]], [[19 Website PPID Reference]], [[20 Protocol and Pipeline Scope]], [[21 Open Decision Guide]], [[26 Revised AIRFILE Specification (BAM Media Pipeline)]], [[27 Lightroom Classic and Creative Software Integration]], [[28 v0.9.1 Revision Rationale and Change Summary]].

**Status:** Release Candidate `v1.0.0-rc`. Companion files: `22 Identifier Database Design.sql` (full greenfield PostgreSQL 15+ DDL — **53 tables across 6 schemas**) and `22 Identifier Database Design.migration_v08_to_v091.sql`.

> [!IMPORTANT]
> **Key v0.9.1 / v0.9.2 / v1.0.0-rc Database Alignment (53 Tables, 6 Schemas):**
> - **All 8 live-reproduced SQL bugs fixed:** `NULLS NOT DISTINCT` on `ids.website_ppid`, single active target on `ids.alias`, `UPDATE`/`DELETE`/`TRUNCATE` immutability triggers, composite `(id_uid, family)` FKs, `UNIQUE (parent_uid, rendition)` on `ids.derivative`, `ids.place` self-merge block, `ids.tt_item` label checks + `parent_tt_uid` branching DAG, and `bytes > 0` CHECK + `content_state` (`precursor_stub` / `verified` / `quarantined`).
> - **Complete 53-table footprint:** `ids` (37), `priv` (1: `priv.place_geo`), `opra` (2: `opra.request`, `opra.production`), `biz` (6: `biz.owner`, `biz.catid`, `biz.nasid_counter`, `biz.item`, `biz.item_catid`, `biz.item_link`), `expired` (1: `expired.retired_identifier`), `sync` (6: incl. `sync.writer_lease` with `fencing_epoch` and `sync.job_queue`).
> - **Privacy & RBAC enforced:** `priv.place_geo` and `opra.*` isolated from `id_reader`; real `GRANT`/`REVOKE` roles (`id_service`, `id_sync`, `id_reader`, `myra_owner`, `opra_reader`, `bam_admin`); `sensitivity`, `cloud_b_allowed`, and `environment` columns added; `ids.audit_log` hash chain computed via trigger with advisory lock.
> - **Document dual-hash tracking:** `ids.document_version` tracks both original bytes (`sha256`) and OCR'd PDF/A bytes (`pdfa_sha256`, Paperless `archive_checksum`) across the 18-status `CHECK` enum.
> - **Atomic overlap prevention:** `sync.sequence_block` uses `EXCLUDE USING gist` instead of a race-prone trigger.
> - **SQLite offline mirror parity caveats:** SQLite lacks PostgreSQL schemas, persistent regex `~`, `timestamptz`, DB RBAC (`GRANT`/`REVOKE`), `pgcrypto` advisory-locked hash chains, `NULLS NOT DISTINCT` (on older builds), and `EXCLUDE USING gist`. Use `ids_*` / `sync_*` table prefixes in local SQLite and treat Neon Postgres as the sole authoritative validator and issuer.

## 1. What you asked (Dec 21, 2:08 AM ET) [K]

- Include the schema and database design for how identifiers are tracked, looked up, managed and maintained.
- Say what redundancies and failsafes exist, and how future versions or updates to identifiers can be handled.
- Store all of this in Neon or Supabase, plus a local copy that can update while offline and push its changes to the database as soon as the internet is back.
- Explain the impact on interoperability, and whether it can be improved across Mac, PC and Linux.
- Generate and access IDs from a server with redundancies, rather than Myra handling it all. Fully automate; Myra stays in charge, but the system runs whether or not Myra is available.

## 2. Design in one picture [P]

```
 Mac / PC / Linux clients            Myra (owner, approver)        Website resolver
        |  read, request                    | review queue                 | read only
        v                                   v                              v
 +---------------------------+     +---------------------+        +------------------+
 | Local copy (SQLite)       |     | ID service (primary |        | Read API / view  |
 | offline writes allowed    |---->|  server) + standby  |<-------| ids.lookup       |
 | change log / outbox       | sync| runs bamid logic    |        +------------------+
 +---------------------------+     +----------+----------+
                                              | only writer role
                                              v
                                   Cloud master: Postgres (Neon [R])
                                   schemas: ids, priv, biz, opra, expired, sync
                                              |
                                   nightly dumps -> disaster B, NAS, local exports
```

Rules carried over:
- One minting authority (`bamid`) [K]. The ID service runs the `bamid` logic; the database enforces it by letting only one role insert IDs [P].
- Website PPIDs may be issued outside `bamid` by Myra (accepted exception, Dec 21, 12:19 AM ET) [K]. See section 9 for how automation fits.
- Hash first; exact duplicates consume no sequence number [K].
- Links are append-only; IDs are retired, never deleted [K].
- The business-wide registry is separate from the BAM media pipeline ([[20 Protocol and Pipeline Scope]]) [K].

## 3. Schemas

| Schema | Tables | Holds | Who reads |
| --- | --- | --- | --- |
| `ids` | 37 | Core identifier tables, BAM media pipeline IDs, website PPIDs, AIR records, records, archives, deletion/restore audits, sidecars, clients, audit | `id_service`, `myra_owner`, `id_reader` (scoped views/tables) |
| `priv` | 1 | Restricted private street addresses, GPS coordinates, and cluster radii (`priv.place_geo`) | `id_service` only (never granted to `id_reader`) |
| `biz` | 6 | NAS-wide and business-wide registry (`biz.owner`, `biz.catid`, `biz.nasid_counter`, `biz.item`, `biz.item_catid`, `biz.item_link`), separate from media pipeline | Protocol jobs, Kevin |
| `opra` | 2 | OPRA case details (`opra.request`, `opra.production`) | `opra_reader` (Kevin & OPRA job only) |
| `expired` | 1 | Retired legacy formats kept for future use (`expired.retired_identifier`, e.g. PR #17 PP- IDs, N15) | `myra_owner`, Kevin (read-only) |
| `sync` | 6 | Devices, HA writer lease, non-overlapping sequence blocks, job queue, change log, applied changes | `id_service`, `id_sync` |

## 4. Tables and how they cover each ID family (all 53 tables)

The full SQL is in [[22 Identifier Database Design.sql]] (same folder; open it as a file). It defines **53 tables across 6 schemas** (`ids`: 37, `priv`: 1, `opra`: 2, `biz`: 6, `expired`: 1, `sync`: 6) and requires PostgreSQL 15+ (`NULLS NOT DISTINCT`), `btree_gist`, and `pgcrypto`. It was loaded into a local PostgreSQL 16 test database on the box with no errors [V]. Constraint tests behaved as intended [V]: a second active format for one family was refused; a lowercase location code `K4p2` was refused; `DELETE` on `ids.identifier` and `ids.audit_log` was refused; overlapping sequence blocks were refused; the lookup view found both a current PPID and a legacy alias.

| ID family / concern | Table(s) | Key columns and rules |
| --- | --- | --- |
| Format versions | `ids.id_format` | family, SemVer, pattern, `check_algo` (default `iso7064_mod37_36`), status; one active format per family |
| Pipeline versions | `ids.pipeline_version` | opaque 3-char Crockford `version_id` decoupled from SemVer (`32,768` cap), `semver`, `change_type`, `assigned_at`, `assigned_by`, `note` |
| Counters | `ids.counter` | `next_value`, `max_value`, `warn_at_pct` (80%), `mint_locked` (restore lock), `training` |
| content_id (SHA-256) | `ids.content` | `sha256` PK (64 lowercase hex), `bytes > 0` CHECK, `content_state` (`precursor_stub`, `verified`, `quarantined`) |
| IntakeTag (UUIDv7) | `ids.intake` | one row per arrival; `category_hint` (Dec 15 prefix hint, never an ID); `duplicate_of` points at content |
| File copies | `ids.file_location` | one row per storage and path; unique `(storage, path)` |
| Every issued ID | `ids.identifier` | `id_value`, `id_norm` uppercase lookup key, `family`, `format_id`, `sensitivity`, `cloud_b_allowed`, `environment` (`prod`/`training`/`test`), `status`, `request_id` unique; unique `(family, id_norm)` and `(id_uid, family)`; immutable core + no deletes/truncates |
| Aliases and crosswalk | `ids.alias` | single active target (`alias_one_active_target` partial unique index); old IDs, PPIDs after WEBID, retired formats |
| Links | `ids.link` | append-only; `void:` rows require `voids_link_uid`; no UPDATE/DELETE/TRUNCATE |
| Sidecars (LR / DJI) | `ids.sidecar` | `xmp`, `srt`, `lrf`, `thm`, `aae`, `cube`, `json_manifest`; versioned `revision_no` linked to `parent_sha256` |
| Project codes | `ids.project_code` | canonical 3–5 char uppercase codes (`PPID` FK target) |
| location_id, shoot_id | `ids.place`, `priv.place_geo`, `ids.shoot` | uppercase Dec 11 codes (`[A-Z][0-9][A-Z][0-9]`, `[0-9][A-Z][0-9][A-Z]`, `[0-9][A-Z]{2}[0-9]`), self-merge blocked; private street address & GPS isolated in `priv.place_geo`; `ids.shoot` tracks `capture_utc`, `tz_offset_min`, `time_source` |
| Website PPID (merged) | `ids.website_ppid` | `project`, `loc_code`, `shoot_code`, `role` (`V/S/P/M/B/A/T/E`; `B`=Before, `A`=After), 6-digit `seq` (`1–999999`), `frame_no`/`clip_no`, unified `rendition`, publishing-gate CHECK (`live_on_site`), `UNIQUE NULLS NOT DISTINCT (seq, frame_no, clip_no, rendition)` |
| Website slots | `ids.site_slot`, `ids.site_slot_assignment` | agreed Uni-style slot ID list mapped to PPID with gallery `position` |
| TT-ID (pipeline tracking) | `ids.tt_item` | `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, fixed 5-digit, Decision 1A, ISO 7064 Mod 37,36); `seq_val` (`1..2,599,999`), `seq_letter`, `version_id` FK, `random_part`, `check_char`, `classification`, `mission_set_id`, `family_root_uid`, `parent_tt_uid` DAG, strict `relation_label` (`D###`/`V###`) confirmation CHECK |
| AIR record | `ids.air_record` | `family` `AIRID`, `seq_val` (`1..6,759,999`), `uuid8`, `check_char`, `segment_letters`, `segment_num`, `location_kind`, `location_ref`, optional `nasid` |
| Legacy TMP *(deprecated)* | `ids.tmp_id` | retained read-only for legacy crosswalks; not minted for new media in `v1.0.0-rc` |
| job_id | `ids.job` | `job_id` unique, optional `client_code` FK to `ids.client` |
| WEBID *(internal-only)* | `ids.webid` | job link; never shown in client deliveries or public website URLs |
| Derivatives | `ids.derivative` | `UNIQUE (parent_uid, rendition)`, `width_px`/`height_px > 0`, `gps_stripped` |
| IVID | `ids.ivid` | `webid_uid`, `iv_code` (`IV00–IV99`), `timestamp_ms`, `frame_number` |
| Clients & deliveries | `ids.client`, `ids.delivery_set`, `ids.client_delivery` | confirmed 5-char Crockford `client_code` (`CLIENT5`), internal `delivery_set` (`<job>_D<NN>`), external `client_delivery` (`{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`, 5-digit pad, `DELIV4` unique per client) |
| Paperless ASN | `ids.asn_reservation` | `reserved`, `bound`, `void` (Dec 11 Option A; bound requires `bound_at` + `first_sha256`) |
| DOCID and versions | `ids.document`, `ids.document_version` | unique ASN; `sha256` (original) + `pdfa_sha256` (OCR'd PDF/A / Paperless `archive_checksum`); 19-status `CHECK` enum (incl. `'GRADED'`, Decision 3A); partial unique index enforcing at most one `is_final` |
| ORQ, OPR *(isolated)* | `opra.request`, `opra.production` | moved completely out of `ids` into `opra` schema so `id_reader` cannot infer existence or status; one OPR per received production (N2) |
| ARC | `ids.archive`, `ids.archive_member` | sealed manifest SHA-256 + members linked |
| CKO | `ids.checkout` | `open`, `returned`, `stale` (30 days) |
| Deletion & restore audits | `ids.deletion_audit`, `ids.restore_verification` | immutable gate/override audit (`standard_gate` vs `kevin_override` with 3 warnings ack); V1–V4 restore checks + `object_lock_days` |
| Review queue | `ids.review_queue` | aligned with Doc 24 (`proposed_*`/`corrected_*`, `decision_reason`, `open`/`approved`/`corrected`/`rejected`/`held`) |
| Audit log | `ids.audit_log` | append-only, serialized advisory-locked SHA-256 hash chain (`prev_hash`, `row_hash`); no UPDATE/DELETE/TRUNCATE |
| Business-wide registry | `biz.owner`, `biz.catid`, `biz.nasid_counter`, `biz.item`, `biz.item_catid`, `biz.item_link` | file type, category, NAS counters, crosswalk rows to `ids.identifier`; no merging |
| Expired formats | `expired.retired_identifier` | PR #17 and legacy November IDs (immutable read-only) |
| Sync & HA orchestration | `sync.device`, `sync.writer_lease`, `sync.sequence_block`, `sync.job_queue`, `sync.change_log`, `sync.applied_change` | `writer_lease` with `fencing_epoch` prevents split-brain; `sequence_block` uses `EXCLUDE USING gist`; `job_queue` idempotent requests |
| Migrations | `ids.schema_migration` | version, checksum, who applied |

### 4.1 Lookup

`ids.lookup` searches current IDs and aliases together. A search for an old-style PPID such as `PP-EOHL-L001-260412-V0001` returns the current merged PPID as an alias match. Lookup by SHA-256 uses `identifier_sha_idx`. By content, all IDs for the same bytes are listed together.

### 4.2 Counters and sequences

- Sequential families use `ids.counter` (with `mint_locked` restore-safety flag): `tt_seq` (Decision 1A fixed 5-digit `TT{L}{NNNNN}` through `Z99999` = 2,599,999, zero rollover), `ppid_seq` (6-digit `000001–999999`), `record_asn`, `arc_seq_YYYY`, `orq_seq_YYYY`, `opr_seq_YYYY`, delivery numbers. (`TMP` counters are frozen/legacy only.)
- Random families (`WEBID`, `CKO`, `CLIENT5`, `DELIV4`, and the random 6-char tail of `TT-ID`) use unique constraints and redraw on clash. Check characters use **ISO 7064 Mod 37,36** (`0–9A–Z`, 100% single-char error detection).
- UUIDv7 families (IntakeTag, `run_id`, internal row keys) need no counter and can be made anywhere.
- After any restore, minting stays locked (`mint_locked = true`) until every counter is verified past the highest issued ID [K].

## 5. Cloud master: Neon or Supabase

Read-only check, Dec 21, 2026 [V]:
- **Neon:** one project, "Baron Aerial Media Website" (AWS us-east-1, **verify exact PG version via `SELECT version();`** — v0.8 note incorrectly said `"Postgres 19"`), with branches `production` and `website-staging`. History retention is 21,600 seconds, which is 6 hours.
- **Supabase:** four connectors. Projects found: `air` (inactive), `estate-inventory` (active), `estate-inventory-staging` (inactive), and several Lobby or LotterySaver projects (inactive). None is a BAM identifier database.

| Point | Neon | Supabase |
| --- | --- | --- |
| What it is | Serverless Postgres | Postgres plus auth, storage, APIs and dashboard |
| Already used for BAM | Yes, the website project | A project named `air` exists but is inactive |
| Branching for safe schema tests | Yes, built in | Available on paid plans [U for current plan] |
| Free tier pausing | Scales to zero when idle; wakes on connect | Free projects pause after inactivity [U for exact period] |
| Point-in-time history | 6 hours on this project [V] | Depends on plan [U] |
| Extra features | Not needed for an ID registry | Useful if the registry needs a web admin app |

**Recommendation [R]: Neon,** in a separate database (for example `bam_identifiers`) or a separate project, not in the website's tables.

- **Why over Supabase:** it is plain Postgres, which is all the ID registry needs; BAM already uses it for the website, so there is one provider and one set of credentials to manage; branching lets schema changes be tested on a copy; and it fits the budget-friendly rule if it stays within the free tier [U, check limits before relying on it].
- **Caution:** keep the ID database apart from the website database so a website credential can never write IDs.
- **Alternative: Supabase.** Choose it if you want its dashboard, auth or auto-generated API for a review app. If used, pick a plan that does not pause, because pausing would stop the ID service.
- Either way, the short cloud history means nightly logical dumps (`pg_dump`) to the NAS and disaster B are required (section 7).

## 6. Local offline copy and sync

**Local database [R, approved]: SQLite.** It is one file, runs on Mac, PC and Linux, and is already used by `bamid`, AIR and media-review.

> [!NOTE]
> **SQLite Parity Caveats:** SQLite is an offline cache and outbox — **not** a drop-in clone of the Postgres DDL. It lacks separate schemas (`ids.`, `sync.`, `priv.`, `opra.`), native regex `~` CHECK constraints, `timestamptz`, database RBAC (`GRANT`/`REVOKE`), `pgcrypto` advisory-locked hash chains, `NULLS NOT DISTINCT` (on older builds), and `EXCLUDE USING gist`. Mirror tables locally using `ids_*` / `sync_*` prefixes, omit `opra`/`priv` secrets from general client caches, and treat **Neon Postgres as the sole authoritative validator and issuer** on sync.

### 6.1 How it works
1. Each device keeps a local SQLite copy of the registry, plus an append-only `change_log` (outbox).
2. Offline, the device records intake, hashes, file locations and review notes, and writes each change to the outbox with a UUIDv7 `change_id` and a per-device sequence number.
3. A small sync agent watches connectivity. When the internet returns, it pushes the outbox in order to the ID service, then pulls changes made elsewhere.
4. The cloud records each `change_id` in `sync.applied_change`. A change sent twice is recognized and applied once (idempotent).
5. Failed pushes retry with backoff, and nothing is removed from the outbox until the cloud confirms it.

### 6.2 Never issuing the same ID twice while offline

| ID kind | Offline approach [R] |
| --- | --- |
| UUIDv7 (IntakeTag, run_id) | Made offline freely; clashes are practically impossible |
| Content SHA-256 | Computed from the bytes; the same bytes always give the same value |
| Sequential (PPID `seq`, ASN, ARC, ORQ, OPR, TMP) | **Reserved blocks.** The cloud leases a range to a device in advance, for example PPID `seq` 0101 to 0200 for the Mac. Blocks never overlap (enforced by trigger). A device mints offline only from its own block. When a block runs low, it asks for another when online |
| Random with check letter (WEBID, CKO, TT-ID if random) | Either minted only by the ID service, or issued offline as **provisional**. A provisional ID is marked `provisional` and becomes `active` only after the cloud confirms it is unique; on a clash the cloud issues a new one and keeps the provisional value as an alias |

Rules:
- Offline devices never print or publish labels, barcodes or public files that carry a provisional ID.
- ASN labels are printed only from reserved serials, as Dec 11 Option A requires, so offline label printing needs a reserved block first.
- Only registered devices with `may_mint_offline = true` may mint offline, and only within their blocks.

### 6.3 Conflicts
- Inserts of new IDs: unique constraints decide; a duplicate is rejected and logged.
- Updates to the same field on two devices: the later confirmed change wins only for descriptive fields (notes, labels); ID values, links and approvals never change silently. Conflicts go to `ids.review_queue`.
- Approvals (`kevin_approved`) are accepted only from Kevin's account or Myra as owner.

## 7. Redundancies and failsafes

| Safeguard | What it does | State |
| --- | --- | --- |
| Cloud master | One source of truth, replicated by the provider | Proposed [P] |
| Cloud history | Restore to an earlier point; 6 hours on the current Neon project [V] | Existing limit |
| Nightly logical dumps | `pg_dump` to NAS and disaster B, with SHA-256 sidecar | Proposed [P] |
| Local copies | SQLite copy on each device and on bamnas | Proposed [P] |
| Exports | CSV and JSON snapshots of every table, dated, never overwritten | Matches existing `bamid snapshot` design |
| Checksums | SHA-256 of content, exports and dumps | Existing design |
| Audit trail | Append-only `ids.audit_log`; optional hash chain | Proposed [P] |
| Never delete | Retire instead; delete triggers refuse deletes on IDs, links and audit | Tested locally [V] |
| Restore rule | Minting locked after restore until counters pass the highest issued ID [K] | Existing rule |
| Restore tests | V1 to V4 and the 35-day rule | Existing design |
| Deletion gate | Backup hash plus offsite restore readback before any removal; Kevin-only break-glass | Existing, Dec 11 [K] |
| Idempotency | `request_id` and `change_id` stop double minting on retries | Proposed [P] |

## 8. Interoperability: Mac, PC and Linux

### 8.1 Current design
- Registries are CSV files (Myra's PPI tables) and SQLite databases (media-review, AIR journal, `bamid`).
- Some paths are Windows-style, for example OneDrive `BAM Copy of Export\Transfer`.
- Dec 11 location codes were mixed case (`K4p2`), which can clash on case-insensitive systems such as Windows and default macOS.
- Access is mostly by file or command line on one machine.

### 8.2 Improvements [R]
1. **Uppercase codes** in IDs (already decided for location codes, Dec 21, 1:33 AM ET). Lookups use the uppercase form.
2. **Safe characters only:** letters, digits and hyphens in IDs; no spaces or characters reserved on Windows (`< > : " / \ | ? *`).
3. **Paths:** store paths with `/` separators and UTF-8 in NFC form; keep the original path as recorded for reference; avoid names that differ only by case.
4. **Standard formats:** UTF-8 CSV and JSON exports, ISO 8601 timestamps in UTC with ET shown to people.
5. **HTTP API** from the ID service: look up, request, review. Clients on any platform use the API or read exports, instead of opening shared database files over SMB (the `bamid` authority is never opened over SMB [K]).
6. **SQLite locally** on every platform; Postgres in the cloud.
7. **Command-line tool** that runs the same on Mac, PC and Linux (Python), calling the API when online.

## 9. Automation and server redundancy [P]

### 9.1 Design
- **ID service (Decision 2B — LAN-first):** a small server program running `bamid` logic behind `sync.writer_lease` (`fencing_epoch`). **PRIMARY on HP Proxmox VM 102** (`hp-vm102-primary`), **Standby #1 on Hetzner** (`hetzner-standby-1`), **Standby #2 on `bamnas`** (`bamnas-standby-2`).
- **Single writer:** only the `id_service` database role can insert IDs. Devices send requests; they do not write IDs directly, except offline within reserved blocks, which the service confirms on sync.
- **Queue:** requests (new file, website PPID request, review result) go into `sync.job_queue`; workers process them in order; retries are safe because of `request_id` idempotency keys.
- **Scheduled jobs:** intake scan, hash and duplicate check, candidate lists, exports, dumps, counter checks, stale check-outs.
- **Health checks:** each instance reports health; if the primary stops, the standby takes over. Only one instance is active as writer at a time via **`sync.writer_lease` (`fencing_epoch`)**, so failover cannot create two writers (split-brain).
- **Review queue:** uncertain items (missing GPS, possible relatives, low confidence) wait in `ids.review_queue`. Automation continues with everything else.

### 9.2 Myra's role
Myra stays in charge as owner and approver: she reviews exceptions, approves QC and privacy outcomes, and can pause the service. The service does the routine issuing and lookups, so it runs when Myra is not available.

### 9.3 Fit with the minting rules [K, Dec 21, 10:21 AM ET]
- `bamid` remains the one minting authority [K]. The ID service runs the `bamid` logic as the pinned `id_service` writer role.
- Website PPIDs: **approved [K, 10:21 AM ET]** — the automated ID service may issue merged website PPIDs on Myra's behalf (repurposing/retiring `mint-ppid`); Myra monitors, reviews, and can correct, and Kevin's approval controls `live_on_site`.
- TT-IDs: **approved [K, 10:21 AM ET]** — issued by the automated ID service, with Myra monitoring.

## 10. Future versions and updates to identifiers

1. **Format versions:** each family has rows in `ids.id_format` with a SemVer `format_version`. Only one is active per family.
2. **Changing a format:** add a new format version, test it on a Neon branch or local copy, then switch which version is active. Old IDs are never rewritten.
3. **Aliases:** every old ID stays searchable through `ids.alias`. Example: when PPIDs moved from `L001`/`YYMMDD` to Dec 11 codes, any old-style PPID would be kept as an alias. None were issued, so none exist today [V].
4. **Migrations:** schema changes are numbered in `ids.schema_migration` with a checksum, applied in order, and tested on a branch first.
5. **Retired formats:** kept in `expired` for future use, as you asked for PR #17.
6. **Rollback:** a migration can be reversed from the branch or from the nightly dump; issued IDs are not lost because they are append-only.

## 11. Resolved Points & Remaining Open Items (`v1.0.0-rc`)

*(Resolved Dec 21, 2026 & v0.9.1/v1.0.0-rc:)*
- **Cloud master:** Neon Postgres (separate database from website tables; nightly dumps to NAS + Backblaze B2 with ≥60–90 day object lock).
- **PPID issuing for Myra:** Approved — `id_service` may issue merged website PPIDs on Myra's behalf.
- **TT-ID format, check & issuer:** `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, ISO 7064 Mod 37,36, opaque 3-char Crockford `VVV`), issued by `id_service`; `D###`/`V###` stored in `ids.tt_item.relation_label` column (not ID suffix) with `parent_tt_uid` branching DAG.
- **ID service placement (Decision 2B):** Primary on HP Proxmox VM 102, Standby #1 on Hetzner, Standby #2 on `bamnas`, fenced by `sync.writer_lease` (`fencing_epoch`).
- **Offline issuing:** Intake/hashes/notes freely; sequential IDs offline only from non-overlapping `sync.sequence_block` ranges; random IDs offline only as `provisional` until cloud confirmation.

*(Still open before production cutover:)*
- Run `SELECT version();` on the target Neon project to verify exact PostgreSQL server version before applying `22 Identifier Database Design.sql` (requires PG 15+ for `NULLS NOT DISTINCT`).
- Freeze canonical rows in `ids.project_code`.
- Finalize `biz` business-wide registry ID format and issuer (separate from media pipeline).
- Provision isolated `training` / `test` Neon branch (never share production counters).
