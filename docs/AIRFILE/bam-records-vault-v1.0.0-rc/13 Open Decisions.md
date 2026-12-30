---
title: "Open Decisions"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Open Decisions

Back to [[00 Start Here]]

This note tracks all 21 section 13 decisions and N1–N16. **Every item has now been answered by Kevin on Dec 21, 2026** (or resolved in v1.0.0-rc; see [[14 Decision Log]]). Only implementation confirmations and live-host checks remain. For the original Dec 21 options, examples, and rationale, see [[21 Open Decision Guide]].

## A. The 21 decisions from AIRFILE spec section 13 (Dec 2 — answered Dec 21)

All 21 section 13 decisions were answered by Kevin on Dec 21, 2026 (including follow-up items 1–21). Defaults are retained only for historical reference.

| # | Decision | Resolution (Dec 21 / v1.0.0-rc) |
| --- | --- | --- |
| 1 | Approve the AIRFILE IDs: IntakeTag UUIDv7, TMP, WEBID `W-XXXXXXXX-C`, DOCID replacing REC, ORQ and OPR, ARC, CKO, delivery set | **Answered [K, Dec 21, 10:21 AM ET]:** approved as written (follow-up 1). In v1.0.0-rc: ISO 7064 Mod 37,36 check digits, `TT-ID` replaces deprecated `TMP` for new media, `WEBID` internal-only. |
| 2 | Disaster B provider (Backblaze B2 or S3), monthly budget, when to buy a second drive for A | **Answered [K, Dec 21, 9:31 AM ET] & v1.0.0-rc:** **Backblaze B2** with **≥60–90 day object lock** and pack-level `restic check --read-data-subset`. Cold B3: **≥16 TB upgrade recommended** (5 TB interim priority 1–4 only). |
| 3 | Time Machine: how many Macs, SSD sizes | Not set. Share quota 2 TB total **Answered [K, Dec 21, 9:53 AM ET]:** yes to recommended, keep 2 TB total. |
| 4 | Personal media location; where non-OPRA legal, medical, benefits and personal documents live | **Answered [K, Dec 21, 9:49 AM ET]:** `G_OriginalMedia` only photos and videos (Lightroom layout `YYYY/YY-MM/YY-MM-DD/` preserved; read-only SMB); personal files and documents in `K_Personal` with Paperless tracking location; personal media in personal folder, duplicates may exist elsewhere. |
| 5 | OPRA: `svc-rose` on `R_OPRA`; Paperless copies of OPRA; approve intake folder and house DB | **Answered [K, Dec 21, 9:06 AM ET]; database home superseded [K, Dec 30, 2026]:** keep `svc-rose` on `R_OPRA` **with audit**; Rose (records lead) and Myra get similar broad access; Paperless copies of OPRA permitted; `opra.*` in self-hosted PostgreSQL 17 on bam-core-02 (HPE backup; `opra.sqlite` superseded as primary); sensitive OPRA docs redacted or manually approved; crossover files tracked in both; Paperless is the main document management system. Neon is no longer the system of record. |
| 6 | IVID interval table and default render set | Approve as proposed **Answered [K, Dec 21, 9:41 AM ET]:** yes to recommended, approved as proposed. |
| 7 | Who mints new job IDs, and the job name list | `bamid` mints from a name Kevin types; existing IDs kept **Answered [K, Dec 21, 9:41 AM ET]:** yes to recommended. |
| 8 | Does the TMP ID rename files? | **Answered [K, Dec 21, 10:21 AM ET]:** No (follow-up 2). In v1.0.0-rc, `TMP` is deprecated for new media; `TT-ID` does not rename originals either. |
| 9 | Emails as records | Only emails Kevin tags **Answered [K, Dec 21, 9:49 AM ET]:** recommended approved. |
| 10 | Batches under 5 | Wait up to 24 hours, then allow **Answered [K, Dec 21, 9:41 AM ET]:** yes to recommended. |
| 11 | Stale check-out days | 30 **Answered [K, Dec 21, 9:53 AM ET]:** yes to recommended, 30 days. |
| 12 | Cody's service accounts, including `svc-opra` | **Answered [K, Dec 21, 9:06 AM ET]:** list approved, provided Kevin's `bamadmin` account (his NAS access) is not changed or modified |
| 13 | Full-drive default: inventory or disk image | Inventory **Answered [K, Dec 21, 9:53 AM ET]:** yes to recommended. |
| 14 | Cloud B for privileged, medical, benefits records | **Answered [K, Dec 21, 9:51 AM ET] & v1.0.0-rc:** allowed when explicitly enabled, **`cloud_b_allowed = false` default** on sensitive classes until cleared. |
| 15 | Archive trigger | **Answered [K, Dec 21, 9:49 AM ET]:** only when marked done; archiving begins 90 days after complete and delivered; hosted jobs wait until hosting ends. |
| 16 | 2FA and UGREENlink; vault NAS passwords and keys | **Answered [K, Dec 21, 8:48 AM ET]; reaffirmed [K, Dec 29, 2026]:** hardening deferred until project completion (Kevin, Dec 29, 2026). |
| 17 | Training Y and Z batches use their own sequence | Yes, separate **Answered [K, Dec 21, 9:33 AM ET]:** yes to recommended, separate sequence; test IDs keep substantially the same length and format as production; test IDs may be reused after a run and discarded from test databases. |
| 18 | Drafts in archive packages; Rose's status list and ASN on V01 | **Answered [K, Dec 21, 9:49 & 10:21 AM ET]:** finals plus signed and filed versions approved; expanded status list requested; ASN-on-V01 explanation requested (follow-up 3). |
| 19 | Does existing Paperless hold real documents; what are the `paperless` share and `smbuser` for | **Answered [K, Dec 21, 9:06 AM ET]:** Paperless is empty now; API-first intake via `paperless/staging/kevin-drop/` and `staging/scanner-0x/` → `svc-records` → REST API (never raw `consume/`); `smbuser` was for PC-mounted drop share. |
| 20 | Client delivery defaults | **Answered [K, Dec 21, 9:57 & 10:21 AM ET] & v1.0.0-rc:** 30-day link; confirmed **`CLIENT5`** `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}`, `DELIV4` per client, 5-digit seq pad always; no `WEBID` in client delivery. |
| 21 | Retention owners before any disposal | **Answered [K, Dec 21, 9:29 AM ET]:** **roK is retention owner**; 8 approvers (Lenny, Fin, Vera, Bob, Rex IT, Myra, Hector, Rose) required for **permanent archival destruction**; any no-go blocks. Kevin override after warnings; `bamadmin` break-glass reserved for Kevin. |

