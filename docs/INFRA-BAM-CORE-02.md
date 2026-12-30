# bam-core-02 host runbook

Docs only. Rex executes host changes after merge. This note contains no secrets, IP addresses, or serial numbers.

## Host facts

| Item | Value |
| --- | --- |
| Role | Primary home for the AIR database, the ID service, and AIR itself (Kevin, 2026-12-30, Decision 38) |
| Backup host | HPE server |
| CPU | 3 vCPU |
| RAM | 3.7 GB |
| Disk | 75 GB |
| Swap | none at inventory |

Self-hosted PostgreSQL 17 on this host is the system of record. The schema requires PostgreSQL 15 or newer. Neon is no longer the system of record for AIR. Application connections stay a standard `postgresql://` URL from the environment.

## Pre-existing Compose project `postgres`

bam-core-02 already has an unidentified `postgres:17` Compose project named `postgres` with volume `postgres_postgres_data`. Do **not** reuse that project, container, or volume for AIR. Do **not** remove it. Kevin decides its fate later.

AIR gets its own Compose service and container `air-db` with named volume `air_db_data`. Bind `air-db` only to `127.0.0.1` and the Tailscale address. Never publish it on the public interface.

Example: `config/compose/air-db.compose.yml`. Secrets come from `/opt/bam/secrets/air-db.env` (see `config/compose/air-db.env.example`). No passwords belong in the compose file.

## Setup order (Rex, after merge)

1. Add the swap file below.
2. Start `air-db` from the compose example. Leave the unidentified `postgres` project untouched.
3. Configure pgBackRest against `air-db` only ([BACKUPS-POSTGRES.md](BACKUPS-POSTGRES.md)).
4. Run the restore test and record a successful marker.
5. Only then may permanent IDs be minted.

## Swap file (Rex)

The host currently has no swap. Add a 4 GB swap file before running Postgres with the memory settings below.

1. Create the file: `sudo fallocate -l 4G /swapfile` (or `dd` if fallocate is unavailable).
2. Restrict permissions: `sudo chmod 600 /swapfile`.
3. Format and enable: `sudo mkswap /swapfile && sudo swapon /swapfile`.
4. Persist in `/etc/fstab`: `/swapfile none swap sw 0 0`.
5. Set swappiness for a database host: `vm.swappiness=10` in `/etc/sysctl.d/99-bam-swap.conf`, then `sudo sysctl --system`.

Swappiness 10 keeps Postgres pages in RAM under normal load and uses the 4 GB swap file as a safety net on this 3.7 GB host. Do not set swappiness to 0; a small RAM spike should swap rather than invoke the OOM killer.

Confirm with `swapon --show` and `free -h`. Do not record host addresses in the ticket.

## PostgreSQL 17 memory settings

Starting values for 3.7 GB RAM, leaving headroom for the ID service and OS:

| Setting | Value | Why |
| --- | --- | --- |
| `shared_buffers` | 512MB | About 14% of RAM; safe with 3.7 GB and no swap until the swap file exists |
| `effective_cache_size` | 2GB | Planner hint for OS cache after shared_buffers |
| `work_mem` | 8MB | Caps per-sort memory with `max_connections=40` |
| `maintenance_work_mem` | 128MB | Vacuum and index builds without exhausting RAM |
| `max_connections` | 40 | 3 vCPU cannot usefully serve a large connection pool |
| `wal_buffers` | 16MB | Matches the small shared_buffers size |
| `huge_pages` | off | 3.7 GB hosts rarely reserve huge pages cleanly |

Template: `config/postgresql/bam-core-02.postgresql.conf.example`. Apply these settings to `air-db` only.

WAL archiving for off-site backup is in [BACKUPS-POSTGRES.md](BACKUPS-POSTGRES.md). Enable swap before raising `shared_buffers`.
