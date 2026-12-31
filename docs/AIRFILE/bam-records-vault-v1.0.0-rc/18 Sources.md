---
title: "Sources"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Sources

Back to [[00 Start Here]]

All sources were read only. None was modified.

| Source | Path or location | Used for |
| --- | --- | --- |
| AIRFILE Instruction v1.1.0-draft (Dec 2) | `/workspace/team/shared/rok/AIRFILE-Instruction.md` | Design, IDs, pipelines, storage, archives, 21 decisions, security gate, job schedule |
| bamnas system v2.1 | `/workspace/team/shared/rok/bamnas-system-v2.1.md` | Backbone (merged into AIRFILE spec) |
| Records system v2, AIRFILE records section v1, policy v1 | `/workspace/team/shared/rose/` | Paper scanning, retention, records pipelines |
| Media pipeline v2.0.4 | `/workspace/team/shared/myra/media-pipeline-v2.md` | Stages S0 to S10 |
| NAS tree v2.3.1 | `/workspace/team/shared/rex/nas-tree-v2.md` | Volumes, trees, backups, clouds |
| Access and integrity v2.5.0 | `/workspace/team/shared/cody/access-and-integrity-v2.md` | Service accounts, gate |
| `bamid` spec v2.1.4 | `/workspace/team/shared/draco/id-check-tool-spec-v2.md` | Tool behavior |
| PPI v1.3 | `/workspace/team/shared/rok/PPI-v1.md`, `/workspace/team/shared/myra/ppi/` | Interim PP IDs |
| AIRFILE 3.0.0 cutover plan (Dec 8) | `/workspace/team/shared/rok/hw-review/src/op.txt` | Gates, identifier crosswalk |
| AIRFILE 3.0.0 operator vault | `/workspace/team/shared/rok/hw-review/src/AIRFILE/` | Procedures: labels, compare, checkout, OPRA, archive |
| Dec 11 locked decisions | GitHub `Redbaron13/air` `docs/DECISIONS-2026-12-11.md` | Locked rules |
| README | GitHub `Redbaron13/air` `README.md` | Status section 8, identifier architecture |
| Pipeline audit | GitHub `docs/AIRFILE/Pipeline-Audit-And-Recommendations.md` | Blockers, matrix |
| Identifier repository | GitHub `docs/AIRFILE/Identifier-Repository.md`, `docs/AIRFILE/results/identifier-repository-sample.json` | PP- format |
| Code | GitHub `pipeline/air/pp_ids.py`, `airfile/repository.py`, `airfile/bamid.py`, `airfile/media_ids.py`, `pipeline/air/group.py` | Checked prefixes, kinds, compiled ID rule |
| PR #17 | GitHub `Redbaron13/air` pull 17, merged 2026-12-18 23:55:57 UTC = 6:55 PM ET | PP- IDs, registry, R2, hardening |
| Inventories | `/workspace/team/shared/myra/onedrive-media-inventory-2026-12-09/`, `/workspace/team/shared/rok/media-inventory-2026-12-09/`, `/workspace/staging/hero-v7-pack/incoming/INVENTORY.md` (Dec 15) | Gate 1 starting point, prefixes |
| Site slot maps | `workspace/team/shared/myra/site-placement-v1.json`, `myra/site-media-map-v1.md`, `myra/ppi/provisional-selects-v1.csv`, `/workspace/site-media-map/`, `uni/site-photo-map/` | Website PPID reference |
| Site repos | GitHub `Redbaron13/bam-site-media-map` PR #1 (draft); `Redbaron13/baron-aerial-web` PR #23 (draft) | Slot resolver behavior |
| Kevin, Dec 21, 12:18 and 12:19 AM ET | Review comments on v0.5 | PPID purpose and precursor decision |
| Kevin, Dec 21, 1:11, 1:27 and 1:33 AM ET | Review comments on v0.6 | Merged PPID format, Dec 11 codes, uppercase, TT-IDs, D001/V001 idea, PR #17 retirement, protocol and pipeline scope |
| Media-review catalog | `/workspace/team/shared/myra/media-review/` (read-only query) | 120 items, 0 pp_id (rechecked Dec 21 for v0.7) |
| v0.6 archive | `/workspace/team/shared/rok/bam-records-vault-v0.6-archive/` | Previous version, unchanged |
| v0.7 archive | `/workspace/team/shared/rok/bam-records-vault-v0.7-archive/` | Previous version, unchanged |
| Kevin, Dec 21, 2:08 AM ET | Review comments on v0.7 | Decision guide request; database, offline, interoperability and automation wishes |
| Neon and Supabase connectors | Read-only project lists, Dec 21 | Existing projects for the cloud master comparison |
| Local PostgreSQL 16 test database on the box | Loaded `22 Identifier Database Design.sql` | Schema check only; nothing applied elsewhere. Production and CI now use PostgreSQL 17. |

## Not verified (live-host checks pending)

- Actual live PostgreSQL version on **Neon PostgreSQL master** (run `SELECT version();`).
- Current state of `bamnas` shares, **Paperless-ngx live version** (`[U]`; local staging was tested at `3.5.1`, API 9) and settings, encrypted mounts.
- Repo test results (taken from the repo's own report).
- The exact wording of Kevin's Dec 15 prefix key.