## B. New conflicts and questions found while merging (Dec 21)

| # | Question | Default proposed [R] |
| --- | --- | --- |
| N1 | **PP- format.** | **Resolved [K, v1.0.0-rc]:** `PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}\|-C{NN}][_{RENDITION}]`, Dec 11 `LOC` uppercase (`4K2P` pattern), `SHOOT` **1-hr slots × 4** (max 4 visits/hr + `capture_utc`, NO `mtime` fallback), **6-digit `SEQ` (`000001–999999`)**, `B`/`A` (no slash), unified `_1920w` / `_1080p` / `_thumb` / `_proof` renditions, `id_service` delegated minting. See [[19 Website PPID Reference]]. |
| N2 | **OPR unit.** Dec 2 spec: one OPR per file received. Dec 11 Option B: one OPR per received production. Dec 8 procedures: identical bytes from two requests keep one private OPR. | Dec 11 Option B wins as the later locked rule, if Kevin agrees **Kevin, Dec 21, 9:29 AM ET [K]:** yes to recommended (one OPR per received production). |
| N3 | **Location and shoot codes in website PPIDs.** | **Resolved [K, v1.0.0-rc]:** Dec 11 `location_id` (uppercase; `202,800` w/ `#AA#`, `135,200` w/o; `#Aa#` was in Dec 11) and `shoot_id` (1-hr slots × 4, `capture_utc` in DB, NO `mtime` fallback) inside PPID. |
| N4 | **media-review rule vs PR #17 `mint-ppid`.** | **Resolved [K, Dec 21]:** `mint-ppid` is repurposed to mint the merged website PPID format (6-digit `SEQ`, `B`/`A`, 1-hr slots × 4, `_1920w`/`_1080p`/`_thumb`/`_proof`) via **`id_service` delegated minting** (Myra oversees). Myra updates `RULES.md` before minting. |
| N5 | **Compiled IDs without review.** On `main`, `assign_ids()` compiles assets with location and confidence >= 0.7. The uncommitted local Dec 8 to 9 patchset required approval. The cutover plan says to gate final identity on a reviewed revision. | Require review before compiled IDs; reconcile the local patchset (audit recommendation 2) **Kevin, Dec 21, 9:41 AM ET [K]:** yes to recommended, with clear review guidance for Myra (note 24). |
| N6 | **WEBID wording.** `Identifier-Repository.md` writes `WEB-...`; code issues `W-...`. | Treat as doc wording; confirm `W-` **Kevin, Dec 21, 9:41 AM ET [K]:** `W-` is the format. |
| N7 | **IVID default set.** Spec default set is 00, 03, 04, 07, 09, 20, 25, 29; the 3.0.0 worker uses poster, 5 s, 10 s, 30 s, 60 s, start, midpoint, 90 percent. | Kevin approves one list (ties to decision 6) **Kevin, Dec 21, 9:41 AM ET [K]:** yes to recommended, spec default set. |
| N8 | **Dec 15 prefixes.** `UINS_` appears where the key says `UTTINSP`; `REOT_` meaning not given; the east-orange-gov prefix wording not confirmed. Are prefixes a category field only? | Record prefixes as a category hint; originals keep their names **Kevin, Dec 21, 9:41 AM ET [K]:** category hint only, as a metadata field; hints added during review or generated for similar files from metadata. |
| N9 | **`T_Transfer` emptied after routing** (Rex) vs never auto-delete and the deletion gate. | Landing copies removed only through the deletion gate **Kevin, Dec 21, 9:53 AM ET [K]:** yes to recommended. |
| N10 | **Media inventory run scope.** Kevin has not defined it in writing. Should it feed website PPID minting? | [R] Gate 1 proposal in [[12 Media Inventory Run (Gate 1)]], plus a website candidate list (source path, SHA-256, project, QC, privacy, and the Dec 11 location and shoot codes) that Myra can mint merged-format PPIDs from after Kevin's go-ahead. The run itself mints nothing **Kevin, Dec 21, 9:29 AM ET [K]:** yes to recommended (Gate 1 run plus website candidate list; run mints nothing). |
| N11 | **November vs December TMP.** November per-arrival IDs are a different namespace from December TMP. | Additive crosswalk, no renaming (cutover plan p. 8) **Kevin, Dec 21, 9:41 AM ET [K]:** crosswalk so references are not lost; re-issue if still needed based on earlier decisions including TT and PPID. |
| N12 | **Website rendition keys and bucket.** | **Resolved [K, Dec 21, 9:29 AM ET] & v1.0.0-rc:** web copies keyed by `PPID` with unified **`_1920w` / `_1080p` / `_thumb` / `_proof`** suffixes; Rex confirms bucket/prefix; Uni-style slot IDs. |
| N13 | **TT-ID format.** | **Resolved (v1.0.0-rc):** **`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`** (20 chars, fixed 5-digit, natural A–Z sort, opaque 3-char Crockford `VVV`, **ISO 7064 Mod 37,36** check char, neighbor rule dropped, `2,599,999` cap, zero rollover). Verified: `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V`. |
| N14 | **Duplicates and versions under a TT-ID (new in v0.7).** Kevin proposed `D001` / `V001` labels and doubted duplicates or versions can be recognized when an item is first seen (1:27 AM ET). Where the label goes, as an ID suffix or a registry column, is open. | [R] roK's staged approach, not yet approved: exact copies (same SHA-256) get no new ID and are recorded as extra copies of the existing TT-ID; different-byte items get their own TT-ID and may be flagged as possible relatives; `D001` or `V001` is added under the original TT-ID only once the relationship is confirmed. Kevin approves or changes this and picks suffix or column **Kevin, Dec 21, 9:29 AM ET [K]:** yes to recommended (staged; D001/V001 in a registry column). |
| N15 | **Where the expired PR #17 repository lives.** | **Resolved [K, Dec 21, 9:29 AM ET]:** read-only `expired` schema in self-hosted PostgreSQL 17 on bam-core-02 plus dated export; **`PP-DOC-...` link label explicitly retired** into `expired` schema. |
| N16 | **Dec 11 location and shoot tables for website PPIDs (new in v0.7).** `myra/ppi/locations.csv` and `shoots.csv` were built for `L001` and `YYMMDD` and have headers only. Website files need Dec 11 `location_id` and `shoot_id` values, and the media-review catalog already holds Dec 11 codes for its items. | [R] Reuse codes already assigned in media-review where the place or visit matches; Myra assigns the rest. Record uppercase location codes in the PPI tables **Kevin, Dec 21, 9:18 AM ET [K]:** issue all new codes; old code databases cleared and not used going forward; create new databases and schemas as necessary. Not cleared yet. |

