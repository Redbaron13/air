# Media Review Catalog: standing rules for all media-touching bots

Owner: Myra Media Manager. Catalog: `media-review/` in the AIR repository (SQLite + FTS5, Obsidian vault in `vault/`).
This catalog feeds AIRFILE later. It does not activate AIRFILE production cutover.
Full command reference: `README.md`.

```bash
MR=media-review/bin/media-review
```

## Rules

1. **Check before you look.** Always run `bin/media-review query` BEFORE opening or re-reviewing any photo or video. If it is already logged (or waiting in the inbox as PENDING), reuse that finding instead of reviewing again.
2. **Log every new review.** Log every newly reviewed photo or video with `bin/media-review submit-new`, including file path, short description, project/shoot/location grouping, shot angle and other metadata, and your bot name. Never write to `media_review.db` directly. Other bots have read-only access.
3. **Never alter an existing entry.** To fix or update one, run `bin/media-review submit-correction` with the target item and a reason. Myra reviews and applies all corrections. Rows are never deleted; replaced items are marked `superseded`.
4. **Website PPIDs (`v1.0.0-rc`).** Never mint legacy PR #17 `PP-` IDs (`PP-DOC-...` and `PP-...-<TAIL6>` are retired to the read-only `expired` schema). Merged website PPIDs (`PP-{PROJECT}-{LOC}-{SHOOT}-{ROLE}{SEQ}[-F{NN}|-C{NN}][_{RENDITION}]`, 6-digit `SEQ`, `B`/`A` Before/After, `1-hour × 4` slots) are issued via `id_service` delegated minting with Myra overseeing (`media-review mint-ppid` is retired with exit code `4` per Decision 8A). Leave `pp_id` blank during bot discovery unless issued by `id_service`.
5. **Privacy.** Brand and location names are allowed when `location_label` records them as places (for example Embark at East Orange Station, ShopRite, Milltown, I-280, East Orange, North Munn Ave). Never imply client status or endorsement. Never put GPS coordinates, device serials, MAC addresses, setup codes, house numbers, or private street addresses in descriptions, location labels, file names, tags, notes, or vault pages.
6. **Clearance is not yours to grant.** Only record a Cody clearance that Cody actually issued. Otherwise use `needs-cody`, `unchecked`, or the matching status.
7. **Place and shoot codes.** `location_id` is the random 4-character place code (uppercase inside website PPIDs). Leave `shoot_id` blank during bot discovery. Ingest derives the 5-character shoot code from verified `capture_datetime` (`capture_utc` stored in DB) — **do NOT use file `mtime` as a fallback** (copied/synced files carry copy dates and corrupt the shoot code; hold for Kevin if capture metadata is missing). `AA` is 1 January, `NG` is day 345, `OA` is day 365, and `OB` is day 366. Even years are `DDY##` (`NG636` is 11 December 2026 at 9:00; the next visit that hour is `NG637`; 14:00 is `NG656`). Odd years are `YDD##` (`7NG36`, `7NG37`, `7NG56`). The hour number is `hour * 4`, from `00` through `92`, and the first four visits in that hour use the next integers through `95`. A fifth visit takes the next free number through `99`. The same 600-second visit reuses the code. Reuse the place when the location label matches. A person regroups with `regroup` or `merge-locations` (`--owner-myra`, a reason, and `--actor`). That writes the audit log and does not change the file path.

## Examples (copy and paste)

```bash
media-review/bin/media-review query --q "kuzuri oblique"
media-review/bin/media-review get DJI_0179
media-review/bin/media-review submit-new --bot uni --source-system box-staging --file-path "/workspace/staging/hero-v5-pack/03-kuzuri/K04_kuzuri-nadir_DJI_0462.jpg" --media-type photo --project kuzuri --location "Kuzuri Kijiji, East Orange" --shot-angle nadir --description "Nadir over rows of buildings and parking court" --qc-status pass
media-review/bin/media-review submit-correction --bot cody --target <item_id> --reason "plate readable at export size" --patch '{"clearance_status": "needs-blur", "review_note": "plate at lower right"}'
```

Other useful query filters: `--path DJI_0180`, `--shoot 261020`, `--location Milltown`, `--project north-munn`, `--shot-angle nadir`, `--clearance-status cleared`, `--json`. Keyword search uses `--q` (the keyword is not a positional argument).
