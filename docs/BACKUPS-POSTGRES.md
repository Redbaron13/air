# PostgreSQL backups to Backblaze B2

Self-hosted PostgreSQL 17 on bam-core-02 (`air-db`) is the AIR system of record. Encrypted off-site backups go to Backblaze B2. This note contains no secrets, IP addresses, or serial numbers.

Do **not** point pgBackRest at the pre-existing unidentified Compose project `postgres` or volume `postgres_postgres_data`. Leave that project untouched until Kevin decides its fate. pgBackRest covers `air-db` and volume `air_db_data` only.

## Tool choice: pgBackRest

**pgBackRest** is the backup tool for this host.

- Continuous WAL archiving and point-in-time restore are built in (`archive_command` + `restore --type=time`).
- Repository encryption (`aes-256-cbc`) happens before objects leave the host.
- S3-compatible repositories work with the Backblaze B2 S3 API.
- `pgbackrest check` and a scripted restore give a recorded success/fail result for the ID-service gate.
- Retention is stanza-based, which fits a 75 GB disk and a 3.7 GB RAM host with `process-max=2`.

WAL-G is lighter to install, but restore verification and retention are thinner for this ops model. pgBackRest is the better match for a recorded restore test that fail-closes permanent ID minting.

Templates: `config/pgbackrest/pgbackrest.conf.example`. Fill bucket, key, and cipher values from the vault. Do not commit secrets.

## Continuous WAL archiving

On `air-db`:

```
wal_level = replica
archive_mode = on
archive_command = 'pgbackrest --stanza=air-db archive-push %p'
```

Create the stanza, take a full backup, then confirm WAL push:

```
pgbackrest --stanza=air-db stanza-create
pgbackrest --stanza=air-db check
pgbackrest --stanza=air-db backup --type=full
```

The HPE server is the backup host for AIR. Database backup copies still go off-site to B2 so a site loss does not take the only recoverable copy.

Rex sets up swap, `air-db`, and pgBackRest after merge, then runs the restore test before any ID is minted.

## Retention

| Class | Setting | Status |
| --- | --- | --- |
| Operational full backups | `repo1-retention-full=4` | Documented default |
| Operational differential backups | `repo1-retention-diff=14` | Documented default |
| Yearly backups kept 10 years | Kevin's direct message to Rose, Dec 30, 2026, 5:06 AM ET: "Yearly backups keep 10 years" | **Decided** |

Yearly backups are kept 10 years. Backups holding legal-hold data are never pruned.

Disaster B object lock of at least 60–90 days for file backups is unchanged. bamnas hardening stays deferred until the project is complete.

## Scripted restore test

```
python3 tools/pg_restore_test.py --record /var/lib/air/restore-test.json
python3 tools/pg_restore_test.py --live --stanza air-db --record /var/lib/air/restore-test.json
```

The script writes a JSON marker with `status` and `tested_at`. Point the ID service at that file:

```
AIR_RESTORE_TEST_RECORD=/var/lib/air/restore-test.json
```

Permanent ID minting refuses unless that record exists, reports success, and is no older than 35 days (`AIR_RESTORE_TEST_MAX_AGE_DAYS`). Default is refuse when the variable is unset.

Example marker: `config/pgbackrest/restore-test-record.example.json`.
