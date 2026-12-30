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
    opra.sqlite        # superseded as primary; opra.* lives in self-hosted PostgreSQL 16 on bam-core-02
    snapshots/
```

## Access

Per Kevin's Dec 21, 9:06 AM ET decision [K] (Decision 5), **`svc-rose` is kept on `R_OPRA` with audit logging** (superseding the earlier proposal to remove it). Rose leads all records and needs access to all records, files, repositories, registries and databases; Myra gets similar access for media. Paperless copies of OPRA records are permitted, with sensitive documents redacted or manually approved first.

## Database authority (v1.0.0-rc)

`opra.*` (and `priv.place_geo`) live in **self-hosted PostgreSQL 16 on bam-core-02** (HPE backup; verify with `SELECT version();`), keeping the OPRA house database logically separate as a secondary schema/database rather than `R_OPRA/_admin/opra.sqlite` (which is **superseded as primary**).

## Backup

Cold priority 3 (covered by the 5 TB interim drive; ≥16 TB upgrade recommended for full cold archive); in Disaster B (Backblaze B2, ≥60–90 day object lock, `cloud_b_allowed = false` default on sensitive classes until explicitly cleared); OPRA database snapshot-checked weekly and restore-tested monthly.

## Deadlines

A missed statutory deadline (7 business days unless extended) raises an alert from the ORQ row.

## Kevin's Dec 21, 9:06 AM ET decision [K]

- Keep `svc-rose` on `R_OPRA` **with audit**. Rose leads all records and needs access to all records, files, repositories, registries and databases. Myra gets similar access for media files and registries.
- Paperless copies of OPRA records are permitted.
- The OPRA house database is separate from the main identifier databases; it is a secondary database.
- Sensitive OPRA documents are redacted, or manually approved before sensitive information is shared there.
- OPRAHouse.com is planned to build out the OPRA house database later, not now.
- A file stored in both the main records database and OPRA house is tracked in both, so a search shows both locations.
- Paperless is planned as the main document management system for Kevin and the business.
