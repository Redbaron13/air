"""SQLite journal. Offline stages read and write this file. Postgres is a later copy."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ASSET_COLUMNS = (
    "temp_id",
    "pp_id",
    "media_kind",
    "original_name",
    "original_path",
    "sha256",
    "byte_size",
    "subfolder",
    "sequence",
    "captured_at",
    "latitude",
    "longitude",
    "altitude_m",
    "gimbal_pitch",
    "shot_characteristic",
    "workflow_state",
    "location_id",
    "location_confidence",
    "compiled_id",
    "alt_text",
    "rights_status",
    "skip_reason",
    "resize_path",
    "staging_path",
    "original_store",
    "agreement_score",
    "approval_state",
    "place_code",
    "shoot_code",
    "clearance_status",
    "client_status",
    "ownership",
    "cloud_ok",
)

ASSET_UPDATES = {
    column: f"UPDATE assets SET {column} = ? WHERE temp_id = ?"
    for column in ASSET_COLUMNS
    if column != "temp_id"
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
    temp_id TEXT PRIMARY KEY,
    pp_id TEXT UNIQUE,
    media_kind TEXT NOT NULL,
    original_name TEXT NOT NULL,
    original_path TEXT,
    sha256 TEXT,
    byte_size INTEGER,
    subfolder TEXT,
    sequence INTEGER,
    captured_at TEXT,
    latitude REAL,
    longitude REAL,
    altitude_m REAL,
    gimbal_pitch REAL,
    shot_characteristic TEXT,
    workflow_state TEXT NOT NULL DEFAULT 'INGESTED',
    location_id TEXT,
    location_confidence REAL,
    compiled_id TEXT,
    alt_text TEXT,
    rights_status TEXT,
    skip_reason TEXT,
    resize_path TEXT,
    staging_path TEXT,
    original_store TEXT,
    agreement_score REAL,
    approval_state TEXT,
    place_code TEXT,
    shoot_code TEXT,
    clearance_status TEXT,
    client_status TEXT,
    ownership TEXT,
    cloud_ok INTEGER NOT NULL DEFAULT 0,
    UNIQUE(sha256)
);

CREATE TABLE IF NOT EXISTS filename_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    temp_id TEXT NOT NULL,
    original_name TEXT NOT NULL,
    stored_name TEXT,
    recorded_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS duplicates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256 TEXT NOT NULL,
    canonical_temp_id TEXT NOT NULL,
    original_name TEXT NOT NULL,
    original_path TEXT,
    subfolder TEXT,
    sequence INTEGER,
    duplicate_path TEXT
);

CREATE TABLE IF NOT EXISTS keyframes (
    keyframe_id TEXT PRIMARY KEY,
    parent_temp_id TEXT NOT NULL,
    label TEXT NOT NULL,
    timestamp_s REAL NOT NULL,
    path TEXT,
    stem TEXT NOT NULL,
    extract_status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS unknown_files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    reason TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subfolders (
    path TEXT PRIMARY KEY,
    code TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS tag_definitions (
    name TEXT PRIMARY KEY,
    locked INTEGER NOT NULL,
    source TEXT NOT NULL,
    characteristics_json TEXT NOT NULL,
    saved INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS tag_assignments (
    temp_id TEXT NOT NULL,
    tag_name TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (temp_id, tag_name)
);

CREATE TABLE IF NOT EXISTS tag_overrides (
    temp_id TEXT NOT NULL,
    tag_name TEXT NOT NULL,
    measured_value TEXT NOT NULL,
    display_value TEXT NOT NULL,
    reason TEXT NOT NULL,
    PRIMARY KEY (temp_id, tag_name)
);

CREATE TABLE IF NOT EXISTS tag_proposals (
    name TEXT PRIMARY KEY,
    characteristics_json TEXT NOT NULL,
    saved INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ai_passes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id TEXT NOT NULL,
    scope TEXT NOT NULL,
    stage TEXT NOT NULL,
    backend TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    UNIQUE(target_id, scope, stage)
);

CREATE TABLE IF NOT EXISTS locations (
    location_id TEXT PRIMARY KEY,
    latitude REAL,
    longitude REAL,
    confidence REAL NOT NULL,
    status TEXT NOT NULL,
    place_code TEXT
);

CREATE TABLE IF NOT EXISTS before_after_candidates (
    candidate_id TEXT PRIMARY KEY,
    location_id TEXT NOT NULL,
    shot_characteristic TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS before_after_members (
    candidate_id TEXT NOT NULL,
    temp_id TEXT NOT NULL,
    captured_at TEXT,
    PRIMARY KEY (candidate_id, temp_id)
);

CREATE TABLE IF NOT EXISTS similar_shot_groups (
    group_id TEXT PRIMARY KEY,
    shot_characteristic TEXT NOT NULL,
    location_id TEXT
);

CREATE TABLE IF NOT EXISTS similar_shot_members (
    group_id TEXT NOT NULL,
    temp_id TEXT NOT NULL,
    PRIMARY KEY (group_id, temp_id)
);

CREATE TABLE IF NOT EXISTS overlap_links (
    overlap_id TEXT PRIMARY KEY,
    location_id TEXT NOT NULL,
    visit_key TEXT NOT NULL,
    status TEXT NOT NULL,
    member_count INTEGER NOT NULL,
    mean_spacing_m REAL,
    gimbal_spread REAL
);

CREATE TABLE IF NOT EXISTS overlap_members (
    overlap_id TEXT NOT NULL,
    temp_id TEXT NOT NULL,
    PRIMARY KEY (overlap_id, temp_id)
);

CREATE TABLE IF NOT EXISTS model_view_sets (
    set_id TEXT PRIMARY KEY,
    location_id TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_view_members (
    set_id TEXT NOT NULL,
    temp_id TEXT NOT NULL,
    shot_characteristic TEXT,
    PRIMARY KEY (set_id, temp_id)
);

CREATE TABLE IF NOT EXISTS public_copy_approvals(
    copy_id TEXT PRIMARY KEY,
    digest TEXT NOT NULL,
    object_key TEXT NOT NULL,
    reason TEXT NOT NULL,
    actor TEXT NOT NULL,
    approved_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS asset_copies (
    copy_id TEXT PRIMARY KEY,
    temp_id TEXT NOT NULL,
    compiled_id TEXT NOT NULL,
    width INTEGER,
    path TEXT,
    object_key TEXT,
    sha256 TEXT,
    watermark_label TEXT
);

CREATE TABLE IF NOT EXISTS place_shoots (
    cluster_id TEXT NOT NULL,
    year INTEGER NOT NULL,
    shoot_code TEXT NOT NULL,
    visit_key TEXT NOT NULL,
    PRIMARY KEY (cluster_id, year, visit_key)
);

CREATE TABLE IF NOT EXISTS place_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    temp_id TEXT,
    before_json TEXT,
    after_json TEXT,
    note TEXT
);

CREATE TABLE IF NOT EXISTS case_studies (
    case_id TEXT PRIMARY KEY,
    location_id TEXT,
    title TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS publication_records (
    pub_id TEXT PRIMARY KEY,
    copy_id TEXT NOT NULL,
    temp_id TEXT NOT NULL,
    compiled_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    bucket TEXT NOT NULL,
    endpoint TEXT,
    object_key TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    remote_sha256 TEXT,
    etag TEXT,
    byte_size INTEGER NOT NULL,
    manifest_hash TEXT,
    reviewer TEXT,
    rights_scope TEXT,
    environment TEXT NOT NULL DEFAULT 'pilot',
    verified INTEGER NOT NULL DEFAULT 0,
    verified_at TEXT,
    release_revision TEXT,
    status TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS local_counters (
    scope TEXT PRIMARY KEY,
    next_val INTEGER NOT NULL CHECK (next_val >= 1),
    block_end INTEGER,
    source TEXT NOT NULL DEFAULT 'local_counter_provisional',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS identifier_registry (
    id_value TEXT PRIMARY KEY,
    id_kind TEXT NOT NULL,
    pp_id TEXT NOT NULL,
    temp_id TEXT,
    compiled_id TEXT,
    sha256 TEXT,
    source_system TEXT NOT NULL DEFAULT 'pipeline',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Journal:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        columns = {row[1] for row in self.conn.execute("PRAGMA table_info(assets)")}
        for col in ("approval_state", "place_code", "shoot_code", "pp_id", "clearance_status", "client_status", "ownership"):
            if col not in columns:
                self.conn.execute(f"ALTER TABLE assets ADD COLUMN {col} TEXT")
        if "cloud_ok" not in columns:
            self.conn.execute("ALTER TABLE assets ADD COLUMN cloud_ok INTEGER NOT NULL DEFAULT 0")
        loc_cols = {row[1] for row in self.conn.execute("PRAGMA table_info(locations)")}
        if "place_code" not in loc_cols:
            self.conn.execute("ALTER TABLE locations ADD COLUMN place_code TEXT")
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_assets_pp_id ON assets(pp_id) WHERE pp_id IS NOT NULL")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def execute(self, sql: str, params: tuple = ()):
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    @contextmanager
    def transaction(self):
        self.conn.execute("BEGIN")
        try:
            yield self.conn
        except Exception:
            self.conn.rollback()
            raise
        else:
            self.conn.commit()

    def query(self, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
        return list(self.conn.execute(sql, params))

    def taken_uniques(self) -> set[str]:
        rows = self.query("SELECT temp_id FROM assets")
        found = set()
        for row in rows:
            temp_id = row["temp_id"]
            if len(temp_id) >= 5:
                found.add(temp_id[1:5])
        return found

    def subfolder_code(self, folder: str, allocator) -> str:
        row = self.conn.execute("SELECT code FROM subfolders WHERE path = ?", (folder,)).fetchone()
        if row:
            return row["code"]
        used = {item["code"] for item in self.query("SELECT code FROM subfolders")}
        code = allocator(used)
        self.execute("INSERT INTO subfolders(path, code) VALUES (?, ?)", (folder, code))
        return code

    def next_sequence(self, subfolder: str) -> int:
        asset_max = self.conn.execute(
            "SELECT COALESCE(MAX(sequence), 0) FROM assets WHERE subfolder = ?",
            (subfolder,),
        ).fetchone()[0]
        dup_max = self.conn.execute(
            "SELECT COALESCE(MAX(sequence), 0) FROM duplicates WHERE subfolder = ?",
            (subfolder,),
        ).fetchone()[0]
        return int(max(asset_max, dup_max)) + 1

    def asset_by_sha(self, sha256: str):
        return self.conn.execute("SELECT * FROM assets WHERE sha256 = ?", (sha256,)).fetchone()

    def insert_asset(self, row: dict) -> None:
        unknown = set(row) - set(ASSET_COLUMNS)
        if unknown:
            raise ValueError(f"unknown asset column: {sorted(unknown)[0]}")
        cols = ", ".join(ASSET_COLUMNS)
        placeholders = ", ".join("?" for _ in ASSET_COLUMNS)
        self.execute(
            f"INSERT INTO assets({cols}) VALUES ({placeholders})",
            tuple(
                (row.get(name) or "INGESTED") if name == "workflow_state"
                else (0 if row.get(name) is None else row.get(name)) if name == "cloud_ok"
                else row.get(name)
                for name in ASSET_COLUMNS
            ),
        )

    def update_asset(self, temp_id: str, **fields) -> None:
        for name, value in fields.items():
            statement = ASSET_UPDATES.get(name)
            if statement is None:
                raise ValueError(f"unknown asset column: {name}")
            self.execute(statement, (value, temp_id))

    def add_history(self, temp_id: str, original_name: str, stored_name: str | None) -> None:
        self.execute(
            "INSERT INTO filename_history(temp_id, original_name, stored_name) VALUES (?, ?, ?)",
            (temp_id, original_name, stored_name),
        )

    def add_duplicate(self, row: dict) -> None:
        self.execute(
            """
            INSERT INTO duplicates(
                sha256, canonical_temp_id, original_name, original_path, subfolder, sequence, duplicate_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row.get("sha256"),
                row.get("canonical_temp_id"),
                row.get("original_name"),
                row.get("original_path"),
                row.get("subfolder"),
                row.get("sequence"),
                row.get("duplicate_path"),
            ),
        )

    def add_keyframe(self, row: dict) -> None:
        self.execute(
            """
            INSERT OR REPLACE INTO keyframes(
                keyframe_id, parent_temp_id, label, timestamp_s, path, stem, extract_status
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row.get("keyframe_id"),
                row.get("parent_temp_id"),
                row.get("label"),
                row.get("timestamp_s"),
                row.get("path"),
                row.get("stem"),
                row.get("extract_status"),
            ),
        )

    def upsert_tag_definition(self, tag: dict) -> None:
        self.execute(
            """
            INSERT INTO tag_definitions(name, locked, source, characteristics_json, saved)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                locked = excluded.locked,
                source = excluded.source,
                characteristics_json = excluded.characteristics_json,
                saved = excluded.saved
            """,
            (
                tag["name"],
                1 if tag.get("locked") else 0,
                tag.get("source") or "preset",
                json.dumps(tag.get("characteristics") or {}),
                1 if tag.get("saved", True) else 0,
            ),
        )

    def tag_catalog(self) -> list[dict]:
        rows = self.query("SELECT * FROM tag_definitions WHERE saved = 1")
        return [
            {
                "name": row["name"],
                "locked": bool(row["locked"]),
                "source": row["source"],
                "characteristics": json.loads(row["characteristics_json"]),
            }
            for row in rows
        ]

    def assign_tag(self, temp_id: str, tag_name: str, source: str) -> None:
        self.execute(
            """
            INSERT INTO tag_assignments(temp_id, tag_name, source) VALUES (?, ?, ?)
            ON CONFLICT(temp_id, tag_name) DO UPDATE SET source = excluded.source
            """,
            (temp_id, tag_name, source),
        )

    def tags_for(self, temp_id: str) -> list[str]:
        rows = self.query(
            "SELECT tag_name FROM tag_assignments WHERE temp_id = ? ORDER BY tag_name",
            (temp_id,),
        )
        return [row["tag_name"] for row in rows]

    def set_override(self, temp_id: str, tag_name: str, measured: str, display: str, reason: str) -> None:
        self.execute(
            """
            INSERT INTO tag_overrides(temp_id, tag_name, measured_value, display_value, reason)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(temp_id, tag_name) DO UPDATE SET
                measured_value = excluded.measured_value,
                display_value = excluded.display_value,
                reason = excluded.reason
            """,
            (temp_id, tag_name, measured, display, reason),
        )

    def override_for(self, temp_id: str, tag_name: str):
        return self.conn.execute(
            "SELECT * FROM tag_overrides WHERE temp_id = ? AND tag_name = ?",
            (temp_id, tag_name),
        ).fetchone()

    def add_proposal(self, name: str, characteristics: dict) -> None:
        self.execute(
            """
            INSERT INTO tag_proposals(name, characteristics_json, saved) VALUES (?, ?, 0)
            ON CONFLICT(name) DO UPDATE SET characteristics_json = excluded.characteristics_json, saved = 0
            """,
            (name, json.dumps(characteristics)),
        )

    def add_pass(self, target_id: str, scope: str, stage: str, backend: str, payload: dict) -> None:
        self.execute(
            """
            INSERT INTO ai_passes(target_id, scope, stage, backend, payload_json)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(target_id, scope, stage) DO UPDATE SET
                backend = excluded.backend,
                payload_json = excluded.payload_json
            """,
            (target_id, scope, stage, backend, json.dumps(payload)),
        )

    def passes_for(self, target_id: str, scope: str | None = None) -> list[sqlite3.Row]:
        if scope is None:
            return self.query("SELECT * FROM ai_passes WHERE target_id = ? ORDER BY id", (target_id,))
        return self.query(
            "SELECT * FROM ai_passes WHERE target_id = ? AND scope = ? ORDER BY id",
            (target_id, scope),
        )

    def assets(self, kind: str | None = None) -> list[sqlite3.Row]:
        if kind is None:
            return self.query("SELECT * FROM assets ORDER BY temp_id")
        return self.query("SELECT * FROM assets WHERE media_kind = ? ORDER BY temp_id", (kind,))

    def keyframes(self, parent_temp_id: str | None = None) -> list[sqlite3.Row]:
        if parent_temp_id is None:
            return self.query("SELECT * FROM keyframes ORDER BY keyframe_id")
        return self.query(
            "SELECT * FROM keyframes WHERE parent_temp_id = ? ORDER BY timestamp_s",
            (parent_temp_id,),
        )

    def register_identifier(
        self,
        id_value: str,
        id_kind: str,
        pp_id: str,
        *,
        temp_id: str | None = None,
        compiled_id: str | None = None,
        sha256: str | None = None,
        source_system: str = "pipeline",
        metadata: dict | None = None,
    ) -> None:
        if str(pp_id).startswith("TT"):
            from pipeline.air._v1_ids_loader import load_v1_ids
            if not load_v1_ids().validate_tt_id(str(pp_id)):
                raise ValueError(f"Invalid TT-ID: {pp_id!r}")
            checked_pp = str(pp_id)
        elif id_kind in {"location_id", "place_code", "temp_id", "shoot_code", "compiled_id", "copy_id", "keyframe_id"} and not str(pp_id).startswith("PP-"):
            checked_pp = str(pp_id).strip()
            if not checked_pp:
                raise ValueError(f"Empty crosswalk reference for {id_kind!r}")
        else:
            from pipeline.air.pp_ids import validate_pp_id
            checked_pp = validate_pp_id(pp_id)
        self.execute(
            """
            INSERT INTO identifier_registry(
                id_value, id_kind, pp_id, temp_id, compiled_id, sha256, source_system, metadata_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id_value) DO UPDATE SET
                pp_id = excluded.pp_id,
                temp_id = COALESCE(excluded.temp_id, identifier_registry.temp_id),
                compiled_id = COALESCE(excluded.compiled_id, identifier_registry.compiled_id),
                sha256 = COALESCE(excluded.sha256, identifier_registry.sha256),
                metadata_json = excluded.metadata_json
            """,
            (
                id_value,
                id_kind,
                checked_pp,
                temp_id,
                compiled_id,
                sha256,
                source_system,
                json.dumps(metadata or {}, sort_keys=True),
                _now_iso(),
            ),
        )

    def _max_registered_tt_seq(self) -> int:
        from pipeline.air._v1_ids_loader import load_v1_ids
        v1 = load_v1_ids()
        max_seen = 0
        for existing in self.conn.execute("SELECT id_value FROM identifier_registry WHERE id_kind = 'tt_id'"):
            m = v1.TT_ID_RE.fullmatch(str(existing["id_value"]))
            if m:
                max_seen = max(max_seen, v1.decode_tt_seq(m.group(1), m.group(2)))
        return max_seen

    def lease_tt_block(self, start: int, end: int, *, source: str = "sequence_block") -> None:
        """Install a strictly monotonic, non-overlapping pre-leased TT-ID range."""
        if start < 1 or end < start or end > 2_599_999:
            raise ValueError(f"Invalid TT sequence block: {start}..{end}")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute("SELECT next_val, block_end FROM local_counters WHERE scope = 'tt_seq'").fetchone()
            floor = self._max_registered_tt_seq()
            if row is not None:
                floor = max(floor, int(row["next_val"]) - 1)
                if row["block_end"] is not None:
                    floor = max(floor, int(row["block_end"]))
            if start <= floor:
                raise ValueError(f"TT sequence block {start}..{end} overlaps or precedes high-water {floor}.")
            self.conn.execute(
                "INSERT INTO local_counters(scope, next_val, block_end, source, updated_at) VALUES ('tt_seq', ?, ?, ?, ?) "
                "ON CONFLICT(scope) DO UPDATE SET next_val = excluded.next_val, block_end = excluded.block_end, source = excluded.source, updated_at = excluded.updated_at",
                (start, end, source, _now_iso()),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def allocate_tt_seq(self) -> tuple[int, str, str]:
        """Atomically allocate a monotonic TT sequence value (BEGIN IMMEDIATE).

        Returns (seq_val, sequence_source, status). Fail-closed if AIR_ID_SERVICE_URL is
        configured or if a leased block is exhausted. Any bounded leased block reports 'issued'.
        """
        import os
        if os.environ.get("AIR_ID_SERVICE_URL"):
            raise RuntimeError(
                "AIR_ID_SERVICE_URL is configured; online id_service HTTP client is not yet wired. "
                "Lease a local sync.sequence_block via lease_tt_block() or unset AIR_ID_SERVICE_URL for provisional local prep."
            )
        try:
            from airfile.restore_gate import require_successful_restore_test
        except ImportError:
            import sys
            airfile_dir = str(Path(__file__).resolve().parents[2] / "airfile")
            if airfile_dir not in sys.path:
                sys.path.insert(0, airfile_dir)
            from restore_gate import require_successful_restore_test
        require_successful_restore_test()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute(
                "SELECT next_val, block_end, source FROM local_counters WHERE scope = 'tt_seq'"
            ).fetchone()
            if row is None:
                seq_val = self._max_registered_tt_seq() + 1
                block_end = None
                source = "local_counter_provisional"
            else:
                seq_val = int(row["next_val"])
                block_end = int(row["block_end"]) if row["block_end"] is not None else None
                source = str(row["source"])
            if seq_val > 2_599_999:
                raise ValueError("TT-ID sequence exhausted (max 2,599,999)")
            if block_end is not None and seq_val > block_end:
                raise RuntimeError(f"Leased TT-ID sequence_block exhausted at {block_end}; lease a new range from id_service.")
            self.conn.execute(
                "INSERT INTO local_counters(scope, next_val, block_end, source, updated_at) VALUES ('tt_seq', ?, ?, ?, ?) "
                "ON CONFLICT(scope) DO UPDATE SET next_val = excluded.next_val, updated_at = excluded.updated_at",
                (seq_val + 1, block_end, source, _now_iso()),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        status = "issued" if block_end is not None else "provisional"
        return seq_val, source, status


    def tracking_ref_for(self, asset) -> str:
        """Preferred crosswalk reference: minted TT-ID, else pp_id, else raw temp_id (NO fabricated PP- prefix)."""
        temp_id = asset["temp_id"]
        row = self.conn.execute(
            "SELECT id_value FROM identifier_registry WHERE temp_id = ? AND id_kind = 'tt_id' ORDER BY created_at LIMIT 1",
            (temp_id,),
        ).fetchone()
        if row and row["id_value"]:
            return str(row["id_value"])
        keys = asset.keys() if hasattr(asset, "keys") else ()
        if "pp_id" in keys and asset["pp_id"]:
            return str(asset["pp_id"])
        return str(temp_id)


    def identifiers(self, id_kind: str | None = None) -> list[dict]:
        if id_kind:
            rows = self.query(
                "SELECT * FROM identifier_registry WHERE id_kind = ? ORDER BY created_at, id_value",
                (id_kind,),
            )
        else:
            rows = self.query("SELECT * FROM identifier_registry ORDER BY created_at, id_value")
        return [dict(row) for row in rows]

    def export_identifier_repository(self, root: Path, *, mirror_path: Path | None = None) -> Path:
        from pipeline.air.pp_ids import write_identifier_repository

        return write_identifier_repository(self.identifiers(), root / "exports" / "identifier-repository.json", mirror_path=mirror_path)

    def record_publication(self, record: dict) -> None:
        self.execute(
            """
            INSERT INTO publication_records(
                pub_id, copy_id, temp_id, compiled_id, provider, bucket, endpoint,
                object_key, sha256, remote_sha256, etag, byte_size, manifest_hash,
                reviewer, rights_scope, environment, verified, verified_at,
                release_revision, status, error, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(pub_id) DO UPDATE SET
                remote_sha256 = excluded.remote_sha256,
                etag = excluded.etag,
                verified = excluded.verified,
                verified_at = excluded.verified_at,
                status = excluded.status,
                error = excluded.error
            """,
            (
                record["pub_id"],
                record["copy_id"],
                record["temp_id"],
                record["compiled_id"],
                record["provider"],
                record["bucket"],
                record.get("endpoint"),
                record["object_key"],
                record["sha256"],
                record.get("remote_sha256"),
                record.get("etag"),
                int(record.get("byte_size") or 0),
                record.get("manifest_hash"),
                record.get("reviewer"),
                record.get("rights_scope"),
                record.get("environment") or "pilot",
                int(record.get("verified") or 0),
                record.get("verified_at"),
                record.get("release_revision"),
                record["status"],
                record.get("error"),
                record.get("created_at") or _now_iso(),
            ),
        )

    def publications(self) -> list[dict]:
        rows = self.query("SELECT * FROM publication_records ORDER BY created_at, pub_id")
        return [dict(row) for row in rows]
