---
title: "Storage and Tiers"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Storage and Tiers

Back to [[00 Start Here]]

## Hardware facts (Rex tree v2.3.1)

One NAS, RAID 1, 2 x 16 TB. Volume 1 is ext4, 2.88 TiB, no snapshots. Volume 2 is btrfs, 10 TiB, snapshots available. Both are the same box in the same house, so a second copy on the NAS is not a backup.

## Storage map (AIRFILE spec section 2)

| Path | Volume | Holds | Naming |
| --- | --- | --- | --- |
| `N_MediaPipeliNe/01-inbox/{current, historical/<source>-<date>, checkin}` | 1 | Media landing and working stages | Automated |
| `G_OriginalMedia/` | 2 | Write-once media originals (Lightroom layout `YYYY/YY-MM/YY-MM-DD/` preserved; read-only SMB) | Automated (`TT-ID`; `TMP` deprecated) |
| `G_OriginalMedia/admin/registry/` | 2 | Dated registry snapshots plus `.sha256` | `YYYY-MM-DDTHHMMSS.*` |
| `M_Medialibrary/{current, archive}` | 2 | Selects, web derivatives (`_1920w` / `_1080p` / `_thumb` / `_proof`), delivery sets (`CLIENT5`) | Automated (`PPID` public; `CLIENT5` client; `WEBID` internal-only) |
| `L_Library/Managed/<managed-id>/` | 2 | Managed work area | Automated only [K] |
| `W_WorkDir/Active/<checkout-id>/` | 1 | Active work, checked-out copies | Free [K] |
| `F_FileShare/Shared/` | 2 | Shared area for people | Free [K] |
| `paperless/` | 2 | Paperless-ngx (`staging/kevin-drop/`, `staging/scanner-0x/` → `svc-records` → REST API; never raw `consume/`) | Paperless storage paths |
| `R_OPRA/` | 2 | OPRA repository (`opra.*` in Neon PostgreSQL; `opra.sqlite` superseded as primary) | Automated |
| `A_Archives/` | 2 | ARC containers and sealed packages | `ARC-YYYY-NNNNN-C` |
| `T_Transfer/{full-drives, historical-records, historical-archives}` | 2 | Bulk landing, never canonical | `<label>-<date>` |
| `D_Development/bam-idtool/{state, code}` | 2 | `bamid` / `id_service` standby #2 support & code (Neon PostgreSQL master) | Tool-owned |
| `C_CopyBackups/` | 2 | Copies of Volume 1 data, same-box only | Job-owned |
| `TimeMachine` share | 2 | Mac backups, 2 TB whole share [K] | macOS |
| `F_FileShare/_cloud/dropbox/` | 2 | Dropbox inbox/outbox | Fixed |
| `F_FileShare/_cloud/google/<account-slug>/` | 2 | One per Google account (3 to 5) [K] | Fixed |
| `K_Personal/_cloud/onedrive-personal/` | 2 | OneDrive personal | Fixed |
| `B_BAM/_cloud/onedrive-business/` | 2 | OneDrive for Business [K] | Fixed |
| `E_Education/_cloud/onedrive-shu/` | 2 | Seton Hall OneDrive, attempt only [K] | Fixed |
| `V_Ventures/{RBR,WBRB,OPRAHouse,Estate}/` | 2 | Smaller/older ventures (`OPH` strictly separate from `R_OPRA/`) [K] | `CATID` folders |

Full folder trees: [[15 Folder Setup and Automations]].

## Tiers

| Tier | What | Status |
| --- | --- | --- |
| Primary | bamnas Volume 2 (RAID 1) | In place |
| Snapshots | Undo only, not backup | Planned |
| Same-box copies | `C_CopyBackups/` | Same-box protection only [K] |
| Cold | **Confirmed interim (Dec 24, 2026) [K]:** Kevin's **5 TB external drive scoped strictly to Priority Tiers 1–4** (`1` registries/counter dump, `2` Paperless exports, `3` `R_OPRA`, `4` `A_Archives`) until a ≥16–20 TB drive is bought | Interim Active [K] |
| Disaster A | Offsite rotated drive, monthly | Both built; A alternate [K] |
| Disaster B | **Backblaze B2** archive-only cloud copy [K, Dec 21, Decision 2], encrypted before upload, **≥60–90 day object lock**, nightly, `restic check --read-data-subset`; `cloud_b_allowed = false` default on sensitive classes | Decided [K]; bucket & budget setup pending |
| Time Machine | Mac backups | 2 TB [K] |

## Cloud publishing and object storage (PR #17)

- Cloudflare R2, S3 or GCS hold **public derivatives only**, under `bam/web/stills/<compiled_id>/<tier>.webp`. Private originals never leave private storage.
- R2 is object storage, not a database. Metadata goes to **Neon PostgreSQL master** (verify actual PG version via `SELECT version();`). Live credentials are not set.
- PPI v1.3 planned private R2 copies under `pp/{PROJECT}/original/` and web copies under `pp/{PROJECT}/web/`. Not set up.

## Cloud inboxes

Each cloud folder has exactly `inbox/` and `outbox/`. One-way only. iCloud is not supported by UGOS Cloud Drives. Kevin's OneDrive folder `BAM Copy of Export\Transfer` is on the PC's personal OneDrive and is not visible through the work-account OneDrive connector (Dec 15 inventory).

## Encrypted mounts [U]

`A_Archives`, `G_OriginalMedia`, `R_OPRA`, `B_BAM` and `E_Education` show as encrypted mounts. They may need unlocking after every reboot. Not verified on bamnas.
