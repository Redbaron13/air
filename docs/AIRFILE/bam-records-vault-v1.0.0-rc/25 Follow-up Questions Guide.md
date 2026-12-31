---
title: "Follow-up Questions Guide"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — historical Q&A preserved; see top banner for authoritative resolutions"
owner: roK
---

# Follow-up Questions Guide

> [!IMPORTANT]
> **v1.0.0-rc Resolution Note (Historical Q&A Preserved Below):**
> This note retains the Dec 21, 2026 follow-up Q&A verbatim for audit trail. Authoritative `v1.0.0-rc` rules in [[26 Revised AIRFILE Specification (BAM Media Pipeline)]] supersede interim drafts below:
> - **TT-ID:** `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}` (20 chars, `L` before `NNNNN`, opaque 3-char Crockford `VVV` decoupled from SemVer, **ISO 7064 Mod 37,36** check, no opposite-type neighbor rule; verified examples `TTA00001-H4C7E3S3E-B`, `TTA00002-H4CF5KZNW-V`).
> - **Check Algorithm:** ISO 7064 Mod 37,36 replaces CRC-32 mod 26/36 (`W-7KQ2M9XD-T`, `DOC-0000001-A`, `ARC-2026-00001-Z`, `CKO-3VJ8T4RP-M`).
> - **TMP:** Deprecated for new media (legacy crosswalks only); `TT-ID` is the single pre-master tracking ID.
> - **PPID / Client Delivery:** `PPID` uses 6-digit `SEQ` (`000001–999999`), `1-hour slots × 4`, unified `_1920w` renditions; `CLIENT5` confirmed with **5-digit `{SEQ}` pad always**.
> - **Backups & Security:** `cloud_b_allowed = false` default on sensitive classes (explicit opt-in), B2 **≥60–90 day object lock**. bamnas hardening stays **deferred until the project is complete** ([[17 Access and Go-Live Security Gate]], [[23 Deferred Final Tasks]]; scoped `paperless/staging/kevin-drop/`, never raw `consume/`).

Prepared Dec 21, 2026, 9:58 AM ET, at Kevin's request. It lists the decisions still waiting on Kevin and the follow-up questions raised by his answers to the v0.8 open decision guide. Every option is a recommendation [R] or proposal [P] until Kevin decides. Questions that affect others come first.

## Order at a glance

| # | Question | Recommended [R] |
| --- | --- | --- |
| 1 | Decision 1: approve the AIRFILE ID set (guide item 1) | Approve the set as written, with your Dec 21 decisions recorded beside it: merged website PPIDs, TT-IDs, client delivery IDs, and the separate business-wide registry |
| 2 | Decision 8: does the TMP ID rename files? (guide item 15) | No |
| 3 | Decision 18: what goes into archive packages (guide item 27, second part) | Finals plus signed and filed versions, and approve the ASN on V01 |
| 4 | Decision 20: client delivery ID details (guide item 34 follow-up) | Use the Crockford alphabet (no I, L, O, U) for the random 4 |
| 5 | N13: TT-ID details (guide item 6 follow-up) | Random part of 8 characters; pipeline version written as its digits, for example `300` for 3.0.0; sequence letter starts at A; TT check uses CRC-32 mod 36 so it can be a digit or a letter |
| 6 | N13: who issues TT-IDs | The ID service issues TT-IDs, with Myra as owner and reviewer |
| 7 | Website PPIDs: may the ID service issue them for Myra? | Yes |
| 8 | Identifier database: Neon or Supabase | Neon, in a separate database from the website tables, with nightly dumps to the NAS and disaster copy B |
| 9 | Offline issuing | Offline devices record intake, hashes and notes freely |
| 10 | ID service location | Primary on the Hetzner server, standby on bamnas |
| 11 | Decision 12: `bamadmin` and `KevinBaron` | Treat both as protected from any change until you confirm |
| 12 | N16: old code databases and date-style shoot values | Keep the date values as capture dates, since they are dates, not codes |
| 13 | Dec 11 digit-first location code | Follow the written pattern, so the uppercase form is `4K2P`, unless the generator code shows otherwise |
| 14 | Decision 21: warnings before your destruction override | Use the existing break-glass pattern: three warnings in order, then you confirm with the SHA-256 of the exact list to be destroyed, and the override is logged |
| 15 | Retention register | Rose drafts the retention register, with retention periods per record class, for your approval |
| 16 | Decision 14: setting that omits sensitive records from the cloud | A per-class setting, default on (included, encrypted before upload), which you can switch off per class or per folder |
| 17 | Decision 4: original media folder layout | Check the folders on bamnas read-only, then record the real layout, keeping Lightroom's access working |
| 18 | Go-live gate item 1: `paperless` share | Keep your write access to the `paperless` drop share; limit other users and service accounts to what their jobs need |
| 19 | Decision 3: Time Machine Macs | Split the 2 TB evenly between the Macs you name |
| 20 | Compiled ID review guidance for Myra | Review note 24, then I send it to Myra once you approve |
| 21 | Before website PPIDs can be issued | Have `mint-ppid` changed to the merged format, and have Myra update RULES.md to reflect your merged PPID decision, after you approve |

