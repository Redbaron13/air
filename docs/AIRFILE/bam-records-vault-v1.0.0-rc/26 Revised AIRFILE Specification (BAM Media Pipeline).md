---
title: "Revised AIRFILE Specification (BAM Media Pipeline)"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — body §1–§18 aligned with v0.9.1/v0.9.2/v1.0.0-rc rules; ready for Kevin sign-off"
owner: roK
---

# Revised AIRFILE Specification (BAM Media Pipeline)

Back to [[00 Start Here]]. See [[28 v0.9.1 Revision Rationale and Change Summary]] for the full decision-by-decision rationale, alternatives considered, and pipeline impact.

**Status:** Revised v0.9.1 (applies recommended engineering fixes from the Dec 21 sandboxed audit & stress test).

> [!IMPORTANT]
> **v0.9.1 Authoritative Revisions Over v0.9 (See [[28 v0.9.1 Revision Rationale and Change Summary]]):**
> 1. **Check Algorithm:** Upgraded from `CRC-32 mod 26/36` to **ISO 7064 Mod 37,36** (pure `0-9A-Z`, 100% single-char error detection, ~99.8% adjacent transposition detection, 1 draw).
> 2. **`TT-ID` Revised (Decision 1A):** `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars; fixed 5-digit; `L` before `NNNNN` for natural sort; neighbor opposite-type rule dropped; `VVV` opaque 3-char Crockford decoupled from SemVer; `2,599,999` cap; zero rollover; verified examples: `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V`).
> 3. **`TMP` Deprecated:** Retained read-only for legacy crosswalks; new media uses **`TT-ID`** as its single pre-master tracking ID (no 5–600 batch stall or Windows case collisions).
> 4. **`WEBID` Internal-Only:** Never shown in client deliveries *or* public website URLs (`PPID` serves the public site). Verified ISO 7064 example: `W-7KQ2M9XD-T`.
> 5. **Website `PPID`:** Global `SEQ` raised from 4 to **6 digits** (`000001–999999`); `ROLE` `B/A` clarified as `B` (Before), `A` (After); `shoot_id` corrected to **1-hour slots × 4** (max 4 visits/hr) with `capture_utc`/`tz_offset_min` in `ids.shoot`; rendition suffixes unified to `_<N>w`/`_<N>p`/`_thumb`/`_proof`; precursor-PPID `content_state = 'precursor_stub'` prevents poisoning S2!
> 6. **Client Delivery ID:** Confirmed `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`, `DELIV4` unique per client, **5-digit `{SEQ}` pad always**.
> 7. **SQL Schema v0.9.1:** All 8 v0.8 bugs fixed + real `GRANT`/`REVOKE` roles + `sync.writer_lease` (`fencing_epoch`) + `ids.sidecar` + `priv.place_geo` + `opra.*` + `ids.deletion_audit` + `ids.restore_verification` ([[22 Identifier Database Design.sql]]).
> 8. **Lightroom & Creative Software:** Integrated via [[27 Lightroom Classic and Creative Software Integration]] (preserve real `G_OriginalMedia` layout, read-only SMB, auto-XMP off, versioned `ids.sidecar`, Virtual Copy DAG, Publish Service JSON manifest, DJI `.SRT`/`.LRF`/`.THM`, NLE/LUT routing, photogrammetry Mission Sets).
> 9. **Backups locked; bamnas hardening deferred:** `cloud_b_allowed = false` default on sensitive classes and Disaster B **≥60–90 day object lock** stay in force. bamnas hardening (2FA, secret vaulting, `rokbot` split, `UGREENlink`) stays **deferred until the project is complete** (Kevin, Dec 29, 2026). Scoped `paperless/staging/kevin-drop/` is unchanged.
**Prepared by:** roK, Monday, Dec 21, 2026 (ET), at Kevin's 2:54 PM ET request: "give me the revised airfile that is going to be used as the bam-media-pipeline with all the specs for the pipeline in the obsidian vault".
**Scope:** design only. No IDs were minted. Nothing was changed on bamnas, in any repo, in Neon, Supabase or R2, or in Myra's registries. Nothing was sent to any bot or person.

This note is the revised AIRFILE specification for the BAM media pipeline. It pulls together the Dec 2 AIRFILE spec, PPI v1.3, the Dec 11 decisions, and every decision Kevin made on Dec 21, 2026, through 1:12 PM ET. Where an older note still shows an earlier setting, the [[14 Decision Log]] controls, and section 18 lists those places.

## Labels

- **[K]** Kevin decided this, per the cited time in the Decision Log.
- **[V]** Verified by roK against a note, file or by computation on Dec 21, 2026.
- **[R]** Recommendation from roK. Not yet approved.
- **[P]** Proposal. Needs Kevin's approval.
- **[U]** Unverified. Must be checked before anyone relies on it.
- **Illustrative** means an example that shows a shape. It is not an issued ID and not an assignment.

## 1. Purpose and scope

### 1.1 What the BAM media pipeline does

The BAM media pipeline takes Baron Aerial Media photos and videos from arrival through verified originals, finished masters, derivatives, website placement, client delivery and archive. It gives every item a traceable ID at each step, keeps originals unchanged, and records duplicates and versions without guessing.

### 1.2 Place in the protocol [K, Dec 21, 1:11 AM ET]

The BAM record management protocol is the larger manager. The BAM media pipeline sits inside it. The NAS-wide and business-wide identifiers for records, papers, files, media, music and other stored items are a separate registry under the full protocol. The two must not conflict; they are two different things. See [[20 Protocol and Pipeline Scope]].

```
BAM record management protocol (the larger manager)
|
+-- Business-wide identifier registry (separate registry)
|     records, papers, files, media, music and other stored items; tracks file type
|     the role Kevin said PR #17 was meant for
|
+-- BAM media pipeline (this specification)
      website PPIDs (PP-, 6-digit SEQ), TT-IDs (TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}),
      AIRFILE media IDs (WEBID [internal-only], derivatives, IVID), client delivery IDs (CLIENT5 prefix);
      TMP deprecated for new media (retained read-only for legacy crosswalks)
