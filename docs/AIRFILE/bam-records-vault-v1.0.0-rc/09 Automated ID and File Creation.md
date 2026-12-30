---
title: "Automated ID and File Creation"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Automated ID and File Creation

Back to [[00 Start Here]]

## `bamid`: the one ID-minting script [K]

Kevin asked for one standard script that issues IDs and runs dedup and checks. That is `bamid` (Draco spec v2.1.4, extended in AIRFILE spec section 4). Rule 3: `bamid` is the only program that mints IDs.

### Commands

| Command | Does | Changes anything? | Where |
| --- | --- | --- | --- |
| `bamid version` | Prints tool, scheme, schema versions | No | Anywhere |
| `bamid hash <paths>` | SHA-256 | No | Anywhere |
| `bamid validate <ids>` | Format and check letter | No | Anywhere |
| `bamid check <paths>` | Duplicate lookup | No | Anywhere |
| `bamid plan --kind <kind> <paths>` | Hashes, finds duplicates, writes `plan.json` with placeholders only | Plan file only | PC or NAS |
| `bamid mint --plan plan.json --commit` | Assigns real IDs | Yes | NAS only (exit 4 on PC) |
| `bamid validate --registry` | Checks the whole registry | No | Anywhere |
| `bamid verify <paths>` | Re-hashes and compares | No | Anywhere |
| `bamid reconcile` | Replays CSVs, compares counters | Only with `--commit` | NAS |
| `bamid snapshot` | Dated registry copy plus `.sha256` | Yes | NAS |
| `bamid checkout` / `checkin` | Active copies; new Managed revisions | With `--commit` | NAS |
| `bamid resolve <id>` | Shows links | No | Anywhere |

Kinds: `ttid` (`TT-ID`, sole pre-master ID; `media`/`TMP` deprecated for new media), `webid`, `ivid`, `record`, `opra-request`, `opra-record`, `archive`, `checkout`, `delivery`, `client5`.

### Safety rules

- **Check character:** ISO 7064 Mod 37,36 (pure `0-9A-Z`) across `TT-ID`, `WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, and `CKO` (CRC-32 mod 26/36 superseded from v0.9).
- Dry run by default; nothing changes without `--commit`.
- Idempotency key = content_id (SHA-256; Paperless also tracks `pdfa_sha256` split).
- Primary authority uses **self-hosted PostgreSQL 16 on bam-core-02** transactions + `sync.writer_lease` (`fencing_epoch`); local SQLite caches operate offline-capable WAL mode only. The HPE server is the backup.
- After any restore, `bamid` starts `mint_locked` (exit 3) until `reconcile` shows every counter is past the highest issued ID [K].

### Exit codes

| Code | Meaning |
| --- | --- |
| 0 | OK |
| 1 | Check failed |
| 2 | Usage error |
| 3 | Authority locked or unreachable |
| 4 | Policy refusal (small batch, mint on PC, privileged class to cloud B) |

### Counters

| Counter | Used by | Range |
| --- | --- | --- |
| `tt_seq` | `TT-ID` (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`, 20 chars, fixed 5-digit, Decision 1A) | `2,599,999` cap; zero rollover |
| `media_batch` *(deprecated)* | Legacy `TMP` crosswalk only | A0001 to x9999 |
| `media_training_batch` | Y and Z test batches (same shape/length, reusable/discardable) | 39,996 |
| `media_global_seq` *(deprecated)* | Legacy `TMP` crosswalk only | 1 to 2,599,974 |
| `media_training_seq` | `TT-ID` / media training | separate |
| `ppid_seq` | Website `PPID` 6-digit `SEQ` | `000001–999999` |
| `record_asn` | DOCID and Paperless ASN | 1 to 9,999,999 |
| `archive_seq_<YYYY>` | ARC | 99,999 per year |
| `orq_seq_<YY>` | ORQ | 9,999 per year |
| `opr_seq_<YY>` | OPR | 999,999 per year |
| uniqueness table | WEBID, CKO, CLIENT5 | random |

### Registry & `id_service` topology (v1.0.0-rc)

**Self-hosted PostgreSQL 16 on bam-core-02** (HPE backup; verify with `SELECT version();`) is the authoritative registry, including `opra.*` and `priv.place_geo` (`R_OPRA/_admin/opra.sqlite` superseded as primary) and read-only `expired` schema for retired PR #17 `PP-` IDs (including `PP-DOC-...`). **`id_service`** and AIR run primary on **bam-core-02**, with the **HPE server as backup**, coordinated via `sync.writer_lease` (`fencing_epoch`). Hourly dumps to `C_CopyBackups/idtool/`; snapshots in `G_OriginalMedia/admin/registry/`; encrypted off-site Postgres backups to Backblaze B2 with continuous WAL archiving (see `docs/BACKUPS-POSTGRES.md`). Permanent ID minting refuses unless a recorded successful restore test exists.

### Jobs that are not `bamid` [K]

Records filing job (`svc-records-file`, only Paperless token), render job, backup jobs B1 to B4 and V1 to V6.

## What the repo code does today (AIRFILE 3.0.0 and PR #17)

- `airfile/bamid.py` issues DOC, ORQ, OPR, ARC, W, CKO; `airfile/media_ids.py` handles TMP batches; `issuance_log.py` is the independent ledger [V kinds in code].
- Production issuance needs `AIRFILE_MODE` out of `pilot`, a pinned `AIRFILE_BAMID_ID` and `AIRFILE_BAMID_COMMAND`, the ledger, and distinct operator and restore secrets.
- **PR #17 added more ID generators outside `bamid`:** `pipeline/air/pp_ids.py` (AIR `prep scan`) and media-review `mint-ppid --owner-myra`. `airfile/repository.py` exports AIRFILE codes with a `PP-` link.
- **Identifier registry (PR #17):** SQLite `identifier_registry` in `Database/tempID.db`, PostgreSQL `identifier_registry`, JSON `identifier-repository.json` exports, optional mirror `AIR_IDENTIFIER_REPO_PATH`.

## Delegated minting for website PPIDs (Kevin, Dec 21, 2026) [K]

AIRFILE says one minting authority. Kevin accepted that website PPIDs are precursors to the BAM ID issued later, and approved **`id_service` delegated minting** for website PPIDs with Myra overseeing (follow-up item 7 [K, 10:21 AM ET]). Website PPIDs use the merged format with Dec 11 `LOC` (uppercase) and `SHOOT` (1-hour slot × 4), **6-digit `SEQ` (`000001–999999`)**, `B` Before / `A` After (no slash), and unified `_1920w` / `_1080p` / `_thumb` / `_proof` renditions. `mint-ppid` is repurposed to mint that format via `id_service`. PR #17's `PP-` IDs (including `PP-DOC-...`) are retired to the read-only `expired` schema. `TT-ID` (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`, 20 chars, ISO 7064 Mod 37,36) tracks every item run through the BAM media pipeline. See [[19 Website PPID Reference]] and [[02 Identifiers]] sections 3.22 to 3.24.

## Folder creation

No script in the sources creates the NAS folder tree automatically. Placement is Rex's, after approval. The repo creates its own state folders (`AIRFILE_STATE`, AIR library) locally. See [[15 Folder Setup and Automations]].
