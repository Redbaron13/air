# Ranked Recommendations, Gap Resolutions & Testing Roadmap (`v1.0.0-rc`)

**Owner:** Kevin Baron (`roK` drafting) · **Date:** 2026-12-24 · **Branch:** `docs/air-v1-unified-readme-and-blocker-fixes`
**Scope:** Every outstanding blocker, spec gap, code conflict, and architectural decision found across `Redbaron13/air`, the Obsidian vault (`v1.0.0-rc`), and our isolated synthetic sandboxes (`49/49` tests passing across `air-id-issuer-sandbox` + `air-intake-preservation-sandbox`).

> **Ranking order:** **Rank 1 = largest blocker / blast radius → Rank 18 = smallest refinement.**
> Every item gives a **Recommended Solution**, **at least 1 Alternate Option**, **Why Recommended**, **Overall Impact**, and **Status** (`Applied in this PR` vs `Needs Approval / Live Host`).

---

## 1. Master Ranked Recommendations Table

### Rank 1 — [P0 SECURITY] Un-deferred NAS / Account / Cloud Hardening Before Any Real Data
- **Problem / Evidence:** `17 Access and Go-Live Security Gate.md` un-deferred 2FA, secret vaulting, `rokbot` split, and `UGREENlink` hardening ahead of real data/cloud credentials; older `23 Deferred Final Tasks.md` still records the superseded deferral.
- **Recommended Solution:** Enforce all 8 items in `17` **before** enabling `AIRFILE_MODE=production`, connecting Backblaze B2/R2/Neon credentials, or running live NAS ingest (`2FA` on `bamadmin`/cloud/GitHub, secrets in OS/password vault, `rokbot` split into named operator accounts, `UGREENlink` hardened with UPnP/WebDAV/FTPS/NFS off, `cloud_b_allowed=false` default for sensitive classes).
- **Alternate Option:** Tailscale-only remote access with `UGREENlink` turned **completely off**.
- **Why Recommended:** Hardening `UGREENlink` keeps your backup out-of-band recovery path alive if Tailscale breaks, while still closing the worst unauthenticated/shared-admin risks.
- **Overall Impact:** Prevents catastrophic credential leak, unattributed admin edits, and cloud exposure of privileged/OPRA/medical records.
- **Status:** **Approval Gate / Live Host Required** (cannot be done from repo).

### Rank 2 — [P0 INFRA] Safe HPE `OAISYS1` Hardware Maintenance Wait → Read-Only Forensic Triage → Proxmox Cutover
- **Problem / Evidence:** `31 HP Server Diagnostics and Proxmox Cutover Plan.md` confirms Proxmox VE is **not** yet installed on `OAISYS1` *(private LAN management IP redacted from public repo)*, and hardware/firmware prerequisites must complete before diagnostics.
- **Recommended Solution:** Complete iLO firmware prerequisites cleanly → run Live USB **read-only** forensic triage (`dmidecode`, ACPI `MSDM`, RAID vs HBA/IT-mode, `lsblk` serials, `smartctl`, start/mid/end byte sampling) → preserve anything recoverable to `bamnas` with SHA-256 manifest → run full diagnostics → get explicit approval → install Proxmox VE (VMs 101 Paperless, 102 `bam-pipeline`/`id_service` PRIMARY, 103 Ollama, 104 WebODM).
- **Alternate Option:** Keep `bamnas` + Hetzner as an interim 2-node pair (`id_service` + Paperless) and delay `OAISYS1` Proxmox migration until hardware checks finish.
- **Why Recommended:** Protects any recoverable OS/data/licenses on `OAISYS1` drives, avoids bricking an active iLO flash, and decouples software development from hardware bring-up.
- **Overall Impact:** Eliminates accidental data loss and establishes a reliable LAN compute host for Paperless, Ollama (air-gapped sensitive OCR/summaries), and WebODM.
- **Status:** **Blocked on Hardware Prerequisites / Human Approval** *(private IP redacted from public repo)*.

