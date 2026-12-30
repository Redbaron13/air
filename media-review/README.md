# Media Review Catalog (owner: Myra Media Manager)

Operational bot-team review catalog in the AIR repository. Other bots query it read-only and append findings or corrections with their bot name. It can feed AIRFILE later. It does not mint PPI IDs and it does not activate AIRFILE production cutover.

Central record of reviewed photos and videos so bots stop re-reviewing the same files.
SQLite (WAL) + FTS5, Python 3 standard library only. Aligned with PPI v1.3 column names.
Runtime `media_review.db`, `inbox/`, `vault/`, and `exports/` stay out of Git.

`location_id` and `shoot_id` are assigned at ingest. The place code is random and reused for the same normalized location label. The shoot code is five characters from the capture day and hour: `DDY##` in even years (`NG636` is 11 December 2026 at 9:00) and `YDD##` in odd years (`7NG36` is 11 December 2027 at 9:00). The hour slot is `hour * 4` (`00` at midnight through `92` at 11 PM); another visit in that hour adds 1. A plain sort of one year's codes follows the calendar down to the hour, including when files are ingested out of order. `regroup` and `merge-locations` are the owner commands a GUI can call. Both require `--reason`, record the actor, and do not change file paths. See `docs/DECISIONS-2026-12-11.md`.

Path: `media-review/` in this repository.

```
media_review.db            master DB (WAL)
schema.sql                 tables, indexes, guard triggers, media_fts
bin/media-review           CLI
lib/catalog.py             implementation
inbox/findings/            new findings dropped by any bot (append-only JSON)
inbox/corrections/         correction requests dropped by any bot (append-only JSON)
inbox/processed/           inbox files after Myra ingests them
vault/                     Obsidian-ready Markdown (_Index.md, Corrections-Queue.md, shoots/, items/)
exports/media_items.csv    CSV mirror
exports/notion-sync-payload.json   payload for syncing to Kevin's private Notion hub
tests/test_catalog.py      unittest suite (always uses a temp --db-dir)
```

## For every bot (read-only)

The CLI opens `media_review.db` with `?mode=ro` for all of these. Never write to the DB file directly.

```bash
MR=media-review/bin/media-review

# Before reviewing a file, check whether someone already did.
$MR query --path DJI_0179                 # also shows findings still waiting in the inbox (PENDING)
$MR query --q "water tower" --shoot 261109 --location Milltown --shot-angle nadir --json
$MR query --ppid PP-NM --qc-status pass --clearance-status cleared --client-status self-initiated
$MR get <item_id | src_id | pp_id | sha256 | path> --json
$MR stats

# New finding (writes inbox/findings/<utc>_<bot>_<id>.json).
# Refused (exit 3) if the file is already in the catalog or already waiting in the inbox.
$MR submit-new --bot uni --source-system onedrive --file-path "/path/DJI_0001.JPG" \
   --media-type photo --project north-munn --shoot 261109 --location "North Munn Avenue" \
   --shot-angle oblique --description "Rooftop units, west face" --qc-status pass

# Correction to an existing item (writes inbox/corrections/...). Never edits the item.
$MR submit-correction --bot cody --target <item_id> --reason "faces visible" \
   --patch '{"clearance_status": "needs-blur", "review_note": "two faces at left"}'
```

Query filters: `--q --shoot --location --ppid --path --src-id --project --shot-angle --qc-status --clearance-status --client-status --limit --no-inbox --json`.

Allowed values:
- `source_system`: onedrive, nas, box-staging, gdrive, local, other
- `media_type`: photo, video, render, hyperlapse, report, other (`still` is accepted as photo)
- `shot_angle`: oblique, nadir, horizon, interior, hyperlapse, orbit, vertical, ortho, dem, 3d, still-frame, other
- `qc_status`: pass, review, fail, not-checked
- `clearance_status`: cleared, needs-cody, needs-blur, hold, rejected, unchecked
- `client_status`: self-initiated, client-cleared, client-private, unknown
- `ownership`: own, client. Missing ownership stays blocked for cloud AI.
- `cloud_ok`: 0 or 1, default 0. A client job may go to cloud only when Kevin sets `cloud_ok` to 1.
- `kevin_approved`: y, n. `review_status`: reviewed, needs-recheck, superseded

A correction `--patch` may set any content field plus `review_note` (appended to `review_notes`). Older names are accepted: `source_path`, `project`, `view_type`, `privacy_status`, `privacy_notes`, `location`, `shoot`, `added_by_bot`, `added_at`.

If a new finding has the same filename as a catalog item but a different path, `submit-new` accepts it with a warning. `--auto-approve-new` leaves it pending so Myra can decide.

## For Myra (owner)

```bash
$MR init --owner-myra                                   # create folders + DB, safe to rerun
$MR ingest-inbox --owner-myra [--auto-approve-new]      # inbox JSON -> submissions, archive to inbox/processed
$MR review-queue --owner-myra [--status pending|approved|rejected|all] [--json]
$MR approve-submission --owner-myra <submission_id> [--note "..."]
$MR reject-submission --owner-myra <submission_id> --note "why"
$MR import-json --owner-myra seed.json                  # bulk backfill; reports duplicates and invalid rows
$MR export-all --owner-myra                             # vault/ + exports/, logs each to sync_log
```

`--auto-approve-new` merges only valid, non-duplicate new findings. Duplicates and invalid rows stay pending for review. Corrections always need explicit approval.

## Guardrails

- `media_items` and `review_notes` have triggers that abort INSERT/UPDATE unless the 1-row `write_gate` table is unlocked by Myra's owner helper, which unlocks it inside one transaction and relocks it before commit. `media_items` rows can never be deleted; use `review_status = superseded`.
- `audit_log` and `review_notes` are append-only (update/delete abort). Decided submissions cannot be changed again.
- Every master insert, update, note, approval, rejection and import is logged in `audit_log` with before/after JSON.
- All bots share one Linux user, so these are guardrails against accidents, not a security boundary.

## Vault

`export-all` regenerates `vault/` deterministically and removes stale `items/` and `shoots/` pages, so the vault stays 1:1 with the DB. Do not hand-edit generated pages.
