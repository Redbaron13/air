# Baron Records Management System — Policies & Standard Operating Procedures (`v1.0.0-rc`)

**Applies to:** **ONE unified system** — Baron Records Management System (`AIR`), including the nested **BAM Media Pipeline**, Paperless-ngx, OPRA, Archives, Lightroom Classic, and Cloud/Backup tiers.
**Status:** Release Candidate `v1.0.0-rc` (requires Kevin sign-off before production enforcement).

---

## Part A — Core Policies & Standard Operating Procedures (SOPs 1–10)

### SOP-01: Copy-Only Custody & Immutable Originals
- **Rule:** Original captured bytes (SD cards, scanner output, downloaded records, email attachments) are **never renamed, overwritten, edited, or deleted in place**.
- **Procedure:** Always ingest via copy into a `.partial` staging directory → compute SHA-256 → seal `manifest.json` → atomic rename to `.ready`. Keep SD cards unformatted until `S6` + verified backup pass.

### SOP-02: Single Minting Authority & Identifier Discipline
- **Rule:** Only `id_service` (running `bamid` logic behind `sync.writer_lease` `fencing_epoch`) mints real IDs. Never open SQLite authority files over SMB. Never mint legacy `TMP-` or retired PR #17 `PP-DOC-...` labels.
- **Check Digits:** Target standard for all checked IDs (`TT-ID`, `WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, `CKO`) is **ISO 7064 Mod 37,36** (`0-9A-Z`; 100% single-char substitution, ~99.84% adjacent transposition). *(Default enforced in `airfile/bamid.py`: `AIRFILE_CHECK_ALGO` defaults to `iso7064_mod37_36`; `crc32_mod26` is retained solely as an explicit legacy-verification flag.)*
- **Offline Rule:** Devices with `may_mint_offline = true` may mint sequential IDs **only** from pre-leased non-overlapping `sync.sequence_block` ranges; random IDs minted offline stay `provisional` and must **never** be printed, labeled, or published until confirmed.

### SOP-03: API-First Paperless-ngx & Physical Paper Scanning
- **Rule:** **Never** drop un-minted files directly into `paperless/consume/`. Stage into `paperless/staging/kevin-drop/`, `scanner-0x/`, or `digital/` so `svc-records` runs `D0→D1→D2` before calling Paperless REST API.
- **Scanning Standard:** PDF/A, 300 dpi, searchable OCR, one file per document. Print `ASN` labels from `record_asn` **before** scanning (production requires `cutover_inventory` incl. Trash).
- **V01 vs. V02+ Rescan:** Send `archive_serial_number` on **V01 only**. V02+ rescans upload **without** `archive_serial_number` (`parent_asn` + `doc_id` in Custom Fields + Document Link). **Never click `"Merge as versions"` in Paperless UI.** Never rotate/delete pages on `SIGNED`, `FILED`, `PRODUCED`, `EVID`, or `COURT` versions.
- **Shredding:** Keep paper originals until the retention register authorizes shredding **and** scan verification passes (`content_id`, page count, first/last/interior spot check).

### SOP-04: Lightroom Classic & Media Pipeline Operations
- **Rule:** Preserve `G_OriginalMedia`'s real `YYYY/YY-MM/YY-MM-DD/` layout; mount `G_OriginalMedia` **read-only** over SMB; keep **"Automatically write changes into XMP" OFF**.
- **Triage:** Use Pick (`P`=`pass`), Reject (`X`=`fail`), Green (website candidate), Blue (client), Red (privacy hold), Yellow (`personal`, stops at `S6`), Purple (`mission_set`). Never rename originals during review.
- **Sidecars & Projects:** Keep `.xmp`, `.srt`, `.lrf`, `.thm`, `.aae`, `.cube` in `ids.sidecar` (never force into `TT-ID`); route `.drp`/`.prproj`/`.psd`/`.aep` to project folders. Quarantine 0-byte files immediately.
- **Capture Timestamps:** Derive `shoot_id` strictly from EXIF / `.SRT` `capture_utc`. **Never fall back to file `mtime`** — hold missing-timestamp items in `ids.review_queue`.
- **Nightly Catalog Backup:** Zip `.lrcat` + SHA-256 sidecar (excluding `*.lrdata` caches) into `C_CopyBackups/lightroom/` and Disaster B.

### SOP-05: Privacy, Public Release & Client Delivery
- **Rule:** **`WEBID` is internal-only** — never expose on public URLs, `xmp:Identifier` of public exports, or client delivery filenames.
- **Public Gate:** `live_on_site = true` requires `kevin_approved = true`, `qc_status = 'pass'`, `privacy_flags IS NULL`, stripped GPS/serials/MACs/addresses, unified rendition suffix (`_1920w`, `_1080p`, `_thumb`, `_proof`), and valid `r2_key`.
- **Client Gate:** Use `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}` (5-digit seq pad, 30-day default signed link expiry).

### SOP-06: OPRA Isolation & Sensitive Records
- **Rule:** Store OPRA data in the isolated `opra.*` schema / `R_OPRA/` root — never exposed to `id_reader` or website resolvers. Assign **one `OPR` per received production** (N2 / Dec 11 Option B).
- **Access:** `svc-opra` RW on `R_OPRA`; `svc-rose` retained **with audit logging** per Kevin's Dec 21 decision. Default `cloud_b_allowed = false` on `privileged`, `medical`, `benefits`, and `opra`.
- **Paperless Copies:** Redact or obtain manual approval **before** copying sensitive OPRA documents into Paperless. Track statutory 7-business-day deadlines (plus extensions) with alerts.

### SOP-07: Archives & Historical Containers
- **Rule:** Archive jobs/matters **only when marked done + ≥90 days after completion/delivery** (hosted jobs wait until hosting ends).
- **Sealed Packages:** Build `files/`, `manifest.csv`, `manifest.sha256`, `package.json`. **Never edit a sealed package** — corrections produce a new `ARC` package with `supersedes`.
- **Containers:** Register legacy `.zip`/`.pst`/`.mbox`/`.tar`/`.iso` **unopened**; flag password-protected containers `encrypted` and route to `_review` (never crack).

### SOP-08: Backups, Object Lock & 35-Day Restore Freshness
- **Rule:** Same-box NAS copies (`C_CopyBackups`) and btrfs snapshots are **undo/local protection only**, not backups.
- **Tiers:** Hourly counter/admin dumps (B1) · Nightly Paperless `document_exporter` (B2, `EMPTY_TRASH_DELAY=90`) · Interim 5 TB Cold drive scoped strictly to Priority Tiers 1–4 (B3; upgrade to ≥16–20 TB recommended) · Nightly encrypted Backblaze B2 with **≥60–90 day object lock** (B4B) · Monthly rotated offsite drive (B4A).
- **Restore Testing:** Log `V1` (hash chain every run), `V2` (weekly snapshot), `V3` (monthly `restic check --read-data-subset=5%` + 10-file sample + registry SHA-256), `V4` (yearly off-box drill using vaulted keys). Anything untested >35 days is reported **`UNVERIFIED`**.
- **Post-Restore Rule:** Every restored ID authority starts **`mint_locked = true`** until `reconcile` proves every counter is strictly past `MAX(issued, leased block range_end)`.

### SOP-09: Retention, Deletion Gate & Break-Glass Override
- **Rule:** **Zero permanent archival destruction** until the retention register is in force **and** `roK` + **all 8 approvers** (`Lenny`, `Fin`, `Vera`, `Bob`, `Rex IT`, `Myra`, `Hector`, `Rose`) approve. Any single `no-go` blocks.
- **Register load:** `airfile/deletion.py` reads `config/retention-register.json` (optional configured copy: `A_Archives/_admin/retention/retention-register.json`) and refuses disposal unless the file SHA-256 matches the pin in `deletion.py` / `config/retention-register.pin.json`. A register supplied on the request is ignored. Draft `1.0-draft.7` keeps every class `disposable: false`, so every deletion is refused until an approved register flips eligible classes.
- **Per-record dates:** each manifest item needs `record_class` and `trigger_date`. `retain_until` is `trigger_date` plus the class `hold_years` or `hold_days`. Where a clock runs from the end of appeals, the default is 7 years after appeals end unless otherwise specified; that 7-year period is the class hold, with no extra 1-year buffer. String holds, `hold_years: null` with no `hold_days`, legal hold, and `permanent_for` subsets refuse deletion. Eligible only when today is after `retain_until`.
- **Litigation metadata:** `document_type`, `keep_forever`, obsolete marks, and source links come from `retention_record_meta`, looked up by path and SHA-256. Missing metadata, a request that disagrees with the store, or a class mismatch refuses deletion. Complaints, answers, pleadings, and Kevin-designated files stay permanent. Known non-permanent types are provisionally `correspondence`, `discovery`, `exhibit`, `invoice`, and `other_non_pleading`. `litigation_repository` is permanent unless Kevin marks the item obsolete or outdated; then `retain_until` is the stored mark date plus 4 years, and the item is only queued. Marks require bamadmin interactive session; `marked_by` is Kevin and `marked_date` comes from the system clock. Stored `keep_forever` or `legal_hold` refuses deletion for every class. No ingest path populates `retention_record_meta` yet; inserts cannot rewrite class, type, source, or hold except turning `legal_hold` on. The HTTP desk cannot mark or unmark.
- **Approval tier:** taken from the register class, not from the request `kind`. Scratch-tier deletion is refused when the path overlaps a non-scratch class.
- **Routine Scratch Cleanup:** Permitted after verified copy promotion + backup SHA-256 + recent readback (`ids.restore_verification`). *(Intentional hardening: `airfile/deletion.py` enforces **file-by-file** SHA-256 verification, which is stricter than pack-level readback.)* Scratch cleanup is never automatic.
- **Break-Glass Override:** Target policy is human **`bamadmin`** interactive session only (never routine login, never HTTP desk, never bots/service accounts), 3 exact warnings acknowledged in order, exact manifest-bound `BREAK-GLASS <manifest_sha256>` confirmation, logged immutably to `ids.deletion_audit`. *(Aligned: `airfile/deletion.py` sets `HUMAN_ADMIN = "bamadmin"`.)* Break-glass cannot bypass retention or legal hold.

### SOP-10: Access & Security Hygiene *(bamnas hardening deferred until project completion)*
Kevin's Dec 29, 2026 ruling keeps bamnas hardening deferred until the project is complete, consistent with Decision 16. The items below remain the deferred to-do list. They are not a go-live or ingest blocker.
- 2FA enabled on `bamadmin`, `KevinBaron`, GitHub, Neon, Backblaze B2, and Cloudflare.
- Shared `rokbot` admin account split into named accounts (`rex`, `rok`).
- `UGREENlink` hardened (UPnP/WebDAV/FTPS/NFS off unless named job requires); Tailscale preferred for daily admin.
- Secrets live in OS/password vault or runtime env — **never** in git, Obsidian, chat, or writable NAS shares.

---

## Part B — Unintended Consequences & Mitigations

| # | Unintended Consequence | Why It Happens | Concrete Mitigation |
| :-: | :--- | :--- | :--- |
| 1 | **Silent `shoot_id` corruption from copy dates** | Cloud sync / Finder copies reset `mtime`, producing wrong `DDY##` codes | Forbid `mtime` fallback; store `capture_utc` + `time_source`; hold unknown dates in `review_queue` (`RULES.md` fixed in this PR). |
| 2 | **Permanent Paperless V02 scan failures** | Paperless enforces DB `UNIQUE` on `archive_serial_number`, including Trash | API-first `svc-records` sends ASN on V01 only; V02+ uses `parent_asn` custom field + Document Link. |
| 3 | **Metadata & OCR wipe when Trash empties** | `PAPERLESS_EMPTY_TRASH_DIR` preserves *only* original files, not DB rows/OCR | `EMPTY_TRASH_DELAY=90` + nightly `document_exporter` + B2 ≥60–90d object lock. |
| 4 | **`G_OriginalMedia` hash rot from Lightroom XMP** | `"Auto write XMP"` edits files or fails on read-only SMB | Disable auto-XMP; mount `G_OriginalMedia` read-only; export versioned XMP snapshots to `M_Medialibrary/` (`ids.sidecar`). |
| 5 | **Duplicate `K_Personal` storage bloat** | Paperless copies ingested files into `MEDIA_ROOT` | Index non-document/personal media in `biz.item` only; never point Paperless at `K_Personal` broadly. |
| 6 | **Split-brain IDs during WAN blip or failover** | Two nodes racing to mint without fencing | `sync.writer_lease` (`fencing_epoch`) rejects stale writer; offline LAN minting uses disjoint `sync.sequence_block` ranges. |
| 7 | **Silent ransomware / corruption expiring out of lock** | 30-day object lock is *shorter* than the 35-day restore-test window | Minimum **60–90 day** B2 object lock (fixes the v0.9 30-day gap). |
| 8 | **Broken `TT-ID` sorting after item #259,999** | 20-char `TTA00001` sorts *before* 19-char `TTZ9999` under ASCII | **Resolved (Decision 1A):** Fixed 5-digit `TT{L}{NNNNN}` (20 chars, `2,599,999` cap, zero rollover). |
| 9 | **Accidental privacy/client leak via `WEBID` or GPS** | Public exports carrying internal IDs or raw drone EXIF | Unified `PPID` filenames on web, `CLIENT5` on deliveries, hard leak guards refusing `W-`/GPS/serials/MACs in public manifests. |
| 10 | **Approval-gate paralysis on routine temp files** | Treating scratch/inbox cleanup like permanent archival destruction | Limit 8-approver gate strictly to **permanent archival destruction**; routine promoted scratch clears on automated verification. |

