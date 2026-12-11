# Policies and recovery

## Operate within the correct boundary

| Store | Writer and location | Protection and recovery |
|---|---|---|
| Software and Obsidian notes | Git checkout, no customer data | Pin the release commit; make a Git bundle to an independent volume; verify a clone from it |
| General operational store | One general service identity; SQLite on local disk | Freeze producers, stop desk/workers; take a hashed snapshot including staged bytes, objects, queue, approvals and outputs |
| Private OPRA | Dedicated OS principal and owner-only root; separate SQLite | Independent private snapshot and restore; retain ACLs and keep its manifest, paths and digests private |
| Reference bamid | One NAS-local writer, restricted RPC; SQLite off SMB | Locked online snapshot plus an independently mounted, identity-pinned issuance ledger; reconcile before resuming |
| AIR media journal and artifacts | AIR analysis library, separate from general intake | Quiesce the Bun reviewer and all AIR stages, snapshot together; some journal paths are absolute |
| Paperless | Dedicated instance/roles, database, originals, media, config, service secrets | Take its native application export and database/media backup for the deployed version. Rehearse an import on a separate host. Verify an original, metadata and ASN before pairing |
| Protected clients and archives | A = registered filesystem device; B = pinned encrypted restic repository in production | Retain separate credentials, generation IDs and trusted digest receipts. Check provider retention, immutability and independent physical placement |
| Time Machine / Finder backup | Separate per-Mac credentials and the intended 2 TB quota | Validate an actual restore on the Mac. AIRFILE's archive restore cannot establish recovery of a Mac or phone |

**Test reset and production rollback are different operations.** Test reset selects a new directory and retains the prior run. Production recovery first creates an inspection copy, fences the former writer and verifies current external history. Never point the training demo, a restored pilot or legacy local issuer at the production target.

## Provision the production issuer and pair a client

1. Freeze competing issuers and Paperless auto-ASNs. Inventory active and trashed documents, preprinted and void labels, historical IDs, retired IDs, archives, checkouts and media batches. Preserve the complete inventories and independent copies of prior issuance. The reference allocator accepts `record`, `webid`, `archive`, `opra-request`, `opra-record`, `media` and `checkout` in its inventory JSON. Use empty arrays only for known-empty namespaces.
2. Prefer the existing designated writer. A compatible external service must implement protocol 1, pinned UUID, coverage response including independent-ledger confirmation, operation-key replay, check letters and media-batch issuance. The bundled implementation is a deployable reference. Initialize it only for an intentionally new or migrated authority on a frozen inventory. Keep the old issuer fenced after cutover.
3. On the issuer host, store the ledger on a **different durable device**. Mount and check the physical identity first. AIRFILE binds the ledger UUID and detects a missing, mismatched or lower-offset ledger. Two directories on the same device do not provide device redundancy.

```sh
./airfile-run issuer --db /srv/issuer/authority.sqlite init --inventory /secure/full-inventory.json
./airfile-run issuer --db /srv/issuer/authority.sqlite attach-ledger /mnt/independent/issuance.sqlite
export AIRFILE_ISSUANCE_LEDGER=/mnt/independent/issuance.sqlite
```

4. Set the client's `AIRFILE_BAMID_ID` to the printed UUID and `AIRFILE_BAMID_COMMAND` to a JSON array. For a same-host rehearsal use an absolute executable and database path. For production use a restricted service invocation on the issuer host. Set the ledger environment on that host. Give the private service only `rpc --allow-kind opra-request --allow-kind opra-record`. For the general service supply repeated `--allow-kind` options for record, archive, webid, media and checkout. Ensure the calling OS account cannot change the forced command, read the issuer database or invoke a different identity.
5. Set the general service's Paperless URL, token and three text fields using the [setup reference](https://github.com/Redbaron13/air/blob/main/airfile/README.md). Use a staging clone first. Run the read-only inventory, inspect it, then pair an empty general client. The comparison covers current visible documents and trash; the service account must see the complete target. Previously issued electronic records without their old source bytes can be adopted by family while historical byte dedup still requires a separate import.

