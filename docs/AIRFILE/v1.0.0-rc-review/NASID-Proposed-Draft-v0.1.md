# `NASID` — Proposed Draft Specification (`v0.1-draft` · For Kevin's Review Only)

> **STATUS: PROPOSED DRAFT — NOT IMPLEMENTED IN CODE YET.**
> Do **not** mint real `NASID` values or add `NASID` counters to production until Kevin reviews and signs off on the exact format rules in §6 below.

---

## 1. Purpose in the Larger Baron Records Management System

Under your two-level architecture (`20 Protocol and Pipeline Scope.md`), the **Baron Records Management System (`AIR`)** governs *everything* stored on `bamnas` and connected drives, while the **BAM Media Pipeline** sits inside it for drone/site media:

| Layer | Identifiers | What It Tracks |
| :--- | :--- | :--- |
| **BAM Media Pipeline** *(nested)* | `TT-ID`, `PPID`, `WEBID`, `IVID`, `CLIENT5`, `CKO` | Active aerial shoots, edits, website selections, public R2 renders, and client deliveries. |
| **Core Records, Legal & Archives** | `DOCID` / Paperless `ASN`, `ORQ`, `OPR`, `ARC` | Scanned paper, legal filings, contracts, OPRA productions, and sealed 90-day+ archives. |
| **NAS-Wide / Business-Wide Inventory (`NASID` — *this draft*)** | **`NASID`** (replaces placeholder `BIZ-`) | **Every other categorized item** across `bamnas` and personal/business shares: `K_Personal` photos/files, music/audio, software installers, templates, reference libraries, side projects, e-books, school files, and multi-business documents that aren't (yet) Paperless `DOCID`s or active BAM media runs. |

**Why `NASID` matters:**
- **Zero namespace collision:** Distinct from `PP-`, `TT`, `W-`, `DOC-`, `ORQ-`, `OPR-`, `ARC-`, and `CKO-`.
- **Instant human readability:** Looking at a single string tells you **whose/which business**, **what subject**, **what file type**, and **which sequential item** it is—without querying the database!
- **Global uniqueness + offline safety:** Including a **short UUID slice** prevents accidental collisions if two folders or devices ever sync out of order, while a **per-category sequential counter** keeps each category's numbering clean and countable.
- **Crosswalk without merging:** A file can hold a `NASID` (where it sits on `bamnas`) **and** link to a `DOCID`, `TT-ID`, or `ARC` via `biz.item_link` (by SHA-256) whenever it enters a specialized workflow.

---

## 2. Proposed Format Structure

### Recommended Format (Pattern A — Clean Hyphenated, Fixed-Width)

```text
{SCOPE}-{TYPE}-{UUID8}-{SEQ6}[-{C}]
```

Wait — separating **business/owner** vs. **subject category** makes two clear options for `{SCOPE}`:

| Variant | Pattern | Example (`Personal / Tax / PDF`) | Example (`BAM / Drone / Video`) | Chars |
| :--- | :--- | :--- | :--- | :-: |
| **A1 (Recommended — 2-token scope)** | **`{OWNER}{CAT}-{T}-{UUID6}-{SEQ6}-{C}`** *(or `{OWNER}-{CAT}-{T}-{UUID6}-{SEQ6}-{C}`)* | `KB-TAX-D-9F4K2M-000042-7` | `BAM-MKT-V-3Q8R1P-000105-K` | 24–25 |
| **A2 (Compact — single 2–3 char code)** | **`{CODE}-{T}-{UUID6}-{SEQ6}-{C}`** | `KB-D-9F4K2M-000042-7` | `MKT-V-3Q8R1P-000105-K` | 21–22 |

> **Why A1 is recommended over A2:** In A2, you can't tell *which business* owns a `FIN` or `MKT` file without opening the database. In **A1** (`{OWNER}-{CAT}-{T}-{UUID6}-{SEQ6}-{C}`), `KB-` immediately marks **personal**, `BAM-` marks **Baron Aerial Media**, and any future business gets its own **3-letter code** (`OPR`? no — avoid clash with OPRA `OPR-`! e.g. `OPH` for OPRAHouse, `EST` for Estate App, etc.), while the 3-letter `{CAT}` stays reusable across every business!

*(Optional check character `-{C}`: **ISO 7064 Mod 37,36** over `0–9A–Z`, matching every other checked ID in `v1.0.0-rc` — 100% single-character substitution catch, ~99.84% adjacent transposition catch.)*

---

## 3. Component Tables (Human-Readable & Disjoint)

### 3.1 `{OWNER}` — Personal (`KB`) or 3-Letter Business Code

