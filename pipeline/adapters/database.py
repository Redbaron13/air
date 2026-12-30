"""Database provider selection.

SQLite remains the local journal. Supabase, Neon, Google Cloud SQL, and any
other Postgres service are reached with a standard libpq connection string.
This module does not import a vendor SDK.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

POSTGRES_PROVIDERS = {
    "postgres": "DATABASE_URL",
    "supabase": "SUPABASE_DB_URL",
    "neon": "NEON_DATABASE_URL",
    "cloudsql": "CLOUDSQL_DATABASE_URL",
}

EXPECTED_SCHEMA_TABLES = (
    "assets",
    "filename_history",
    "duplicates",
    "keyframes",
    "tag_definitions",
    "tag_assignments",
    "tag_overrides",
    "tag_proposals",
    "ai_passes",
    "locations",
    "before_after_candidates",
    "before_after_members",
    "similar_shot_groups",
    "similar_shot_members",
    "overlap_links",
    "overlap_members",
    "model_view_sets",
    "model_view_members",
    "asset_relations",
    "case_studies",
    "asset_copies",
    "public_copy_approvals",
    "place_shoots",
    "place_audit",
    "publication_records",
    "identifier_registry",
)


@dataclass(frozen=True)
class DatabaseSelection:
    provider: str
    dialect: str
    url: str | None
    env_var: str | None


def _environ(environ):
    return os.environ if environ is None else environ


def _postgres_url(url: str) -> bool:
    return url.startswith("postgresql://") or url.startswith("postgres://")


VALID_DB_ENVS = frozenset({"prod", "dev"})


def _db_mode(env, *, target_env: str | None = None) -> str:
    mode = (target_env if target_env is not None else (env.get("AIR_DB_ENV") or "")).strip().lower()
    if mode not in VALID_DB_ENVS:
        shown = mode or "unset"
        raise ValueError(
            f"AIR_DB_ENV/target_env must be explicitly 'prod' or 'dev' (got {shown!r}). "
            "Refusing to fall back to DATABASE_URL_BAM_PIPELINE_DEV."
        )
    return mode


def _resolve_neon_selection(env, *, target_env: str | None = None) -> tuple[str | None, str]:
    """Resolve Neon 26-table pipeline URL & env var with strict AIR_DB_ENV validation."""
    mode = _db_mode(env, target_env=target_env)
    if mode == "prod":
        candidates = ("DATABASE_URL_BAM_PIPELINE", "NEON_DATABASE_URL")
    else:
        candidates = ("DATABASE_URL_BAM_PIPELINE_DEV",)
    for var in candidates:
        val = env.get(var) or None
        if val:
            return val, var
    return None, candidates[0]


def select_database(environ=None) -> DatabaseSelection:
    env = _environ(environ)
    provider = (env.get("AIR_DATABASE_PROVIDER") or "").strip().lower()
    if provider in {"", "auto"}:
        provider = "postgres" if env.get("DATABASE_URL") else "sqlite"
    if provider == "sqlite":
        return DatabaseSelection("sqlite", "sqlite", env.get("AIR_SQLITE_PATH") or None, "AIR_SQLITE_PATH")
    if provider not in POSTGRES_PROVIDERS:
        raise ValueError("AIR_DATABASE_PROVIDER must be sqlite, postgres, supabase, neon, or cloudsql.")
    if provider == "neon":
        url, env_var = _resolve_neon_selection(env)
    else:
        env_var = POSTGRES_PROVIDERS[provider]
        url = env.get(env_var) or None
    if url and not _postgres_url(url):
        raise ValueError(f"{env_var} must be a postgresql:// or postgres:// connection string.")
    return DatabaseSelection(provider, "postgres", url, env_var)


def resolve_sync_url(*, neon: bool, target_env: str | None = None, environ=None) -> str | None:
    """URL for the 26-table media-analysis journal sync.

    Never falls back to ``DATABASE_URL_BAM_REGISTRY`` (53-table ID authority DB).
    Requires explicit ``prod`` or ``dev``; unset ``target_env`` / ``AIR_DB_ENV`` fails closed.
    """
    env = _environ(environ)
    if neon:
        url, env_var = _resolve_neon_selection(env, target_env=target_env)
        if url and not _postgres_url(url):
            raise ValueError(f"{env_var} must be a postgresql:// or postgres:// connection string.")
        return url
    selected = select_database(env)
    if selected.dialect != "postgres":
        return None
    return selected.url


def connect_sqlite(path: str):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def connect_postgres(url: str):
    """Open Postgres with psycopg. Supabase, Neon, and Cloud SQL use the same call."""
    if not url or not _postgres_url(url):
        raise ValueError("Postgres providers need a postgresql:// connection string.")
    import psycopg

    return psycopg.connect(url)


def ensure_postgres_schema(url: str) -> list[str]:
    """Apply pipeline/sql/init_schema.sql idempotently and return present table names."""
    schema = Path(__file__).resolve().parents[1] / "sql" / "init_schema.sql"
    ddl = schema.read_text(encoding="utf-8")
    with connect_postgres(url) as conn:
        conn.execute(ddl)
        conn.commit()
        rows = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        ).fetchall()
    return [row[0] for row in rows]


def database_health(selection: DatabaseSelection | None = None, *, sqlite_path: Path | None = None) -> dict:
    """Probe SQLite and/or Postgres connectivity and schema parity without exposing secrets."""
    selected = selection or select_database()
    report = {
        "provider": selected.provider,
        "dialect": selected.dialect,
        "configured": bool(selected.url) if selected.dialect == "postgres" else True,
        "env_var": selected.env_var,
        "reachable": False,
        "missing_tables": [],
    }
    if selected.dialect == "sqlite":
        target = Path(selected.url) if selected.url else sqlite_path
        if target and target.is_file():
            with connect_sqlite(str(target)) as conn:
                present = {
                    row[0]
                    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
            report["reachable"] = True
            report["sqlite_path"] = str(target)
            report["missing_tables"] = [t for t in EXPECTED_SCHEMA_TABLES if t not in present and t != "asset_relations"]
        else:
            report["reason"] = "SQLite journal file not initialized yet"
        return report

    if not selected.url:
        report["reason"] = f"{selected.env_var} is not set"
        return report
    try:
        with connect_postgres(selected.url) as conn:
            conn.execute("SELECT 1").fetchone()
            present = {
                row[0]
                for row in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
            }
        report["reachable"] = True
        report["missing_tables"] = [t for t in EXPECTED_SCHEMA_TABLES if t not in present]
    except Exception as exc:
        report["error"] = str(exc)
    return report