### Rank 3 — [P0 DATA INTEGRITY] Verify Live Neon PostgreSQL Version & Lock DB Boundary (`48`-table vs `26`-table)
- **Problem / Evidence:** `22 Identifier Database Design.sql` defines **48 tables across 6 schemas** (`ids`, `priv`, `opra`, `biz`, `expired`, `sync`, requiring PG 15+ for `NULLS NOT DISTINCT`, `btree_gist`, `pgcrypto`), whereas `pipeline/sql/init_schema.sql` defines **26 `public.*` tables** (media analysis). Global env lists `DATABASE_URL_BAM_REGISTRY` (`bam-registry`, hyphen) and `DATABASE_URL_BAM_PIPELINE` (`bam_pipeline`, underscore), while `pipeline/adapters/database.py` only read `NEON_DATABASE_URL`.
- **Recommended Solution:**
  1. Run `SELECT version();` on Neon to verify PG 15+ and extension availability.
  2. Keep the **48-table Identifier Authority DB** strictly separate (`bam-registry` / `DATABASE_URL_BAM_REGISTRY`) from the **26-table Media Analysis DB** (`bam_pipeline` / `DATABASE_URL_BAM_PIPELINE`) and from the website DB & `paperless_app` DB.
  3. Update `database.py:resolve_sync_url()` to accept `DATABASE_URL_BAM_PIPELINE` / `DATABASE_URL_BAM_PIPELINE_DEV` while **refusing** fallback to `DATABASE_URL_BAM_REGISTRY`.
- **Alternate Option:** Merge all 26 + 48 tables into one Postgres DB under separate schemas (`analysis.*`, `ids.*`, etc.).
- **Why Recommended:** Separate databases enforce hard credential isolation — a compromised media-analysis or website token **can never write to `ids.*` counters or read `opra.*`/`priv.place_geo`**.
- **Overall Impact:** Unblocks Stage 1 DDL deployment without risking cross-service privilege escalation.
- **Status:** **Partially Applied in This PR** (`pipeline/adapters/database.py` + unit test added); live `SELECT version();` & Neon staging DDL remain **Approval Gate**.

### Rank 4 — [P0 CODE CONFLICT] Retire Legacy PR #17 `PP-DOC-...` Export & Finish Retiring `build_pp_id` / `mint-ppid`
- **Problem / Evidence:**
  - `airfile/repository.py:72-86` still emitted `"pp_id": "PP-" + code` (retired per N15 [K], Dec 21).
  - `pipeline/air/prep.py:212` still calls legacy PR #17 `build_pp_id()`.
  - `media-review/lib/catalog.py:1318-1414` still builds 4-digit PR #17 `PP-...` IDs.
- **Recommended Solution:**
  1. Stop emitting `"pp_id": "PP-" + code` in `airfile/repository.py` (bump schema to `airfile-identifier-repository/v2`).
  2. In a dedicated follow-up code PR (after updating `test_r2_db_and_pp_ids.py` fixtures), replace `prep.py:212` with `TT-ID` issuance (`airfile/v1_ids.py`) and repurpose `catalog.py:mint_pp_ids` to call `id_service` for merged 6-digit Website `PPID`s.
- **Alternate Option:** Keep PR #17 `PP-` generation temporarily behind a `LEGACY_PR17_MODE=1` flag and write rows only to `expired.retired_identifier`.
- **Why Recommended:** Stopping `"PP-" + code` immediately prevents any new retired labels from polluting exports, while staging `prep.py`/`catalog.py` keeps existing PR #17 CI tests green until the fixture migration PR lands.
- **Overall Impact:** Eliminates the three-way meaning collision on prefix `PP-`.
- **Status:** **Implemented in PR #20 (Decision 8A)** (`repository.py` v2 export, `prep.py` switched to 5-digit `TT-ID`, `catalog.py:mint_pp_ids()` retired with exit 4).

