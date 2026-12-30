---
title: "Folder Setup and Automations"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Folder Setup and Automations

Back to [[00 Start Here]]

All of this is design. None of these folders have been created on bamnas by this plan. Placement is Rex's after Kevin approves.

## 1. Planned trees per share

### Media
```
N_MediaPipeliNe/                 vol1
  01-inbox/
    current/
    historical/<source>-<YYYYMMDD>/
    checkin/
  02..08 stages/
  _test/
  admin/                         working CSV registry; B1 copies hourly
G_OriginalMedia/                 vol2, read-only SMB; Lightroom YYYY/YY-MM/YY-MM-DD/ preserved
  admin/registry/                dated registry copies
M_Medialibrary/                  vol2
  current/<job_id>/
    derivatives/                 public PPID (_1920w/_1080p/_thumb/_proof); WEBID internal-only
    deliveries/<delivery-id>/    CLIENT5-{JOB-}{DELIV4}{-SNN}_{SEQ}.{ext} (30-day link)
  archive/<job_id>/
```

### Records
```
paperless/                       vol2 (API-first; NEVER raw consume/)
  staging/
    kevin-drop/                  Kevin's drop path → svc-records → REST API
    scanner-01/                  → svc-records → REST API
    scanner-02/                  → svc-records → REST API
    digital/                     cloud router landing → svc-records → REST API
    review/
  media/  export/  backups/exports/
```
*(Paperless-ngx config: Tika + Gotenberg, `pdfa_sha256` split, `EMPTY_TRASH_DELAY=90`, nightly `document_exporter`. Local staging tested at `3.5.1` (API 9); `bamnas` live version `[U]`.)*

### Archives, OPRA, transfer
```
A_Archives/                      vol2
  _intake/  _review/  _index/  _registry/
  containers/YYYY/<ARC>/
  packages/{bam,legal,school,personal,media}/YYYY/<ARC>_<scope>/
  paper/box-index.csv
R_OPRA/                          vol2
  OPRARepositoryIntake/[ORQ-.../]
  records/<ORQ>/
  _review/
  _admin/{opra.sqlite (superseded), snapshots/}   # opra.* & priv.place_geo in self-hosted PostgreSQL 16 on bam-core-02
T_Transfer/                      vol2
  full-drives/<label>-<YYYYMMDD>/
  historical-records/
  historical-archives/
```

### Work areas and others
```
L_Library/Managed/<managed-id>/  vol2, automated names, versions kept
W_WorkDir/Active/<checkout-id>_<job_id>/   vol1, free names
F_FileShare/Shared/              vol2, free names
B_BAM/  E_Education/  K_Personal/  vol2
C_CopyBackups/                   vol2
  vol1/{N_MediaPipeliNe-admin, W_WorkDir, docker-config}/
  idtool/
D_Development/bam-idtool/{code, state}/    vol2 (id_service support; Postgres 16 on bam-core-02 primary, HPE backup)
TimeMachine (share)              vol2, 2 TB
```

## 2. Intake folders

| Intake | Folder | Job | Trigger |
| --- | --- | --- | --- |
| Current media | `N_MediaPipeliNe/01-inbox/current/` | I1 | Every 15 min, 7 AM to 10 PM |
| Historical media | `N_MediaPipeliNe/01-inbox/historical/<source>-<date>/` | I2 | On demand after Kevin approves sources |
| Check-in | `N_MediaPipeliNe/01-inbox/checkin/` | T5 | On demand, daily 6 PM sweep |
| Current records | `paperless/staging/kevin-drop/`, `paperless/staging/scanner-0x/` → `svc-records` → REST API *(never raw `consume/`)* | I3 | Every 15 min, 7 AM to 10 PM |
| Historical records | `T_Transfer/historical-records/` | I4 | On demand |
| Historical archives | `T_Transfer/historical-archives/`, `A_Archives/_intake/` | I6 | On demand, daily 9 PM sweep |
| Full drives | `T_Transfer/full-drives/<label>-<date>/` | I2 with `--source full-drive` | On demand |
| OPRA | `R_OPRA/OPRARepositoryIntake/` | I8 | Every 15 min, 7 AM to 10 PM |

Repo drop convention (Dec 8): `$AIRFILE_STATE/drop/current/SOURCE/KEY.partial/`, renamed to `KEY.ready` when closed. AIRFILE lanes: `current`, `historical`, `cloud-stage`.

