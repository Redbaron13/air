---
title: "Identifiers"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Identifiers

Back to [[00 Start Here]]

> [!IMPORTANT]
> **v1.0.0-rc Rules Applied Across This Note (See [[28 v0.9.1 Revision Rationale and Change Summary]]):**
> - **Check algorithm:** **ISO 7064 Mod 37,36** (pure `0-9A-Z`, 100% single-char typo detection) across `AIRID` (`AIR-`), `NASID` (`N-`), `TT-ID`, `WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, and `CKO`. Verified examples: `AIR-5F86A1E4-9-AA0001`, `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V`, `W-7KQ2M9XD-T`, `DOC-0000001-A`, `ARC-2026-00001-Z`, `CKO-3VJ8T4RP-M`. *(Supersedes v0.9 CRC-32 mod 26/36.)*
> - **`TT-ID` (Decision 1A):** `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, fixed 5-digit, natural A–Z sort, opaque 3-char Crockford `VVV`, neighbor rule dropped, `2,599,999` cap, zero rollover).
> - **`TMP`:** **Deprecated for new media** (legacy crosswalk only; `TT-ID` is sole pre-master ID).
> - **Website `PPID`:** `SEQ` expanded to **6 digits** (`000001–999999`); `ROLE` = `B` (Before), `A` (After) — no slash; `SHOOT` = **1-hour slots × 4** (max 4 visits/hr + `capture_utc` in DB, **NO `mtime` fallback**); unified `_1920w` / `_1080p` / `_thumb` / `_proof` renditions; `id_service` delegated minting.
> - **`CLIENT5`:** `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`, `DELIV4` per client, 5-digit seq pad always, 30-day link.
> - **`WEBID`:** **Internal-only** (never on public site or client deliveries).
> - **Dec 11 `location_id` note:** `#Aa#` *was* in the Dec 11 patterns (`4Kp2` matched it); uppercase capacity is **202,800** with `#AA#` or **135,200** without (`#A#A`, `A#A#`).
> - **PR #17 `PP-DOC-...` link label:** Explicitly **retired** into the read-only `expired` schema. (Also note PR #17 sample `3UO5` was 4 chars vs `<TAIL6>`.)

This note lists every ID type found in the sources: the Dec 2 AIRFILE spec (`AIRFILE-Instruction.md` section 3), Draco's `bamid` spec v2.1.4, PPI v1.3 (Dec 9), the Dec 11 decisions, the Dec 8 cutover plan, Rose's records files, and PR #17 (`pipeline/air/pp_ids.py`, `airfile/repository.py`, `airfile/bamid.py`, `docs/AIRFILE/Identifier-Repository.md`).

## 1. Summary table

