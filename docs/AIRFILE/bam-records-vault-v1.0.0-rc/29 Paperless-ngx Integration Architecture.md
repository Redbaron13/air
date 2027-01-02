---
title: "Paperless-ngx Integration Architecture"
version: 0.9.2
date: 2026-12-22
status: "Revised v0.9.2 — grounded in actual Paperless-ngx runtime mechanics"
owner: roK
---

# Paperless-ngx Integration Architecture

Back to [[00 Start Here]]. Related: [[03 Records and Paper]], [[05 OPRA]], [[17 Access and Go-Live Security Gate]], [[22 Identifier Database Design]], [[26 Revised AIRFILE Specification (BAM Media Pipeline)]].

## 1. Bottom-Line Feasibility Verdict

**Can Paperless-ngx function inside the BAM pipeline scope?**
**Yes — with 7 targeted architectural changes.** As originally drafted in v0.8–v0.9, Paperless-ngx would **silently stall, crash on ASN rescans, bypass `DOCID` minting, fail on Office/email files, break hash joins on older v2.x releases, and duplicate `K_Personal` storage.**

---

## 2. Seven Critical Gaps Between v0.8/v0.9 Design & Actual Paperless-ngx Behavior

| # | What BAM v0.8/v0.9 Assumed | How Paperless-ngx Actually Functions | Failure Mode If Unchanged | v0.9.2 Fix |
| :-: | :--- | :--- | :--- | :--- |
| 1 | Direct user/scanner drops into `paperless/consume/` (`17` Gate 1) | Paperless polls `consume/` and ingests **immediately**, before external scripts run. Over **SMB/CIFS**, Linux `inotify` often **fails to fire** inside Docker! | Bypasses `D0` (`IntakeTag`), `D1` (SHA-256), `D2` (`DOCID` mint); files dropped over SMB sit forever or get read mid-write. | **Never drop un-minted files into `consume/`.** Stage into `paperless/staging/kevin-drop/` and `scanner-0x/`. `svc-records` hashes → mints `DOCID` → uploads via **REST API** (`POST /api/documents/post_document/`). Set `PAPERLESS_CONSUMER_POLLING_INTERVAL=30` (v3+) / `PAPERLESS_CONSUMER_POLLING=30` (v2.x) as fallback. |
| 2 | *"A scan whose ASN barcode matches an existing DOCID is a new version of that DOCID and goes to review"* (`03`:43) | `documents_document.archive_serial_number` has a **hard DB `UNIQUE` constraint** (`documents_document_archive_serial_number_key`), **including soft-deleted docs in Trash**! | Re-scanning V02 with `ASN0000042` triggers a **duplicate-key error** and **rejects the scan** — it does NOT route to review! | Turn off blind ASN auto-bind on `consume/`. `svc-records` scans barcode in `staging/scanner-0x/` first: `reserved` ASN → upload **with** `archive_serial_number`; already-`bound` ASN → mint `.V02-<STATUS>` and upload **without** `archive_serial_number` (store `parent_asn` & `doc_id` in Custom Fields + Document Link). |
| 3 | Paperless `checksum` matches `ids.content(sha256)` directly | **v2.x** used **MD5** (`32 hex`); newer versions migrated to **SHA-256** (`0016_sha256_checksums`). Furthermore, `ocrmypdf` (`PAPERLESS_ARCHIVE_FILE_GENERATION`) creates a **different-byte PDF/A** (`archive_checksum != checksum`). | Silent hash-join failure if `bamnas` runs v2.x; mismatch if comparing original SHA-256 vs OCR'd PDF/A. | Verify `bamnas` Paperless version before cutover (upgrade to SHA-256 release if v2.x). Record original hash in `ids.document_version.sha256` and PDF/A hash in **`pdfa_sha256`** separately. |
| 4 | `.docx`, `.xlsx`, `.eml`, `.msg` work natively (`03`:15, 67) | Paperless-ngx only handles PDFs & images natively. Office docs & emails **require Apache Tika + Gotenberg** sidecar containers! | Every Word, Excel, `.eml`, and `.msg` fails ingestion. | Deploy **Tika + Gotenberg** in Compose (`PAPERLESS_TIKA_ENABLED=true`, `PAPERLESS_TIKA_ENDPOINT`, `PAPERLESS_TIKA_GOTENBERG_ENDPOINT`). Note: native `csv` may need conversion or sidecar handling — test `.csv`/`.xlsx` explicitly. |
| 5 | `PAPERLESS_EMPTY_TRASH_DIR` acts as full safety net (`03`:59) | Moves **only the original file** to disk when Trash empties (default `EMPTY_TRASH_DELAY=30` days). **Database metadata, custom fields, tags, notes, and OCR'd PDF/A are permanently wiped!** Trashed items also keep occupying their ASN and duplicate-hash slot! | Permanent loss of `DOCID` links, custom fields, and OCR layers after 30 days. | Set **`EMPTY_TRASH_DELAY=90`** (or longer), keep `PAPERLESS_EMPTY_TRASH_DIR` on a persistent Vol 2 mount, and run nightly **`document_exporter`** (manifests + JSON + originals + archive) to `paperless/backups/exports/` + Disaster B. |
| 6 | Paperless *"tracks location"* of `K_Personal` files without moving them (`21`:463) | Paperless-ngx **ingests and copies** every file into its own `MEDIA_ROOT/documents/originals/` store (renamed via `PAPERLESS_FILENAME_FORMAT`). It is **not** a passive external-path indexer! | Pointing Paperless at `K_Personal` creates **duplicate copies** across `paperless/media/` and breaks single-copy expectations. | Store **actual documents** in Paperless as canonical; keep personal *media* & non-document files in `K_Personal` tracked only in **`biz.item`** (external path registry) with optional link to Paperless custom field, never double-ingested. |
| 7 | `PAPERLESS_CONSUMER_DELETE_DUPLICATES` off + legacy post-consume hooks | In **v3+**, Paperless ingests duplicates and shows a **Duplicates tab** (even matching Trash!). Legacy `PAPERLESS_POST_CONSUME_SCRIPT` runs **before** some Workflow actions commit custom fields/tags. | Cluttered duplicates UI; race conditions reading half-tagged documents. | Deduplicate in **`svc-records` (`D1`) BEFORE calling the REST API**. Use **Paperless Workflows** (`Document Added` / `Document Updated` → **Webhook** to `id_service` sync endpoint) instead of relying solely on `POST_CONSUME_SCRIPT`. |