## The questions

### 1. Decision 1: approve the AIRFILE ID set (guide item 1)

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. AIRFILE ID set approved as written, with the Dec 21 decisions recorded beside it.

**Question.** Do you approve the ID set from the Dec 2 spec: IntakeTag (UUIDv7), TMP, WEBID `W-XXXXXXXX-C`, DOCID, ORQ and OPR, ARC, CKO, and delivery set?

**Current setting.** No answer recorded yet. The system is in pilot mode, so no production IDs exist.

**Recommended [R]: Approve the set as written, with your Dec 21 decisions recorded beside it: merged website PPIDs, TT-IDs, client delivery IDs, and the separate business-wide registry.**

- **Why:** Most other ID decisions, the counters and the database design build on this set. Approving it does not start production minting.
- **Affects:** Job IDs, TMP, IVIDs, November crosswalk, TT-IDs, database design.

**Alternative:** Approve in parts: records and archive IDs now, media IDs later. This leaves the PPID to WEBID crosswalk unsettled while the website launches.

**Example.** `W-7KQ2M9XD-I`, `DOC-0000001-H`, `ARC-2026-00001-K`.

### 2. Decision 8: does the TMP ID rename files? (guide item 15)

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. The TMP ID does not rename files.

**Question.** Should originals be renamed to their TMP ID?

**Current setting.** Your last message on this ended at "15.", and you wrote "do not alter original files". Not yet recorded as answered.

**Recommended [R]: No. Originals keep their camera names; the TMP lives in the registry and on working copies.**

- **Why:** It matches your Dec 9 rule that originals stay in place with their names, and your "do not alter original files".
- **Affects:** Batches, training sequence, November crosswalk.

**Alternative:** Rename working copies only to TMP names. Allowed, since only copies change.

**Example.** `DJI_0066.JPG` stays `DJI_0066.JPG`.

### 3. Decision 18: what goes into archive packages (guide item 27, second part)

**Kevin's answer:** Partly answered [K, Dec 21, 10:21 AM ET]: R approved, except Kevin asked for a fuller explanation of "ASN on V01" before deciding that part. Archive contents (finals plus signed and filed versions) approved.

**Question.** Should archive packages hold finals plus signed and filed versions only, or all drafts? Is the ASN on V01 approved?

**Current setting.** You expanded the status list on Dec 21 but did not restate this part.

**Recommended [R]: Finals plus signed and filed versions, and approve the ASN on V01.**

- **Why:** Keeps packages smaller and clear about which version counts, while the expanded status list tracks the drafts.
- **Affects:** Archive trigger (decision 15), retention.

**Alternative:** Archive all drafts. Full history, but larger and more cluttered packages.

**Example.** A contract: keep the signed final; drafts stay in working storage.

### 4. Decision 20: client delivery ID details (guide item 34 follow-up)

**Kevin's answer:** Answered with addition [K, Dec 21, 10:21 AM ET]: agreed with R, plus a client code assigned to every client at client intake (4 or 5 digits or characters, per best practice). Client deliverables begin with the client code, and the client identifier is the prefix for their deliverables. Clients receive only the selected files Kevin provides as deliverables; they may request originals, but that is not the normal course. Client code length and placement still to be proposed.

**Question.** For the client identifier (random 4 characters plus sequence): which alphabet, how is the sequence padded, what are the short job codes, and do proofs still get a watermark?

