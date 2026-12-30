---
title: "Open Decision Guide"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — historical Q&A preserved; see top banner for authoritative resolutions"
owner: roK
---

# Open Decision Guide (all 34 open decisions)

Back to [[00 Start Here]]. See also [[13 Open Decisions]], [[14 Decision Log]], [[22 Identifier Database Design]], and [[26 Revised AIRFILE Specification (BAM Media Pipeline)]].

> [!IMPORTANT]
> **v1.0.0-rc Resolution Banner (Historical Q&A Preserved Below):**
> This file retains the Dec 21, 2026 options and answers as historical rationale. Where an entry below reflects an earlier draft, the **v1.0.0-rc authoritative rules** supersede it:
> - **bamnas hardening deferred until project completion [K, Dec 29, 2026]:** 2FA, secret vaulting, `rokbot` split, and `UGREENlink` hardening stay deferred until the project is complete, consistent with Decision 16. [[23 Deferred Final Tasks]] remains the deferred to-do list. Scoped `paperless/staging/kevin-drop/` (never raw `consume/`) is unchanged.
> - **TT-ID & Check Algorithm:** Final format is `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, `L` before `NNNNN`, opaque 3-char Crockford `VVV`, capacity **2,599,999** through `Z99999`, zero rollover), check algorithm **ISO 7064 Mod 37,36** (no opposite-type neighbor rule; verified examples `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V`, `W-7KQ2M9XD-T`, `DOC-0000001-A`, `ARC-2026-00001-Z`, `CKO-3VJ8T4RP-M`).
> - **TMP Deprecated:** Retained read-only for legacy crosswalks; `TT-ID` is the single pre-master tracking ID for new media.
> - **PPID & Client Delivery:** `PPID` uses **6-digit `SEQ`** (`000001–999999`), `B`/`A` = Before/After, **1-hour slots × 4**, and unified `_1920w`/`_1080p`/`_thumb`/`_proof` suffixes. Client delivery uses confirmed `{CLIENT5}-[{JOB}-]{DELIV4}[-S{NN}]_{SEQ}.{ext}` with **5-digit `{SEQ}` pad always**.
> - **Backups & Privacy:** `cloud_b_allowed = false` is the **default** on sensitive classes (explicit opt-in per class/folder); Backblaze B2 uses **≥60–90 day object lock**.
> - **Database & Accounts:** Neon Postgres (**48 tables**, 6 schemas incl. `priv.place_geo`, `opra.*`, `sync.writer_lease`) with `id_service` sole writer; `bamadmin` and `KevinBaron` are separate protected accounts; digit-first loc code locked as `4K2P` (note Dec 11 `#Aa#` matched `4Kp2`).

**Status:** Historical Dec 21 v0.8 decision guide preserved for audit trail; authoritative current specification is in [[26 Revised AIRFILE Specification (BAM Media Pipeline)]] (`v1.0.0-rc`). Every option below reflects the options originally presented to Kevin.

## How to use this guide

- It covers the **34 open decisions** in [[13 Open Decisions]]: the 21 original Dec 2 decisions (1 to 21) plus 13 new items (N2, N5 to N16). N1, N3 and N4 were resolved by your Dec 21 decisions (1:11 to 1:33 AM ET) and are not repeated here. 21 + 13 = 34 [V, counted from note 13].
- The decisions are **ordered by impact**: a decision that affects other decisions comes before the ones it affects. Each entry says what it affects and what it depends on.
- Each entry gives the question in plain words, the current setting or default, a **recommended option** with the reason it beats the alternative under the current project settings, at least one **alternative**, an example where it helps, and other things to consider.
- To answer quickly, you can reply with the order numbers or IDs, for example "accept all recommendations except 12 and N14".

## Your Dec 21, 2:08 AM ET wishes, used as context [K]

You asked that the identifier data be stored in Neon or Supabase, with a local copy that keeps working offline and pushes its changes to the cloud database as soon as the internet is back. You also asked for easier use across Mac, PC and Linux, and for IDs to be generated and served by a server with redundancies, fully automated, with Myra still in charge but the system running when she is not available. Where a decision touches storage, access or automation, the options below take these wishes into account. The design itself is in [[22 Identifier Database Design]].

## Current project settings these recommendations weigh

- `AIRFILE_MODE` stays `pilot`. No production IDs are issued yet.
- The website should launch before the full BAM pipeline runs, using website PPIDs (your Dec 21 decisions, 12:18 and 12:19 AM ET).
- Your Dec 21 decisions from 1:11 to 1:33 AM ET: merged website PPID format with uppercase Dec 11 location codes and Dec 11 shoot codes; `PP-` for the website, `TT-` for pipeline tracking; PR #17 PP- IDs retired to an expired or outdated repository; the business-wide registry is separate from the media pipeline, under the full protocol.
- `bamid` is the one minting authority, with your accepted exception that Myra issues website PPIDs outside `bamid`.
- Budget-friendly: prefer free tiers and what already exists.
- Nothing is disposed of until retention owners are named and the deletion gate is passed.

## Order at a glance