---

## 3. Recommended Paperless-ngx Integration Architecture (API-First)

```mermaid
flowchart LR
    K["Kevin PC (SMB Drop)"] --> SD["paperless/staging/kevin-drop/"]
    SC["Canon DR-C225 Scanner"] --> SS["paperless/staging/scanner-0x/"]
    CL["Cloud Router (I5)"] --> SG["paperless/staging/digital/"]
    SD & SS & SG --> SR["svc-records (D0-D2)"]
    SR -->|"SHA-256 + Barcode Check"| DB["bam-core-02 PG17 air-db (ids.* — replaces Neon)"]
    SR -->|"POST /api/documents/post_document/<br/>(DOCID, ASN if V01, tags, fields)"| PL["Paperless-ngx (+ Redis, Tika, Gotenberg)"]
    PL -->|"Workflow Webhook<br/>(Document Added/Updated)"| SYNC["id_service Sync Endpoint"]
    SYNC -->|"paperless_id, pdfa_sha256, status"| DB
    PL -->|"Nightly document_exporter"| BK["paperless/backups/exports/ → B2"]
```

### Why API-First Beats Direct `consume/` Drops
1. **Guarantees `D0→D1→D2→D3` ordering:** Every file gets an `IntakeTag`, SHA-256 check, duplicate decision, and `DOCID` **before** Paperless ever touches it.
2. **Eliminates SMB `inotify` flakiness & partial-write reads:** `svc-records` runs Linux-local (or polls `.ready` markers) and uploads atomically over HTTP with retry/idempotency.
3. **Eliminates the ASN Trash/V02 crash:** `svc-records` decides whether to send `archive_serial_number` (V01 only) or `parent_asn` custom field (V02+ rescan).
4. **Sets Custom Fields atomically at intake:** `doc_id`, `version_no`, `doc_status`, `parent_asn`, `job_id`, `arc_id`, `sensitivity`, `cloud_b_allowed`, `matter_id`, `orq_id`.

