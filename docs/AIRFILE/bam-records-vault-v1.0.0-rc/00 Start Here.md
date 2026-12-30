---
title: "BAM Record Management Plan v1.0.0-rc"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# BAM Record Management Plan v1.0.0-rc

**Status:** Release Candidate v1.0.0-rc (scrubbed for consistency across notes; pending Kevin sign-off & live-host checks).
**Version:** 1.0.0-rc. **Date:** Wednesday, Dec 23, 2026 (ET). **Prepared by:** roK.
**Scope:** design only. Nothing in this vault has been built, created or changed on bamnas, in the `Redbaron13/air` repo, in R2, in Myra's registries, or in any source file. No IDs have been issued.

## What this is

This is the one place that pulls together the BAM record management design: the Dec 2 AIRFILE spec (`AIRFILE-Instruction.md` v1.1.0-draft), the Dec 8 AIRFILE 3.0.0 cutover plan, the Dec 11 locked decisions, the Dec 9 interim PPI IDs, the Dec 15 filename prefixes, and PR #17 (merged Dec 18, 2026, 6:55 PM ET). It covers records, paper, media, OPRA, archives, storage, backups, disposition, the ID script, the folder setup, and the BAM pipeline.

It is **not** yet approved for production cutover. It merges what was decided, says where the sources disagreed, and tracks the few remaining open/unverified items. Version 0.6 added Kevin's Dec 21 decisions on the website PPID. Version 0.7 added his Dec 21 decisions (1:11 to 1:33 AM ET): merged website PPID format, TT-IDs for pipeline tracking, retiring PR #17 PP- IDs, and the split between the full protocol and the BAM media pipeline. Version 0.8 added the open-decision guide and identifier database design. Versions 0.9.1–0.9.3 applied ISO 7064 Mod 37,36 check digits, TT-ID natural sort, 6-digit PPID `SEQ`, `CLIENT5`, Lightroom integration, Paperless-ngx API-first intake, P0 security/backup hardening, and the full conflict audit. **v1.0.0-rc** scrubs all vault notes for consistency and awaits Kevin's final approval and live-host checks.

## Two levels: the protocol and the BAM media pipeline (Kevin, Dec 21, 1:11 AM ET) [K]

The BAM record management protocol is the larger manager. The BAM media pipeline sits inside that larger schema. The NAS-wide and business-wide identifiers for records, papers, files, media, music and other stored items, which track file type as things are categorized, stored and inventoried, are a separate registry under the full protocol. The website PP-IDs and the pipeline TT-IDs belong to the BAM media pipeline. The two must not conflict; they are two different things. See [[20 Protocol and Pipeline Scope]].

## Short answer to your Dec 21 questions