```sh
./airfile-run cutover inventory /secure/reviewed.json
./airfile-run cutover pair --state /srv/airfile/general --reviewed /secure/reviewed.json
```

6. Set `AIRFILE_MODE=production`, a unique `AIRFILE_OPERATOR_SECRET` and a different `AIRFILE_RESTORE_SECRET`. Keep the restore credential with the designated approver. The private console has its own `AIRFILE_OPRA_SECRET`. Set these in restricted service configuration. The UI never returns them. Production startup probes the issuer without allocating, requires inventory pairing for general use, and records a sticky production marker. The private service does not need Paperless credentials. The OS account and a shared approver credential support a single-operator installation. Individual signer attribution and enterprise identity federation require a separate deployment integration.
7. Check `./airfile-run doctor --online`, namespace limits and restored high-water marks before processing. The worker holds a file that loses its issuer and replays the same opaque operation after recovery. A media batch is at most 600 primary contents; position AA is 1 and XB is 600. Training has separate TMP sequences. The authority persists issuance to the second ledger before acknowledging an allocation.

## Choose backup targets and authorize a drill

Tier A requires `AIRFILE_BACKUP_A=/absolute/mounted/device` and a marker on the actual volume named `.airfile-target.json` containing `{"tier":"A","id":"<physical-target-UUID>"}`. Use host mount checks and ACLs. Never create a marker at an empty mountpoint. The target must support exclusive file creation via hard link.

For an ordinary tier B production archive, provision an encrypted restic repository, set `AIRFILE_RESTIC_REPOSITORY`, pin the full `AIRFILE_RESTIC_ID` from its config, and set `RESTIC_PASSWORD_FILE` or `RESTIC_PASSWORD_COMMAND`. Stage and test the credentials independently. The worker reuses the job tag, pins the snapshot ID, downloads the exact archive and verifies SHA-256. The restore does another independent read. Configure external retention and credential separation on the backend. A mounted plain-file tier B is available for pilots. Production requires the restic adapter. Restricted archives remain A-only.

A restore decision binds to a protected job, digest, target ID and drill key. Byte comparison covers all members against the sealed manifest. Coverage requires a current mounted matching generation, a qualifying tier, an exact original-source inventory and a successful drill within 35 days. Re-run after source changes. Retain the member evidence and paths. A drill does not authorize erasing the source.

## Reset a test run

```sh
./airfile-run recovery new-test /srv/lab/run-002
./airfile-run desk --state /srv/lab/run-002 serve --open
```

Use a clean shell without external issuer or Paperless settings. The destination must be new. Old test data remains available for comparison. For an entirely disposable example use `./airfile-run demo --open`. Each private test gets a new owner-only root and each issuer test gets a fresh authority, inventory and ledger. Do not reset a shared Paperless database; provision a new isolated instance/volume for the next test.

## Snapshot, inspect and activate

Stop upstream producers, workers and the service for the store. The maintenance lock rejects a snapshot while a managed general or private CLI/service is active. Freeze direct filesystem writers and legacy AIR consumers separately. The snapshot copies the whole state, takes SQLite's online backup including committed WAL content, checks database integrity, and hashes every included file. Budget for a full second copy and a third inspection copy. Protect the manifest and independent digest with the same access policy as the underlying store.

```sh
./airfile-run recovery snapshot /srv/airfile/general /mnt/recovery/general-run-001
./airfile-run recovery restore /mnt/recovery/general-run-001 /srv/recovery/inspect-001 --sha256 TRUSTED_DIGEST
```

Save the printed digest independently at snapshot time. **Preserve a final, quiesced cutover receipt separately** when intentionally replacing a production writer. A routine backup digest alone cannot prove that no later operational writes occurred. Restoration validates the trusted manifest and every byte, rejects additional or missing files, and writes an inspection lock. For disaster inspection, use SQLite read-only mode or inspect the restored files. Never remove that lock casually.