| ID | Format | Example | Minted by | Check letter |
| --- | --- | --- | --- | --- |
| **`AIRID` (`AIR-`)** | `AIR-{UUID8}-{C}-{LL}{NNNN}` (21 chars; `AA0001..ZZ9999`, `6,759,999` cap) | `AIR-5F86A1E4-9-AA0001` | `id_service` / `airfile/airid.py` | ISO 7064 Mod 37,36 (split) |
| **`NASID`** | `N-{T}-{UUID6}-{SEQ6}-{C}` (`bamnas` drive ONLY) | `N-D-A7C3E1-000001-<C>` | `id_service` / `airfile/nasid.py` | ISO 7064 Mod 37,36 |
| IntakeTag | UUIDv7 | `01a23808-f1c0-73c1-9e47-b2d05f86a1e4` | `bamid` | None (UUID) |
| content_id | 64 hex chars, SHA-256 of the bytes | SHA-256 value | `bamid hash` | None |
| TMP *(deprecated)* | Legacy crosswalk only — replaced by `TT-ID` for new media | `TMP-A0001-AA-26N18-KQ7P-0N0001N` (historical) | Legacy only | Legacy CRC-32 |
| WEBID | `W-XXXXXXXX-C` (internal-only) | `W-7KQ2M9XD-T` | `bamid` / `id_service` | ISO 7064 Mod 37,36 |
| Derivative | `<WEBID>_<rendition>.<ext>` (internal; public uses `PPID` + `_1920w`/`_1080p`/`_thumb`/`_proof`) | `W-7KQ2M9XD-T_1920w.webp` | Render job | Parent WEBID checked |
| IVID | `<WEBID>_IV<NN>` | `W-7KQ2M9XD-T_IV00` | Frame job | Parent WEBID checked |
| DOCID | `DOC-NNNNNNN-C` (7 digits = Paperless ASN) | `DOC-0000001-A` | `bamid` / `id_service` | ISO 7064 Mod 37,36 |
| DOC version | `<DOCID>.V<NN>-<STATUS>` | `DOC-0000042-P.V03-SIGNED` | Records filing job | Parent DOCID checked |
| Paperless ASN | 1 to 9,999,999; barcode text `ASN0000001` | `ASN0000042` | `bamid` counter `record_asn` | None of its own |
| ORQ | `ORQ-YY-NNNN-C` | `ORQ-26-0001-J` | `bamid` / `id_service` | ISO 7064 Mod 37,36 |
| OPR | `OPR-YY-NNNNNN-C` | `OPR-26-000001-4` | `bamid` / `id_service` | ISO 7064 Mod 37,36 |
| ARC | `ARC-YYYY-NNNNN-C` | `ARC-2026-00001-Z` | `bamid` / `id_service` | ISO 7064 Mod 37,36 |
| job_id | `BAM-<CLIENT>-<JOB>`, personal `PER-...` | `BAM-HAINESPORT-LISTING` | `bamid` / `id_service` (Kevin approves names) | None |
| Delivery set | `<job_id>_D<NN>` | `BAM-HAINESPORT-LISTING_D01` | `bamid` delivery job | None |
| `CLIENT5` delivery file | `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}` (5-digit seq pad always; 30-day link) | `HARB9-LIST-AB12_00001.jpg` (illustrative) | Delivery job | None |
| Check-out (CKO) | `CKO-XXXXXXXX-C` | `CKO-3VJ8T4RP-M` | `bamid checkout` | ISO 7064 Mod 37,36 |
| run_id | UUIDv7 | same shape as IntakeTag | `bamid` | None |
| plan_id | SHA-256 of the sorted plan list | 64 hex chars | `bamid plan` | None |
| Website PPID (merged, v1.0.0-rc) | `PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}\|-C{NN}][_{RENDITION}]`; `SEQ` 6 digits (`000001–999999`), `B`/`A` (no slash), 1-hr slots × 4 | `PP-EOHL-K4P2-NG636-V000001` (illustrative) | `id_service` delegated minting (Myra oversees) | None |
| PPI v1.3 (Dec 9 interim) | Superseded layout (`L001`, `YYMMDD`, 4-digit `SEQ`) | `PP-EOHL-L001-260412-V0001` | Historical | None |
| PP- pre-pipeline permanent (PR #17) | `PP-<PROJECT>-<PLACE>-<SHOOT>-<KIND_CODE><SEQ4>-<TAIL6>`. **Retired** to read-only `expired` schema | `PP-AA-0000-261211-PHO0001-3UO5` *(note: `3UO5` is 4 chars vs `<TAIL6>`)* | Was AIR `prep scan`; `media-review mint-ppid` | None |
| PP- link on AIRFILE codes (PR #17) | `PP-` + existing code. **Retired** into read-only `expired` schema (N15 [K]) | `PP-DOC-0000001-A` (retired pattern) | Retired | Inherits the code's letter |
| `TT-ID` (pipeline tracking, v1.0.0-rc) | `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, fixed 5-digit, natural A–Z sort, opaque 3-char Crockford `VVV`, cap `2,599,999`, zero rollover) | `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V` | `id_service` (Myra oversees) | ISO 7064 Mod 37,36 |
| location_id (place_code) | random 4-char alternating; uppercase inside website PPIDs (202,800 w/ `#AA#`, 135,200 w/o) | `K4p2`, `4Kp2`; uppercase `K4P2`, `4K2P` (see 3.18) | AIR `place_assign.py` / media-review | None |
| Pipeline cluster ID | `L` + 6 chars | `L7K9A2B` | AIR `group location` | None |
| shoot_id | `DDY##` even years, `YDD##` odd years; **1-hour slots × 4** (max 4 visits/hr + `capture_utc` in DB, NO `mtime` fallback) | `NG636`, `7NG36` | AIR `place_assign.py` / media-review | None |
| AIR temp_id | kind letter + token + timestamp + subfolder + seq | `P3UO5_11D26191545-AA001` | AIR `prep scan` | None |
| AIR compiled_id | compiled asset ID | `11D26-001Y1WPHOA01-3UO5` | AIR `id` | None |
| AIR copy_id | width tier + token + suffix | `1T6-3UO5-I10` | AIR `derive` | None |
| November per-arrival ID | `TP...` arrival form | `TPN7KKA00-A001AA26N18-KQP7N0N001N` | November contract (legacy) | CRC, repeated letter |
| Receipt ID | UUID per intake arrival | [U] | AIRFILE engine | None |
| matter_id | `{FORUM}-{YYYY}-{id}` | `OAL-2026-01234` | Proposal (Rose naming) | None |
| Bates | matter token + 6 digits | `OAL01234-000001` | Assigned at production (Rose) | None |
| exhibit_id | exhibit label | `D-12` | On the produced version | None |

Retired: `REC-NNNNNNN-C` (Rose records v2; nothing minted), `TMP` (deprecated for new media in v0.9.1/v1.0.0-rc; legacy crosswalk only), and PR #17 `PP-` pre-pipeline IDs plus the `PP-DOC-...` link label (retired into the read-only `expired` schema per Kevin Dec 21, N15). "PermID" is now `WEBID` (internal-only). All other IDs (`AIRID`, `NASID`, `CATID`, `TT-ID`, `PPID`, `WEBID`, `IVID`, `CLIENT5`, `CKO`, `ASN`, `DOCID`, `ORQ`, `OPR`, `ARC`) remain **100% active**.

## 2. Check-character rule: ISO 7064 Mod 37,36 [v1.0.0-rc]

Every checked ID (`TT-ID`, `WEBID`, `DOCID`, `ORQ`, `OPR`, `ARC`, `CKO`) uses **ISO 7064 Mod 37,36** over the pure alphanumeric alphabet `0-9A-Z` (replacing the superseded v0.9 CRC-32 mod 26/36 scheme, which missed some substitutions/transpositions).

1. Strip hyphens and uppercase the ID payload (excluding the trailing check character).
2. Run ISO 7064 Mod 37,36 (`p = 36`; for each char value `v` in `0..35`, `s = p + v; if s > 36: s -= 36; p = (s * 2) % 37`).
3. Check value is `(37 - p) % 36`, mapped to `0-9A-Z`, appended after a final hyphen.

```python
_ALPHA = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
def check_char(id_without_check: str) -> str:
    s = id_without_check.replace("-", "").upper()
    p = 36
    for ch in s:
        v = _ALPHA.index(ch)
        t = p + v
        if t > 36:
            t -= 36
        p = (t * 2) % 37
    return _ALPHA[(37 - p) % 36]

assert check_char("TTA00001-H4C7E3S3E") == "B"  # TTA00001-H4C7E3S3E-B
assert check_char("TTA00002-H4CF5KZNW") == "V"   # TTA00002-H4CF5KZNW-V
assert check_char("W-7KQ2M9XD") == "T"          # W-7KQ2M9XD-T
assert check_char("W-M4TR8ZB2") == "H"          # W-M4TR8ZB2-H
assert check_char("DOC-0000001") == "A"         # DOC-0000001-A
assert check_char("DOC-0000042") == "P"         # DOC-0000042-P
assert check_char("ORQ-26-0001") == "J"         # ORQ-26-0001-J
assert check_char("OPR-26-000001") == "4"       # OPR-26-000001-4
assert check_char("ARC-2026-00001") == "Z"      # ARC-2026-00001-Z
assert check_char("ARC-2026-00002") == "X"      # ARC-2026-00002-X
assert check_char("CKO-3VJ8T4RP") == "M"        # CKO-3VJ8T4RP-M
```

ISO 7064 Mod 37,36 catches 100% of single-character substitutions and ~99.84% (`1,258/1,260`) of adjacent transpositions (e.g., `TTA00001-H4C7E3SLM-U` and `TTA00001-H4C7E3SML-U` share check char `U`). It is typo detection, not integrity proof — **SHA-256** is the integrity check. *(Historical note: superseded v0.9 CRC-32 mod 26 produced `W-7KQ2M9XD-I`, `DOC-0000001-H`, `ORQ-26-0001-K`, `OPR-26-000001-I`, `ARC-2026-00001-K`, `CKO-3VJ8T4RP-W`; those are retained only as historical records of pre-v0.9.1 drafts.)*

## 3. Each ID in full

### 3.1 IntakeTag (UUIDv7)
- **Format:** `xxxxxxxx-xxxx-7xxx-yxxx-xxxxxxxxxxxx`, version digit 7, RFC 9562.
- **Example:** `01a23808-f1c0-73c1-9e47-b2d05f86a1e4`.
- **Minted by:** `bamid`. **When:** first thing on arrival in any pipeline, before the hash.
- **Purpose:** names one arrival of one file. Two arrivals of the same bytes get two IntakeTags and one content_id.
- **Links:** to content_id, to the ID minted next, or `duplicate_of`.
- **Stored:** registry only. Internal only.
- **Note:** Rose's sample `ff446e2c-...-443c-...` is a version 4 UUID and should not be used as the model.

### 3.2 content_id (SHA-256)
- **Format:** 64 hex characters, the SHA-256 of the file bytes.
- **Minted by:** `bamid hash`. **When:** right after the IntakeTag, before any ID.
- **Role:** the idempotency key. Bytes already in the registry get a `locations` row, never a second ID.
- **Stored:** registry. Links every ID for those bytes.

### 3.3 TMP (legacy media processing ID — DEPRECATED for new media)

> [!WARNING]
> **Deprecated in v0.9.1 / v1.0.0-rc.** Do **not** mint `TMP` for new media. **`TT-ID` (section 3.23) is the sole pre-master ID.** `TMP` is documented below for **legacy crosswalk only**.

`TMP-{batch}-{pos}-{YYMDD}-{LLDL}-{seq with check}`

| Part | Meaning | Rules |
| --- | --- | --- |
| batch | Letter + 4 digits | `A0001` to `X9999`, then `a0001` to `x9999`. `Y`, `Z`, `y`, `z` reserved for training and tests |
| pos | Position in batch, two letters | `AA` = 1, `DV` = 100, `XB` = 600 |
| YYMDD | Capture date | Two-digit year, month letter (J F R A M E Y G S O N D), day. Unknown: `00U00` |
| LLDL | Kevin's four-character block | Letter, letter, digit, letter |
| seq with check | 5 digits + sequence letter, check letter inserted after first digit | Sequence letters N to Z, then A to M |

- **Example [V in spec]:** `TMP-A0001-AA-26N18-KQ7P-0N0001N`.
- **Minted by:** `bamid mint --kind media` (repo: `airfile/media_ids.py`). **When:** after the hash check, media only, not companions (sidecars link with `companion_of`).
- **Counters:** `media_batch` (479,952 batches), `media_global_seq` (1 to 2,599,974), `media_training_batch` (39,996), `media_training_seq` (separate). Warns at 80 percent.
- **Batch size [K]:** 5 to 600, ideally 5 to 100. Under 5 refused (exit 4) unless `--force-small` (decision 10).
- **Case:** `A0001` and `a0001` are the same name on SMB, so batch folders are `<run_id>_<batchid>`.
- **Lifetime:** stays in the registry forever; retired from use (not deleted) when a WEBID is issued.
- **Links:** IntakeTag, WEBID (`promoted_to`), batch, run.
- **Stored:** registry; originals in `G_OriginalMedia/` (decision 8 asks whether the TMP renames files; default: no, the camera name stays on the original).
- **Legacy conflict:** the Dec 8 cutover plan found that all 80 November per-arrival example IDs passed their CRC checks but none were accepted by the December AIRFILE TMP parser. It proposes an additive crosswalk, no renaming.

### 3.4 WEBID (finished-master ID — INTERNAL-ONLY) [K format; v1.0.0-rc internal-only]
- **Format:** `W-XXXXXXXX-C`. 8 random characters from Crockford base32 (`0123456789ABCDEFGHJKMNPQRSTVWXYZ`, no I, L, O, U) plus ISO 7064 Mod 37,36 check character.
- **Examples:** `W-7KQ2M9XD-T`, `W-M4TR8ZB2-H`.
- **Minted by:** `bamid` / `id_service`, CSPRNG, redraw on hit against the `webids` table. Repo `airfile/bamid.py` uses prefix `W` [V].
- **When [K]:** on the finished master, before derivatives, including client-only work never published.
- **Links:** `TT-ID` (`promoted_to`), `PPID`, `CLIENT5`, job_id, derivatives, IVIDs, delivery sets (`delivered_in`).
- **Visibility:** **INTERNAL-ONLY — NEVER on public site or client deliveries.** Public assets use `PPID`; client deliveries use `CLIENT5`. Not access control.
- **Stored:** masters in `L_Library/Managed/<job_id>/masters/` [P]; derivatives and deliveries in `M_Medialibrary/current/<job_id>/` [P].
- **Doc wording:** `W-` is confirmed [K, Dec 21, N6]; older `WEB-...` mentions in `docs/AIRFILE/Identifier-Repository.md` are doc typos.

### 3.5 Derivatives
- **Format:** Internal `<WEBID>_<rendition>.<ext>`; public `PPID` uses unified suffixes **`_1920w` / `_1080p` / `_thumb` / `_proof`**. No check character of its own.
- **Suffixes:** none (master), `_1920w` (still width, general `_<N>w`), `_1080p` (video height, general `_<N>p`), `_thumb`, `_crop-<W>x<H>`, `_proof`, `_IV<NN>`.
- **Example (internal):** `W-7KQ2M9XD-T_1920w.webp`.
- **Order when stacked [P]:** WEBID, `_IV<NN>`, `_crop-...`, `_proof`, size.
- **Made by:** render job (R1) at S9, then registered through `bamid`.
- **Links:** `derivative_of` parent WEBID.
- **Stored:** `M_Medialibrary/`. Rebuildable, so excluded from cold.

### 3.6 IVID (video interval frame) [K concept, P table]
- **Format:** `<WEBID>_IV<NN>`. `00` is always the poster frame [K].
- **Table [P]:** 01 to 16 fixed times (0:01 to 30:00), 20 = first frame, 21 to 29 = 10 to 90 percent, 30 = last frame, 31 to 89 reserved, 90 to 99 manual picks.
- **Default render set [K, Dec 21, N7]:** 00, 03, 04, 07, 09, 20, 25, 29 (spec set approved).
- **Code (Dec 8 procedures):** the AIRFILE 3.0.0 "Extract IVIDs" worker uses poster, 5 s, 10 s, 30 s, 60 s, start, midpoint, 90 percent. This is close to but not the same list as the spec default set. Flagged as a small mismatch.
- **Links:** `interval_of` parent WEBID; exact timestamp and frame number stored.

### 3.7 DOCID and versions [Rose owns; K concept]
- **Format:** `DOC-NNNNNNN-C`. The 7 digits are the Paperless ASN, so the Paperless search box, the ASN barcode on paper and the registry share one number.
- **Examples:** `DOC-0000001-A`, `DOC-0000042-P` (ISO 7064 Mod 37,36).
- **Minted by:** `bamid mint --kind record`, counter `record_asn` (1 to 9,999,999). Paperless auto-ASN stays off.
- **When:** after the hash check, documents only.
- **Versions:** `<DOCID>.V<NN>-<STATUS>`. Statuses: `DRAFT`, `REVIEW`, `FINAL`, `SIGNED`, `FILED`, `SERVED`, `PRODUCED`, `EVID`, `COURT`, `SUPERSEDED`, `VOID` *(plus Dec 21 requested statuses: working draft, final draft, submitted, received, processed, responded to, documented, graded)*. At most one `is_final = Y` per DOCID.
- **Paperless mapping:** each version is its own Paperless document with the same `doc_id` custom field, linked by a `family` Document Link. The ASN sits on V01 only. V01 is never deleted. A withdrawn version is `VOID`. The ASN stays reserved even in trash. Never "merge as versions".
- **Filename (Rose):** `YYYY-MM-DD_{domain}_{party-or-matter}_{DOCTYPE}_{desc}_V03_SIGNED_DOC-0000042-P.pdf`.
- **Links:** `version_of`, `supersedes`, job_id, matter_id, WEBID (`cites`), ARC (`member_of`).
- **Stored:** Paperless; registry `documents`, `doc_versions`.

### 3.8 Paperless ASN and barcode serials
- **Format:** integer; barcode text such as `ASN0000001` (Code 39 in the repo, per README).
- **Counter:** `record_asn`, owned by `bamid`. ASN is unique including trash [V in spec].
- **Dec 11 Option A [V]:** inventory existing ASNs, including trash, before pairing. In production, pre-reserve serials at label print only after that inventory is recorded as `cutover_inventory`. A reserved serial stays `reserved` until the first verified barcode scan; a typed family id does not bind it. The scan sets `bound` and `first_hash`. Pilot reservation works without the inventory.
- **Dec 8 procedures:** label key gives stable IDs; 2 to 50 labels per sheet; spoiled labels marked Void; a missing expected barcode, multiple ASNs, a void label or an unknown serial sends the file to review.
- **Minted by:** the AIRFILE labels module (`airfile/labels.py`) through the issuer. **Stored:** labels table, Paperless ASN field, paper label.

### 3.9 ORQ (OPRA request)
- **Format:** `ORQ-YY-NNNN-C`. Example `ORQ-26-0001-J` (ISO 7064 Mod 37,36). Counter `orq_seq_<YY>`, 9,999 per year.
- **Minted by:** `bamid mint --kind opra-request` when Kevin logs a request he filed.
- **Fields:** agency, custodian, date submitted, request text, statutory deadline, extensions, status, GRC complaint number.
- **Links:** all OPR records (`received_under`).
- **Access:** Kevin, `svc-opra`, and `svc-rose` (kept **with audit**, per Kevin Dec 21, Decision 5).

### 3.10 OPR (OPRA record received)
- **Format:** `OPR-YY-NNNNNN-C`. Example `OPR-26-000001-4` (ISO 7064 Mod 37,36). Counter `opr_seq_<YY>`, 999,999 per year.
- **Minted by:** `bamid mint --kind opra-record`, auto on drop into `R_OPRA/OPRARepositoryIntake/`.
- **Dec 2 spec:** one per file received *(superseded)*.
- **Dec 11 Option B [V] & N2 [K, Dec 21]:** one per received production (ORQ plus delivery). Two productions of the same bytes get two OPRs and one content row. Replaying a closed production mints nothing.
- **Stored:** `R_OPRA/records/<ORQ>/`; OPRA schema `opra.*` in **self-hosted PostgreSQL 16 on bam-core-02** (HPE backup; `R_OPRA/_admin/opra.sqlite` superseded as primary).

### 3.11 ARC (archives) [K]
- **Format:** `ARC-YYYY-NNNNN-C`. One per-year counter `archive_seq_<YYYY>` (99,999) shared by media and records.
- **Examples:** `ARC-2026-00001-Z`, `ARC-2026-00002-X` (ISO 7064 Mod 37,36).
- **Minted by:** `bamid mint --kind archive` on container registration or package sealing.
- **Package folder:** `ARC-YYYY-NNNNN-C_{scope}`, scope `job_<job_id>`, `matter_<matter_id>`, `term_<term>`, `year_<YYYY>`, `drive_<label>`.
- **Links:** members (`member_of`), `supersedes`.

### 3.12 job_id, delivery set, and `CLIENT5` delivery files
- **job_id:** `BAM-<CLIENT>-<JOB>`; personal `PER-...`. Existing IDs kept. `bamid` / `id_service` mints from a name Kevin types and approves (Decision 7 [K, Dec 21]). No check character.
- **Delivery set:** `<job_id>_D<NN>`. Lists its WEBIDs internally in the registry and `delivery.json`. Private. Made by the `bamid` delivery job (D1) when a delivery is built.
- **`CLIENT5` (client delivery filename — confirmed v1.0.0-rc):** **`{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`**
  - `CLIENT5`: 5-char client code assigned at client intake.
  - `JOB` (optional): short 6–10 char job code.
  - `DELIV4`: random 4-char delivery ID, **scoped per client**.
  - `-S{NN}` (optional): set ID for multi-set deliveries (e.g., map + source photos share a set ID).
  - `_{SEQ}`: **5-digit zero-padded sequence always** (`00001`–`99999`).
  - **Default link lifetime:** **30 days** [K, Dec 21, Decision 20]. **`WEBID` never appears in client deliveries.**

### 3.13 Check-out ID (CKO) [P]
- **Format:** `CKO-XXXXXXXX-C`, same generator and alphabet as WEBID. Example `CKO-3VJ8T4RP-M` (ISO 7064 Mod 37,36).
- **Minted by:** `bamid checkout` (T4), one per check-out.
- **Folder:** `W_WorkDir/Active/CKO-3VJ8T4RP-M_BAM-HAINESPORT-LISTING/`.
- **Links:** source IDs (`checked_out_as`), SHA-256 at check-out, new revision at check-in (`checked_in_as`).

### 3.14 run_id and plan_id [P]
- **run_id:** UUIDv7 per `bamid` run. **plan_id:** SHA-256 of the sorted list of (content_id, path, kind). Committing the same plan twice mints nothing the second time.

### 3.15 PPI (interim pre-pipeline ID, Dec 9) 
Source: `rok/PPI-v1.md` (PPI v1.3, Dec 9, 2026).
- **Format:** `PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}|-C{NN}][_{RENDITION}].{ext}`
- **Parts:** PROJECT 3 to 5 letters (draft list: EOHL, KUZU, OAK41, ORGC, MUNN, TELE, RE01...); LOC `L001` up, numbered in order first seen; SHOOT capture date `YYMMDD`, one shoot per LOC per day; ROLE one letter (V, S, P, M, B, A, T, E); SEQ 4 digits, global, never reused.
- **Example:** `PP-EOHL-L001-260412-V0001`.
- **Minted by:** Myra only ("Nobody else mints a PPI"). media-review RULES.md says "No PPI IDs yet ... until Kevin approves PPI v1.3."
- **Purpose:** interim IDs for website and project media until AIRFILE/`bamid` is approved and running. Kept as a searchable alias on the new WEBID later. Kevin confirmed on Dec 21, 2026 that the PPID is the website reference and a precursor to the BAM ID [K].
- **Stored:** `myra/ppi/media.csv` (master). Checked Dec 21: the file has a header row only, so no PPI has been issued in that register [V].
- **Approval:** Uni's site photo map notes PPI v1.3 approval was still pending. On Dec 21, 1:11 AM ET, Kevin chose v1.3 for the use it follows for the pipeline, and merged it with the Dec 11 location and shoot codes. The `L001` and `YYMMDD` codes in the v1.3 examples are replaced in website PPIDs (see 3.22).

### 3.16 PP- pre-pipeline permanent IDs (PR #17), retired in v0.7

**Kevin, Dec 21, 1:11 AM ET [K]:** PR #17's PP-IDs should be placed into an expired or outdated repository for future use. Nothing is deleted. As of the read-only check on Dec 21, 2026, 0 of 120 media-review items have a `pp_id`, and `myra/ppi/media.csv` has 0 data rows [V], so no PR #17 PP- IDs were found in those two places to move. Other PR #17 stores (AIR `identifier_registry`, JSON exports) were not checked [U].

Sources: `docs/AIRFILE/Identifier-Repository.md` (effective Dec 12, 2026), `pipeline/air/pp_ids.py`, README section 3.
- **Prefix rule:** every pre-pipeline permanent identifier generated across AIR, media-review and AIRFILE is hard-encoded with `PP` at the front.
- **Format:** `PP-<PROJECT>-<PLACE>-<SHOOT>-<KIND_CODE><SEQ4>-<TAIL6>`.
- **Examples:** `PP-AA-0000-261211-PHO0001-3UO5` (sample file — **note: `3UO5` is 4 chars vs `<TAIL6>`**); `PP-EASTORAN-K4P2-NG636-PHO0001-A9F3C1` (README).
- **Kind codes:** PHO, VID, MOD, OTH, KFM, LOC, PLC, SHT, OVL, CAS, CPY, CMP, DOC, ARC, TMP, WEB, ORQ, OPR, CKO.
- **Tail:** first 6 hex of the file SHA-256, or a supplied unique value, or a hash of the parts.
- **Minted by:** AIR `prep scan`; media-review `mint-ppid --owner-myra` (populates `media_items.pp_id`, audit log, `exports/identifier-repository.json`).
- **Case:** tokens are upper-cased by `_clean_token` [V in code], so a mixed-case place code such as `K4p2` becomes `K4P2` inside the PP ID.
- **Stored:** SQLite `Database/tempID.db` table `identifier_registry`; PostgreSQL `identifier_registry`; JSON exports.

### 3.17 PP- link on AIRFILE codes (PR #17) — EXPLICITLY RETIRED

**Explicitly retired** into the read-only `expired` schema in the identifier database plus a dated export (Kevin, Dec 21, 9:29 AM ET, N15 [K]). `airfile/repository.py export_identifiers` previously wrote `pp_id` = `"PP-" + code` (for example `PP-DOC-0000001-A` or `PP-TMP-...`); that link label is no longer emitted or used. See [[20 Protocol and Pipeline Scope]] and [[13 Open Decisions]] N15.

### 3.18 location_id (place_code) and pipeline cluster ID (Dec 11)
- **location_id:** random 4-character code for one established place, mixed case, alternating letters and digits. Type 1 letter-first (`A#a#`, `a#A#`, `a#a#`, `A#A#`, example `K4p2`). Type 2 digit-first (`#a#A`, `#A#a`, `#aA#`, `#Aa#`, example `4Kp2`). Reused when the normalized place name matches or the cluster already has a code.
- **Pipeline cluster ID:** `L` + 6 characters, from GPS clustering (150 m). Stays on the asset and is used in compiled filenames.
- **Assigned by:** AIR `group location` / `place_assign.py`, or media-review `regroup` / `merge-locations`. All new codes issued; old code databases cleared per N16 [K, Dec 21].
- **Factual correction (v0.9.1 / v1.0.0-rc):** `#Aa#` **was** in the Dec 11 digit-first patterns, so the documented example `4Kp2` matched it. Going forward, uppercase digit-first follows the alternating pattern `4K2P` [K, Dec 21 follow-up 13]. Uppercase capacity is **202,800** with `#AA#` included, or **135,200** with alternating-only (`#A#A`, `A#A#`).

### 3.19 shoot_id (Dec 11, corrected v0.9.1 / v1.0.0-rc)
- **Format:** even years `DDY##`; odd years `YDD##`. `DD` encodes day of year as two letters (AA = Jan 1, NG = Dec 11 in a non-leap year). `Y` = last digit of year. `##` = **1-hour slots × 4** (max 4 visits per hour; e.g. 9:00 = `36`, slots `36–39`).
- **Examples:** `NG636` (Dec 11, 2026, 9:00, first visit); `7NG36` (Dec 11, 2027).
- **Source time:** capture timestamp only; **`capture_utc` stored in DB; NO `mtime` fallback**. Captures within 600 seconds on that date share a code.

### 3.20 AIR working IDs (PR #17 README)
- **temp_id:** local library working handle, for example `P3UO5_11D26191545-AA001`. Minted by `prep scan`.
- **compiled_id:** final grouped asset ID for website manifests and derivative folders, for example `11D26-001Y1WPHOA01-3UO5`. Minted by `pipeline.air id`. On `main`, `assign_ids()` compiles assets with `location_id` and confidence >= 0.7, without requiring review [V in code].
- **copy_id:** width-tier derivative ID, for example `2D4-A1B2-I10` (2D4 = 2560, 1T6 = 1600, 6M7 = 800, 3M2 = 320).
- **keyframe_id:** listed as an `identifier_registry` kind; format not documented in the files read [U].

### 3.21 Legacy and other IDs
- **November per-arrival ID:** for example `TPN7KKA00-A001AA26N18-KQP7N0N001N`. Kept as an alias; never reassigned. (Dec 8 cutover plan p. 8.)
- **Receipt ID:** one receipt UUID per intake arrival (cutover plan). Format not verified [U].
- **Delivery key:** operator-chosen key for one upstream delivery event (Dec 8 procedures). Not minted.
- **matter_id, Bates, exhibit_id:** Rose naming proposal. Matter prefixes and Bates style are a team follow-up for Lenny.

### 3.22 Website PPID, merged format (Kevin, Dec 21, 2026, 1:11 to 1:33 AM ET) [K]

`PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}|-C{NN}][_{RENDITION}]`

| Part | Source | Rule |
| --- | --- | --- |
| `PP-` | PPI v1.3 | Website PPID prefix. Kevin: "PP- for website and TT for tracking" (1:33 AM ET) |
| `PROJECT` | PPI v1.3 | 3 to 5 letter project code (draft list: EOHL, KUZU, OAK41, ORGC, MUNN, TELE, RE01...). Kevin confirms the list |
| `LOC` | Dec 11 `location_id` | 4 characters, alternating letters and digits, **all uppercase** (Kevin approved uppercase, 1:33 AM ET). Letter-first such as `K4P2`, digit-first such as `4K2P` (see 3.18) |
| `SHOOT` | Dec 11 `shoot_id` | 5 characters: `DDY##` in even years, `YDD##` in odd years. `##` is **1-hour slots × 4** (max 4 visits/hr + `capture_utc` in DB, NO `mtime` fallback) |
| `ROLE` | PPI v1.3 | V finished video, S source still, P finished photo, M map or 3D, **B before, A after** *(no slash!)*, T virtual tour, E edited render |
| `SEQ` | v0.9.1 / v1.0.0-rc | **6 digits (`000001–999999`)**, global across all PPIDs, never reused *(raised from 4-digit `9,999` cap)* |
| `-F{NN}` / `-C{NN}` | PPI v1.3 | Frame or clip pulled from a video, added to the parent video's ID |
| `_{RENDITION}` | v0.9.1 / v1.0.0-rc | Unified rendition suffix: **`_1920w` / `_1080p` / `_thumb` / `_proof`** |

- **Example (illustrative):** `PP-EOHL-K4P2-NG636-V000001`. `K4P2` and `NG636` are the documented Dec 11 examples. They are not verified assignments for East Orange.
- **Parent links and registry columns:** unchanged from PPI v1.3 (`parent_pp_id`, `variant_of`, `size_variant`, QC, approval, privacy, R2 key, and the rest of `myra/ppi/media.csv`).
- **Meaning of a shoot:** a v1.3 shoot was one site on one day. A Dec 11 shoot is one visit, using **1-hour slots × 4** (max 4 visits/hr). Two visits to the same site on the same day get different shoot codes.
- **Separators:** neither Dec 11 code contains a hyphen, so the hyphens still split the ID cleanly.
- **Capacity of the location code [V]:** mixed case 540,800 (alternating-only); all uppercase **202,800** with `#AA#` included or **135,200** with alternating-only (`#A#A`, `A#A#`). Still far more than will be needed, and avoids case mix-ups on case-insensitive file systems such as Windows.
- **Case inside the PPID:** lookups must use the uppercase form. The old mixed-case Dec 11 codes (`K4p2`) are the same location written in uppercase (`K4P2`).
- **Minter:** **`id_service` delegated minting** (Myra oversees; Kevin, Dec 21 follow-up item 7). `mint-ppid` is repurposed to mint this format via `id_service`, writing the location code in uppercase. PR #17's code already upper-cases tokens in `_clean_token` [V in code].
- **Registry columns for the new codes:** `myra/ppi/locations.csv` and `shoots.csv` were built for `L001` and `YYMMDD`; new PostgreSQL tables hold the Dec 11 codes (N16 [K]).

### 3.23 TT-ID, pipeline tracking ID [v1.0.0-rc]

- **Format:** **`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`** (20 characters total, fixed 5-digit, natural **A–Z sort**).
  - `TT`: fixed pipeline-tracking prefix (no hyphen after `TT`).
  - `{L}{NNNNN}`: letter `A`–`Z` **before** 5 digits (`00001`–`99999` under `A`, `00000`–`99999` under `B`–`Z`; `TTA00000` reserved) for natural A–Z sorting. **`2,599,999` cap**; zero rollover.
  - `-`: hyphen separating sequence from version+random.
  - `{VVV}`: opaque 3-character Crockford base32 pipeline-version ID (looked up in the pipeline version table).
  - `{RRRRRR}`: 6 random Crockford base32 characters.
  - `-{C}`: **ISO 7064 Mod 37,36** check character (`0-9A-Z`). *(The Dec 21 opposite-type neighbor rule is dropped.)*
- **Verified examples (fixed 5-digit, Decision 1A):** `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V`.
- **Purpose [K]:** sole pre-master ID tracking every item run through the BAM media pipeline (replacing deprecated `TMP`). An item already run keeps its `TT-ID`; no new `TT-ID` is issued for it.
- **Minter:** `id_service` (Myra oversees and modifies if necessary [K, Dec 21 follow-up 6]).
- **Relation to website PPIDs & WEBID:** a file can have a `TT-ID`, a `PPID`, and later an internal `WEBID` (and `CLIENT5` on client deliveries). Linked in the crosswalk, never renamed into each other.
- **Issued so far:** none.

### 3.24 Duplicates and versions under a TT-ID [K, Dec 21, N14]

**Approved staged approach [K, Dec 21, 9:29 AM ET]:** `D001` / `V001` labels are stored in a **registry column** (not appended to the `TT-ID` string):
1. **Exact byte copy (same SHA-256):** gets no new ID. It is recorded as an additional copy of the existing `TT-ID`.
2. **Different bytes, relationship unknown:** gets its own `TT-ID`, and may be flagged as a possible relative of an earlier item if it looks alike or shares a source. It is not labeled `D` or `V` yet.
3. **Relationship confirmed** by a person, or by a record that the file was exported from a known parent: `D001` (non-byte-identical duplicate, e.g. re-download/recompress) or `V001` (version, e.g. edit/crop/grade) is recorded in the registry column under the original `TT-ID`.

### 3.25 AIRID (`AIR-`) — system-wide universal file/record ID (v1.0.0-rc, locked 2026-12-29)

- **Format:** **`AIR-{UUID8}-{C}-{LL}{NNNN}`** (**21 chars** total).
  - `AIR-`: Literal namespace prefix (zero collision with any active or retired AIR prefix).
  - `{UUID8}`: Last 8 uppercase hex chars of the full RFC 9562 UUIDv7 (full 32-hex UUIDv7 stored in `ids.air_record` / `air_uid`).
  - `{C}`: **ISO 7064 Mod 37,36** check character (`0-9A-Z`) splitting `{UUID8}` and `{LL}{NNNN}`, computed over `AIR{UUID8}{LL}{NNNN}` (100% single-char substitution, ~99.84% adjacent transposition).
  - `{LL}{NNNN}`: Natural A→Z sorting counter in exact **10,000-file segments** (`AA0001..AA9999`, `AB0000..ZZ9999`; `AA0000` reserved; **`6,759,999` cap**).
- **Verified examples** (using UUIDv7 `01A23808F1C073C19E47B2D05F86A1E4`):
  - `seq=1`: `AIR-5F86A1E4-9-AA0001`
  - `seq=9999`: `AIR-5F86A1E4-J-AA9999`
  - `seq=10000`: `AIR-5F86A1E4-G-AB0000`
  - `seq=6759999`: `AIR-5F86A1E4-C-ZZ9999`
- **Role boundary (vs. `NASID`):**
  - **`AIRID` (`AIR-`)** = system-wide across the **entire Baron RMS** (`bamnas`, Mac/PC, SD cards, Paperless, external cold drives, OneDrive/Google/Dropbox, Backblaze B2, Cloudflare R2).
  - **`NASID` (`N-{T}-{UUID6}-{SEQ6}-{C}`)** = strictly for durable files stored on **`bamnas` only** (`biz.*` tables).
- **Active ID preservation:** Adding `AIRID` does **not** retire any active domain ID (`TT-ID`, `PPID`, `WEBID`, `IVID`, `CLIENT5`, `CKO`, `ASN`, `DOCID`, `ORQ`, `OPR`, `ARC`, `NASID`, `CATID`). Only `TMP-`, legacy `REC-`, and PR #17 `PP-DOC-...` / `PP-...-<TAIL6>` are retired.
- **Implementation:** `airfile/airid.py` (unit tests: `airfile/test_airid.py`), PostgreSQL table `ids.air_record` in `22 Identifier Database Design.sql` (`53` tables total).

## 4. Links between IDs

Links are append-only. A wrong link is closed by a new row with `rel` prefixed `void:`, never deleted. `bamid resolve <any-id>` prints the graph.

| rel | From to |
| --- | --- |
| `duplicate_of` | IntakeTag to content_id |
| `companion_of` | sidecar file to TMP |
| `promoted_to` | TMP to WEBID |
| `derivative_of` | derivative to WEBID |
| `interval_of` | IVID to WEBID |
| `version_of` | DOC version to DOCID |
| `supersedes` | ARC to ARC, DOC version to DOC version |
| `member_of` | any ID to ARC |
| `delivered_in` | WEBID to delivery set |
| `cites` | DOCID to WEBID |
| `received_under` | OPR to ORQ |
| `checked_out_as` / `checked_in_as` | ID to CKO; CKO to new revision |

## 5. How website PPIDs, TT-IDs, PR #17 PP- IDs and WEBID relate (v1.0.0-rc)

| Point | Website PPID (v1.0.0-rc) | TT-ID (pipeline tracking) | PR #17 PP- (retired) | AIRFILE (internal/permanent) |
| --- | --- | --- | --- | --- |
| Shape | `PP-EOHL-K4P2-NG636-V000001` (illustrative) | `TTA00001-H4C7E3S3E-B` | `PP-AA-0000-261211-PHO0001-3UO5` (`3UO5` is 4 chars vs `<TAIL6>`) | `WEBID` `W-7KQ2M9XD-T` (internal-only); `TMP` deprecated |
| Place | Dec 11 `location_id`, uppercase, `K4P2` | In DB / `priv.place_geo` | place code such as `K4P2`, or `0000` | Linked in DB |
| Shoot | Dec 11 `shoot_id`, `NG636` (1-hr × 4) | `capture_utc` in DB (no `mtime` fallback) | `YYMMDD` or Dec 11 shoot code | Linked in DB |
| Role | one letter (`V,S,P,M,B,A,T,E`) | Registry metadata | 3-letter kind code | n/a |
| Minter | `id_service` delegated minting (Myra oversees) | `id_service` (Myra oversees) | Retired | `bamid` / `id_service` |
| Status | Decided & scrubbed (v1.0.0-rc) | Decided & scrubbed (v1.0.0-rc) | Retired into read-only `expired` schema (incl. `PP-DOC-...`) | Permanent internal registry IDs |

**Kevin, Dec 21, 2026 [K]:** the PPID exists so the website can launch before the full BAM pipeline runs, and the website uses the stored PPID as its reference to fill media into the right places. It is a precursor to the BAM ID issued later, minted via `id_service` delegated minting (Myra oversees). When the BAM ID is issued, the PPID is kept as a searchable alias linked to it. See [[19 Website PPID Reference]].

**Kevin, Dec 21, 1:11 to 1:33 AM ET [K]:** merge PPI v1.3 and the Dec 11 codes into one. Keep the v1.3 layout and put the Dec 11 location and shoot format inside it. PR #17's PP-IDs (including the `PP-DOC-...` link label) are retired into the read-only `expired` schema; `mint-ppid` is repurposed for the merged format via `id_service`. `PP-` is for the website, `TT` (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`) is for pipeline tracking. The business-wide identifiers are a separate registry under the full protocol. See [[20 Protocol and Pipeline Scope]].

Resolved in v0.7–v1.0.0-rc:
1. **Format.** Website PPIDs use the merged format in 3.22 with 6-digit `SEQ`, `B`/`A` (no slash), 1-hr slots × 4, unified `_1920w` / `_1080p` / `_thumb` / `_proof` renditions.
2. **Location and shoot codes.** Dec 11 `location_id` (uppercase; `4K2P` pattern) and `shoot_id` (`capture_utc`, no `mtime` fallback) go inside the PPID.
3. **Delegated minting.** `id_service` mints website PPIDs (Myra oversees); `mint-ppid` repurposed.
4. **TT-ID format & D/V labels.** `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, ISO 7064 Mod 37,36, neighbor rule dropped, `2,599,999` cap, zero rollover); staged `D001`/`V001` in registry column.
5. **Retired PR #17 schema.** Read-only `expired` schema plus dated export; `PP-DOC-...` link label retired too.
6. **New code tables.** All new codes issued; old code databases cleared (N16 [K]).

## 6. Public vs private [K steering]

| Item | Public site | Client | Internal |
| --- | --- | --- | --- |
| Published derivatives | Yes | Yes | Yes |
| WEBID text | **No** (v0.9.1: PPID filenames only) | **No** (`CLIENT5-...` only) | Yes |
| Unpublished masters, client proofs | Never | Private signed link only | Yes |
| Delivery set ID | Never | Client email and delivery page | Yes |
| IntakeTag, TMP, DOCID, ORQ, OPR, ARC, CKO, run_id | Never | Never (except DOCID on Kevin's own paperwork to that client) | Yes |
| GPS and serials | Stripped | By preset | Kept in originals |