## C. Decision 38 (Dec 30, 2026)

| # | Decision | Resolution |
| --- | --- | --- |
| 38 | AIR database, ID service, and AIR primary host | **Decided [K, Dec 30, 2026, 12:39 AM ET]:** self-hosted PostgreSQL 17 on Hetzner `bam-core-02` (`air-db`) is the PRIMARY home for the AIR database, the ID service, and AIR itself. The HPE server is the backup. Neon is no longer the system of record. Supersedes Decision 2B, Dec 21 item 10, and Dec 21 Decision 5 insofar as OPRA data moves to Neon. Connection stays a standard `postgresql://` URL from the environment. Source: Kevin's direct message to Rex IT, Dec 30, 2026, 12:39 AM ET: 'hertzner with hpe as backup'. |

**Count:** 21 section 13 decisions + 16 new (N1–N16) + Decision 38 = **38 numbered items**. Lettered follow-ups remain a separate series. Pending Kevin's final v1.0.0-rc sign-off and live-host checks (`SELECT version();` on self-hosted PostgreSQL 17 on bam-core-02, Paperless-ngx live version on `bamnas`, ASN-on-V01 explanation in follow-up 3, retention register draft by Rose, `mint-ppid` / `RULES.md` update, and R2 bucket confirmation). bamnas hardening stays deferred until the project is complete.

## Remaining gates before production cutover

1. **Kevin sign-off on v1.0.0-rc** (including ASN-on-V01 confirmation).
2. **bamnas hardening** remains deferred until the project is complete (2FA, vaulting, `rokbot` split, `UGREENlink`). The checklist stays in [[17 Access and Go-Live Security Gate]] and [[23 Deferred Final Tasks]].
3. **Live-host checks** (`SELECT version();` on self-hosted PostgreSQL 17 on bam-core-02, live Paperless version on `bamnas`, encrypted mounts, Backblaze B2 object lock ≥60–90 days, Cold B3 ≥16 TB upgrade plan).
4. **Retention register** drafted by Rose (roK + 8 approvers gate active before any disposal).
5. **Code & doc alignment** (`mint-ppid` via `id_service`, Myra `RULES.md`, R2 bucket/prefix with Rex, `opra.*` & `priv.place_geo` in Postgres).
