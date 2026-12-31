---
title: "Disposition and Retention"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Disposition and Retention

Back to [[00 Start Here]]

## The rule

**Nothing is disposed of until a retention register is in force and the retention approval gate passes.** Decision 21 [K, Dec 21, 9:29 AM ET]: **roK is the retention owner**, and all **8 approvers** (Lenny, Fin, Vera, Bob, Rex IT, Myra, Hector, and Rose) must approve before **permanent archival destruction** (`bamadmin` break-glass is reserved for Kevin). The repo master copy is `config/retention-register.json` (draft `1.0-draft.7`). Every class is `disposable: false`, so `deletion.py` refuses every deletion until an approved register changes that. `deletion.py` loads the register from that fixed path, checks the pinned SHA-256, computes `retain_until` per item from `trigger_date` plus the class hold, and ignores any register or `retain_until` sent on the request.

Where a clock runs from the end of appeals, the default is **7 years after appeals end unless otherwise specified** (Kevin, Dec 30, 2026, 5:06 AM ET). `bam_insurance_claims`, `litigation_beacham_v_baron`, and `litigation_other_matters` encode that 7-year period as `hold_years`; the earlier 1-year buffer is not added on top. OPRA stays permanent. Beacham stays on legal hold. Yearly backup copies are kept 10 years; `backup_copybackups` still has a string hold, so deletion of those copies is refused and no rotation or auto-deletion is implemented. Until a reviewed per-matter mechanism exists, a matter that needs a longer period is covered by an item-level legal hold. Nothing in a deletion request can change the period.

Litigation draft.7 (Kevin, Dec 30, 2026, 5:11 AM ET): complaints, answers, other pleadings, and any file Kevin designates `keep_forever` stay permanent. Other `litigation_other_matters` files follow the 7-year period only when stored metadata names a known non-permanent type. The provisional allowlist in `deletion.py` is `correspondence`, `discovery`, `exhibit`, `invoice`, and `other_non_pleading`, pending Kevin/Rose confirmation. `litigation_repository` stays permanent unless Kevin marks an item obsolete or outdated; then it is kept 4 years from the stored mark date and only listed on the removal queue. Marks, unmarks, and keep-forever designations require the bamadmin interactive session. Document type, marks, and source links live in `retention_record_meta` in the AIRFILE registry; the mark log is append-only. No ingest path populates this table yet. Stored `keep_forever` or `legal_hold` on any row matching the path or hash refuses deletion for every class and keeps the item off the removal queue. A repository copy may share a hash with its source only when the repository row links to that exact source path and hash. `put_record_metadata` is insert-only. A missing store entry, a request that disagrees with stored metadata, or a class mismatch refuses deletion.

## Disposition by file type

| Item | What happens to the source | What happens to copies | Removal allowed when |
| --- | --- | --- | --- |
| Camera cards and new shoots | Copied, never moved. "Retain the card." (cutover plan) | Originals copied to `G_OriginalMedia/`, verified by SHA-256 | Only under the deletion gate and retention rule. Originals are permanent |
| Media originals in `G_OriginalMedia/` | Write-once | Cold and disaster copies | Never removed by automation |
| Cloud sources (OneDrive, Dropbox, Google, iCloud) | Read only; copies pulled to `inbox/` | Inbox copy kept until S6 or D4 verifies | Inbox copy cleared for removal after verification; cloud original stays until Kevin decides |
| Paper originals | Kept | PDF/A scan in Paperless | Not shredded until retention register says so and the scan is verified |
| Digital documents | Kept at source | Paperless holds the canonical copy | Records stay live in Paperless until the retention register allows removal |
| Historical archives (zip, pst, iso) | Kept | Registered unopened in `A_Archives/containers/` | Retention register |
| Full drives, including the 5 TB | Source drive not changed during intake | Routed copies | Reuse only after reconcile report, verified disaster copy (or Kevin signs the gap), and Kevin approves the wipe |
| 5 TB drive after ingest | Interim cold tier (priority 1–4 only; ≥16 TB upgrade recommended) | n/a | Same order; then encrypted and plugged in only for backup runs |
| Exact duplicates | Kept | Logged, not stored again | Retention register; never auto-deleted |
| Active check-out copies | Working copies only | New revision in Managed at check-in | Active is never the only copy |
| Closed jobs | n/a | Sealed ARC package; `M_Medialibrary/archive/<job_id>/` | Current copy removed only after the archive copy has one verified backup |
| Rebuildable derivatives | n/a | `M_Medialibrary/` | May be rebuilt; still no auto-delete |
| `T_Transfer/` landing | Bulk landing only, never canonical | Routed out | "Emptied after routing" (Rex tree). Must still pass the deletion gate and retention rule [R] |
| OPRA records | Kept | `R_OPRA/records/` | Retention register; Kevin only |

## Deletion gate (Dec 11) [V]

Normal callers and bots may retire files only when every manifest member has a backup SHA-256 and a verified offsite restore readback of those same bytes (`offsite: true`). Anything short of that is refused. Break-glass is Kevin only (`bamadmin` interactive, 3 warnings, short hash slice = first 4 + last 6 chars of manifest SHA-256). `bamadmin` is the admin break-glass account, distinct from the user account `KevinBaron`. See [[10 Backups and Deletion Gate]].

## Retention owner and destruction approval (Kevin, Dec 21, 2026, 9:29 AM ET) [K]

- **roK** is the retention owner (Decision 21 resolved).
- **8 approvers for permanent archival destruction:** Lenny, Fin, Vera, Bob, Rex IT, Myra, Hector, and Rose. Each one must approve before roK issues a destruction approval.
- Any one approver saying no-go blocks the destruction.
- Caveat: Kevin can execute a destruction override, after proper warnings, on any file, folder or database as he desires.
- The retention register (Rose drafting, follow-up item 15 [K]) is still required, and the deletion gate still applies.

## Resolved decision references

- **Decision 15 (archive trigger):** [K, Dec 21] archive only when marked done; start archiving 90 days after complete and delivered; hosted jobs wait until hosting ends.
- **Decision 18 (archive contents):** [K, Dec 21] finals plus signed and filed versions (expanded status list requested).
- **Decision 21 (retention owners):** [K, Dec 21] roK + 8 approvers confirmed above.
