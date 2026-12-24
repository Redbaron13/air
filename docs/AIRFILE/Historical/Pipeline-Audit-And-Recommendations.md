# AIRFILE & AIR Pipeline Audit, Blockers, Cloud Integration, and Action Checklist

**Audit Date:** December 11–12, 2026  
**Evaluated Repository:** `Redbaron13/air` (`origin/main` @ `0dacbae` + PR branch `feat/r2-db-pp-ids-and-docs`)  
**Host Environment:** Windows 11 + WSL2 Debian (`6.18.58.1-microsoft-standard-WSL2`, x86-64, Python 3.13.5, Bun 1.4.5, Node v22/v26)

---

## 1. Functional Build & Test Summary

### Verified Passing Suites (After Hardening & Build-Out)
- **`pipeline/tests`**: **49 / 49 passed** (includes 4 new tests in `pipeline/tests/test_r2_db_and_pp_ids.py` covering `PP-` ID generation, `identifier_registry` export, live HTTP SigV4 R2 upload + SHA-256 readback + tamper detection, and `GCSHttpTransport` wiring).
- **`media-review/tests`**: **41 / 41 passed** (includes `media-review/tests/test_pp_ids.py` covering `mint-ppid --owner-myra` and `exports/identifier-repository.json`).
- **`airfile` unit & recovery suite**: **44 / 44 passed (0 skipped)** when executed via `~/.venvs/airfile/bin/python` with `~/.local/bin` on `PATH` (including `test_cold.py` with real `restic 0.18.0`).
- **TypeScript review console (`bun run build`)**: `tsc --noEmit` exited `0` (83 packages via `bun install --frozen-lockfile`).
- **Release integrity (`./airfile-run doctor`)**: `files: 99`, `changed: []`, `ffmpeg: true`, `ffprobe: true`, `pdftoppm: true`, `git: true`, `PIL: true`, `zxingcpp: true`.
- **Live PostgreSQL 16 + HTTP SigV4 R2 End-to-End Drill**: Verified against `docker compose up -d postgres` (`postgres:16`): `ensure_postgres_schema` initialized all **26 tables** (`missing_tables: []`), `publish.publish()` uploaded 4 approved WebP derivatives via `PurePythonS3Client` SigV4, verified remote SHA-256 bytes, recorded 4 `publication_records` rows, and synced all 26 tables (`assets`, `asset_copies`, `public_copy_approvals`, `place_shoots`, `publication_records`, `identifier_registry`, etc.) into live PostgreSQL.

---

## 2. What Is Blocking the Pipeline From Functioning Correctly (Pointed & Direct)

1. **Missing Vision AI Runtime (`OLLAMA_URL` / `AZURE_OPENAI_API_KEY`):** Out of the box, `pipeline/air/backends.py` falls back to `backend = "skip"`, producing `alt_text = None` and `agreement_score = None`. Because `manifest.build_manifest()` requires non-empty `alt_text` and `approval_state IN ('APPROVED', 'AUTO_ACCEPTED')`, automated `ai -> manifest -> publish` produces **0 publishable items** unless a vision server or manual approval runs.
2. **GPS-Less Media Halts Downstream Grouping & Compilation:** `pipeline/air/group.py:group_location()` filters strictly for `latitude IS NOT NULL AND longitude IS NOT NULL`. Any drone/ground photo missing GPS EXIF receives `location_id = NULL`, causing `group.assign_ids()` to compile `0` assets, `derive.derive()` to render `0` derivatives, and `manifest` to output `0` records.
3. **Unauthenticated & In-Memory Review Console (`server.ts` + `src/store.ts`):**
   - `origin/main` hardcoded `const HOST = "0.0.0.0"` in `server.ts` with zero authentication on mutation endpoints (fixed in our branch to `process.env.HOST || "127.0.0.1"`).
   - `server.ts` `/api/review/overview`, `/api/review/health`, `/api/pipeline/run-orchestrator`, and `/api/pipeline/run-cloud` operate on a simulated in-memory array (`src/store.ts`) rather than live PostgreSQL, Redis, or real Ollama VRAM calls.
   - Only `/api/assets/pending`, `/api/review/assets`, and `/api/review/journal/tags` read `Database/tempID.db`.