| Order | ID | Decision (short) | Recommended [R] | Affects |
| --- | --- | --- | --- | --- |
| 1 | 1 | Approve the AIRFILE ID set | Approve as written, with the Dec 21 PPID and TT-ID additions recorded beside it | 6, 7, 8, 10, 17, N5, N6, N8, N10, N11, N13, N14, and the database design |
| 2 | 16 | 2FA, UGREENlink, vault | 2FA on; UGREENlink off; vault passwords and keys | 5, 12, and any cloud database credentials |
| 3 | 12 | Cody's service accounts | Approve the list, including `svc-opra`; add a separate database writer role for the ID service | 5, N2, automation design |
| 4 | 19 | Existing Paperless contents and shares | Read-only inventory first; give existing documents DOCIDs before new intake | 18, DOCID numbering |
| 5 | 5 | OPRA access | Remove `svc-rose` from `R_OPRA`; no Paperless copies; approve intake folder and house DB | N2, gate item 2 |
| 6 | N13 | TT-ID format | `TT-` plus 8 random Crockford characters plus check letter | N14, N15, database design |
| 7 | N16 | Dec 11 location and shoot codes for website files | Reuse codes already in media-review; assign the rest by rule; uppercase | Website PPID minting, N10, N12 |
| 8 | N10 | Media inventory run scope | Gate 1 read-only run plus website candidate list; mints nothing | N16, website launch |
| 9 | N14 | Duplicates and versions under a TT-ID | Staged approach; label kept in a registry column | Database design |
| 10 | N12 | Website rendition keys, bucket, slot ID list | Key renditions by PPID; Rex confirms bucket; one slot ID list | Website launch |
| 11 | N15 | Expired PR #17 repository location | Read-only `expired` schema in the identifier database plus a dated export | N13 |
| 12 | N2 | OPR unit | One OPR per received production (Dec 11 Option B) | OPRA counts, database design |
| 13 | 21 | Retention owners | Name owners now; no disposal until named | 9, 14, 15, 18, N9 |
| 14 | 2 | Disaster B provider and budget | Backblaze B2 with a small monthly cap; buy drive A later | 14, destructive steps |
| 15 | 8 | Does the TMP ID rename files | No | 10, 17, N11 |
| 16 | 17 | Training sequence | Separate sequence for Y and Z batches | Testing the ID service |
| 17 | 10 | Batches under 5 | Wait up to 24 hours, then allow | none |
| 18 | 6 | IVID interval table | Approve the proposed table | N7 |
| 19 | N7 | IVID default render set | Spec default set, mapped to the worker's times | Website stills |
| 20 | 7 | Who mints job IDs | `bamid` (the ID service) from a name you type | Delivery sets, 20 |
| 21 | N6 | WEBID wording `WEB-` vs `W-` | `W-` is the format; fix the doc | none |
| 22 | N5 | Compiled IDs without review | Require review; reconcile the local patchset | N13, website manifests |
| 23 | N11 | November vs December TMP | Additive crosswalk, no renaming | none |
| 24 | N8 | Dec 15 prefixes | Category hint only; originals keep names | N10 |
| 25 | 4 | Personal media and sensitive documents | `G_OriginalMedia/PER`; documents in Paperless, restricted | 14 |
| 26 | 9 | Emails as records | Only emails you tag | 21 |
| 27 | 18 | Drafts in archive packages | Finals plus signed and filed | 15 |
| 28 | 15 | Archive trigger | 90 days after delivery, reminder first | none |
| 29 | 14 | Cloud B for privileged records | Off; offsite drive A only | 2 |
| 30 | N9 | `T_Transfer` emptied after routing | Only through the deletion gate | 21 |
| 31 | 13 | Full-drive default | Inventory; image only failing drives | N10 |
| 32 | 11 | Stale check-out days | 30 | none |
| 33 | 3 | Time Machine Macs and SSDs | Keep 2 TB total; confirm Mac count | none |
| 34 | 20 | Client delivery defaults | 14-day link; `<job>_<NNN>_<WEBID>`; watermark on proofs | none |

## The 34 decisions, in impact order

### 1. Decision 1: Approve the AIRFILE ID set

**Question.** Do you approve the ID set from the Dec 2 spec: IntakeTag (UUIDv7), TMP, WEBID `W-XXXXXXXX-C`, DOCID `DOC-NNNNNNN-C` (replacing REC), ORQ and OPR, ARC, CKO, and delivery set `<job_id>_D<NN>`?

**Current setting.** Default: approve as written. No recorded answer from you was found. `AIRFILE_MODE` is `pilot`, so nothing is minted in production yet.

