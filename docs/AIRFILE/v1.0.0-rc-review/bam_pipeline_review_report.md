# BAM Media Pipeline & Identifier Specification — Comprehensive Engineering Review, Sandboxed Walkthrough & Stress-Test Report

**Reviewed Sources:**
- `Revised AIRFILE Specification (BAM Media Pipeline)` (Draft v0.9 PDF, 22 pages; matches [26 Revised AIRFILE Specification (BAM Media Pipeline).md](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/vault/bam-records-vault/26%20Revised%20AIRFILE%20Specification%20(BAM%20Media%20Pipeline).md))
- Complete `bam-records-vault-v0.9.zip` archive (29 Markdown notes + [22 Identifier Database Design.sql](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/vault/bam-records-vault/22%20Identifier%20Database%20Design.sql))

**Sandboxed Prototype & Test Artifacts (executed in Python 3.15.2 / SQLite 3.53.4):**
- [identifiers.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/identifiers.py) — Reference implementation & validator for all v0.9 identifiers
- [schema_sqlite.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/schema_sqlite.py) — Faithful SQLite mirror of draft SQL v0.8 + v0.9 additions
- [pipeline.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/pipeline.py) — End-to-end sandboxed pipeline (Steps 0–14 / S0–S10)
- [run_stress_tests.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/run_stress_tests.py) & [stress_test_results.json](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/stress_test_results.json) — Real-world fixture runner, v0.8 SQL flaw probes, math/capacity benchmarks
- [test_fixed_schema_and_lightroom.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/test_fixed_schema_and_lightroom.py) — 11/11 passing unit tests proving our proposed **v0.9.1 schema fixes** and Lightroom Classic workflow model

---

## Executive Summary & Readiness Verdict