**Current setting.** You decided on Dec 21: 30-day link; client gets its own ID, not the WEBID; optional short job code of 6 to 10 characters; set ID plus sequence for multiple sets.

**Recommended [R]: Use the Crockford alphabet (no I, L, O, U) for the random 4. Pad the sequence to 4 digits for small deliveries and 5 for large ones. Keep a short list of job codes of 6 to 10 characters. Keep watermarks on proofs.**

- **Why:** Crockford avoids look-alike characters when a client reads an ID back to you. Fixed padding keeps names sorting correctly. Watermarks protect unpaid proofs.
- **Affects:** Delivery sets, WEBID crosswalk.

**Alternative:** Use all letters and digits, and pad every sequence to 5 digits. Simpler, but easier to misread and less compact for small sets.

**Example.** `HAINLST-K7Q2_0001.jpg`; multiple sets `HAINLST-K7Q2-S02_0001.jpg` (illustrative).

### 5. N13: TT-ID details (guide item 6 follow-up)

**Kevin's answer:** Open [K, Dec 21, 10:21 AM ET]: "5 may change based on current 3/4 above." Held until items 3 and 4 are settled.

**Kevin's later answer:** Answered in part [K, Dec 21, 12:55 PM ET]: Sequence is written as 4 digits plus a letter, with the letter after the digits (for example `0001A`). Kevin: "A=0 zeros. B=1 zero C=2 zeros so 0000B-9999B= 10000-9999 and 0000C-9999C=100000-999999". The B and C ranges as written do not fit 4 digits, so the sequence mapping is awaiting Kevin's clarification. Pipeline version: a random unique 3-character ID assigned to every pipeline change, not readable, looked up in a pipeline version table starting at pipeline version 1.0.0. All versions within one major version share the middle character, assigned when that major version is created. Minor versions change the left and right characters. Patches change only the rightmost character. This replaces the recommendation that the version be written as digits like `300`. Random part length still not restated.

**Kevin's confirmation:** Confirmed [K, Dec 21, 12:59 PM ET]: each sequence letter covers 10,000 numbers. A is 1 to 9,999 (`0001A` to `9999A`), B is 10,000 to 19,999 (`0000B` to `9999B`), C is 20,000 to 29,999 (`0000C` to `9999C`), and so on through Z. Kevin said his 12:55 PM ranges were a mistake. Value = letter index times 10,000 plus the 4 digits. Capacity through Z: 259,999 (A holds 9,999 if `0000A` is unused). Random part length still not restated; 8 characters kept unless Kevin says otherwise.

**Kevin's modification:** Modification [K, Dec 21, 1:04 PM ET]: Kevin wrote "lets make this modification TT omit the hyphan 0001A-KK7 (check letter". roK reads this as dropping the hyphen right after `TT`, giving `TT0001A-KK7` followed by the check and the random part, for example `TT0001A-KK7N3HEAE2RQ` (illustrative). The hyphen between the sequence and the pipeline version stays. Random part length (8 or 4) still not chosen.

**Random part:** Approved [K, Dec 21, 1:12 PM ET]: the TT-ID random part is 6 Crockford characters, chosen so the total length does not match other identifiers. Full TT-ID format as recorded: `TT` + sequence (4 digits + letter after the digits) + `-` + 3-character pipeline version ID + check + 6 random characters, 18 characters total. Illustrative: `TT0001A-KK7N3HEAE2` (check letter between digits) or `TT0001A-KKA5ZHEAE2` (check digit between letters). The check is always the opposite type from the character before it and the character after it.

**Question.** For your TT-ID layout: how long is the random Crockford part, how is the 3-character pipeline version written, does the sequence letter start at A, and is a check that can be a digit acceptable?

**Current setting.** You agreed to the recommendation with your layout: `TT-` + sequence (4 digits + letter) + 3-character pipeline version + check + random Crockford, with the check the opposite type from its neighbors.

**Recommended [R]: Random part of 8 characters; pipeline version written as its digits, for example `300` for 3.0.0; sequence letter starts at A; TT check uses CRC-32 mod 36 so it can be a digit or a letter.**

- **Why:** 8 characters keeps clashes rare. Digit versions make the opposite-type rule predictable. Starting at A follows your wording.
- **Affects:** D/V labels (N14), database counters, offline issuing.

