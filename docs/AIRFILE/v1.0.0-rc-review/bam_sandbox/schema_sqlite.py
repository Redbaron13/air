"""
SQLite mirror of `22 Identifier Database Design.sql` (v0.8) + v0.9 proposed tables.

Because SQLite lacks Postgres schemas (`ids.`, `biz.`, `opra.`, `expired.`, `sync.`),
we use table prefixes (`ids_`, `biz_`, `opra_`, `expired_`, `sync_`) and record every
translation gap encountered (this directly tests the spec's claim:
"The same core tables can be mirrored in local SQLite.").
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SQLITE_MIRROR_GAPS = [
    "No schemas in SQLite: requires either table prefixes (ids_*) or 5 separate ATTACHed DB files (breaks cross-schema FKs!).",
    "No GENERATED ALWAYS AS IDENTITY: mapped to INTEGER PRIMARY KEY AUTOINCREMENT.",
    "No PostgreSQL regex operator (~): SQLite requires GLOB/custom Python REGEXP function (not persisted across raw sqlite3 CLI opens!).",
    "No timestamptz type: stored as ISO-8601 UTC TEXT; timezone/DST arithmetic lost at SQL layer.",
    "No partial unique index without careful syntax; SQLite supports WHERE clauses on CREATE UNIQUE INDEX, so id_format_one_active works.",
    "No PostgreSQL roles/GRANTs: SQLite cannot enforce id_service / opra_reader / myra_owner DB-level RBAC!",
    "No EXCLUDE USING gist (range overlap constraint): sync_sequence_block overlap relies on trigger (non-serializable under concurrency).",
    "No NULLS NOT DISTINCT in SQLite: UNIQUE(seq, frame_no, clip_no, rendition) silently allows duplicate NULL rows (same bug as PG default!).",
    "No jsonb / structural validation on audit_log before_json/after_json.",
    "No pg_dump logical parity: SQLite uses .backup / file copy with WAL checkpointing.",
]

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS ids_id_format (
    format_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    family          TEXT NOT NULL,
    format_version  TEXT NOT NULL,
    pattern_regex   TEXT NOT NULL,
    description     TEXT,
    status          TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','active','retired','expired')),
    effective_from  TEXT,
    retired_at      TEXT,
    approved_by     TEXT,
    UNIQUE (family, format_version)
);
CREATE UNIQUE INDEX IF NOT EXISTS id_format_one_active ON ids_id_format (family) WHERE status = 'active';

CREATE TABLE IF NOT EXISTS ids_counter (
    counter_name    TEXT PRIMARY KEY,
    family          TEXT NOT NULL,
    next_value      INTEGER NOT NULL DEFAULT 1 CHECK (next_value >= 1),
    max_value       INTEGER,
    warn_at_pct     INTEGER NOT NULL DEFAULT 80,
    training        INTEGER NOT NULL DEFAULT 0 CHECK (training IN (0,1)),
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ids_content (
    sha256          TEXT PRIMARY KEY CHECK (length(sha256) = 64),
    bytes           INTEGER CHECK (bytes >= 0),
    mime_type       TEXT,
    first_seen_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ids_intake (
    intake_tag      TEXT PRIMARY KEY,
    sha256          TEXT REFERENCES ids_content(sha256),
    source_path     TEXT NOT NULL,
    source_system   TEXT,
    device_id       TEXT,
    received_at     TEXT NOT NULL,
    duplicate_of    TEXT REFERENCES ids_content(sha256)
);

CREATE TABLE IF NOT EXISTS ids_file_location (
    location_row    INTEGER PRIMARY KEY AUTOINCREMENT,
    sha256          TEXT NOT NULL REFERENCES ids_content(sha256),
    storage         TEXT NOT NULL,
    path            TEXT NOT NULL,
    device_id       TEXT,
    verified_at     TEXT,
    status          TEXT NOT NULL DEFAULT 'present' CHECK (status IN ('present','missing','retired')),
    UNIQUE (storage, path)
);

CREATE TABLE IF NOT EXISTS ids_identifier (
    id_uid          TEXT PRIMARY KEY,
    id_value        TEXT NOT NULL,
    id_norm         TEXT NOT NULL,
    family          TEXT NOT NULL,
    format_id       INTEGER NOT NULL REFERENCES ids_id_format(format_id),
    sha256          TEXT REFERENCES ids_content(sha256),
    status          TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('provisional','active','retired','expired','void')),
    minted_by       TEXT NOT NULL,
    minted_at       TEXT NOT NULL,
    device_id       TEXT,
    request_id      TEXT NOT NULL UNIQUE,
    retired_at      TEXT,
    retired_reason  TEXT,
    UNIQUE (family, id_norm)
);
CREATE INDEX IF NOT EXISTS identifier_sha_idx ON ids_identifier (sha256);

CREATE TABLE IF NOT EXISTS ids_alias (
    alias_uid       TEXT PRIMARY KEY,
    alias_value     TEXT NOT NULL,
    alias_norm      TEXT NOT NULL,
    alias_family    TEXT NOT NULL,
    target_uid      TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    relation        TEXT NOT NULL DEFAULT 'alias_of',
    created_at      TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','retired')),
    UNIQUE (alias_family, alias_norm, target_uid)
);

CREATE TABLE IF NOT EXISTS ids_link (
    link_uid        TEXT PRIMARY KEY,
    from_uid        TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    to_uid          TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    rel             TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    created_by      TEXT NOT NULL,
    CHECK (from_uid <> to_uid)
);

CREATE TABLE IF NOT EXISTS ids_website_ppid (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    project         TEXT NOT NULL,
    loc_code        TEXT NOT NULL,
    shoot_code      TEXT NOT NULL,
    role            TEXT NOT NULL CHECK (role IN ('V','S','P','M','B','A','T','E')),
    seq             INTEGER NOT NULL CHECK (seq BETWEEN 1 AND 9999),
    frame_no        INTEGER CHECK (frame_no BETWEEN 1 AND 99),
    clip_no         INTEGER CHECK (clip_no BETWEEN 1 AND 99),
    rendition       TEXT,
    parent_uid      TEXT REFERENCES ids_identifier(id_uid),
    variant_of_uid  TEXT REFERENCES ids_identifier(id_uid),
    qc_status       TEXT NOT NULL DEFAULT 'not-checked' CHECK (qc_status IN ('pass','review','fail','not-checked')),
    privacy_flags   TEXT,
    kevin_approved  INTEGER NOT NULL DEFAULT 0 CHECK (kevin_approved IN (0,1)),
    r2_key          TEXT,
    live_on_site    INTEGER NOT NULL DEFAULT 0 CHECK (live_on_site IN (0,1)),
    CHECK (frame_no IS NULL OR clip_no IS NULL),
    -- Faithfully reproduces v0.8 SQL bug (NULLs treated as distinct!)
    UNIQUE (seq, frame_no, clip_no, rendition)
);

CREATE TABLE IF NOT EXISTS ids_site_slot (
    slot_id         TEXT PRIMARY KEY,
    page            TEXT,
    section         TEXT,
    status          TEXT
);

CREATE TABLE IF NOT EXISTS ids_site_slot_assignment (
    slot_id         TEXT NOT NULL REFERENCES ids_site_slot(slot_id),
    position        INTEGER NOT NULL DEFAULT 1,
    ppid_uid        TEXT NOT NULL REFERENCES ids_website_ppid(id_uid),
    assigned_at     TEXT NOT NULL,
    assigned_by     TEXT NOT NULL,
    PRIMARY KEY (slot_id, position)
);

-- v0.9 additions (spec 9.3)
CREATE TABLE IF NOT EXISTS ids_pipeline_version (
    semver          TEXT PRIMARY KEY,
    change_type     TEXT NOT NULL CHECK (change_type IN ('first','major','minor','patch')),
    version_id      TEXT NOT NULL UNIQUE,
    middle_char     TEXT NOT NULL,
    assigned_at     TEXT NOT NULL,
    assigned_by     TEXT NOT NULL,
    note            TEXT
);

CREATE TABLE IF NOT EXISTS ids_tt_item (
    id_uid                TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    first_run_id          TEXT,
    pipeline_stage        TEXT,
    seq_val               INTEGER,
    seq_letter            TEXT,
    version_id            TEXT REFERENCES ids_pipeline_version(version_id),
    check_char            TEXT,
    random_part           TEXT,
    family_root_uid       TEXT REFERENCES ids_identifier(id_uid),
    relation_label        TEXT,
    relation_status       TEXT NOT NULL DEFAULT 'none'
                          CHECK (relation_status IN ('none','possible-relative','confirmed')),
    relation_confirmed_by TEXT,
    relation_confirmed_at TEXT
);

CREATE TABLE IF NOT EXISTS ids_tmp_id (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    batch           TEXT NOT NULL,
    position        TEXT NOT NULL,
    training        INTEGER NOT NULL DEFAULT 0,
    promoted_to     TEXT REFERENCES ids_identifier(id_uid)
);

CREATE TABLE IF NOT EXISTS ids_webid (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    job_uid         TEXT REFERENCES ids_identifier(id_uid),
    finished_at     TEXT
);

CREATE TABLE IF NOT EXISTS ids_derivative (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    parent_uid      TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    rendition       TEXT NOT NULL,
    width_px        INTEGER,
    height_px       INTEGER
);

CREATE TABLE IF NOT EXISTS ids_ivid (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    webid_uid       TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    iv_code         TEXT NOT NULL,
    timestamp_ms    INTEGER,
    frame_number    INTEGER,
    UNIQUE (webid_uid, iv_code)
);

CREATE TABLE IF NOT EXISTS ids_job (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    job_id          TEXT NOT NULL UNIQUE,
    client          TEXT,
    status          TEXT
);

CREATE TABLE IF NOT EXISTS ids_delivery_set (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    job_uid         TEXT NOT NULL REFERENCES ids_job(id_uid),
    delivery_no     INTEGER NOT NULL CHECK (delivery_no >= 1),
    delivered_at    TEXT,
    UNIQUE (job_uid, delivery_no)
);

-- v0.9 client & client_delivery tables (spec 9.3)
CREATE TABLE IF NOT EXISTS ids_client (
    client_code     TEXT PRIMARY KEY,
    client_name     TEXT NOT NULL,
    intake_date     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ids_client_delivery (
    delivery_uid    TEXT PRIMARY KEY,
    client_code     TEXT NOT NULL REFERENCES ids_client(client_code),
    client_deliv_id TEXT NOT NULL,
    seq             INTEGER NOT NULL,
    set_id          TEXT,
    job_code        TEXT,
    delivery_set_id TEXT REFERENCES ids_delivery_set(id_uid),
    link_expiry     TEXT,
    originals_flag  INTEGER NOT NULL DEFAULT 0 CHECK (originals_flag IN (0,1))
);

CREATE TABLE IF NOT EXISTS ids_checkout (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    job_uid         TEXT REFERENCES ids_job(id_uid),
    checked_out_at  TEXT NOT NULL,
    checked_in_at   TEXT,
    state           TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','returned','stale'))
);

CREATE TABLE IF NOT EXISTS ids_archive (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    year            INTEGER NOT NULL,
    scope           TEXT,
    sealed_at       TEXT
);

CREATE TABLE IF NOT EXISTS ids_place (
    loc_code            TEXT PRIMARY KEY,
    loc_code_original   TEXT,
    label_private       TEXT,
    town_public         TEXT,
    center_lat          REAL,
    center_lon          REAL,
    radius_m            INTEGER NOT NULL DEFAULT 150,
    cluster_id          TEXT,
    status              TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','merged','retired')),
    merged_into         TEXT REFERENCES ids_place(loc_code)
);

CREATE TABLE IF NOT EXISTS ids_shoot (
    shoot_code      TEXT NOT NULL,
    loc_code        TEXT NOT NULL REFERENCES ids_place(loc_code),
    capture_date    TEXT,
    project         TEXT,
    PRIMARY KEY (shoot_code, loc_code)
);

CREATE TABLE IF NOT EXISTS ids_review_queue (
    review_uid      TEXT PRIMARY KEY,
    subject_uid     TEXT REFERENCES ids_identifier(id_uid),
    intake_tag      TEXT REFERENCES ids_intake(intake_tag),
    reason          TEXT NOT NULL,
    state           TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','approved','rejected','held')),
    opened_at       TEXT NOT NULL,
    decided_by      TEXT,
    decided_at      TEXT
);

CREATE TABLE IF NOT EXISTS ids_audit_log (
    audit_seq       INTEGER PRIMARY KEY AUTOINCREMENT,
    at              TEXT NOT NULL,
    actor           TEXT NOT NULL,
    action          TEXT NOT NULL,
    target_uid      TEXT,
    before_json     TEXT,
    after_json      TEXT,
    prev_hash       TEXT,
    row_hash        TEXT
);

CREATE TABLE IF NOT EXISTS sync_device (
    device_id           TEXT PRIMARY KEY,
    label               TEXT,
    platform            TEXT CHECK (platform IN ('mac','windows','linux','nas','server')),
    may_mint_offline    INTEGER NOT NULL DEFAULT 0,
    registered_at       TEXT NOT NULL,
    last_seen_at        TEXT
);

CREATE TABLE IF NOT EXISTS sync_sequence_block (
    block_uid       TEXT PRIMARY KEY,
    counter_name    TEXT NOT NULL REFERENCES ids_counter(counter_name),
    device_id       TEXT NOT NULL REFERENCES sync_device(device_id),
    range_start     INTEGER NOT NULL,
    range_end       INTEGER NOT NULL,
    next_value      INTEGER NOT NULL,
    state           TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','exhausted','returned')),
    leased_at       TEXT NOT NULL,
    CHECK (range_start <= range_end),
    CHECK (next_value BETWEEN range_start AND range_end + 1)
);

CREATE TABLE IF NOT EXISTS sync_change_log (
    change_id       TEXT PRIMARY KEY,
    device_id       TEXT NOT NULL,
    device_seq      INTEGER NOT NULL,
    entity          TEXT NOT NULL,
    operation       TEXT NOT NULL CHECK (operation IN ('insert','update','retire','link','alias')),
    payload         TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    UNIQUE (device_id, device_seq)
);

CREATE TABLE IF NOT EXISTS sync_applied_change (
    change_id       TEXT PRIMARY KEY REFERENCES sync_change_log(change_id),
    applied_at      TEXT NOT NULL,
    result          TEXT NOT NULL CHECK (result IN ('applied','duplicate','conflict','rejected')),
    detail          TEXT
);

-- Append-only / no-delete triggers (matching v0.8 SQL exactly — note UPDATE NOT blocked on link/identifier!)
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON ids_audit_log
BEGIN
    SELECT RAISE(ABORT, 'append-only table: UPDATE not allowed');
END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON ids_audit_log
BEGIN
    SELECT RAISE(ABORT, 'append-only table: DELETE not allowed');
END;
CREATE TRIGGER IF NOT EXISTS link_no_delete BEFORE DELETE ON ids_link
BEGIN
    SELECT RAISE(ABORT, 'append-only table: DELETE not allowed');
END;
CREATE TRIGGER IF NOT EXISTS identifier_no_delete BEFORE DELETE ON ids_identifier
BEGIN
    SELECT RAISE(ABORT, 'append-only table: DELETE not allowed');
END;

CREATE TRIGGER IF NOT EXISTS block_no_overlap_ins BEFORE INSERT ON sync_sequence_block
WHEN EXISTS (
    SELECT 1 FROM sync_sequence_block b
    WHERE b.counter_name = NEW.counter_name
      AND b.block_uid <> NEW.block_uid
      AND NEW.range_start <= b.range_end
      AND b.range_start <= NEW.range_end
)
BEGIN
    SELECT RAISE(ABORT, 'sequence block overlaps an existing block');
END;

CREATE VIEW IF NOT EXISTS ids_lookup AS
    SELECT id_norm AS key, family, id_value AS matched_value, id_uid AS target_uid, status, 'current' AS match_kind
    FROM ids_identifier
    UNION ALL
    SELECT alias_norm, alias_family, alias_value, target_uid, 'active', 'alias'
    FROM ids_alias;
"""


def init_db(db_path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    return conn
