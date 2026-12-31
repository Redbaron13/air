# Provider configuration

AIR business rules, validation, PPI column names, and the AIRFILE production hold stay in the application modules. Database and object storage are selected with environment variables. No provider SDK is required to choose a database. Postgres providers all use a libpq connection string.

Production cutover is unchanged: leave `AIRFILE_MODE` unset or set it to `pilot` until Kevin approves the paired inventory.

## Database

| `AIR_DATABASE_PROVIDER` | Connection variable | What it uses |
|---|---|---|
| `sqlite` (default when `DATABASE_URL` is empty) | `AIR_SQLITE_PATH` optional | Local SQLite journal. `pipeline/air/journal.py` remains the offline working copy. |
| `postgres` (production default) | `DATABASE_URL` | Self-hosted PostgreSQL 17 on bam-core-02 (HPE backup), or the Compose service in `docker-compose.yml` for local work. Standard `postgresql://` URL. |
| `supabase` | `SUPABASE_DB_URL` | Supabase Postgres pooler or direct connection. |
| `neon` | `DATABASE_URL_BAM_PIPELINE` / `NEON_DATABASE_URL` when `AIR_DB_ENV=prod`; `DATABASE_URL_BAM_PIPELINE_DEV` only when `AIR_DB_ENV=dev` | Optional legacy Neon URL. Neon is **not** the AIR system of record. Unset `AIR_DB_ENV` fails closed. **Never** falls back to `DATABASE_URL_BAM_REGISTRY` (53-table ID authority DB on bam-core-02). |
| `cloudsql` | `CLOUDSQL_DATABASE_URL` | Google Cloud SQL for PostgreSQL, including a `/cloudsql/PROJECT:REGION:INSTANCE` host. |

Examples, with placeholders only:

```sh
# Local Compose Postgres
AIR_DATABASE_PROVIDER=postgres
DATABASE_URL=postgresql://bam_admin:local-dev-only@127.0.0.1:5432/bam_media_factory

# Production: self-hosted PostgreSQL 17 on bam-core-02 (placeholders only)
AIR_DATABASE_PROVIDER=postgres
DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/bam_pipeline
DATABASE_URL_BAM_REGISTRY=postgresql://USER:PASSWORD@HOST:5432/bam_registry

# Supabase
AIR_DATABASE_PROVIDER=supabase
SUPABASE_DB_URL=postgresql://postgres.PROJECT_REF:PASSWORD@aws-0-REGION.pooler.supabase.com:6543/postgres

# Neon (optional legacy; not the system of record)
AIR_DATABASE_PROVIDER=neon
NEON_DATABASE_URL=postgresql://USER:PASSWORD@ep-EXAMPLE.REGION.aws.neon.tech/neondb?sslmode=require

# Cloud SQL
AIR_DATABASE_PROVIDER=cloudsql
CLOUDSQL_DATABASE_URL=postgresql://USER:PASSWORD@/DATABASE?host=/cloudsql/PROJECT:REGION:INSTANCE
```

`pipeline/air/sync.py` copies the same snapshot into whichever Postgres URL is selected. It does not import a Supabase, Neon, or Google client. An unset URL skips the remote copy and leaves the SQLite journal in place. Before any media-sync row is written, `pipeline/air/db_payload_guard.py` refuses original media bytes, thumbnails, base64 blobs, absolute or machine-local paths, GPS, XMP, camera serials, OneDrive IDs, and personal names on the `pipeline/air/sync.py` media tables only. NAS-relative paths such as `G_OriginalMedia/BAM/...` are allowed. The guard does not apply to `opra.*`, `biz.*`, or `priv.place_geo`.

## Cloud AI fallback

| Variable | Values | What it does |
|---|---|---|
| `AIR_CLOUD_FALLBACK` | `off` (default) or `nonsensitive` | `off` never sends an item to cloud because local Ollama is down. `nonsensitive` may use the cloud backend only when the local Ollama health check fails **and** the item type is allowlisted (`media_metadata`, `captions`, `public_docs`). OPRA, legal, medical, benefits, `client`, and `priv.*` stay queued until local Ollama is back. Any other value refuses to start. |
| `CF_AI_GATEWAY_URL` | Gateway base ending in `/air-fallback` | Requests go to `${CF_AI_GATEWAY_URL}/compat/chat/completions`. No URL is hardcoded. |
| `CF_AI_GATEWAY_TOKEN` | token from the environment | Sent as both `cf-aig-authorization: Bearer …` and `Authorization: Bearer …`. Never logged. |
| `CF_AI_GATEWAY_MODEL` | `workers-ai/@cf/...` model id | Default `workers-ai/@cf/mistralai/mistral-small-3.1-24b-instruct`. Override with this variable. Do not use deprecated Llama 3.1 8B; it returns 410. Gemma alternatives reject images under 10 px. |

