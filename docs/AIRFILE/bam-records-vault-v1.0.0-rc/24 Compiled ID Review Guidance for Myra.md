---
title: "Compiled ID Review Guidance for Myra"
version: 0.9.1
date: 2026-12-21
status: "Revised v0.9.1 — aligned with SQL v0.9.1 & Lightroom triage"
owner: roK
---

# Compiled ID Review Guidance for Myra

Back to [[00 Start Here]]. Related: [[13 Open Decisions]] N5, [[21 Open Decision Guide]] item 22.

Draft [P]. Kevin approved requiring review before compiled IDs and asked for clear guidance to Myra on how to conduct the review (Dec 21, 2026, 9:41 AM ET). Not yet sent to Myra.

## Why

On `main`, `assign_ids()` compiles assets that have a location and confidence of 0.7 or more without review. Kevin decided final identity must be reviewed first. Items wait in the review queue (`ids.review_queue` in the database design) rather than getting a final ID.

## Steps for each item in the review queue

1. **Open the item.** Note its file path, SHA-256, proposed location, proposed shoot, media type, and the confidence score. The score is a hint, not a decision.
2. **Check the file itself.** Look at the image or video (and keyframes for video). Confirm what it shows and where.
3. **Check the location.** Confirm the Dec 11 location code matches the place shown. Use EXIF GPS or DJI `.SRT` telemetry when present. If GPS is missing or does not match a known place, do not guess: hold for Kevin.
4. **Check the shoot.** Confirm the Dec 11 shoot code matches the capture time (`1-hour slot × 4`, visit `0–3`; UTC stored in `ids.shoot.capture_utc`). **Do NOT use file `mtime` as a fallback** *(v0.9.1 fix: copied/synced files carry copy dates, which corrupt `shoot_code` and even/odd-year encoding!)*. If capture metadata is missing, set `time_source = 'unknown'` and hold for Kevin.
5. **Check duplicates and versions.** Exact SHA-256 match (excluding `precursor_stub` rows!) = exact copy, no new ID. Different bytes: do **not** label `D###` or `V###` until confirmed by a person or Lightroom Publish Service JSON manifest (`ids.tt_item.parent_tt_uid`).
6. **Check privacy.** Flag faces, license plates, private house numbers, GPS, serials, or confidential documents. *(v0.9.1 fix: public/commercial brand and location names on signs may appear as place descriptions — never as an implied client or endorsement, matching `01` rule.)*
7. **Decide (aligned with `ids.review_queue` v0.9.1 states).**
   - **Approve (`approved`):** proposed location and shoot are right.
   - **Correct (`corrected`):** fill `corrected_loc_code` / `corrected_shoot_code` and `decision_reason`.
   - **Reject (`rejected`):** corrupt, blank, or unrecoverable item.
   - **Hold for Kevin (`held`):** missing GPS, missing capture time, privacy concern, or anything uncertain.
8. **Record the review.** Log reviewer (`myra` or designated backup reviewer), `decided_at`, `state`, and `decision_reason` in `ids.review_queue` (auto-chained in `ids.audit_log`).
9. **Lightroom triage reuse.** When reviewing items pre-triaged in Lightroom Classic, honor Pick (`P` → pass), Reject (`X` → fail), Green (website candidate), Blue (client), Red (privacy hold), Yellow (personal) — see [[27 Lightroom Classic and Creative Software Integration]].
10. **Never** rename, move or delete originals during review.

## Separation of Duties, SLA & Backup Reviewer (Added v0.9.1)

- **Separation of duties:** `myra_owner` handles media review and `corrected` updates; final public release (`kevin_approved = true`) on privacy-flagged or client-sensitive items requires Kevin's explicit approval.
- **Backup reviewer & SLA:** Target 48-hour queue turnaround for active shoots; if Myra is unavailable >48 hours, Kevin or a designated backup reviewer clears `held` / urgent client-delivery items.
- **Mission Set grouping:** Photogrammetry/mapping flights (300–1,500 frames), AEB brackets, and panorama sets are reviewed **as one `batch_group_id`**, never one frame at a time.

## Batch rules

- Review in batches grouped by place and shoot, so the same place gets the same code.
- If one item in a group is wrong, recheck the whole group.
- Items held for Kevin are listed together with the reason.