```

Rules between the two levels [R, drawn from Kevin's statement]:
1. Separate registries. Neither writes into the other's registry.
2. No shared prefixes. `PP-` means a website PPID. `TT` followed by the sequence means a pipeline tracking ID.
3. Links are allowed, merging is not. A media file listed in both places is linked by a crosswalk row (for example by SHA-256). Neither ID is renamed to match the other.
4. The protocol governs both. Retention, disposition, backups and the deletion gate apply to the pipeline's files.

### 1.3 What this specification replaces or carries forward

| Source | What carries forward | What changed |
| --- | --- | --- |
| AIRFILE-Instruction v1.1.0-draft (Dec 2) | AIRFILE ID set, `bamid`, stages, folders, backups, deletion gate | ID set approved [K, 10:21 AM]. **v0.9.1/v1.0.0-rc:** check algorithm upgraded to **ISO 7064 Mod 37,36**; `TMP` deprecated for new media (legacy crosswalk only); `WEBID` internal-only |
| PPI v1.3 (Dec 9) | PPID layout, roles, global sequence, QC gate, originals stay in place | `L001`/`YYMMDD` replaced by Dec 11 codes [K, 1:11 AM]; **v0.9.1/v1.0.0-rc:** `SEQ` expanded to **6 digits** (`000001–999999`), `B`/`A` = Before/After, `shoot_id` = **1-hour slots × 4**, unified `_1920w` renditions |
| Dec 11 decisions (PR #16) | location_id, shoot_id, deletion gate and break-glass, media-review rules | Location codes uppercase inside PPIDs [K, 1:33 AM]; digit-first form `4K2P` [K, 10:21 AM] (note `#Aa#` matched `4Kp2`, see §18) |
| PR #17 (Dec 18) | Identifier registry idea, now for the business-wide registry | PR #17 `PP-` IDs retired to read-only `expired` schema; `mint-ppid` repurposed/retired into `id_service` |
| Vault v0.5 to v0.9.2 | All merged decisions & audit fixes | `TT-ID` finalized as `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, ISO 7064 Mod 37,36, opaque `VVV`); `CLIENT5` confirmed with 5-digit `SEQ` pad; bamnas hardening deferred until project completion |

## 2. Kevin's decisions built into this revision

| Time (ET), Dec 21 | Decision | Status |
| --- | --- | --- |
| 12:18 AM | PPID is the stored website reference so the site can launch before the full pipeline runs | [K] |
| 12:19 AM | PPID is a precursor to the BAM ID issued later; minting it outside `bamid` is an accepted exception | [K] |
| 1:11 AM | Merged website PPID: v1.3 layout with Dec 11 location and shoot codes. PR #17 PP- IDs to an expired repository. `mint-ppid` repurposed. TT-IDs track every item run. Protocol is the larger manager | [K] |
| 1:33 AM | "PP- for website and TT for tracking and yes on the uppercases" | [K] |
| 8:48 AM to 9:57 AM | Answers to the 34 open decisions (see [[13 Open Decisions]] and [[14 Decision Log]]) | [K] |
| 9:16 AM | TT-ID layout *(interim; superseded in v0.9.1/v1.0.0-rc)*: originally 4 digits + letter, 3-char pipeline version, check, random Crockford, neighbor rule | [K, superseded] |
| 9:29 AM | Duplicates and versions: staged approach; D001/V001 in a registry column. Inventory run mints nothing | [K] |
| 9:57 AM | Client delivery: 30-day link, client ID not WEBID, random 4 plus sequence marked by `_`, optional job code 6 to 10 characters, set ID for multiple sets | [K] |
| 10:21 AM | Follow-up items: AIRFILE ID set approved; TMP does not rename files; client code added at intake; TT-IDs issued by the automated ID service, Myra monitors and modifies; ID service may issue PPIDs for Myra; Neon; offline rules; Hetzner primary, bamnas standby; and the rest listed in section 3 | [K] |
| 12:55 PM | Pipeline version is a random unique 3-char ID in `ids.pipeline_version` *(SemVer-coupled middle/patch rule superseded in v0.9.1/v1.0.0-rc by opaque Crockford32)* | [K, refined] |
| 12:59 PM | Sequence: each letter covers 10,000 numbers, A through Z (`259,999` cap) *(superseded by Decision 1A fixed 5-digit `2,599,999` cap)* | [K] |
| 1:04 PM | Hyphen after `TT` omitted | [K] |
| 1:12 PM | Random part is 6 chars *(length revised to **20 chars** in v1.0.0-rc Decision 1A with fixed 5-digit sequence and trailing `-C` check: `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`)* | [K, refined] |
| v0.9.1–v1.0.0-rc | Engineering alignment: ISO 7064 Mod 37,36; `TMP` deprecated; `PPID` 6-digit `SEQ` + 1-hr slots; `CLIENT5` + 5-digit pad; 53-table SQL DDL; Lightroom sidecars; `cloud_b_allowed = false` default + ≥60–90d B2 object lock; bamnas hardening deferred until project completion | [v1.0.0-rc] |

## 3. Pipeline stages, intake through archive

Stages follow Myra's media pipeline S0 to S10 ([[04 Media and BAM Pipeline]]), with Kevin's Dec 21 decisions added. Folder names are the planned trees in [[15 Folder Setup and Automations]].

| Step | Stage | What happens | ID issued or recorded | Status |
| --- | --- | --- | --- | --- |
| 0 | Inventory (Gate 1) | Read-only, copy-only survey of sources; website candidate list | None. The run mints nothing | [K, 9:29 AM] |
| 1 | S0 Source survey | Path, size, mtime, count. No copy | None | Design |
| 2 | S1 Copy to inbox | Copy to `N_MediaPipeliNe/01-inbox/{source}/{run_id}/`. Source untouched | IntakeTag (UUIDv7) per arrival | [K, ID set approved 10:21 AM] |
| 3 | S2 Hash and exact-duplicate check | SHA-256 of the bytes | content_id; exact copy recorded as another copy, no sequence number used | [K] |
| 4 | Pipeline tracking (replaces active TMP) | Every media item run through the pipeline gets a **TT-ID** on its first run; an item already run keeps its TT-ID. No 5–600 batch stall | TT-ID (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`). Original keeps camera name | [K, v1.0.0-rc] |
| 5 | S3 Metadata & sidecars | EXIF/SRT extraction; sidecars (`.xmp`, `.srt`, `.lrf`, `.thm`, `.aae`, `.cube`) registered in `ids.sidecar`; 0-byte files quarantined (`content_state='quarantined'`); photogrammetry grouped via `mission_set_id` | `ids.sidecar` row (`TMP` deprecated for new media) | [v1.0.0-rc] |
| 6 | S4 Similarity check | Near-duplicate candidates. Nothing auto-skipped | Possible relative flagged, not labeled | [K, 9:29 AM] |
| 7 | S5 Review | Side by side / Lightroom triage (`P`/`X`, color labels): skip and link, reprocess, separate asset, hold. Compiled IDs only after review | Review result; D001/V001 once confirmed (auto-confirmed from LR Publish manifest) | [K, 9:41 AM; v1.0.0-rc] |
| 8 | S6 Promote original | Copy to `G_OriginalMedia/` (preserving real `YYYY/YY-MM/YY-MM-DD/` layout), verify SHA-256, write-once | Location row | [K; v1.0.0-rc] |
| 9 | S7 Classify | Business or personal (`ids.tt_item.classification`), job link, restricted flags (`sensitivity`, `cloud_b_allowed`); Dec 15 prefixes as category hints | job_id link | [K, 9:41 AM] |
| 10 | S8 Finished master | **Internal-only** WEBID on the finished master, including client-only work | WEBID (`W-XXXXXXXX-C`, ISO 7064) | [K; v1.0.0-rc] |
| 11 | S9 Derivatives, IVIDs, selects | Renders (`_1920w`, `_1080p`, `_thumb`, `_proof`), frames, selects | Derivative and IVID names | [K, 9:41 AM] |
| 12 | Website | Website copies named by PPID (6-digit `SEQ`); precursor PPIDs use `content_state = 'precursor_stub'`; slots point at PPIDs | Website PPID (merged) | [K, 1:11 AM; v1.0.0-rc] |
| 13 | Client delivery | Selected deliverables only, 30-day private link | `CLIENT5` + client delivery ID (5-digit `SEQ` pad); crosswalk to WEBID | [K, 9:57 AM, 10:21 AM; v1.0.0-rc] |
| 14 | S10 Archive and backup | Job added to archive pipeline when marked done; archiving begins 90 days after complete and delivered; hosted jobs wait until hosting ends | ARC | [K, 9:49 AM] |

