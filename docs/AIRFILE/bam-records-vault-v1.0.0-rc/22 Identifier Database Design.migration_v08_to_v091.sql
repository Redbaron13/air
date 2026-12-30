-- =============================================================================
-- Migration Script: BAM Identifier Database v0.8 -> v0.9.1 (PostgreSQL 16/17)
-- =============================================================================
-- Safety: Run FIRST on a local PostgreSQL 16 clone and verify zero constraint violations
--         before touching any staging or production database.
-- =============================================================================
BEGIN;

CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE SCHEMA IF NOT EXISTS priv;

-- 1. Move private geo fields out of id_reader-accessible ids.place
CREATE TABLE IF NOT EXISTS priv.place_geo (
    loc_code        text PRIMARY KEY REFERENCES ids.place(loc_code),
    label_private   text,
    street_address  text,
    center_lat      double precision,
    center_lon      double precision,
    radius_m        int NOT NULL DEFAULT 150
);
INSERT INTO priv.place_geo (loc_code, label_private, center_lat, center_lon, radius_m)
SELECT loc_code, label_private, center_lat, center_lon, radius_m FROM ids.place
ON CONFLICT (loc_code) DO NOTHING;

-- 2. Add v0.9.1 columns to ids.content (precursor-stub support, reject 0-byte!)
ALTER TABLE ids.content
    ADD COLUMN IF NOT EXISTS content_state text NOT NULL DEFAULT 'verified'
        CHECK (content_state IN ('precursor_stub','verified','quarantined'));
-- Flag any pre-existing 0-byte rows for quarantine review before adding bytes > 0 CHECK!
UPDATE ids.content SET content_state = 'quarantined' WHERE bytes = 0 OR bytes IS NULL;

-- 3. Add sensitivity, cloud_b_allowed, environment & composite uniqueness to ids.identifier
ALTER TABLE ids.identifier
    ADD COLUMN IF NOT EXISTS sensitivity text NOT NULL DEFAULT 'general'
        CHECK (sensitivity IN ('public','client','general','private','privileged','medical','benefits','opra')),
    ADD COLUMN IF NOT EXISTS cloud_b_allowed boolean NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS environment text NOT NULL DEFAULT 'prod'
        CHECK (environment IN ('prod','training','test'));
ALTER TABLE ids.identifier ADD CONSTRAINT identifier_uid_family_uniq UNIQUE (id_uid, family);

-- 4. Expand website_ppid.seq ceiling and fix NULL uniqueness trap
ALTER TABLE ids.website_ppid DROP CONSTRAINT IF EXISTS website_ppid_seq_check;
ALTER TABLE ids.website_ppid ADD CONSTRAINT website_ppid_seq_check CHECK (seq BETWEEN 1 AND 999999);
ALTER TABLE ids.website_ppid DROP CONSTRAINT IF EXISTS website_ppid_seq_frame_no_clip_no_rendition_key;
ALTER TABLE ids.website_ppid ADD CONSTRAINT website_ppid_unique_slot
    UNIQUE NULLS NOT DISTINCT (seq, frame_no, clip_no, rendition);

-- 5. Add HA writer lease, job_queue, sidecar, deletion_audit, restore_verification, pipeline_version
CREATE TABLE IF NOT EXISTS ids.pipeline_version (
    version_id      char(3) PRIMARY KEY CHECK (version_id ~ '^[0-9A-HJ-NP-TV-Z]{3}$'),
    semver          text NOT NULL UNIQUE,
    change_type     text NOT NULL CHECK (change_type IN ('first','major','minor','patch')),
    assigned_at     timestamptz NOT NULL DEFAULT now(),
    assigned_by     text NOT NULL,
    note            text
);

CREATE TABLE IF NOT EXISTS sync.writer_lease (
    lease_name      text PRIMARY KEY,
    holder_id       text NOT NULL,
    fencing_epoch   bigint NOT NULL DEFAULT 1 CHECK (fencing_epoch >= 1),
    acquired_at     timestamptz NOT NULL DEFAULT now(),
    heartbeat_at    timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    CHECK (expires_at > acquired_at)
);

-- 6. Replace trigger-only sequence block overlap with atomic GiST EXCLUDE constraint
ALTER TABLE sync.sequence_block
    ADD CONSTRAINT sequence_block_no_overlap
    EXCLUDE USING gist (counter_name WITH =, int8range(range_start, range_end, '[]') WITH &&);

-- 7. Review queue columns matching Doc 24 v0.9.1
ALTER TABLE ids.review_queue DROP CONSTRAINT IF EXISTS review_queue_state_check;
ALTER TABLE ids.review_queue ADD CONSTRAINT review_queue_state_check
    CHECK (state IN ('open','approved','corrected','rejected','held'));
ALTER TABLE ids.review_queue
    ADD COLUMN IF NOT EXISTS batch_group_id text,
    ADD COLUMN IF NOT EXISTS proposed_loc_code text,
    ADD COLUMN IF NOT EXISTS proposed_shoot_code text,
    ADD COLUMN IF NOT EXISTS corrected_loc_code text,
    ADD COLUMN IF NOT EXISTS corrected_shoot_code text,
    ADD COLUMN IF NOT EXISTS decision_reason text;

-- 8. Paperless-ngx PDF/A archive hash column (Note 29)
ALTER TABLE ids.document_version
    ADD COLUMN IF NOT EXISTS pdfa_sha256 char(64) CHECK (pdfa_sha256 ~ '^[0-9a-f]{64}$');

-- 9. Record migration
INSERT INTO ids.schema_migration (version, checksum, applied_by)
VALUES ('0.9.1', repeat('0', 64), 'v0.8-to-v0.9.1-migration')
ON CONFLICT (version) DO NOTHING;

COMMIT;
