---
title: "Deferred Final Tasks"
version: 1.0.0-rc
date: 2026-12-29
status: "F1 deferred until project completion (Kevin, Dec 29, 2026)"
owner: roK
---

# Deferred Final Tasks

Back to [[00 Start Here]]

> [!NOTE]
> **F1 is deferred until the project is complete.** Kevin's Dec 29, 2026 ruling keeps bamnas hardening (2FA, secret vaulting, `rokbot` split, `UGREENlink` hardening) deferred, consistent with Decision 16 on Dec 21, 2026, 8:48 AM ET. The checklist below remains the deferred to-do list. Hardening is not a go-live or ingest blocker.
>
> The Dec 21, 2026 8:48 AM ET entry is preserved. See also [[17 Access and Go-Live Security Gate]].

| # | Task | Original Dec 21 decision | Trigger | Current status (`v1.0.0-rc`) |
| --- | --- | --- | --- | --- |
| F1 | NAS security hardening: 2FA on for NAS admins; NAS passwords, disaster B key, shared-folder encryption keys and cloud database credentials in the vault. Keep UGREENlink on as a backup remote path and harden its attack surface instead of turning it off (hardening steps to be proposed and reviewed by Cody). Update go-live gate items 3 and 4, which currently assume UGREENlink off. | Dec 21, 2026, 8:48 AM ET: "Yes, but not at this juncture." Larger attack surface accepted until then for ease of access. | All devices set up, the pipeline working correctly, and Kevin no longer needs to access the device outside Tailscale. Kevin, Dec 29, 2026: deferred until the project is complete. | **Deferred until project completion.** Checklist retained; not a go-live or ingest blocker. |