Personal media stops at S6 unless Kevin says otherwise. Historical and full-drive intake stop at S6 by default ([[04 Media and BAM Pipeline]]).

Website PPIDs may be issued before the pipeline runs, so the website can launch first [K, 12:18 AM]. They are linked to the TT-ID and WEBID later by SHA-256.

## 4. Identifiers used by the pipeline

### 4.1 Summary

| ID | Format | Verified / Illustrative example | Issued by | Length |
| --- | --- | --- | --- | --- |
| IntakeTag | UUIDv7 | `01a23808-f1c0-73c1-9e47-b2d05f86a1e4` | `id_service` (`bamid`) | 36 |
| content_id | SHA-256, 64 hex | SHA-256 value | `bamid hash` | 64 |
| TT-ID | `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` | `TTA00001-H4C7E3S3E-B` / `TTA00002-H4CF5KZNW-V` | Automated `id_service` | 20 |
| TMP *(deprecated)* | `TMP-{batch}-{pos}-{YYMDD}-{LLDL}-{seq with check}` | `TMP-A0001-AA-26N18-KQ7P-0N0001N` *(legacy read-only)* | *Deprecated — not minted for new media* | 31 |
| WEBID *(internal-only)* | `W-XXXXXXXX-C` | `W-7KQ2M9XD-T` | `id_service` (`bamid`) | 12 |
| Derivative | `<WEBID>_<rendition>.<ext>` | `W-7KQ2M9XD-T_1920w.webp` | Render job | varies |
| IVID | `<WEBID>_IV<NN>` | `W-7KQ2M9XD-T_IV00` | Frame job | 17 |
| Website PPID | `PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}|-C{NN}][_{RENDITION}]` | `PP-EOHL-K4P2-NG636-V000001` | Myra, or `id_service` for Myra | 26 (25 to 27 by project code) |
| job_id | `BAM-<CLIENT>-<JOB>`, personal `PER-...` | `BAM-HAINESPORT-LISTING` | `id_service` from a name Kevin types | varies |
| Delivery set (internal) | `<job_id>_D<NN>` | `BAM-HAINESPORT-LISTING_D01` | `id_service` delivery job | varies |
| Client code | 5 uppercase Crockford chars *(confirmed)* | `K7Q2M` | `id_service` at client intake | 5 |
| Client delivery ID | `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}` | `K7Q2M-HAINLST-M3P8_00001.jpg` *(5-digit SEQ always)* | Delivery job | varies |
| Check-out (CKO) | `CKO-XXXXXXXX-C` | `CKO-3VJ8T4RP-M` | `bamid checkout` | 14 |
| ARC | `ARC-YYYY-NNNNN-C` | `ARC-2026-00001-Z` | `bamid mint --kind archive` | 16 |
| DOCID *(records side)* | `DOC-NNNNNNN-C` | `DOC-0000001-A` | Paperless / records track | 13 |

Lengths count hyphens and exclude file extensions [V, counted by roK]. The AIRFILE ID set (IntakeTag, TMP, WEBID, DOCID, ORQ, OPR, ARC, CKO, delivery set) was approved as written, with the Dec 21 decisions recorded beside it [K, 10:21 AM]. DOCID, ORQ, OPR and the Paperless ASN belong to the records side and the business-wide registry; the pipeline links to them (for example a delivery receipt DOCID) but does not issue them for media.

### 4.2 IntakeTag and content_id

- **IntakeTag:** UUIDv7, issued first on arrival, before the hash. Names one arrival of one file. Registry only, internal only.
- **content_id:** SHA-256 of the bytes, computed right after the IntakeTag. It is the idempotency key: bytes already in the registry get a new location row, never a second ID.

### 4.3 TT-ID, pipeline tracking ID [K; refined v0.9.1/v1.0.0-rc]

**Purpose [K, 1:11 and 1:33 AM]:** tracks every item run through the BAM media pipeline as its **single pre-master tracking ID** (replacing active `TMP`). An item that has already run keeps its TT-ID. TT-IDs are internal and are not website slot references.

**Final format (`v0.9.1 / v1.0.0-rc`):**

```
TT  L  NNNNN  -  VVV  RRRRRR  -  C
```

| Position | Part | Rule |
| --- | --- | --- |
| 1 to 2 | `TT` | Prefix. No hyphen after `TT` [K, 1:04 PM] |
| 3 | `L` | Sequence letter (`A`–`Z`, all 26 letters, strict no-folding parser), placed **before `NNNNN` for natural sort** |
| 4 to 8 | `NNNNN` | 5 digits of the sequence (`TTA00000` reserved) |
| 9 | `-` | Hyphen separating sequence from version/random tail |
| 10 to 12 | `VVV` | Opaque 3-char Crockford pipeline version ID (section 4.4) |
| 13 to 18 | `RRRRRR` | 6 random Crockford characters |
| 19 | `-` | Hyphen separating check character (consistent with all other IDs) |
| 20 | `C` | **ISO 7064 Mod 37,36** check character (`0–9A–Z`, 1 draw; opposite-type neighbor rule dropped) |

Total: **20 characters**.

**Verified ISO 7064 Mod 37,36 examples [V, computed]:**
- `TTA00001-H4C7E3S3E-B`
- `TTA00002-H4CF5KZNW-V`

**Sequence [Decision 1A]:** each letter covers 100,000 numbers. Fixed 5-digit, zero rollover.