**Recommended [R]: approve the set as written,** and record your Dec 21 additions next to it: website PPIDs in the merged format (Myra's accepted exception), TT-IDs for pipeline tracking (format still open, N13), and the separate business-wide registry.

- **Why this over the alternatives:** every other ID decision, the counters, the check-letter rule and the database tables in [[22 Identifier Database Design]] are built on this set. Approving it unblocks decisions 6, 7, 8, 10 and 17 and N6 and N11. It costs nothing, and it does not start production minting, because the pilot mode and the security gate still apply.
- **Affects:** 6, 7, 8, 10, 17, N5, N6, N8, N10, N11, N13, N14, and the database design.

**Alternative A: approve in parts.** Approve the records and archive IDs (DOCID, ORQ, OPR, ARC) now, and hold the media IDs (TMP, WEBID) until the pipeline is closer to live. This lets records work move, but leaves media IDs and the crosswalk from PPIDs to WEBIDs unsettled while the website launches.

**Alternative B: hold approval until the database design is reviewed.** Safer if you want to change formats, but it delays everything that depends on the ID set.

**Example.** `W-7KQ2M9XD-I`, `DOC-0000042-R`, `ORQ-26-0001-K`, `ARC-2026-00001-K`, `CKO-3VJ8T4RP-W`.

**Other considerations.** Approval is easy to reverse while in pilot, because no production IDs exist. Once real IDs are issued, format changes need aliases (see [[22 Identifier Database Design]], format versions).

### 2. Decision 16: 2FA, UGREENlink, vaulting passwords and keys

**Question.** Turn on 2FA for all three NAS admins, keep or turn off UGREENlink, and store NAS passwords and encryption keys in the vault?

**Current setting.** Default: 2FA on; UGREENlink off; vault both. Cody agrees. Gate item 3.

**Recommended [R]: the default.** Also put the cloud database connection strings and service tokens (Neon or Supabase, the ID service) in the vault, never in repos or chat.

- **Why:** the go-live security gate must pass before the first real ID. A cloud master database adds new secrets, so the same rule should cover them. Tailscale already gives remote access, so UGREENlink is not needed.
- **Affects:** 5, 12, and the database and automation design.

**Alternative: keep UGREENlink on as a backup remote path.** Convenient if Tailscale fails, but it exposes the NAS login page to the vendor's relay, which widens the attack surface.

**Other considerations.** Low cost, reversible. You do the 2FA setup yourself.

**Kevin's answer (Dec 21, 2026, 8:48 AM ET) [K]:** "Yes, but not at this juncture." Kevin accepts the security hardening as the end state, but it is deferred until everything is set up. He accepts the larger attack surface for now, for ease of getting into and working with the device. Conditions to revisit: all devices are set up, the pipeline is working correctly, and he no longer needs to access the device outside Tailscale. **Change to the recommendation:** UGREENlink stays on as a backup remote path and is hardened, rather than turned off. No changes are made now. Saved as a final task to do at the end.

### 3. Decision 12: Cody's service accounts

**Question.** Approve or trim Cody's list of service accounts, including `svc-opra`?

**Current setting.** Default: approve the list, including `svc-opra` (read-write on `R_OPRA` only).

**Recommended [R]: approve the list,** and add one database role, `id_service`, that is the only role allowed to insert IDs in the identifier database. Keep `svc-ingest` as the single writer on the NAS side.

- **Why:** least privilege per job is already the design. A separate database writer role lets the database itself enforce the one-minting-authority rule, which matters once a server issues IDs automatically (your 2:08 AM wish).
- **Depends on:** 16. **Affects:** 5, N2, the automation design.

**Alternative: fewer accounts,** for example one shared pipeline account. Simpler to manage, but one leaked credential then reaches every share.

**Other considerations.** Your Dec 1 instruction stands: do not alter your own `KevinBaron` NAS access.

**Kevin's answer (Dec 21, 2026, 9:06 AM ET) [K]:** Kevin approves Cody's list of service accounts, with the caveat that his `bamadmin` account, which is his access to the NAS, must not be changed or modified. (The Dec 1 instruction named his account `KevinBaron`; both are recorded as protected until Kevin confirms whether they are the same account.) No account changes were made. Whether to add the `id_service` database writer role was not answered and stays a proposal.

### 4. Decision 19: Existing Paperless contents and shares

**Question.** Does the existing Paperless already hold real documents (which would get DOCIDs first), and what are the `paperless` share and `smbuser` for?

**Current setting.** Not set. Gate item 1 cuts the `paperless` share back from read-write for every user.

**Recommended [R]: run a read-only inventory of Paperless** (documents, ASNs including trash) before any DOCID is issued, then give existing documents DOCIDs before new intake starts.

- **Why:** Dec 11 physical records Option A already requires an ASN inventory before pairing labels. Doing it once answers this question and that rule together, and avoids two documents claiming one ASN.
- **Affects:** 18, DOCID numbering, the ASN counter start.

**Alternative: start DOCIDs from 1 and treat existing Paperless documents as new intake later.** Faster, but risks ASN clashes if real documents are already there.

**Other considerations.** Read-only, no cost. Needs access to Paperless on bamnas, which is not changed by this plan.

**Kevin's answer (Dec 21, 2026, 9:06 AM ET) [K]:** Nothing is in the Paperless account or database at this point. Kevin has several documents or files stored electronically that he plans to add, but they are not in a repository yet. The `paperless` share was meant as an access path from his computer so he could trigger the automation: files dropped there would be added to Paperless and processed. `smbuser` was meant to create a file share he could mount on his PC, to add things to the NAS from his PC while he was setting up a folder for that. So DOCID numbering can start fresh, and the `paperless` share is an intake drop for Paperless automation, not a share to lock away from Kevin.

### 5. Decision 5: OPRA access

**Question.** Remove `svc-rose` from `R_OPRA`, allow Paperless copies of OPRA records, and approve the intake folder and house DB?

**Current setting.** Default: remove; no Paperless copies; approve. Rose and Cody agree.

**Recommended [R]: the default.** Keep the OPRA house database separate from the main identifier database, or in a schema only Kevin and the OPRA job can read.

- **Why:** OPRA records are Kevin-only by your steering. Paperless copies would spread them. Keeping the OPRA details out of the shared cloud database avoids exposing them to other roles.
- **Depends on:** 12, 16. **Affects:** N2, gate item 2.

**Alternative: allow Paperless copies of non-sensitive OPRA records** for easier search. More convenient, but it breaks the Kevin-only rule unless Paperless permissions are set perfectly.

**Kevin's answer (Dec 21, 2026, 9:06 AM ET) [K]:** Keep `svc-rose` on `R_OPRA`. Rose is in charge of all records, so she needs potential access to the entire set of records on the drive, to all repositories, registries and databases, and to all files and records being stored. Rose and Myra should share similar access, because Myra also needs access to media files and to the registries or databases being created. Paperless copies of OPRA records are permitted. The OPRA house database is separate from the main identifier databases; OPRA house is a secondary database. Sensitive OPRA documents may be in it, but they should be redacted if sensitive, or manually approved before sensitive information is shared there. Kevin plans to use OPRAHouse.com to build out the OPRA house database in the future, not now. Some Paperless documents may be in both the main records database and OPRA house; crossover files must still be tracked accurately, so a search shows that the file is stored in both databases. Kevin plans to make Paperless his main document management system for himself and the business, so it has a large role in document management.

### 6. N13: TT-ID format

**Question.** What format should TT-IDs use? You decided TT-IDs track every item run through the BAM media pipeline, and an item already run keeps its TT-ID (1:33 AM ET). Format, issuer and registry were not set.

**Current setting.** Open [P]. Must not use `PP-` and must not clash with the business-wide registry.

**Recommended [R]: `TT-XXXXXXXX-C`**: `TT-`, 8 random characters from the Crockford alphabet (no I, L, O, U), and the same check letter rule as WEBID. Example shape: `TT-5K2M9QXR-U` (illustrative, not issued).

- **Why this over the alternatives:**
  - Random IDs can be issued offline or on a standby server without handing out number ranges, which fits your offline local copy and server redundancy wishes.
  - The check letter catches typing errors.
  - It looks like a WEBID but with a different prefix, so it is easy to tell apart, and it never starts with `PP-`.
  - It carries no meaning, so a later change of project, location or file type never forces a TT-ID to change.
- **Affects:** N14 (where D and V labels go), N15, the database design.

**Alternative A: sequential,** for example `TT-000001-C`. Easy to read and sort, but offline or standby issuing needs reserved number blocks, and gaps or clashes are harder to avoid.

**Alternative B: reuse the TMP format** for tracking. Familiar, but TMP is retired when a WEBID is issued and carries batch and date meaning, which conflicts with "an item already run keeps its TT-ID".

**Other considerations.** Who issues TT-IDs: recommend the ID service (automated), with Myra as owner and reviewer. That needs your approval because of the one-minting-authority rule (see [[22 Identifier Database Design]], section on automation).

**Kevin's answer (Dec 21, 2026, 9:16 AM ET) [K]:** Kevin agrees with the recommendation, with a caveat. After `TT-`, the first part is a sequence in the style of the TMP sequence: 4 digits plus one letter, where the letter changes after every 0001 to 9999 and runs A to Z, so the ID shows how many files have passed through the pipeline in total. Next comes a 3-character pipeline version ID matching the pipeline version. Then a check character sits between the pipeline version and a random set of Crockford characters. The last character of the pipeline version, next to the check, must be the opposite type from the check: a digit when the check is a letter, a letter when the check is a digit. The random Crockford part starts the same way: if the check is a digit, it starts with a letter, and if the check is a letter, it starts with a digit. That way the check always sits between two digits or between two letters and is easy to spot.

**roK check (Dec 21, 2026) [V, prototyped locally, nothing issued]:** This can be implemented. Because the pipeline version is fixed, the generator draws the random part again until the check comes out the needed type and the random part starts with the opposite type; in the prototype this took a few draws per ID. It needs one change to the check rule: the current check is always a letter (CRC-32 mod 26), so for TT-IDs the check must be able to be a digit, for example CRC-32 mod 36 mapped to 0 to 9 then A to Z. Proposed shape *(superseded in v1.0.0-rc)*: `TT-{L}{NNNN}-{VVV}{C}{RRRRRRRR}`, with hyphens as in the other IDs. Illustrative prototypes *(superseded)*: `TT-A0001-300N3HEAE2RQ` (version ends in digit 0, check N, random starts with digit 3) and `TT-A0001-30A5ZJTJT8T8` (version ends in letter A, check 5, random starts with letter Z). Capacity: `9,999` (`0001A–9999A`) + `25 × 10,000` (`0000B–9999Z`) = **259,999 TT-IDs** *(corrected in v1.0.0-rc from the original draft typo `26 × 9,999 = 259,974`)*. **Superseded by v1.0.0-rc / Decision 1A:** Final format is `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, fixed 5-digit, opaque 3-char Crockford `VVV`, **ISO 7064 Mod 37,36** check, no opposite-type neighbor rule, `2,599,999` cap, zero rollover; verified examples `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V`). Still to confirm *(historical — resolved in v1.0.0-rc)*: random length (6 chars), opaque 3-char `VVV` decoupled from SemVer, and sequence starting at `A`.

### 7. N16: Dec 11 location and shoot codes for website PPIDs

**Question.** Website PPIDs now carry the Dec 11 `location_id` (uppercase) and `shoot_id`. Where do those codes come from for the website files? `myra/ppi/locations.csv` and `shoots.csv` have headers only.

**Current setting.** [R] Reuse codes already assigned in media-review where the place or visit matches; Myra assigns the rest.

**Recommended [R]: reuse first, then assign by the Dec 11 rules.** Take codes already in the media-review catalog for the same place or visit. For files with none, assign by the Dec 11 rules (GPS cluster within 150 m or normalized place name; capture time for the shoot). Store location codes in uppercase. Files with missing GPS go to review, never guessed.

- **Why:** it avoids two codes for one place, and it uses data that already exists. It is the only step left before website PPIDs can be issued for files that need codes.
- **Depends on:** your Dec 21 format decisions (N1, N3 resolved). **Affects:** website PPID minting, N10, N12.

**Alternative: assign fresh codes for all website files.** Simpler to start, but the same place could end up with two codes, one in media-review and one in the PPI tables.

**Example.** Illustrative PPID `PP-EOHL-K4P2-NG636-V0001`. `K4P2` and `NG636` are documented Dec 11 examples, not verified assignments for East Orange.

**Other considerations.** Some media-review items may have no location yet; photos without GPS are a known blocker.

**Kevin's answer (Dec 21, 2026, 9:18 AM ET) [K]:** "All new codes will be issued and the databases of the old codes should be cleared and not used moving forward new databases and schemas should be created as necessary." So no old location or shoot codes are reused; every location and shoot code is issued fresh under the Dec 11 rules (location codes uppercase). The old code databases are retired and not used going forward, and new databases and schemas are created as needed. Nothing has been cleared. Before any clearing, a dated backup copy should be kept, consistent with the deletion gate and with Kevin's earlier decision to keep retired PR #17 IDs in an expired repository for future use.

### 8. N10: Media inventory run scope

**Question.** You asked about "the media inventory run i want to create" but have not defined it in writing. Should it feed website PPID minting?

**Current setting.** [R] Gate 1 proposal: read-only, copy-only, pilot, no permanent IDs, plus a website candidate list.

**Recommended [R]: the Gate 1 run as proposed, plus a website candidate list** with source path, SHA-256, project, QC, privacy, and the Dec 11 location and shoot codes. The run itself mints nothing; the ID service or Myra issues PPIDs from the list after your go-ahead.

- **Why:** it gives the website what it needs first without issuing permanent IDs before decision 1 and the security gate.
- **Depends on:** 1. **Affects:** N16, website launch.

**Alternative: a full inventory that also issues TT-IDs as it goes.** Fewer passes over the files, but it issues IDs before the TT-ID format (N13) and decision 1 are settled.
**Kevin's answer (Dec 21, 2026, 9:29 AM ET) [K]:** Yes to the recommended option: the read-only Gate 1 inventory run plus a website candidate list. The run itself mints nothing.

### 9. N14: Duplicates and versions under a TT-ID

**Question.** How should duplicates and versions be labeled under a TT-ID, and should the label be an ID suffix or a registry column? You proposed `D001` / `V001` and doubted they can be recognized when an item is first seen (1:27 AM ET).

**Current setting.** roK staged approach [R], not approved.

**Recommended [R]: the staged approach, with the label in a registry column.**
1. Exact byte copy (same SHA-256): no new ID; recorded as another copy of the existing TT-ID.
2. Different bytes, relationship unknown: its own TT-ID, optionally flagged as a possible relative.
3. Relationship confirmed by a person or a known parent export: add `D001` (non-identical duplicate) or `V001` (version) under the original TT-ID, in a column such as `relation_label`.

- **Why a column over a suffix:** the TT-ID itself never changes when a label is added or corrected, so links, file names and website references stay stable. A wrong label is fixed by editing one column, with the change in the audit log.
- **Why staged:** it matches your doubt about recognition. Only exact copies can be proven automatically.
- **Depends on:** N13.

**Alternative: suffix on the TT-ID,** for example `TT-5K2M9QXR-U-V001`. The relationship is visible in the ID itself, but the ID changes when the label is added, and every reference to it must follow.

**Example.** A re-downloaded copy of a video with different bytes, confirmed as the same footage, gets label `D001` in the column of the original TT-ID's family. A color-graded edit gets `V001`.
**Kevin's answer (Dec 21, 2026, 9:29 AM ET) [K]:** Yes to the recommended option: the staged approach, with the `D001` / `V001` label kept in a registry column, not an ID suffix.

### 10. N12: Website rendition keys, bucket and slot ID list

**Question.** How are web copies named and stored: by PPID (`pp/{PROJECT}/web/{PPI}_w{width}.webp`) or by slot ID (`test/renditions/<slot-id>/image-w1280.webp`)? Which bucket: `bam-display` or `bam-website-media`? Which slot ID list: Myra's placement IDs or Uni's merged IDs?

**Current setting.** [R] Key renditions by PPID; Rex confirms bucket and prefix; agree one slot ID list.

**Recommended [R]:**
- Name web copies by PPID, for example `pp/EOHL/web/PP-EOHL-K4P2-NG636-S0002_w1440.webp` (illustrative).
- Rex confirms the bucket and prefix.
- Use one slot ID list, the one the site code uses (Uni-style IDs such as `home.hero.1`), and map Myra's placement IDs to it.

- **Why:** a slot can swap pictures without renaming files, and the PPID is the website's reference point by your Dec 21 decision. One slot list avoids mismatches between the map and the site.
- **Depends on:** N16 for the codes inside PPIDs. **Affects:** website launch.

**Alternative: name by slot ID.** Easy to see which slot a file serves, but swapping or reusing a picture across slots renames or duplicates files.

**Other considerations.** R2 also needs your R2 token and Cody's OK on bucket privacy. The draft resolver still needs QC and privacy checks added.
**Kevin's answer (Dec 21, 2026, 9:29 AM ET) [K]:** Yes to the recommended option: web copies named by PPID, Rex confirms the bucket and prefix, and one slot ID list, the Uni-style IDs the site code uses.

### 11. N15: Where the expired PR #17 repository lives

**Question.** Where should the expired or outdated repository for PR #17's PP-IDs live? And is the `PP-` link label on AIRFILE codes (`PP-DOC-...`) retired with them?

**Current setting.** Open [P]. 0 of 120 media-review items have a `pp_id` [V].

**Recommended [R]: a read-only `expired` schema in the identifier database,** holding the PR #17 format description, code references and any issued IDs, plus a dated JSON or CSV export kept with the plan archives. Treat the `PP-DOC-...` link label as retired too, and keep AIRFILE codes as they are (`DOC-0000001-H`).

- **Why:** it keeps the old format available for future use, as you asked, without it being used by any live process. Retiring the link label stops `PP-` from meaning anything but a website PPID.
- **Affects:** N13 (keeps prefixes clean).

**Alternative: a folder of files only,** for example beside the vault archives. Simple, but not searchable with the other IDs.
**Kevin's answer (Dec 21, 2026, 9:29 AM ET) [K]:** Yes to the recommended option: a read-only `expired` schema in the identifier database plus a dated export, and the `PP-DOC-...` link label retired too. Nothing has been created or moved yet.

### 12. N2: OPR unit

**Question.** Is one OPR issued per file received (Dec 2), per received production (Dec 11 Option B), or one private OPR for identical bytes from two requests (Dec 8)?

**Current setting.** Default: Dec 11 Option B wins as the later locked rule, if you agree.

**Recommended [R]: one OPR per received production** (ORQ plus delivery). One copy of each SHA-256 is kept underneath. Two productions of the same bytes get two OPRs and one content row.

- **Why:** it is your own later locked decision (Dec 11), and it keeps each production traceable to its request.
- **Depends on:** 5. **Affects:** OPRA counts, the OPRA tables in the database design.

**Alternative: one OPR per file.** Matches the Dec 2 wording, but a production of many files gets many OPRs, and the Dec 11 rule would have to be reversed.

**Example.** `OPR-26-000001-I` for one production received under `ORQ-26-0001-K`.
**Kevin's answer (Dec 21, 2026, 9:29 AM ET) [K]:** Yes to the recommended option: one OPR per received production (Dec 11 Option B).

### 13. Decision 21: Retention owners

**Question.** Who are the retention owners before any disposal? Rose named Lenny and Fin, and Vera for school and VA.

**Current setting.** Default: no disposal until named.

**Recommended [R]: name the owners now** (for example Lenny and Fin for business and records, Vera for school and VA, you for final approval), and keep "no disposal until named" in force until then.

- **Why:** nothing can be disposed of until owners exist, and several later decisions (9, 14, 15, 18, N9) end in retention.
- **Affects:** 9, 14, 15, 18, N9.

**Alternative: you act as the only retention owner for now.** Quick, but it puts every retention call on you.
**Kevin's answer (Dec 21, 2026, 9:29 AM ET) [K]:** roK is the retention owner, with approvals from Lenny, Fin, Vera, Bob, Rex IT, Myra, Hector and Rose. Each one must approve before roK issues a destruction approval, and any one of them saying no-go blocks the destruction. Caveat: Kevin can execute a destruction override, after proper warnings, on any file, folder or database as he desires. A retention register is still required before disposal.

### 14. Decision 2: Disaster B provider and budget

**Question.** Which provider for disaster copy B (Backblaze B2 or S3), what monthly budget, and when to buy a second drive for A?

**Current setting.** Not set. Not on the critical path for copy-only intake; destructive steps wait for B to pass a restore test.

**Recommended [R]: Backblaze B2,** with a small monthly budget cap, encrypted on the NAS before upload. Buy the second drive for A when destructive steps are planned. Also keep nightly logical dumps of the identifier database in B.

- **Why:** B2 is usually cheaper per GB than S3 for archive storage, and the design already supports restic or rclone crypt. Budget-friendly.
- **Affects:** 14, every destructive step, database backups.

**Alternative: Amazon S3 (Glacier classes).** Durable and widely supported, but retrieval rules and pricing are more complex.

**Other considerations.** Prices change; confirm current B2 pricing before buying. Cloud database backups (Neon history) are short on the free tier, so these dumps matter.

**Kevin's answer (Dec 21, 2026, 9:31 AM ET) [K]:** Recommended yes. Backblaze B2 with a small monthly budget cap, encrypted on the NAS before upload; second drive for A when destructive steps are planned; nightly identifier database dumps kept in B. Nothing purchased or set up.

### 15. Decision 8: Does the TMP ID rename files?

**Question.** Should originals be renamed to their TMP ID?

**Current setting.** Default: no. The camera name stays on the original; the TMP lives in the registry and on working copies.

**Recommended [R]: no.** Matches your Dec 9 rule that originals stay where they are with their current names.

- **Why:** originals stay recognizable and match camera and app records; renaming adds risk for no gain.
- **Depends on:** 1. **Affects:** 10, 17, N11.

**Alternative: rename working copies only** to TMP names. Useful in processing folders, and allowed, since only copies are renamed.

### 16. Decision 17: Training sequence

**Question.** Do Y and Z training batches use their own sequence?

**Current setting.** Default: yes, separate.

**Recommended [R]: yes, separate.** Training and test runs, including tests of the automated ID service, never consume production numbers.

- **Depends on:** 1, 8.

**Alternative: share the production sequence.** Simpler counters, but tests leave gaps and confusion in production numbering.

**Kevin's answer (Dec 21, 2026, 9:33 AM ET) [K]:** Yes to the recommended option, with additions. The number of characters and the format of the test identifier should be substantially the same as in production, so any issues show up in testing. Testing can reuse identifiers after a test run, and test identifiers may be discarded from the databases where they were added. This is a stated exception for test identifiers to the rule that IDs are retired, never deleted; production IDs are not affected.

### 17. Decision 10: Batches under 5

**Question.** Should batches under 5 wait, or run with `--force-small`?

**Current setting.** Default: wait up to 24 hours, then allow.

**Recommended [R]: the default.** Small drops are not stuck forever, and batching stays efficient.

**Alternative: always allow small batches.** Faster for single files, but more small batches to track.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** Yes to the recommended option: batches under 5 wait up to 24 hours, then are allowed.

### 18. Decision 6: IVID interval table

**Question.** Approve the proposed IVID interval table?

**Current setting.** Default: approve as proposed. `00` is always the poster frame [K].

**Recommended [R]: approve as proposed.**

- **Depends on:** 1. **Affects:** N7.

**Alternative: a shorter table** (poster, start, midpoint, end). Fewer frames, but less choice for thumbnails.

**Example.** `W-7KQ2M9XD-I_IV25` is the midpoint frame.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** Yes to the recommended option: the IVID interval table is approved as proposed.

### 19. N7: IVID default render set

**Question.** Which default frames: the spec set (00, 03, 04, 07, 09, 20, 25, 29) or the 3.0.0 worker set (poster, 5 s, 10 s, 30 s, 60 s, start, midpoint, 90 percent)?

**Current setting.** Kevin approves one list.

**Recommended [R]: the spec default set.** It maps closely to the worker's times: 03 = 5 s, 04 = 10 s, 07 = 30 s, 09 = 60 s, 20 = start, 25 = midpoint, 29 = 90 percent.

- **Why:** one numbered standard, and the worker can be set to match it.
- **Depends on:** 6.

**Alternative: adopt the worker set as is.** No code change, but two lists stay in use.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** Yes to the recommended option: the spec default set (00, 03, 04, 07, 09, 20, 25, 29). The 3.0.0 worker is set to match it.

### 20. Decision 7: Who mints job IDs

**Question.** Who mints new job IDs, and what is the job name list?

**Current setting.** Default: `bamid` mints from a name you type; existing IDs kept.

**Recommended [R]: the default,** run by the ID service so it works without Myra, with you approving new names.

- **Depends on:** 1. **Affects:** delivery sets, 20.

**Alternative: you or Myra type job IDs by hand.** Simple, but invites spelling differences such as `BAM-HAINESPORT-LISTING` vs `BAM-HAINESPORT-LISTINGS`.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** Yes to the recommended option: `bamid`, run by the ID service, mints job IDs from a name Kevin types; Kevin approves new names; existing IDs kept.

### 21. N6: WEBID wording

**Question.** `Identifier-Repository.md` writes `WEB-...`; the code issues `W-...`. Which is right?

**Current setting.** Treat as doc wording; confirm `W-`.

**Recommended [R]: `W-` is the format;** correct the doc. No IDs were issued with `WEB-` as far as the files show [U].

- **Depends on:** 1.

**Alternative: switch to `WEB-`.** Only sensible if you prefer the longer prefix; it would change an approved format.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** `W-` is the format. Yes to the recommended option; the doc that writes `WEB-` is corrected.

### 22. N5: Compiled IDs without review

**Question.** On `main`, `assign_ids()` compiles assets with a location and confidence of 0.7 or more without review. Should review be required?

**Current setting.** Default: require review before compiled IDs; reconcile the local patchset.

**Recommended [R]: require review,** done by the system as a review queue that Myra or you clear; items wait rather than get a final ID.

- **Why:** final identity should not depend on an AI confidence score. A queue keeps automation running without Myra, while review happens when someone is available.
- **Affects:** N13, website manifests.

**Alternative: keep automatic compiling at 0.7 or more** and review afterwards. Faster, but wrong compiled IDs can reach manifests first.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** Yes to the recommended option, requiring review before compiled IDs, with clear guidance to Myra about how to conduct such a review. Draft guidance is in [[24 Compiled ID Review Guidance for Myra]].

### 23. N11: November vs December TMP

**Question.** November per-arrival IDs (`TP...`) are a different namespace from December TMP. How to handle them?

**Current setting.** Additive crosswalk, no renaming.

**Recommended [R]: keep November IDs as aliases** in the crosswalk and alias table, never renamed.

- **Depends on:** 1, 8.

**Alternative: re-issue December TMP IDs for November items.** Tidy, but breaks references to the November IDs.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** Create a crosswalk so the references are not lost, but re-issue if this is still needed, based on earlier decisions including the TT-ID and PPID. So the November IDs stay linked through the crosswalk; whether November items also get new IDs (December TMP, TT-ID or PPID) is decided after checking those decisions. Nothing re-issued.

### 24. N8: Dec 15 prefixes

**Question.** `UINS_` appears where the key says `UTTINSP`; `REOT_` meaning not given; east-orange-gov prefix not confirmed. Are prefixes a category field only?

**Current setting.** Record prefixes as a category hint; originals keep their names.

**Recommended [R]: category hint only.** You confirm the three unclear prefixes when convenient.

- **Affects:** N10 (the inventory records prefixes).

**Alternative: make prefixes part of IDs.** Not advised: prefixes are inconsistent, and IDs should not depend on them.
**Kevin's answer (Dec 21, 2026, 9:41 AM ET) [K]:** Category hint only. Make this a metadata field that can add category hints to files as Kevin looks at or reviews them, or use the metadata information to generate those hints for similar files. Originals keep their names.

### 25. Decision 4: Personal media and sensitive documents

**Question.** Where do personal media and non-OPRA legal, medical, benefits and personal documents live?

**Current setting.** Default: `G_OriginalMedia/PER`; documents in Paperless with restricted owners.

**Recommended [R]: the default.** Personal and sensitive items stay out of BAM website and business listings.

- **Affects:** 14.

**Alternative: `K_Personal` for personal media.** Also workable, but splits personal media across two places.
**Kevin's answer (Dec 21, 2026, 9:49 AM ET) [K]:** `G_OriginalMedia` holds only photos and videos, with its own storage filing setting, which Lightroom accesses to find the original files. Kevin believes the hierarchy is `YYYY/YY-MM/YY-MM-DD` (the earlier design wrote `G_OriginalMedia/{BAM or PER}/YYYY/YYYY-MM-DD_{job-or-event}/`; the actual layout on bamnas was not checked). Personal files and documents go in `K_Personal`, organized with Paperless having access and knowing where they are stored for easy retrieval. Personal media such as explicit photos and non-BAM photos like iCloud copies is stored in the personal folder, but may also exist in the original media or BAM folders as a duplicate.

### 26. Decision 9: Emails as records

**Question.** Save emails as EML or MSG into Paperless, or leave them in the mailbox with a link?

**Current setting.** Default: only emails you tag.

**Recommended [R]: only emails you tag,** saved as EML into Paperless with a DOCID.

- **Depends on:** 21 for retention.

**Alternative: archive all email.** Complete, but large and noisy, and it mixes private mail into records.
**Kevin's answer (Dec 21, 2026, 9:49 AM ET) [K]:** Recommended approved: only emails Kevin tags, saved as EML into Paperless with a DOCID.

### 27. Decision 18: Drafts in archive packages

**Question.** Archive all drafts, or finals plus signed and filed versions only? Approve Rose's status list and ASN on V01?

**Current setting.** Default: finals plus signed and filed.

**Recommended [R]: the default,** and approve Rose's status list and ASN on V01.

- **Depends on:** 19, 21. **Affects:** 15.

**Alternative: archive all drafts.** Full history, but larger packages and more clutter.
**Kevin's answer (Dec 21, 2026, 9:49 AM ET) [K]:** Add to the status list: working draft, final draft, final, submitted, filed, signed, received, processed, responded to, documented, and any other similar statuses that are helpful, maybe graded also. Kevin did not restate the archive-contents part (finals plus signed and filed), so that part is not recorded as answered.

**Proposed status list [P]:** `WORKING-DRAFT`, `DRAFT`, `FINAL-DRAFT`, `REVIEW`, `FINAL`, `APPROVED`, `SIGNED`, `SUBMITTED`, `FILED`, `SERVED`, `RECEIVED`, `PROCESSED`, `RESPONDED`, `DOCUMENTED`, `PRODUCED`, `EVID`, `COURT`, `GRADED`, `SUPERSEDED`, `VOID`. This merges Kevin's additions with Rose's list (`DRAFT`, `REVIEW`, `FINAL`, `SIGNED`, `FILED`, `SERVED`, `PRODUCED`, `EVID`, `COURT`, `SUPERSEDED`, `VOID`). `GRADED` fits school work.

### 28. Decision 15: Archive trigger

**Question.** Archive 90 days after delivery, or only when you mark a job done?

**Current setting.** Default: 90 days, with a reminder first.

**Recommended [R]: the default.** Jobs do not linger, and the reminder lets you hold one back.

- **Depends on:** 21.

**Alternative: only when you mark a job done.** Full control, but jobs can be forgotten.
**Kevin's answer (Dec 21, 2026, 9:49 AM ET) [K]:** Archiving starts only when a job is marked done. The job is added to the archive pipeline, but archiving does not begin until 90 days after the job is marked complete and delivered. If a job is hosted for some time, like real estate jobs, it stays up until after the hosting period ends. [R] So the archive start is the later of 90 days after completion and delivery, or the end of hosting.

### 29. Decision 14: Cloud B for privileged records

**Question.** May privileged, medical and benefits records go to cloud disaster copy B?

**Current setting.** Default: off; offsite drive A only.

**Recommended [R]: the default.** Sensitive records stay off the cloud until you opt in.

- **Depends on:** 2.

**Alternative: allow them on B if client-side encrypted.** Better disaster coverage, but adds key-management risk.

**Kevin's answer (Dec 21, 2026, 9:51 AM ET) [K]:** Yes, privileged, medical and benefits records may go to the cloud, but they can be omitted with a setting or directive. This replaces the recommended default of keeping them off the cloud. The setting or directive that excludes them still needs to be defined. Decision 2 (Backblaze B2, encrypted on the NAS before upload) applies to cloud copy B.

### 30. N9: `T_Transfer` emptied after routing

**Question.** Rex's design empties `T_Transfer` after routing, which conflicts with never auto-delete and the deletion gate.

**Current setting.** Landing copies removed only through the deletion gate.

**Recommended [R]: remove landing copies only through the deletion gate,** after hash verification and backup.

- **Depends on:** 21.

**Alternative: empty `T_Transfer` automatically after a verified copy.** Faster cleanup, but breaks the never-auto-delete rule.
**Kevin's answer (Dec 21, 2026, 9:53 AM ET) [K]:** Yes to the recommended option: landing copies in `T_Transfer` are removed only through the deletion gate, after hash verification and backup.

### 31. Decision 13: Full-drive default

**Question.** For full drives, inventory or disk image?

**Current setting.** Default: inventory; image only failing or special drives.

**Recommended [R]: the default.** Inventory is enough for dedup and IDs; images are kept for drives that may fail.

- **Affects:** N10.

**Alternative: image every drive.** Complete, but uses much more storage.
**Kevin's answer (Dec 21, 2026, 9:53 AM ET) [K]:** Yes to the recommended option: inventory full drives; disk images only for failing or special drives.

### 32. Decision 11: Stale check-out days

**Question.** After how many days is a check-out stale?

**Current setting.** Default: 30.

**Recommended [R]: 30 days,** reported weekly.

**Alternative: 14 days.** Finds forgotten check-outs sooner, but flags long edits.
**Kevin's answer (Dec 21, 2026, 9:53 AM ET) [K]:** Yes to the recommended option: a check-out is stale after 30 days, reported weekly.

### 33. Decision 3: Time Machine Macs and SSDs

**Question.** How many Macs use Time Machine, and what SSD sizes?

**Current setting.** Not set. Share quota 2 TB total.

**Recommended [R]: keep the 2 TB total** and split it between the Macs you name.

**Alternative: raise the quota.** Only if backups no longer fit.
**Kevin's answer (Dec 21, 2026, 9:53 AM ET) [K]:** Yes to the recommended option: keep the 2 TB Time Machine total, split between the Macs Kevin names. Kevin has not yet said how many Macs.

### 34. Decision 20: Client delivery defaults

**Question.** Signed-link expiry, client filename style, proof watermark?

**Current setting.** Default: 14-day link; `<job>_<NNN>_<WEBID>`; watermark on proofs.

**Recommended [R]: the default.**

- **Depends on:** 7.

**Alternative: 30-day links.** More convenient for clients, longer exposure if a link leaks.

**Example.** `BAM-HAINESPORT-LISTING_001_W-7KQ2M9XD-I.jpg`.

**Kevin's answer (Dec 21, 2026, 9:57 AM ET) [K]:** Default 30 days for the link. There should be a crosswalk to the WEBID, but the client gets a totally different identifier. That identifier is a random 4 characters with a sequence number following it, usually with 4 or 5 leading zeros in front of the first digit depending on the deliverable size. The job can be added, but shorter than `BAM-HAINESPORT-LISTING`, maybe no more than 6 to 10 characters. The sequential identifier is denoted by a `_` if the others are `-`. Do not use the WEBID for client delivery. The sequence identifier is important if the client needs to reference a file. If multiple file sets are included, use a set ID and a sequence ID. If it is like a map and its underlying photos, the set ID is linked with the map identifier that it composes or makes up.

**roK reading [R]:** proposed client filename `{JOB6-10}-{RRRR}_{SEQ}.{ext}`, for example `HAINLST-K7Q2_0001.jpg` (illustrative). `{RRRR}` is the random 4-character client delivery ID, `{SEQ}` is the sequence within that delivery, padded to 4 or 5 digits by deliverable size, and the underscore before it marks the sequence. Multiple sets: add a set ID, for example `HAINLST-K7Q2-S02_0001.jpg`. A map and its source photos share a set ID linked to the map's identifier. The crosswalk records client ID, sequence, set ID, WEBID and SHA-256. Still to confirm: whether the random 4 characters use the Crockford alphabet, whether the sequence padding is 4 or 5 digits total, the short job code list, and whether proofs still get a watermark (not mentioned).

## Quick answer sheet

| Order | ID | Accept recommendation? | Your choice |
| --- | --- | --- | --- |
| 1 | 1 | | |
| 2 | 16 | | |
| 3 | 12 | | |
| 4 | 19 | | |
| 5 | 5 | | |
| 6 | N13 | | |
| 7 | N16 | | |
| 8 | N10 | | |
| 9 | N14 | | |
| 10 | N12 | | |
| 11 | N15 | | |
| 12 | N2 | | |
| 13 | 21 | | |
| 14 | 2 | | |
| 15 | 8 | | |
| 16 | 17 | | |
| 17 | 10 | | |
| 18 | 6 | | |
| 19 | N7 | | |
| 20 | 7 | | |
| 21 | N6 | | |
| 22 | N5 | | |
| 23 | N11 | | |
| 24 | N8 | | |
| 25 | 4 | | |
| 26 | 9 | | |
| 27 | 18 | | |
| 28 | 15 | | |
| 29 | 14 | | |
| 30 | N9 | | |
| 31 | 13 | | |
| 32 | 11 | | |
| 33 | 3 | | |
| 34 | 20 | | |
