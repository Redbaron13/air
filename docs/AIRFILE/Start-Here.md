# AIRFILE & BAM Media Pipeline — Start Here

**Active Specification: `v1.0.0-rc` · December 23, 2026.** *(Canonical source of truth synced to `Redbaron13/air` under `docs/AIRFILE/` — `AIR` is the full Baron Records Management System, with `bam-media-pipeline` nested inside it.)*
Open `AIRFILE` as an Obsidian vault. Only **active v1.0.0-rc documents** are linked below. All superseded v3.0.0 / Dec 8–12 / PR #17 files, printed PDFs, legacy diagrams, and historical test outputs are preserved in [`Historical/`](Historical/Changelog-Index.md).

## Active Specifications & References (v1.0.0-rc)

| Your task | Active File |
| :--- | :--- |
| **Master Architecture, Full Conflict Audit & Network Topology** (all systems, AI gateway, LAN/Tailscale) | [30 Master Architecture, Conflict Audit and Network Topology](bam-records-vault-v1.0.0-rc/30%20Master%20Architecture%2C%20Conflict%20Audit%20and%20Network%20Topology.md) |
| **HP Server Diagnostics & Proxmox Cutover Plan** (pre-install tests, VMs 101–104) | [31 HP Server Diagnostics and Proxmox Cutover Plan](bam-records-vault-v1.0.0-rc/31%20HP%20Server%20Diagnostics%20and%20Proxmox%20Cutover%20Plan.md) |
| **Master AIRFILE Specification** (BAM Media Pipeline inside full protocol) | [26 Revised AIRFILE Specification (BAM Media Pipeline)](bam-records-vault-v1.0.0-rc/26%20Revised%20AIRFILE%20Specification%20%28BAM%20Media%20Pipeline%29.md) |
| **Understand why every v0.9.1/v1.0.0-rc change was made** (alternatives & pipeline impact) | [28 v0.9.1 Revision Rationale and Change Summary](bam-records-vault-v1.0.0-rc/28%20v0.9.1%20Revision%20Rationale%20and%20Change%20Summary.md) |
| **Browse the full v1.0.0-rc vault index** (all 33 active/supporting notes) | [00 Start Here (Vault Index)](bam-records-vault-v1.0.0-rc/00%20Start%20Here.md) |
| **Check identifier formats & check digits** (ISO 7064 Mod 37,36, TT-ID, 6-digit PPID) | [02 Identifiers](bam-records-vault-v1.0.0-rc/02%20Identifiers.md) |
| **Run media pipeline stages S0–S10** (precursor-stub S2 fix, sidecars, routing) | [04 Media and BAM Pipeline](bam-records-vault-v1.0.0-rc/04%20Media%20and%20BAM%20Pipeline.md) |
| **Integrate Lightroom Classic & creative apps** (`.lrcat`, XMP, Virtual Copy DAG, DJI/NLE) | [27 Lightroom Classic and Creative Software Integration](bam-records-vault-v1.0.0-rc/27%20Lightroom%20Classic%20and%20Creative%20Software%20Integration.md) |
| **Integrate Paperless-ngx & records** (API-first intake, ASN rescans, Tika/Gotenberg, PDF/A) | [29 Paperless-ngx Integration Architecture](bam-records-vault-v1.0.0-rc/29%20Paperless-ngx%20Integration%20Architecture.md) · [03 Records and Paper](bam-records-vault-v1.0.0-rc/03%20Records%20and%20Paper.md) |
| **Deploy or migrate the PostgreSQL database** (53 tables, RBAC, HA lease, GiST) | [22 Identifier Database Design](bam-records-vault-v1.0.0-rc/22%20Identifier%20Database%20Design.md) · [DDL SQL](bam-records-vault-v1.0.0-rc/22%20Identifier%20Database%20Design.sql) · [v0.8→v0.9.1 Migration](bam-records-vault-v1.0.0-rc/22%20Identifier%20Database%20Design.migration_v08_to_v091.sql) |
| **Backups, ≥60–90 day object lock, restore tests & deletion gate** | [10 Backups and Deletion Gate](bam-records-vault-v1.0.0-rc/10%20Backups%20and%20Deletion%20Gate.md) |
| **Security & Go-Live P0 checklist** (2FA, vaulting, `rokbot` split, `UGREENlink`) | [17 Access and Go-Live Security Gate](bam-records-vault-v1.0.0-rc/17%20Access%20and%20Go-Live%20Security%20Gate.md) |
| **Review SOP for Myra** (no `mtime` fallback, LR triage reuse, backup reviewer) | [24 Compiled ID Review Guidance for Myra](bam-records-vault-v1.0.0-rc/24%20Compiled%20ID%20Review%20Guidance%20for%20Myra.md) |
| **Ranked Recommendations, Gap Resolutions & Roadmap** (Ranks 1–18, alternates & impact) | [Recommendations and Gap Resolution v1.0.0](v1.0.0-rc-review/Recommendations-and-Gap-Resolution-v1.0.0.md) |
| **Policies, SOPs (1–10), Unintended Consequences & Software Matrix** | [Policies and Procedures v1.0.0](v1.0.0-rc-review/Policies-and-Procedures-v1.0.0.md) |
| **`NASID` Proposed Draft (`v0.1-draft` — NOT implemented yet)** | [NASID Proposed Draft v0.1](v1.0.0-rc-review/NASID-Proposed-Draft-v0.1.md) |
| **Read the full engineering audit & stress-test findings** | [BAM Pipeline Review Report](v1.0.0-rc-review/bam_pipeline_review_report.md) |
| **Inspect or run the sandboxed prototype & unit tests** (11/11 passing) | [`v1.0.0-rc-review/bam_sandbox/`](v1.0.0-rc-review/bam_sandbox/) |

## Historical Archive & Changelog Index

Superseded v3.0.0 operator docs, retired PR #17 `PP-` identifier specs, Dec 8–12 audits, printed PDFs, diagrams, and raw benchmark JSONs are kept intact outside the active list. Access them through the changelog index:

- **[Historical Changelog & Archive Index](Historical/Changelog-Index.md)**