| Letter | Range | First | Last |
| --- | --- | --- | --- |
| A | 1 to 99,999 | `A00001` | `A99999` |
| B | 100,000 to 199,999 | `B00000` | `B99999` |
| C | 200,000 to 299,999 | `C00000` | `C99999` |
| ... | ... | ... | ... |
| Z | 2,500,000 to 2,599,999 | `Z00000` | `Z99999` |

- Value = letter index (A = 0) times 100,000 plus the 5 digits.
- Capacity through `Z99999`: **2,599,999** (`TTA00000` is reserved). No rollover.
- All 26 letters `A..Z` are used for the sequence counter with a strict **no-folding parser** (never auto-fold `I/L/O/U` in position 3).

**Why 6 random characters [K, 1:12 PM]:** Six Crockford characters give 32^6 = 1,073,741,824 combinations [V] while keeping total length at 20 characters (distinct from `ARC` 16, `IVID` 17, `PPID` 25–27).

**Issued by [K, 10:21 AM]:** the automated `id_service`. Myra monitors it and modifies it if necessary.

**When [R]:** on the item's first run through the pipeline, after the SHA-256 hash check, so an exact copy does not take a new sequence number.

**Stored:** `ids.tt_item` in the identifier database (section 9), with `D###`/`V###` in `relation_label` and branching Virtual Copy lineage in `parent_tt_uid`.

**Already run items:** no new TT-ID. A version or duplicate label is recorded instead (section 6).

### 4.4 Pipeline version ID (`v0.9.1 / v1.0.0-rc`: Opaque Crockford32)

- Each pipeline release/change gets a random, unique **3-character uppercase Crockford32 ID** (`^[0-9A-HJ-NP-TV-Z]{3}$`), **decoupled from SemVer topology** (earlier middle/patch character coupling dropped in v0.9.1 to eliminate exhaustion risk).
- Capacity: `32^3 = 32,768` unique version IDs [V].
- Recorded in **`ids.pipeline_version`** (`version_id`, `semver`, `change_type`, `assigned_at`, `assigned_by`, `note`).

Illustrative version table:

| Pipeline version (`semver`) | `change_type` | `version_id` |
| --- | --- | --- |
| `1.0.0` | `first` | `H4C` |
| `1.0.1` | `patch` | `K9P` |
| `1.1.0` | `minor` | `Q2M` |
| `2.0.0` | `major` | `B7N` |

### 4.5 TMP, media processing ID *(DEPRECATED for new media in v0.9.1/v1.0.0-rc)*

- **Status:** Deprecated for new media; **retained read-only in `ids.tmp_id` and `expired.retired_identifier` for legacy crosswalks only**.
- **Replacement:** **`TT-ID` (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`)** is the single pre-master tracking ID for all new media (eliminates the 5–600 batch stall and Windows case collisions from `A0001` vs `a0001`).
- Originals keep their camera names [K, 10:21 AM].
- Legacy format reference: `TMP-{batch}-{pos}-{YYMDD}-{LLDL}-{seq with check}` (e.g., `TMP-A0001-AA-26N18-KQ7P-0N0001N`).
- November per-arrival IDs: crosswalk kept in `expired.retired_identifier`; re-issue only active web/client assets under `TT-ID` / `PPID`.

### 4.6 WEBID, derivatives and IVIDs

- **WEBID (internal-only):** `W-XXXXXXXX-C`, 8 random Crockford characters plus **ISO 7064 Mod 37,36** check character. `W-` is the format [K, 9:41 AM]. Issued on the finished master, before derivatives, including client-only work. Verified ISO 7064 example: **`W-7KQ2M9XD-T`**. **Never shown in client deliveries OR public website URLs** (`PPID` serves the public site).
- **Derivatives:** `<WEBID>_<rendition>.<ext>`, unified to `_1920w`, `_1080p`, `_thumb`, `_proof`. Rebuildable.
- **IVID:** `<WEBID>_IV<NN>`. `00` is the poster frame. Interval table approved as proposed [K, 9:41 AM]. Default render set: `00, 03, 04, 07, 09, 20, 25, 29` [K, 9:41 AM].

### 4.7 Website PPID, merged format [K, 1:11 to 1:33 AM; refined v0.9.1/v1.0.0-rc]

```
PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}|-C{NN}][_{RENDITION}]
```

| Part | Rule |
| --- | --- |
| `PP-` | Website prefix |
| `PROJECT` | 3 to 5 char uppercase project code (`ids.project_code`; Kevin confirms canonical list) |
| `LOC` | Dec 11 `location_id`, 4 uppercase chars. Letter-first e.g. `K4P2`; digit-first locked as `4K2P` [K, 10:21 AM] (SQL CHECK permits `4K2P` and `4KP2`) |
| `SHOOT` | Dec 11 `shoot_id`, 5 chars: `DDY##` in even years, `YDD##` in odd years; **1-hour slots × 4** (max 4 visits/hr) with `capture_utc` and `tz_offset_min` stored in `ids.shoot` |
| `ROLE` | `V` finished video, `S` source still, `P` finished photo, `M` map or 3D, **`B` Before**, **`A` After**, `T` virtual tour, `E` edited render |
| `SEQ` | **6 digits (`000001–999999`)**, global, never reused |
| `-F{NN}` / `-C{NN}` | Frame or clip from a video (`1–99`) |
| `_{RENDITION}` | Unified rendition suffix: `_1920w`, `_1080p`, `_thumb`, `_proof` |

- Illustrative: `PP-EOHL-K4P2-NG636-V000001` (26 chars; 25–27 by project code).
- Purpose [K, 12:18 and 12:19 AM]: stored website reference; precursor to the BAM ID issued later. Precursor PPIDs without verified bytes use `content_state = 'precursor_stub'` in `ids.content` so they do **not** poison S2 exact-duplicate checks.
- Issued by: Myra (accepted exception), or `id_service` acting on her behalf [K, 10:21 AM]. `mint-ppid` repurposed/retired into `id_service`.
- Web copies are named by PPID (e.g. `pp/EOHL/web/PP-EOHL-K4P2-NG636-S000002_1920w.webp`); Rex confirms bucket and prefix; one Uni-style slot ID list [K, 9:29 AM].
- Location codes: all new codes; old code databases cleared after a dated backup; date-style shoot values kept as capture dates [K, 9:18 AM, 10:21 AM]. Nothing cleared yet.
- Before minting: freeze `ids.project_code`, update `mint-ppid` / `id_service` and `RULES.md` [K, 10:21 AM], assign location and shoot codes, obtain Kevin's go-ahead.

### 4.8 Client code and client delivery IDs *(confirmed v0.9.1/v1.0.0-rc)*

