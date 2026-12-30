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
    opra.sqlite        # superseded as primary; opra.* lives in Neon PostgreSQL
    snapshots/
```

## Access

Per Kevin's Dec 21, 9:06 AM ET decision [K] (Decision 5), **`svc-rose` is kept on `R_OPRA` with audit logging** (superseding the earlier proposal to remove it). Rose leads all records and needs access to all records, files, repositories, registries and databases; Myra gets similar access for media. Paperless copies of OPRA records are permitted, with sensitive documents redacted or manually approved first.

## Database authority (v1.0.0-rc)

`opra.*` (and `priv.place_geo`) live in the **Neon PostgreSQL master** (verify actual PG version via `SELECT version();`), keeping the OPRA house database logically separate as a secondary schema/database rather than `R_OPRA/_admin/opra.sqlite` (which is **superseded as primary**).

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

## Kevin's Dec 21, 9:06 AM ET decision [K]

- Keep `svc-rose` on `R_OPRA` **with audit**. Rose leads all records and needs access to all records, files, repositories, registries and databases. Myra gets similar access for media files and registries.
- Paperless copies of OPRA records are permitted.
- The OPRA house database is separate from the main identifier databases; it is a secondary database.
- Sensitive OPRA documents are redacted, or manually approved before sensitive information is shared there.
- OPRAHouse.com is planned to build out the OPRA house database later, not now.
- A file stored in both the main records database and OPRA house is tracked in both, so a search shows both locations.
- Paperless is planned as the main document management system for Kevin and the business.