**Alternative:** Random part of 6 characters, and version written with a letter, for example `3A0`. Shorter IDs, but more redraws and less room before clashes.

**Example.** `TT-A0001-300N3HEAE2RQ` (illustrative prototype).

### 6. N13: who issues TT-IDs

**Kevin's answer:** Answered [K, Dec 21, 10:21 AM ET]: an automated ID service issues TT-IDs; Myra monitors it and modifies it if necessary.

**Question.** Who issues TT-IDs: the automated ID service, or Myra?

**Current setting.** Not set.

**Recommended [R]: The ID service issues TT-IDs, with Myra as owner and reviewer.**

- **Why:** Matches your wish that the system runs fully automated while Myra stays in charge.
- **Affects:** Automation design, one-minting-authority rule.

**Alternative:** Myra issues TT-IDs herself. Direct control, but issuing stops when she is unavailable.

### 7. Website PPIDs: may the ID service issue them for Myra?

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: yes. The ID service may issue website PPIDs for Myra.

**Question.** Your accepted exception lets Myra issue website PPIDs outside `bamid`. May the automated ID service issue them on her behalf?

**Current setting.** Open proposal in note 22.

**Recommended [R]: Yes. The service issues merged PPIDs using the repurposed `mint-ppid` logic under Myra's ownership; Myra reviews and corrects, and your approval still controls what goes live.**

- **Why:** Lets website PPIDs be issued when Myra is unavailable, while keeping her in charge.
- **Affects:** Website launch, automation.

**Alternative:** Only Myra issues PPIDs. Keeps the exception narrow, but issuing waits on her.

### 8. Identifier database: Neon or Supabase

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. Neon, separate database.

**Question.** Which cloud database holds the identifier master?

**Current setting.** Open in note 22. You have a Neon project for the website; most Supabase projects are inactive.

**Recommended [R]: Neon, in a separate database from the website tables, with nightly dumps to the NAS and disaster copy B.**

- **Why:** Plain Postgres is enough, BAM already uses Neon, and branches allow safe schema tests. Its history is only 6 hours, so nightly dumps are required.
- **Affects:** Backups, automation, cost.

**Alternative:** Supabase, if you want its dashboard, auth or built-in API for a review app. Pick a plan that does not pause.

### 9. Offline issuing

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved.

**Question.** May a device issue IDs while offline, or should offline work only record intake and wait for the service?

**Current setting.** Open proposal in note 22.

**Recommended [R]: Offline devices record intake, hashes and notes freely. Sequential IDs offline only from reserved number blocks; random IDs offline only as provisional until the cloud confirms them.**

- **Why:** Keeps offline work moving without ever issuing the same ID twice.
- **Affects:** Sync design, TT-ID and PPID issuing.

**Alternative:** Offline work records intake only; all IDs are issued by the service when back online. Simplest and safest, but no IDs while offline.

### 10. ID service location

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. Primary on Hetzner, standby on bamnas.

**Question.** Where does the automated ID service run?

**Current setting.** Open proposal in note 22.

**Recommended [R]: Primary on the Hetzner server, standby on bamnas.**

- **Why:** Hetzner is the production host; bamnas keeps working on your network if Hetzner is down.
- **Affects:** Team C cutover, automation.

**Alternative:** Primary on bamnas, standby on Hetzner. Keeps issuing local, but depends on your home network and power.

### 11. Decision 12: `bamadmin` and `KevinBaron`

**Kevin's answer:** Answered [K, Dec 21, 10:21 AM ET]: `bamadmin` and `KevinBaron` are two different accounts. Kevin uses `bamadmin` for admin changes and `KevinBaron` as his user account for his files such as iCloud backups. Files are not stored under `bamadmin`; things are only set up there. R approved: both stay protected from change.

**Question.** Are `bamadmin` and `KevinBaron` the same NAS account?

**Current setting.** Your Dec 1 instruction protected `KevinBaron`; on Dec 21 you protected `bamadmin`.

**Recommended [R]: Treat both as protected from any change until you confirm.**

- **Why:** Avoids changing your own NAS access by mistake.
- **Affects:** Service accounts, final security hardening.

**Alternative:** Tell me which account is yours, and only that one is protected.