Cloud fallback is fail-closed on job ownership. An item may go to cloud only when `clearance_status` is `cleared` **and** the job is marked `ownership=own`, or `ownership=client` with `cloud_ok` true. Unknown or missing client status, missing job/ownership, `hold`, `needs-cody`, `needs-blur`, `unchecked`, and any other clearance value stay queued. Catalog defaults are missing `ownership` and `cloud_ok=0`.

Before any image is sent to the gateway, the pipeline builds a JPEG preview: longest side max 1920 px, never upscaled, aspect ratio kept, EXIF/GPS/XMP stripped. Original file bytes are not sent.

The existing `--allow-cloud-public` / `--allow-free-cloud` override and the public / cleared / GPS-stripped cloud gate still apply. Fallback logs one line with item id, item type, backend, and reason. It does not log content or secrets.

## Cloud AI fallback

| Variable | Values | What it does |
|---|---|---|
| `AIR_CLOUD_FALLBACK` | `off` (default) or `nonsensitive` | `off` never sends an item to cloud because local Ollama is down. `nonsensitive` may use the cloud backend only when the local Ollama health check fails **and** the item type is allowlisted (`media_metadata`, `captions`, `public_docs`). OPRA, legal, medical, benefits, `client`, and `priv.*` stay queued until local Ollama is back. Any other value refuses to start. |
| `CF_AI_GATEWAY_URL` | Gateway base ending in `/air-fallback` | Requests go to `${CF_AI_GATEWAY_URL}/compat/chat/completions`. No URL is hardcoded. |
| `CF_AI_GATEWAY_TOKEN` | token from the environment | Sent as both `cf-aig-authorization: Bearer …` and `Authorization: Bearer …`. Never logged. |
| `CF_AI_GATEWAY_MODEL` | `workers-ai/@cf/...` model id | Default `workers-ai/@cf/mistralai/mistral-small-3.1-24b-instruct`. Override with this variable. Do not use deprecated Llama 3.1 8B; it returns 410. Gemma alternatives reject images under 10 px. |

Cloud fallback is fail-closed on job ownership. An item may go to cloud only when `clearance_status` is `cleared` **and** the job is marked `ownership=own`, or `ownership=client` with `cloud_ok` true. Unknown or missing client status, missing job/ownership, `hold`, `needs-cody`, `needs-blur`, `unchecked`, and any other clearance value stay queued. Catalog defaults are missing `ownership` and `cloud_ok=0`.

Before any image is sent to the gateway, the pipeline builds a JPEG preview: longest side max 1920 px, never upscaled, aspect ratio kept, EXIF/GPS/XMP stripped. Original file bytes are not sent.

The existing `--allow-cloud-public` / `--allow-free-cloud` override and the public / cleared / GPS-stripped cloud gate still apply. Fallback logs one line with item id, item type, backend, and reason. It does not log content or secrets.

## Storage and backup

| `AIR_STORAGE_PROVIDER` | Variables | What it uses |
|---|---|---|
| `filesystem` (default when no bucket is set) | `AIR_STORAGE_ROOT` | Local or NAS directory. |
| `s3` | `S3_BUCKET`, `S3_ENDPOINT`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | AWS S3 or any S3-compatible API. Cloudflare R2 uses the same adapter through `R2_BUCKET`, `R2_ENDPOINT`, `R2_ACCESS_KEY_ID`, and `R2_SECRET_ACCESS_KEY`. |
| `gcs` | `GCS_BUCKET`, optional `GCS_BEARER_TOKEN` | Google Cloud Storage through the storage adapter. |

Public derivative publication still checks the approved SHA-256 before and after the upload. Setting `AIR_STORAGE_PROVIDER=filesystem` keeps those derivatives on disk even if R2 variables are present. AIRFILE tier A and tier B backup directories remain `AIRFILE_BACKUP_A` and `AIRFILE_BACKUP_B`. Ordinary tier B can still use the pinned restic repository. Those backup targets are not replaced by the public-object adapter.

## Runtime

The review console reads `PORT` and listens on `0.0.0.0`. The AIRFILE desk and private OPRA console bind to `127.0.0.1` unless `AIRFILE_BIND_HOST` is set. `0.0.0.0` is for a container whose platform supplies the network boundary. `AIRFILE_ALLOWED_HOSTS` is a comma-separated host list checked against the `Host` header. Localhost stays allowed.

| Runtime | How to start |
|---|---|
| Local desk | `./airfile-run desk --state /absolute/state serve` |
| Local review console | `bun install --frozen-lockfile && bun run dev` |
| Compose Postgres and Redis | `docker compose up -d` |
| Cloud Run review console | `deploy/Dockerfile.review`, set `PORT` |
| Cloud Run or any container job | `deploy/Dockerfile`, command override, `AIRFILE_MODE=pilot` |

`deploy/Dockerfile` does not set production mode. Do not put passwords, tokens, or API keys in either image.