---

## 4. Recommended `PAPERLESS_FILENAME_FORMAT` & Storage Mapping

Paperless-ngx supports Django Jinja templates referencing `custom_fields`:

```django
{% if "doc_id" in custom_fields %}{{ custom_fields.domain.value|default:"general" }}/{{ created_year }}/{{ custom_fields.doc_id.value }}_V{{ custom_fields.version_no.value|default:"01" }}_{{ title }}{% else %}unminted/{{ created_year }}/{{ title }}{% endif %}
```

*(Note: verify exact `custom_fields` template syntax against the exact Paperless-ngx version running on `bamnas` during pilot!)*

- **Separate DB:** Keep Paperless-ngx's internal Django database in its **own PostgreSQL DB** (e.g., `paperless_app`) — **never** inside BAM's `bam_identifiers` DB!
- **Enforce "No Merge as Versions":** Keep one Paperless document per `.V<NN>-<STATUS>` version (`ids.document_version.paperless_id UNIQUE`). Train operators/Rose not to use Paperless's `"Merge as versions"` button (which discards child ASNs and collapses metadata into the root doc!).

---

## 5. Security, Permissions & OPRA Handling in Paperless-ngx

- **Dedicated Paperless Groups (Object-Level Permissions):**
  - `grp_general_biz` — business docs (`Kevin`, `Rose`, `svc-records-file`)
  - `grp_personal_priv` — medical, benefits, privileged (`Kevin` only; explicit opt-in for Rose)
  - `grp_opra_redacted` — **redacted** or manually approved OPRA copies only (`Kevin`, `Rose`)
  - **Disable Share Links** globally for service accounts and sensitive groups (`PAPERLESS_ALLOW_INTERNAL_REQUESTS` / object perms audited).
- **Webhook Security:**
  - `PAPERLESS_WEBHOOKS_ALLOW_INTERNAL_REQUESTS=true` (only if targeting LAN `id_service` IP)
  - Restrict `PAPERLESS_WEBHOOKS_ALLOWED_SCHEMES=https` (or LAN-scoped `http` inside isolated Docker network) and `PAPERLESS_WEBHOOKS_ALLOWED_PORTS`.
- **Disable Auto-ASN Generation:** Do **not** let Paperless auto-increment its own ASN counter — `bamid` / `ids.counter('record_asn')` is the single authority (including Trash!).

---

## 6. Required Pre-Flight Checks on `bamnas` & Windows Staging

Before enabling real records intake:
- [ ] Read exact Paperless-ngx **version**, DB engine (SQLite vs Postgres), `MEDIA_ROOT`, `PAPERLESS_FILENAME_FORMAT`, and all `PAPERLESS_CONSUMER_*` env vars on `bamnas` (currently `[U]`).
- [ ] Confirm SHA-256 checksum migration (`0016_sha256_checksums`) is active — upgrade from v2.x if still on MD5!
- [ ] Diagnose & fix the two **`unhealthy` Paperless staging containers** on Windows (reported Dec 11–12).
- [ ] Verify **Tika + Gotenberg** containers healthy by ingesting one real `.docx`, `.xlsx`, `.eml`, and `.msg`.
- [ ] Verify **Canon DR-C225** Code-39 `ASN0000001` barcode recognition (`ZXING` scanner backend) on both V01 (`reserved`) and V02 rescan (`bound` → routed without `archive_serial_number` crash!).
- [ ] Test **full `document_exporter` → clean container → `document_importer` restore drill** (confirming custom fields, ASNs, document links, and OCR'd PDF/A survive!).
- [ ] Verify `K_Personal` is **NOT** double-ingested into `paperless/media/`.
