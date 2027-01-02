---
title: "Access and Go-Live Security Gate"
version: 0.9.1
date: 2026-12-21
status: "bamnas hardening deferred until project completion (Kevin, Dec 29, 2026)"
owner: roK
---

# Access and Go-Live Security Gate

Back to [[00 Start Here]]

## Access principles (Cody; aligned v0.9.1)

- Least privilege per service account (see [[15 Folder Setup and Automations]] section 7) and **real PostgreSQL `GRANT`/`REVOKE` roles** in [[22 Identifier Database Design.sql]].
- **`opra.*` and `priv.place_geo` isolated:** Never granted to `id_reader` or website resolvers.
- Bots never hold cloud tokens. Kevin does each OAuth sign-in himself.
- **Single authority:** `id_service` (Hetzner primary / `bamnas` standby via `sync.writer_lease` fencing epochs) is the sole DB writer.

## Go-live security gate (checklist retained; bamnas hardening deferred)

> **Kevin, Dec 29, 2026:** bamnas hardening (2FA, secret vaulting, `rokbot` split, `UGREENlink` hardening) **stays deferred until the project is complete**, consistent with Decision 16 on Dec 21. The checklist below remains the deferred to-do list. It is **not** a go-live or ingest blocker.

1. **`paperless` share scoped:** Replace blanket RW-for-all with a **scoped write-only drop folder** (`paperless/staging/kevin-drop/` — **NOT** raw `consume/`, so `svc-records` runs `D0–D2` before calling the Paperless REST API!) for Kevin's PC + `svc-records` service access only. Preserves Kevin's drag-and-drop workflow without exposing the entire DMS share or bypassing `DOCID` minting ([[29 Paperless-ngx Integration Architecture]]).
2. **`R_OPRA` / `svc-rose` explicit audit:** Documented Kevin override keeps `svc-rose` on `R_OPRA` with audit logging; Paperless copies of OPRA documents remain **off by default** until redaction check is verified.
3. **2FA + Secret Vaulting (deferred until project completion):** 2FA enabled on `bamadmin`, `KevinBaron`, and all cloud/GitHub/B2/R2/bam-core-02 accounts *(self-hosted PG17 `air-db` on `bam-core-02` replaces Neon per PR #28 / `docs/INFRA-BAM-CORE-02.md`)*. NAS passwords, Disaster B crypt key, and shared-folder encryption keys moved into secret vault (no plaintext keys left on writable shares).
4. **`UGREENlink` hardened (deferred until project completion):** UPnP off; WebDAV, FTPS, and NFS off unless required by a named job. Named NFSv3 job exemptions (scoped strictly to local LAN/hypervisor subnets): `C_CopyBackups` (Proxmox `vzdump`), `W_WorkDir` (WebODM), `N_MediaPipeliNe` (media pipeline), and `paperless` (records; API-first intake, never raw `consume/`). If `UGREENlink` remains enabled, enforce 2FA, strong password, IP/rate limits, and audit alerting; prefer Tailscale for ongoing admin access.
5. **Sensitive-class cloud exclusion:** Every pipeline, cloud outbox, and Disaster B job excludes `I_Infrastructure`, `OpenClaw`, and any row with `cloud_b_allowed = false` (`privileged`, `medical`, `benefits`, `opra` default off).
6. **Paperless share links disabled** for service users and never used for privileged, OPRA, medical, or benefits documents.
7. **`rokbot` split & demoted (deferred until project completion):** Replace shared `rokbot` admin account with individual named accounts for Rex and `roK` so audit logs attribute actions to real operators; no admin login saved on BAM10LPC.
8. **Backup & restore verified:** One real V3 restore (`restic check --read-data-subset=5%` + 10-file sample + registry hash match) passed and logged in `ids.restore_verification`, with **≥60-day object lock** confirmed on B2.

Plus: settle the encrypted-mount reboot question with a read-only check before designating `bamnas` as HA standby.

## Repo production gates

`AIRFILE_MODE` stays `pilot` until `cutover_inventory`, pinned `AIRFILE_BAMID_ID` and `AIRFILE_BAMID_COMMAND`, independent ledger, and distinct operator and restore secrets are verified (README section 6).