For an intentional production cutover, fence the previous writer, freeze and compare the latest external Paperless tasks/documents, issuer ledger, private receipts, client restrictions and credential state. If the snapshot predates subsequent business activity, keep it in inspection and reconstruct the missing history from independent logs before creating a fresh reconciled checkpoint. Activating an older snapshot can otherwise revive a superseded permission or lose an arrival. AIRFILE cannot infer events whose last surviving copy vanished.

```sh
./airfile-run recovery activate /mnt/recovery/general-run-001 /srv/recovery/inspect-001 \
  --sha256 TRUSTED_DIGEST --latest-receipt /secure/latest-fenced-cutover.sha256 --previous-writer-fenced
```

Activation rechecks the restored file set and supplied latest receipt. For external state it also requires the reconciled issuer. The operator is responsible for the freshness of the independently held receipt. General activation pauses discovery and external filing, revokes old links, rotates away the old signing material and fails interrupted jobs. Review queued actions and approvals before restarting modules. Reissue a package with a new release key when appropriate. Private activation stays within the owner-only root. For AIR media restore to a new directory for inspection; activation requires the original absolute mount path. Preserve the old directory under a different path during the maintenance window.

## Recover the issuer

On the issuer host, run `issuer --db LIVE snapshot NEW_LOCKED.sqlite`. Keep the independent ledger on its own device. Export it with `issuer --db LIVE export-ledger /mnt/independent/issuance.sqlite` into an owner-only JSON file. That export can also run when the original issuer database is unavailable. Reconstruct a complete inventory, including all outstanding reservations, and compare the locked copy in dry-run mode:

```sh
./airfile-run issuer --db NEW_LOCKED.sqlite reconcile --ledger /secure/independent.json --inventory /secure/full-inventory.json
./airfile-run issuer --db NEW_LOCKED.sqlite reconcile --ledger /secure/independent.json --inventory /secure/full-inventory.json --commit
```

Run the commit only after confirming the newest independent history and retiring the previous writer. Lost, divergent or incomplete issuance history requires investigation. Taking a raw copy of a live SQLite main file can omit WAL transactions. Replacing both issuer and ledger with old snapshots removes the independent high-water witness.

## Preserve or roll back software

```sh
git fetch origin
git bundle create /mnt/recovery/air-full.bundle --all
git bundle verify /mnt/recovery/air-full.bundle
git clone /mnt/recovery/air-full.bundle /srv/lab/air-from-bundle
git worktree add --detach /srv/lab/air-previous KNOWN_GOOD_COMMIT
```

## Deletion and break-glass

Do not delete source bytes because a backup job completed. Retirement is allowed for a manifest only when each file's backup SHA-256 and offsite restore readback equal that file's SHA-256. Otherwise the file stays. `KevinBaron` may bypass the blocker from an interactive session after the warnings and the `BREAK-GLASS` confirmation bound to the manifest digest. The HTTP desk, bots, and service accounts cannot call that bypass. `deletion_audit` rejects updates and deletes. The bypass does not set `AIRFILE_MODE=production`.

Use a new bundle filename per generation. A code rollback selects a reviewed worktree. Keep a matching state checkpoint separately. Check database/schema compatibility on a clone before attaching any older binary; a successful Git checkout says nothing about application data. The commit history does not contain operation databases, private records or backup keys.

## Service operation

Example units live in `tools/airfile.service` and `tools/airfile-opra.service`. Install them only after configuring accounts and root-owned environment files and adding host-specific `RequiresMountsFor=` directives for state, issuer/ledger and required targets. The general service runs both discovery and durable jobs. File locks serialize workers; restarting the service revisits interrupted jobs. The private service runs its own watcher. Schedule maintenance separately: weekly verified snapshot, monthly eligible restore sample and annual full off-host drill. Track the date, target, members, evidence, approver and any failure. Check frontend heartbeat/Events and the OS service journal after reboots. No scheduler should mint permission to restore on an operator's behalf.

**Paperless drill observed in this release.** Five documents were exported with the native 3.5.1 document exporter and imported into a fresh database and media root on the same host. Initialize the empty index directory before import when running natively. All five SHA-256 values, titles, ASNs and AIRFILE custom fields matched the source after import.
