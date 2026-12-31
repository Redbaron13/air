"""Unified R2 / Object Storage + Relational Database connection manager.

Cloudflare R2 (and S3 / GCS) holds approved public derivative bytes; SQLite
and PostgreSQL hold asset metadata, approvals, identifiers, and verified
publication receipts (``publication_records``). Private originals stay on
local/NAS storage and are never uploaded to public buckets.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from pipeline.adapters.database import (
    DatabaseSelection,
    database_health,
    ensure_postgres_schema,
    resolve_sync_url,
    select_database,
)
from pipeline.adapters.storage import StorageSelection, build_storage, select_storage
from pipeline.air.journal import Journal
from pipeline.air.paths import journal_path

PUBLIC_KEY_PREFIX = "bam/web/stills/"


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _release_revision() -> str:
    try:
        root = Path(__file__).resolve().parents[2]
        out = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
        ).strip()
        if out:
            return out
    except Exception:
        pass
    return "3.0.0"


def _effective_storage_selection(environ=None) -> StorageSelection:
    env = os.environ if environ is None else environ
    selection = select_storage(env)
    if selection.provider == "filesystem" and all(
        env.get(k) for k in ("R2_BUCKET", "R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY")
    ):
        return StorageSelection(
            provider="s3",
            bucket=env.get("R2_BUCKET"),
            endpoint=env.get("R2_ENDPOINT"),
            root=None,
            access_key=env.get("R2_ACCESS_KEY_ID"),
            secret_key=env.get("R2_SECRET_ACCESS_KEY"),
            region=env.get("R2_REGION") or "auto",
        )
    return selection


class R2DatabaseConnection:
    """Pairs the SQLite/Postgres metadata store with R2/S3/GCS/Filesystem object storage."""

    def __init__(
        self,
        *,
        db_selection: DatabaseSelection | None = None,
        storage_selection: StorageSelection | None = None,
        storage_client=None,
        storage_transport=None,
        environ=None,
    ):
        self.environ = os.environ if environ is None else environ
        self.db_selection = db_selection or select_database(self.environ)
        self.storage_selection = storage_selection or _effective_storage_selection(self.environ)
        self._storage_client = storage_client
        self._storage_transport = storage_transport

    def storage(self, *, root: Path | None = None):
        return build_storage(
            self.storage_selection,
            client=self._storage_client,
            transport=self._storage_transport,
            root=root,
        )

    def health_check(self, root: Path | None = None, *, probe_remote: bool = False) -> dict:
        sqlite_file = journal_path(root) if root is not None else None
        sqlite_status = database_health(
            DatabaseSelection("sqlite", "sqlite", str(sqlite_file) if sqlite_file else None, "AIR_SQLITE_PATH"),
            sqlite_path=sqlite_file,
        )
        pg_status = (
            database_health(self.db_selection)
            if self.db_selection.dialect == "postgres"
            else {"provider": "sqlite", "dialect": "sqlite", "configured": False, "reachable": False}
        )
        storage_info = {
            "provider": self.storage_selection.provider,
            "bucket": self.storage_selection.bucket,
            "endpoint": self.storage_selection.endpoint,
            "configured": self.storage_selection.configured,
            "reachable": False,
        }
        if probe_remote and self.storage_selection.configured:
            try:
                store = self.storage(root=root / "Output" if root is not None and self.storage_selection.provider == "filesystem" else None)
                keys = store.list_keys(PUBLIC_KEY_PREFIX)
                storage_info["reachable"] = True
                storage_info["object_count"] = len(keys)
            except Exception as exc:
                storage_info["error"] = str(exc)

        pub_counts = {"total": 0, "verified": 0, "failed": 0}
        if sqlite_file and sqlite_file.is_file():
            journal = Journal(sqlite_file)
            try:
                rows = journal.publications()
                pub_counts["total"] = len(rows)
                pub_counts["verified"] = sum(1 for r in rows if r["verified"])
                pub_counts["failed"] = sum(1 for r in rows if r["status"] == "failed")
            finally:
                journal.close()

        return {
            "sqlite": sqlite_status,
            "postgres": pg_status,
            "storage": storage_info,
            "publications": pub_counts,
            "ready_for_remote_publish": bool(
                self.storage_selection.configured and self.storage_selection.provider in {"s3", "gcs"}
            ),
        }

    def sync_to_database(self, root: Path, *, neon: bool = False) -> dict:
        from pipeline.air import sync

        url = resolve_sync_url(neon=neon, environ=self.environ)
        if not url:
            return {
                "status": "skipped",
                "target": self.db_selection.provider if not neon else "neon",
                "reason": "postgres url is not set",
            }
        ensure_postgres_schema(url)
        journal = Journal(journal_path(root))
        try:
            payload = sync.snapshot(journal, library_root=root)
        finally:
            journal.close()
        applied = sync._apply(url, payload)
        return {
            "status": "applied",
            "target": "neon" if neon else self.db_selection.provider,
            "tables": applied,
        }

    def publish_approved(
        self,
        root: Path,
        *,
        manifest_hash: str | None = None,
        reviewer: str | None = None,
        rights_scope: str = "public-cleared",
        environment: str | None = None,
        release_revision: str | None = None,
        sync_db: bool = True,
    ) -> dict:
        journal = Journal(journal_path(root))
        try:
            copies = journal.query("SELECT * FROM asset_copies")
            approvals = journal.query(
                """
                SELECT c.*, p.actor AS approver, p.reason AS approval_reason, a.alt_text, a.rights_status
                FROM asset_copies c
                JOIN public_copy_approvals p
                  ON p.copy_id = c.copy_id AND p.digest = c.sha256 AND p.object_key = c.object_key
                JOIN assets a
                  ON a.temp_id = c.temp_id
                WHERE a.approval_state IN ('APPROVED', 'AUTO_ACCEPTED')
                  AND lower(a.rights_status) = 'cleared'
                  AND coalesce(a.alt_text, '') != ''
                """
            )
            if not self.storage_selection.configured or self.storage_selection.provider == "filesystem":
                return {
                    "status": "skipped",
                    "reason": (
                        "filesystem storage keeps derivatives local"
                        if self.storage_selection.provider == "filesystem"
                        else "R2 credentials are not set"
                    ),
                    "public_objects": 0,
                    "private_originals": 0,
                    "withheld": len(copies) - len(approvals),
                    "verified": False,
                    "recorded": 0,
                }

            store = self.storage()
            env_name = environment or self.environ.get("AIRFILE_MODE") or "pilot"
            rev = release_revision or _release_revision()
            uploaded = 0
            recorded = 0
            for copy in approvals:
                key = copy["object_key"]
                if not key.startswith(PUBLIC_KEY_PREFIX) or ".." in key.split("/"):
                    raise ValueError("Unexpected public object key.")
                source_path = Path(copy["path"])
                data = source_path.read_bytes()
                local_sha = hashlib.sha256(data).hexdigest()
                if local_sha != copy["sha256"]:
                    raise ValueError("Staged derivative differs from public approval.")

                pub_id = f"PUB-{copy['copy_id']}-{local_sha[:12]}"
                put_meta = store.put_bytes(key, data)
                remote_bytes = store.get_bytes(key)
                remote_sha = hashlib.sha256(remote_bytes).hexdigest()
                verified_ok = remote_sha == copy["sha256"]
                now_iso = _utc_now()
                journal.record_publication(
                    {
                        "pub_id": pub_id,
                        "copy_id": copy["copy_id"],
                        "temp_id": copy["temp_id"],
                        "compiled_id": copy["compiled_id"],
                        "provider": self.storage_selection.provider,
                        "bucket": self.storage_selection.bucket or "",
                        "endpoint": self.storage_selection.endpoint,
                        "object_key": key,
                        "sha256": local_sha,
                        "remote_sha256": remote_sha,
                        "etag": (put_meta or {}).get("etag") if isinstance(put_meta, dict) else None,
                        "byte_size": len(data),
                        "manifest_hash": manifest_hash,
                        "reviewer": reviewer or copy["approver"],
                        "rights_scope": rights_scope,
                        "environment": env_name,
                        "verified": 1 if verified_ok else 0,
                        "verified_at": now_iso if verified_ok else None,
                        "release_revision": rev,
                        "status": "verified" if verified_ok else "failed",
                        "error": None if verified_ok else "Remote public derivative failed SHA-256 verification.",
                        "created_at": now_iso,
                    }
                )
                recorded += 1
                if not verified_ok:
                    raise RuntimeError("Remote public derivative failed SHA-256 verification.")
                uploaded += 1
        finally:
            journal.close()

        sync_result = self.sync_to_database(root) if sync_db else {"status": "skipped", "reason": "sync disabled"}
        return {
            "status": "uploaded",
            "public_objects": uploaded,
            "private_originals": 0,
            "withheld": len(copies) - len(approvals),
            "verified": True,
            "recorded": recorded,
            "db_sync": sync_result,
        }

    def verify_publications(self, root: Path) -> dict:
        journal = Journal(journal_path(root))
        try:
            rows = journal.publications()
            if not rows:
                return {"checked": 0, "verified": 0, "mismatches": [], "status": "empty"}
            store = self.storage(root=root / "Output" if self.storage_selection.provider == "filesystem" else None)
            verified_count = 0
            mismatches = []
            for row in rows:
                if row["status"] != "verified":
                    continue
                try:
                    remote_bytes = store.get_bytes(row["object_key"])
                    actual = hashlib.sha256(remote_bytes).hexdigest()
                    if actual == row["sha256"]:
                        verified_count += 1
                    else:
                        mismatches.append(
                            {
                                "pub_id": row["pub_id"],
                                "object_key": row["object_key"],
                                "expected": row["sha256"],
                                "actual": actual,
                            }
                        )
                except Exception as exc:
                    mismatches.append(
                        {
                            "pub_id": row["pub_id"],
                            "object_key": row["object_key"],
                            "error": str(exc),
                        }
                    )
            return {
                "checked": len(rows),
                "verified": verified_count,
                "mismatches": mismatches,
                "status": "ok" if not mismatches else "mismatch",
            }
        finally:
            journal.close()
