# AIR — Baron Records Management System (`Redbaron13/air`)

> [!IMPORTANT]
> **Canonical Source of Truth — `v1.0.0-rc` (December 23, 2026)**
> **`Redbaron13/air` (`AIR`)** is the authoritative source of truth for the **entire Baron Records Management System**, with the **`bam-media-pipeline`** nested inside it.
>
> - **Start Here (Active `v1.0.0-rc` Specs):** [`docs/AIRFILE/Start-Here.md`](docs/AIRFILE/Start-Here.md)
> - **Master Architecture, Conflict Audit & LAN/Tailscale Topology:** [`30 Master Architecture`](docs/AIRFILE/bam-records-vault-v1.0.0-rc/30%20Master%20Architecture%2C%20Conflict%20Audit%20and%20Network%20Topology.md)
> - **PostgreSQL 16/17 DDL (48 tables, 6 schemas, RBAC, GiST, HA lease):** [`22 Identifier Database Design.sql`](docs/AIRFILE/bam-records-vault-v1.0.0-rc/22%20Identifier%20Database%20Design.sql)
> - **Lightroom Classic & Creative Integration:** [`27 Lightroom Classic Integration`](docs/AIRFILE/bam-records-vault-v1.0.0-rc/27%20Lightroom%20Classic%20and%20Creative%20Software%20Integration.md)
> - **Paperless-ngx API-First Architecture:** [`29 Paperless-ngx Integration`](docs/AIRFILE/bam-records-vault-v1.0.0-rc/29%20Paperless-ngx%20Integration%20Architecture.md)
> - **Historical Archive & Retired PR #17 `PP-` Spec:** [`docs/AIRFILE/Historical/Changelog-Index.md`](docs/AIRFILE/Historical/Changelog-Index.md)
>
> **Key `v1.0.0-rc` Rules Overriding Earlier Sections Below:**
> 1. **Check Digits:** **ISO 7064 Mod 37,36** (pure `0-9A-Z`, 100% single-char typo catch) across `TT-ID`, `WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, `CKO`.
> 2. **Pipeline Tracking vs Website:** `TT{L}{NNNN}-{VVV}{RRRRRR}-{C}` (19 chars, natural A→Z sort, `TMP` deprecated for new runs); **6-digit `PPID`** (`000001–999999`, `B`/`A` Before/After, `1-hour × 4` slots); **`WEBID` internal-only**; **PR #17 `PP-` retired** to `expired` schema.
> 3. **Verified Live Code (`media-review/lib/place_ids.py`):** Confirms Type-2 generator includes `#aA#`/`#Aa#` (uppercase `4KP2`, **202,800** uppercase codes across `A#A#`, `#A#A`, `#AA#`) and assigns a 5th same-hour visit to the next unused `00–99` slot.
> 4. **Records & Media:** API-first Paperless-ngx (`paperless/staging/kevin-drop/` → `svc-records` → REST API, `pdfa_sha256` split, Tika + Gotenberg); preserve real `G_OriginalMedia` Lightroom layout (read-only SMB, auto-XMP off).
> 5. **Authority & Security:** Neon PostgreSQL master (verify live `SELECT version();`) + `id_service` (`sync.writer_lease` fencing epochs); P0 security hardening (2FA, vaulting, `rokbot` split, `UGREENlink` hardened, `cloud_b_allowed = false` default) **un-deferred**; Backblaze B2 **≥60–90 day object lock**.
>
> *(The existing v3.0.0 / PR #17 code overview below is retained pending code alignment PRs; where it conflicts with `docs/AIRFILE/Start-Here.md`, the `v1.0.0-rc` specification controls.)*

---

# AIRFILE & AIR Media Pipeline (`Redbaron13/air`)

**Operator Release 3.0.0 · Custody-Grade Records Preservation, Automated Drone/Site Media Analysis, and Verified Public Publishing**

AIRFILE and the **AIR (Automated Ingestion & Review)** pipeline form an end-to-end, copy-only ingestion, custody, review, archival, and controlled-publishing platform for **Baron Aerial Media (BAM)**. It is built around one core rule: **original captured bytes are sacred and immutable**. Every downstream transformation—OCR filing, barcode pairing, AI tagging, watermarked WebP rendering, client ZIP delivery, or Cloudflare R2 / Google Cloud Storage publishing—references the original SHA-256 digest without ever mutating or deleting unverified source files.

---

## Table of Contents

1. [System Architecture & The Four Subsystems](#1-system-architecture--the-four-subsystems)
2. [How Data Flows End-to-End](#2-how-data-flows-end-to-end)
3. [Identifier Architecture & `PP-` Pre-Pipeline Permanent System](#3-identifier-architecture--pp--pre-pipeline-permanent-system)
4. [R2 + PostgreSQL Database Connection & Verification](#4-r2--postgresql-database-connection--verification)
5. [Google Cloud Platform (GCP) & Storage Integration](#5-google-cloud-platform-gcp--storage-integration)
6. [Security Model, Hardening & Bring-Live Script](#6-security-model-hardening--bring-live-script)
7. [Quickstart & Daily Operator Commands](#7-quickstart--daily-operator-commands)
8. [Current Status: Live vs. Scaffolded vs. Blocked](#8-current-status-live-vs-scaffolded-vs-blocked)
9. [Verification, Stress Benchmarks & Debugging](#9-verification-stress-benchmarks--debugging)
10. [Further Reading & Vault Documentation](#10-further-reading--vault-documentation)

---

## 1. System Architecture & The Four Subsystems

The repository unifies four cooperating workspaces under one roof:

| Subsystem | Path | Runtime / Storage | Purpose |
|---|---|---|---|
| **AIRFILE Core & OPRA Desk** | `airfile/` | Python 3.11+ · SQLite (`registry.sqlite`, `authority.sqlite`, `opra.sqlite`) · HTTP (`127.0.0.1:8765`, `8776`, `8777`) | Copy-only intake (`current` / `historical` / `cloud-stage`), SHA-256 content-addressed store, `bamid` single-authority ID minting + independent ledger, Code 39 barcode reservation/scanning, Paperless-ngx filing (`V01`-only ASN), isolated Private OPRA boundary, encrypted `restic` / Tier A protection, restore drills, signed client ZIP gateway, and backup-gated deletion (`KevinBaron` break-glass). |
| **AIR Media Analysis Pipeline** | `pipeline/air/` & `pipeline/adapters/` | Python 3.11+ · SQLite (`Database/tempID.db`) + PostgreSQL (`sync.py`) · R2 / S3 / GCS (`storage.py`, `r2_db.py`) | Walks `input/`, mints `PP-` pre-pipeline permanent IDs & `temp_id`s, deduplicates by SHA-256, extracts FFmpeg video keyframes and EXIF telemetry, runs multi-stage AI (`describe`/`reason`/`validate` via Ollama, Azure, or `skip`), clusters locations (150 m Haversine) + assigns December 11 `location_id` & `shoot_code` (`DDY##`/`YDD##`), generates case studies, renders watermarked WebP derivatives, builds GPS-stripped website manifests, and records verified R2/Postgres publication receipts. |
| **Myra Media Review Catalog** | `media-review/` | Python 3 stdlib · SQLite WAL + FTS5 (`media_review.db`) | Bot-team shared review catalog. Bots query read-only (`?mode=ro`) and append findings/corrections to `inbox/`. Owner (`--owner-myra`) ingests, approves, mints `PP-` IDs (`mint-ppid`), regroups places/shoots with immutable audit logs, and deterministically exports an Obsidian vault (`vault/`), CSV, Notion sync payload, and `identifier-repository.json`. |
| **Interactive Review Console** | `server.ts`, `src/`, `public/` | Bun / Node 22 + TypeScript + Express + WebSocket (`127.0.0.1:3000`) | Web UI for reviewing `PENDING_HUMAN` assets from `Database/tempID.db`, managing tag catalogs/EXIF overrides, and inspecting simulated VRAM/pipeline status. Defaults to `127.0.0.1` (use `HOST=0.0.0.0` only inside a secured container boundary). |

---

## 2. How Data Flows End-to-End

```mermaid
flowchart TD
    IN["Raw Sources: Drone SD Cards / Scanners / Cloud / OPRA"] -->|"Closed .ready folder or stage CLI"| AF["AIRFILE Desk (registry.sqlite + objects/)"]
    IN -->|"Private OS principal & root"| OPRA["Private OPRA Console (:8776, ORQ/OPR)"]
    AF -->|"Paperless filing (V01-only ASN)"| PL["Paperless-ngx"]
    AF -->|"Archive & Protect (Tier A + encrypted restic Tier B)"| BK["Verified Backups & 35-Day Restore Drills"]
    AF -->|"handoff (verified SHA-256 copy)"| AIR_IN["AIR Pipeline input/"]
    AIR_IN -->|"prep scan (mint PP-ID + temp_id + keyframes)"| J["AIR SQLite Journal (Database/tempID.db)"]
    J -->|"ai exif + describe/reason/validate"| REV["Human Review (server.ts :3000 & media-review/)"]
    REV -->|"group location/shots/overlap/model + case + id"| COMP["Compiled ID + Watermarked WebP Derivatives"]
    COMP -->|"approve-public (rights cleared + alt_text)"| R2DB["R2DatabaseConnection (pipeline/adapters/r2_db.py)"]
    R2DB -->|"SigV4 PUT + GET SHA-256 Readback"| R2["Cloudflare R2 / S3 / GCS (Public Derivatives Only)"]
    R2DB -->|"sync_library (26 tables incl. publication_records & identifier_registry)"| PG["PostgreSQL / Neon / Supabase / Cloud SQL"]
```

### Key Architectural Invariants
- **Private Originals Never Leave Private Storage:** Only approved, watermarked derivatives under `bam/web/stills/<compiled_id>/<tier>.webp` are eligible for public R2/S3/GCS upload. Any key outside `bam/web/stills/` or containing `..` is rejected before network I/O.
- **EXIF Telemetry vs. AI Separation:** `pipeline/adapters` and `pipeline/air/backends.py` strip GPS coordinates, timestamps, altitude, gimbal pitch, and camera serials from any AI model response (`_TELEMETRY_KEYS`). Vision models cannot overwrite measured EXIF facts.
- **Public Privacy Gate (`naming.py` & `manifest.py`):** Public website manifests and titles forbid GPS coordinates, private street addresses, house numbers, MAC addresses, device serials, and unapproved client endorsements while permitting explicit place/brand labels (`role="place"`).
- **Deletion Gate & Break-Glass (`airfile/deletion.py`):** Normal callers and bots may only retire files when every manifest member has a matching backup SHA-256 and verified offsite restore readback (`offsite: true`). Only `KevinBaron` in an interactive non-bot terminal session can invoke break-glass by confirming three sequential warnings plus `BREAK-GLASS <manifest_sha256>`, appending an immutable row to `deletion_audit`.

---

## 3. Identifier Architecture & `PP-` Pre-Pipeline Permanent System

Every identifier generated across AIR and AIRFILE serves a distinct lifecycle stage and **must never be conflated**:

| Identifier | Pattern / Example | When Minted | Purpose |
|---|---|---|---|
| **`pp_id` (Pre-Pipeline Permanent)** | `PP-EASTORAN-K4P2-NG636-PHO0001-A9F3C1` | At `prep scan` or `media-review mint-ppid` | **Hard-encoded with `PP` at the front** (`pipeline/air/pp_ids.py`, `media-review/lib/catalog.py`). Permanent pre-pipeline identity tying source bytes, `temp_id`, and downstream IDs together in `identifier_registry`. |
| **`temp_id`** | `PA1B2_11D26090000-AA001` | `pipeline.air prep scan` | Local library working handle encoding kind (`P`/`M`/`D`/`X`), 4-char unique token, timestamp, subfolder code, and sequence. |
| **`location_id` (cluster) / `place_code`** | `L7K9A2B` / `K4p2` or `4Kp2` | `group location` / `place_assign.py` | Cluster key (`L` + 6 chars) used in compiled filenames; `place_code` is the random 4-char mixed-case public location ID (Type 1 letter-first or Type 2 digit-first). |
| **`shoot_code`** | `NG636` (even yr) / `7NG36` (odd yr) | `place_assign.py` / `media-review` | Capture-day chronological code (`DDY##` in even years, `YDD##` in odd years; `NG` = Dec 11, hour slot = `hour * 4`). Sorts chronologically within each year even for out-of-order ingestion. |
| **`compiled_id`** | `11D26-001L7KPHOA01-A1B2` | `pipeline.air id` | Final grouped asset identifier for website manifests and derivative output folders. |
| **`copy_id`** | `2D4-A1B2-I10` | `pipeline.air derive` | Width-tier (`2D4`=2560, `1T6`=1600, `6M7`=800, `3M2`=320) public derivative ID. |
| **AIRFILE Authority IDs** | `DOC-0000001-H`, `WEB-...`, `ARC-2026-...`, `ORQ-...`, `OPR-...`, `CKO-...`, `TMP-...` | `airfile/bamid.py` / `media_ids.py` | Check-lettered permanent registry IDs issued atomically with independent ledger persistence (`issuance_log.py`). |

### Central Identifier Repository
All generated identifiers (`pp_id`, `temp_id`, `keyframe_id`, `location_id`, `place_code`, `shoot_code`, `compiled_id`, `copy_id`, and AIRFILE `DOC`/`TMP`/`WEB`/`ARC`/`ORQ`/`OPR`/`CKO`) are persisted in SQLite (`identifier_registry`), synced to PostgreSQL (`sync.py`), and deterministically exported to:
- `library/exports/identifier-repository.json` (AIR pipeline — inspect via `./airfile-run media ids list` or `ids export`)
- `media-review/exports/identifier-repository.json` (Myra catalog — generated by `mint-ppid`)
- `<AIRFILE_STATE>/identifier-repository.json` (AIRFILE store — via `repository.export_identifiers(root)`)
- Optional global mirror path via `AIR_IDENTIFIER_REPO_PATH=/path/to/repo.json`.

---

## 4. R2 + PostgreSQL Database Connection & Verification

Cloudflare **R2 is object storage, not a relational database**. `pipeline/adapters/r2_db.py` (`R2DatabaseConnection`) couples the two layers so bytes and metadata never drift:

1. **Database Layer (`pipeline/adapters/database.py`):**
   - Selects `sqlite` (default local journal), `postgres` (`DATABASE_URL`), `supabase` (`SUPABASE_DB_URL`), `neon` (`NEON_DATABASE_URL`), or `cloudsql` (`CLOUDSQL_DATABASE_URL`) using standard `psycopg` (`postgresql://...`)—zero vendor SDK lock-in.
   - `ensure_postgres_schema(url)` applies all **26 tables** in `pipeline/sql/init_schema.sql`, including `assets`, `asset_copies`, `public_copy_approvals`, `place_shoots`, `place_audit`, `publication_records`, and `identifier_registry`.
2. **Object Storage Layer (`pipeline/adapters/storage.py`):**
   - Supports `filesystem`, `s3` (AWS S3 or Cloudflare **R2** via `R2_ENDPOINT`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`), and `gcs` (`GCS_BUCKET` + `GCS_BEARER_TOKEN` / `CLOUDSDK_AUTH_ACCESS_TOKEN`).
   - Includes **`PurePythonS3Client`**: a zero-dependency AWS SigV4 HTTPS client (`PUT`, `GET`, `HEAD`, `ListObjectsV2`) used automatically whenever `boto3` is not installed, while using `boto3` (`signature_version="s3v4"`) if installed.
3. **End-to-End Publication & Readback (`R2DatabaseConnection.publish_approved` & `verify_publications`):**
   - Queries only `asset_copies` joined with `public_copy_approvals` and `assets` where `approval_state IN ('APPROVED','AUTO_ACCEPTED')`, `rights_status='cleared'`, and `alt_text != ''`.
   - Re-hashes the local staged WebP file, uploads to R2/S3/GCS, reads back the remote bytes, verifies `remote_sha256 == local_sha256`, writes an auditable receipt into `publication_records` (with `provider`, `bucket`, `endpoint`, `etag`, `manifest_hash`, `reviewer`, `verified_at`, `release_revision`), and syncs all 26 tables to PostgreSQL (`sync_to_database`).

```sh
# Inspect SQLite + Postgres + R2/GCS readiness
./airfile-run media --library ./library r2-status --probe

# Approve a derivative and publish + verify + sync to Postgres
./airfile-run media --library ./library approve-public COPY_ID SHA256 --reason "Cleared site photo"
./airfile-run media --library ./library publish
./airfile-run media --library ./library r2-verify
```

---

## 5. Google Cloud Platform (GCP) & Storage Integration

AIR and AIRFILE integrate with GCP via standard interfaces without bundling cloud credentials in container images:

| GCP Service | Integration Point in Repo | How to Wire It |
|---|---|---|
| **Google Cloud Storage (GCS)** | `pipeline/adapters/storage.py` (`GCSStorage`, `GCSHttpTransport`) | Set `AIR_STORAGE_PROVIDER=gcs`, `GCS_BUCKET=<bucket>`, and supply an OAuth bearer token via `GCS_BEARER_TOKEN` or `CLOUDSDK_AUTH_ACCESS_TOKEN` / `CLOUDSDK_AUTH_ACCESS_TOKEN_FILE` (or attach a service account in Cloud Run/GCE). Supports `put_bytes`, `get_bytes`, `head_object`, `list_keys`, and `R2DatabaseConnection` SHA-256 readback verification. |
| **Cloud SQL for PostgreSQL** | `pipeline/adapters/database.py` (`AIR_DATABASE_PROVIDER=cloudsql`) | Set `CLOUDSQL_DATABASE_URL="postgresql://USER:PASSWORD@/DATABASE?host=/cloudsql/PROJECT:REGION:INSTANCE"` (with Cloud Run Cloud SQL Auth Proxy mount) or use Cloud SQL Auth Proxy locally on `127.0.0.1:5432`. Run `sync` or `r2-status` to apply `pipeline/sql/init_schema.sql`. |
| **Cloud Run (Review Console)** | `deploy/Dockerfile.review` | Build Node 22 image listening on `$PORT` (`8080`). Inject `AIR_DATABASE_PROVIDER=cloudsql`, `CLOUDSQL_DATABASE_URL`, and secrets via **Secret Manager**; protect with Cloud Run IAM / IAP (never expose unauthenticated `server.ts` publicly). |
| **Cloud Run Jobs / Workers** | `deploy/Dockerfile` | Python 3.12 + FFmpeg container (`AIRFILE_MODE=pilot`, `AIRFILE_BIND_HOST=0.0.0.0`). Override `CMD` to run `python3 -m pipeline.air ...` or `airfile/airfile.py`. |

**Important R1 Prerequisite Note:** Local GCP CLI (`gcloud`) installation and ADC setup require explicit human authorization (`CLOUDSDK_AUTH_ACCESS_TOKEN` or `GOOGLE_APPLICATION_CREDENTIALS` via connected account or Service Account impersonation—never static downloaded JSON keys for local dev). Google Drive sync (`_cloud/google/<account>/{inbox,outbox}/`) remains a NAS-level directory boundary, separate from GCP IAM.

---

## 6. Security Model, Hardening & Bring-Live Script

Run the included two-phase hardening and verification script before starting any local or staging services:

```sh
# Phase 1 only: tighten permissions (0600/0700), verify Git secret hygiene,
# check loopback binding, production gates, and release manifest checksums
bash tools/secure_and_bring_live.sh --secure-only

# Phase 1 + Phase 2: also run all 134 unit/integration tests, TypeScript build,
# R2/DB status check, and GCP readiness probe
bash tools/secure_and_bring_live.sh --bring-live
```

Key security controls enforced:
- `server.ts` defaults to `HOST = process.env.HOST || "127.0.0.1"` (no accidental `0.0.0.0` exposure on developer machines).
- `airfile/airfile.py` and `airfile/opra_console.py` enforce `Host` header allowlists, session tokens (`X-Airfile-Session`), Basic Auth (`AIRFILE_OPERATOR_SECRET` / `AIRFILE_OPRA_SECRET`), and separate `AIRFILE_RESTORE_SECRET`.
- `AIRFILE_MODE` stays `pilot` until `cutover_inventory`, pinned `AIRFILE_BAMID_ID` + `AIRFILE_BAMID_COMMAND`, independent ledger, and distinct operator/restore secrets are verified.

---

## 7. Quickstart & Daily Operator Commands

### Prerequisites
- macOS, Linux, or Debian in WSL2 (SQLite must live on the Linux filesystem, not Windows `/mnt/c`)
- Python 3.11+ (project venv at `~/.venvs/airfile` with `Pillow`, `psycopg`, `pypdfium2`, `zxing-cpp`, `python-docx`, `python-pptx`, `openpyxl`)
- `ffmpeg` / `ffprobe`, Poppler (`pdftoppm`, `pdfinfo`), `restic`, `git`, and Bun (`1.4+`) / Node 22

### Common Entry Points

```sh
# 1. Disposable populated AIRFILE demo desk
./airfile-run demo --open

# 2. Persistent AIRFILE general desk (http://127.0.0.1:8765)
export AIRFILE_STATE=/srv/airfile/general
./airfile-run desk --state "$AIRFILE_STATE" serve --open

# 3. Private OPRA console (separate OS account & root, http://127.0.0.1:8776)
./airfile-run private --root /srv/airfile/opra serve

# 4. AIR Media Pipeline end-to-end on a library
./airfile-run media --library ./library prep init
./airfile-run media --library ./library prep scan
./airfile-run media --library ./library ai exif
./airfile-run media --library ./library group location
./airfile-run media --library ./library id
./airfile-run media --library ./library derive
./airfile-run media --library ./library manifest
./airfile-run media --library ./library ids export

# 5. Myra Media Review Catalog
python3 media-review/bin/media-review init --owner-myra
python3 media-review/bin/media-review ingest-inbox --owner-myra --auto-approve-new
python3 media-review/bin/media-review mint-ppid --owner-myra
python3 media-review/bin/media-review export-all --owner-myra

# 6. Interactive Review Console (http://127.0.0.1:3000)
bun install --frozen-lockfile && bun run dev

# 7. Local Postgres 16 + Redis 7 via Docker Compose
docker compose up -d
```

---

## 8. Current Status: Live vs. Scaffolded vs. Blocked

| Component | Status | Notes |
|---|---|---|
| AIRFILE Core, `bamid` + Ledger, Barcode Scan, Private OPRA, Tier A + `restic` Tier B, Deletion Gate | **LIVE (Local Pilot)** | Verified across 44 `airfile` tests and 5,204-file stress benchmarks. |
| AIR Offline Prep, EXIF, `PP-` IDs, `location_id`/`shoot_code`, Watermarked WebP, Manifest | **LIVE (Local)** | Verified across 49 `pipeline/tests` and 240-asset extended pipeline stress test. |
| `R2DatabaseConnection` (R2 SigV4 + PostgreSQL 26-table sync + `publication_records`) | **LIVE (Verified against local Postgres 16 & HTTP SigV4 R2)** | Ready for live Cloudflare R2 / Neon / Cloud SQL once credentials are supplied in `.env`. |
| `GCSStorage` (`GCSHttpTransport`) | **READY (Needs `GCS_BUCKET` + Token/ADC)** | Built-in REST transport implemented; awaiting live GCP credentials (R1). |
| `media-review` Catalog + `mint-ppid` + Vault Export | **LIVE (Local)** | Verified across 41 tests and 1,000-item concurrent FTS5 stress test. |
| `server.ts` Bun Review Console | **PARTIAL / HYBRID** | Reads `PENDING_HUMAN` and tags from `Database/tempID.db`, but overview/VRAM/Postgres health panels still read an in-memory demo store (`src/store.ts`) and lack user auth middleware. |
| Live Vision AI (`OLLAMA_URL` / Azure), Unattended Auto-Merge, Production Cutover | **HELD / BLOCKED** | Vision defaults to `skip` without Ollama/Azure; auto-merge held pending labeled burst precision/recall calibration; production cutover held pending Gate 1 inventory & physical scanner/drone/NAS site trials. |

---

## 9. Verification, Stress Benchmarks & Debugging

### Run All Verification Suites
```sh
python3 -m unittest discover -s pipeline/tests -v        # 49 tests
python3 -m unittest discover -s media-review/tests -v    # 41 tests
(cd airfile && python3 -m unittest discover -v)          # 44 tests
bun run build                                            # TypeScript check
./airfile-run doctor --online                            # Release manifest & dependency check
```

### Run Extended Stress Tests
```sh
# 1. Full AIRFILE physical workload (e.g. 5,204 files + 256 MiB binary + backup/restore drills)
TMPDIR=/path/to/scratch python3 airfile/stress_system.py --count 5200 --mib 256 --skip-browser \
  --document airfile/samples/Contract.pdf --image /path/to/sample.jpg

# 2. AIR Pipeline + PP-IDs + R2 SigV4 + media-review 1,000-item stress suite
python3 tools/stress_pipeline_extended.py --assets 240 --duplicates 60 --mr-items 1000
```

### Quick Debugging Checklist
- **`doctor` reports `PIL: false` or `pdftoppm: false`:** Ensure you invoke via `./airfile-run` (which auto-selects `~/.venvs/airfile/bin/python` and prepends `~/.local/bin`) or activate `~/.venvs/airfile`.
- **`group location` assigns `0` locations:** Source images lack GPS EXIF (`latitude`/`longitude` are `NULL`). Check `ai exif` output or use `media-review` for manual place/shoot assignment.
- **`publish` returns `skipped`:** Either `AIR_STORAGE_PROVIDER=filesystem`, or `R2_ENDPOINT` / `R2_BUCKET` / `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` are unset, or copies haven't been approved via `approve-public` with `rights_status='cleared'` and `alt_text`.
- **SQLite `database is locked` or slow `ai` stage:** Ensure databases live on a native Linux filesystem (not `/mnt/c` DrvFs), and batch large runs rather than running concurrent writers against `tempID.db`.

---

## 10. Further Reading & Vault Documentation

- **Obsidian Vault:** [`docs/AIRFILE/Start-Here.md`](docs/AIRFILE/Start-Here.md)
- **Operator Procedures:** [`docs/AIRFILE/Procedures.md`](docs/AIRFILE/Procedures.md)
- **Policies & Recovery:** [`docs/AIRFILE/Recovery.md`](docs/AIRFILE/Recovery.md)
- **Acceptance Register:** [`docs/AIRFILE/Acceptance.md`](docs/AIRFILE/Acceptance.md)
- **Stress Report:** [`docs/AIRFILE/Stress-Report.md`](docs/AIRFILE/Stress-Report.md)
- **Locked Decisions (Dec 11, 2026):** [`docs/DECISIONS-2026-12-11.md`](docs/DECISIONS-2026-12-11.md)
- **Provider Configuration:** [`docs/PROVIDERS.md`](docs/PROVIDERS.md)
- **Pipeline Reference:** [`pipeline/README.md`](pipeline/README.md) · **AIRFILE Setup:** [`airfile/README.md`](airfile/README.md) · **Media Review:** [`media-review/README.md`](media-review/README.md)