| Code | Meaning | Notes |
| :---: | :--- | :--- |
| **`KB`** | Kevin Baron — **Personal records** (`K_Personal`) | 2 letters per your request (immediately distinct from 3-letter business codes!). |
| **`BAM`** | Baron Aerial Media LLC | Primary drone/media business. |
| **`OPH`** | OPRAHouse *(future)* | Uses `OPH` — **never `OPR`**, avoiding conflict with OPRA record IDs `OPR-YY-NNNNNN-C`! |
| **`SHU`** | Seton Hall / Education (`E_Education`) | Coursework, MLS/law school records. |
| **`EST`** | Estate Inventory *(if stored on NAS)* | Optional 3-letter business/project slot. |
| **`<3-LET>`** | Future entities | Approved & added to `biz.owner_code` table (3 uppercase `A–Z` letters; reserved blacklist: `DOC`, `ORQ`, `OPR`, `ARC`, `CKO`, `TMP`, `WEB`). |

### 3.2 `{CAT}` — 3-Letter Human-Readable Subject Category

| Code | Subject Category | Typical Items |
| :---: | :--- | :--- |
| **`TAX`** | Tax & IRS filings | Returns, W-2/1099s, receipts |
| **`FIN`** | Finance, banking & accounting | Statements, budgets, bookkeeping |
| **`LGL`** | Legal, contracts & disputes | Agreements, court docs, counsel notes |
| **`MED`** | Medical & health | EOBs, lab reports, prescriptions *(always `cloud_b_allowed = false` default)* |
| **`BEN`** | Benefits & insurance | Policies, claims, HR/benefit letters |
| **`GEN`** | General / uncategorized | Initial landing before re-categorizing |
| **`MKT`** | Marketing, web & branding | Copy, logos, brand kits, pitch decks |
| **`OPS`** | Operations & SOPs | Manuals, checklists, vendor specs |
| **`PRJ`** | Software / creative projects | Code bundles, templates, CAD, `.lrcat` archives |
| **`MUS`** | Music & personal audio | Tracks, stems, playlists, podcasts |
| **`PHO`** | Personal photo/video archives | Non-BAM family/personal media (`K_Personal`) |
| **`EDU`** | School / research / references | Syllabi, papers, readings, e-books |
| **`SYS`** | System / software installers | Drivers, ISOs, firmware, backups *(exclude secrets!)* |

### 3.3 `{T}` — Single-Letter File-Type Identifier

| Letter | File Class | Common Extensions |
| :---: | :--- | :--- |
| **`D`** | Document / text / PDF | `.pdf`, `.docx`, `.doc`, `.txt`, `.md`, `.rtf`, `.odt` |
| **`S`** | Spreadsheet / tabular data | `.xlsx`, `.xls`, `.csv`, `.ods`, `.parquet` |
| **`P`** | Presentation / deck | `.pptx`, `.ppt`, `.key`, `.odp` |
| **`I`** | Image / still / graphic | `.jpg`, `.jpeg`, `.png`, `.heic`, `.dng`, `.tif`, `.svg`, `.webp`, `.psd` |
| **`V`** | Video / motion | `.mp4`, `.mov`, `.mkv`, `.avi`, `.mxf` |
| **`A`** | Audio / music | `.mp3`, `.wav`, `.flac`, `.m4a`, `.aac`, `.ogg` |
| **`C`** | Container / archive | `.zip`, `.tar`, `.gz`, `.7z`, `.iso`, `.pst`, `.mbox` |
| **`E`** | Email / message | `.eml`, `.msg` |
| **`K`** | Code / config / structured data | `.py`, `.ts`, `.js`, `.json`, `.yaml`, `.sql`, `.html` |
| **`B`** | Binary / app / installer / CAD | `.exe`, `.dmg`, `.pkg`, `.msi`, `.stl`, `.obj`, `.glb`, `.db` |
| **`X`** | Unknown / other | Anything unmapped (routes to review) |

### 3.4 `{UUID6}` — Short Slice of the Item's UUIDv7

- **Source:** Last **6** hex/Crockford characters of the item's `biz_uid` (UUIDv7) — **NOT** the first 6!
  - **Why the *last* random bits instead of the *first*?** In UUIDv7, the first 12 hex characters are a **millisecond timestamp**, so two files inventoried in the same second share the exact same prefix! Taking the **tail 6 random characters** (uppercased, e.g., `9F4K2M` or hex `3E7A9C`) makes concurrent entries visually distinct and spreads entropy cleanly.
- **Note:** **6 hex chars** = $16^6 = 16,777,216$ values per category; **8 hex chars** = $16^8 \approx 4.3 \times 10^9$. Combined with `{SEQ6}` (guaranteed unique inside `{OWNER}-{CAT}` by DB counter), the full `NASID` is **collision-free**!

### 3.5 `{SEQ6}` — Per-Category Sequential Counter

- **Scope:** Independent counter per **`{OWNER}-{CAT}`** (so `KB-TAX` starts at `000001`, `KB-MED` starts at `000001`, `BAM-FIN` starts at `000001` — each holds **`1..999,999`** items!).
- **Alternative:** One counter per **`{OWNER}-{CAT}-{T}`** (separate count for docs vs spreadsheets inside `KB-TAX`), or one **global** `nasid_seq` across all categories so changing a file's category doesn't create gaps or renumbering!

---

## 4. Worked Examples