### 12. N16: old code databases and date-style shoot values

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. Date-style shoot values kept as capture dates.

**Question.** You said old code databases should be cleared and not used. Should the 68 date-style shoot values in media-review (such as `260708`) be cleared as old codes, or kept as plain dates?

**Current setting.** Nothing cleared. Myra's location and shoot tables are empty; media-review has no location codes.

**Recommended [R]: Keep the date values as capture dates, since they are dates, not codes. Before clearing any old code database, save a dated backup, and route media-review changes through Myra.**

- **Why:** Dates remain useful metadata, and a backup keeps the deletion gate and your expired-repository decision intact.
- **Affects:** Fresh code assignment, website PPIDs.

**Alternative:** Clear the date values too. Cleaner tables, but loses recorded capture dates.

### 13. Dec 11 digit-first location code

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. Uppercase digit-first location code follows the written pattern, `4K2P`.

**Question.** The Dec 11 pattern for a digit-first location code is digit, letter, digit, letter, but its example `4Kp2` is digit, letter, letter, digit. Which is right?

> [!NOTE]
> **v1.0.0-rc Correction (Misread Fix):** In the Dec 11 spec, the digit-first pattern was written `#Aa#` (digit, uppercase letter, lowercase letter, digit), so `4Kp2` **matched** `#Aa#` and was not a typo. Kevin's Dec 21, 10:21 AM ET answer locked the uppercase alternating form **`4K2P`**, and `ids.place` in [[22 Identifier Database Design.sql]] permits all three uppercase patterns (`^([A-Z][0-9][A-Z][0-9]|[0-9][A-Z][0-9][A-Z]|[0-9][A-Z]{2}[0-9])$`).

**Current setting.** Unconfirmed; the generator code is not on the box.

**Recommended [R]: Follow the written pattern, so the uppercase form is `4K2P`, unless the generator code shows otherwise.**

- **Why:** The pattern is the rule; the example may be a typo. The number of possible codes is the same either way.
- **Affects:** Location code assignment, database checks.

**Alternative:** Follow the example, `4KP2`. Matches the documented example, but breaks the alternating pattern.

**Example.** `4K2P` or `4KP2`.

### 14. Decision 21: warnings before your destruction override

**Kevin's answer:** Approved with change [K, Dec 21, 10:21 AM ET]: three warnings, then confirmation, and the override is logged; but the confirmation is not the full SHA-256. Use a short portion, for example the first 4 and last 6 characters of the SHA-256 of the exact list.

**Question.** What are the "proper warnings" before you override and destroy a file, folder or database?

**Current setting.** You named roK retention owner with eight approvers, and kept your override after proper warnings. Warnings not defined.

**Recommended [R]: Use the existing break-glass pattern: three warnings in order, then you confirm with the SHA-256 of the exact list to be destroyed, and the override is logged.**

- **Why:** Reuses a rule you already set, and makes sure the override is deliberate and recorded.
- **Affects:** Deletion gate, retention register.

**Alternative:** One confirmation prompt. Faster, but easier to destroy the wrong thing.

### 15. Retention register

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. Rose drafts the retention register.

**Question.** Should the retention register be created now, and who drafts it?

**Current setting.** No retention register exists. Nothing is disposed of until it does.

**Recommended [R]: Rose drafts the retention register, with retention periods per record class, for your approval.**

- **Why:** Rose leads records, and disposal cannot start without it.
- **Affects:** Destruction approvals, archives.

**Alternative:** roK drafts it as retention owner. Fine, but Rose knows the records best.

### 16. Decision 14: setting that omits sensitive records from the cloud

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved.

**Question.** How should the setting or directive work that leaves privileged, medical and benefits records out of cloud copy B?

**Current setting.** You decided they may go to the cloud but can be omitted with a setting or directive.

**Recommended [R]: A per-class setting, default on (included, encrypted before upload), which you can switch off per class or per folder.**

- **Why:** Keeps your default of allowing cloud copies while letting you exclude a class at any time.
- **Affects:** Disaster copy B, backups.

**Alternative:** Default off for sensitive classes, switched on only when you say. More private, but weaker disaster coverage unless you remember to enable it.

### 17. Decision 4: original media folder layout

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. Read-only check of the original media layout on bamnas.

**Question.** What is the actual folder layout in `G_OriginalMedia`?

