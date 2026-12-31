---
title: "OPRA"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# OPRA

Back to [[00 Start Here]]

## IDs

- **ORQ** `ORQ-YY-NNNN-C` (ISO 7064 Mod 37,36; e.g. `ORQ-26-0001-J`): one per request Kevin files.
- **OPR** `OPR-YY-NNNNNN-C` (ISO 7064 Mod 37,36; e.g. `OPR-26-000001-4`): Kevin's OPRA ID for what was received. Agency is a field, never part of the ID.
- Dec 11 Option B [V] & N2 [K, Dec 21]: one OPR per received production (ORQ plus delivery), one copy of each SHA-256 underneath.

## Intake (AIRFILE spec 5.7)

- Drop point `R_OPRA/OPRARepositoryIntake/`, optional subfolder per request `ORQ-26-0001-J/`. A file at the top level goes to review for its ORQ.
- Job I8, every 15 min, 7:00 AM to 10:00 PM ET, runs as `svc-opra` (read-write on `R_OPRA` only).
- Steps: O0 land, O1 hash against the PostgreSQL `opra.*` schema (duplicate: location row, stop), O2 mint OPR and link to ORQ, O3 store, O4 verify, O5 update request status and deadlines.
- Dec 8 code: `./airfile-run private --root /srv/opra request|receive|verify`; watcher accepts `intake/ORQ/DELIVERY.ready/`.

## Folder layout [P]

```
R_OPRA/
  OPRARepositoryIntake/
    ORQ-26-0001-J/
  records/
    ORQ-26-0001-J/
      2026-11-30_camden-county_email_OPR-26-000001-4.pdf
  _review/
  _admin/
    opra.sqlite        # superseded as primary; opra.* lives in self-hosted PostgreSQL 17 on bam-core-02
    snapshots/
```

## Access

Per Kevin's Dec 21, 9:06 AM ET decision [K] (Decision 5), **`svc-rose` is kept on `R_OPRA` with audit logging** (superseding the earlier proposal to remove it). Rose leads all records and needs access to all records, files, repositories, registries and databases; Myra gets similar access for media. Paperless copies of OPRA records are permitted, with sensitive documents redacted or manually approved first.

## Database authority (v1.0.0-rc)

`opra.*` (and `priv.place_geo`) live in **self-hosted PostgreSQL 17 on bam-core-02** (HPE backup; verify with `SELECT version();`), keeping the OPRA house database logically separate as a secondary schema/database rather than `R_OPRA/_admin/opra.sqlite` (which is **superseded as primary**).

## Backup

Cold priority 3 (covered by the 5 TB interim drive; ≥16 TB upgrade recommended for full cold archive); in Disaster B (Backblaze B2, ≥60–90 day object lock, `cloud_b_allowed = false` default on sensitive classes until explicitly cleared); OPRA database snapshot-checked weekly and restore-tested monthly.

## Deadlines

A missed statutory deadline (7 business days unless extended) raises an alert from the ORQ row.

`airfile/opra_calendar.py` `add_opra_business_days()` counts those business days. It skips Saturday, Sunday, and the NJ holidays in `config/nj_holidays.json`. Unscheduled closures and declared emergencies live in `config/opra_closure_days.json`. That file starts as `[]`. Entries are added by hand after a source is attached. `airfile/opra_calendar.py` `load_opra_closure_days()` validates the file against `config/opra_closure_days.schema.json` and raises `OpraClosureDaysError` if the file is missing or invalid. An invalid file is never ignored.

Each entry has:

- `kind`: `closure` or `emergency`
- `start_date` and `end_date`: `YYYY-MM-DD`, inclusive; the same date is one day; `end_date` must be on or after `start_date`
- `scope`: `state`, `county`, `municipal`, or `agency`
- `agency`: required only when `scope` is `agency`; must exactly match the request record `agency` field
- `reason`, `source`, `added_by`: strings
- `remote_work`: `true`, `false`, or `"unknown"`
- `partial_day`: boolean
- `added_on`: `YYYY-MM-DD`

Rules used by the deadline calculation:

- No source, no skip. A missing or empty `source`, or a placeholder, never authorizes skipping a day. Strings that contain `to attach` or `tbd` (any case) are placeholders. A usable source is an `http://` or `https://` URL, a document path, a filename with a document extension, or a citation such as `N.J.S.A.`, `N.J.A.C.`, `Executive Order`, or `P.L.`.
- A closure applies only when the request agency falls in its scope. A `state` closure applies to state agencies only. It does not apply to county or municipal agencies. `county` and `municipal` scopes match those levels. `agency` scope matches the request `agency` field exactly. The calculator reads `agency` and `level` (or `agency_level`) from the request record. If the request has no agency level, the day is not auto-skipped and the result sets `closure_scope_ambiguous`.
- Auto-skip happens only when `kind` is `closure`, the source is usable, `partial_day` is false, `remote_work` is false, and the entry is in scope.
- If `remote_work` is `true` or `"unknown"`, or `partial_day` is true, and the entry would otherwise apply, the result keeps the unskipped `deadline_on` and also returns `deadline_on_with_closure_skip`, with `dual_due_dates` and `dual_due_dates_reason`.
- `kind` `emergency` never skips days. For a sourced emergency whose dates overlap the request window, the result sets `deadline_suspended`, cites `N.J.S.A. 47:1A-5(i)(2)`, and copies the entry `reason`. A `scope: state` emergency flags in-window requests at every agency level: `state`, `county`, `municipal`, `agency`, and requests with a missing level. That flag is for human review only. Closures keep the strict level matching above. County, municipal, and agency emergencies still use that same level matching.