**Kevin [K, 9:57 AM & 10:21 AM]:**
- Client link default **30 days**.
- Clients receive their own identifier, **never** the `WEBID`. A crosswalk links it to the `WEBID`.
- Client code (`CLIENT5`) assigned at client intake; deliverables begin with `CLIENT5`, followed by optional short job code (6–10 chars), random 4-char Crockford `DELIV4`, optional set ID `S{NN}`, `_`, and sequence.
- Clients receive only selected deliverables (originals only on explicit request). Watermarks kept on proofs.

**Confirmed `v0.9.1 / v1.0.0-rc` standard:**
- **`CLIENT5`:** 5 uppercase Crockford chars (`32^5 = 33,554,432` codes), random, assigned by `id_service` at client intake, never reused (`ids.client`).
- **`DELIV4`:** 4 uppercase Crockford chars, **unique per client** (`UNIQUE (client_code, deliv_code4, set_id, seq)`).
- **`{SEQ}`:** **5-digit zero pad always** (`_00001`, `_00002`, ...), preventing sort/padding ambiguities.

| Case | Pattern | Illustrative example |
| --- | --- | --- |
| With job code | `{CLIENT5}-{JOB}-{DELIV4}_{SEQ}.ext` | `K7Q2M-HAINLST-M3P8_00001.jpg` |
| No job code | `{CLIENT5}-{DELIV4}_{SEQ}.ext` | `K7Q2M-M3P8_00001.jpg` |
| Multiple sets | `{CLIENT5}-{JOB}-{DELIV4}-S{NN}_{SEQ}.ext` | `K7Q2M-HAINLST-M3P8-S02_00001.jpg` |
| Originals on request | Same prefix; crosswalk sets `originals_flag = true` | `K7Q2M-HAINLST-M3P8_00002.DNG` |

**Crosswalk:** `ids.client_delivery` links `client_code`, `deliv_code4`, `job_code`, `set_id`, `seq`, `client_filename`, `delivery_set_id`, `asset_uid`, `sha256`, `originals_flag`, and `link_expiry`.

**Internal delivery set** `<job_id>_D<NN>` stays internal and private (`ids.delivery_set`).

### 4.9 Job ID, check-out ID, archive ID

- **job_id:** `BAM-<CLIENT>-<JOB>`. `bamid`, run by the ID service, mints job IDs from a name Kevin types; Kevin approves new names [K, 9:41 AM].
- **CKO:** `CKO-XXXXXXXX-C`. Check-outs are stale after 30 days and reported weekly [K, 9:53 AM].
- **ARC:** `ARC-YYYY-NNNNN-C`. Archive trigger in section 3, step 14 [K, 9:49 AM]. Packages hold finals plus signed and filed versions [K, 10:21 AM].

### 4.10 Retired and legacy IDs

- PR #17 `PP-` IDs: retired to an expired or outdated repository for future use, kept as a read-only `expired` schema plus a dated export. The `PP-DOC-...` link label is retired too [K, 9:29 AM].
- November per-arrival IDs: crosswalk kept [K, 9:41 AM].

## 5. Processing statuses

**Media items [R, assembled from the stage rules in notes 04, 11 and 24]:** arrived, hashed, exact copy, TT-ID assigned, sidecars registered (`ids.sidecar`), possible relative, in review, held for Kevin, original promoted, classified, master (WEBID, internal-only), derivatives made, website candidate, PPID assigned, delivered, archive pending, archived. *(Legacy `TMP assigned` retained only for pre-v0.9.1 crosswalk items.)*

**Review outcomes [K rule, 9:41 AM; note 24]:** approve, correct, hold for Kevin. Compiled IDs are assigned only after review.

**QC gate (PPI v1.3):** `pass`, `review`, `fail`. A fail never gets a web version.

**Duplicate and version relation status:** `none`, `possible-relative`, `confirmed` (section 6).

**ID status in the database:** provisional, active, retired, expired, void ([[22 Identifier Database Design]]).

**Document statuses** (records side, Kevin 9:49 AM asked to add working draft, final draft, final, submitted, filed, signed, received, processed, responded to, documented and similar): used by Paperless and archive packages, not by media items.

## 6. Duplicates and versions (D001 / V001) [K, 9:29 AM]

Staged approach, approved:
1. **Exact byte copy (same SHA-256):** no new ID. Recorded as an additional copy of the existing TT-ID.
2. **Different bytes, relationship unknown:** gets its own TT-ID and may be flagged as a possible relative. Not labeled D or V yet.
3. **Relationship confirmed** by a person or by a record that the file came from a known parent: Kevin's label is added under the original TT-ID. `D001` for a duplicate that is not byte-identical (a re-download or recompressed copy). `V001` for a version (an edit, crop or grade).

The label is a registry column, not part of the TT-ID [K, 9:29 AM].

## 7. Folder setup and automations

Design only. Placement is Rex's after Kevin approves ([[15 Folder Setup and Automations]]).

### 7.1 Media folders

```
N_MediaPipeliNe/                 vol1
  01-inbox/
    current/
    historical/<source>-<YYYYMMDD>/
    checkin/
  02..08 stages/
  _test/
  admin/
G_OriginalMedia/                 vol2, write-once, photos and videos only (read-only SMB for Lightroom)
  YYYY/
    YY-MM/
      YY-MM-DD/                  preserve real layout; verify via read-only bamnas + .lrcat audit
  admin/registry/
M_Medialibrary/                  vol2
  current/<job_id>/
    projects/                    NLE / design projects (.drp, .prproj, .psd)
    xmp/                         versioned XMP snapshots (<TT-ID>_r<NN>.xmp)
    derivatives/
    deliveries/<delivery-id>/
  _shared/luts/                  color LUTs (.cube, .3dl)
  archive/<job_id>/
```

- **Preserve the real `G_OriginalMedia` layout** (see [[27 Lightroom Classic and Creative Software Integration]]). Do **not** restructure existing `YYYY/YY-MM/YY-MM-DD/` folders into `{BAM|PER}/YYYY/YYYY-MM-DD_{job}/` — that breaks Lightroom `.lrcat` pointers. Store `BAM`/`PER`/`job_id` classification in `ids.tt_item.classification` and Lightroom Collections. Disable `"Automatically write changes into XMP"`; export versioned `.xmp` snapshots only to `M_Medialibrary/current/<job_id>/xmp/` (`ids.sidecar`). Read-only `bamnas` + `.lrcat` audit approved [K, 10:21 AM], not yet executed.
- Personal files and documents live in `K_Personal`, tracked by Paperless. Personal media lives in the personal folder and may also exist as duplicates in original media or BAM folders [K, 9:49 AM].
- `T_Transfer` landing copies are removed only through the deletion gate [K, 9:53 AM].

### 7.2 Automations

