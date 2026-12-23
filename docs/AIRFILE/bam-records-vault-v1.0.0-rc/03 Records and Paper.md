---
title: "Records and Paper"
version: 0.9.2
date: 2026-12-22
status: "Revised v0.9.2 — aligned with real Paperless-ngx mechanics (Note 29)"
owner: roK
---

# Records and Paper

Back to [[00 Start Here]]. See **[[29 Paperless-ngx Integration Architecture]]** for the full API-first architecture, container dependencies, and real Paperless-ngx quirks.

> [!IMPORTANT]
> **v0.9.2 Paperless-ngx Fixes Applied:**
> - **API-first intake (`staging/` → `svc-records` → REST API):** Never drop un-minted files directly into `paperless/consume/` (bypasses `D0–D2` and suffers SMB `inotify` misses!).
> - **V02 ASN rescan crash fixed:** Paperless enforces a hard `UNIQUE` DB constraint on `archive_serial_number` (including Trash!). `svc-records` sends `archive_serial_number` for V01 (`reserved`) only; V02+ rescans upload **without** `archive_serial_number` (`parent_asn` + `doc_id` in Custom Fields).
> - **Tika + Gotenberg required** for `.docx`, `.xlsx`, `.eml`, and `.msg`.
> - **Original vs PDF/A hash split:** `ids.document_version.sha256` stores original bytes (`checksum`); `pdfa_sha256` stores OCR'd PDF/A (`archive_checksum`). Verify `bamnas` Paperless is on SHA-256 (not legacy MD5!).
> - **Trash & backup safety:** `EMPTY_TRASH_DELAY=90`, persistent `PAPERLESS_EMPTY_TRASH_DIR`, and nightly `document_exporter` (metadata + custom fields + originals + PDF/A).
> - **`K_Personal` single-copy rule:** Paperless copies files into `MEDIA_ROOT`, so non-document/personal media in `K_Personal` is tracked in `biz.item`, **not** double-ingested into Paperless!

## Scope

Documents (xlsx, csv, docx, doc, PDF) and scanned paper get a separate Paperless-ngx pipeline and ID scheme from media [K, Dec 2]. Owner of the records area: Rose. IDs: [[02 Identifiers]] sections 3.7 and 3.8.

## Records pipelines

| Path | Lands in | Trigger | Job |
| --- | --- | --- | --- |
| Current records | `paperless/staging/kevin-drop/`, `paperless/staging/scanner-0x/`, cloud `inbox/` → `svc-records` → **Paperless REST API** *(never raw un-minted `consume/`!)* | Every 15 min, 7:00 AM to 10:00 PM ET | I3, records filing job |
| Historical records | `T_Transfer/historical-records/` | On demand, after Kevin approves a source list | I4 |
| Historical paper | Scanner staging folders | Batches Kevin picks | I4 |
| Full drives (documents part) | `T_Transfer/full-drives/<label>-<date>/` | On demand | I2 split, then I4 |

**Stages (Rose D0 to D7):** D0 land (IntakeTag), D1 hash (duplicates stop with a location row), D2 mint (new DOCID or a version of an existing one), D3 consume, D4 verify stored bytes, D5 classify, D6 close, D7 legal production when needed.

Files that look like versions of one document are proposed as one DOCID family. Kevin confirms in batches.

## Paper scanning standard (Rose)

- Scan to **PDF/A, 300 dpi, with OCR** (searchable text). Bitonal for clean black-and-white text; color when color carries meaning. One file per document; multipage documents stay in one file. (Rose records policy v1; kept in force by records v2.)
- Print ASN labels from the counter before scanning. Record box and folder in `physical_location`; paper box index in `A_Archives/paper/box-index.csv`.
- **Paper is not shredded until the retention register says so and the scan passes:** `content_id` recorded, page count matches, spot check of first, last and one interior page. Privileged paper and `originals/` still need written sign-off. (Rose records policy v1, records v2 section 5.)

## ASN labels: Dec 11 physical records Option A [V]

1. Inventory existing Paperless ASNs, including trash, before pairing.
2. In production mode, pre-reserve serials at label print only after that inventory is recorded as `cutover_inventory`.
3. A reserved serial stays `reserved` until the first verified barcode scan. A typed family id does not bind it. The scan sets `bound` and `first_hash`.
4. Pilot reservation still works without a Paperless inventory.

A scan whose ASN barcode matches an existing DOCID is a new version of that DOCID: **`svc-records` intercepts it in `staging/scanner-0x/` and uploads it via REST API *without* `archive_serial_number`** (writing `parent_asn` & `doc_id` to Custom Fields instead), avoiding Paperless's hard `UNIQUE` DB crash on `archive_serial_number`! The paper label keeps V01's ASN.

## Versions

- One DOCID per document family; each version `.V<NN>-<STATUS>`.
- Each version is its own Paperless document with the same `doc_id`, linked by `family`. Native Paperless versions keep metadata on the root, so they are used only for a scanner rescan of the same paper [R].
- ASN on V01 only. V01 never deleted. Withdrawn version = `VOID`. ASN stays reserved even in trash.
- Never "merge as versions". If two DOCIDs are one document, the later one is retired into `prior_ids`, never reused.
- Never rotate or delete PDF pages on `SIGNED`, `FILED`, `PRODUCED`, `EVID` or `COURT` versions.

## Storage paths

Paperless storage paths `{domain}/{created_year}/...`; legal `legal/{matter_id}/...`; tax by tax year, not filing year (a 2019 return filed in 2020 lives under `tax/2019/`).

## Paperless settings the design relies on [U on bamnas — verify in pre-flight!]

- `PAPERLESS_CONSUMER_POLLING_INTERVAL=30` (v3+) / `PAPERLESS_CONSUMER_POLLING=30` (v2.x) — required fallback over SMB/CIFS
- `PAPERLESS_CONSUMER_DELETE_DUPLICATES=false` (dedup handled in `D1` before REST upload)
- `PAPERLESS_ARCHIVE_FILE_GENERATION=auto` (track `checksum` → `sha256` and `archive_checksum` → `pdfa_sha256` separately!)
- `PAPERLESS_EMPTY_TRASH_DIR` on persistent Vol 2 mount + **`EMPTY_TRASH_DELAY=90`** (note: Trash dir keeps originals only; nightly `document_exporter` required for metadata/PDF/A!)
- `PAPERLESS_TIKA_ENABLED=true` + Apache Tika & Gotenberg sidecars (required for `.docx`, `.xlsx`, `.eml`, `.msg`)
- `PAPERLESS_CONSUMER_BARCODE_SCANNER=ZXING` (use `staging/scanner-0x/` interception rather than blind auto-ASN on `consume/`)
- Workflows (`Document Added`/`Updated` → Webhook to `id_service`) preferred over legacy `PAPERLESS_POST_CONSUME_SCRIPT`
- Verify SHA-256 checksum migration (`0016_sha256_checksums`) is active on `bamnas` (legacy v2.x used MD5!)
- **Do NOT click "Merge as versions"** in the Paperless UI — preserves independent `paperless_id` per `.V<NN>-<STATUS>` version!

## Not done (records side)

No ASN counter in production, no custom fields, no intake folders created, access cutback and snapshots on `paperless` not done, no backup target chosen, no restore test, no retention register, whether existing Paperless holds real documents unknown (decision 19). The two Paperless staging containers on the Windows host were `unhealthy` in the Dec 11 to 12 audit.

## Emails

Decision 9: emails as records (EML or MSG into Paperless) or left in the mailbox with a link. Default: only emails Kevin tags.
