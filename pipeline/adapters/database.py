"""Database provider selection.

SQLite remains the local journal. Supabase, Neon, Google Cloud SQL, and any
other Postgres service are reached with a standard libpq connection string.
This module does not import a vendor SDK.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass

POSTGRES_PROVIDERS = {
    "postgres": "DATABASE_URL",
    "supabase": "SUPABASE_DB_URL",
    "neon": "NEON_DATABASE_URL",
    "cloudsql": "CLOUDSQL_DATABASE_URL",
}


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


def select_database(environ=None) -> DatabaseSelection:
    env = _environ(environ)
    provider = (env.get("AIR_DATABASE_PROVIDER") or "").strip().lower()
    if provider in {"", "auto"}:
        provider = "postgres" if env.get("DATABASE_URL") else "sqlite"
    if provider == "sqlite":
        return DatabaseSelection("sqlite", "sqlite", env.get("AIR_SQLITE_PATH") or None, "AIR_SQLITE_PATH")
    if provider not in POSTGRES_PROVIDERS:
        raise ValueError("AIR_DATABASE_PROVIDER must be sqlite, postgres, supabase, neon, or cloudsql.")
    env_var = POSTGRES_PROVIDERS[provider]
    url = env.get(env_var) or None
    if url and not _postgres_url(url):
        raise ValueError(f"{env_var} must be a postgresql:// or postgres:// connection string.")
    return DatabaseSelection(provider, "postgres", url, env_var)


def resolve_sync_url(*, neon: bool, environ=None) -> str | None:
    """URL for the existing journal sync. An explicit Neon sync keeps its flag."""
    env = _environ(environ)
    if neon:
        return env.get("NEON_DATABASE_URL") or None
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