4. **Per-Item SQLite Transaction Overhead in `pipeline/air/ai.py`:** `ai._per_item()` opens/commits per-asset across `exif`, `describe`, `reason`, and `validate`. In our 240-asset stress run (`tools/stress_pipeline_extended.py`), those 4 stages took **88.82 s** compared to **2.12 s** for `prep.scan` and **0.80 s** for `group`+`id`.
5. **Split-Brained Local State vs. `origin/main`:** `/home/admin/development/github/air` still holds an uncommitted Dec 8–9 patchset (`crosswalk.py`, `finalization.py`, `november_v7.py`, `virtual_hardware.py`, `tools/*.sh`) on top of commit `52fc284`, whereas `origin/main` advanced to `0dacbae` (PR #16). Note also that `pipeline/air/group.py:assign_ids()` on `origin/main` compiles unreviewed assets if they have `location_id` + `confidence >= 0.7`, whereas the Dec 9 local patchset gated `assign_ids()` on `approval_state IN ('APPROVED', 'AUTO_ACCEPTED')`.
6. **Dormant Local Services & Unhealthy Paperless Staging Containers:** `docker ps` shows `airfile-paperless-staging-paperless-1` and `paperless-webserver-1` in `(unhealthy)` state; no Ollama instance is running on `127.0.0.1:11434`; no live R2/GCS/Neon credentials are loaded in `.env`.
7. **R1 Google Cloud Auth Blocked Awaiting Human Credentials:** `gcloud` is not installed on the host and no `CLOUDSDK_AUTH_ACCESS_TOKEN` / `GOOGLE_APPLICATION_CREDENTIALS` / `GCS_BEARER_TOKEN` exist.

---

## 3. Missing vs. Scaffolded vs. Live Matrix

| Component | Status | Exact State & Gap |
|---|---|---|
| **AIRFILE Custody Core (`airfile/`)** | **LIVE (Pilot)** | Intake, SHA-256 object store, `bamid` + independent ledger, Code 39 barcodes, Private OPRA Option B, `restic` Tier B, restore drills, and `deletion.py` break-glass all verified. |
| **AIR Offline Prep, Grouping & `PP-` IDs** | **LIVE (Local)** | `prep`, `ai exif`, `group`, `place_assign`, `case`, `derive`, `manifest`, `pp_ids`, and `identifier_registry` all work end-to-end. |
| **Myra `media-review` Catalog** | **LIVE (Local)** | SQLite WAL + FTS5, write-gate triggers, inbox workflow, `mint-ppid`, and deterministic Obsidian vault export all verified at 1,000-item scale. |
| **`R2DatabaseConnection` (`r2_db.py`)** | **BUILT & VERIFIED (Local PG + SigV4)** | `PurePythonS3Client` + `publication_records` + 26-table Postgres sync verified against Docker Postgres 16 and local HTTP SigV4 R2 server. Needs real Cloudflare R2 + hosted Neon/Cloud SQL credentials to go live. |
| **`GCSStorage` (`GCSHttpTransport`)** | **SCAFFOLDED -> WIRED (Needs R1 Token)** | Now has real GCS JSON/Media REST transport (`put`, `get`, `head`, `list_keys`); needs `GCS_BUCKET` and `GCS_BEARER_TOKEN` / `CLOUDSDK_AUTH_ACCESS_TOKEN`. |
| **Bun Review Console (`server.ts`)** | **SCAFFOLDED / HYBRID** | Needs real Postgres/journal backing for `/overview` & `/health`, auth/CSRF protection, and real `pipeline.air` subprocess orchestration replacing `src/store.ts` simulation. |
| **Transactional Outbox (`sync.py`)** | **SCAFFOLDED** | `sync.py` performs full-table snapshot upserts rather than incremental change-log streaming or conflict resolution UI. |
| **Live Vision & Photogrammetry** | **SCAFFOLDED / HELD** | Ollama/Azure HTTP calls exist in `backends.py`, but no live model arbitration or 3D meshing worker exists. |
| **Physical Hardware & Site Cutover** | **MISSING (Site Evidence Due)** | Canon DR-C225 label contrast trial, real DJI SD card N100 benchmark, NAS UGOS reboot mount persistence, external TLS gateway playback, and Gate 1 signed Paperless inventory remain unexecuted. |

---

## 4. 14 Pointed Recommendations (Action Checklist)

- [ ] **1. Run `bash tools/secure_and_bring_live.sh --bring-live`** before any service startup to enforce `0600`/`0700` permissions, verify `release.json` checksums, confirm loopback binding, and run all 134 tests.
- [ ] **2. Reconcile the diverged Dec 8–9 local patchset (`/home/admin/development/github/air`) with `origin/main`:** Decide whether to port `crosswalk.py`, `finalization.py`, `november_v7.py`, and `group.assign_ids(allow_unreviewed=False)` into a follow-up PR so the two local checkouts never drift again.
- [ ] **3. Provision & verify a live Ollama vision model (`qwen2.5-vl:3b`) or Azure OpenAI key:** Set `AIR_VISION_BACKEND=ollama` and `OLLAMA_URL=http://127.0.0.1:11434` so `ai describe/reason/validate` populate real `alt_text` and `agreement_score` instead of `skip`.
- [ ] **4. Add a non-GPS fallback cluster / manual-place path in `pipeline/air/group.py`:** Allow indoor, scanned, or GPS-denied media to enter a named `location_id` / `place_code` via `media-review` or explicit `--place` override instead of stalling at `assigned: 0`.
- [ ] **5. Batch SQLite commits inside `pipeline/air/ai.py:_per_item()`:** Wrap per-stage pass inserts inside `with journal.transaction():` to cut `ai` stage runtime on 240+ assets from ~89 s down to <5 s.
- [ ] **6. Replace `src/store.ts` simulation in `server.ts` with real SQLite/Postgres queries and auth:** Wire `/api/review/overview`, `/api/review/health`, and orchestrator buttons to `Database/tempID.db` / PostgreSQL and require bearer/Basic auth + CSRF origin checks before exposing beyond loopback.
- [ ] **7. Add `boto3>=1.35` to `pipeline/requirements.txt` (optional alongside `PurePythonS3Client`):** Ensures multipart large-object support and standard S3 SDK pooling in containers alongside the zero-dependency SigV4 fallback.
- [ ] **8. Supply live Cloudflare R2 credentials & run `publish` + `r2-verify` on a 1-asset public canary:** Populate `R2_ENDPOINT`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, verify bucket ACLs deny public listing/private prefixes, and audit any pre-existing objects in R2.
- [ ] **9. Connect live hosted PostgreSQL (Neon or Cloud SQL) & verify 26-table parity:** Set `AIR_DATABASE_PROVIDER` (`neon` or `cloudsql`) and connection string, run `./airfile-run media sync` and `r2-status`, and confirm `missing_tables: []`.
- [ ] **10. Execute GCP R1 onboarding with explicit human approval:** Install `gcloud` (with consent), authenticate via connected account or Service Account impersonation (never static JSON keys), create/bind `<PROJECT_ID>`, and configure `GCS_BUCKET` + Cloud Run IAP.
- [ ] **11. Fix unhealthy Paperless staging containers (`airfile-paperless-staging-paperless-1` & `paperless-webserver-1`):** Inspect `docker logs`, verify `unpaper` / healthcheck endpoint & Redis/Valkey connectivity, and re-run `acceptance_paired.py`.
- [ ] **12. Enforce `PP-` permanent identifier export after every batch:** Mirror `exports/identifier-repository.json` to an independent backup/Obsidian path via `AIR_IDENTIFIER_REPO_PATH` and run `media-review mint-ppid --owner-myra` after inbox approvals.
- [ ] **13. Install Playwright + Chromium in `~/.venvs/airfile` for full UI regression:** Run `pip install playwright && python3 -m playwright install chromium` so `stress_system.py` exercises live browser rendering instead of `--skip-browser` HTTP smoke mode.
- [ ] **14. Complete physical site sign-off before lifting `AIRFILE_MODE=pilot`:** Execute physical Canon DR-C225 barcode sheet scan, full DJI SD card N100 benchmark, NAS UGOS reboot mount check, signed Gate 1 Paperless inventory, and an off-host `restic` key-only restore drill.

---

## 5. Google Cloud Projects & Storage Integration Guide

### Architecture
- **Compute:** `deploy/Dockerfile` (Python 3.12 + FFmpeg worker jobs) and `deploy/Dockerfile.review` (Node 22 Express/WS console on `$PORT=8080`). Neither sets `AIRFILE_MODE=production`.
- **Database:** Cloud SQL for PostgreSQL via `AIR_DATABASE_PROVIDER=cloudsql` and `CLOUDSQL_DATABASE_URL="postgresql://USER:PASSWORD@/DATABASE?host=/cloudsql/PROJECT:REGION:INSTANCE"` (or Cloud SQL Auth Proxy over TCP `127.0.0.1:5432`).
- **Object Storage:** `pipeline/adapters/storage.py` now includes `GCSHttpTransport` implementing GCS JSON/Media REST (`put`, `get`, `head`, `list_keys`) using `GCS_BEARER_TOKEN` or `CLOUDSDK_AUTH_ACCESS_TOKEN` / `CLOUDSDK_AUTH_ACCESS_TOKEN_FILE`.
- **Secrets & Auth:** Store `CLOUDSQL_DATABASE_URL`, `R2_*`, `AIRFILE_OPERATOR_SECRET`, and `AIRFILE_RESTORE_SECRET` in **Google Secret Manager**; inject into Cloud Run via `--set-secrets`; restrict Cloud Run ingress with **IAM / Identity-Aware Proxy (IAP)**; use **Service Account Impersonation** (`roles/iam.serviceAccountTokenCreator`) for local dev instead of static JSON keys.

### Step-by-Step Bring-Live Sequence
1. **Secure current code first:** `bash tools/secure_and_bring_live.sh --secure-only`
2. **Verify locally (tests + R2/DB + Docker Postgres):** `bash tools/secure_and_bring_live.sh --bring-live`
3. **Authenticate GCP (human step):** Connect Google Cloud / run `gcloud` only after user approval; set `PROJECT_ID`, `GCS_BUCKET`, and Cloud SQL instance.
4. **Provision IAM:** Grant the Cloud Run runtime service account `roles/cloudsql.client`, `roles/storage.objectAdmin` (scoped to the public derivatives bucket only), and `roles/secretmanager.secretAccessor`.
5. **Deploy & Verify:** Build `deploy/Dockerfile.review` & `deploy/Dockerfile`, inject env/secrets, run `python3 -m pipeline.air r2-status --probe`, publish 1 test asset, and verify `publication_records` in Cloud SQL.

---

## 6. Debugging Runbook (Every Failure Mode & Fix)

| Symptom / Error | Root Cause | Exact Fix / Command |
|---|---|---|
| `doctor` shows `PIL: false` or `pdftoppm: false` | System `/usr/bin/python3` ran instead of `~/.venvs/airfile/bin/python` or `~/.local/bin` not on `PATH` | Invoke `./airfile-run ...` (auto-selects `~/.venvs/airfile` & `~/.local/bin`) or `export PATH="$HOME/.local/bin:$PATH"` and use `~/.venvs/airfile/bin/python`. |
| `ValueError: Invalid pre-pipeline permanent identifier format` | Identifier passed to `validate_pp_id` didn't start with `PP` or had unsupported chars | Always mint via `pipeline.air.pp_ids.build_pp_id(...)` or normalize via `ensure_pp_prefix(...)`. |
| `sqlite3.OperationalError: no such table: ...` | Older `tempID.db` created before Dec 11/12 schema | Re-open via `Journal(journal_path(root))` (auto-runs `SCHEMA` + `ALTER TABLE` migrations). |
| `R2/S3 PUT ... failed (403 SignatureDoesNotMatch)` | Wrong `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY`, wrong `R2_ENDPOINT` (do not include bucket name in endpoint URL), or clock skew | Set `R2_ENDPOINT=https://<ACCOUNT_ID>.r2.cloudflarestorage.com`, `R2_REGION=auto`, verify system UTC clock. |
| `GCS storage needs a transport or bearer token` | `AIR_STORAGE_PROVIDER=gcs` set without `GCS_BEARER_TOKEN` or `CLOUDSDK_AUTH_ACCESS_TOKEN` | Refresh token via connected GCP auth or pass `GCS_BEARER_TOKEN`. |
| `Deletion blocked. Every file needs a SHA-256 backup...` | Normal/bot caller attempted `retire` without `offsite: true` readback proof | Complete Tier B `restic` restore drill first, or `KevinBaron` interactive break-glass with 3 ordered warnings + `BREAK-GLASS <manifest_sha256>`. |
| `paperless-staging` HTTP errors / `unhealthy` | Docker container `airfile-paperless-staging-paperless-1` failed startup or `unpaper` | `docker logs airfile-paperless-staging-paperless-1 --tail 100`; restart container and verify `http://127.0.0.1:18762/api/`. |
| `sqlite3.OperationalError: database is locked` | SQLite placed on `/mnt/c` DrvFs or multiple concurrent writers | Move `AIR_LIBRARY` / `AIRFILE_STATE` to native WSL ext4 (`/srv/...` or `/home/...`). |