### Rank 5 — [P0 CODE CONFLICT] Remove `st_mtime` Fallback for `shoot_id` & Enforce `capture_utc`
- **Problem / Evidence:** `media-review/RULES.md` Rule 7 explicitly instructed using file `mtime` / ingestion time when `capture_datetime` is missing, and `pipeline/air/prep.py:200` uses `source.stat().st_mtime`. Copied/synced files carry *copy dates*, corrupting `shoot_id` and even/odd-year encoding!
- **Recommended Solution:** Update `media-review/RULES.md` immediately to forbid `mtime` fallback (hold for Kevin if EXIF/`.SRT` capture time is missing). In the next pipeline PR, switch `prep.py` to read EXIF/FFprobe `creation_time` or `.SRT` telemetry, setting `time_source='unknown'` and queuing for review when missing.
- **Alternate Option:** Allow `mtime` only when explicitly tagged `time_source='mtime_unverified'` and excluded from `PPID` minting until human review.
- **Why Recommended:** A corrupted `shoot_id` becomes permanently baked into public website URLs (`PP-...-NG636-...`); holding unknown dates prevents irreversible mislabeling.
- **Overall Impact:** Guarantees accurate chronological shoot codes and prevents silent cross-year collisions.
- **Status:** **Implemented in PR #20 (Decision 8A)** (`media-review/RULES.md`, `place_ids.py`, `places.py`, and `prep.py` no longer fall back to `mtime`/ingest time).