---

## Part C — Third-Party Software Impact Matrix (Assisted vs. Hindered)

| Software / System | How System **Assists** It | How System Could **Hinder** It | Mitigation / Best Practice |
| :--- | :--- | :--- | :--- |
| **Adobe Lightroom Classic** | Fast keyboard triage (`P`/`X`/colors) feeds pipeline directly; preserves `YYYY/YY-MM/YY-MM-DD/` layout; nightly `.lrcat` zip backup | Auto-XMP writes fail on read-only SMB; DNG conversion alters SHA-256; catalog cannot live on SMB | Turn auto-XMP off; keep `.lrcat` on local SSD; use Publish Service JSON manifest for `V###` lineage. |
| **Premiere Pro / DaVinci Resolve / Photoshop** | `.drp`/`.prproj`/`.psd`/`.cube` routed cleanly to project folders instead of polluting media review queue | Large active project scratch files slow NAS SMB; moving linked media breaks timelines | Check out active edits to local/Vol 1 `W_WorkDir/<CKO>_<job>/`; keep `G_OriginalMedia` paths frozen. |
| **WebODM / Photogrammetry** | 300–1,500 frames grouped via `mission_set_id` (bypasses legacy 600-cap & per-frame QC); final GeoTIFF gets `M` role | Huge temp meshes can fill VM disk if run on small root volume | Dedicated scratch disk on HP Proxmox VM 104; promote only source frames + sealed outputs. |
| **Paperless-ngx (+ Tika / Gotenberg)** | Clean pre-deduped API uploads, pre-assigned ASNs, structured Custom Fields, nightly exports | Direct SMB `consume/` drops miss `inotify` & bypass `D0–D2`; V02 ASN crashes; v2.x MD5 breaks SHA-256 joins; `.docx`/`.xlsx`/`.eml`/`.msg` fail without Tika/Gotenberg | API-first `svc-records`, `POLLING_INTERVAL=30`, Tika+Gotenberg sidecars, verify SHA-256 migration, never `"Merge as versions"`. |
| **Canon DR-C225 Scanner** | Pre-printed Code-39 `ASN` labels automate family binding & V02 versioning | Low-contrast / skewed barcodes misread and halt intake | Contrast trial before go-live; route unread/multi-ASN scans cleanly to `review_queue`. |
| **Obsidian & Notion** | Deterministic Markdown/JSON exports (`media-review/vault/`, `notion-sync-payload.json`) give instant search & human dashboards | Two-way edits in Notion/Obsidian could drift from Postgres master | One-way export from DB → Obsidian/Notion; edits go through `review_queue` / `id_service`. |
| **Cloudflare R2 & CDN** | Clean GPS-stripped `PPID` keys with unified `_1920w`/`_1080p`/`_thumb`/`_proof` maximize cache hit rate | Internal `WEBID`s or mismatched custom suffixes fracture cache & leak internal metadata | Enforce `PPID`-only keys + SigV4 GET SHA-256 readback before marking `publication_records` verified. |
| **Backblaze B2 + `restic`** | AES-256 encrypted incremental backups + ≥60–90d object lock protect against ransomware & bit-rot | `cloud_b_allowed=false` items skipped unless explicitly cleared; keys lost = unrecoverable | 3-copy key custody (vault, sealed paper offsite, root-only runtime); monthly V3 subset check. |
| **UGREEN UGOS / SMB** | Durable RAID 1 Vol 2 + btrfs snapshots + `TimeMachine` share | Encrypted mounts may stay locked after reboot `[U]`; SMB `inotify` unreliable; Windows case-insensitivity clashes | Uppercase IDs, verify reboot mount persistence before HA standby role, never open SQLite over SMB. |
| **macOS / Windows / Linux** | Uppercase ASCII IDs, `/` normalized UTF-8 NFC paths, SQLite local + HTTPS API | Windows reserved chars/path length limits; CRLF vs LF diffs | Enforce safe charset (`0-9A-Z-_.`), UTF-8 LF exports, Python stdlib CLI across all 3 OSes. |
| **Tailscale** | Private encrypted mesh for `id_service`, SSH, RDP, and `OAISYS1` subnet route without public ports | If Tailscale auth expires on a headless box, remote access drops | Keep hardened `UGREENlink` / local LAN fallback; monitor node key expiry settings. |
| **AI Tools (Ollama / Cloud AI / Agents)** | Local VM 103 Ollama keeps private/OPRA/medical docs air-gapped; optional `azure`/`cf-ai-gateway` allowed **only** for public-cleared, GPS-stripped media (`assert_cloud_ai_allowed()`) | Vision model absent (`skip`) leaves alt-text blank; cloud AI leaks sensitive metadata if unguarded | Fail-closed Decision 7A guard (`allow_cloud_public=True`, `sensitivity='public'`, `cloud_b_allowed=True`, `clearance_status='cleared'`, `gps_stripped=True`). |