| Automation | Trigger | What it does |
| --- | --- | --- |
| Current media intake (I1) | Every 15 min, 7 AM to 10 PM | Picks up `01-inbox/current/` |
| Cloud inbox sync | Every 15 min, 7 AM to 10 PM | Pulls cloud inboxes; router copies to the media inbox |
| ID service queue | On request (`sync.job_queue`) | Issues TT-IDs, PPIDs (for Myra), WEBID, CLIENT5, and other IDs; logs hash-chained audit rows |
| Hash and duplicate check | On intake | content_id, exact-copy links; quarantines 0-byte files |
| Review queue | On uncertain items | Holds for Myra or Kevin (auto-confirms LR Publish manifest `V###` lineage) |
| Sync agent | When internet returns | Pushes offline changes, pulls others |
| Hourly and nightly dumps | Hourly admin; nightly | Registry copies, `pg_dump` + `.lrcat` zip backup (with SHA-256 sidecar) to `C_CopyBackups/lightroom/` and Backblaze B2 |
| Check-in sweep | Daily 6 PM | Check-ins; stale check-outs reported weekly |

## 8. Media inventory run (Gate 1) [K, 9:29 AM]

- Read-only, copy-only, pilot mode. Mints nothing.
- Builds a dated inventory, two read-only comparison manifests, a gap list, and a website candidate list (source path, SHA-256, project, QC, privacy, location and shoot codes).
- Records Dec 15 prefixes as category hints.
- Logs checked photos and videos in Myra's media-review catalog, through Myra.
- Full drives are inventoried; images only for failing or special drives [K, 9:53 AM].

## 9. Identifier database

### 9.1 Master and copies [K, 10:21 AM]

- Cloud master: Neon, in a separate database from the website tables, with nightly dumps to the NAS and disaster copy B.
- Local copy: SQLite on each device, which works offline and pushes changes when the internet returns.
- Offline devices record intake, hashes and notes freely. Sequential IDs offline only from reserved number blocks. Random IDs offline only as provisional until the cloud confirms them.

### 9.2 Schemas ([[22 Identifier Database Design]], 6 schemas / 53 tables)