Existing return keys stay in place: `submitted_on`, `deadline_on`, `business_days`, `holidays_skipped`, and `fallback_weekends_only_years`.

### Example entries (documentation only)

These two Dec 28, 2026 rows are examples. They are not in `config/opra_closure_days.json`.

```json
[
  {
    "kind": "emergency",
    "start_date": "2026-12-28",
    "end_date": "2026-12-28",
    "scope": "state",
    "reason": "Example statewide emergency; source still to attach",
    "source": "source to attach",
    "remote_work": "unknown",
    "partial_day": false,
    "added_by": "example",
    "added_on": "2026-12-28"
  },
  {
    "kind": "closure",
    "start_date": "2026-12-28",
    "end_date": "2026-12-28",
    "scope": "state",
    "reason": "Example state office closure with remote work",
    "source": "https://www.nj.gov/example-closure-notice",
    "remote_work": true,
    "partial_day": false,
    "added_by": "example",
    "added_on": "2026-12-28"
  }
]
```

For a state-agency request whose 7-business-day window includes Dec 28, 2026, the placeholder emergency does not skip days and does not set `deadline_suspended`. The sourced state closure has `remote_work` true, so the calculator does not auto-skip Dec 28 and returns both due dates.

## Extension log v2

This section is a records log, not legal advice. Thomas signed off on the core challenge-deadline and business-day math on Dec 30, 2026. Alert callers of `derive_extension_view` must pass `as_of`. `alert_deadline_view` and `missed_deadline_check` require `as_of`.

`airfile/opra_extensions.py` keeps one append-only log per ORQ. Schema: `config/opra_extension_log.schema.json`. Row 0 is the computed original statutory deadline and is never edited. Each later row is appended. Corrections are a new row with `corrects_seq` pointing at the row they replace. The replaced row stays visible and is excluded from the effective-deadline calculation. `original_deadline`, `current_deadline`, and the full history are derived at read time. A missed-deadline check uses `current_deadline`.

The ordinary response window is 7 business days, or 14 business days when `commercial_purpose` is true or `daniels_law_review` is true. `daniels_law_review` defaults to false. See N.J.S.A. 47:1A-5(i)(1) as amended by P.L. 2024, c.16.

Each extension entry records: `request_id`, `extension_seq`, `extension_type` (`storage_archive` | `circumstances` | `emergency_suspension`), `request_received_date`, `commercial_purpose`, `original_deadline`, `deadline_before_this_extension`, `notice_received_date`, `notice_method`, `notice_file_ref`, `notice_timely`, `notice_in_writing`, `new_deadline_stated`, `date_certain_given`, `business_days_added`, `within_21bd_cap`, `stated_reason`, `reason_category`, `items_requested_count`, `requester_response`, `requester_response_date`, `agency_met_new_deadline`, `deemed_denial_date`, `challenge_deadline`, `notes`, `added_by`, `added_on`, and `corrects_seq`.

Rules:

- Consent is not required. Log `requester_response` as `none`, `consented`, or `objected`. Rivera v. City of Plainfield PD (GRC 2009-317) treated a written, timely extension with a date certain as properly requested even without requester agreement.
- No source, no extension. `notice_file_ref` must be a relative path under `R_OPRA/records/<ORQ>/`. A missing or placeholder ref is stored, flagged `pending_source`, and does not move the deadline.
- `emergency_suspension` is its own event type. It never counts as an agency extension and does not increment the extension count used for the third-extension flag. A sourced emergency-suspension row sets `deadline_suspended` for review, consistent with the emergency rules above and N.J.S.A. 47:1A-5(i)(2).
- Flags for review: not in writing; notice after the deadline in effect; no specific date; storage track over 21 business days from notice; `reason_category` `routine_only`; agency extension count `>= 3`. There is no hard cap on repeat extensions. Ciccarone v. N.J. Dep't of Treasury (GRC 2013-280) treated repeated rollover extensions as capable of becoming unreasonable.
- Deemed denial occurs on late notice, a vague or missing date certain, a missed new date, or silence. If `as_of` is after `current_deadline` and the request is unanswered, the deemed denial is dated on `current_deadline`, whether or not an extension was recorded. That includes a missed extended date and a log whose only extension is unsourced. A timely but vague notice is dated as denied on the notice date. A later notice does not cure a deemed denial that already occurred. Later rows are still recorded. Status stays denied, with a flag.
- If `as_of` is omitted, the view adds review flag `as_of_missing` so a caller cannot silently miss the clock.
- An on-time sourced response can be recorded against row 0 so an answered request is not treated as denied. An on-time outcome does not clear an existing denial or hide its clock. The clock stays, and the log adds review flag `outcome_does_not_clear_denial`.
- Storage track stores `storage_cap_date`, 21 business days after the first valid storage notice. `current_deadline` uses the earlier of that cap and the stated date. The stated date stays visible. A later storage notice stays anchored to the first valid storage notice and is flagged for review.
- Corrections are evaluated in the original row's position using the state before that row. Later derived values are recomputed. Stored rows are never mutated.
- Calendar results carry `dual_due_dates`, `deadline_suspended`, and `fallback_weekends_only_years` into the original deadline, the storage cap, and other extension calculations. Dual dates use the earlier date for the clock and are flagged. While a deadline is suspended by a calendar emergency or a sourced `emergency_suspension` event, a deemed denial is not declared; the log flags the row for review and exposes informational `earliest_possible_challenge_deadline` from the blocked date. Suspension blocks only deemed denials. A sourced express denial during a suspension still counts and starts the clock.
- A sourced append-only `suspension_end` event ends the suspension and sets the resumed deadline. After that event, normal rules apply. An unsourced end event is stored and flagged only. `suspension_end` is rejected unless a suspension is active. If a correction leaves a `suspension_end` orphaned, replay ignores it and flags `orphaned_suspension_end`.
- An `emergency_suspension` dated after `current_deadline` on an unanswered request does not block the deemed denial that already occurred. That deemed denial is recorded on `current_deadline`. Example: received `2026-12-01`, due `2026-12-10`; a suspension dated `2026-12-20` leaves deemed denial `2026-12-10`.
- `earliest_possible_challenge_deadline` appears as soon as a suspension is active, measured from the deadline in effect. It stays after `suspension_end` and stays when a later denial exists. It is the earliest of all candidate dates.
- A sourced express denial records a denial date and a required source file ref and starts the same 45-day clock. An unsourced express denial is stored and flagged only. If an express denial is dated after `current_deadline` on an unanswered request, the log also records the deemed denial on `current_deadline`. If both a deemed denial and an express denial exist, both stay visible, the clock runs from the earlier date, and the log adds a review flag.
- Storage-archive notice is timely within 7 business days, or within 14 business days on a 14-day request. A first `circumstances` extension is timely only within 7 business days of `request_received_date`, on every track. Later extensions keep the check against `deadline_before_this_extension`. A notice after `current_deadline` is still a deemed denial.
- On a 14-day request, a first `circumstances` notice after day 7 but on or before the day-14 deadline is kept, flagged `commercial_notice_after_7bd`, and still moves `current_deadline`. It does not by itself declare a deemed denial. `earliest_possible_challenge_deadline` is the day-14 deadline plus 45 calendar days. Example: received `2026-12-01`, notice `2026-12-15`, extended to `2027-01-29`, with a sourced 14-day-period notice by day 7, gives `2027-02-04`.
- An optional sourced `commercial_period_notice` records the date the agency gave notice of the 14-day period. If there was no agency notice of any kind by day 7 on a 14-day request, including when that date is unknown, the log flags `fourteen_day_notice_missing_by_day7` and counts the conservative date from day 7 plus 45. The same example without that notice gives `2027-01-24`.
- N.J.S.A. 47:1A-5(i)(1) sets the 7-day and 14-day response windows. There is no known GRC or court decision on a first circumstances notice on days 8 to 14.
- `record_agency_outcome` requires `response_date` when `agency_met_new_deadline` is true. It never defaults `response_date` to `added_on`.
- `challenge_deadline` is denial date plus 45 calendar days under N.J.S.A. 47:1A-6, with no weekend roll. Example: denial `2026-12-10` gives `2027-01-24`. `court_challenge_deadline` is informational and rolls that date past weekends and NJ holidays, so the same example gives `2027-01-25`. Thomas signed off on this math on Dec 30, 2026.
- Business-day math uses `config/nj_holidays.json` and `config/opra_closure_days.json`. A storage notice dated `2026-12-08` gives cap date `2027-01-08`.
- `record_agency_outcome` rejects unsourced, superseded, or non-current rows and measures the outcome against the effective `current_deadline`. Prior rows are not edited.

## Kevin's Dec 21, 9:06 AM ET decision [K]

- Keep `svc-rose` on `R_OPRA` **with audit**. Rose leads all records and needs access to all records, files, repositories, registries and databases. Myra gets similar access for media files and registries.
- Paperless copies of OPRA records are permitted.
- The OPRA house database is separate from the main identifier databases; it is a secondary database.
- Sensitive OPRA documents are redacted, or manually approved before sensitive information is shared there.
- OPRAHouse.com is planned to build out the OPRA house database later, not now.
- A file stored in both the main records database and OPRA house is tracked in both, so a search shows both locations.
- Paperless is planned as the main document management system for Kevin and the business.