| Dimension | Verdict | Summary |
| :--- | :--- | :--- |
| **Core Concept & Goals** | **Strong** | Separating immutable originals, SHA-256 content-addressing, lifecycle tracking, website slot indirection, and client-facing IDs directly solves Baron Aerial Media's real traceability needs. |
| **Identifier Design (v0.9)** | **Needs Targeted Fixes** | Too many overlapping ID formats (15+ active/legacy families), weak CRC-32 check digits, `I/L/O/U` collisions, broken `TT-ID` lexicographic sort, overstated entropy, a **misread Dec 11 `location_id` spec**, a **misdescribed `shoot_id` slot formula**, and a hard **9,999 global PPID cap**. |
| **Database Schema (SQL v0.8)** | **FAILS Stress Test** | **8 reproducible integrity/immutability bugs**, missing tables promised by the spec (`pipeline_version`, `client`, `client_delivery`, `writer_lease`, `deletion_audit`, `delivery_member`, `job_queue`), no SQL `GRANT`/`REVOKE`/RLS, **private GPS & OPRA metadata exposed in `ids`**, and no real SQLite offline parity. |
| **Lightroom & Creative Software** | **Critical Blind Spot** | **Zero** design in the vault for Lightroom `.lrcat` catalogs, XMP sidecars, virtual copies, DNG conversion, DJI `.LRF`/`.THM` proxies, AEB brackets, DaVinci Resolve/Premiere projects, LUTs, or photogrammetry outputs. A direct folder-layout conflict (`spec 04` vs Kevin's Lightroom tree) will break existing catalog links. |
| **Security, Backups & Governance** | **High Risk** | `UGREENlink` left ON while 2FA/vaulting are deferred behind a circular go-live trigger; Disaster B object lock (`>=30 days`) is **shorter** than the restore-test cadence (`35 days`); 8-approver unanimous deletion gate guarantees deadlock/override normalization; no DB column enforces privileged/medical/benefits cloud exclusion. |
| **Prototype / Test-Data Readiness** | **YES (Synthetic Sandbox Only) / NO (Real Data or Prod)** | **Ready today** to prototype against **isolated synthetic/test copies** (as demonstrated by our working sandbox). **NOT ready** for real `bamnas` data, live R2/Neon credentials, or production cutover until the P0 blockers in Section 10 are resolved. |

> [!CAUTION]
> **Top Discovery From Live Sandboxing:** Implementing the spec's *pre-pipeline website PPID* flow uncovered a **silent two-stage bug** that paper reviews missed:
> 1. `ids.identifier.sha256` references `ids.content(sha256)` — so minting a precursor PPID with a SHA-256 before pipeline intake fails with a **Foreign Key violation** unless a stub `ids.content` row is inserted first.
> 2. Once that stub row exists in `ids.content`, a naive S2 exact-duplicate check (`EXISTS(ids.content)`) **falsely treats the file's real first arrival as a duplicate and silently skips minting both its `TT-ID` and its `TMP`!**

---

## 1. Identifier System Review & Mathematical Stress Test

### 1.1 Verification of Draft v0.9 Examples & Lengths

All check-character examples and character-length counts in `26` §4.1 and §12 were verified programmatically in Python:
- **Standard CRC-32 mod 26 (hyphens and check removed, `0 = A`):**
  - `W-7KQ2M9XD-I` (12) → `I` ✓ | `DOC-0000001-H` (13) → `H` ✓ | `ARC-2026-00001-K` (16) → `K` ✓ | `CKO-3VJ8T4RP-W` (14) → `W` ✓ | `TMP-A0001-AA-26N18-KQ7P-0N0001N` (31) → `N` ✓
- **TT-ID CRC-32 mod 36 (hyphen and check removed, `0-9A-Z`):**
  - `TT0001A-KK7Q7E3S3E` (18) → `Q` (`7|Q|7` neighbor OK) ✓
  - `TT0001A-KKA3F5KZNW` (18) → `3` (`A|3|F` neighbor OK) ✓
  - Shape example `TT0001A-KK7N3HEAE2` → computed `G` (`7|G|3` OK) ✓
  - **Shape example defect in `26`:164:** `TT0001A-KKA5ZHEAE2` → computed `F`, producing **`A|F|Z` (three consecutive letters)** — which **violates the neighbor rule**! The generator would have rejected it. Draft `26` did not flag this.

### 1.2 Flaw Matrix Across All Identifier Families

| ID Family | Severity | Flaw / Edge Case Found | Empirical Evidence | Recommended Fix |
| :--- | :--- | :--- | :--- | :--- |
| **TT-ID** (`TT{NNNN}{L}-{VVV}{C}{RRRRRR}`) | **HIGH** | **`I/L/O/U` alphabet clash across 3 segments.** `L` uses `A..Z` (includes `I,L,O,U`); `C` uses `mod 36` (`0-9A-Z`, includes `I,L,O,U`); `RRRRRR` uses Crockford (excludes `I,L,O,U`). Standard Crockford normalization (`I/L→1`, `O→0`) **corrupts valid TT-IDs**. | Measured over 5,000 digit-end TT-IDs: **15.82%** emit `I/L/O/U` check chars (theory `4/26 = 15.38%`). | Either drop `I/L/O/U` everywhere (Crockford32 body + weighted Crockford check) or explicitly forbid Crockford input folding on TT-IDs. |
| **TT-ID** | **HIGH** | **Overstated entropy & heavy rejection loop.** `26`:180 claims `32^6 = 1,073,741,824`. The neighbor rule forces `R[0]` to match `VVV[-1]`'s type. | Digit-end `VVV`: **`335,544,320`** (31.25% of claimed), avg **4.41 draws** (max **28** in 5k). Letter-end `VVV`: **`738,197,504`** (68.75% of claimed), avg **5.10 draws** (max **43** in 5k). | Drop the neighbor-type rule (purely cosmetic) — or constrain `R[0]` upfront and document real entropy accurately. |
| **TT-ID** | **HIGH** | **Broken lexicographic sort.** Putting `NNNN` before `L` interleaves all 26 letters inside each 4-digit bucket. | Actual sequence `[TT0001A, TT9999A, TT0000B, TT9999B, TT0000C, TT0000Z, TT9999Z]` sorts as **`[TT0000B, TT0000C, TT0000Z, TT0001A, TT9999A, TT9999B, TT9999Z]`**. | Either put letter first (`TT{L}{NNNN}` as in v0.8 `21`:184), or mandate numeric sort by `ids.tt_item.seq_val` everywhere and warn users never to sort strings. |
| **TT-ID** | **MEDIUM** | **Asymmetric typo detection & weak CRC-32 mod 26/36 check.** | Empirical (5,000 samples): **CRC-32 mod 26** misses **3.90%** of single-char typos & **4.29%** of adjacent transpositions; **CRC-32 mod 36** misses **2.80%** & **2.86%**; when `VVV` ends in a letter, `C` is forced to `0-9` (only **10 values** = **10%** random collision if only check type matches). **Weighted Mod-37** missed **0 / 5,000 (0.00%)** typos & **0 / 4,855 (0.00%)** transpositions! | Replace CRC-32 mod 26/36 with **ISO 7064 Mod 37,36** (pure `0-9A-Z`) or **weighted Crockford mod-37 / Damm-style check** on v1.0.0 before minting real IDs. |
| **TT-ID** | **MEDIUM** | **Pipeline version (`VVV`) capacity & ambiguity.** | Verified with `PipelineVersionRegistry`: **32 max majors lifetime**, **32 max patches per minor**, and **32 minors/major** under strict unique-left rule (1,024 total/major only under loose pair-unique rule). | Stop encoding mutable release topology inside immutable item IDs! Use a simple **opaque 3-char Crockford key** (32,768 unique releases) mapped to SemVer in `ids.pipeline_version`. |
| **TT-ID** | **MEDIUM** | **Hard `9999Z` ceiling (259,999 items) & no overflow plan.** | Drone timelapses, photogrammetry (300–1,000 frames/flight), and multi-year archives can exhaust 260k items fast (especially if re-edits/recompresses mint new TT-IDs!). | Reserve a clear transition rule now (e.g., 2-letter prefix `AA0000`–`ZZ9999` or 5-digit `00001A`–`99999Z`, or switch to `TT` + ULID/random Crockford without tight counter). |
| **TT-ID** | **MEDIUM** | **"Unique 18-char length" claim is FALSE.** | `TT0001A-KK7Q7E3S3E` = 18 chars; **`W-7KQ2M9XD-I_1920w`**, `_1080p`, `_proof`, `_thumb` are ALL **18 chars** (no ext). Similarly: `DOC`/`ORQ` = 13; `OPR`/`K7Q2M-M3P8_0001` = 15; `ARC`/`K7Q2M-M3P8_00001` = 16; `PPID`/`K7Q2M-HAINLST-M3P8_0001` = 23–24. | Never rely on string length to identify ID families; route strictly by **prefix regex**. |
| **WEBID / DOCID / ARC / CKO / TMP** | **MEDIUM** | **CRC-32 mod 26 emits `I, L, O, U` on Crockford IDs.** Even the spec's own hero example **`W-7KQ2M9XD-I`** ends in `I`! | Over 10,000 random WEBIDs: **15.24%** end in `I`, `L`, `O`, or `U` (theory `15.38%`). | Switch check character alphabet to exclude `I, L, O, U` (or document that the trailing `-C` check letter is excluded from Crockford `I/L/O/U` folding). |
| **TMP** | **HIGH** | **Case-sensitive CRC-32 + Windows/SMB case collision + undefined month map + rigid 5–600 batch window.** | `A0001` vs `a0001` collide on SMB/macOS/Windows; uppercasing breaks CRC-32; `26` §4.5 only shows `26N18` (`N` = Nov) with no 12-month table; sandbox hit **both** `TMP_BATCH_UNDER_5` (urgent 2- and 3-file shoots) and `TMP_BATCH_OVER_600` (650-photo mapping mission split across `A0001`/`A0002`). Check letter is inserted *after 1st digit* (`0N0001N`), looking like a sequence letter. | **Simplify or retire TMP in favor of TT-ID.** Maintaining *two* pre-master tracking IDs (`TT-ID` AND `TMP`) doubles complexity with almost no added value once `TT-ID` exists. If kept: document all 12 month letters, drop lowercase batches, and put check char at the end. |
| **Website PPID** (`PP-{PROJ}-{LOC}-{SHOOT}-{ROLE}{SEQ}...`) | **CRITICAL** | **Global 4-digit `SEQ` ceiling = 9,999 items total.** | OneDrive *alone* already has `4,293` listed + `3,708` unlisted website assets ≈ **8,001 items** (`12`:24) — ~80% of lifetime capacity *before* checking iCloud, local PC, Mac, or any 2027 shoot! | Expand `SEQ` to **5 or 6 digits** (`00001`–`999999`), or scope `SEQ` per `{PROJECT}` (or `{SHOOT}`). |
| **Website PPID** | **HIGH** | **Misread Dec 11 `location_id` spec (`4Kp2` vs `4K2P`).** | `02`:227 literally lists `#Aa#` (matching `4Kp2`!), yet `02`:230 and `25`:243 falsely claimed `4Kp2` violated the pattern — causing Kevin to approve `4K2P` and silently shrinking uppercase capacity from **202,800** (`#AA#`, `#A#A`, `A#A#`) to **135,200** (`#A#A`, `A#A#`). | Confirm actual generator code (not on box, `[U]`), fix `02`/`25` wording, and explicitly decide whether `#AA#` is kept or dropped. |
| **Website PPID** | **HIGH** | **`shoot_id` misdescribed as "4-hour blocks" + visit overflow + 10-year leap-shifted collisions.** | Formula is `hour * 4 + visit (0..3)` — **1-hour blocks** (max 4 visits/hour), NOT 4-hour blocks! Empirically verified: **visit 4 at 9:00 = `NG640` == visit 0 at 10:00 (`NG640`)**; **visit 4 at 23:00 = `NG696`** (invalid hour 24!); **Jan 15, 2026 = Jan 15, 2036 = `AO636`**; **Dec 11, 2026 = Dec 10, 2036 = `NG636`** (leap-shifted cross-decade collision!). Timezone/DST fall-back (two 1:00 AM hours) unspecified. | Use a **2-digit year** (`YY`) or explicit date+sequence (`261211-01`) inside `SHOOT` — or keep opaque `shoot_code` backed by a DB `capture_utc` + `tz_offset` column and add visit overflow handling. Fix `"4-hour blocks"` wording everywhere. |
| **Website PPID** | **MEDIUM** | **`ROLE` `B/A` literal slash ambiguity & rendition suffix drift.** | `26`:251 writes `B/A before/after` (looks like literal slash, illegal in paths/R2!). Derivatives use `_1920w`/`_1080p` (`26`:235) while PPIDs use `_w1440`/`_v1080` (`19`:80, `02`:262). | Write `B = before, A = after` explicitly; unify rendition suffixes (`_1920w` or `_w1920`) across BOTH `WEBID` and `PPID`. |
| **Client Delivery ID** | **MEDIUM** | **Prefix order contradiction, unprefixed `CLIENT5`, no check char, ambiguous `DELIV4` scope.** | `26`:294 notes *"See open items"* (omitted from §17!). `CLIENT5` (`K7Q2M`) has no prefix so it looks identical to 5-char `PROJECT` (`OAK41`). `DELIV4` uniqueness scope (global vs per-client) and small-vs-large threshold (4 vs 5 digits) are unspecified. | Confirm `{CLIENT5}-{JOB}-{DELIV4}_{SEQ}.{ext}`, make `DELIV4` unique *per client* (or globally unique), enforce 5-digit seq pad by default (eliminates threshold ambiguity), and document the `JOB` code list. |
| **WEBID Exposure** | **MEDIUM** | **Direct policy contradiction between public site and client delivery.** | `02`:343 says `WEBID` is *"Allowed in published filenames"*, while `14`:72 and `26`:237 forbid showing `WEBID` in client delivery filenames. If the site serves `W-..._1920w.webp`, clients can trivially view it in DevTools. | Decide cleanly: **website uses `PPID` filenames only** (no `WEBID` exposed publicly either), keeping `WEBID` strictly internal — matching Kevin's privacy instinct. |
| **PR #17 Retired Example** | **LOW** | **Doc typo in `02`:214.** | `PP-AA-0000-261211-PHO0001-3UO5` uses a **4-char tail** (`3UO5`) while the format spec says `<TAIL6>`. | Fix example/note when archiving PR #17 into `expired`. |

### 1.3 Does the Identifier Count Serve Kevin's Needs?
Right now the system tracks **~15 active/semi-active identifier families** (`IntakeTag`, `run_id`, `content_id`, `plan_id`, `TT-ID`, `TMP`, `WEBID`, `Derivative`, `IVID`, `PPID`, `job_id`, `Delivery set`, `Client code`, `Client delivery ID`, `CKO`, `ARC`, plus records-side `DOCID`, `ASN`, `ORQ`, `OPR`, plus legacy `PR #17`, `AIR compiled_id/temp_id/copy_id/keyframe_id`, and November `TP...`).
- **Real feasibility judgment:** Every *individual* ID solves a sensible problem, **but having `TT-ID` AND `TMP` AND `PPID` AND `WEBID` AND `AIR compiled_id` AND `PR #17` in flight simultaneously is cognitive and operational overload for a small team.**
- **Simplification recommendation:** Consolidate to **6 core media IDs**:
  1. `content_id` (SHA-256) + `IntakeTag` (UUIDv7) — invisible internal DB keys
  2. `TT-ID` — **single permanent internal asset ID** (absorbing `TMP`'s role, eliminating `TMP` entirely for new media!)
  3. `WEBID` — **optional** finished-master flag (or keep `WEBID` strictly for published/mastered items; link derivatives & IVIDs directly to `WEBID` or `TT-ID`)
  4. `PPID` — website slot alias (with 6-digit seq and unified rendition suffix)
  5. `CLIENT5-...` — client-facing delivery filename
  6. `ARC` / `CKO` — archive package & check-out handle

---

## 2. Real-World Sandboxed Walkthrough & Empirical Results

We built and executed a faithful Python 3.15 + SQLite 3.53.4 sandbox implementing Steps 0–14 (`S0`–`S10`) against synthetic Baron Aerial Media fixtures mirroring real shoots (runs logged in [stress_test_results.json](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/stress_test_results.json)):

### 2.1 Synthetic Real-World Fixtures Executed
1. **Hainesport Real-Estate Shoot (`sd-card`, 16 files):**
   - `REHP_DJI_0001.JPG` + `.DNG` + Lightroom `.xmp` sidecar
   - `REHP_DJI_0002.DNG` + double-extension `.DNG.xmp` (Photoshop/Darktable/some LR setups)
   - `REHP_DJI_0010.MP4` + `.SRT` telemetry + `.LRF` low-res proxy + `.THM` thumb
   - Exact byte duplicate renamed (`REHP_hero_copy_renamed.JPG`)
   - Lightroom edited export (`REHP_DJI_0001-Edit.JPG` → later confirmed `V001`)
   - Recompressed OneDrive copy (`REHP_DJI_0001_onedrive.JPG` → later confirmed `D001`)
   - **0-byte corrupted raw transfer** (`REHP_DJI_0099_corrupt.DNG`)
   - DaVinci Resolve project (`hainesport_edit.drp`) + 3D LUT (`DJI_DLogM_Rec709.cube`)
   - Unicode NFD filename with spaces (`REHP_Café Exterior 1.JPG`)
2. **East Orange Gov/Commercial Shoot (`onedrive`, precursor PPID flow):**
   - Myra mints `PP-EOHL-K4P2-NG636-V0001` for `home.hero.1` **before** the pipeline runs, linked later by SHA-256 to `W-42D7S0MF-C` (+ 3 derivatives + 8 default IVIDs `00,03,04,07,09,20,25,29`)
   - `EOGOV_still_nogps.JPG` (missing GPS)
3. **Urgent 3-file real-estate turnaround** (`<5` TMP batch minimum)
4. **650-frame construction-progress mapping flight** (`>600` TMP batch maximum)
5. **Client delivery** (`M0R2R-HAINLST-2ZW1-S02_0001.mp4`, 30-day expiry, crosswalk alias → `WEBID`) + `ARC-2026-00001-K` + `CKO-R6EBBBJT-O`

### 2.2 Measured Sandbox Metrics

| Test / Scenario | Result | Takeaway |
| :--- | :--- | :--- |
| Step 0 Inventory (Gate 1, 16 files) | **0 IDs minted** | Clean read-only baseline ✓ |
| Hainesport run (`S1`–`S3`) | 16 intake, 8 unique media, 1 exact dup, **1 zero-byte corrupt**, 5 sidecars linked, **2 unrecognized** (`.cube`, `.drp`), **134.4 ms** | Non-media creative files (`.drp`, `.cube`) fall into review queue as unrecognized! |
| East Orange precursor link | `PP-EOHL-K4P2-NG636-V0001` → `W-42D7S0MF-C` (2 lookup hits: `current` + `alias`) | Works **only after** fixing the precursor-stub S2 duplicate bug! |
| Urgent batch (3 files) | Flagged `TMP_BATCH_UNDER_5` | 24-hour wait stalls urgent same-day real-estate deliveries unless override flag exists |
| Mapping flight (650 files) | Auto-chunked into `A0001` (600) + `A0002` (50), **4,541.8 ms** | Photogrammetry flights routinely hit 300–1,500 frames; chunking must be automatic |
| Audit hash chain (`1,348` rows) | **`audit_chain_intact: true`** (app-layer) | Required custom app code — v0.8 SQL has **no trigger** computing `prev_hash`/`row_hash`! |
| 5,000 TT-IDs (digit-end `KK7`) | **128.8 ms**, avg **4.41 draws**, max **28**, **`15.82%` `I/L/O/U`** | Fast CPU-wise, noisy/confusable check chars |
| 5,000 TT-IDs (letter-end `KKA`) | **153.8 ms**, avg **5.10 draws**, max **43**, **`0.00%` `I/L/O/U`** | Zero `I/L/O/U`, but weak 10-digit check entropy |
| Fixed v0.9.1 unit suite | **11 / 11 tests PASS** (`0.033s`) | Every reproduced v0.8 SQL defect is cleanly blocked by our proposed fixes |

### 2.3 All 7 Runtime Blockers Encountered During Implementation (and Workarounds Applied)

1. **`PPID_PRECURSOR_CONTENT_FK` (Step 12, Pre-pipeline):** Minting a precursor PPID with a SHA-256 fails `FOREIGN KEY (sha256) REFERENCES ids.content(sha256)` before intake populates `ids.content`. *Workaround:* Insert an `ids.content` stub (`bytes=NULL`, `is_precursor=1`).
2. **`PRECURSOR_POISONS_EXACT_DUP_CHECK` (S2):** That stub row causes a naive S2 `EXISTS(ids.content)` check to falsely skip minting `TT-ID` and `TMP` on the real first arrival! *Workaround:* Check `EXISTS(ids.identifier WHERE family IN ('TT','TMP'))` and backfill `bytes`/`mime_type`.
3. **`ZERO_BYTE_CONTENT` (S2):** `REHP_DJI_0099_corrupt.DNG` (0 bytes, `e3b0c44298fc...`) passes v0.8 SQL with no error and would permanently deduplicate every future 0-byte corrupt upload against it! *Workaround:* Flag to `review_queue` in v0.8; enforce `bytes > 0` in v0.9.1.
4. **`SIDECAR_FK_MISMATCH` (S3):** Spec says sidecars get **NO** TMP/TT-ID and link via `companion_of`, yet `ids.link.from_uid` has a strict FK to `ids.identifier(id_uid)`. *Workaround:* Created provisional `SC-<sha12>` wrapper row; real schema needs a dedicated `ids.sidecar` table (implemented in v0.9.1).
5. **`TMP_BATCH_UNDER_5` (S3):** 2- and 3-file urgent shoots trigger the 24-hour wait. *Workaround:* Added sandbox bypass; production needs `--flush` / urgent override.
6. **`TMP_BATCH_OVER_600` (S3):** 650-file mapping mission exceeds max batch 600 (`>676` overflows `AA..ZZ`). *Workaround:* Auto-chunk into sub-batches of 600.
7. **`LIGHTROOM_XMP_SHA_MUTATION` (Workflow):** Editing exposure/rating in Lightroom modifies `DJI_0001.xmp`, changing its SHA-256. Storing sidecars in write-once `G_OriginalMedia` either breaks Lightroom or violates write-once custody!

---

## 3. Database Schema Audit (`22 Identifier Database Design.sql` v0.8)

### 3.1 8 Reproducible SQL Bugs Caught in Live Testing

All 8 defects were **live-reproduced** on the v0.8 schema ([run_stress_tests.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/run_stress_tests.py)) and verified **fixed** in our v0.9.1 suite ([test_fixed_schema_and_lightroom.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/test_fixed_schema_and_lightroom.py)):

1. **`ids.website_ppid` NULL-uniqueness bug (line 140):** `UNIQUE (seq, frame_no, clip_no, rendition)` lacks `NULLS NOT DISTINCT`. In PostgreSQL (and SQLite!), two base stills with `seq=55` and `NULL` frame/clip/rendition are treated as *distinct* — **silently allowing duplicate PPIDs with the same `seq`!**
2. **`ids.alias` ambiguous resolution (line 107):** `UNIQUE (alias_family, alias_norm, target_uid)` allows one alias string to resolve to **two different `target_uid`s**.
3. **`ids.link` missing `BEFORE UPDATE` trigger (line 342):** Append-only violated — `UPDATE ids_link SET rel='tampered_rel'` succeeded silently!
4. **`ids.identifier` missing `BEFORE UPDATE` immutability trigger (line 344):** `DELETE` is blocked, but `UPDATE` silently mutated `id_value`!
5. **`ids.derivative` missing `UNIQUE (parent_uid, rendition)` (lines 185–191):** Allowed two `1920w` derivative rows for the same `WEBID`.
6. **`ids.place` self-merge & invalid status (lines 278–289):** Allowed `status='active'` with `merged_into = loc_code` (self-cycle!).
7. **`ids.tt_item` unconstrained `D/V` labels (lines 160–170):** Accepted `relation_label='V000'` with `relation_status='none'` and `family_root_uid=NULL`. Missing `UNIQUE (family_root_uid, relation_label)` and missing branching `parent_tt_uid` for multi-hop edit trees.
8. **`ids.content.bytes` nullable (line 48):** Accepts `NULL` bytes and `0`-byte corrupted uploads.

### 3.2 Additional Schema, Isolation & Mirroring Gaps
- **Missing promised tables:** `sync.writer_lease`, `sync.job_queue`, `ids.deletion_audit`, `ids.delivery_member`, `ids.cutover_inventory`, `ids.pipeline_version`, `ids.client`, `ids.client_delivery`, `ids.sidecar`, and backup/restore-verification tables.
- **Unenforced publishing gate:** `ids.website_ppid` allows `live_on_site = true` even when `kevin_approved = false`, `qc_status = 'fail'`, `privacy_flags IS NOT NULL`, or `r2_key IS NULL`.
- **Missing `TRUNCATE` triggers & zero SQL `GRANT`/`REVOKE`/RLS:** Roles (`id_service`, `id_reader`, `myra_owner`, `opra_reader`) are **comments only** (lines 11–16).
- **Subtype FK cross-contamination:** A single `id_uid` can legally be both a `DOCID` and a `website_ppid` simultaneously because FKs omit `(id_uid, family)`.
- **Concurrency race condition in `sync.sequence_block` (lines 381–391):** Trigger `check_block_overlap()` under default Postgres `READ COMMITTED` allows two concurrent offline-block leases to allocate overlapping ranges! Needs `EXCLUDE USING gist (counter_name WITH =, int8range(range_start, range_end, '[]') WITH &&)`.
- **`ids.lookup` view hides retired aliases (line 423):** Projects `i.status` instead of `a.status`, showing retired aliases as `active`.
- **`ids.review_queue` cannot support Doc `24`:** Missing `'corrected'` state, `decision_reason`, `proposed_*`/`corrected_*` columns, and `batch_group_id`.
- **Privacy / OPRA leakage inside `ids`:** `ids.place` exposes `label_private`, `center_lat`, and `center_lon` to `id_reader`, and `ids.opra_request` / `ids.opra_production` expose OPRA existence/statuses inside `ids`.
- **No `environment` / `training` column on `ids.identifier`:** Training IDs mix into production lookup, content, alias, and website tables!
- **Dual-location OPRA contradiction:** `05` specifies separate `R_OPRA/_admin/opra.sqlite`, whereas `22` puts `opra.production_detail` inside the shared Neon Postgres DB with an FK into `ids.opra_production`.
- **Postgres 19 typo in `22` §5:** Claims Neon runs `"Postgres 19"` (non-existent production release in 2026); verify the actual engine version before writing migrations!
- **SQLite offline mirror gaps (10 documented):** SQLite has no schemas (forcing `ids_*` prefixes or multi-DB ATTACH that breaks cross-DB FKs), no persistent regex `~` operator, no `timestamptz`, no DB-level RBAC/GRANTs, no `EXCLUDE USING gist`, no `NULLS NOT DISTINCT`, and no `jsonb` validation.

---

## 4. Lightroom Classic & Broader Creative Software Integration

**Finding:** A full-vault scan across all 29 Markdown files found **zero mentions** of `XMP`, `Photoshop`, `Premiere`, `DaVinci Resolve`, `Pixieset`, `DroneDeploy`, `WebODM`, `ODM`, `Immich`, `Nextcloud`, `Syncthing`, or video proxies. `Lightroom` appears only as a passive reader of `G_OriginalMedia` (`12` notes: *"Mac offline, Lightroom catalogs not checked"*).

### 4.1 Five Concrete Friction Points Between This Pipeline & Lightroom Classic

1. **Direct Folder-Layout Conflict (`spec 04` vs Kevin's Lightroom Tree):**
   - `04`:33 proposes `G_OriginalMedia/{BAM or PER}/YYYY/YYYY-MM-DD_{job-or-event}/`.
   - `26`:360 notes Kevin believes Lightroom reads `G_OriginalMedia/YYYY/YY-MM/YY-MM-DD/`.
   - **Impact:** Promoting new shoots into `BAM/YYYY/...` fragments the catalog; moving existing folders **breaks every reference** in Kevin's `.lrcat` catalog.
   - **Fix:** Run the approved read-only `bamnas` + `.lrcat` check **first**. Keep Lightroom's existing date-folder structure untouched inside `G_OriginalMedia` (originals stay immutable by path *and* name); store `BAM`/`PER`/`job_id` classification as **database tags + Lightroom Collections / Smart Collections**, not directory splits!
2. **XMP Sidecar Mutation Breaks Write-Once Custody & SHA-256:**
   - Lightroom writes edits, star ratings, color labels, pick/reject flags, GPS edits, and keywords directly into `.xmp` sidecars (or rewrites DNG metadata headers if "Automatically write changes into XMP" is enabled!).
   - **Impact:** If `G_OriginalMedia` is truly write-once / read-only over SMB, **Lightroom Classic fails to save XMP edits**. If writable, every tweak mutates SHA-256 and breaks custody verification!
   - **Fix:** Keep `G_OriginalMedia` **read-only SMB** for Lightroom. Configure Lightroom with **"Automatically write changes into XMP" OFF** — store all edits inside the local `.lrcat` catalog (backed up nightly to `C_CopyBackups` + B2!) and export **versioned XMP snapshots** (`ids.sidecar`, `revision_no = 1, 2, ...`) into `M_Medialibrary/<job_id>/xmp/` only at milestone exports!
3. **DNG Conversion & Smart Previews:**
   - Converting camera RAW/DNG to Lossy DNG or embedding fast-load data **changes file SHA-256**, producing a brand-new `content_id` and `TT-ID`.
   - **Fix:** Never overwrite originals with converted DNGs. Track Lightroom Smart Previews (`.lrdata`) as rebuildable local cache (excluded from pipeline intake & B2).
4. **Virtual Copies, Stacks & Branching Edit Lineage:**
   - A single drone DNG routinely produces 3–5 Lightroom Virtual Copies (e.g., 16:9 website hero, 9:16 social reel, high-contrast inspection crop, client proof). A flat `family_root_uid` loses which edit derived from which.
   - **Fix:** Add `parent_tt_uid` to `ids.tt_item` (implemented in our v0.9.1 schema) so branching edits form a true DAG.
5. **Two-Way Metadata Sync (Make Lightroom *Feed* the Pipeline!):**
   - Instead of forcing Kevin to review thousands of items in a separate web console, use **Lightroom Classic's native triage UI** via a lightweight Publish Service / Metadata Plugin:
     - **Pick (`P`) / Reject (`X`)** → `qc_status` (`pass` / `fail`)
     - **Color Labels** (e.g., Green = website candidate, Blue = client deliverable, Red = privacy hold, Yellow = personal/PER)
     - **Custom XMP/IPTC fields:** `xmp:Identifier` / `iptc:JobIdentifier` / `dc:Source` carry `TT-ID`, `PPID`, and `job_id` into exported JPG/TIFF/WebP metadata (with GPS/serials **stripped** on public exports!).
     - **Publish Services:** One-click publish directly drops finished exports into `N_MediaPipeliNe/01-inbox/current/lightroom-export/` with a JSON sidecar manifest linking every export back to its parent `TT-ID` (`V001` **automatically confirmed — no human guessing!**).

### 4.2 Other Creative & Aerial Software Gaps to Close
- **DJI Drone Sidecars:** Add `.LRF` (low-res proxy video), `.THM` (thumbnails), `.SRT` (telemetry/GPS — **critical for `location_id` & `shoot_id` on videos!**), and **AEB 3/5-shot HDR brackets** + **panorama subfolder frames** (`PANO_0001..0035`) to intake rules.
- **NLE & Design Projects:** Explicitly exclude or route `.drp` (DaVinci Resolve), `.prproj` (Premiere), `.fcpxml`, `.aep`, `.psd`/`.psb`, and `.cube` LUTs to `W_WorkDir/` / `M_Medialibrary/<job_id>/projects/` instead of dumping them into the media review queue as unrecognized files!
- **Photogrammetry / Mapping (DroneDeploy, Pix4D, OpenDroneMap/WebODM):** Define a **Mission Set** grouping rule so 300–1,500 nadir/oblique source frames don't pollute human QC queues or burn website PPIDs, and link the final GeoTIFF orthomosaic / 3D mesh (`M` role) to its source set ID.
- **Client Delivery Galleries (Pixieset / Frame.io / custom gateway):** Clarify whether client delivery uses the local gateway (port `8777` — external TLS untested) or a hosted SaaS gallery, and define whether downloads preserve `CLIENT5-...` filenames.

---

## 5. Architecture, Security, Backup & Governance Flaws

1. **Dual Authority & Split-Brain HA Risk:** `01`/`09` say `bamid` SQLite **NAS-local only**; `22` flips to **Neon Postgres + Hetzner primary / `bamnas` standby** with *no lease table*, no fencing tokens, no TTL/heartbeat spec, and fragile residential-ISP/encrypted-mount standby on `bamnas`. Worse, `PR #17` (`pp_ids.py`, `mint-ppid`), `opra.sqlite`, and uncommitted `air` patchset create **multiple competing writers**.
2. **Offline Rule-2 Violation:** Two offline devices leasing `sync.sequence_block` ranges that independently ingest the same file (identical SHA-256) **both burn sequence numbers**, violating `"Exact duplicates consume no sequence number"`. Lost/wiped offline devices have no block-reclamation procedure.
3. **Fake "Backup" & Cold-Tier Undersizing:** `C_CopyBackups` is same-chassis RAID-1 only (`vol1` ext4 with *no snapshots* → `vol2` btrfs). A single **5 TB external drive (`B3`)** cannot back up **12.88 TiB** of allocated NAS space. `T_Transfer` has no automated clearance path. **iCloud is unsupported by UGOS Cloud Drives** (99% cloud-only, blank metadata).
4. **Object-Lock vs Restore-Test Window Inversion (`10`):** Disaster B requires `>= 30 days` object lock, while restore tests only flag backups unverified after **`35 days`**. Silent deletion/corruption on days 31–34 expires out of lock before V3 catches it! Raise object lock to **≥ 60–90 days**.
5. **Key-on-NAS & Deferred Hardening Trap (`10`, `17`, `23`):** Keeping `UGREENlink` ON + **no 2FA** + unvaulted creds + shared `rokbot` admin account + AES-256 backup key on the NAS (`mode 0400`) + `"deferred until the pipeline works correctly"` is a **high-risk circular dependency**. Do 2FA, secret vaulting, and splitting `rokbot` **before** connecting cloud credentials or real data.
6. **Deletion Gate Deadlock vs Unbounded Override (`07`, `10`):** Requiring **unanimous approval from 8 named actors** (some unconfirmed, mix of humans/bots) for routine cleanup guarantees deadlock and normalizes Kevin's unilateral override — while leaving unclear whether Kevin's override bypasses the backup SHA-256 / offsite readback gate too! Also clarify `bamadmin` (admin) vs `KevinBaron` (user account currently tied to break-glass!).
7. **`paperless` & `svc-rose` Reversals (`05`, `17`):** Leaving `paperless` RW for all users and `svc-rose` RW on `R_OPRA` collapses least privilege and contradicts `17`'s own OPRA isolation rule. Use a scoped write-only `paperless/consume/` drop folder for Kevin instead.
8. **Disaster B Sensitive-Class Default-On:** Defaulting privileged/medical/benefits records to cloud B encrypted is unsafe while **no `sensitivity` column exists in SQL** to toggle or verify exclusions!
9. **Literal Offsite Readback & Single-Reviewer Bottleneck:** Literal `"every manifest member verified offsite restore readback"` is infeasible at multi-TB scale (replace with pack/repo-level `restic check --read-data-subset` + full hash index). Myra has no backup reviewer, no SLA, and `22` §6.3 collapses separation of duties by letting her mint, review, correct, *and* approve (`kevin_approved`).
10. **Dangerous `mtime` Fallback in Doc `24` Step 4:** Copied/synced files carry copy dates — using `mtime` corrupts `shoot_code` and even/odd-year encoding (`DDY##`/`YDD##`). Replace with **"hold for review / mark `capture_date_unknown`"** instead of silently inventing wrong shoot codes.

---

## 6. Recommendations for All Outstanding Open Project Questions

### 6.1 Items in `26` §17 (13 Listed)

| # | Open Item | Recommended Decision | Rationale |
| :-: | :--- | :--- | :--- |
| 1 | **Client code length & placement** | **Approve 5 uppercase Crockford chars as prefix** (`{CLIENT5}-[{JOB}-]{DELIV4}_{SEQ}.{ext}`), **add a `C` or keep length-5 distinct** (better: `C{5}` or document `CLIENT5-`). | 33.5M codes, immune to company renames; always confirm client-code-first order to eliminate the §4.8 wording ambiguity. |
| 2 | **ASN on V01** | **Approve.** Keep Paperless ASN on `V01` only; `V01` never deleted; later versions link by `doc_id` / `family`. | Standard archival practice; prevents scanner/barcode re-labeling chaos. |
| 3 | **TT-ID check algorithm** | **Do NOT use CRC-32 mod 36.** Upgrade to **ISO 7064 Mod 37,36** (pure `0-9A-Z`, 100% single-char detection) or **Crockford-only check** and drop the neighbor opposite-type rule. | Verified empirically: mod-36 misses 2.80% typos, emits 15.82% `I/L/O/U` on digit-end versions, drops entropy 3×, and wastes 4.4–5.1× draws. |
| 4 | **Pipeline version ID alphabet** | **Approve uppercase Crockford32**, and **drop the SemVer-position coupling** (use opaque 3-char IDs mapped in `ids.pipeline_version`). | Eliminates the 32-major / 32-patch ceiling while preserving 32,768 unique versions. |
| 5 | **Sequence letters `I, L, O, U`** | **Move `L` before `NNNN` (`TT{L}{NNNN}`)** for sorting, and **decide Crockford consistency**: exclude `I, L, O, U` (219,999 still huge) OR document strict no-folding parser. | Avoids `TT0000B < TT0001A` sort confusion and eliminates visual `1/I/l/0/O` misreads. |
| 6 | **After `9999Z`** | **Define now:** rollover to 5 digits (`00001A`–`99999Z` = 2.6M items) via `ids.id_format` v2.0.0, **triggered at 80% warning**. | Zero emergency redesign when photogrammetry/timelapse intake accelerates. |
| 7 | **Training marker for TT-IDs & PPIDs** | **Approve separate DB schema / Neon branch (`training`) + `environment` column on `ids.identifier`** (`prod`/`training`/`test`). | Never mix training rows into prod counters or live lookup tables! |
| 8 | **Hyphen placement reading (`TT omit the hyphan`)** | **Confirm explicitly in writing:** `TT{SEQ}-{VVV}{C}{RRRRRR}` (hyphen omitted after `TT` only). | Removes ambiguity; also confirm whether `-` is excluded from check input. |
| 9 | **Who assigns client codes** | **Approve:** Automated ID service at client intake (`ids.client`), audited, Myra monitors. | Consistent single writer; zero manual collisions. |
| 10 | **Project code list for PPIDs** | **Freeze short canonical table** (`ids.project_code`, 3–5 uppercase letters, no digits except legacy approved like `OAK41`/`RE01`) before minting. | Prevents drifting ad-hoc codes (`EOHL` vs `EOGOV` vs `EASTORAN`). |
| 11 | **Client delivery: proofs & watermarks** | **Mark CLOSED** in §17 (already approved in follow-up item 4). | Removes stale open entry. |
| 12 | **Original media folder layout** | **Execute read-only `bamnas` + `.lrcat` audit immediately** (before S6 promotion). Keep Lightroom's real layout intact! | Prevents breaking live Lightroom catalogs. |
| 13 | **Approved but not done (`mint-ppid`, `RULES.md`, Note `24`, clear old DBs)** | Execute in strict order **after** v0.9.1 schema fixes and dated backup of old DBs. | Avoids minting broken v0.8-shaped rows into production. |

### 6.2 19 Additional Open Items **Omitted** From `26` §17

These items remain genuinely open in `13`, `14`, `19`, `20`, `21`, `25` and **must be tracked in v0.9.1**:
1. Client delivery ID prefix order ambiguity (`26`:294 promised *"See open items"* — missing!) → *Confirm `CLIENT5` first.*
2. Short `JOB` code list (6–10 chars) for client deliveries → *Standardize slug rules.*
3. `DELIV4` uniqueness scope & 4-vs-5-digit threshold → *Use 5-digit seq always; unique `DELIV4` per client.*
4. Time Machine Mac count & SSD sizes (Dec 3) → *Confirm quota before sizing Vol 2.*
5. Backblaze B2 monthly cap & Drive A purchase date (Dec 2) → *Set hard B2 billing alert + ≥60-day object lock.*
6. R2 bucket name (`bam-display` vs `bam-website-media`), prefix, R2 token, Cody privacy OK → *Standardize on one bucket; key objects by `PPID`.*
7. PR #23 draft site resolver missing `qc_status = pass` & `privacy_flags` checks → *Patch before R2 cutover.*
8. Business-wide identifier registry name, format, issuer, DB location (`20`:47) → *Keep strictly separate under `biz` schema.*
9. Dec 15 unclear filename prefixes (`UINS_` vs `UTTINSP`, `REOT_`, east-orange-gov) → *Map as hints only; never IDs.*
10. November per-arrival IDs — whether to re-issue Dec TMP/TT/PPID → *Crosswalk only; re-issue only on active website/client assets.*
11. Finalized document status list (11 vs 20 statuses, Dec 18) → *Lock canonical enum.*
12. `id_service` Postgres writer role approval (`21`:127) → *Approve with real SQL `GRANT`/`REVOKE`.*
13. Security hardening + updating Go-live Gate items **3 & 4** (`23`:17; `26`:480 only named 1 & 2!) → *Pull 2FA & vaulting forward before real data.*
14. Retention register & retention periods (Rose to draft) → *Draft tiered schedule (7yr tax, perm corp, 90d temp, 30d client links).*
15. Unchecked PR #17 stores (`identifier_registry`, JSON exports), undocumented `keyframe_id` & `Receipt ID` formats → *Audit read-only before declaring PR #17 empty.*
16. `myra/ppi/locations.csv` & `shoots.csv` schema updates for Dec 11 codes → *Align with `ids.place`/`ids.shoot`.*
17. Dec 11 `location_id` generator code verification (`#AA#` vs `#A#A`) → *Locate repo code before minting.*
18. `0000A` unused confirmation & hybrid (seq+random) offline issuing rule → *Document explicitly.*
19. `matter_id`/Bates/exhibit (pending Lenny) & formal approval of Draft `26`.

---

## 7. Vault Documentation Drift Beyond `26` §18

`26` §18 only lists 7 conflicts. Our audit found **14 additional stale/contradictory spots** that should be synced (or consolidated into a single versioned spec):
- Frontmatter still reads `version: 0.8` across `00`, `02`, `13`, `14`, `19`, `20`, `Changelog.md`.
- `13 Open Decisions.md` still says `"34 open decisions"` and omits 10:21 AM–1:12 PM answers on Dec 1, 3, 4, 8, 12, 14, 18, 20, 21, N4, N5, N13, N16.
- `14`:40 still claims *"Not found: any recorded Kevin answer..."* right above lines 41–97!
- `21`:184 cites TT-ID capacity `259,974` (off by 25 vs `259,999`) and old `TT-{L}{NNNN}-...` 8-random layout.
- `21`:37–72 and `25`:21/107/125/132 still display superseded recommendations right beside Kevin's answers.
- `00`, `02`, `13`, `19`, `20` still say "Myra only" PPID minter (missing ID service delegation) and `PP-DOC-...` "not stated" (retired at `14`:50).
- `02`:230 & `25`:243 falsely claim `4Kp2` contradicts Dec 11 patterns (`02`:227 includes `#Aa#`).
- `02`:258/266, `19`:39, `26`:250 say `"4-hour blocks"` instead of 1-hour slots × 4.
- `02`:259 & `26`:251 write `B/A` instead of `B, A`.
- `02`:130 / `26`:235 (`_1920w`) vs `02`:262 / `19`:80 (`_w1440`) rendition drift.
- `02`:343 allows `WEBID` in public site filenames vs `14`:72 / `26`:237 forbidding client exposure.
- `08` & `22` still reflect old `G_OriginalMedia/{BAM,PER}/` layout instead of Decision 4 (Lightroom photos/videos + `K_Personal`).
- `07`:34 (`OPRA disposition: Kevin only`) conflicts with `07`:55 (8-approver gate) and `05` (`svc-rose`).
- `26`:480 misses updating Go-live Gate items 3 & 4 per `23`:17.

---

## 8. Recommended Phased Implementation & Automation Plan

```mermaid
flowchart LR
    P0["Phase 0: Spec Freeze v0.9.1 (1-2 days)"] --> P1["Phase 1: Schema v0.9.1 + Unit Tests (3-4 days)"]
    P1 --> P2["Phase 2: Read-Only Gate 1 & Lightroom Audit (2-3 days)"]
    P2 --> P3["Phase 3: Pilot Pipeline + LR Publish Plugin (1-2 weeks)"]
    P3 --> P4["Phase 4: Neon/Hetzner Single-Authority + HA (1 week)"]
    P4 --> P5["Phase 5: Security Hardening, Backups & Go-Live (1 week)"]
```

### Phase 0 — Spec Freeze v0.9.1 (Resolve P0s First)
- Fix `TT-ID` (drop neighbor rule, upgrade check digit to ISO 7064 Mod 37,36 / Crockford-only, decide `L` before `NNNN`, decouple `VVV` from SemVer, consider retiring `TMP`).
- Raise `PPID` `SEQ` to **6 digits** (`000001–999999`); fix `B, A` and `"1-hour slot × 4"`; unify rendition suffix (`_1920w`).
- Add all 19 omitted open items to §17; freeze one canonical `G_OriginalMedia` layout matching Lightroom.
- Pick **one** minting authority (**Neon Postgres + Hetzner `id_service`** running pinned `bamid` logic) and retire duplicate generators (`pp_ids.py`, ad-hoc `mint-ppid`, separate `opra.sqlite`).

### Phase 1 — Schema v0.9.1 & Local CI
- Apply all fixes demonstrated in [test_fixed_schema_and_lightroom.py](file:///C:/Users/kevin/.gemini/antigravity/brain/17105718-c88a-49c9-af29-13d00b6ab2e6/scratch/bam_sandbox/test_fixed_schema_and_lightroom.py) to PostgreSQL (verify actual Neon PG version first!): `NULLS NOT DISTINCT`, `EXCLUDE USING gist` on `sync.sequence_block`, `UPDATE`/`TRUNCATE` immutability triggers, real `GRANT`/`REVOKE` + RLS, `ids.sidecar`, `ids.pipeline_version`, `ids.client`, `ids.client_delivery`, `ids.delivery_member`, `ids.deletion_audit`, `sync.writer_lease` (with `fencing_epoch`), `sync.job_queue`, `ids.place_private`, `environment`, `sensitivity`, and `review_queue` `'corrected'` columns.
- Separate `training` into a dedicated Neon branch/schema — **never** prod tables.
- Implement idempotent HTTP/queue API (`Idempotency-Key: request_id`) + SHA-256 chained audit trigger.

### Phase 2 — Read-Only Audits & Security Pre-Work
- **Do NOT defer** 2FA on all admin accounts, secret vaulting, splitting `rokbot`, and scoping `paperless/consume/` write-only drop box!
- Execute read-only `bamnas` `G_OriginalMedia` layout check + macOS Lightroom `.lrcat` inspection (confirm exact folder structure, sidecar mode, catalog size, Smart Previews).
- Complete Gate 1 read-only inventory across OneDrive (incl. 3,708 unlisted files + personal `BAM Copy of Export\Transfer`), SD cards, and PR #17 DBs. Report iCloud cloud-only hydration gaps explicitly.

### Phase 3 — Pilot Automation & Lightroom Integration
- **Automated intake watcher** (`systemd` timer / Docker worker on Hetzner or `bamnas` agent, replacing brittle cron guesswork):
  1. Watch `01-inbox/current/` for `.ready` marker files (avoids reading partial transfers!).
  2. Stream SHA-256 (`content_id`) → reject 0-byte/truncated files to quarantine queue → check `EXISTS(ids.identifier WHERE family IN ('TT','TMP'))` (**not** `ids.content`!).
  3. Extract EXIF / DJI `.SRT` telemetry via `exiftool`/`ffprobe`; group AEB brackets, panoramas, and mapping missions (`>600` frames).
  4. Route `.drp`/`.prproj`/`.cube`/`.psd` cleanly to project folders instead of media review queue.
  5. **Lightroom Classic Publish Service** writes color labels/picks + parent `TT-ID` JSON manifest → auto-links `V001` exports with zero manual guessing!
  6. Generate stripped WebP derivatives (`exiftool -all=`) + default IVIDs (`00,03,04,07,09,20,25,29`) + PR #23 resolver enforcing `qc_status='pass' AND kevin_approved=true AND privacy_flags IS NULL`.

### Phase 4 — Offline Sync, HA & Monitoring
- Implement fencing-token writer lease (`sync.writer_lease`) with heartbeat/TTL and graceful failover runbook (test simulated Hetzner outage → `bamnas` promotion → recovery without split-brain!).
- Enforce **Disaster B object lock ≥ 60 days**, **35-day restore drill automation** (actual automated restore + SHA-256 readback posted to alert channel), and offline device block expiry/revocation.
- Add Prometheus/healthcheck alerts: counter at 80% (`ppid_seq`, `tt_seq`), stale `CKO > 30d`, failed B2/restore test, `review_queue` backlog SLA, lease flapping, 0-byte quarantine hits.

### Phase 5 — Controlled Go-Live (Canary → Full)
- Canary **one real shoot** (copy-only, originals untouched) end-to-end through delivery, website slot resolve, Lightroom round-trip, and B2 restore verification before unlocking bulk backlog promotion.

---

## 9. Comprehensive Test Suite Matrix (To Build & Run in CI)

| Test Layer | Key Test Cases | Pass Criteria |
| :--- | :--- | :--- |
| **Identifier Unit & Fuzz** | Every ID regex round-trip, check-digit 100% single-char typo & transposition detection, boundary sequences (`0001A`, `9999A`, `0000B`, `9999Z`, `10000Z` overflow), `shoot_id` DST fall-back / leap year / >4 visits per hour / cross-decade | 0% invalid IDs accepted; 100% single-char typo catch; explicit overflow exceptions |
| **Postgres Schema & RBAC** | All 8 v0.8 flaw probes + `TRUNCATE` block + `id_reader` denied `opra.*` & `ids.place_private` + `live_on_site` gate + `environment='training'` excluded from prod views | 100% enforced by DB engine, not app code |
| **Concurrency & Idempotency** | 20 parallel `request_id` retries; 10 parallel `sync.sequence_block` lease requests via `EXCLUDED` GiST; dual-writer fencing-epoch collision | Exactly 1 ID minted per `request_id`; 0 overlapping blocks; stale epoch writer rejected |
| **Pipeline Integration (Real DJI Sample)** | Real DJI `.JPG`/`.DNG`/`.MP4`/`.SRT`/`.LRF`/`.THM`, 5-shot AEB, 35-frame pano, 1,200-frame mapping flight, 0-byte file, partial `.partial` transfer, NFD Unicode, Windows case collision, precursor PPID → real arrival | Originals byte-identical; sidecars linked in `ids.sidecar`; precursor links cleanly without suppressing TT/TMP; derivatives contain zero GPS/serial tags |
| **Lightroom E2E** | Import read-only `G_OriginalMedia` on macOS, edit rating/label/crop, virtual copy export → publish manifest → verify `V001`→`V002` DAG, verify `.xmp` sidecar snapshot revisions, verify zero broken `.lrcat` links | Zero SMB write errors; 0 broken catalog refs; parent SHA unchanged |
| **Website Resolver & Security** | Attempt serving `qc_status='fail'`, unapproved, privacy-flagged, or `training` PPID; verify client delivery filename contains no `WEBID` | HTTP 404/fallback served; 0 leaked internal IDs or GPS tags |
| **Fault Injection & Backup Restore** | Kill worker mid-S2/S6/S8; simulate B2 object-lock delete attempt; restore nightly dump + verify restore lock refuses minting until counters > `MAX(issued)` | Clean resume with 0 orphan/dup IDs; delete blocked by object lock; restore lock engages automatically |
| **Performance & Scale** | 100k synthetic rows in Postgres + 10k offline SQLite sync delta + 1,000-photo intake benchmark | Lookup p95 < 10 ms; sync delta < 30s; zero memory/WAL spikes |

---

## 10. Prioritized Action Checklist (Flagged for Final Sign-Off)

### P0 — Fix **Before** Ingesting Real Data or Minting Any Real ID
- [ ] Fix all **8 v0.8 SQL bugs** + add missing tables (`writer_lease`, `deletion_audit`, `delivery_member`, `pipeline_version`, `client`, `client_delivery`, `sidecar`, `place_private`, `job_queue`) + real `GRANT`/`REVOKE`/RLS.
- [ ] Fix the **precursor PPID `ids.content` FK & S2 false-dup bug**.
- [ ] Raise `PPID` `SEQ` from 4 digits (`9,999`) to **6 digits** (`999,999`).
- [ ] Audit `bamnas` `G_OriginalMedia` + `.lrcat` layout read-only before any S6 promote.
- [ ] Resolve `UGREENlink` / 2FA / secret vaulting / `rokbot` split / `paperless` write-only drop / `sensitivity` column before connecting real credentials.
- [ ] Raise Disaster B object lock from `>= 30 days` to **≥ 60–90 days** (exceeding 35-day restore cadence).
- [ ] Decide **one** minting authority & verify Neon's actual Postgres version (not `"Postgres 19"`).

### P1 — Fix **During** v0.9.1 Spec Consolidation
- [ ] Replace `TT-ID` `CRC-32 mod 36` + neighbor rule with **ISO 7064 Mod 37,36** (or Crockford check) + fix `TT` sort order (`L` before `NNNN`) + decouple `VVV` from SemVer.
- [ ] Fix `shoot_id` `"4-hour blocks"` wording, >4 visits/hr overflow, DST/TZ rule, and 10-year rollover; verify `location_id` `#AA#` vs `#A#A` generator code.
- [ ] Decide whether to **retire `TMP`** in favor of `TT-ID`; unify `_1920w` vs `_w1440` rendition suffixes; remove `WEBID` from public website filenames (`02`:343).
- [ ] Fix `24` Step 4 (remove `mtime` fallback), add `'corrected'` state to `ids.review_queue`, and add backup reviewer + SLA.
- [ ] Clarify 8-approver deletion gate vs routine cleanup vs Kevin's override & `bamadmin` vs `KevinBaron` break-glass.
- [ ] Reconcile all 19 omitted open items and 14 vault documentation drifts.

### P2 — Develop During Pilot & Automation Scale-Up
- [ ] Build Lightroom Classic Publish Service plugin + `ids.sidecar` revision snapshotting + `parent_tt_uid` edit DAG UI.
- [ ] Add `.LRF`/`.THM`/`.SRT`/AEB/pano/mapping-mission grouping rules + NLE/LUT routing rules.
- [ ] Size cold backup tier realistically (>12.88 TiB vs current 5 TB drive) and resolve iCloud cloud-only hydration gaps.
- [ ] Automate fencing-epoch HA failover drills, 35-day restore readback checks, and operational alerting.
