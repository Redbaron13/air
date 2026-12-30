# AIR — Baron Records Management System (`Redbaron13/air`)

> **One Unified System (`v1.0.0-rc`, Dec 24, 2026)**
> **`Redbaron13/air`** is the single authoritative source of truth for the **entire Baron Records Management System** — covering documents, scanned paper, legal/OPRA records, archives, personal/business inventories, backups, and the **BAM Media Pipeline** nested inside it as one cohesive operational system.
>
> - **Start Here (Active Specs):** [`docs/AIRFILE/Start-Here.md`](docs/AIRFILE/Start-Here.md)
> - **Ranked Recommendations & Gap Resolutions (1–18):** [`Recommendations-and-Gap-Resolution-v1.0.0.md`](docs/AIRFILE/v1.0.0-rc-review/Recommendations-and-Gap-Resolution-v1.0.0.md)
> - **Policies & SOPs (SOP-01 to SOP-10) + Software Matrix:** [`Policies-and-Procedures-v1.0.0.md`](docs/AIRFILE/v1.0.0-rc-review/Policies-and-Procedures-v1.0.0.md)
> - **Database DDL (53 tables, 6 schemas):** [`22 Identifier Database Design.sql`](docs/AIRFILE/bam-records-vault-v1.0.0-rc/22%20Identifier%20Database%20Design.sql)
> - **Master Topology & Conflicts:** [`30 Master Architecture`](docs/AIRFILE/bam-records-vault-v1.0.0-rc/30%20Master%20Architecture%2C%20Conflict%20Audit%20and%20Network%20Topology.md) · **HP/Proxmox Cutover:** [`31 HP Server Cutover`](docs/AIRFILE/bam-records-vault-v1.0.0-rc/31%20HP%20Server%20Diagnostics%20and%20Proxmox%20Cutover%20Plan.md)
> - **Historical Archive (Superseded PR #17 / v0.8–v0.9):** [`docs/AIRFILE/Historical/Changelog-Index.md`](docs/AIRFILE/Historical/Changelog-Index.md)

---

## Table of Contents

1. [Unified System Philosophy & Architecture](#1-unified-system-philosophy--architecture)
2. [End-to-End Flowcharts (One System, Multiple Lanes)](#2-end-to-end-flowcharts-one-system-multiple-lanes)
3. [Cryptographic Foundations & Why They Matter](#3-cryptographic-foundations--why-they-matter)
4. [Complete Identifier Catalog & Relationships](#4-complete-identifier-catalog--relationships)
5. [Worked End-to-End Examples](#5-worked-end-to-end-examples)
6. [Proposed Identifier Adjustments & Unresolved Spec Gaps](#6-proposed-identifier-adjustments--unresolved-spec-gaps)
7. [Ranked Blockers & Recommendations (Summary)](#7-ranked-blockers--recommendations-summary)
8. [Core Policies & Procedures (SOP Summary)](#8-core-policies--procedures-sop-summary)
9. [Unintended Consequences & Third-Party Software Impact](#9-unintended-consequences--third-party-software-impact)
10. [Repository Layout, Testing & Automation Roadmap](#10-repository-layout-testing--automation-roadmap)
11. [18 Prioritized Recommended Next Actions](#11-18-prioritized-recommended-next-actions)
12. [Open Questions Requiring Your Clarification](#12-open-questions-requiring-your-clarification)

---

## 1. Unified System Philosophy & Architecture

The **BAM Media Pipeline** is **not** a separate product bolted beside records management — both share **one** custody model, **one** SHA-256 content-addressed backbone, **one** single-writer ID authority (`id_service` running `bamid` logic), **one** audit hash chain, **one** retention/deletion gate, and **one** 3-2-1-1 backup architecture. Only **namespaces** and **sensitivity boundaries** stay separated so public website URLs never collide with internal records or privileged OPRA files.

```mermaid
flowchart TB
    subgraph SRC["1. Intake Sources (Read-Only / Untouched)"]
        DR["Drone SD Cards & Camera RAW/Video"]
        SC["Canon DR-C225 Scanner + Kevin PC Drops"]
        CL["Cloud Inboxes (Dropbox / Google / OneDrive)"]
        OP["OPRA Productions & Legal Mail"]
        HD["External Drives / Legacy Archives (.zip/.pst/.iso)"]
    end

    subgraph CORE["2. Unified Custody & Identity Plane (One System)"]
        ST["Atomic Sealed Staging (KEY.partial -> KEY.ready)"]
        HASH["SHA-256 Fixity & Exact-Dup Gate (D1 / S2 / O1)"]
        IDS["id_service (bamid logic, ISO 7064 Mod 37,36)<br/>HP VM 102 Primary -> Hetzner Standby #1 -> bamnas #2"]
        PG_ID[("Neon Postgres: bam-registry<br/>53 tables / 6 schemas<br/>ids · priv · opra · biz · expired · sync")]
        PG_AN[("Neon Postgres: bam_pipeline<br/>26 tables (media analysis & R2 receipts)")]
        AUD["Immutable SHA-256 Audit Hash Chain<br/>(ids.audit_log + events)"]
    end

    subgraph LANES["3. Specialized Processing Lanes"]
        MED["BAM Media Lane (S0-S10)<br/>TT-ID · sidecars · LR Classic · WebODM · Ollama"]
        REC["Records & Paper Lane (D0-D7)<br/>DOCID · ASN V01-only · Paperless API + Tika/Gotenberg"]
        OPRA["Isolated OPRA Lane (O0-O5)<br/>ORQ / OPR (N2) · 7-day clock · svc-rose audited"]
        ARC["Archives Lane (90-day gate)<br/>ARC-YYYY-NNNNN-C · Unopened containers"]
        BIZ["NAS-Wide Inventory Lane<br/>biz.item (K_Personal, audio, non-doc files)"]
    end

    subgraph OUT["4. Storage, Delivery & Disaster Recovery"]
        NAS["bamnas (Vol 2 RAID 1 btrfs)<br/>G_OriginalMedia (RO) · M_Medialibrary · A_Archives · R_OPRA"]
        CDN["Cloudflare R2 + CDN<br/>Public PPID only (_1920w/_1080p/_thumb/_proof)"]
        CLI["Signed Client Delivery<br/>CLIENT5-... (30-day link, NO WEBID)"]
        BK["Backups: B1 C_CopyBackups · B2 Paperless Export<br/>B3 5TB Cold (Tiers 1-4) · B4 Backblaze B2 (>=60-90d lock)"]
    end

    DR & SC & CL & OP & HD --> ST --> HASH --> IDS
    IDS <-->|"sync.writer_lease (fencing_epoch)"| PG_ID
    IDS --> AUD
    HASH --> MED & REC & OPRA & ARC & BIZ
    MED <--> PG_AN
    MED --> NAS & CDN & CLI
    REC & OPRA & ARC & BIZ --> NAS
    NAS & PG_ID & PG_AN --> BK
```

### Physical & Network Topology (Target `v1.0.0-rc`)

```mermaid
flowchart LR
    MAC["Mac / PC Workstations<br/>(SQLite cache + outbox + LR Classic)"] -->|"Tailscale HTTPS"| HZ["Hetzner Server<br/>Public Website + id_service STANDBY #1"]
    MAC -->|"SMB RO (G_OriginalMedia) / Staging Drop"| NAS["bamnas (UGREEN UGOS, 2x16 TB RAID 1)<br/>Durable Storage + id_service STANDBY #2"]
    MAC -->|"Tailscale / LAN"| HP["HPE OAISYS1 (Proxmox VE — pending cutover)<br/>VM 101 Paperless · VM 102 bam-pipeline/id_service PRIMARY<br/>VM 103 Ollama (Air-gapped AI) · VM 104 WebODM"]
    HZ & HP & NAS -->|"TLS + Role RBAC"| NEON[("Neon PostgreSQL<br/>bam-registry (53) & bam_pipeline (26)")]
    NAS -->|"Encrypted restic (>=60-90d lock)"| B2["Backblaze B2 (Disaster B)"]
    NAS -->|"Weekly Priorities 1-4"| COLD["5 TB Interim Cold Drive B3"]
    HZ -->|"SigV4 Public Derivatives Only"| R2["Cloudflare R2 + CDN"]
```

> **Reconciling the legacy "NAS-only `bamid`" rule:** Workstations **still never open SQLite over SMB** and never mint un-leased IDs directly. What moved is the *single-writer boundary*: from one SQLite file on `bamnas` to one active `id_service` writer holding `sync.writer_lease` (`fencing_epoch`) against Neon Postgres over TLS.

---

## 2. End-to-End Flowcharts (One System, Multiple Lanes)

```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator / Scanner / LR
    participant Stg as Staging (.partial -> .ready)
    participant Svc as svc-records / svc-ingest
    participant ID as id_service (bamid)
    participant DB as Neon Postgres (ids/opra)
    participant PL as Paperless / R2 / Storage

    Op->>Stg: Copy bytes (source untouched) + seal manifest.json
    Stg-->>Svc: Detect .ready folder (ignore .partial)
    Svc->>Svc: D0/S0 IntakeTag (UUIDv7) + D1/S2 SHA-256 hash
    alt 0-byte or corrupt payload
        Svc->>DB: Quarantine + open review_queue (no ID minted)
    else Exact SHA-256 already exists (TT / DOCID)
        Svc->>DB: Record arrival receipt + location (NO new ID)
    else Unique bytes (or new OPR production under N2)
        Svc->>ID: Request ID (request_id idempotency key)
        ID->>DB: Verify writer_lease + mint_locked=false + allocate
        DB-->>ID: Committed ID + audit_log hash-chain append
        ID-->>Svc: Return ISO 7064-checked ID
        Svc->>PL: API upload (V01 ASN only; V02+ parent_asn) OR R2 PPID PUT
        PL-->>Svc: Echo checksum + pdfa_sha256 / ETag
        Svc->>DB: Verify SHA-256 readback + close receipt
    end
```

---

## 3. Cryptographic Foundations & Why They Matter

Every identifier and integrity control in AIR solves a **specific real-world failure mode** (silent bit-rot, human typos, accidental collisions, split-brain writes, or tampering).

### 3.1 Cryptographic Primitive Map

| Primitive | Where Used | Security / Reliability Property | Why It Fits Your Workflow |
| :--- | :--- | :--- | :--- |
| **SHA-256 (256-bit digest)** | `content_id`, `manifest.sha256`, `pdfa_sha256`, `plan_id`, `audit_log` | Collision-resistant content fingerprint ($2^{128}$ birthday bound); 1-bit flip changes ~50% of output bits | Deduplicates exact files across SD cards/drives/clouds, proves bit-rot didn't occur, and binds Paperless OCR PDF/A separately from original scans. |
| **ISO 7064 Mod 37,36** | Trailing `-C` on `TT-ID`, `WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, `CKO`, `NASID`, and split `-C-` on `AIRID` | **100%** single-char substitutions; **~99.84%** (`1,258/1,260`) adjacent transpositions over `0–9A–Z` *(e.g. `TTA00001-H4C7E3SLM-U` vs `TTA00001-H4C7E3SML-U` share check `U`)* | Catches manual typing/OCR misreads on paper labels, emails, and support tickets *before* hitting the database. Replaces weaker CRC-32 mod 26. |
| **CSPRNG + Crockford Base32** | `WEBID` (`8` chars), `CKO` (`8`), `TT-ID` random tail (`6`), `CLIENT5` (`5`), `DELIV4` (`4`) | Unpredictable IDs; excludes lookalikes **`I`, `L`, `O`, `U`** (no `1/I/L`, `0/O` confusion) | Prevents enumerating client deliveries or guessing private IDs, while staying readable over phone/email. |
| **RFC 9562 UUIDv7** | `IntakeTag`, `run_id`, `request_id`, internal PKs | 48-bit millisecond timestamp + 74 random bits; **globally unique offline** + B-tree-friendly sort | Any laptop/scanner can stamp arrivals offline with zero server coordination and near-zero index fragmentation. |
| **SHA-256 Hash Chain** | `ids.audit_log` (`prev_hash` → `row_hash`) + advisory lock | Tamper-evident append-only ledger; altering any historical row breaks every subsequent hash | Gives forensic proof for legal/OPRA/retention audits without requiring blockchain infrastructure. |
| **Monotonic `fencing_epoch`** | `sync.writer_lease` | Strictly increasing integer per leader failover; stale leaders refused atomically | Prevents **split-brain** double-minting if Hetzner and HP VM 102 briefly lose network contact. |

### 3.2 How ISO 7064 Mod 37,36 Check Digits Work (Worked Example: `DOC-0000001-A`)

```mermaid
flowchart LR
    A["Input: DOC-0000001"] --> B["Strip '-' & Uppercase<br/>'DOC0000001'"]
    B --> C["Init p = 36<br/>Alpha: 0-9=0..9, A-Z=10..35"]
    C --> D["For each char v:<br/>t = p + v; if t>36: t-=36<br/>p = (t * 2) mod 37"]
    D --> E["Check = (37 - p) mod 36<br/>Map to 0-9A-Z -> 'A'"]
    E --> F["Output: DOC-0000001-A<br/>(100% single-char typo catch)"]
```

### 3.3 Hash-Chained Tamper-Evident Audit Log

```mermaid
flowchart LR
    G["Genesis<br/>0000...0000"] --> R1["Row 1: mint DOC-0000001-A<br/>prev=0000... · hash=H1"]
    R1 --> R2["Row 2: bind ASN0000001<br/>prev=H1 · hash=H2"]
    R2 --> R3["Row 3: approve V02 SIGNED<br/>prev=H2 · hash=H3"]
    R3 --> R4["Row 4: archive ARC-2026-00001-Z<br/>prev=H3 · hash=H4"]
    style R2 stroke:#d97706,stroke-width:2px
```
If anyone modifies Row 2 (even bypassing triggers as DB superuser), `SHA-256(H1 | Row2') ≠ H2`, immediately breaking Row 2, Row 3, and Row 4 on `V1` verification.

### 3.4 Address Space & Capacity Comparison (Visual Chart)

```mermaid
xychart-beta
    title "Identifier Namespace Capacities (Log10 Scale)"
    x-axis ["ORQ/yr", "ARC/yr", "Loc (alt)", "Loc (+#AA#)", "PPID/OPR", "DELIV4 (C32)", "TT (5-dig)", "DOC/ASN"]
    y-axis "log10(capacity)" 3 --> 7.5
    bar [4.0, 5.0, 5.13, 5.31, 6.0, 6.02, 6.41, 7.0]
```

*(Note: `WEBID` and `CKO` use 8 Crockford Base32 chars = **$32^8 \approx 1.1 \times 10^{12}$** combinations; `SHA-256` = **$2^{256} \approx 1.16 \times 10^{77}$**!)*

### 3.5 `sync.writer_lease` Fencing Epoch (Split-Brain Prevention)

```mermaid
sequenceDiagram
    participant HP as HP Proxmox VM 102 (Old Primary)
    participant DB as Neon sync.writer_lease
    participant H as Hetzner (Standby #1)

    HP->>DB: Acquire lease -> epoch=1, TTL=30s
    Note over HP: Network blip freezes HP past t=30s
    H->>DB: Lease expired -> Acquire -> epoch=2
    H->>DB: Mint with epoch=2 -> ALLOWED
    HP->>DB: Delayed write with stale epoch=1 -> REJECTED!
```

---

## 4. Complete Identifier Catalog & Relationships

```mermaid
erDiagram
    CONTENT ||--o{ INTAKE : "arrives as (UUIDv7)"
    CONTENT ||--o{ SIDECAR : "has (.xmp/.srt/.lrf/.cube)"
    CONTENT ||--o{ IDENTIFIER : "fingerprints"
    IDENTIFIER ||--o| TT_ITEM : "tracks (pre-master)"
    TT_ITEM }o--o| TT_ITEM : "branches (parent_tt_uid)"
    IDENTIFIER ||--o| WEBID : "promotes to (internal-only)"
    WEBID ||--o{ IVID : "extracts keyframes"
    IDENTIFIER ||--o| WEBSITE_PPID : "publishes as (public)"
    WEBID ||--o{ CLIENT_DELIVERY : "delivers as (CLIENT5)"
    IDENTIFIER ||--o| DOCUMENT : "files as (DOCID)"
    ASN_RESERVATION ||--|| DOCUMENT : "binds V01 only"
    DOCUMENT ||--o{ DOCUMENT_VERSION : "versions (.V01..V99)"
    OPRA_REQUEST ||--o{ OPRA_PRODUCTION : "receives (1 OPR/prod)"
    ARCHIVE ||--o{ ARCHIVE_MEMBER : "seals (90d+ done)"
    IDENTIFIER ||--o{ ALIAS : "crosswalks legacy/retired"
    IDENTIFIER ||--o{ LINK : "append-only graph"
```

| Identifier | Format | Verified Example | Check / Cap | Scope & Utility |
| :--- | :--- | :--- | :--- | :--- |
| **`IntakeTag`** | UUIDv7 | `01a23808-f1c0-73c1-9e47-b2d05f86a1e4` | Offline-safe | Names one arrival of one file; 2 arrivals = 2 tags, 1 hash. |
| **`content_id`** | 64 hex | SHA-256 of bytes | $2^{256}$ | Idempotency key; prevents duplicate storage & verifies fixity. |
| **`TT-ID`** | `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` *(fixed 5-digit, Decision 1A)* | `TTA00001-H4C7E3S3E-B` | Mod 37,36 · `2,599,999` (20 chars, zero rollover) | Sole pre-master media tracking ID (replaces deprecated `TMP`). Staged `D###`/`V###` live in DB column. |
| **`PPID`** *(merged)* | `PP-{PROJ}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F\|-C][_{REN}]` | `PP-EOHL-K4P2-NG636-V000001` | 6-digit `999,999` | Public website key & R2 CDN handle (`B`/`A` Before/After, `1-hr × 4` slots, `_1920w`/`_1080p`/`_thumb`/`_proof`). |
| **`location_id`** | 4-char uppercase | `K4P2`, `4KP2`, `4K2P` | `202,800` w/ `#AA#` | Stable opaque place code (no street address leaked publicly). |
| **`shoot_id`** | `DDY##` (even) / `YDD##` (odd) | `NG636`, `7NG36` | `00–95` (1-hr × 4) | Confirmed 0-indexed `A–Z` base-26 (`AA`=Jan 1, `NG`=Dec 11, `OA`=365, `OB`=366) — **NO `mtime` fallback**. |
| **`WEBID`** | `W-XXXXXXXX-C` | `W-7KQ2M9XD-T` | Mod 37,36 · $32^8$ | **Internal-only** finished master ID. Never shown publicly or to clients. |
| **`IVID`** | `<WEBID>_IV<NN>` | `W-7KQ2M9XD-T_IV00` | Parent checked | Video interval frame (`00` poster; default set `00,03,04,07,09,20,25,29`). |
| **`CLIENT5`** | `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}` | `HARB9-LISTING-AB12_00001.jpg` | 5-digit `99,999` | External client delivery filename (30-day default link, zero `WEBID`). |
| **`CKO`** | `CKO-XXXXXXXX-C` | `CKO-3VJ8T4RP-M` | Mod 37,36 · $32^8$ | Active edit check-out token (stale alert at 30 days). |
| **`DOCID`** | `DOC-NNNNNNN-C` | `DOC-0000001-A` | Mod 37,36 · `9,999,999` | Document family ID; 7 digits = Paperless **ASN** (`ASN0000001` on V01). |
| **`DOC` version** | `<DOCID>.V<NN>-<STATUS>` | `DOC-0000042-P.V03-SIGNED` | `V01..V99` | Tracks `sha256` (original) + `pdfa_sha256` (OCR PDF/A); max 1 `is_final`. |
| **`ORQ`** | `ORQ-YY-NNNN-C` | `ORQ-26-0001-J` | Mod 37,36 · `9,999/yr` | Isolated OPRA request (`opra.*` schema, 7-business-day clock). |
| **`OPR`** | `OPR-YY-NNNNNN-C` | `OPR-26-000001-4` | Mod 37,36 · `999,999/yr` | One per received OPRA production (Dec 11 Option B / N2). |
| **`ARC`** | `ARC-YYYY-NNNNN-C` | `ARC-2026-00001-Z` | Mod 37,36 · `99,999/yr` | Sealed archive package (90d+ post-done) or unopened legacy container. |
| **`AIRID` (`AIR-`)** | `AIR-{UUID8}-{C}-{LL}{NNNN}` (21 chars) | `AIR-5F86A1E4-9-AA0001` *(rollover `AIR-5F86A1E4-G-AB0000`)* | Mod 37,36 (split) · `6,759,999` | **System-wide** universal ID across the entire Baron RMS (`bamnas`, Mac/PC, SD cards, Paperless, cold drives, clouds, B2, R2). Natural A→Z 10,000-file segments (`AA0001..ZZ9999`; `AA0000` reserved). |
| **`NASID`** | `N-{T}-{UUID6}-{SEQ6}-{C}` | `N-D-A7C3E1-000001-<C>` | Mod 37,36 · `999,999`/type | Strictly for durable files stored on **`bamnas` only** (`biz.*`, paired with `CATID` tags like `TAX-TY25`, `SHU-INDL7550`, `RBR`, `WBRB`). Does **not** replace `AIRID` or domain IDs. |
| *Retired* | `TMP-...`, PR #17 `PP-DOC-...`, `REC-...` | *(do not mint)* | Read-only `expired` | Kept strictly for legacy crosswalks; never emitted for new items. All other IDs above remain **100% active**. |

---

## 5. Worked End-to-End Examples

### Example A — Drone Listing Shoot (`S0 → S10`)
1. Copy `DJI_0001.DNG` + `DJI_0001.DNG.xmp` + `DJI_0002.MP4` + `DJI_0002.SRT` from SD card into `01-inbox/current/sd-01/run-01.partial/` → seal → rename `.ready/`.
2. **`S2`:** `IntakeTag` (UUIDv7) + SHA-256 `content_id`. `.xmp`/`.srt` link into `ids.sidecar` (no `TT-ID` consumed; GPS parsed from `.SRT`).
3. **`S3–S6`:** Mint `TTA00001-H4C7E3S3E-B` → review via Lightroom Pick (`P`) + Green (`8`) → copy original untouched to `G_OriginalMedia/2026/26-12/26-12-11/`.
4. **Edit & Export:** Lightroom Virtual Copy exported with Publish Service `manifest.json` (`parent_tt_id = TTA00001-...`, `gps_stripped = true`) → auto-confirms **`V001`** in `ids.tt_item` (DAG lineage!).
5. **`S8–S9`:** Internal master gets `WEBID` `W-7KQ2M9XD-T` (plus `IVID` `_IV00` poster). Public R2 derivative publishes as **`PP-EOHL-K4P2-NG636-P000001_1920w.webp`** (NO `WEBID`, NO GPS). Client ZIP ships **`HARB9-LISTING-AB12_00001.jpg`** (30-day link).
6. **`S10` (90 days after job done):** Sealed into **`ARC-2026-00001-Z`** + nightly Backblaze B2 (`≥60–90d` lock).

### Example B — Physical Paper Contract (`D0 → D6`, V01 → V02 Rescan)
1. Print Code-39 label **`ASN0000001`** from `record_asn` (`reserved`). Stick on page 1.
2. Scan via Canon DR-C225 → `paperless/staging/scanner-01/` → `svc-records` hashes (`orig_sha256`), reads `ASN0000001`, binds `DOC-0000001-A` (`V01-RECEIVED`), uploads to Paperless REST API **with** `archive_serial_number=1` → webhook returns `paperless_id` + OCR `pdfa_sha256`.
3. Signed contract arrives & gets scanned with the same `ASN0000001`: `svc-records` sees `asn=1` is already **`bound`**, mints **`.V02-SIGNED`**, and uploads **without** `archive_serial_number` (writes `parent_asn=1` & `doc_id=DOC-0000001-A` in Custom Fields) — **avoiding Paperless's hard `UNIQUE` crash**!

### Example C — OPRA Production (`O0 → O5`, N2 Multi-Production)
1. File request → mint **`ORQ-26-0001-J`** in isolated `opra.*` (7-business-day clock starts).
2. Custodian A sends `email.pdf` → mint **`OPR-26-000001-4`** (`cloud_b_allowed = false`).
3. Custodian B later sends the **exact same bytes** under a second production → mint **`OPR-26-000002-...`** (2 productions = 2 `OPR`s under N2!), storing **only 1** SHA-256 copy underneath. `svc-rose` reads are audit-logged; Paperless copy waits for redaction/approval.

---

## 6. Locked Decisions (`2026-12-28`) & Remaining Drafts

1. **Decision 1A — Fixed 5-digit `TT{L}{NNNNN}` *(IMPLEMENTED)*** — `20` chars, **`2,599,999`** cap, zero rollover (replaces `TT{L}{NNNN}` in `airfile/v1_ids.py` + `22.sql`).
2. **Decision 2B — LAN-first `id_service` *(LOCKED)*** — **HP Proxmox VM 102 PRIMARY** → Hetzner Standby #1 → `bamnas` Standby #2 (`sync.writer_lease` `fencing_epoch`).
3. **Decision 3A — `'GRADED'` status *(IMPLEMENTED)*** — added to `22.sql` `ids.document_version.status` (19 tokens; finalizable).
4. **Decision 4A — `NASID` & `CATID` `v1.0` *(IMPLEMENTED in PR #21)*** — `N-{T}-{UUID6}-{SEQ6}-{C}` strictly for `bamnas`-stored files (`airfile/nasid.py`, `tools/catid_admin.py`, 4 `biz.*` tables in `22.sql`).
5. **AIRID (`AIR-`) *(IMPLEMENTED in PR #21)*** — `AIR-{UUID8}-{C}-{LL}{NNNN}` (21 chars, split ISO 7064 Mod 37,36, 10,000-file natural A→Z segments, `6,759,999` cap) for the **entire Baron RMS** (`airfile/airid.py`, `ids.air_record` in `22.sql` → **53 tables total**). All other domain IDs remain **100% active**.
5. **Decision 5aA — NJ Holiday OPRA Calendar *(IMPLEMENTED)*** — `config/nj_holidays.json` + `airfile/opra_calendar.py` exclude Sat/Sun and configured NJ holidays.
6. **Decision 5bA — `America/New_York` Year Prefix *(IMPLEMENTED)*** — `ORQ`/`OPR`/`ARC` year prefixes use `ET` (`airfile/bamid.py`); all DB timestamps remain **UTC**.
7. **Decision 6A — Read-Only Dashboard *(IMPLEMENTED)*** — `tools/readonly_dashboard.py` (GET-only, loopback, SQLite `?mode=ro`); write-enabled `server.ts` retired from default startup (**kept reversible** for manual fixes).
8. **Decision 7A — Hybrid Public-Cleared Cloud AI *(IMPLEMENTED)*** — local VM 103 Ollama for all private/OPRA/medical/unclassified; `azure`/`cf-ai-gateway` gated behind `assert_cloud_ai_allowed()` (`allow_cloud_public=True`, `sensitivity='public'`, `cloud_b_allowed=True`, `clearance_status='cleared'`, `gps_stripped=True`).
9. **Decision 8A — PR #17 & `mtime` Removal *(IMPLEMENTED)*** — removed both `mtime` fallbacks (`prep.py` + `place_ids.py`/`places.py`), retired `catalog.py:mint_pp_ids()` (exit 4), switched `prep.py` to 5-digit `TT-ID` + EXIF capture timestamp.

---

## 7. Ranked Blockers & Recommendations (Summary)

Full analysis with *Why Recommended*, *Alternate Options*, and *Impact* lives in [`Recommendations-and-Gap-Resolution-v1.0.0.md`](docs/AIRFILE/v1.0.0-rc-review/Recommendations-and-Gap-Resolution-v1.0.0.md):

| Rank | Severity | Item | Status |
| :-: | :--- | :--- | :--- |
| 1 | P0 Security | Un-deferred NAS/2FA/vaulting/`rokbot`/`UGREENlink` hardening (`17`) | Approval Gate / Live Host |
| 2 | P0 Infra | Wait for active HPE `OAISYS1` iLO update → Live USB triage → Proxmox VE | Blocked on iLO Update |
| 3 | P0 Data | Verify Neon PG version + keep 48-table `bam-registry` separate from 26-table `bam_pipeline` | **`database.py` Fixed in PR**; live check pending |
| 4 | P0 Code | Retire PR #17 `PP-DOC-...` (`repository.py`), `mint-ppid` (`catalog.py`), `build_pp_id` (`prep.py`) | **Implemented in PR #20** (`mint-ppid` exit 4) |
| 5 | P0 Code | Remove `st_mtime` fallback (`prep.py`, `place_ids.py`, `places.py`, `RULES.md`) | **Implemented in PR #20** |
| 6 | P0 Safety | Live Paperless pre-flight (SHA-256 vs MD5, Tika/Gotenberg, V02 ASN, `cutover_inventory`) | Live Host Check |
| 7 | P0 HA | Build `id_service` + `sync.writer_lease` (**VM 102 primary** → Hetzner #1 → `bamnas` #2) | Approval Gate + Stage 2 |
| 8–14 | P1–P2 Spec | 5-dig `TT-ID`, `GRADED`, NJ holidays, `ET` year prefix, `NASID & CATID v1.0`, `AIRFILE_CHECK_ALGO` default flip | **Implemented (PR #20 & #21)** |
| 15–18 | P2–P3 Ops | Hybrid cloud AI gate, GET-only `readonly_dashboard.py` (`server.ts` reversible retire), dirty checkout archive, encrypted-zip sniffer | **6A/7A in PR #20**; batch AI/sniffer next |

---

## 8. Core Policies & Procedures (SOP Summary)

Full enforceable SOPs, unintended consequences, and third-party matrix: [`Policies-and-Procedures-v1.0.0.md`](docs/AIRFILE/v1.0.0-rc-review/Policies-and-Procedures-v1.0.0.md).
- **SOP-01:** Copy-only custody (`KEY.partial` → `KEY.ready`).
- **SOP-02:** Single minting authority (`id_service` / `fencing_epoch`), ISO 7064 Mod 37,36, no SMB SQLite.
- **SOP-03:** API-first Paperless (`staging/` only, V01 ASN only, no `"Merge as versions"`).
- **SOP-04:** Lightroom read-only `G_OriginalMedia`, auto-XMP off, nightly `.lrcat` zip backup (skip `*.lrdata`).
- **SOP-05:** `WEBID` internal-only; `PPID` public (GPS-stripped); `CLIENT5` deliveries (30-day link).
- **SOP-06:** OPRA isolated (`opra.*`), 1 `OPR`/production, `svc-rose` audited, redact before Paperless.
- **SOP-07:** Archives 90+ days post-done; sealed = immutable; unopened containers flagged if encrypted.
- **SOP-08:** Backblaze B2 **`60-day` object lock** (`backup_b2_required = true` for all durable files; `backup_b2_encrypted` flips `true` only after verified snapshot), 35-day restore freshness, `mint_locked` after restore.
- **SOP-09:** `roK` + all **8 approvers** for permanent archival destruction; `bamadmin` break-glass only.
- **SOP-10:** P0 2FA, secret vault, `rokbot` split, `UGREENlink` hardened.

---

## 9. Unintended Consequences & Third-Party Software Impact

- **Top mitigations:** No `mtime` fallback (prevents corrupted `shoot_id`); API-first Paperless (prevents V02 ASN Trash crashes & SMB `inotify` misses); `EMPTY_TRASH_DELAY=90` + `document_exporter` (prevents metadata loss); `G_OriginalMedia` RO + auto-XMP off (prevents hash rot); `K_Personal` indexed in `biz.item` (prevents Paperless copy bloat); ≥60–90d B2 object lock (covers 35-day restore window); `fencing_epoch` (prevents split-brain).
- **Best-assisted tools:** Lightroom Classic (keyboard triage + Publish DAG), Paperless-ngx (clean API uploads + Custom Fields), Cloudflare R2/CDN (unified `PPID` cache keys), Backblaze B2/`restic` (incremental encrypted lock), WebODM (`mission_set_id`), local Ollama (air-gapped sensitive docs).
- **Tools needing guardrails:** Paperless UI (`"Merge as versions"` banned), Lightroom (auto-XMP off, `.lrcat` off SMB), UGOS/SMB (reboot mount check, no SQLite over SMB), Windows/macOS (uppercase IDs, normalized `/` paths).

---

## 10. Repository Layout, Testing & Automation Roadmap

| Subsystem | Path | Purpose |
| :--- | :--- | :--- |
| **AIRFILE Core & OPRA** | `airfile/` | Custody engine, `bamid`, `v1_ids.py`, independent ledger, Paperless filing, Private OPRA, `restic` backups, deletion gate. |
| **AIR Media Analysis** | `pipeline/` | Prep, EXIF, AI tags, place/shoot codes, derivatives, R2/S3/GCS SigV4 publishing, 26-table Postgres sync. |
| **Myra Review Catalog** | `media-review/` | SQLite WAL + FTS5 bot review catalog, `RULES.md`, Obsidian/CSV/Notion exports. |
| **Read-Only Dashboard** | `tools/readonly_dashboard.py` | Pure-stdlib GET-only loopback dashboard (SQLite `?mode=ro`, HTTP 405 on writes). `server.ts` kept reversible in repo if manual fixes are ever needed. |
| **Active `v1.0.0-rc` Specs** | `docs/AIRFILE/` | Canonical vault notes, `22.sql` DDL, Recommendations, SOPs, Historical archive. |

### Verified Local & CI Test Suites
- **GitHub Actions (`.github/workflows/airfile.yml`)** — updated in this PR to run `./airfile-run doctor`, `pipeline/tests`, **`media-review/tests`**, **`AIRFILE_CHECK_ALGO=iso7064_mod37_36 airfile.test_v1_ids`**, `airfile` unittests, and 128-file `stress_system.py`.
- **Two isolated Windows synthetic sandboxes (outside repo, 49/49 passing):**
  - `air-id-issuer-sandbox`: `35/35 OK` (ISO 7064, 1,000-trial fuzz, `plan → commit`, offline `sequence_block`, `provisional` clash, `ASN`/dual-hash, `deletion_audit`, 4-thread concurrency, fault-injection, CLI, reversible comparators).
  - `air-intake-preservation-sandbox`: `14/14 OK` (`KEY.partial→.ready`, crash/restart replay, `SimulatedPaperlessAPI`, V02 ASN/Trash/Tika/MD5, backup/restore/lock/reconcile, Archives 90d, OPRA N2, 8-approver gate, Cloud Router I5, Lightroom DAG).

---

## 11. 18 Prioritized Recommended Next Actions

1. **Wait until hardware maintenance / firmware prerequisites on `OAISYS1` finish** cleanly before running live diagnostics *(Kevin — Hardware)*.
2. **Execute P0 security hardening (`17`)**: 2FA on all accounts, secret vaulting, split `rokbot`, harden `UGREENlink` *(Kevin / Cody — P0)*.
3. **Verify Neon PostgreSQL server version (`SELECT version();`)** and confirm separate `bam-registry` (48 tables) vs `bam_pipeline` (26 tables) DBs *(Kevin / Ops — P0)*.
4. **Review `NASID-Proposed-Draft-v0.1.md`** (§6 open choices) before implementing `NASID` code/counters *(Kevin)*.
5. **Run read-only Live USB forensic triage on `OAISYS1`** (`hp-disk-triage-*.txt`, `MSDM`, RAID vs HBA IT-mode, SMART, byte sampling) *(Kevin + Ops)*.
6. **Preserve anything recoverable from `OAISYS1`** to `bamnas` with SHA-256 manifest before any disk test/wipe *(Ops)*.
7. **Complete `OAISYS1` diagnostic stress suite & install Proxmox VE** (VMs 101 Paperless, 102 `bam-pipeline`/`id_service`, 103 Ollama, 104 WebODM) *(Ops — Approval Gate)*.
8. **Deploy `22.sql` (48 tables) to an isolated Neon `training`/`test` branch** and run RBAC/trigger/GiST constraint tests *(Dev — Stage 1)*.
9. **Check live `bamnas` Paperless-ngx version + SHA-256 migration + encrypted-mount reboot persistence** `[U]` *(Ops)*.
10. **Open next code PR** replacing `pipeline/air/prep.py:212` `build_pp_id` + `st_mtime` and `media-review/lib/catalog.py:mint_pp_ids`, updating test fixtures *(Dev)*.
11. **Flip `AIRFILE_CHECK_ALGO` default to `iso7064_mod37_36`** once legacy CRC-32 fixtures are migrated *(Dev)*.
12. **Build minimal Tailscale-only `id_service` HTTP/TLS API** wrapping `bamid` + `sync.writer_lease` (`fencing_epoch`) + `sync.sequence_block` *(Dev — Stage 2)*.
13. **Add `postgres:16` service container to CI** running `22.sql` & `id_service` integration tests *(Dev)*.
14. **Draft `Retention-Register-v1.0.md` + `nj_holidays.json`** for OPRA deadlines *(Rose — Compliance)*.
15. **Configure Backblaze B2 bucket with ≥60–90 day object lock** and execute first real `V3` restore check *(Ops)*.
16. **Complete live Paperless `cutover_inventory` (incl. Trash)** and Canon DR-C225 Code-39 contrast trial *(Rose / Ops)*.
17. **Run HA failover + offline replay + B2 restore-lock drill** before production switch *(Dev / Ops)*.
18. **Reconcile/archive dirty `/home/admin/development/github/air`** (Dec 8–9 patchset) after saving diff patch *(Kevin / Dev)*.

---

## 12. Decisions Locked (`2026-12-28`) & Open Draft Items

- **1A–8A:** All resolved and recorded in §6 above (`TT{L}{NNNNN}`, LAN-first HP VM 102, `'GRADED'`, NJ holidays, `ET` year prefix / `UTC` DB, GET-only dashboard + reversible `server.ts`, hybrid public-cleared cloud AI gate, PR #17 & `mtime` migration).
- **Completed in PR #21 (merged `35e688b9`):** `airfile/bamid.py` defaults `AIRFILE_CHECK_ALGO` to `iso7064_mod37_36`; `airfile/deletion.py` uses `HUMAN_ADMIN = "bamadmin"`; `NASID & CATID v1.0` (`airfile/nasid.py` + `tools/catid_admin.py`); **`AIRID` (`AIR-`)** (`airfile/airid.py` + `ids.air_record`, **53 tables total**).
- **Decisions Locked `2026-12-29` (PR #22):** `1A`–`12` finalized — `RU` & `EDU` starter owners, `V_Ventures/` share, populated `default_nas_folder` + dry-run `tools/scaffold_nas_folders.py`, `FIN`/`OPRA` sensitivity blocking external Cloud AI while **`backup_b2_required = true`** (`backup_b2_encrypted` flips `true` only after snapshot verification, `60-day` B2 lock), **`5B-Link`** (`create_secondary_links()` with relative symlinks / portable relative `.airlink.json` fallback), **`6A`** Day-1 forward `AIRID` + tiered backfill, **`8A`** Neon staging branch first, **`9B`** partial P0 hardening deferred until post-Proxmox audit *(named accounts remain required before real ID #1 / break-glass)*, **`10`** Proxmox already installed (read-only audit pending), **`11A`** Paperless pre-flight & `cutover_inventory`.
