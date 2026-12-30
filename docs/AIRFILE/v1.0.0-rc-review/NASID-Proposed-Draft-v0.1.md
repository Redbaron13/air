# `NASID` & `CATID` — Locked Specification (`v1.0` · Implemented)

> **STATUS: LOCKED & IMPLEMENTED (`airfile/nasid.py` + `tools/catid_admin.py` + `22 Identifier Database Design.sql`).**
> All 6 design decisions locked by Kevin on 2026-12-29: `N-{T}-{UUID6}-{SEQ6}-{C}`, **T2** (`TAX-TY{YY}`), **Hybrid** (`M1` originals MUST be tagged + `M2` managed copies auto-generated with 240-char path guard), editable `biz.catid` allow-list + `default_nas_folder`, ISO 7064 Mod 37,36 check char, and starter owners incl. `RBR` & `WBRB`.

---

## 1. Why Splitting `NASID` and `CATID` Is Much Better

| Concept | Purpose | Mutable? | Example |
| :--- | :--- | :---: | :--- |
| **`NASID`** | Permanent identity of **one file** added to `bamnas`, counted **by file type `{T}`** regardless of subject/business. | **NO** *(immutable forever)* | `N-D-A7C3E1-000001-<C>` *(Doc #1)*<br>`N-S-4D90F2-000001-<C>` *(Spreadsheet #1)* |
| **`CATID`** | Human-readable **category / container / course / tax-year** label(s) attached to that file. | **YES** *(add/retag freely, audited)* | `SHU-INDL7550` · `KB-TAX2025` · `BAM-FIN` · `SHU-FIN` |

**Three huge wins from decoupling:**
1. **Zero stale IDs when you re-categorize:** Drop a PDF today, reclassify it from `KB-GEN` to `BAM-TAX2025` six months later — its `NASID` **never lies or goes stale**!
2. **Multi-category files with ZERO duplication:** Your 2025 Seton Hall tuition receipt PDF is **one file on disk** with **one `NASID`**, tagged with **both** `CATID`s **`SHU-FIN`** AND **`KB-TAX2025`**!
3. **Clean separation of counters:** Each file type (`D`, `S`, `P`, `I`, `V`, `A`, `C`, `E`, `K`, `B`, `X`) has one simple monotonic counter on `bamnas` (`000001..999999`, or wider if ever needed).

---

## 2. Exact Proposed Formats

### 2.1 `NASID` (Immutable File Identity)

```text
N-{T}-{UUID6}-{SEQ6}-{C}      (Recommended — 19 chars, 100% unambiguous regex)
```
*(Compact alternate without leading `N-`: `{T}-{UUID6}-{SEQ6}-{C}` — 17 chars.)*

- **`N-`** — Literal namespace prefix (so scanners never confuse `D-...` or `C-...` with `DOC-`, `CKO-`, or future codes).
- **`{T}`** — Single-letter file type:
  | Letter | Class | Extensions |
  | :---: | :--- | :--- |
  | **`D`** | Document / PDF / text | `.pdf`, `.docx`, `.doc`, `.txt`, `.md`, `.rtf`, `.odt` |
  | **`S`** | Spreadsheet / tabular | `.xlsx`, `.xls`, `.csv`, `.ods`, `.parquet` |
  | **`P`** | Presentation / deck | `.pptx`, `.ppt`, `.key`, `.odp` |
  | **`I`** | Image / still / graphic | `.jpg`, `.jpeg`, `.png`, `.heic`, `.dng`, `.tif`, `.svg`, `.webp`, `.psd` |
  | **`V`** | Video / motion | `.mp4`, `.mov`, `.mkv`, `.avi`, `.mxf` |
  | **`A`** | Audio / music | `.mp3`, `.wav`, `.flac`, `.m4a`, `.aac`, `.ogg` |
  | **`C`** | Container / archive | `.zip`, `.tar`, `.gz`, `.7z`, `.iso`, `.pst`, `.mbox` |
  | **`E`** | Email / message | `.eml`, `.msg` |
  | **`K`** | Code / config / structured | `.py`, `.ts`, `.js`, `.json`, `.yaml`, `.sql`, `.html` |
  | **`B`** | Binary / installer / CAD | `.exe`, `.dmg`, `.pkg`, `.msi`, `.stl`, `.obj`, `.glb`, `.db` |
  | **`X`** | Unknown / other | Anything unmapped (routes to review) |
- **`{UUID6}`** — **Last 6** random hex chars of the item's UUIDv7 (NOT the first 6 timestamp chars, so concurrent files look visually distinct!).
- **`{SEQ6}`** — Sequential counter **per file type `{T}`** across `bamnas` (`D` has `000001..999999`, `S` has `000001..999999`, `A` has `000001..999999`, etc.).
- **`{C}`** — Trailing **ISO 7064 Mod 37,36** check character (`0–9A–Z`, 100% single-char substitution catch, ~99.84% adjacent transposition catch — matches `TT-ID`, `DOCID`, `ARC`, `ORQ`, `OPR`, `WEBID`, `CKO`).

### 2.2 `CATID` (Flexible Human Category / Container Tag)

```text
{OWNER}-{SCOPE}
```
- **`{OWNER}`:** **`2–4` uppercase `A–Z` letters** — `KB` (Kevin Personal · `K_Personal`), `BAM` (Baron Aerial Media LLC · `B_BAM`), `RBR` (Red Baron Rides), `WBRB` (Works By Red Baron), `SHU` (Seton Hall · `E_Education`), `OPH` (OPRAHouse — never `OPR`, avoiding clash with OPRA `OPR-`), `EST` (Estate Inventory), plus optional NAS workspace owners `DEV` (`D_Development`) and `INF` (`I_Infrastructure`). *(All editable via simple UI/CLI. `WBRB-` is safe alongside `WEBID` `W-XXXXXXXX-C` because `WBRB-` has 4 letters before the hyphen.)*
- **`{SCOPE}`:**
  - **General category (3 letters):** `TAXGEN`, `FIN`, `LGL`, `MED`, `BEN`, `GEN`, `MKT`, `OPS`, `PRJ`, `MUS`, `PHO`, `EDU`, `SYS`.
  - **Course ID (`SHU`):** Normalized `[A-Z0-9]{4,10}` (spaces/hyphens stripped), e.g., **`SHU-INDL7550`**, **`SHU-LAWS6012`**.
- **Tax Year (`TAX`) — LOCKED T2:** **ALWAYS *Tax Year* (period income/deductions belong to), NEVER filing year!**
  - **`KB-TAX-TY25`** / **`BAM-TAX-TY25`** *(explicit `TY` label — e.g., 2025 return filed Apr 2026 or amended 2027 → `TAX-TY25`!)*
  - Multi-year / timeless tax docs (EIN letter, POA) → **`KB-TAX-GEN`** / **`BAM-TAX-GEN`**.
  - Metadata always stores `tax_year`, `filing_date`, and `filing_year` separately so you can query by either!
- **Sensitivity & Backup Split (Decision 3A, locked `2026-12-29`):** Any file carrying a `MED`, `BEN`, `LGL`, `FIN`, `OPRA`, or `TAX*` `CATID` automatically sets `cloud_b_allowed = false` (`cloud_ai_allowed = false` — blocks **unencrypted external Cloud AI / public R2** only). **ALL durable files default to `backup_b2_required = true`** (client-side encrypted `restic` → Backblaze B2 with **`60-day` object lock**); **`backup_b2_encrypted`** flips `true` **only** after snapshot verification via `mark_backup_verified()`.

---

## 3. Worked Examples (One File = One `NASID` + 1 or More `CATID`s)

| File (Human Name Preserved!) | `NASID` *(immutable)* | Attached `CATID`(s) *(searchable tags)* |
| :--- | :--- | :--- |
| `2025-Federal-1040-Signed.pdf` *(filed Apr 2026)* | `N-D-A7C3E1-000001-<C>` | `KB-TAX2025` *(primary)* |
| `2025-Itemized-Expenses.csv` *(for TY 2025)* | `N-S-4D90F2-000001-<C>` | `KB-TAX2025` |
| `2025-Amended-1040X.pdf` *(filed 2027)* | `N-D-C91E04-000002-<C>` | `KB-TAX2025` *(right beside the original!)* |
| `INDL7550-Syllabus-Fall2026.pdf` | `N-D-73AB61-000003-<C>` | `SHU-INDL7550` |
| `SHU-Tuition-Receipt-2025.pdf` | `N-D-61BC04-000004-<C>` | **`SHU-FIN` + `KB-TAX2025`** *(1 file, 2 `CATID`s!)* |
| `BAM-2025-Return.pdf` *(filed Mar 2026)* | `N-D-88FA10-000005-<C>` | `BAM-TAX2025` |
| `Family-Beach-2026.JPG` | `N-I-8B2E17-000001-<C>` | `KB-PHO` |
| `Track01.flac` | `N-A-11FA09-000001-<C>` | `KB-MUS` |

*(Placeholder `<C>` will be computed by `iso7064_mod37_36_check()` once Kevin approves §6.)*

---

## 4. Direct Answer: **Filename vs. Metadata vs. Database Lookup**

> **Short answer:** **Originals are NOT renamed to bare opaque IDs.** An ID by itself tells *you* nothing — the filename stays human-readable, the **database** is the master map from every ID to the exact `bamnas` path, and **non-destructive metadata / optional suffix** makes it searchable right from Finder/Explorer too.

### 4.1 Three Layers Compared

| Strategy | Disk Filename | Preserves Original SHA-256? | Human-Readable? | Survives Copy Outside DB? |
| :--- | :--- | :---: | :---: | :---: |
| **M1 — Original filename untouched + DB index *(Recommended for originals)*** | `INDL7550-Syllabus.pdf` | **YES (100%)** | **YES (100%)** | Via sidecar JSON / DB lookup |
| **M2 — Keep readable name + append `__<NASID>` *(Optional for managed copies)*** | `INDL7550-Syllabus__N-D-73AB61-000003-7.pdf` | **YES** *(bytes unchanged!)* | **YES** | **YES (instant Explorer/Spotlight search!)** |
| **M3 — Embed inside PDF/XMP/EXIF bytes** | `INDL7550-Syllabus.pdf` | **NO** *(mutates bytes → breaks SHA-256!)* | YES | YES *(never do this to originals!)* |
| **M4 — Replace filename with bare ID** | `N-D-73AB61-000003-7.pdf` | YES *(bytes unchanged)* | **NO** *(opaque!)* | YES *(bad UX for humans!)* |

### 4.2 Recommended Rule Across the Whole System
- **Original / personal files (`G_OriginalMedia`, raw scans, `K_Personal` drops):** **M1** — keep original human filename untouched. Record `NASID`, `CATID`(s), `DOCID`/`TT-ID` crosswalk, `sha256`, and **exact `bamnas` path (`nas_share`, `nas_rel_path`)** in Postgres (`biz.item` + `biz.item_catid`) + write a **tiny `.air.json` sidecar** (or NAS-wide SQLite/Obsidian export) so nothing is trapped inside Postgres alone!
- **Managed copies / sorted folders (if Kevin wants IDs visible in filenames):** **M2** — keep the readable name and append `__<NASID>` (e.g., `INDL7550-Syllabus__N-D-73AB61-000003-7.pdf`). **Never** use **M3** (alters original bytes/SHA-256) or **M4** (unreadable bare ID).
- **Public / Client / Archive lanes (unchanged from `v1.0.0-rc`):**
  - Public R2 CDN → `PP-{PROJ}-{LOC}-{SHOOT}-{ROLE}{SEQ}[_{REN}]`
  - Client ZIP → `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`
  - Sealed Archives → `ARC-2026-00001-Z/files/<original names>` + `manifest.sha256`

### 4.3 Search by ANY Identifier → Exact `bamnas` Location

```mermaid
flowchart LR
    Q["Search ANY key:<br/>NASID · CATID · DOCID · ASN<br/>TT-ID · PPID · WEBID · ORQ/OPR<br/>ARC · SHA-256 · Filename"] --> IDX["Unified Lookup View<br/>(ids.lookup + biz.item_lookup)"]
    IDX --> R1["Exact NAS Location<br/>nas_share + nas_rel_path"]
    IDX --> R2["All Attached CATIDs<br/>e.g. SHU-FIN + KB-TAX2025"]
    IDX --> R3["Linked Pipeline IDs<br/>DOCID / ASN / TT-ID / ARC / SHA-256"]
    IDX --> R4["Read-Only Exports<br/>Obsidian · readonly_dashboard.py · CSV"]
```

Example: Typing **`KB-TAX2025`** returns *every* 2025 tax document with its exact `bamnas` folder path (even if one sits in `SHU/`, one in `BAM/`, and one in `K_Personal/`); typing **`N-D-61BC04-000004-?`** or **`SHU-Tuition-Receipt-2025.pdf`** finds that exact single file instantly with all of its linked IDs!

---

## 5. Minimal Database Tables (`biz.*` — Not Created Yet)

- **`biz.nasid_counter(file_type char(1) PRIMARY KEY, next_val bigint)`** — 11 simple counters (`D`, `S`, `P`, `I`, `V`, `A`, `C`, `E`, `K`, `B`, `X`).
- **`biz.item(nasid, biz_uid uuidv7, file_type, sha256, original_filename, nas_share, nas_rel_path, byte_size, cloud_b_allowed, tax_year, filing_date, ...)`**
- **`biz.catid(catid PRIMARY KEY, owner_code, scope_code, label, default_nas_folder, default_cloud_b_allowed, active)`** *(allow-list prevents typos like `INDL7500` vs `INDL7550`; editable via simple admin interface — deprecating sets `active = false`, never deletes used tags or rewrites issued `NASID`s!)*
- **`biz.item_catid(nasid, catid, is_primary, assigned_by, assigned_at)`** *(many-to-many!)*
- **`biz.item_link(nasid, target_id_uid, relation)`** *(crosswalks to `DOCID`, `TT-ID`, `PPID`, `ARC` by SHA-256 without merging!)*

---

## 6. Decision Status

1. **`NASID` format:** **LOCKED** — **`N-{T}-{UUID6}-{SEQ6}-{C}`** (19 chars, literal `N-` prefix).
2. **Tax year `CATID` style:** **LOCKED — T2** (**`KB-TAX-TY25`** / **`BAM-TAX-TY25`**, always *Tax Year*, never Filing Year).
3. **On-disk filename rule:** **LOCKED — Hybrid** (**M1** originals untouched on disk, **MUST be tagged with ≥1 active `CATID`** + optional `.air.json` sidecar; **M2** managed copies auto-generate `<stem>__<NASID><ext>` with a **240-char Windows `MAX_PATH` guard**).
4. **`CATID` allow-list:** **LOCKED — Yes** (`biz.catid` with `default_nas_folder` so folder moves never break IDs).
5. **Check digit on `NASID`:** **LOCKED — Yes** (trailing **ISO 7064 Mod 37,36** `-{C}`).
6. **Starter tables, folders & multi-tag links (`2026-12-29`):** **LOCKED** — `{OWNER}` starter set: `KB`, `BAM`, `RBR`, `WBRB`, `SHU`, **`RU` (Rutgers)**, **`EDU` (Other Schooling)**, `OPH`, `EST`, `DEV`, `INF` (`V_Ventures/` holds `RBR`/`WBRB`/`OPH`/`EST`, strictly separate from `R_OPRA/`). Canonical `default_nas_folder` paths populated under existing shares (`tools/scaffold_nas_folders.py` dry-run first). Multi-`CATID` `M2` copies use **`5B-Link`** (`create_secondary_links()`: relative symlinks with `.airlink.json` fallback on unprivileged Windows/SMB/exFAT).
