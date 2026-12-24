---
title: "Backups and Deletion Gate"
version: 0.9.1
date: 2026-12-21
status: "Revised v0.9.1 — recommended fixes applied for Kevin's sign-off"
owner: roK
---

# Backups and Deletion Gate

Back to [[00 Start Here]]

## Backup tiers (AIRFILE spec 5.11)

1. Snapshots (S1): undo only.
2. `C_CopyBackups` on Volume 2 (B1): same-box protection only [K].
3. Paperless export (B2).
4. Cold (B3): **Confirmed interim (Dec 24, 2026) [K]:** Kevin's **5 TB external drive scoped strictly to Priority Tiers 1–4** (`1` registries/counter dump, `2` Paperless exports, `3` `R_OPRA`, `4` `A_Archives`). Tiers 5–8 (`G_OriginalMedia`, `B_BAM`/`E_Education`, `K_Personal`, `M_Medialibrary/archive`) rely on RAID 1 + Disaster B (B2 ≥60–90d lock) + Offsite Drive A until a ≥16–20 TB drive is purchased.
5. Disaster (B4): A offsite drive monthly; B archive-only cloud (Backblaze B2), nightly, default for `cloud_b_allowed = true` items (**false by default** for `privileged`, `medical`, `benefits`, and `opra` classes!).

Every job is Incremental, never Mirror. Nightly compressed `.lrcat` Lightroom catalog backup (with SHA-256, excluding `*.lrdata` caches) is included in B1 and B4.

## Cold priority

1 registries and counter dump, 2 Paperless exports, 3 `R_OPRA`, 4 `A_Archives`, 5 `G_OriginalMedia/BAM`, 6 `B_BAM` and `E_Education`, 7 `G_OriginalMedia/PER` and `K_Personal`, 8 `M_Medialibrary/archive`. Stops and reports when full.

## Disaster B controls (Revised v0.9.1)

restic or rclone crypt, AES-256. Key in three copies (vault, sealed paper offsite, and **encrypted/root-only** runtime secret — avoid leaving a plaintext readable key on the same NAS share exposed via `UGREENlink`). Backup credential cannot delete; **object lock or versioning of at least 60–90 days** *(v0.9.1 fix: v0.9 specified 30 days, which was SHORTER than the 35-day restore-test window, letting silent corruption expire out of lock before V3 detected it!)*. Privileged, medical, benefits, and OPRA classes enforce `cloud_b_allowed = false` in `ids.identifier` unless Kevin explicitly opts a class or folder in.

## Restore tests (Cody; logged to `ids.restore_verification`)

| Job | What | When |
| --- | --- | --- |
| V1 | Registry hash-chain check (`ids.audit_log`) | After every run |
| V2 | Snapshot check | Sunday 5:00 AM ET |
| V3 | `restic check --read-data-subset=5%` + 10-file sample restore + newest registry copy SHA-256 match | Monthly |
| V4 | Full drill off bamnas, keys only from the vault | Yearly |
| V6 | Log watch + alert | On failure |

Anything not restore-tested in 35 days is reported as unverified.

## Deletion gate (Dec 11; clarified v0.9.1)

- **Scope:** The 8-approver unanimous gate (`roK` + Lenny, Fin, Vera, Bob, Rex IT, Myra, Hector, Rose) applies to **permanent archival destruction**. Routine scratch/inbox/temp cleanup after verified copy-promotion follows automated retention checks (verified backup SHA-256 + pack-level readback in `ids.restore_verification`) without stalling on 8-way unanimity.
- **Offsite verification (v0.9.1 realistic standard):** Replaces infeasible literal full-TB egress readback of every manifest member with **verified pack-level repository integrity (`restic check --read-data-subset`) plus full member SHA-256 presence in the latest verified backup snapshot manifest**.
- **Kevin break-glass / override:** Requires **`bamadmin`** interactive session (admin account — **not** user account `KevinBaron`!), three warnings in order, `BREAK-GLASS` plus partial SHA-256 confirmation of the exact manifest list (first 4 + last 6 hex chars). HTTP desk strips the interactive flag; bots/service accounts cannot invoke it. Logged permanently to `ids.deletion_audit` (immutable trigger) with explicit flag stating whether offsite backup verification was also bypassed.
- The gate is additional to the retention register (Rose to draft). Nothing is permanently disposed of until the retention register exists ([[07 Disposition and Retention]]).

## Restore rule for IDs [K]

After any restore of the authority: `reconcile`; mint nothing until each counter passes the highest issued ID.