| Real-World Item | Proposed `NASID` (Variant A1) | Read It At A Glance |
| :--- | :--- | :--- |
| Kevin's 2025 federal tax return PDF | `KB-TAX-D-A7C3E1-000001-<C>` | Personal · Tax · Document · UUID slice `A7C3E1` · #1 in `KB-TAX` |
| Kevin's 2025 itemized expense CSV | `KB-TAX-S-4D90F2-000002-<C>` | Personal · Tax · Spreadsheet · UUID slice `4D90F2` · #2 in `KB-TAX` |
| Personal family photo in `K_Personal` | `KB-PHO-I-8B2E17-000042-<C>` | Personal · Photos · Image · #42 in `KB-PHO` *(not double-ingested in Paperless!)* |
| Personal music FLAC album track | `KB-MUS-A-11FA09-000105-<C>` | Personal · Music · Audio · #105 in `KB-MUS` |
| BAM vendor W-9 spreadsheet | `BAM-FIN-S-55C2D4-000018-<C>` | BAM · Finance · Spreadsheet · #18 in `BAM-FIN` |
| BAM marketing pitch deck | `BAM-MKT-P-902BC3-000007-<C>` | BAM · Marketing · Presentation · #7 in `BAM-MKT` |
| Seton Hall course syllabus PDF | `SHU-EDU-D-73AB61-000003-<C>` | Seton Hall · Education · Document · #3 in `SHU-EDU` |
| Windows installer ISO saved on NAS | `BAM-SYS-C-C44E82-000002-<C>` | BAM · System · Container/ISO · #2 in `BAM-SYS` |

*(Placeholder `<C>` will be computed by `iso7064_mod37_36_check()` once Kevin approves the exact final pattern.)*

---

## 5. Edge Cases & Trade-Offs to Watch

1. **Re-categorizing a file later:** `NASID` follows the core AIR immutability rule — **never rewrite an issued `NASID`!** If a file originally tagged `KB-GEN-D-9F4K2M-000014-<C>` is later reclassified as `TAX`, update its mutable `category` column in `biz.item` (and keep `KB-GEN-...` as its permanent immutable ID — or retire it via `alias` only if Kevin wants a fresh `KB-TAX-...`).
2. **Double-extension files & sidecars:** e.g., `archive.tar.gz` gets `C` (container); sidecars `.xmp`/`.srt` inherit parent linkage instead of burning standalone `NASID`s unless inventoried separately.
3. **Overlap with `DOCID` / `TT-ID`:** A BAM contract stored on `bamnas` **and** filed in Paperless has **one** `DOCID` (records lifecycle) and optionally **one** `NASID` (inventory row), linked in `biz.item_link` by SHA-256 — **never renamed into each other**.
4. **Length & filenames:** Variant A1 (`KB-TAX-D-A7C3E1-000001-7`) is **24–25 characters** — pure uppercase ASCII + hyphens, safe on Windows, macOS, Linux, SMB, CSVs, and Paperless custom fields!
5. **Sensitive categories (`MED`, `BEN`, `LGL`):** Automatically default `cloud_b_allowed = false` in `biz.item`.
6. **Prefix ambiguity:** Prefix `KB-` / `BAM-` / `SHU-` doesn't start with `PP-`, `TT`, `W-`, `DOC-`, `ORQ-`, `OPR-`, `ARC-`, or `CKO-`. Optional: add literal **`N-`**? Wait — *adding `N-` (`N-KB-TAX-D-...`)* makes regex matching trivial even if you add 50 future business codes (`re.fullmatch(r"^N-...")`), **OR** rely on the `biz.owner_code` allow-list! (See Question 2 below.)

---

## 6. Decisions Needed Before Implementing `NASID`

1. **Pattern:** Approve **A1 (`{OWNER}-{CAT}-{T}-{UUID6}-{SEQ6}-{C}`)** (recommended) or **A2** (single code, no separate business+subject)?
2. **Literal prefix:** Keep bare **`KB-TAX-...` / `BAM-FIN-...`** (shorter, cleaner), or prefix **`N-KB-TAX-...`** (100% unambiguous regex for automated scanners even with arbitrary future business codes)?
3. **UUID slice length & encoding:** **6 random tail hex chars** from UUIDv7 (`A7C3E1`, 16.7M space) or **8 chars**?
4. **Counter scope:** Per **`{OWNER}-{CAT}`** (your request: sequential counter per category, e.g., `KB-TAX` `000001..999999`), or per **`{OWNER}-{CAT}-{T}`** (separate count per file type inside each category)?
5. **Check digit:** Include trailing **ISO 7064 Mod 37,36** `-{C}` (recommended — matches `TT-ID`, `DOCID`, `ARC`, `ORQ`, `OPR`, `WEBID`, `CKO`), or omit it for shorter IDs?
6. **Starter code tables:** Confirm initial `{OWNER}` list (`KB`, `BAM`, `SHU`, `OPH`, `EST`) and `{CAT}` list (`TAX`, `FIN`, `LGL`, `MED`, `BEN`, `GEN`, `MKT`, `OPS`, `PRJ`, `MUS`, `PHO`, `EDU`, `SYS`).