| Schema | Tables | Holds |
| --- | --- | --- |
| `ids` | 37 | Core tables, pipeline IDs, website PPIDs, TT-IDs, AIR records, sidecars, clients, records, archives, deletion/restore audits, audit log |
| `priv` | 1 | Restricted private street addresses & GPS (`priv.place_geo`); never granted to `id_reader` |
| `opra` | 2 | OPRA cases (`opra.request`, `opra.production`); `opra_reader` only |
| `biz` | 6 | Business-wide registry (`biz.owner`, `biz.catid`, `biz.nasid_counter`, `biz.item`, `biz.item_catid`, `biz.item_link`), separate from media pipeline |
| `expired` | 1 | Retired formats (`expired.retired_identifier`, incl. PR #17 PP- IDs & legacy November IDs) |
| `sync` | 6 | Devices, HA writer lease (`fencing_epoch`), non-overlapping sequence blocks, job queue, change log, applied changes |

### 9.3 Complete Table Inventory (matches [[22 Identifier Database Design.sql]] — 53 tables)

- **`ids` (37 tables):** `id_format`, `pipeline_version`, `counter`, `content` (`bytes > 0` + `content_state`), `intake`, `file_location`, `identifier` (`sensitivity`, `cloud_b_allowed`, `environment`), `alias` (single active target), `link`, `sidecar`, `project_code`, `place`, `shoot` (`capture_utc`, `tz_offset_min`), `website_ppid` (6-digit `seq`, `NULLS NOT DISTINCT`, publishing-gate CHECK), `site_slot`, `site_slot_assignment`, `tt_item` (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`, `parent_tt_uid` DAG, `relation_label`), `air_record`, `tmp_id` *(legacy read-only)*, `job`, `webid`, `derivative`, `ivid`, `client` (`CLIENT5`), `delivery_set`, `client_delivery` (5-digit `seq`, `DELIV4` unique per client), `asn_reservation`, `document`, `document_version` (`sha256` + `pdfa_sha256` + 18-status enum), `archive`, `archive_member`, `checkout`, `deletion_audit`, `restore_verification`, `review_queue`, `audit_log` (advisory-locked SHA-256 hash chain), `schema_migration`.
- **`priv` (1 table):** `place_geo`.
- **`opra` (2 tables):** `request`, `production`.
- **`biz` (6 tables):** `owner`, `catid`, `nasid_counter`, `item`, `item_catid`, `item_link`.
- **`expired` (1 table):** `retired_identifier`.
- **`sync` (6 tables):** `device`, `writer_lease` (`fencing_epoch`), `sequence_block` (`EXCLUDE USING gist`), `job_queue`, `change_log`, `applied_change`.

**SQLite parity caveat:** Local SQLite mirrors use `ids_*` / `sync_*` prefixes (no PG schemas, regex `~`, `timestamptz`, DB RBAC, `pgcrypto`, or `EXCLUDE USING gist`). Neon Postgres is the sole authoritative validator and issuer.

### 9.4 Rules

- Only the `id_service` role inserts IDs. IDs are retired, never deleted; `UPDATE`/`DELETE`/`TRUNCATE` triggers enforce immutability.
- Links are append-only. A wrong link is closed with a `void:` row referencing `voids_link_uid`.
- After any restore, minting stays locked (`ids.counter.mint_locked = true`) until every counter passes the highest issued ID [K].
- Lookup (`ids.lookup`) searches `prod` current IDs and aliases together (projecting `alias.status`), and by SHA-256.

### 9.5 Future format versions

Each family has format versions in `ids.id_format`; only one is active. A change adds a new version, is tested on a Neon branch or local copy, and old IDs are never rewritten. Old IDs stay searchable as aliases.

## 10. Automated ID service [K]

- The ID service is automated. Myra monitors it and modifies it if necessary [K, 10:21 AM, TT-IDs]. Myra stays in charge, and the service runs when she is not available [K, 2:08 AM wish].
- It issues TT-IDs [K, 10:21 AM] and may issue website PPIDs for Myra [K, 10:21 AM].
- Location: primary on the Hetzner server, standby on bamnas [K, 10:21 AM].
- Design (`v0.9.1 / v1.0.0-rc`): one active writer at a time via **`sync.writer_lease` (`fencing_epoch`)**; request queue in **`sync.job_queue`** with `request_id` idempotency keys; health checks and failover; review queue for uncertain items.
- `bamid` stays the one minting authority, running inside `id_service` as the sole pinned writer role.

## 11. Training IDs [K, 9:33 AM; refined v0.9.1/v1.0.0-rc]

- Separate training sequence in an **isolated Neon branch / dedicated database** (`environment` column = `'training'` or `'test'` as defense-in-depth — `ids.lookup` filters to `environment = 'prod'` by default).
- Test identifiers keep substantially the same character count and format as production, so issues show up in testing.
- Test identifiers may be reused after a test run and discarded from the test database/branch without affecting production counters.
- Legacy `TMP` Y/Z batches are deprecated alongside `TMP`.

## 12. Check characters (`v0.9.1 / v1.0.0-rc`: ISO 7064 Mod 37,36)

### 12.1 Authoritative algorithm — ISO 7064 Mod 37,36

All check-protected identifier families (`TT-ID`, `WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, `CKO`) use **ISO 7064 Mod 37,36** over the uppercase ID payload with hyphens and check removed:
- Output alphabet: pure `0–9A–Z` (36 characters, single draw).
- Error detection: **100% single-character errors**, **~99.8% adjacent transpositions** (vastly stronger than legacy CRC-32 mod 26/36).
- **No opposite-type neighbor rule** (dropped in v0.9.1).

**Verified ISO 7064 Mod 37,36 examples [V, computed]:**
- `TTA00001-H4C7E3S3E-B`
- `TTA00002-H4CF5KZNW-V`
- `W-7KQ2M9XD-T`
- `DOC-0000001-A`
- `ARC-2026-00001-Z`
- `CKO-3VJ8T4RP-M`

### 12.2 No check character & legacy note

- Website **PPIDs** and client delivery filenames have **no check character**.
- Legacy `CRC-32 mod 26` is **not** used for new minting; `ids.id_format.check_algo` retains it only for read-only verification of pre-cutoff legacy records if any exist.

## 13. Backups [K; hardened v0.9.1/v1.0.0-rc]

- **Disaster copy B:** Backblaze B2, small monthly cap, client-side encrypted before upload, **mandatory ≥60–90 day object lock** (immutable retention against ransomware/accidental wipe). Nightly `pg_dump` dumps of the identifier database and nightly **`.lrcat` zip backups** (with SHA-256 sidecar; exclude `*.lrdata` caches) kept in B and `C_CopyBackups/lightroom/`.
- Originals are never altered [K: "do not alter original files"]. Backups copy; they never move or change sources.
- **Sensitive class default (`v0.9.1 / v1.0.0-rc`):** `ids.identifier.cloud_b_allowed = false` **by default** for sensitive classes (`privileged`, `medical`, `benefits`, `opra`) — explicit per-class/per-folder opt-in required before uploading encrypted copies to cloud B (protects privacy against accidental key/config exposure).
- Other tiers unchanged: snapshots, `C_CopyBackups`, Paperless export, cold 5 TB drive (recommend ≥16 TB upgrade), monthly offsite drive A.
- Restore tests V1 to V4 logged in `ids.restore_verification` (incl. `object_lock_days`); anything not restore-tested in 35 days is reported unverified.

## 14. Retention and deletion gate

- **`roK`** is the retention owner. **8 approvers = permanent rule:** **Lenny, Fin, Vera, Bob, Rex IT, Myra, Hector, and Rose** must **each** approve before `roK` issues a destruction approval; any single no-go blocks destruction [K, 9:29 AM].
- Rose drafts the retention register for Kevin's approval [K, 10:21 AM]. No disposal until it exists.
- **Break-glass (`bamadmin`):** Kevin (acting via **`bamadmin`**, distinct from `KevinBaron`; both accounts protected) may override and destroy a file, folder, or database **only after 3 sequential warnings** and confirming a short portion of the exact manifest SHA-256 (e.g., first 4 + last 6 hex chars) [K, 10:21 AM]. Every gate execution and override is written immutably to **`ids.deletion_audit`** (`mode = 'standard_gate' | 'kevin_override'`, `approvers_json`, `override_warnings_ack = 3`).
- Normal removal requires a backup SHA-256 and a verified offsite restore readback for every member (Dec 11 gate).

## 15. Access rules

- Cody's service account list approved, provided Kevin's `bamadmin` account is not changed [K, 9:06 AM].
- `bamadmin` and `KevinBaron` are **two different protected accounts**: `bamadmin` for admin/break-glass changes, `KevinBaron` for Kevin's user files (e.g. iCloud backups). Neither may be altered [K, 10:21 AM].
- Media-review catalog: owned by Myra; other bots read and append only.
- OPRA isolated in `opra.request` / `opra.production` (`opra_reader` only); `svc-rose` stays on `R_OPRA` [K, 9:06 AM]. Private street addresses & GPS isolated in `priv.place_geo` (never granted to `id_reader`).
- **Paperless drop path:** scoped **`paperless/staging/kevin-drop/`** (never raw `consume/`). Keep Kevin's write access; limit all other users and service accounts strictly to job scope [K, 10:21 AM; v0.9.2/v1.0.0-rc].
- **bamnas hardening deferred until project completion:** 2FA, secret vaulting, `rokbot` split, and `UGREENlink` hardening stay deferred until the project is complete (Kevin, Dec 29, 2026). The checklist remains in [[17 Access and Go-Live Security Gate]] and [[23 Deferred Final Tasks]]. Scoped `paperless/staging/kevin-drop/` is unchanged.

## 16. Go-live gates (`v1.0.0-rc`)

Before any real NAS data, live cloud credentials, or real ID minting:
1. Kevin reviews and signs off on **`v1.0.0-rc`** (incl. [[28 v0.9.1 Revision Rationale and Change Summary]]).
2. Go-live security gate items that are not bamnas hardening still apply. bamnas hardening items in [[17 Access and Go-Live Security Gate]] and F1 in [[23 Deferred Final Tasks]] stay deferred until the project is complete.
3. Repo production gates: `AIRFILE_MODE` out of pilot, pinned issuer (`id_service` sole writer), independent ledger, separate operator and restore secrets.
4. Read-only `bamnas` `G_OriginalMedia` + macOS `.lrcat` audit & Gate 1 inventory run completed and signed.
5. Identifier database (53 tables, 6 schemas) applied on verified Neon PostgreSQL 15+ server + offline SQLite contract + nightly dumps + **≥60–90 day B2 object lock** + V3 restore test passed.
6. ID service running on Hetzner with `bamnas` standby tested for failover (`sync.writer_lease` fencing epoch) using isolated training DB/branch.
7. `mint-ppid` updated/retired into `id_service`, `RULES.md` updated, and Doc `24` sent to Myra.

## 17. Open & Recently Resolved Items (Complete Matrix — v0.9.1)

| # | Item | v0.9.1 State | Resolution / Next Action |
| --- | --- | --- | --- |
| 1 | Client code length & placement | **Resolved [v0.9.1]** | 5 uppercase Crockford prefix (`{CLIENT5}-...`), `id_service` at intake |
| 2 | ASN on V01 | **Resolved [v0.9.1]** | Paperless ASN sits on `V01` only; `V01` never deleted |
| 3 | TT-ID check algorithm | **Resolved [v0.9.1]** | **ISO 7064 Mod 37,36** (pure `0-9A-Z`, 100% single-char catch); neighbor rule dropped |
| 4 | Pipeline version ID alphabet | **Resolved [v0.9.1]** | Uppercase Crockford32, opaque 3-char ID decoupled from SemVer (`32,768` cap) |
| 5 | Sequence letters `I, L, O, U` | **Resolved [v0.9.1]** | `L` moved before `NNNNN` (`TT{L}{NNNNN}`); all 26 `A..Z`, strict no-folding parser |
| 6 | After `Z99999` (2,599,999 limit) | **Resolved [Decision 1A]** | Fixed 5-digit `TT{L}{NNNNN}`, zero rollover |
| 7 | Training marker for TT-IDs & PPIDs | **Resolved [v0.9.1]** | Separate Neon branch/DB + `environment` column (`prod`/`training`/`test`) |
| 8 | Hyphen placement reading | **Resolved [v0.9.1]** | `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (check appended consistently like all other IDs) |
| 9 | Who assigns client codes | **Resolved [v0.9.1]** | Automated `id_service` at intake |
| 10 | Project code list for PPIDs | **Open [Action: Kevin]** | Freeze canonical rows in `ids.project_code` before minting |
| 11 | Client delivery: proofs & watermarks | **Closed** | Already approved in follow-up item 4 |
| 12 | Original media folder layout | **Open [Action: Rex/Kevin]** | Execute read-only `bamnas` + `.lrcat` audit before S6 promotion |
| 13 | Approved code/ops tasks | **Open [Action: Eng/Myra]** | Update `RULES.md`, deliver Doc `24` v0.9.1, archive old DBs with dated backup |
| 14 | Client delivery prefix order *(was missing!)* | **Resolved [v0.9.1]** | `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`, `DELIV4` per client, 5-digit seq pad |
| 15 | Short `JOB` code list (6–10 chars) | **Open [Action: Kevin]** | Standardize slug rules |
| 16 | Time Machine Mac count & SSD sizes | **Open [Action: Kevin]** | Confirm before Vol 2 quota lock |
| 17 | Backblaze B2 monthly cap & ≥16 TB Cold Drive | **Open [Action: Kevin]** | Set billing alert + confirm Cold B3 upgrade (>5 TB) |
| 18 | R2 bucket (`bam-display` vs `bam-website-media`), token, Cody OK | **Open [Action: Rex/Cody/Kevin]** | Standardize one bucket; key by `PPID` |
| 19 | PR #23 resolver QC/privacy checks | **Open [Action: Eng]** | Patch before R2 cutover (`qc_status='pass' AND privacy_flags IS NULL`) |
| 20 | Business-wide `biz` registry format/issuer | **Open [Action: Kevin/Rose]** | Separate from media pipeline (`biz.item` + `biz.item_link`) |
| 21 | Dec 15 unclear prefixes (`UINS_`/`REOT_`/east-orange-gov) | **Open [Action: Kevin]** | Category hints only (`ids.intake.category_hint`), never IDs |
| 22 | November per-arrival IDs re-issue policy | **Resolved [v0.9.1]** | Crosswalk in `expired.retired_identifier`; re-issue only active web/client assets |
| 23 | Document status enum (18 statuses in SQL v0.9.1) | **Resolved [v0.9.1]** | Unified in `ids.document_version.status` CHECK |
| 24 | `id_service` Postgres writer role | **Resolved [v0.9.1]** | Granted in SQL v0.9.1 §20 |
| 25 | Retention register & periods | **Open [Action: Rose/Kevin]** | Draft tiered schedule before any permanent disposal |
| 26 | Unchecked PR #17 DBs, `keyframe_id`, `Receipt ID`, Dec 11 `loc_code` gen | **Open [Action: Eng]** | Read-only audit before declaring PR #17 empty |
| 27 | `matter_id`/Bates/exhibit | **Open [Action: Lenny]** | Records/legal track |
| 28 | Verify real Neon PostgreSQL version | **Open [Action: Eng]** | Run `SELECT version();` (v0.8 doc typo said `"Postgres 19"`) |

Item 5 of the follow-up guide was held at 10:21 AM ("5 may change based on current 3/4 above"). Kevin then settled the TT-ID details from 12:55 to 1:12 PM without adding a client code or ASN element to the TT-ID. This note treats the TT-ID as settled in the form recorded at 1:12 PM.

## 18. Conflicts between notes and the Decision Log

| Note | What it says | Decision Log / `v1.0.0-rc` | Used here |
| --- | --- | --- | --- |
| `02 Identifiers` 3.23, `04`, `19`, `20` | TT-ID format not decided *(prior drafts)* | Settled Dec 21 & finalized in `v0.9.1 / v1.0.0-rc` | `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (ISO 7064) |
| `02`, `20` *(prior drafts)* | `TT-` prefix with hyphen | No hyphen after `TT` (1:04 PM) | `TT{L}{NNNNN}-...` |
| `02` 3.18/3.22, `25` line 243 | Claimed `4Kp2` was a typo breaking `#A#A` / `digit-letter-digit-letter`; some drafts showed `4KP2` | Dec 11 digit-first pattern **`#Aa#`** (`digit-UPPER-lower-digit`) **matched `4Kp2`** (not a typo). Kevin locked uppercase **`4K2P`** at Dec 21, 10:21 AM; SQL `ids.place` accepts both `4K2P` and `4KP2` | `4K2P` (with `#Aa#` misread corrected) |
| `21` line 184 *(historical)* | `26 × 9,999 = 259,974` cap & `TT-{L}{NNNN}-{VVV}{C}{RRRRRRRR}` | Corrected later to Decision 1A fixed 5-digit `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` | `2,599,999` + `v1.0.0-rc` shape |
| `22` section 11 *(v0.8)* | Neon, PPID issuing for Myra, service location, offline issuing listed as open | All approved Dec 21, 10:21 AM | Updated in `22` `v1.0.0-rc` |
| `22` SQL *(v0.8)* | Missing `pipeline_version`, `client`, `client_delivery`, `priv.place_geo`, `opra.*`, `writer_lease` | Fixed in `22 Identifier Database Design.sql` (53 tables, 6 schemas) | Full 53-table DDL |
| `23` *(v0.8)* | Security hardening deferred (`F1`) | **Deferred until project completion** (Kevin, Dec 29, 2026) | [[23 Deferred Final Tasks]] |
| `09` *(prior draft)* | PPID exception limited to Myra | `id_service` may issue for Myra (10:21 AM) | Decision Log |
| Earlier chat examples | `TT0001A-KK7N3HEAE2`, `TT0001A-KKA5ZHEAE2` & CRC-32 mod 26/36 examples | Shape only; superseded by ISO 7064 Mod 37,36 | Verified ISO 7064 examples (`-Q`, `-N`, `-T`, `-A`, `-Z`, `-M`) |
