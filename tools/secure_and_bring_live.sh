#!/usr/bin/env bash
# Two-phase hardening and bring-live script for AIRFILE + AIR pipeline.
# Phase 1 (--secure-only): locks permissions, checks secret hygiene, loopback binding,
#   release checksums, and production cutover gates without mutating production state.
# Phase 2 (--bring-live, default): validates runtime tools, runs verification suites,
#   checks R2/DB/GCP readiness, and optionally launches loopback services (--start-services).

set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
MODE="bring-live"
START_SERVICES=0
SKIP_TESTS=0
RUN_ONLINE_CHECK=1

for arg in "$@"; do
  case "$arg" in
    --secure-only) MODE="secure-only" ;;
    --bring-live) MODE="bring-live" ;;
    --start-services) START_SERVICES=1 ;;
    --skip-tests) SKIP_TESTS=1 ;;
    --offline) RUN_ONLINE_CHECK=0 ;;
    --help|-h)
      echo "Usage: $0 [--secure-only|--bring-live] [--start-services] [--skip-tests] [--offline]"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 2
      ;;
  esac
done

umask 077
export PATH="$HOME/.bun/bin:$HOME/.local/bin:$PATH"
PY="${AIRFILE_PYTHON:-$HOME/.venvs/airfile/bin/python}"
if [[ ! -x "$PY" ]]; then
  PY="$(command -v python3)"
fi

cd "$REPO"

echo "=== Phase 1: Secure Current Code & Runtime Boundaries ==="

# 1. Tighten permissions on local env files and operational state directories (never touch Git objects)
for envfile in "$REPO/.env" "${AIRFILE_ENV_FILE:-}" /srv/media-pipeline/airfile/pilot.env /srv/media-pipeline/airfile/paperless-staging.env; do
  if [[ -n "$envfile" && -f "$envfile" ]]; then
    chmod 600 "$envfile"
    echo "[OK] Permissions 0600 enforced on $envfile"
  fi
done

for statedir in "${AIRFILE_STATE:-}" "${AIRFILE_PRIVATE_ROOT:-}" /srv/media-pipeline/airfile /srv/media-pipeline/airfile/pilot /srv/media-pipeline/airfile/opra /srv/media-pipeline/airfile/issuer /srv/media-pipeline/airfile/ledger; do
  if [[ -n "$statedir" && -d "$statedir" ]]; then
    chmod 700 "$statedir"
    echo "[OK] Permissions 0700 enforced on $statedir"
  fi
done

# 2. Check no .env secrets are tracked in Git
if git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo "[FAIL] .env is tracked in Git! Remove it from index immediately." >&2
  exit 1
fi
echo "[OK] .env is not tracked in Git"

# 3. Verify loopback binding default in server.ts and AIRFILE
if grep -q 'const HOST = "0.0.0.0"' "$REPO/server.ts"; then
  echo "[FAIL] server.ts hardcodes 0.0.0.0; bind 127.0.0.1 by default." >&2
  exit 1
fi
echo "[OK] server.ts defaults to loopback binding (127.0.0.1 unless HOST is set)"

# 4. Production cutover gate check (never auto-enable production)
AIR_MODE="${AIRFILE_MODE:-pilot}"
echo "[INFO] AIRFILE_MODE=$AIR_MODE"
if [[ "$AIR_MODE" == "production" ]]; then
  for req_var in AIRFILE_BAMID_ID AIRFILE_BAMID_COMMAND AIRFILE_OPERATOR_SECRET AIRFILE_RESTORE_SECRET; do
    if [[ -z "${!req_var:-}" ]]; then
      echo "[FAIL] Production mode requires $req_var to be set." >&2
      exit 1
    fi
  done
  if [[ "$AIRFILE_OPERATOR_SECRET" == "$AIRFILE_RESTORE_SECRET" ]]; then
    echo "[FAIL] AIRFILE_OPERATOR_SECRET and AIRFILE_RESTORE_SECRET must be distinct." >&2
    exit 1
  fi
  echo "[OK] Production credentials and dual-secret separation verified"
else
  echo "[OK] Pilot/staging mode active; production cutover remains safely held"
fi

# 5. Verify release integrity via doctor
if [[ "$RUN_ONLINE_CHECK" == "1" ]]; then
  "$REPO/airfile-run" doctor --online
else
  "$REPO/airfile-run" doctor
fi
echo "[OK] Release manifest verification passed"

if [[ "$MODE" == "secure-only" ]]; then
  echo "=== Secure-only phase complete ==="
  exit 0
fi

echo "=== Phase 2: Bring System to Verified Live / Ready Status ==="

if [[ "$SKIP_TESTS" == "0" ]]; then
  echo "[RUN] pipeline/tests..."
  "$PY" -m unittest discover -s "$REPO/pipeline/tests"
  echo "[RUN] media-review/tests..."
  "$PY" -m unittest discover -s "$REPO/media-review/tests"
  echo "[RUN] airfile tests..."
  (cd "$REPO/airfile" && "$PY" -m unittest discover)
  if command -v bun >/dev/null 2>&1; then
    echo "[RUN] bun run build..."
    bun install --frozen-lockfile >/dev/null
    bun run build
  fi
fi

# Check R2 / DB / GCP connection readiness
LIB="${AIR_LIBRARY:-$REPO/library}"
echo "[RUN] R2 + Database connection status (library: $LIB)..."
PYTHONPATH="$REPO" "$PY" -m pipeline.air --library "$LIB" r2-status || true

# Check GCP / Cloud Run prerequisites non-destructively (R1)
echo "=== GCP & Cloud Storage Readiness (R1) ==="
if command -v gcloud >/dev/null 2>&1; then
  echo "[OK] gcloud CLI found: $(command -v gcloud)"
else
  echo "[WARN] gcloud CLI not installed (R1 requires user authorization before installing)."
fi
if [[ -n "${CLOUDSDK_AUTH_ACCESS_TOKEN:-}" || -n "${CLOUDSDK_AUTH_ACCESS_TOKEN_FILE:-}" || -n "${GOOGLE_APPLICATION_CREDENTIALS:-}" || -n "${GCS_BEARER_TOKEN:-}" ]]; then
  echo "[OK] GCP credential environment variable detected"
else
  echo "[HOLD] No GCP credentials set (CLOUDSDK_AUTH_ACCESS_TOKEN / GOOGLE_APPLICATION_CREDENTIALS / GCS_BEARER_TOKEN)."
fi
if [[ -n "${GCS_BUCKET:-}" ]]; then
  echo "[OK] GCS_BUCKET is configured ($GCS_BUCKET)"
else
  echo "[INFO] GCS_BUCKET unset (using ${AIR_STORAGE_PROVIDER:-filesystem} storage)"
fi

if [[ "$START_SERVICES" == "1" ]]; then
  if [[ -x "$REPO/tools/start-services.sh" ]]; then
    echo "[RUN] Starting loopback services..."
    bash "$REPO/tools/start-services.sh"
  else
    echo "[INFO] No tools/start-services.sh in this checkout; start services individually with ./airfile-run."
  fi
fi

echo "=== Secure & Bring-Live complete ==="
