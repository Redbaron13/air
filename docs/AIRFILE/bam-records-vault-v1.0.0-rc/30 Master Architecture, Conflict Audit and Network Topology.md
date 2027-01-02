---
title: "Master Architecture, Conflict Audit and Network Topology"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — live place_ids.py verified; synced to Redbaron13/air"
owner: roK
---

# AIRFILE Master Architecture, Conflict Audit & Network Topology

**Labels used honestly throughout:**
- **`[V]` Verified in vault** — Directly confirmed inside `AIRFILE-Obsidian-Project` (`bam-records-vault-v1.0.0-rc/` or `Historical/`).
- **`[R]` Recommended target architecture** — Engineering design proposed for systems newly named by Kevin.
- **`[U]` Unverified / verify on live host** — Hardware specs, LAN/Tailscale IPs, OS versions, or VM/CT IDs **not documented in the vault** (must be read from live hosts; never fabricated).

---

## 1. Full Conflict Audit: Remaining vs. Resolved Conflicts

### 1.1 Remaining Conflicts **Still Inside** `bam-records-vault-v1.0.0-rc/`

Only the banners/headers and core sections of `00`, `02`, `03`, `04`, `10`, `17`, `22`, `24`, `26`, `27`, `28`, `29`, and `Changelog` were updated in v0.9.1/v0.9.2. **The body text of `26` (§2–§15), `02`, and 16 sibling notes still contains stale v0.8/v0.9 text that contradicts the v0.9.1/v0.9.2 rules:**

