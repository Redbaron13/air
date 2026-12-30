---
title: "Protocol and Pipeline Scope"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — aligned with revised specification; pending Kevin sign-off"
owner: roK
---

# Protocol and Pipeline Scope

Back to [[00 Start Here]]

New in v0.7. This note records how Kevin split the full BAM records management protocol from the BAM media pipeline on Dec 21, 2026, 1:11 AM ET.

## Kevin's words, paraphrased [K, Dec 21, 1:11 AM ET]

- PR #17 is the part that was supposed to be for the entire NAS-wide and business-wide identifiers, for when records, papers, files, media, music and other items are categorized, stored and inventoried.
- That serves an entirely different pipeline, which needs to track the type of file. For now those are another registry entirely, so they are not part of the BAM pipeline for media for the website. They belong to the full BAM records management protocol.
- The protocol is the larger manager, with the BAM media pipeline sitting within that larger schema. They should not conflict; they are merely two different things.

## The hierarchy

```
BAM record management protocol (the larger manager, this vault)
|
+-- NAS-wide / business-wide identifier registry (separate registry)
|     records, papers, files, media, music and other stored items
|     tracks the type of file; used when items are categorized, stored and inventoried
|     includes: DOCID, Paperless ASN, ORQ, OPR, ARC, and the other protocol IDs
|     the role Kevin says PR #17 was meant for
|
+-- BAM media pipeline (sits inside the protocol)
      website PPIDs: merged format (6-digit SEQ), Myra owner; automated id_service may issue for her
      TT-IDs: TT{L}{NNNNN}-{VVV}{RRRRRR}-{C} (20 chars, ISO 7064 Mod 37,36; tracks every item run)
      AIRFILE media IDs (WEBID [internal-only], IVID, derivatives; TMP deprecated for new media,
        retained read-only for legacy crosswalks) and client delivery IDs (CLIENT5 prefix)
```

## Rules between the two levels [R, drawn from Kevin's statement]

1. **Separate registries.** The business-wide registry and the BAM media pipeline each keep their own IDs. Neither writes into the other's registry.
2. **No shared prefixes.** `PP-` means a website PPID. `TT` (no hyphen after `TT`, i.e., `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`) means a pipeline tracking ID. Neither prefix is reused for the business-wide registry. The PR #17 `PP-` IDs, including the `PP-` link label on AIRFILE codes (`PP-DOC-...`), are retired to the read-only `expired` schema plus a dated export (N15 resolved Dec 21, 9:29 AM ET), so `PP-` stops meaning three things.
3. **Links are allowed, merging is not.** A media file can be listed in both places. The link is recorded as a crosswalk row (for example by SHA-256), and neither ID is renamed to match the other.
4. **The protocol governs both.** Retention, disposition, backups and the deletion gate apply across the protocol, including the media pipeline's files.

## What is not decided

- The name, format and issuer of the business-wide identifiers (`biz` schema) are not decided here. Kevin said they are another registry for now.
- *(Resolved Dec 21 / v1.0.0-rc:)* PR #17 expired repository location (N15: read-only `expired` schema + dated export; `PP-DOC-...` retired) and TT-ID format (N13: `TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}`, ISO 7064 Mod 37,36; see [[26 Revised AIRFILE Specification (BAM Media Pipeline)]]).
