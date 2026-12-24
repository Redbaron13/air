---
title: "Deferred Final Tasks"
version: 1.0.0-rc
date: 2026-12-23
status: "SUPERSEDED by v1.0.0-rc — P0 Security Un-Deferred; see 17 Access and Go-Live Security Gate"
owner: roK
---

# Deferred Final Tasks *(SUPERSEDED by v1.0.0-rc)*

Back to [[00 Start Here]]

> [!CAUTION]
> **SUPERSEDED by v1.0.0-rc — P0 Security Un-Deferred:**
> Do **not** treat item `F1` below as deferred. Under `v0.9.1 / v0.9.2 / v1.0.0-rc`, **NAS security hardening is mandatory P0 before any real data, live cloud credentials, or production ID minting** — including 2FA, secret vaulting, `rokbot` split, scoped `paperless/staging/kevin-drop/` (never raw `consume/`), and hardening `UGREENlink`.
>
> **Authoritative Gate:** [[17 Access and Go-Live Security Gate]] (all 8 items must pass before go-live). The Dec 21, 2026 8:48 AM ET entry below is preserved strictly for historical audit trail.

| # | Task | Original Dec 21 decision (historical) | Original trigger (superseded) | Current status (`v1.0.0-rc`) |
| --- | --- | --- | --- | --- |
| F1 | NAS security hardening: 2FA on for NAS admins; NAS passwords, disaster B key, shared-folder encryption keys and cloud database credentials in the vault. Keep UGREENlink on as a backup remote path and harden its attack surface instead of turning it off (hardening steps to be proposed and reviewed by Cody). Update go-live gate items 3 and 4, which currently assume UGREENlink off. | Dec 21, 2026, 8:48 AM ET: "Yes, but not at this juncture." Larger attack surface accepted until then for ease of access. | ~~All devices set up, the pipeline working correctly, and Kevin no longer needs to access the device outside Tailscale~~ | **SUPERSEDED — Un-deferred to P0 mandatory gate; tracked in [[17 Access and Go-Live Security Gate]]** |