| Area | Exact Stale Location(s) | Conflicting Stale Text | Authoritative v0.9.2 / v0.9.3 Rule |
| :--- | :--- | :--- | :--- |
| **Raw `consume/` typo in banner!** | `26`:25, `15`:39, `15`:81 | `paperless/consume/kevin-drop/` & `paperless/consume/` | **`paperless/staging/kevin-drop/`** → `svc-records` → Paperless REST API (`29`, `03`, `17`:19) |
| **Version headers & "unanswered 21"** | `00`:12/30/59, `01`:3/59, `13`:11/15/76, `14`:40, `18`:49, plus frontmatter on `05`–`09`, `11`–`16`, `18`–`20`, `23`, `25` | `version: 0.8`; *"No recorded answer to the 21 decisions"*; *"34 open decisions"* | All 21 decisions answered Dec 21 (`14`:41–97); active spec is **v0.9.2/v0.9.3** |
| **`TMP` active vs deprecated** | `01`:34, `02`:31/104–126, `09`:13/47–55, `26`:58/72/90/107/112/131/215–231/449/467 | Lists `TMP` as active S3 stage (`5–600` batch, `a0001`, check after 1st digit) | **`TMP` deprecated for new runs**; `TT-ID` is sole pre-master tracking ID (`28`:51–57) |
| **`TT-ID` format & check algo** | `02`:50/277/313–320/334, `09`:81, `19`:123, `20`:49, `21`:184, `26`:129/149–214/453–463 | Calls `TT-ID` *"open (N13)"*, 18-char `TT{NNNN}{L}`, CRC-32 mod 36 + neighbor rule, SemVer-coupled `VVV`, wrong `259,974` cap (`21`:184), bad `A|F|Z` shape example (`26`:164) | **`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`** (20 chars, natural sort, **ISO 7064 Mod 37,36**, neighbor rule dropped, opaque 3-char Crockford `VVV`, `2,599,999` cap) |
| **CRC-32 mod 26 examples** | `02`:32–43/65–88/130/141/156/189, `26`:132/140/235/242/455 | `W-7KQ2M9XD-I`, `DOC-0000001-H`, `ARC-2026-00001-K`, `CKO-3VJ8T4RP-W` | **ISO 7064 Mod 37,36**: `W-7KQ2M9XD-T`, `DOC-0000001-A`, `ARC-2026-00001-Z`, `CKO-3VJ8T4RP-M` |
| **`PPID` capacity, `B/A`, `4-hour block`, `_w1440`** | `02`:46/234/256–266, `19`:39/43/80, `26`:250–261 | 4-digit `SEQ` (`9,999`), `B/A` slash, `"4-hour blocks"`, `mtime` fallback, `_w1440`, `"Myra only"` minter | **6-digit `SEQ` (`999,999`)**, `B` Before / `A` After, **`1-hour slot × 4`**, **no `mtime` fallback**, unified **`_1920w`**, `id_service` delegated minting |
| **`WEBID` public exposure** | `02`:134 | *"Allowed in published filenames"* | **Internal-only** (`02`:353, `28`:73); site uses `PPID`, clients use `CLIENT5-...` |
| **`4Kp2` / `#Aa#` factual note** | `02`:227 vs `230`, `25`:243, `26`:540 | Claims `4Kp2` violated Dec 11 pattern | `#Aa#` **was** in Dec 11 (`02`:227); uppercase cap is **202,800** w/ `#AA#` vs **135,200** w/o |
| **Authority & OPRA DB split** | `01`:21, `05`:36/40/44/52, `09`:65, `15`:55/121/131 | `bamid` NAS-local SQLite only; `svc-ingest` sole writer; `R_OPRA/_admin/opra.sqlite`; `svc-rose` removal proposed; OPRA Paperless copies off | **Self-hosted PG17 (`air-db`) on `bam-core-02` master (replaces Neon per PR #28) + `id_service` primary / `bamnas` standby** (`sync.writer_lease` fencing); `opra.*` in Postgres; `svc-rose` kept w/ audit |
| **`G_OriginalMedia` layout** | `01`:24, `06`:38, `07`:22, `08`:23–24, `10`:24, `15`:27–29, `26`:348–350 | `{BAM|PER}/YYYY/YYYY-MM-DD_{job}/` | **Preserve real Lightroom layout** (`YYYY/YY-MM/YY-MM-DD/`), read-only SMB (`27`:23) |
| **Security & B2 Cloud default** | `23` (entire file!), `26`:468, `15`:108 | 2FA/vaulting/UGREENlink **deferred**; privileged/medical/benefits **default ON** in B2; `30-day` snapshots | **bamnas hardening deferred until project completion** (`17`, `23`); **`cloud_b_allowed = false`** default for sensitive classes; **≥60–90 day B2 object lock** (`10`:29) |
| **Cold Tier & Deletion Gate** | `08`:45–48, `16`:16/20/26, `07`:34/41–45, `26`:474–477 | 5 TB Cold drive; literal every-member offsite readback; `OPRA: Kevin only` vs 8 approvers; `bamadmin` vs `KevinBaron` | Cold needs **≥16 TB** (or scoped tiers); pack-level `restic check --read-data-subset`; 8 approvers = permanent archival only; `bamadmin` break-glass |
| **NLE `projects/` path** | `27`:115 vs `15`:29 | `M_Medialibrary/<job_id>/projects/` vs `current/<job_id>/` | Standardize on **`M_Medialibrary/current/<job_id>/projects/`** |
| **Stale `22.md` §11 & `26` §9.2–9.3** | `22.md`:165/226–233, `26`:385–405 | Lists decided Neon/HA/tables as *"open / not yet in v0.8 SQL"* | All implemented in `22.sql` v0.9.1/v0.9.2 (53 tables) |
| **PR #17 `PP-DOC-...` & `3UO5`** | `02`:214/220–221/335, `19`:118, `20`:39 | `"not stated"`; 4-char tail `3UO5` vs `<TAIL6>` | `PP-DOC-...` **retired** into `expired` schema (`14`:50) |
| **Paperless staging version** | `29` §6 vs `Historical/results/live-services.json` | `bamnas` Paperless is `[U]`; note doesn't cite local test version | Local staging tested at **Paperless-ngx `3.5.1` (API 9)**, SQLite/Redis/Celery/Tesseract (`unpaper` missing) |

### 1.2 Prior Conflicts (Dec 2 → Dec 22) Already Resolved by Later Revisions

- `REC-NNNNNNN-C` → **`DOC-NNNNNNN-C`** (= Paperless ASN) *(Dec 2)*
- `PermID` / `WEB-...` → **`W-XXXXXXXX-C`** *(Dec 2 / Dec 21 N6)*
- OPRA unit: 1/file vs 1/identical-bytes → **Option B: 1 OPR per received production** *(Dec 11 / Dec 21 N2)*
- Physical records binding → **Option A: `cutover_inventory` first; reserve at print, bind on scan** *(Dec 11)*
- `svc-rose` removed from `R_OPRA` → **kept on `R_OPRA`** w/ audit; OPRA Paperless copies permitted if redacted/approved *(Dec 21 9:06 AM)*
- PPI v1.3 (`L001`/`YYMMDD`) vs PR #17 `PP-` → **Merged website PPID** (v1.3 + Dec 11 `LOC`/`SHOOT`); PR #17 `PP-` & `PP-DOC-...` retired to `expired` *(Dec 21)*
- Dual `PP-` meanings → **`PP-`** website only, **`TT`** pipeline tracking, protocol vs media split *(Dec 21)*
- `D001`/`V001` suffix vs column → **Registry column (`ids.tt_item.relation_label`)** *(Dec 21)*
- Unreviewed `assign_ids()` (≥0.7) → **Human review required** (`24` SOP) *(Dec 21)*
- `T_Transfer` "emptied after routing" → **Deletion gate required** *(Dec 21)*
- IVID worker list vs spec list → **Spec default set `00,03,04,07,09,20,25,29`** *(Dec 21)*
- Client 14d link + `WEBID` → **30d link + `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`** *(Dec 21 / v0.9.1)*
- Weak `CRC-32 mod 26/36` + neighbor rule + SemVer-coupled `VVV` + 4-digit `PPID` → **ISO 7064 Mod 37,36 + `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` + opaque `VVV` + 6-digit `PPID`** *(v0.9.1)*
- 8 v0.8 SQL bugs + precursor-PPID FK / S2 false-dup bug + 0-byte poisoning → **Fixed in `22.sql` v0.9.1** *(verified 11/11 tests)*
- 30d B2 lock → **≥60–90d object lock** *(v0.9.1)*. bamnas hardening stays **deferred until project completion** (Kevin, Dec 29, 2026).
- Direct `paperless/consume/` + V02 ASN crash + MD5/PDF/A + missing Tika/Gotenberg + `K_Personal` double-copy → **API-first Paperless (`29`) + `pdfa_sha256`** *(v0.9.2)*

---

## 2. Recommended Change Set + Alternatives (For Remaining Undecided Items)

| # | Decision Area | **Recommended Option (Option A)** | **Alternative Option (Option B)** | Why Option A Wins |
| :-: | :--- | :--- | :--- | :--- |
| **1** | **Vault Sync & Single Source of Truth** | **One-pass vault scrub to v1.0.0-rc:** rewrite stale body text in `01`, `02`, `05`–`09`, `13`–`16`, `19`–`21`, `23`, `25`, `26` §2–§15 (fix `26`:25 typo, remove `TMP`/`CRC-32`/`mtime`/`consume/`), archive `23` to `Historical/`. | Leave older body sections as-is and keep relying on top v0.9.1 banners. | Banners that contradict body text *20 lines below* guarantee AI bots and engineers implement the wrong spec! |
| **2** | **Compute / Service Host Role (`HP Proxmox` vs `Hetzner` vs `bamnas`)** | **CONFIRMED [K, Dec 24]:** **HP Proxmox server** (see [[31 HP Server Diagnostics and Proxmox Cutover Plan]]) runs heavy LAN workers (Paperless-ngx stack, Tika/Gotenberg, **Ollama local AI**, **WebODM**, `svc-records`, `svc-ingest`, **`id_service` standby #1**); **`bamnas`** stays pure storage + snapshots + `id_service` standby #2; **Hetzner** runs **public website + `id_service` primary**. | Run Paperless, Ollama, WebODM, and `id_service` all on `bamnas` Docker. | `bamnas` (2×16 TB RAID 1 NAS) lacks GPU/CPU headroom and risks reboot lockups on encrypted mounts. HP Proxmox handles heavy OCR/AI/3D compute cleanly without stalling NAS SMB I/O! |
| **3** | **AI Orchestration & Privacy Proxy** | **Route ALL external cloud LLM calls through Cloudflare AI Gateway** (with unified logging, caching, rate limits, fallback OpenRouter → Claude/ChatGPT/Grok/Perplexity). **Enforce strict local-only routing to Ollama on HP Proxmox** for `OPRA`, `privileged`, `medical`, `benefits`, and unredacted personal documents! | Call each AI provider API directly from scripts/bots with separate API keys. | AI Gateway centralizes keys, billing caps, retries, caching, and audit logs — while guaranteeing zero accidental leakage of sensitive/OPRA docs to external AI vendors. |
| **4** | **`MyCloud Home` Migration** | **Single-pass forensic copy-only intake:** enable Local Network Access (or mount read-only) → copy into `T_Transfer/full-drives/mycloud-home-<YYYYMMDD>/` → Gate 1 read-only hash inventory → dedup against `bamnas` → route docs/media/personal/archives → verify Disaster B backup → **only then** retire hardware via deletion gate. | Plug MyCloud Home in as an ongoing secondary NAS / backup target. | WD MyCloud Home devices are aging, non-RAID consumer hardware with proprietary cloud dependencies. Keeping it live invites silent bit-rot and dual-source sprawl. |
| **5** | **Cold Backup Sizing** | **CONFIRMED INTERIM [K, Dec 24]:** Keep existing **5 TB drive scoped strictly to Priority Tiers 1–4** (`registries`, `Paperless exports`, `R_OPRA`, `A_Archives`); tiers 5–8 rely on RAID 1 + Disaster B (B2 ≥60–90d lock) + Offsite Drive A until a ≥16–20 TB drive is bought. | Buy ≥16–20 TB drive immediately. | Zero-cost safe interim coverage for critical records/registries while keeping full media protected off-site in B2. |
| **6** | **R2 Bucket & PR #23 Site Resolver** | Standardize on **one bucket (`bam-website-media`)** keyed by **`PPID`** (`pp/{PROJECT}/{PPID}_1920w.webp`), patch PR #23 to check `qc_status='pass' AND kevin_approved=true AND privacy_flags IS NULL`, cache immutable behind **Cloudflare CDN**. | Keep two buckets (`bam-display` public + `bam-website-media` staging) and slot-named keys. | PPID-keyed objects mean swapping a photo in a website slot is a **data change (0 file renames, 0 cache purges)**! |
| **7** | **Legacy Code Reconciliation (`Redbaron13/air`)** | Freeze `main` @ `b69c88f`, salvage Dec 8–9 patchset review-gate logic onto a clean branch, retire `pp_ids.py` / `opra.sqlite`, implement thin `bamid` client talking to `id_service`. | Merge PRs piecemeal while keeping dual SQLite + Postgres writers active. | Dual writers create immediate split-brain IDs. Clean branch cutover eliminates drift. |

---

## 3. End-to-End Multi-Record Workflow Chart

```mermaid
flowchart TD
    subgraph SOURCES["1. INTAKE SOURCES (Read-Only / Never Mutated)"]
        EXT["External Drives & MyCloud Home<br/>(T_Transfer/full-drives/&lt;label&gt;-&lt;date&gt;/)"]
        SCAN["Canon DR-C225 Scanner<br/>(paperless/staging/scanner-0x/)"]
        LOC["Local Drives: BAM10LPC / Mac / SD Cards<br/>(01-inbox/current/ or staging/kevin-drop/)"]
        CLD["Cloud Inboxes (One-Way Only)<br/>Dropbox / 3-5 GDrive / OneDrive / SHU / iCloud*"]
    end

    subgraph GATE["2. HASH, QUARANTINE & CLASSIFICATION (D0-D2 / S0-S2)"]
        TAG["Generate IntakeTag (UUIDv7) + SHA-256 (content_id)<br/>0-byte -> Quarantined! | Check precursor_stub"]
        DUP{"Exact SHA-256<br/>already ingested?"}
        LOCROW["Add ids.file_location row ONLY<br/>(NO new sequence number!)"]
        ROUTE{"Record Type<br/>Router"}
    end

    subgraph MEDIA["3A. BAM MEDIA PIPELINE (S3-S10)"]
        TT["Mint TT-ID (ISO 7064 Mod 37,36)<br/>TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}"]
        SC["Link sidecars in ids.sidecar<br/>.xmp / .srt / .lrf / .thm / .aae / .cube"]
        GRP["Group Mission Sets (AEB / Pano / WebODM)<br/>Route .drp/.prproj/.psd -> projects/"]
        AI_M["Local Ollama Vision (HP Proxmox)<br/>alt_text + tags + near-dup flag"]
        REV["S5 Review (Myra / LR Pick & Labels)<br/>approved / corrected / rejected / held"]
        G_ORIG["S6 Promote to G_OriginalMedia/<br/>(Preserve LR YYYY/YY-MM/YY-MM-DD, Read-Only SMB)"]
        LR["Lightroom Classic / Premiere / Resolve / WebODM<br/>Export JSON manifest -> Auto V001/V002 DAG"]
        WEBID["S8 Internal WEBID (W-XXXXXXXX-C)<br/>+ Stripped Derivatives (_1920w) + IVIDs"]
        PUB["S9 Website: PPID (6-digit seq)<br/>-> Cloudflare R2 + CDN -> Hetzner Site"]
        DEL["S9 Client Delivery: CLIENT5-... (30d link)<br/>Crosswalk -> WEBID (no WEBID shown!)"]
    end

    subgraph RECORDS["3B. BARON RECORDS SYSTEM (D3-D7 & OPRA)"]
        BC{"ASN Barcode<br/>on scan?"}
        DOC["Mint DOC-NNNNNNN-C (V01 binds ASN)<br/>V02+ uploads WITHOUT ASN -> parent_asn field"]
        PL["Paperless-ngx API (HP Proxmox VM)<br/>+ Tika/Gotenberg + OCR PDF/A (pdfa_sha256)"]
        OPRA["OPRA Track: ORQ-YY-NNNN-C -> OPR-YY-NNNNNN-C<br/>(isolated opra.* schema + R_OPRA/)"]
        BIZ["Business-Wide / K_Personal / Music / Misc<br/>biz.item + biz.item_link (NO Paperless double-copy!)"]
    end

    subgraph ARCH["4. ARCHIVE, BACKUPS & DELETION GATE"]
        ARC["Sealed ARC-YYYY-NNNNN-C Package<br/>(A_Archives/, manifest.sha256, package.json)"]
        BK["B1 C_CopyBackups | B2 Nightly B2 (>=60-90d Lock)<br/>B3 >=16 TB Cold | B4 Offsite Drive A"]
        DG["Deletion Gate: 8 Approvers (Permanent) /<br/>bamadmin Break-Glass -> ids.deletion_audit"]
    end

    EXT & LOC & CLD --> TAG
    SCAN --> BC
    TAG --> DUP
    DUP -- "Yes" --> LOCROW
    DUP -- "No" --> ROUTE
    ROUTE -- "Photos/Video/Drone" --> TT
    TT --> SC --> GRP --> AI_M --> REV --> G_ORIG --> LR --> WEBID
    WEBID --> PUB
    WEBID --> DEL
    ROUTE -- "PDF/Office/Email" --> DOC --> PL
    BC -- "Yes (V01 reserved)" --> DOC
    BC -- "Yes (V02 bound)" --> DOC
    ROUTE -- "OPRA" --> OPRA
    ROUTE -- "Personal/Music/Other" --> BIZ
    G_ORIG & PL & OPRA & BIZ --> ARC --> BK --> DG
```

### How Each Source Type Is Handled
- **External Hard Drives & `MyCloud Home`:** Mounted **read-only** → copied into `T_Transfer/full-drives/<label>-<YYYYMMDD>/` → Gate 1 read-only SHA-256 inventory (no IDs minted) → split into Media (`S2`→`S6` default stop), Records (`I4`→`D0`→Paperless API), Archives (`I6`→`A_Archives/containers/` unopened), and Personal (`K_Personal`/`biz.item`). Source drive stays untouched until verified backup + deletion gate!
- **Canon DR-C225 Hardware Scanners:** Print Code 39 `ASN0000001` labels from `ids.counter('record_asn')` (`reserved` state). Scan to PDF/A 300 dpi → lands in `paperless/staging/scanner-0x/` → `svc-records` decodes barcode (`zxing-cpp`): **first scan (`reserved`)** mints `DOCID`, binds `first_sha256`, calls Paperless API *with* `archive_serial_number`; **rescan (`bound`)** mints `.V02-<STATUS>`, calls Paperless API *without* `archive_serial_number` (sets `parent_asn` & `doc_id` custom fields — zero DB crash!).
- **Local Drives (`BAM10LPC`, Mac, DJI SD Cards):**
  - *Media cards:* copy-only to `N_MediaPipeliNe/01-inbox/current/<source>/<run_id>.partial/` → atomic `.ready` rename → S2–S10. Camera card retained until backup-verified.
  - *Kevin's documents:* drag-and-drop into **`paperless/staging/kevin-drop/`** (scoped write-only SMB drop) → `svc-records` runs `D0–D2` → Paperless REST API.
  - *Lightroom edits:* `.lrcat` lives local on Mac SSD (never SMB); nightly zip backup to `C_CopyBackups` + B2; Publish Service drops exports + `manifest.json` back into `01-inbox/current/lightroom-export/`.
- **Cloud Drives (One-Way Only — Never Two-Way Mirror):**
  - Dropbox (`F_FileShare/_cloud/dropbox/`), 3–5 Google Drives (`_cloud/google/<slug>/`), OneDrive Personal (`K_Personal/_cloud/onedrive-personal/`), OneDrive Business (`B_BAM/_cloud/onedrive-business/`), Seton Hall OneDrive (`E_Education/_cloud/onedrive-shu/`).
  - Pull every 15 min (7 AM–10 PM) via UGOS Cloud Drives or `rclone copy` (`never sync`). Router `I5` copies `inbox/` → media inbox or `paperless/staging/digital/`. **`outbox/` gets derivatives/selects only.**
  - **iCloud caveat:** Unsupported by UGOS Cloud Drives and ~99% cloud-only (`12`); requires manual Mac/PC download hydration before Gate 1 hashing.

---

## 4. Pipeline Stage Evolution: Filenames, Algorithms, Identifiers, Data Collection & Searchability

| Stage | Filename On Disk / Export | Identifier & Algorithm Generated | Repository Data Collected | How You Look It Up / Search It |
| :--- | :--- | :--- | :--- | :--- |
| **Arrival (S1 / D0)** | Original untouched (`DJI_0001.DNG`, `Scan_001.pdf`) | `IntakeTag` = **UUIDv7** (RFC 9562 time-ordered); `run_id` = UUIDv7 | `ids.intake`: source path (UTF-8 NFC), source system, device, category hint, timestamp | By `intake_tag`, `run_id`, `source_path`, date |
| **Hash (S2 / D1)** | Original untouched | `content_id` = **SHA-256** (64 lowercase hex); 0-byte rejected to `quarantined` | `ids.content` (`bytes`, `mime_type`, `content_state`); `ids.file_location` | Exact byte lookup across ALL drives/clouds by `sha256` |
| **Tracking (S3)** | Original keeps camera name (sidecars keep stem) | **`TT-ID`**: `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars; `L`=`A–Z`, `NNNNN`=`00000–99999`, `VVV`=opaque Crockford32, `R`=6 Crockford32, `C`=**ISO 7064 Mod 37,36**) | `ids.tt_item` (seq, version, `mission_set_id`, classification, `parent_tt_uid`); `ids.sidecar` (`.xmp`/`.srt`/`.lrf`/`.thm`) | `ids.lookup` by `TT-ID`, **natural A→Z sort**, sidecar parent hash, mission set |
| **Grouping / Geo** | Original untouched | **`location_id`**: 4 uppercase chars (`K4P2` / `4K2P` / `4KP2` — verify Dec 11 gen); **`shoot_id`**: `DDY##` even / `YDD##` odd (`hour*4 + visit 0..3`, UTC in DB) | `ids.place` (public town), **`priv.place_geo`** (restricted lat/lon/address), `ids.shoot` (`capture_utc`, `tz_offset_min`) | By town, `loc_code`, `shoot_code`, UTC date range (GPS hidden from `id_reader`!) |
| **Originals (S6)** | `G_OriginalMedia/YYYY/YY-MM/YY-MM-DD/DJI_0001.DNG` | No new ID (verified SHA-256 match) | `ids.file_location` (`storage='g_originalmedia'`, `verified_at`) | Lightroom Smart Collections + `ids.file_location` |
| **Edits (LR/NLE)** | `REHP_DJI_0001-Hero16x9.tif` + `manifest.json` | New `TT-ID` + **`relation_label`** (`V001`, `V002` / `D001`) + `parent_tt_uid` DAG | `ids.tt_item` confirmed lineage + versioned `ids.sidecar` XMP snapshot | Family root / DAG tree query ("show every crop/edit derived from `TTA00001`") |
| **Master (S8)** | `M_Medialibrary/current/<job_id>/<WEBID>.tif` | **`WEBID`**: `W-XXXXXXXX-C` (8 Crockford32 + **ISO 7064 Mod 37,36**); **internal-only** | `ids.webid`, `ids.job` (`BAM-<CLIENT>-<JOB>`) | Internal lookup via `ids.lookup` (never exposed publicly!) |
| **Derivatives / IVIDs** | `<WEBID>_1920w.webp`, `<WEBID>_IV00.jpg` | `Derivative` (parent + unified `_<N>w`/`_<N>p`/`_thumb`/`_proof`); `IVID` (`00,03,04,07,09,20,25,29`) | `ids.derivative` (`gps_stripped=true`), `ids.ivid` (`timestamp_ms`, `frame_number`) | By parent `WEBID`, rendition, frame code |
| **Website (R2/CDN)** | `pp/{PROJ}/PP-{PROJ}-{LOC}-{SHOOT}-{ROLE}{SEQ6}_1920w.webp` | **`PPID`** (6-digit global `SEQ`, `B` Before / `A` After, no check char); linked via `ids.alias` | `ids.website_ppid` (`qc_status`, `kevin_approved`, `privacy_flags`, `alt_text`, `r2_key`, `live_on_site`), `ids.site_slot_assignment` | Slot resolver (`slot_id` → `PPID` → R2 URL); `ids.lookup` finds both `PPID` & linked `WEBID` |
| **Client Delivery** | `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ5}.{ext}` | `CLIENT5` (5 Crockford32) + `DELIV4` (4 Crockford32, unique/client) + 5-digit `SEQ` | `ids.client`, `ids.delivery_set` (`<job>_D<NN>`, 30d expiry, manifest SHA-256), `ids.client_delivery` | By client code, delivery set, or client filename → crosswalks back to `WEBID` & `TT-ID` |
| **Records (Paperless)** | `{domain}/{year}/{DOCID}_V{NN}_{title}.pdf` | **`DOCID`**: `DOC-NNNNNNN-C` (= Paperless **ASN** `1..9,999,999`, **ISO 7064 Mod 37,36**) + `.V<NN>-<STATUS>` | `ids.document`, `ids.asn_reservation`, `ids.document_version` (`sha256`, **`pdfa_sha256`**, `paperless_id`, 18 statuses) | Full-text OCR search in Paperless UI + Custom Fields + `ids.lookup` by `DOCID`/ASN |
| **OPRA** | `R_OPRA/records/{ORQ}/..._{OPR}.pdf` | **`ORQ-YY-NNNN-C`**, **`OPR-YY-NNNNNN-C`** (1/production, **ISO 7064**) | Isolated **`opra.request`** & **`opra.production`** (hidden from `id_reader`!) | Kevin/Rose/OPRA job only; statutory 7-business-day alert |
| **Check-out / Archive** | `W_WorkDir/Active/{CKO}_{job}/`; `A_Archives/packages/<class>/YYYY/{ARC}_<scope>/` | **`CKO-XXXXXXXX-C`** (stale 30d); **`ARC-YYYY-NNNNN-C`** | `ids.checkout`, `ids.archive`, `ids.archive_member`, `manifest.sha256`, `package.json` | By `CKO`, `ARC`, job, year, scope |
| **Broader System** | Free or class-managed (`K_Personal`, music, misc) | **`biz_id`** (format TBD `[P]`) | **`biz.item`** + **`biz.item_link`** (M:N crosswalk to `ids.identifier`, no merging!) | Cross-system search by `biz_id`, `sha256`, category, path |

---

## 5. External Systems, Creative Software & Multi-AI Integration Map

### 5.1 Hardware & Compute Infrastructure
- **Canon DR-C225 Scanner `[V]`:** Feeds `paperless/staging/scanner-0x/` with 300 dpi PDF/A + Code 39 `ASN` labels. Barcode contrast trial (`ZXING`) remains an active pre-flight gate.
- **HP Server Running Proxmox `[R — New, specs U]`:** Recommended **primary LAN compute host** (separating CPU/GPU/RAM workloads from `bamnas` storage!). Ideal VM/LXC layout:
  - `VM/CT 101 — Paperless-ngx Stack`: Paperless-ngx + dedicated `paperless_app` Postgres DB + Redis + Celery + **Apache Tika** + **Gotenberg** (mounts `bamnas` NFS/SMB media & `staging/` with `POLLING_INTERVAL=30`).
  - `VM/CT 102 — Pipeline & ID Worker`: `svc-records`, `svc-ingest`, `id_service` (**hot standby #1** behind Hetzner primary, or primary if Kevin prefers LAN-first), sync agent, cron/systemd timers.
  - `VM/CT 103 — Local AI (Ollama)`: Runs **`qwen2.5-vl:3b`** (or larger model matching actual GPU VRAM `[U]`) for vision alt-text/tagging, local embeddings, and **privacy-sensitive/OPRA document summarization** (zero cloud egress!).
  - `VM/CT 104 — WebODM / Photogrammetry`: Processes 300–1,500-frame drone mapping missions into GeoTIFF orthomosaics & 3D meshes (`M` role), linked via `mission_set_id`.
- **`bamnas` (UGREEN UGOS, 2×16 TB RAID 1) `[V]`:** Focused on **durable primary storage**, btrfs snapshots (Vol 2, 10 TiB), `G_OriginalMedia` (read-only SMB for Lightroom), `M_Medialibrary`, `A_Archives`, `R_OPRA`, `K_Personal`, `TimeMachine` (2 TB), `C_CopyBackups` (same-box Vol 1→Vol 2 only), UGOS Cloud Drives / `rclone copy`, and **`id_service` standby #2** (only after encrypted-mount reboot persistence is verified!).
- **`MyCloud Home` Migration `[R — New, specs U]`:** Treat strictly as a **retiring source drive** (`T_Transfer/full-drives/mycloud-home-<YYYYMMDD>/`), NOT a permanent share. Verify Local Access / SMB mode, run copy-only Gate 1 hash inventory, deduplicate, promote, verify backup, then decommission through deletion gate.

### 5.2 Creative, Mapping & Media Software Integration
- **Adobe Lightroom Classic `[V/R]`:** Full spec in [[27 Lightroom Classic and Creative Software Integration]]. Read-only `G_OriginalMedia`, auto-XMP OFF, local `.lrcat` nightly zip backup, Pick/Label triage → pipeline fields, Publish Service JSON manifest → automatic `V001`/`V002` DAG confirmation.
- **WebODM `[R]`:** Reads mission frames via `mission_set_id` (read-only copy/mount on Proxmox worker), outputs orthomosaic GeoTIFF / DSM / OBJ/GLB mesh into `M_Medialibrary/current/<job_id>/maps/`, registered as PPID role `M` linked to the same client delivery `set_id` as its source photos.
- **Adobe Premiere Pro, After Effects, Photoshop, Bridge & DaVinci Resolve `[R]`:** Project files (`.prproj`, `.aep`, `.psd`, `.psb`, `.drp`) and LUTs (`.cube`, `.3dl`) route cleanly into **`M_Medialibrary/current/<job_id>/projects/`** (or `W_WorkDir/Active/<CKO>_<job>/` during active editing!). Heavy proxies (`.LRF`, ProRes Proxy) stay tagged rebuildable (`ids.sidecar`), while final exported masters re-enter `01-inbox/current/nle-export/` with a sidecar manifest linking parent `TT-ID`s.
- **Antigravity Media Software & Files `[R — New]`:** Treat Antigravity-generated reports, diagrams, scratch renders, sandboxes, and automation scripts as **repo/project artifacts** (committed in Git or stored in `D_Development/` / `M_Medialibrary/current/<job_id>/projects/`), **never** dumped raw into `G_OriginalMedia/` unless an original captured asset. Any AI-generated visual assets must be tagged `classification='generated'` / `source_system='antigravity'` so they are never confused with real camera captures!

### 5.3 Multi-AI Tools, Cloudflare AI Gateway & GitHub Orchestration

```mermaid
flowchart LR
    subgraph SENSITIVE["Sensitive / OPRA / Medical / Benefits / Unredacted"]
        S_IN["Private Docs & Drafts"] --> OLL["Local Ollama<br/>(HP Proxmox VM — ZERO Cloud Egress!)"]
    end
    subgraph SAFE["Non-Sensitive / Redacted / Code / Media Alt-Text"]
        AGENTS["AI Clients & Agents:<br/>Antigravity · Claude / OpenClaude · Codex / ChatGPT<br/>Grok / Grok Build / Grok Bot · Perplexity · Pipeline"]
        AGENTS --> CFGW["Cloudflare AI Gateway<br/>(Unified Proxy, Caching, Rate Limits,<br/>Cost Logs, DLP Policy, Key Isolation)"]
        CFGW --> OR["OpenRouter (Multi-Model Fallback)"]
        CFGW --> DIRECT["Direct Provider APIs<br/>(Anthropic / OpenAI / xAI / Perplexity)"]
    end
    GH["GitHub (Redbaron13/*)<br/>air · baron-aerial-web · bam-site-media-map<br/>PR Review + CI Tests + Versioned Specs"]
    AGENTS <--> GH
```

- **Cloudflare AI Gateway `[R]`:** Sits in front of *every* external AI API call from the pipeline, bots, and dev scripts. Gives:
  1. Single unified endpoint & centralized token rotation (bots never carry raw vendor keys!)
  2. Response caching (cuts duplicate alt-text/tag costs) + per-app rate limits & budget caps
  3. Full request/latency/token observability log (audit trail for which model produced what metadata)
  4. Seamless fallback across **OpenRouter**, **Claude**, **OpenAI/ChatGPT/Codex**, **Grok/xAI**, and **Perplexity**.
- **Strict Data-Boundary Rule:** **`OPRA`, `privileged`, `medical`, `benefits`, private GPS/addresses, and unredacted personal documents MUST route to Local Ollama (HP Proxmox) ONLY — never through Cloudflare AI Gateway, OpenRouter, or any external LLM!**
- **Role Split Across Named AI Tools `[R]`:**
  - *Coding, Architecture & Repo Automation:* **Antigravity**, **Claude / OpenClaude**, **Codex / ChatGPT**, **Grok Build** — work against **GitHub** branches/PRs (`Redbaron13/air`, `baron-aerial-web`, `bam-site-media-map`); **never write directly to production Neon DB or `bamnas`!**
  - *Web Research & Live Fact Verification:* **Perplexity** — external docs/pricing/regulatory lookups only.
  - *Pipeline Ops / Bots:* **Grok Bot**, `roK`, `Myra`, `Rose`, `Rex`, `Cody` — interact strictly through scoped service APIs (`id_service`, Paperless REST API, review queue) with least-privilege tokens.
  - *Vision Alt-Text & Private Summarization:* **Ollama** (HP Proxmox) as primary private/low-cost backend, optional fallback to AI Gateway for *approved public* drone imagery only.

### 5.4 Public Edge: Hetzner + Cloudflare R2 + Cloudflare CDN + Neon + Backblaze B2
- **Self-hosted PostgreSQL 17 `air-db` on `bam-core-02` (replaces Neon per PR #28 / `docs/INFRA-BAM-CORE-02.md`) `[V]`:** Primary system of record (`bam_registry`), bound only to `127.0.0.1` + Tailscale IP, continuous WAL + encrypted backups to Backblaze B2 via `pgBackRest` (10-year yearly retention) with fail-closed restore-test marker (`docs/BACKUPS-POSTGRES.md`).
- **Hetzner Server `[V/R]`:** Hosts the **production Baron Aerial Media website** + **primary `id_service`** (talks to Neon over TLS, accepts sync/mint calls **only over Tailscale** — never exposed publicly!).
- **Cloudflare R2 + CDN `[V/R]`:** Stores **public stripped WebP/video derivatives ONLY**, keyed by **`PPID`** (`bam-website-media` standardized bucket), served with long `Cache-Control: immutable` headers via Cloudflare CDN. Website resolver (`PR #23` patched) verifies `qc_status='pass' AND kevin_approved=true AND privacy_flags IS NULL`. **Original RAW/DNG/unwatermarked masters NEVER touch R2!**
- **Backblaze B2 (Disaster B) `[V/R]`:** Nightly encrypted `restic`/`rclone crypt` incremental backups, **≥60–90 day object lock**, append-only backup key, `cloud_b_allowed = false` default for sensitive classes.

---

## 6. Local LAN & Tailscale Network Topology

*(All IP addresses and VLAN IDs are placeholders marked **`[U]`** until read from live hosts — zero fabricated IPs!)*

```mermaid
flowchart TB
    subgraph PUBLIC["PUBLIC INTERNET / EDGE"]
        USR["Website Visitors & Clients<br/>(HTTPS 443)"]
        CF["Cloudflare Edge<br/>CDN · WAF · R2 (bam-website-media)<br/>AI Gateway (External LLMs)"]
        NEON["bam-core-02 PG17 air-db<br/>(Tailscale Only · pgBackRest → B2)"]
        B2["Backblaze B2<br/>(Disaster B, >=60-90d Lock)"]
        GH["GitHub (Redbaron13/*)"]
        CLOUD["One-Way Cloud Drives<br/>Dropbox · GDrive · OneDrive · SHU"]
        USR --> CF
    end

    subgraph HETZ["HETZNER CLOUD HOST (Dual-Homed)"]
        HTZ_WEB["Public Web App<br/>(443 only via CF)"]
        HTZ_ID["id_service PRIMARY<br/>(Tailscale ONLY — tag:id-service)"]
        CF --> HTZ_WEB
        HTZ_ID --> NEON
    end

    subgraph TAILNET["TAILSCALE ENCRYPTED MESH (100.x.y.z [U] — Zero Trust ACLs)"]
        TS_BUS(("Tailnet<br/>WireGuard + MagicDNS"))
    end

    subgraph LAN["HOME / OFFICE LAN (192.168.x.0/24 [U])"]
        subgraph PROX["HP Server — Proxmox VE [R/U]"]
            VM_PL["CT/VM: Paperless-ngx<br/>+ Tika + Gotenberg + Redis + PG"]
            VM_WK["CT/VM: svc-records / svc-ingest<br/>id_service STANDBY #1"]
            VM_AI["CT/VM: Ollama Local AI<br/>(LAN/Tailnet ONLY — zero egress!)"]
            VM_ODM["CT/VM: WebODM Worker"]
        end
        subgraph NAS["bamnas — UGREEN UGOS (2x16 TB RAID 1)"]
            VOL2["Vol 2 btrfs (10 TiB)<br/>G_OriginalMedia (RO SMB for LR)<br/>M_Medialibrary · A_Archives · R_OPRA<br/>K_Personal · C_CopyBackups"]
            VOL1["Vol 1 ext4 (2.88 TiB)<br/>N_MediaPipeliNe · W_WorkDir"]
            UGL["UGREENlink (Hardened Backup Only!)"]
        end
        PC["BAM10LPC (Windows 11 + WSL2)<br/>tag:workstation · Git/AI Dev · staging/kevin-drop"]
        MAC["Mac Workstation<br/>tag:workstation · Lightroom Classic (.lrcat) · TimeMachine"]
        DR["Canon DR-C225 Scanner<br/>(USB/PC -> staging/scanner-0x/)"]
        MYC["MyCloud Home [Retiring]<br/>(Temp RO Migration -> T_Transfer/)"]
        COLD["Cold External Drive (>=16 TB [R])<br/>+ Monthly Offsite Drive A"]
    end

    HTZ_ID <--> TS_BUS
    VM_WK <--> TS_BUS
    VM_PL <--> TS_BUS
    NAS <--> TS_BUS
    PC <--> TS_BUS
    MAC <--> TS_BUS

    DR --> PC --> VM_WK
    MYC -. "One-time RO Copy" .-> VOL2
    NAS --> COLD
    NAS -- "Encrypted restic" --> B2
    CLOUD -- "One-way copy" --> NAS
    VM_WK -- "Public/Redacted AI only" --> CF
    VM_WK -- "Private/OPRA AI" --> VM_AI
    PC <--> GH
```

### Network Design & Tailscale ACL Principles `[R]`
1. **Zero Public Exposure of Internal Services:** `id_service`, Paperless-ngx, `R_OPRA`, Ollama, WebODM, `bamnas` SMB/UI, and Proxmox Web GUI are **NEVER port-forwarded on the router** (UPnP off, WebDAV/FTPS/NFS off unless named job requires them). Remote access runs strictly over **Tailscale** (with **hardened `UGREENlink` + 2FA** strictly as emergency out-of-band backup to `bamnas`).
2. **Tailscale Tag-Based ACLs:**
   - `tag:workstation` (`BAM10LPC`, Mac): may reach `bamnas` SMB (scoped user perms), Paperless UI (HTTPS via reverse proxy on Tailnet), `id_service` read API, Ollama. **Cannot** SSH into Proxmox hypervisor or read `R_OPRA` unless authenticated as Kevin (`autogroup:owner`).
   - `tag:server-prod` (Hetzner): `id_service` primary accepts **TCP 8443/TLS** from `tag:worker`, `tag:workstation` (read-only), and `tag:nas` only.
   - `tag:worker` (HP Proxmox VMs): `svc-records` hits Paperless API + `id_service`; `ollama` VM blocked from outbound internet (air-gapped for OPRA/medical/privileged data!).
   - `tag:nas` (`bamnas`): outbound allowed **only** to Backblaze B2, `bam-core-02` (`air-db:5432` / `id_service:8443`), cloud inbox endpoints, and Tailnet.
3. **Resilience If Internet Goes Down:**
   - Local LAN stays 100% operational: Canon scanner → `staging/scanner-0x/`, `BAM10LPC` → `staging/kevin-drop/`, Mac Lightroom reads `G_OriginalMedia` read-only, Ollama on HP Proxmox keeps running, `bamnas` holds snapshots, and `svc-ingest` logs `IntakeTag` + SHA-256 + `change_log` outbox into local SQLite — syncing cleanly to `id_service`/Neon when internet returns!
4. **Live-Host Discovery Checklist *(real LAN/VLAN/Tailnet IPs and serials live in the private EWR network reference doc — never committed to this public repo)*:**
   - [ ] Record actual LAN subnet & static DHCP reservations (`bamnas`, HP Proxmox, VMs, `BAM10LPC`, Mac, `MyCloud Home`).
   - [ ] Record actual Tailscale MagicDNS names, `100.x.y.z` IPs, and tags across all nodes (Hetzner, `bamnas`, HP Proxmox, `BAM10LPC`, Mac).
   - [ ] Verify HP Proxmox CPU/RAM/GPU VRAM, storage pool, and UPS battery backup.
   - [ ] Verify `MyCloud Home` capacity, firmware/Local Access mode, and SMART health before starting migration copy.
   - [ ] Verify `bamnas` encrypted-mount reboot behavior & exact Paperless-ngx container version/DB engine.
   - [ ] Verify Neon's real PostgreSQL version (`SELECT version();`) & R2 bucket/Cloudflare AI Gateway account setup.
