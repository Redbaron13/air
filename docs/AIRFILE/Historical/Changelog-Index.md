# AIRFILE Historical Archive & Changelog Index

Back to [Start Here](../Start-Here.md).

This document is the **single index** for all superseded / retired / historical AIRFILE files moved out of the vault root on **December 23, 2026**, paired with the full version changelog. Nothing was deleted — every file below is preserved for traceability, audit history, and rollback reference.

---

## 1. Chronological Version Changelog

| Version | Date (ET) | Summary | Where to Inspect |
| :--- | :--- | :--- | :--- |
| **v1.0.0-rc** *(Active baseline — Source of Truth)* | 2026-12-23 | Full consistency scrub across all 34 vault notes (body text aligned with banners); verified live `media-review/lib/place_ids.py` (`#aA#`/`#Aa#` → `4KP2`, 202,800 codes; 5th visit takes next unused `00–99` slot); synced into `Redbaron13/air` `docs/AIRFILE/`. | [Start Here](../Start-Here.md) · [Note 30](../bam-records-vault-v1.0.0-rc/30%20Master%20Architecture%2C%20Conflict%20Audit%20and%20Network%20Topology.md) · [Vault Changelog](../bam-records-vault-v1.0.0-rc/Changelog.md) |
| **v0.9.2** *(Superseded by v1.0.0-rc)* | 2026-12-22 | Paperless-ngx runtime-grounded fixes: API-first intake (`staging/kevin-drop/`), V02 ASN rescan `UNIQUE` crash fix, Tika + Gotenberg, MD5 vs SHA-256 & `pdfa_sha256` column, `EMPTY_TRASH_DELAY=90` + nightly `document_exporter`, Workflow webhooks, `K_Personal` single-copy rule. | [Start Here](../Start-Here.md) · [Vault Changelog](../bam-records-vault-v1.0.0-rc/Changelog.md) · [Note 29](../bam-records-vault-v1.0.0-rc/29%20Paperless-ngx%20Integration%20Architecture.md) |
| **v0.9.1** *(Superseded by v1.0.0-rc)* | 2026-12-21 | Full audit + sandboxed walkthrough + SQL v0.9.1 fixes: ISO 7064 Mod 37,36 check digits, `TT-ID` (`TT{L}{NNNN}-{VVV}{RRRRRR}-{C}`), `TMP` deprecated, 6-digit `PPID` `SEQ`, `WEBID` internal-only, unified `_1920w` renditions, 8 SQL bugs fixed + real `GRANT`/`REVOKE` + `writer_lease`, Lightroom Classic integration (Note 27), P0 security un-deferred, ≥60–90 day B2 object lock. | [Note 28 Rationale](../bam-records-vault-v1.0.0-rc/28%20v0.9.1%20Revision%20Rationale%20and%20Change%20Summary.md) · [Review Report](../v1.0.0-rc-review/bam_pipeline_review_report.md) |
| **v0.9** *(Vault Draft)* | 2026-12-21 | Merged AIRFILE draft pulling together Dec 2 spec, PPI v1.3, Dec 11 decisions, and Dec 21 decisions through 1:12 PM ET. | [Vault Changelog](../bam-records-vault-v1.0.0-rc/Changelog.md) |
| **v0.8 / v0.7 / v0.6 / v0.5** | 2026-12-21 | Progressive vault drafts establishing Neon/SQLite DB design, 34-decision guide, merged website PPID format, and protocol vs. pipeline split. | [Vault Changelog](../bam-records-vault-v1.0.0-rc/Changelog.md) |
| **PR #17 (`PP-` Repo)** *(Retired)* | 2026-12-12 | Pre-pipeline permanent `PP-` identifier repository (`pipeline/air/pp_ids.py`, `mint-ppid`). Retired by Kevin Dec 21 into `expired` schema; `mint-ppid` repurposed for merged website PPIDs. | [Identifier-Repository.md](Identifier-Repository.md) · [Pipeline-Audit-And-Recommendations.md](Pipeline-Audit-And-Recommendations.md) |
| **AIRFILE 3.0.0** *(Superseded baseline)* | 2026-12-08 | Original copy-only operator release (local SQLite, `airfile-run` desk/OPRA/delivery, 1,204 & 4,004 file stress runs, Dec 8 printed PDFs & JSON outputs). | Section 2 below |

---