### Rank 6 — [P0 DATA SAFETY] Live Paperless-ngx Pre-Flight & `cutover_inventory` (Including Trash)
- **Problem / Evidence:** Real `bamnas` Paperless version (`SHA-256` vs legacy `MD5` checksum migration `0016_sha256_checksums`), two unhealthy Windows staging containers, Tika/Gotenberg health, and real `cutover_inventory` ASN scan (incl. Trash) are all `[U]`.
- **Recommended Solution:** Complete the 7-item checklist in `29 Paperless-ngx Integration Architecture.md` §6 **before** enabling real records intake (verify SHA-256 checksums, test `.docx`/`.xlsx`/`.eml`/`.msg` + `.csv`, confirm V02 ASN rescan avoids `UNIQUE` crash, test `document_exporter` → `document_importer`, record `EMPTY_TRASH_DELAY=90`, verify `K_Personal` isn't double-ingested).
- **Alternate Option:** Deploy a clean fresh Paperless-ngx v3.x container on Proxmox VM 101 from day one (since Decision 19 noted existing Paperless is empty) rather than troubleshooting old `bamnas`/Windows staging instances.
- **Why Recommended:** Fresh Proxmox VM 101 eliminates legacy MD5/unhealthy-container baggage while still validating Tika/Gotenberg and `document_exporter` before a single real record enters.
- **Overall Impact:** Prevents silent hash-join failures, lost metadata after Trash expiry, and V02 scan crashes.
- **Status:** **Approval Gate / Live Host Check**.

### Rank 7 — [P0 HA ARCHITECTURE] Reconcile `id_service` Primary Host & Build Minimal HTTP/TLS Service
- **Problem / Evidence:** `22.md` §9.1/§11 lists **Hetzner primary / `bamnas` standby**, while `09` & `31` list **Hetzner primary / HP Proxmox VM 102 standby #1 / `bamnas` standby #2**. Zero code references to `id_service`, `writer_lease`, or `sequence_block` exist yet in `Redbaron13/air`.
- **Recommended Solution:** Adopt **Hetzner primary → HP VM 102 standby #1 → `bamnas` standby #2** (with `sync.writer_lease` `fencing_epoch` + pre-leased `sync.sequence_block` ranges on VM 102 so LAN scanning/ingest continues seamlessly even if WAN drops!). Build `id_service` as a minimal Python FastAPI/stdlib TLS service bound **strictly to Tailscale**, backed by Neon Postgres (`id_service` role).
- **Alternate Option:** **LAN-first** — make HP Proxmox VM 102 primary and Hetzner standby #1 (keeps LAN writes zero-latency, but public website PPID requests queue if home ISP/power fails).
- **Why Recommended:** Our `WriterLeaseSimulator` in `air-id-issuer-sandbox` proved pre-leased `sequence_block` ranges give you **both** benefits: 24/7 website/cloud availability on Hetzner **and** uninterrupted offline LAN minting on VM 102!
- **Overall Impact:** Eliminates the NAS-only SMB bottleneck without risking split-brain counters.
- **Status:** **Decision 2B Locked (LAN-first: HP Proxmox VM 102 PRIMARY → Hetzner Standby #1 → `bamnas` Standby #2)**; Stage 2 build pending.

### Rank 8 — [P1 SPEC GAP] `TT-ID` Post-`259,999` Rollover & ASCII Sort Anomaly
- **Problem / Evidence:** `02` §3.23 warns at `>=80%` (`208,000`) and specifies rolling to `TT{L}{NNNNN}`, but our sandbox test proved **all three naive candidates** (`TTA00001` 20-char, `TT2A00001` 21-char, `TT260000` 20-char) sort **before** `TTZ9999-...` under ASCII string sorting!
- **Recommended Solution:** Adopt fixed **5-digit `TT{L}{NNNNN}`** (`2,599,999` cap) **before issuing real ID #1** — costs 1 extra character and eliminates rollover code forever! *(If keeping 19-char `TT{L}{NNNN}`, sort exclusively by `ids.tt_item.seq_val` in SQL/UI and restart rollover at `TTA00001`.)*
- **Alternate Option:** Keep 19-char `TT{L}{NNNN}` up to `259,999` and trigger manual rollover at 80% warning.
- **Why Recommended:** Zero rollover complexity means zero chance of broken sort/lookup during peak season.
- **Overall Impact:** Prevents broken lexicographic sorting when asset #260,000 arrives.
- **Status:** **Implemented in PR #20 (Decision 1A)** — fixed 5-digit `TT{L}{NNNNN}` (20 chars, `2,599,999` cap) in `airfile/v1_ids.py` & `22.sql`.

### Rank 9 — [P1 SPEC GAP] Check-Digit Default Flip (`crc32_mod26` → `iso7064_mod37_36`) & CI Blind Spot
- **Problem / Evidence:** `airfile/bamid.py:32` still defaults `AIRFILE_CHECK_ALGO` to `crc32_mod26`; `.github/workflows/airfile.yml` did **not** run `media-review/tests` or `AIRFILE_CHECK_ALGO=iso7064_mod37_36` tests.
- **Recommended Solution:** Add `media-review/tests` and `AIRFILE_CHECK_ALGO=iso7064_mod37_36` checks into CI immediately; flip the default in `bamid.py` to `iso7064_mod37_36` **simultaneously** with migrating legacy CRC-32 test fixtures in a single PR (keeping `AIRFILE_CHECK_ALGO=crc32_mod26` only as an explicit legacy-verification flag for historical reads).
- **Alternate Option:** Keep `crc32_mod26` default forever and require setting `AIRFILE_CHECK_ALGO=iso7064_mod37_36` in production env vars.
- **Why Recommended:** Env-var opt-in is a classic "foot-gun" — one missing env var on a rebuilt VM silently mints weak CRC-32 check letters.
- **Overall Impact:** Closes the CI blind spot now and eliminates silent downgrade risk at cutover.
- **Status:** **CI Updated in This PR**; default flip in **Next Code PR**.

### Rank 10 — [P1 COMPLIANCE] Draft Real Retention Register & OPRA Holiday Calendar
- **Problem / Evidence:** Decision 21 confirmed `roK` + 8 approvers, so **zero** archival destruction is permitted until a retention register exists (`07`). `05` specifies 7 business days for OPRA but omits the NJ/federal public-holiday exclusion list.
- **Recommended Solution:** Rose drafts a concise 1-page `Retention-Register-v1.0.md` mapping each domain (BAM client, tax/IRS 7-yr, legal/litigation hold, OPRA, medical/personal, scratch/cache) to exact minimum hold years + approval tier; attach a configurable `nj_holidays.json` calendar to OPRA deadline tracking.
- **Alternate Option:** Default every class to "indefinite hold (no destruction)" until counsel reviews year-by-year schedules.
- **Why Recommended:** Indefinite hold safely prevents illegal deletion today, while explicit tax/scratch/closed-client rules prevent unbounded Backblaze B2 / cold-drive cost growth later.
- **Overall Impact:** Turns the 8-approver gate from a permanent freeze into an executable lifecycle.
- **Status:** **Approval Gate (Rose drafting)**.

### Rank 11 — [P1 SPEC GAP] Add Missing `GRADED` Status to `22.sql` `document_version` Enum
- **Problem / Evidence:** `02 Identifiers.md` §3.7 lists `"graded"` among Kevin's Dec 21 requested statuses, but `22 Identifier Database Design.sql:493-498` defines 18 tokens **without** `GRADED`.
- **Recommended Solution:** Add `'GRADED'` to `ids.document_version.status` `CHECK` (making 19 tokens) and allow `is_final = true` on `GRADED`.
- **Alternate Option:** Drop `"graded"` and reuse `'REVIEW'` / `'DOCUMENTED'`.
- **Why Recommended:** Adding `'GRADED'` is a 1-line non-breaking change honoring Kevin's explicit Dec 21 wording.
- **Overall Impact:** Aligns SQL schema 1:1 with `02 Identifiers.md`.
- **Status:** **Implemented in PR #20 (Decision 3A)** — `'GRADED'` added to `22.sql` `ids.document_version.status` (19 tokens).

### Rank 12 — [P1 SPEC GAP] Confirm `biz.*` Business-Wide Registry ID Format
- **Problem / Evidence:** `20 Protocol and Pipeline Scope.md` separates the NAS/business-wide registry (`biz.item`, `biz.item_link`) from BAM media IDs (`PPID`, `TT-ID`), but no ID format or issuer is chosen yet.
- **Recommended Solution:** Define a compact, non-colliding format: **`BIZ-{CAT3}-{NNNNNNN}-{C}`** (ISO 7064 Mod 37,36, e.g., `BIZ-MED-0000042-K`, `BIZ-AUD-0000105-7`) issued by `id_service` into `biz.item`, linked by SHA-256 crosswalk without merging.
- **Alternate Option:** Use UUIDv7 + SHA-256 only (no human-readable `BIZ-` ID).
- **Why Recommended:** Short typed codes make spreadsheets, `K_Personal` non-document inventories, audio/music libraries, and Obsidian notes readable and typo-checked while staying 100% disjoint from `PP-`, `TT`, `W-`, `DOC-`, `OPR-`, `ORQ-`, `ARC-`, and `CKO-`.
- **Overall Impact:** Completes the "one unified system" promise across *every* file type on `bamnas`.
- **Status:** **Decision 4A — Draft Saved (`NASID-Proposed-Draft-v0.1.md`), NOT implemented in code** pending Kevin's format review.

### Rank 13 — [P2 DATA MODEL] Freeze `shoot_id` Leap-Year & `I`/`O` Readability Rule + `#AA#` Generation
- **Problem / Evidence:** `media-review/RULES.md:18` confirms `DD` is **0-indexed `A–Z` base-26** (`AA`=day 1, `NG`=day 345 Dec 11, `OA`=day 365, `OB`=day 366 leap year!). `media-review/lib/place_ids.py` generates `#AA#` (`202,800` uppercase codes) while `02` §3.18 highlighted alternating `4K2P` (`135,200`).
- **Recommended Solution:** **Lock in** what the live repo already implements (`base-26 A–Z` incl. `I`/`O` + `OB` leap day 366; `#AA#` allowed giving `202,800` uppercase `location_id` codes) so zero existing code/tests need rewriting.
- **Alternate Option:** Switch to Crockford-style `DD` and alternating-only `location_id` (`135,200`).
- **Why Recommended:** Zero-rewrite compatibility with live tested code beats cosmetic tweaks.
- **Overall Impact:** Removes ambiguity in `PPID` generation immediately.
- **Status:** **Needs Kevin Sign-Off** (already verified in `sandbox_alternatives.py`).

### Rank 14 — [P2 DATA MODEL] Confirm `DELIV4` Alphabet, UTC vs. ET Rollover, and `project_code` / `JOB` Lists
- **Problem / Evidence:** `22.sql` enforces Crockford base32 for `client_code` and `deliv_code4` (`1,048,576` per client); `bamid.py` uses UTC year for `ORQ`/`OPR`/`ARC` (New Year's Eve 23:30 EST flips year in UTC!); `ids.project_code` is still a draft list.
- **Recommended Solution:** Use **Crockford base32** for both `CLIENT5` and `DELIV4`, **UTC** for counter years, and freeze a starter `ids.project_code` table (`EOHL`, `KUZU`, `OAK41`, `ORGC`, `MUNN`, `TELE`, `RE01`).
- **Alternate Option:** Use `America/New_York` for `ORQ`/`OPR`/`ARC` year prefixes and `[A-Z0-9]` for `DELIV4` (`1,679,616`).
- **Why Recommended:** Consistent UTC avoids DST ambiguities, and Crockford prevents `0`/`O` and `1`/`I`/`L` confusion when clients read delivery filenames over email/phone.
- **Overall Impact:** Ready to seed `ids.project_code` on day one of Stage 1.
- **Status:** **Needs Kevin Confirmation**.

### Rank 15 — [P2 AUTOMATION] Batch SQLite Commits in AI Pipeline & Add Local Vision Model (Ollama)
- **Problem / Evidence:** `11 Pipeline Processing Status.md` reports `88.82 s` on 240 assets due to per-item SQLite commits, and vision defaults to `skip`.
- **Recommended Solution:** Batch AI stage SQLite commits (`50` items/commit) and connect VM 103 Ollama (`qwen2.5-vl:3b` or GPU-sized model) with air-gapped handling for sensitive/OPRA docs.
- **Alternate Option:** Use Cloudflare AI Gateway / Azure Vision for **public, cleared, non-sensitive** media only, keeping Ollama strictly for sensitive docs.
- **Why Recommended:** Batch commits give an immediate ~10× speedup, and local Ollama eliminates recurring API cost + cloud egress risk.
- **Overall Impact:** Unblocks automated alt-text & public release manifest generation.
- **Status:** **Next Code PR + Proxmox VM 103**.

### Rank 16 — [P2 UX / REVIEW] Authenticate & Wire Bun Review Console (`server.ts`) to Real DB
- **Problem / Evidence:** `server.ts` has panels still reading an in-memory demo store and lacks user authentication middleware.
- **Recommended Solution:** Keep `server.ts` bound to `127.0.0.1` / Tailscale only, add session/bearer auth matching operator role, replace demo panels with real `tempID.db` / `id_service` queries, and expose Myra's `review_queue` (`approved`/`corrected`/`rejected`/`held`).
- **Alternate Option:** Retire `server.ts` UI and standardize operator review strictly on **Lightroom Classic + Obsidian `media-review/vault/` + Paperless UI**.
- **Why Recommended:** Retiring redundant UI reduces maintenance if Lightroom + Paperless cover your daily workflow.
- **Overall Impact:** Eliminates unauthenticated surface and fake demo data confusion.
- **Status:** **Clarification Needed**.

### Rank 17 — [P3 HYGIENE] Reconcile Dirty `/home/admin/development/github/air` Dec 8–9 Patchset
- **Problem / Evidence:** Older WSL2 checkout `/home/admin/development/github/air` carries uncommitted Dec 8–9 edits.
- **Recommended Solution:** Export `git diff > dec8-9-patchset.patch`, confirm nothing unique is still missing from `main`, keep the folder intact until sign-off, then archive cleanly.
- **Alternate Option:** Cherry-pick individual files onto a review branch.
- **Why Recommended:** Eliminates dual-checkout mistakes while preserving every line of historical work.
- **Overall Impact:** Clean developer hygiene.
- **Status:** **Needs Kevin Sign-Off** (preserved untouched in this PR).

### Rank 18 — [P3 AUTOMATION] Encrypted Container Magic-Byte Sniffer & Non-Unified `PPID` Suffixes
- **Problem / Evidence:** `06` flags encrypted containers without cracking; `02` §3.5 mentions `_crop-<W>x<H>` alongside the 4 unified `PPID` suffixes (`_1920w`, `_1080p`, `_thumb`, `_proof`).
- **Recommended Solution:** Add pure-stdlib header checks for encrypted ZIP (bit 0), 7z, and PDF (`/Encrypt`) in `svc-archive`; keep `_1920w`/`_1080p`/`_thumb`/`_proof` strict on public website exports, allowing `_crop-<W>x<H>` only on internal `WEBID` derivatives.
- **Alternate Option:** Rely on operator flags when dropping containers into `A_Archives/_review/`.
- **Why Recommended:** Cheap automated safety prevents silent failed expansions and keeps public CDN URLs predictable.
- **Overall Impact:** Cleaner archive triage and tighter CDN cache hit rates.
- **Status:** **Next Sandbox / Code PR**.

---

## 2. Testing & Automation Development Roadmap

| Phase | Target | Automated Checks / Gates | Exit Criterion |
| :--- | :--- | :--- | :--- |
| **T0 (Done)** | Pure-stdlib synthetic sandboxes | `35` tests (`air-id-issuer-sandbox`) + `14` tests (`air-intake-preservation-sandbox`) = **`49/49 OK`** | All invariants, faults, concurrency & backup/restore verified offline. |
| **T1 (This PR)** | CI hardening (`airfile.yml`) | Add `media-review/tests` + `AIRFILE_CHECK_ALGO=iso7064_mod37_36 python -m unittest airfile.test_v1_ids -v` + N15 export regression test | Green GitHub Actions run on PR. |
| **T2 (Next PR)** | Postgres 16 CI + `id_service` | Add `postgres:16` service container in CI; load `22.sql` (48 tables); verify RBAC (`id_reader` denied `priv.place_geo` & `opra.*`), GiST overlap, triggers, `fencing_epoch` split-brain | 100% SQL + HTTP API integration suite green. |
| **T3 (Staging)** | Live Paperless + Hardware Bench | Canon DR-C225 Code-39 `ASN` V01/V02 scan; `.docx`/`.xlsx`/`.eml`/`.msg` + `.csv` via Tika/Gotenberg; `document_exporter`→`importer`; real DJI SD card speed benchmark | Signed Gate 1 site-evidence report. |
| **T4 (HA & DR)** | Failover & Backup Restore | Kill `id_service` primary → standby promotes cleanly; offline SQLite block mint → idempotent replay; B2 ≥60–90d object lock + V3 `restic check --read-data-subset=5%` + V4 off-box drill | Pass logged to `ids.restore_verification` (≤35-day timer active). |
| **T5 (Cutover)** | Production Readiness | `cutover_inventory`, pinned UUID, separate operator/restore secrets, P0 security checklist (`17`) 8/8 passed | Explicit Kevin sign-off → `AIRFILE_MODE=production`. |