**Current setting.** You believe it is `YYYY/YY-MM/YY-MM-DD`. The earlier design wrote `G_OriginalMedia/{BAM or PER}/YYYY/YYYY-MM-DD_{job-or-event}/`.

**Recommended [R]: Check the folders on bamnas read-only, then record the real layout, keeping Lightroom's access working.**

- **Why:** Avoids planning around a layout that may not match the drive.
- **Affects:** Lightroom, inventory run.

**Alternative:** Adopt `YYYY/YY-MM/YY-MM-DD` as the rule regardless. Clear, but may require moving originals, which your rules avoid.

### 18. Go-live gate item 1: `paperless` share

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved.

**Question.** Gate item 1 cuts the `paperless` share back from read-write for every user. You said that share is your drop path to trigger Paperless intake. How should it be secured?

**Current setting.** Flagged for revisiting.

**Recommended [R]: Keep your write access to the `paperless` drop share; limit other users and service accounts to what their jobs need.**

- **Why:** Keeps your intake path working while limiting other access.
- **Affects:** Paperless automation, security gate.

**Alternative:** Use a separate drop folder that feeds Paperless, and lock the `paperless` share. More separation, but changes your workflow.

### 19. Decision 3: Time Machine Macs

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved.

**Question.** How many Macs use Time Machine, and what sizes?

**Current setting.** You approved keeping the 2 TB total.

**Recommended [R]: Split the 2 TB evenly between the Macs you name.**

- **Why:** Simple and within the approved quota.
- **Affects:** Storage plan.

**Alternative:** Give each Mac a size based on its disk. Better fit, but needs each Mac's size.

### 20. Compiled ID review guidance for Myra

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. Note 24 goes to Myra under this approval.

**Question.** Do you approve the draft review guidance for Myra (note 24), and should it be sent to her?

**Current setting.** Drafted, not sent.

**Recommended [R]: Review note 24, then I send it to Myra once you approve.**

- **Why:** You asked for clear guidance to Myra; she should see it only after you approve it.
- **Affects:** Compiled IDs (N5).

**Alternative:** Change the steps first.

### 21. Before website PPIDs can be issued

**Kevin's answer:** Approved [K, Dec 21, 10:21 AM ET]: R approved. `mint-ppid` to be changed to the merged format and RULES.md updated by Myra. Not done yet.

**Question.** Two carry-overs remain: `mint-ppid` still writes the PR #17 format, and media-review RULES.md still says no PPI IDs until you approve PPI v1.3. May these be updated?

**Current setting.** Not changed.

**Recommended [R]: Have `mint-ppid` changed to the merged format, and have Myra update RULES.md to reflect your merged PPID decision, after you approve.**

- **Why:** Removes the last rule and code blockers before website PPIDs are issued.
- **Affects:** Website launch.

**Alternative:** Leave both until the inventory run is done.

## Quick answer sheet

| # | Question | Accept recommendation? | Your choice |
| --- | --- | --- | --- |
| 1 | Decision 1: approve the AIRFILE ID set (guide item 1) | | |
| 2 | Decision 8: does the TMP ID rename files? (guide item 15) | | |
| 3 | Decision 18: what goes into archive packages (guide item 27, second part) | | |
| 4 | Decision 20: client delivery ID details (guide item 34 follow-up) | | |
| 5 | N13: TT-ID details (guide item 6 follow-up) | | |
| 6 | N13: who issues TT-IDs | | |
| 7 | Website PPIDs: may the ID service issue them for Myra? | | |
| 8 | Identifier database: Neon or Supabase | | |
| 9 | Offline issuing | | |
| 10 | ID service location | | |
| 11 | Decision 12: `bamadmin` and `KevinBaron` | | |
| 12 | N16: old code databases and date-style shoot values | | |
| 13 | Dec 11 digit-first location code | | |
| 14 | Decision 21: warnings before your destruction override | | |
| 15 | Retention register | | |
| 16 | Decision 14: setting that omits sensitive records from the cloud | | |
| 17 | Decision 4: original media folder layout | | |
| 18 | Go-live gate item 1: `paperless` share | | |
| 19 | Decision 3: Time Machine Macs | | |
| 20 | Compiled ID review guidance for Myra | | |
| 21 | Before website PPIDs can be issued | | |