## 2. Historical Files Preserved in `Historical/`

### Superseded Markdown Documents

| Historical File | Date / Version | Why Moved to Historical | Active Replacement |
| :--- | :--- | :--- | :--- |
| [Identifier-Repository.md](Identifier-Repository.md) | Dec 12, 2026 (PR #17) | PR #17 `PP-` ID format retired to `expired` schema by Kevin (Dec 21, 1:11 AM ET) | [02 Identifiers](../bam-records-vault-v1.0.0-rc/02%20Identifiers.md) |
| [Pipeline-Audit-And-Recommendations.md](Pipeline-Audit-And-Recommendations.md) | Dec 11–12, 2026 | Earlier audit predating Dec 21 decisions, v0.9.1 SQL fixes, Lightroom & Paperless audits | [BAM Pipeline Review Report](../v1.0.0-rc-review/bam_pipeline_review_report.md) |
| [Acceptance.md](Acceptance.md) | Dec 8, 2026 (v3.0.0) | Earlier v3.0.0 staging acceptance register superseded by v1.0.0-rc gates | [17 Access and Go-Live Security Gate](../bam-records-vault-v1.0.0-rc/17%20Access%20and%20Go-Live%20Security%20Gate.md) · [26 §16](../bam-records-vault-v1.0.0-rc/26%20Revised%20AIRFILE%20Specification%20%28BAM%20Media%20Pipeline%29.md) |
| [Procedures.md](Procedures.md) | Dec 8, 2026 (v3.0.0) | Old v3.0.0 operator desk procedures predating `TT-ID`, API-first Paperless & Lightroom workflows | [04 Media and BAM Pipeline](../bam-records-vault-v1.0.0-rc/04%20Media%20and%20BAM%20Pipeline.md) · [27 Lightroom](../bam-records-vault-v1.0.0-rc/27%20Lightroom%20Classic%20and%20Creative%20Software%20Integration.md) · [29 Paperless](../bam-records-vault-v1.0.0-rc/29%20Paperless-ngx%20Integration%20Architecture.md) |
| [Recovery.md](Recovery.md) | Dec 8, 2026 (v3.0.0) | Old NAS-local SQLite `bamid` recovery guide superseded by Neon/Hetzner HA lease & ≥60–90d lock | [10 Backups and Deletion Gate](../bam-records-vault-v1.0.0-rc/10%20Backups%20and%20Deletion%20Gate.md) · [22 DB Design](../bam-records-vault-v1.0.0-rc/22%20Identifier%20Database%20Design.md) |
| [Stress-Report.md](Stress-Report.md) | Dec 8, 2026 (v3.0.0) | Baseline v3.0.0 1,204/4,004-file local stress run (kept as historical benchmark) | [BAM Pipeline Review Report](../v1.0.0-rc-review/bam_pipeline_review_report.md) · [`bam_sandbox/`](../v1.0.0-rc-review/bam_sandbox/) |
| [README-Copy.md](README-Copy.md) | Dec 8–12, 2026 | Snapshot copy of `Redbaron13/air` repo `README.md` | [26 Revised AIRFILE Specification](../bam-records-vault-v1.0.0-rc/26%20Revised%20AIRFILE%20Specification%20%28BAM%20Media%20Pipeline%29.md) |

### Printed PDFs (Local Vault Only — Not Tracked in Git)
- `AIRFILE-Procedures-Guidebook.pdf` & `AIRFILE-Stress-Report.pdf` (preserved in local Obsidian vault `Historical/Print/`)

### Legacy Diagrams (`Historical/assets/`)
- [workflow.png](assets/workflow.png) — Dec 8 v3.0.0 process diagram
- [stress-results.png](assets/stress-results.png) — Dec 8 v3.0.0 elapsed-time chart

### Dec 8–12 Numeric Evidence JSONs (`Historical/results/`)
- [identifier-repository-sample.json](results/identifier-repository-sample.json)
- [live-services.json](results/live-services.json)
- [operator-1204.json](results/operator-1204.json)
- [operator-4004.json](results/operator-4004.json)
- [operator-5204.json](results/operator-5204.json)
- [paired-paperless.json](results/paired-paperless.json)
- [pipeline-extended-stress.json](results/pipeline-extended-stress.json)
- [verification.json](results/verification.json)
- [workflow-verification.json](results/workflow-verification.json)