| Question | Answer |
| --- | --- |
| Did we settle on a final BAM record management plan? | No. Decisions exist, but they were spread across several files. This vault is the first single merged draft, and it is not approved. |
| Are the decisions memorialized? | Yes. Your Dec 11 rules are in `docs/DECISIONS-2026-12-11.md` (PR #16), your Dec 2 decisions in the AIRFILE spec, and your Dec 21 answers to all 21 section 13 decisions and N1–N16 in [[14 Decision Log]] and [[13 Open Decisions]]. Only a handful of implementation confirmations and live-host checks remain. |
| Paper, media and other files: disposition and storage? | Rules exist (never auto-delete, deletion gate, retention register first). roK is retention owner with 8 approvers required for permanent archival destruction (`bamadmin` break-glass reserved for Kevin). No retention register yet, so nothing gets disposed of. See [[07 Disposition and Retention]] and [[08 Storage and Tiers]]. |
| Automated file creation script? | Designed as `bamid` backed by `id_service` (Hetzner primary / HP Proxmox standby #1 / `bamnas` standby #2 via `sync.writer_lease` `fencing_epoch`) and Neon PostgreSQL master. PR #17 PP- IDs (including `PP-DOC-...`) are retired into the `expired` schema; `id_service` handles delegated minting for website PPIDs. See [[09 Automated ID and File Creation]]. |
| BAM pipeline processing? | Working locally in pilot mode for most parts. Several parts are scaffolded or blocked. See [[11 Pipeline Processing Status]]. |
| The media inventory run? | Approved as cutover Gate 1: read-only, copy-only, pilot, no permanent IDs. See [[12 Media Inventory Run (Gate 1)]]. |
| Website PPIDs? | Dec 21 & v1.0.0-rc: precursor to the BAM ID, merged PPI v1.3 layout with Dec 11 `LOC` (uppercase) and `SHOOT` (1-hour slot × 4), **6-digit `SEQ` (`000001–999999`)**, `B` Before / `A` After (no slash), unified `_1920w` / `_1080p` / `_thumb` / `_proof` renditions, for example `PP-EOHL-K4P2-NG636-V000001` (illustrative). `PP-` is for the website and `TT` (`TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`) is for pipeline tracking. See [[19 Website PPID Reference]]. |

## Notes in this vault

1. [[01 Plan Overview and Status]]
2. [[02 Identifiers]] (every ID type, in full)
3. [[03 Records and Paper]]
4. [[04 Media and BAM Pipeline]]
5. [[05 OPRA]]
6. [[06 Archives]]
7. [[07 Disposition and Retention]]
8. [[08 Storage and Tiers]]
9. [[09 Automated ID and File Creation]]
10. [[10 Backups and Deletion Gate]]
11. [[11 Pipeline Processing Status]]
12. [[12 Media Inventory Run (Gate 1)]]
13. [[13 Open Decisions]]
14. [[14 Decision Log]]
15. [[15 Folder Setup and Automations]]
16. [[16 Features]]
17. [[17 Access and Go-Live Security Gate]]
18. [[18 Sources]]
19. [[19 Website PPID Reference]]
20. [[20 Protocol and Pipeline Scope]] (new in v0.7)
21. [[21 Open Decision Guide]] (historical guide for the 34 Dec 21 decisions, now mostly answered)
22. [[22 Identifier Database Design]] (Neon PostgreSQL master; SQL in `22 Identifier Database Design.sql`)
23. [[23 Deferred Final Tasks]]
24. [[24 Compiled ID Review Guidance for Myra]]
25. [[25 Follow-up Questions Guide]] (new Dec 21, 9:58 AM ET)
26. [[26 Revised AIRFILE Specification (BAM Media Pipeline)]] (revised v0.9.1; master BAM media pipeline AIRFILE spec)
27. [[27 Lightroom Classic and Creative Software Integration]] (new in v0.9.1; Lightroom `.lrcat`, XMP snapshots, Publish Service JSON manifest, DJI/NLE/photogrammetry routing)
28. [[28 v0.9.1 Revision Rationale and Change Summary]] (new in v0.9.1; action taken, alternatives considered, why better, and pipeline impact for every revision)
29. [[29 Paperless-ngx Integration Architecture]] (new in v0.9.2; API-first intake, ASN rescan fix, Tika/Gotenberg, SHA-256 vs MD5 & PDF/A hash split, Trash/backup reality, `K_Personal` single-copy rule)
30. [[30 Master Architecture, Conflict Audit and Network Topology]] (new in v0.9.3; full remaining-vs-resolved conflict audit, external systems, HP Proxmox, MyCloud Home migration, AI Gateway, LAN & Tailscale topology)
31. [[31 HP Server Diagnostics and Proxmox Cutover Plan]] (new Dec 24, 2026; pre-Proxmox hardware inventory, Memtest/SMART/stress-ng/fio/iperf3 diagnostics, VM/LXC layout 101–104, cutover sign-off)
32. [[Changelog]]

## Labels used in this vault

- **[K]** Kevin decided this, per the cited source.
- **[V]** Verified by roK against the cited file or code on Dec 21, 2026.
- **[U]** Unverified. Must be checked before anyone relies on it.
- **[P]** Proposal. Needs Kevin's approval.
- **[R]** Recommendation from roK.