## 3. Cloud inbox and outbox

| Cloud | NAS folder |
| --- | --- |
| Dropbox | `F_FileShare/_cloud/dropbox/{inbox,outbox}/` |
| Google Drive, 3 to 5 accounts | `F_FileShare/_cloud/google/<account-slug>/{inbox,outbox}/` |
| OneDrive personal | `K_Personal/_cloud/onedrive-personal/{inbox,outbox}/` |
| OneDrive for Business | `B_BAM/_cloud/onedrive-business/{inbox,outbox}/` |
| Seton Hall OneDrive | `E_Education/_cloud/onedrive-shu/{inbox,outbox}/` |

- Two one-way UGOS Cloud Drives tasks per cloud (job CS, every 15 min, 7 AM to 10 PM, `svc-cloudsync-<cloud>`). Fallback: rclone `copy`, never `sync`. Not tested on bamnas [U].
- Router I5 (`svc-ingest`) copies inbox files to the media inbox or `paperless/staging/digital/`. It cannot read `outbox/` or `R_OPRA`.
- Outbox gets derivatives and selects only.

## 4. Shared, Active, Managed

Flow [K]: Managed to Active (check-out copies) to Managed (check-in makes a new revision) to archives and backups. Originals are never checked out. See [[16 Features]].

## 5. Archive packages

A1 builds `A_Archives/packages/<class>/YYYY/ARC-..._<scope>/` with `files/`, `manifest.csv`, `manifest.sha256`, `package.json`; media sets move to `M_Medialibrary/archive/<job_id>/`. See [[06 Archives]].

## 6. Backups and Time Machine

| Job | Creates or moves | When |
| --- | --- | --- |
| B1 | Volume 1 data and counter dump to `C_CopyBackups/` | Hourly for admin; nightly 1:00 AM |
| B2 | Paperless `document_exporter` to `paperless/backups/exports/` (`EMPTY_TRASH_DELAY=90`) | Nightly 1:30 AM |
| S1 | Snapshots, 30-day | Daily 2:00 AM |
| B4 | Disaster B (Backblaze B2, ≥60–90 day object lock, encrypted, `restic check --read-data-subset`; `cloud_b_allowed = false` default on sensitive classes) | Nightly 2:30 AM |
| M1 | Scrub | First Sunday 3:00 AM |
| M2 | SMART | Sunday 4:00 AM |
| V2 | Snapshot check | Sunday 5:00 AM |
| B3 | Cold copy (**≥16 TB upgrade recommended**; 5 TB interim priority 1–4 only) | Weekly when plugged in |
| B4A | Disaster A offsite drive | Monthly |
| TM | Time Machine | macOS hourly |

## 7. Service-account folders

| Account | Writes | Notes |
| --- | --- | --- |
| `svc-ingest` | Media inbox, Managed landing, working registry, ID counter | Only writer of the counter; runs router I5 |
| `svc-records` | `paperless` only | Replaces `paperless-svc` grants |
| `svc-records-file` | Paperless API | Only holder of the Paperless token |
| `svc-checkout` / `svc-checkin` | Active (out), Managed versions (in) | |
| `svc-archive` | Archive landing | Create-only on `_intake/` |
| `svc-backup` | Backup target only | |
| `svc-verify` | Restore scratch only | |
| `svc-cloudsync-<cloud>` | That cloud's folder | |
| `svc-opra` | `R_OPRA` only | Proposed |
| `svc-tm-<mac>` | That Mac's Time Machine | |
| `svc-rose` | Kevin's Nov 25 four shares | **Kept on `R_OPRA` with audit** [K, Dec 21, Decision 5] |

Names are proposals (Cody access v2.5.0). None created.

## 8. AIRFILE repo services (local)

| Service | Port | Creates |
| --- | --- | --- |
| General desk | 127.0.0.1:8765 | Pilot state under `AIRFILE_STATE` |
| Private OPRA console | 8776 | Private OPRA root |
| Delivery gateway | 8777 | Signed package links |
| Bun review console | 3000 | Reads AIR journal |

`tools/secure_and_bring_live.sh --secure-only` tightens permissions (0600/0700) and checks hygiene; `--bring-live` also runs tests and status checks (PR #17).
