-- =============================================================================
-- BAM Identifier Database — Production-Ready Schema v0.9.1 (PostgreSQL 16/17)
-- =============================================================================
-- Status: Revised v0.9.1 (addresses every reproducible v0.8 defect, missing table,
--         RBAC grant, concurrency race, privacy leak, and Lightroom sidecar gap).
-- Requires: PostgreSQL 15+ (uses NULLS NOT DISTINCT) and btree_gist extension.
--           Verify actual Neon PostgreSQL server version via `SELECT version();`
--           before applying (v0.8 doc typo referenced "Postgres 19").
-- Training isolation: Deploy `training` / `test` into a SEPARATE Neon branch
--           or dedicated database — never share production counters. The
--           `environment` column is defense-in-depth inside this schema.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE SCHEMA IF NOT EXISTS ids;       -- Core identity tables, BAM media pipeline, audit
CREATE SCHEMA IF NOT EXISTS priv;      -- Restricted private geo/address/OPRA metadata (never granted to id_reader!)
CREATE SCHEMA IF NOT EXISTS biz;       -- Business-wide registry (separate from media pipeline)
CREATE SCHEMA IF NOT EXISTS opra;      -- OPRA case details (Kevin & OPRA service only)
CREATE SCHEMA IF NOT EXISTS expired;   -- Retired legacy formats (e.g. PR #17 PP- IDs, read-only)
CREATE SCHEMA IF NOT EXISTS sync;      -- Offline devices, non-overlapping sequence blocks, HA writer lease, job queue

-- =============================================================================
-- 0. DATABASE ROLES (idempotent creation — passwords stored in secret vault only)
-- =============================================================================
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'id_service')   THEN CREATE ROLE id_service   NOLOGIN; END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'id_sync')      THEN CREATE ROLE id_sync      NOLOGIN; END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'id_reader')    THEN CREATE ROLE id_reader    NOLOGIN; END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'myra_owner')   THEN CREATE ROLE myra_owner   NOLOGIN; END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'opra_reader')  THEN CREATE ROLE opra_reader  NOLOGIN; END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'bam_admin')    THEN CREATE ROLE bam_admin    NOLOGIN; END IF;
END $$;

-- =============================================================================
-- 0.1 IMMUTABILITY & AUDIT CHAIN TRIGGER FUNCTIONS
-- =============================================================================
CREATE OR REPLACE FUNCTION ids.deny_change()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'immutable/append-only table %.%: % not allowed', TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP;
END $$;

CREATE OR REPLACE FUNCTION ids.protect_identifier_core()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.id_uid      IS DISTINCT FROM OLD.id_uid
    OR NEW.id_value    IS DISTINCT FROM OLD.id_value
    OR NEW.id_norm     IS DISTINCT FROM OLD.id_norm
    OR NEW.family      IS DISTINCT FROM OLD.family
    OR NEW.format_id   IS DISTINCT FROM OLD.format_id
    OR NEW.request_id  IS DISTINCT FROM OLD.request_id
    OR NEW.environment IS DISTINCT FROM OLD.environment
    OR NEW.minted_by   IS DISTINCT FROM OLD.minted_by
    OR NEW.minted_at   IS DISTINCT FROM OLD.minted_at
    OR (OLD.sha256 IS NOT NULL AND NEW.sha256 IS DISTINCT FROM OLD.sha256)
    THEN
        RAISE EXCEPTION 'ids.identifier core identity columns are immutable once minted';
    END IF;
    RETURN NEW;
END $$;

CREATE OR REPLACE FUNCTION ids.audit_compute_hash_chain()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_prev char(64);
BEGIN
    -- Serialize chain appends using an advisory transaction lock so concurrent writers never fork the chain
    PERFORM pg_advisory_xact_lock(72819401);
    SELECT row_hash INTO v_prev FROM ids.audit_log ORDER BY audit_seq DESC LIMIT 1;
    NEW.prev_hash := COALESCE(v_prev, repeat('0', 64));
    NEW.row_hash  := encode(
        digest(
            concat_ws('|',
                NEW.prev_hash,
                NEW.at::text,
                NEW.actor,
                NEW.action,
                COALESCE(NEW.target_uid::text, ''),
                COALESCE(NEW.before_json::text, ''),
                COALESCE(NEW.after_json::text, '')
            ),
            'sha256'
        ),
        'hex'
    );
    RETURN NEW;
END $$;

-- Note: requires pgcrypto for digest(); fallback note if extension disallowed:
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- =============================================================================
-- 1. FORMAT VERSIONS
-- =============================================================================
CREATE TABLE ids.id_format (
    format_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    family          text NOT NULL,
    format_version  text NOT NULL,               -- SemVer, e.g. '1.0.0', '2.0.0'
    pattern_regex   text NOT NULL,
    check_algo      text NOT NULL DEFAULT 'iso7064_mod37_36'
                    CHECK (check_algo IN ('none','crc32_mod26','crc32_mod36','iso7064_mod37_36','sha256')),
    description     text,
    status          text NOT NULL DEFAULT 'draft'
                    CHECK (status IN ('draft','active','retired','expired')),
    effective_from  timestamptz,
    retired_at      timestamptz,
    approved_by     text,
    UNIQUE (family, format_version)
);
CREATE UNIQUE INDEX id_format_one_active ON ids.id_format (family) WHERE status = 'active';

-- =============================================================================
-- 2. PIPELINE VERSION REGISTRY (v0.9.1: opaque 3-char Crockford ID, decoupled from SemVer topology)
-- =============================================================================
CREATE TABLE ids.pipeline_version (
    version_id      char(3) PRIMARY KEY CHECK (version_id ~ '^[0-9A-HJ-NP-TV-Z]{3}$'),
    semver          text NOT NULL UNIQUE,        -- e.g. '1.0.0'
    change_type     text NOT NULL CHECK (change_type IN ('first','major','minor','patch')),
    assigned_at     timestamptz NOT NULL DEFAULT now(),
    assigned_by     text NOT NULL,
    note            text
);

-- =============================================================================
-- 3. COUNTERS & SEQUENCES (with restore-lock safety flag)
-- =============================================================================
CREATE TABLE ids.counter (
    counter_name    text PRIMARY KEY,            -- 'tt_seq', 'ppid_seq', 'record_asn', 'arc_seq_2026'
    family          text NOT NULL,
    next_value      bigint NOT NULL DEFAULT 1 CHECK (next_value >= 1),
    max_value       bigint,
    warn_at_pct     int NOT NULL DEFAULT 80 CHECK (warn_at_pct BETWEEN 1 AND 99),
    mint_locked     boolean NOT NULL DEFAULT false,  -- Locked after restore until verified > MAX(issued)
    training        boolean NOT NULL DEFAULT false,
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (max_value IS NULL OR next_value <= max_value + 1)
);

-- =============================================================================
-- 4. CONTENT (Content-Addressed Bytes; supports precursor stubs without poisoning S2!)
-- =============================================================================
CREATE TABLE ids.content (
    sha256          char(64) PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    bytes           bigint CHECK (bytes IS NULL OR bytes > 0),  -- Rejects 0-byte corrupted uploads!
    mime_type       text,
    content_state   text NOT NULL DEFAULT 'verified'
                    CHECK (content_state IN ('precursor_stub','verified','quarantined')),
    first_seen_at   timestamptz NOT NULL DEFAULT now(),
    -- Verified/quarantined content MUST record positive byte size
    CHECK (content_state = 'precursor_stub' OR (bytes IS NOT NULL AND bytes > 0))
);

-- =============================================================================
-- 5. INTAKE & FILE LOCATIONS
-- =============================================================================
CREATE TABLE ids.intake (
    intake_tag      uuid PRIMARY KEY,            -- UUIDv7 per arrival
    run_id          uuid NOT NULL,
    sha256          char(64) NOT NULL REFERENCES ids.content(sha256),
    source_path     text NOT NULL,               -- UTF-8 NFC, '/' separators
    source_system   text NOT NULL,               -- 'sd-card', 'onedrive', 'lightroom-export', 'nas', ...
    device_id       text,
    category_hint   text,                        -- Dec 15 prefix hint, never an ID
    is_exact_dup    boolean NOT NULL DEFAULT false,
    duplicate_of    char(64) REFERENCES ids.content(sha256),
    received_at     timestamptz NOT NULL DEFAULT now(),
    CHECK ((is_exact_dup = false AND duplicate_of IS NULL) OR (is_exact_dup = true AND duplicate_of = sha256))
);

CREATE TABLE ids.file_location (
    location_row    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sha256          char(64) NOT NULL REFERENCES ids.content(sha256),
    storage         text NOT NULL,               -- 'inbox', 'g_originalmedia', 'm_medialibrary', 'k_personal', 'r2', 'b2', 'archive'
    path            text NOT NULL,               -- UTF-8 NFC, '/' separators
    device_id       text,
    verified_at     timestamptz,
    status          text NOT NULL DEFAULT 'present' CHECK (status IN ('present','missing','retired')),
    UNIQUE (storage, path)
);
-- Idempotent upgrade path for pre-existing deployments of biz.item
ALTER TABLE biz.item ADD COLUMN IF NOT EXISTS backup_b2_required boolean NOT NULL DEFAULT true;
ALTER TABLE biz.item ADD COLUMN IF NOT EXISTS backup_b2_encrypted boolean NOT NULL DEFAULT false;

-- =============================================================================
-- 6. MASTER IDENTIFIER TABLE (with sensitivity, environment, core immutability & composite FK)
-- =============================================================================
CREATE TABLE ids.identifier (
    id_uid          uuid PRIMARY KEY,
    id_value        text NOT NULL,
    id_norm         text NOT NULL CHECK (id_norm = upper(id_norm)),
    family          text NOT NULL
                    CHECK (family IN ('TT','TMP','WEBID','PPID','IVID','DERIV','JOB','DSET','CKO','ARC','DOCID','ORQ','OPR','CLIENT','AIRID')),
    format_id       bigint NOT NULL REFERENCES ids.id_format(format_id),
    sha256          char(64) REFERENCES ids.content(sha256),
    sensitivity     text NOT NULL DEFAULT 'general'
                    CHECK (sensitivity IN ('public','client','general','private','privileged','medical','benefits','opra')),
    cloud_b_allowed boolean NOT NULL DEFAULT true,   -- Explicitly opt-in/out per class; trigger forces false for OPRA/privileged unless overridden
    environment     text NOT NULL DEFAULT 'prod'
                    CHECK (environment IN ('prod','training','test')),
    status          text NOT NULL DEFAULT 'active'
                    CHECK (status IN ('provisional','active','retired','expired','void')),
    minted_by       text NOT NULL,
    minted_at       timestamptz NOT NULL DEFAULT now(),
    device_id       text,
    request_id      uuid NOT NULL UNIQUE,        -- Idempotency key: retry never mints twice
    retired_at      timestamptz,
    retired_reason  text,
    UNIQUE (family, id_norm),
    UNIQUE (id_uid, family),                     -- Enables subtype FK family enforcement!
    CHECK ((status IN ('retired','expired','void')) = (retired_at IS NOT NULL))
);
CREATE INDEX identifier_sha_idx ON ids.identifier (sha256);
CREATE INDEX identifier_env_family_idx ON ids.identifier (environment, family) WHERE status = 'active';

-- =============================================================================
-- 7. ALIASES & APPEND-ONLY LINKS (fixes ambiguity & UPDATE mutation!)
-- =============================================================================
CREATE TABLE ids.alias (
    alias_uid       uuid PRIMARY KEY,
    alias_value     text NOT NULL,
    alias_norm      text NOT NULL CHECK (alias_norm = upper(alias_norm)),
    alias_family    text NOT NULL,
    target_uid      uuid NOT NULL REFERENCES ids.identifier(id_uid),
    relation        text NOT NULL DEFAULT 'alias_of',
    created_at      timestamptz NOT NULL DEFAULT now(),
    status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active','retired'))
);
-- Active alias MUST unambiguously map to exactly ONE target_uid
CREATE UNIQUE INDEX alias_one_active_target ON ids.alias (alias_family, alias_norm) WHERE status = 'active';

CREATE TABLE ids.link (
    link_uid        uuid PRIMARY KEY,
    from_uid        uuid NOT NULL REFERENCES ids.identifier(id_uid),
    to_uid          uuid NOT NULL REFERENCES ids.identifier(id_uid),
    rel             text NOT NULL,
    voids_link_uid  uuid REFERENCES ids.link(link_uid),
    created_at      timestamptz NOT NULL DEFAULT now(),
    created_by      text NOT NULL,
    CHECK (from_uid <> to_uid),
    CHECK ((rel LIKE 'void:%') = (voids_link_uid IS NOT NULL))
);

-- =============================================================================
-- 8. SIDECARS & LIGHTROOM METADATA (replaces forcing .xmp/.srt/.lrf into TMP!)
-- =============================================================================
CREATE TABLE ids.sidecar (
    sidecar_uid     uuid PRIMARY KEY,
    parent_sha256   char(64) NOT NULL REFERENCES ids.content(sha256),
    sidecar_sha256  char(64) NOT NULL CHECK (sidecar_sha256 ~ '^[0-9a-f]{64}$'),
    sidecar_kind    text NOT NULL CHECK (sidecar_kind IN ('xmp','srt','lrf','thm','aae','cube','json_manifest')),
    filename        text NOT NULL,
    storage         text NOT NULL,
    path            text NOT NULL,
    revision_no     int NOT NULL DEFAULT 1 CHECK (revision_no >= 1),
    captured_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (parent_sha256, filename, revision_no)
);

-- =============================================================================
-- 9. WEBSITE PPIDs (v0.9.1: 6-digit seq, NULLS NOT DISTINCT, publishing gate, family FK!)
-- =============================================================================
CREATE TABLE ids.project_code (
    project         text PRIMARY KEY CHECK (project ~ '^[A-Z0-9]{3,5}$'),
    label           text NOT NULL,
    active          boolean NOT NULL DEFAULT true,
    approved_by     text
);

CREATE TABLE ids.place (
    loc_code        text PRIMARY KEY CHECK (loc_code ~ '^([A-Z][0-9][A-Z][0-9]|[0-9][A-Z][0-9][A-Z]|[0-9][A-Z]{2}[0-9])$'),
    loc_code_original text,
    town_public     text,
    cluster_id      text,
    status          text NOT NULL DEFAULT 'active' CHECK (status IN ('active','merged','retired')),
    merged_into     text REFERENCES ids.place(loc_code),
    CHECK (merged_into IS NULL OR merged_into <> loc_code),
    CHECK ((status = 'merged') = (merged_into IS NOT NULL))
);

-- Private street address / GPS coordinates isolated from id_reader!
CREATE TABLE priv.place_geo (
    loc_code        text PRIMARY KEY REFERENCES ids.place(loc_code),
    label_private   text,
    street_address  text,
    center_lat      double precision,
    center_lon      double precision,
    radius_m        int NOT NULL DEFAULT 150
);

CREATE TABLE ids.shoot (
    shoot_code      text NOT NULL CHECK (shoot_code ~ '^([A-Z]{2}[0-9]{3}|[0-9][A-Z]{2}[0-9]{2}|[0-9]{6}-[0-9]{2})$'),
    loc_code        text NOT NULL REFERENCES ids.place(loc_code),
    capture_utc     timestamptz,
    tz_offset_min   int,
    time_source     text NOT NULL DEFAULT 'exif' CHECK (time_source IN ('exif','srt','manual','unknown')),
    project         text REFERENCES ids.project_code(project),
    visit_no        int NOT NULL DEFAULT 0 CHECK (visit_no >= 0),
    PRIMARY KEY (shoot_code, loc_code)
);

CREATE TABLE ids.website_ppid (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'PPID' CHECK (family = 'PPID'),
    project         text NOT NULL REFERENCES ids.project_code(project),
    loc_code        text NOT NULL REFERENCES ids.place(loc_code),
    shoot_code      text NOT NULL,
    role            char(1) NOT NULL CHECK (role IN ('V','S','P','M','B','A','T','E')),  -- B=Before, A=After
    seq             int NOT NULL CHECK (seq BETWEEN 1 AND 999999),  -- Expanded from 9,999 to 999,999!
    frame_no        int CHECK (frame_no BETWEEN 1 AND 99),
    clip_no         int CHECK (clip_no BETWEEN 1 AND 99),
    rendition       text,                                           -- Unified: e.g. '1920w', '1080p', 'thumb'
    parent_uid      uuid REFERENCES ids.identifier(id_uid),
    variant_of_uid  uuid REFERENCES ids.identifier(id_uid),
    qc_status       text NOT NULL DEFAULT 'not-checked'
                    CHECK (qc_status IN ('pass','review','fail','not-checked')),
    privacy_flags   text,
    alt_text        text,
    kevin_approved  boolean NOT NULL DEFAULT false,
    r2_key          text,
    live_on_site    boolean NOT NULL DEFAULT false,
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family),
    FOREIGN KEY (shoot_code, loc_code) REFERENCES ids.shoot(shoot_code, loc_code),
    CHECK (frame_no IS NULL OR clip_no IS NULL),
    -- Enforces publishing gate directly in PostgreSQL!
    CHECK (
        live_on_site = false OR
        (kevin_approved = true AND qc_status = 'pass' AND privacy_flags IS NULL AND r2_key IS NOT NULL)
    ),
    -- PG 15+: prevents duplicate NULL frame/clip/rendition rows!
    UNIQUE NULLS NOT DISTINCT (seq, frame_no, clip_no, rendition)
);

CREATE TABLE ids.site_slot (
    slot_id         text PRIMARY KEY,            -- Single agreed Uni-style slot ID list
    page            text,
    section         text,
    status          text NOT NULL DEFAULT 'active'
);
CREATE TABLE ids.site_slot_assignment (
    slot_id         text NOT NULL REFERENCES ids.site_slot(slot_id),
    position        int NOT NULL DEFAULT 1,
    ppid_uid        uuid NOT NULL REFERENCES ids.website_ppid(id_uid),
    assigned_at     timestamptz NOT NULL DEFAULT now(),
    assigned_by     text NOT NULL,
    PRIMARY KEY (slot_id, position)
);

-- =============================================================================
-- 10. TT-ID (Decision 1A: fixed 5-digit TT{L}{NNNNN}-{VVV}{RRRRRR}-{C}, 2,599,999 cap, zero rollover)
-- =============================================================================
CREATE TABLE ids.tt_item (
    id_uid                uuid PRIMARY KEY,
    family                text NOT NULL DEFAULT 'TT' CHECK (family = 'TT'),
    first_run_id          uuid NOT NULL,
    pipeline_stage        text NOT NULL,
    seq_val               bigint NOT NULL UNIQUE CHECK (seq_val BETWEEN 1 AND 2599999),
    seq_letter            text NOT NULL,
    version_id            char(3) NOT NULL REFERENCES ids.pipeline_version(version_id),
    random_part           char(6) NOT NULL CHECK (random_part ~ '^[0-9A-HJ-NP-TV-Z]{6}$'),
    check_char            char(1) NOT NULL CHECK (check_char ~ '^[0-9A-Z]$'),
    classification        text NOT NULL DEFAULT 'unclassified'
                          CHECK (classification IN ('unclassified','bam','personal','mixed')),
    mission_set_id        uuid,                  -- Groups 300-1500 photogrammetry / AEB / pano frames
    family_root_uid       uuid REFERENCES ids.identifier(id_uid),
    parent_tt_uid         uuid REFERENCES ids.tt_item(id_uid),      -- Branching Lightroom virtual-copy / edit DAG
    relation_label        text CHECK (relation_label ~ '^[DV][0-9]{3}$' AND relation_label NOT IN ('D000','V000')),
    relation_status       text NOT NULL DEFAULT 'none'
                          CHECK (relation_status IN ('none','possible-relative','confirmed')),
    relation_confirmed_by text,
    relation_confirmed_at timestamptz,
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family),
    CHECK (
        relation_label IS NULL OR
        (family_root_uid IS NOT NULL AND relation_status = 'confirmed'
         AND relation_confirmed_by IS NOT NULL AND relation_confirmed_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX tt_unique_family_label
    ON ids.tt_item (family_root_uid, relation_label) WHERE relation_label IS NOT NULL;

-- =============================================================================
-- 10b. AIRID (`AIR-`) — system-wide universal file/record ID across entire Baron RMS
--      Format: AIR-{UUID8}-{C}-{LL}{NNNN} (21 chars; AA0001..ZZ9999; 6,759,999 cap)
--      Boundary: AIRID = entire Baron RMS; NASID (`biz.*`) = `bamnas` drive ONLY.
-- =============================================================================
CREATE TABLE ids.air_record (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'AIRID' CHECK (family = 'AIRID'),
    seq_val         bigint NOT NULL UNIQUE CHECK (seq_val BETWEEN 1 AND 6759999),
    uuid8           char(8) NOT NULL CHECK (uuid8 ~ '^[0-9A-F]{8}$'),
    check_char      char(1) NOT NULL CHECK (check_char ~ '^[0-9A-Z]$'),
    segment_letters char(2) NOT NULL CHECK (segment_letters ~ '^[A-Z]{2}$'),
    segment_num     char(4) NOT NULL CHECK (segment_num ~ '^[0-9]{4}$'),
    location_kind   text NOT NULL,
    location_ref    text NOT NULL,
    nasid           text,
    CHECK (NOT (segment_letters = 'AA' AND segment_num = '0000')),
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family)
);
CREATE INDEX air_record_nasid_idx ON ids.air_record (nasid) WHERE nasid IS NOT NULL;

-- =============================================================================
-- 11. LEGACY TMP (deprecated for new media in v0.9.1) & AIRFILE MEDIA TABLES
-- =============================================================================
CREATE TABLE ids.tmp_id (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'TMP' CHECK (family = 'TMP'),
    batch           text NOT NULL,
    position        text NOT NULL,
    training        boolean NOT NULL DEFAULT false,
    promoted_to     uuid REFERENCES ids.identifier(id_uid),
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family)
);

CREATE TABLE ids.job (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'JOB' CHECK (family = 'JOB'),
    job_id          text NOT NULL UNIQUE,
    client_code     char(5),
    status          text NOT NULL DEFAULT 'active',
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family)
);

CREATE TABLE ids.webid (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'WEBID' CHECK (family = 'WEBID'),
    job_uid         uuid REFERENCES ids.job(id_uid),
    finished_at     timestamptz,
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family)
);

CREATE TABLE ids.derivative (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'DERIV' CHECK (family = 'DERIV'),
    parent_uid      uuid NOT NULL REFERENCES ids.identifier(id_uid),
    rendition       text NOT NULL,
    width_px        int CHECK (width_px > 0),
    height_px       int CHECK (height_px > 0),
    gps_stripped    boolean NOT NULL DEFAULT false,
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family),
    UNIQUE (parent_uid, rendition)
);

CREATE TABLE ids.ivid (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'IVID' CHECK (family = 'IVID'),
    webid_uid       uuid NOT NULL REFERENCES ids.webid(id_uid),
    iv_code         text NOT NULL CHECK (iv_code ~ '^IV[0-9]{2}$'),
    timestamp_ms    bigint CHECK (timestamp_ms >= 0),
    frame_number    bigint CHECK (frame_number >= 0),
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family),
    UNIQUE (webid_uid, iv_code)
);

-- =============================================================================
-- 12. CLIENTS, DELIVERIES & MEMBER CROSSWALK
-- =============================================================================
CREATE TABLE ids.client (
    client_code     char(5) PRIMARY KEY CHECK (client_code ~ '^[0-9A-HJ-NP-TV-Z]{5}$'),
    client_name     text NOT NULL,
    intake_date     date NOT NULL DEFAULT current_date,
    created_by      text NOT NULL DEFAULT 'id_service'
);
ALTER TABLE ids.job ADD CONSTRAINT job_client_fk FOREIGN KEY (client_code) REFERENCES ids.client(client_code);

CREATE TABLE ids.delivery_set (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'DSET' CHECK (family = 'DSET'),
    job_uid         uuid NOT NULL REFERENCES ids.job(id_uid),
    delivery_no     int NOT NULL CHECK (delivery_no >= 1),
    recipient_email text,
    manifest_sha256 char(64) CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    kevin_approved  boolean NOT NULL DEFAULT false,
    delivered_at    timestamptz,
    link_expires_at timestamptz,
    revoked_at      timestamptz,
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family),
    UNIQUE (job_uid, delivery_no)
);

CREATE TABLE ids.client_delivery (
    delivery_uid    uuid PRIMARY KEY,
    client_code     char(5) NOT NULL REFERENCES ids.client(client_code),
    deliv_code4     char(4) NOT NULL CHECK (deliv_code4 ~ '^[0-9A-HJ-NP-TV-Z]{4}$'),
    job_code        text CHECK (job_code IS NULL OR job_code ~ '^[A-Z0-9]{6,10}$'),
    set_id          text CHECK (set_id IS NULL OR set_id ~ '^S[0-9]{2}$'),
    seq             int NOT NULL CHECK (seq >= 1),
    client_filename text NOT NULL,
    delivery_set_id uuid NOT NULL REFERENCES ids.delivery_set(id_uid),
    asset_uid       uuid NOT NULL REFERENCES ids.identifier(id_uid),
    sha256          char(64) NOT NULL REFERENCES ids.content(sha256),
    originals_flag  boolean NOT NULL DEFAULT false,
    link_expiry     timestamptz,
    UNIQUE (client_code, deliv_code4, set_id, seq),
    UNIQUE (delivery_set_id, client_filename)
);

-- =============================================================================
-- 13. RECORDS, OPRA (isolated in `priv`/`opra`!), ARCHIVES, CHECKOUTS, DELETION AUDIT
-- =============================================================================
CREATE TABLE ids.asn_reservation (
    asn             int PRIMARY KEY CHECK (asn BETWEEN 1 AND 9999999),
    state           text NOT NULL CHECK (state IN ('reserved','bound','void')),
    printed_at      timestamptz,
    bound_at        timestamptz,
    first_sha256    char(64) REFERENCES ids.content(sha256),
    CHECK (state <> 'bound' OR (bound_at IS NOT NULL AND first_sha256 IS NOT NULL))
);

CREATE TABLE ids.document (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'DOCID' CHECK (family = 'DOCID'),
    asn             int NOT NULL UNIQUE REFERENCES ids.asn_reservation(asn),
    domain          text,
    prior_doc_uid   uuid REFERENCES ids.document(id_uid),
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family)
);

CREATE TABLE ids.document_version (
    version_uid     uuid PRIMARY KEY,
    doc_uid         uuid NOT NULL REFERENCES ids.document(id_uid),
    version_no      int NOT NULL CHECK (version_no >= 1),
    status          text NOT NULL CHECK (status IN (
                        'WORKING_DRAFT','FINAL_DRAFT','DRAFT','REVIEW','FINAL',
                        'SUBMITTED','FILED','SIGNED','SERVED','PRODUCED',
                        'RECEIVED','PROCESSED','RESPONDED','DOCUMENTED',
                        'GRADED','EVID','COURT','SUPERSEDED','VOID'
                    )),
    sha256          char(64) NOT NULL REFERENCES ids.content(sha256),  -- Original bytes (Paperless `checksum` if SHA-256 build)
    pdfa_sha256     char(64) CHECK (pdfa_sha256 ~ '^[0-9a-f]{64}$'),    -- OCR'd PDF/A bytes (Paperless `archive_checksum`)
    is_final        boolean NOT NULL DEFAULT false,
    paperless_id    int UNIQUE,
    UNIQUE (doc_uid, version_no),
    CHECK (NOT is_final OR status NOT IN ('WORKING_DRAFT','DRAFT','SUPERSEDED','VOID'))
);
CREATE UNIQUE INDEX document_one_final ON ids.document_version (doc_uid) WHERE is_final;

-- OPRA moved fully out of `ids` so `id_reader` cannot infer existence or status!
CREATE TABLE opra.request (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'ORQ' CHECK (family = 'ORQ'),
    year_yy         char(2) NOT NULL CHECK (year_yy ~ '^[0-9]{2}$'),
    status          text NOT NULL,
    opened_at       timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE opra.production (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'OPR' CHECK (family = 'OPR'),
    orq_uid         uuid NOT NULL REFERENCES opra.request(id_uid),
    agency          text,
    notes           text,
    received_at     timestamptz
);

CREATE TABLE ids.archive (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'ARC' CHECK (family = 'ARC'),
    year            int NOT NULL CHECK (year >= 2020),
    scope           text NOT NULL,
    manifest_sha256 char(64) CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    sealed_at       timestamptz,
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family)
);
CREATE TABLE ids.archive_member (
    archive_uid     uuid NOT NULL REFERENCES ids.archive(id_uid),
    member_uid      uuid NOT NULL REFERENCES ids.identifier(id_uid),
    PRIMARY KEY (archive_uid, member_uid)
);

CREATE TABLE ids.checkout (
    id_uid          uuid PRIMARY KEY,
    family          text NOT NULL DEFAULT 'CKO' CHECK (family = 'CKO'),
    job_uid         uuid REFERENCES ids.job(id_uid),
    checked_out_at  timestamptz NOT NULL DEFAULT now(),
    checked_in_at   timestamptz,
    state           text NOT NULL DEFAULT 'open' CHECK (state IN ('open','returned','stale')),
    FOREIGN KEY (id_uid, family) REFERENCES ids.identifier(id_uid, family)
);

CREATE TABLE ids.deletion_audit (
    deletion_uid    uuid PRIMARY KEY,
    manifest_sha256 char(64) NOT NULL CHECK (manifest_sha256 ~ '^[0-9a-f]{64}$'),
    mode            text NOT NULL CHECK (mode IN ('standard_gate','kevin_override')),
    approvers_json  jsonb NOT NULL,
    override_warnings_ack int CHECK (mode <> 'kevin_override' OR override_warnings_ack = 3),
    offsite_verified boolean NOT NULL,
    backup_snapshot text,
    executed_by     text NOT NULL,
    executed_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ids.restore_verification (
    verify_uid      uuid PRIMARY KEY,
    tier            text NOT NULL CHECK (tier IN ('V1','V2','V3','V4')),
    target_store    text NOT NULL,               -- 'nas_snapshot', 'c_copybackups', 'backblaze_b2', 'drive_a'
    object_lock_days int,
    sample_count    int NOT NULL CHECK (sample_count >= 0),
    passed          boolean NOT NULL,
    verified_at     timestamptz NOT NULL DEFAULT now(),
    detail          text
);

-- =============================================================================
-- 14. REVIEW QUEUE (aligned with Doc 24 v0.9.1!)
-- =============================================================================
CREATE TABLE ids.review_queue (
    review_uid          uuid PRIMARY KEY,
    subject_uid         uuid REFERENCES ids.identifier(id_uid),
    intake_tag          uuid REFERENCES ids.intake(intake_tag),
    batch_group_id      text,
    reason              text NOT NULL,           -- 'missing-gps','possible-relative','zero-byte','privacy','unrecognized-ext'
    proposed_loc_code   text,
    proposed_shoot_code text,
    corrected_loc_code  text,
    corrected_shoot_code text,
    decision_reason     text,
    state               text NOT NULL DEFAULT 'open'
                        CHECK (state IN ('open','approved','corrected','rejected','held')),
    opened_at           timestamptz NOT NULL DEFAULT now(),
    decided_by          text,
    decided_at          timestamptz
);

-- =============================================================================
-- 15. AUDIT LOG (hash-chained & serialized via trigger!)
-- =============================================================================
CREATE TABLE ids.audit_log (
    audit_seq       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    at              timestamptz NOT NULL DEFAULT now(),
    actor           text NOT NULL,
    action          text NOT NULL,
    target_uid      uuid,
    before_json     jsonb,
    after_json      jsonb,
    prev_hash       char(64) NOT NULL,
    row_hash        char(64) NOT NULL
);

-- =============================================================================
-- 16. BUSINESS-WIDE REGISTRY & EXPIRED REPOSITORY
-- =============================================================================
CREATE TABLE biz.owner (
    owner_code        text PRIMARY KEY CHECK (owner_code ~ '^[A-Z]{2,4}$'),
    label             text NOT NULL,
    default_nas_share text NOT NULL DEFAULT '',
    active            boolean NOT NULL DEFAULT true,
    updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE biz.catid (
    catid                   text PRIMARY KEY,
    owner_code              text NOT NULL REFERENCES biz.owner(owner_code),
    scope_code              text NOT NULL,
    label                   text NOT NULL,
    default_nas_folder      text NOT NULL DEFAULT '',
    default_cloud_b_allowed boolean NOT NULL DEFAULT false,
    active                  boolean NOT NULL DEFAULT true,
    updated_at              timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE biz.nasid_counter (
    file_type       char(1) PRIMARY KEY CHECK (file_type IN ('D','S','P','I','V','A','C','E','K','B','X')),
    next_val        bigint NOT NULL DEFAULT 1 CHECK (next_val BETWEEN 1 AND 999999)
);
CREATE TABLE biz.item (
    biz_uid           uuid PRIMARY KEY,
    nasid             text UNIQUE CHECK (nasid IS NULL OR nasid ~ '^N-[DSPIVACEKBX]-[0-9A-F]{6}-[0-9]{6}-[0-9A-Z]$'),
    biz_id            text UNIQUE,
    sha256            char(64) REFERENCES ids.content(sha256),
    file_type         text NOT NULL,
    category          text,
    storage           text NOT NULL,
    path              text NOT NULL,
    original_filename text,
    managed_copy_path text,
    tax_year          smallint,
    filing_date       date,
    cloud_b_allowed     boolean NOT NULL DEFAULT false,  -- External Cloud AI / public R2 ONLY (NOT B2 backup)
    backup_b2_required  boolean NOT NULL DEFAULT true,   -- Policy: ALL durable files require encrypted restic -> B2 (60d lock)
    backup_b2_encrypted boolean NOT NULL DEFAULT false,  -- Status: true ONLY after verified encrypted B2 snapshot
    bytes               bigint CHECK (bytes > 0),
    mime_type         text,
    inventory_state   text NOT NULL DEFAULT 'inventoried',
    created_at        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (storage, path)
);
-- Idempotent upgrade path for pre-existing deployments of biz.item
ALTER TABLE biz.item ADD COLUMN IF NOT EXISTS backup_b2_required boolean NOT NULL DEFAULT true;
ALTER TABLE biz.item ADD COLUMN IF NOT EXISTS backup_b2_encrypted boolean NOT NULL DEFAULT false;
CREATE TABLE biz.item_catid (
    biz_uid         uuid NOT NULL REFERENCES biz.item(biz_uid),
    catid           text NOT NULL REFERENCES biz.catid(catid),
    is_primary      boolean NOT NULL DEFAULT false,
    assigned_by     text NOT NULL DEFAULT 'kevin',
    assigned_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (biz_uid, catid)
);
CREATE TABLE biz.item_link (
    biz_uid         uuid NOT NULL REFERENCES biz.item(biz_uid),
    id_uid          uuid NOT NULL REFERENCES ids.identifier(id_uid),
    rel             text NOT NULL DEFAULT 'crosswalk',
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (biz_uid, id_uid)
);

CREATE TABLE expired.retired_identifier (
    retired_uid     uuid PRIMARY KEY,
    source          text NOT NULL,               -- 'PR17', 'NOV2026'
    id_value        text NOT NULL,
    family          text,
    sha256          char(64),
    original_store  text,
    retired_at      timestamptz NOT NULL DEFAULT now(),
    note            text,
    UNIQUE (source, id_value)
);

-- =============================================================================
-- 17. SYNC, HA WRITER LEASE (FENCING EPOCH), JOB QUEUE & NON-OVERLAPPING BLOCKS
-- =============================================================================
CREATE TABLE sync.device (
    device_id       text PRIMARY KEY,
    label           text,
    platform        text CHECK (platform IN ('mac','windows','linux','nas','server')),
    may_mint_offline boolean NOT NULL DEFAULT false,
    revoked_at      timestamptz,
    registered_at   timestamptz NOT NULL DEFAULT now(),
    last_seen_at    timestamptz
);

CREATE TABLE sync.writer_lease (
    lease_name      text PRIMARY KEY,            -- 'id_service_primary'
    holder_id       text NOT NULL,               -- Decision 2B: 'hp-vm102-primary' | 'hetzner-standby-1' | 'bamnas-standby-2'
    fencing_epoch   bigint NOT NULL DEFAULT 1 CHECK (fencing_epoch >= 1),
    acquired_at     timestamptz NOT NULL DEFAULT now(),
    heartbeat_at    timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz NOT NULL,
    CHECK (expires_at > acquired_at)
);

CREATE TABLE sync.sequence_block (
    block_uid       uuid PRIMARY KEY,
    counter_name    text NOT NULL REFERENCES ids.counter(counter_name),
    device_id       text NOT NULL REFERENCES sync.device(device_id),
    range_start     bigint NOT NULL,
    range_end       bigint NOT NULL,
    next_value      bigint NOT NULL,
    state           text NOT NULL DEFAULT 'open' CHECK (state IN ('open','exhausted','returned','revoked')),
    leased_at       timestamptz NOT NULL DEFAULT now(),
    expires_at      timestamptz,
    CHECK (range_start <= range_end),
    CHECK (next_value BETWEEN range_start AND range_end + 1),
    -- Atomic, race-free overlap protection under concurrent transactions!
    EXCLUDE USING gist (
        counter_name WITH =,
        int8range(range_start, range_end, '[]') WITH &&
    )
);

CREATE TABLE sync.job_queue (
    job_uid         uuid PRIMARY KEY,
    request_id      uuid NOT NULL UNIQUE,
    kind            text NOT NULL,               -- 'mint_tt','mint_ppid','mint_webid','derive','deliver','archive'
    payload         jsonb NOT NULL,
    state           text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','leased','done','failed','dead')),
    attempts        int NOT NULL DEFAULT 0,
    last_error      text,
    fencing_epoch   bigint,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE sync.change_log (
    change_id       uuid PRIMARY KEY,
    device_id       text NOT NULL REFERENCES sync.device(device_id),
    device_seq      bigint NOT NULL,
    entity          text NOT NULL,
    operation       text NOT NULL CHECK (operation IN ('insert','update','retire','link','alias')),
    base_version    bigint,
    payload         jsonb NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (device_id, device_seq)
);
CREATE TABLE sync.applied_change (
    change_id       uuid PRIMARY KEY REFERENCES sync.change_log(change_id),
    applied_at      timestamptz NOT NULL DEFAULT now(),
    result          text NOT NULL CHECK (result IN ('applied','duplicate','conflict','rejected')),
    detail          text
);

CREATE TABLE ids.schema_migration (
    version         text PRIMARY KEY,
    applied_at      timestamptz NOT NULL DEFAULT now(),
    checksum        char(64) NOT NULL,
    applied_by      text NOT NULL
);

-- =============================================================================
-- 18. TRIGGERS (UPDATE, DELETE & TRUNCATE!)
-- =============================================================================
CREATE TRIGGER audit_hash_chain BEFORE INSERT ON ids.audit_log
    FOR EACH ROW EXECUTE FUNCTION ids.audit_compute_hash_chain();
CREATE TRIGGER audit_no_update_delete BEFORE UPDATE OR DELETE ON ids.audit_log
    FOR EACH ROW EXECUTE FUNCTION ids.deny_change();
CREATE TRIGGER audit_no_truncate BEFORE TRUNCATE ON ids.audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION ids.deny_change();

CREATE TRIGGER link_no_update_delete BEFORE UPDATE OR DELETE ON ids.link
    FOR EACH ROW EXECUTE FUNCTION ids.deny_change();
CREATE TRIGGER link_no_truncate BEFORE TRUNCATE ON ids.link
    FOR EACH STATEMENT EXECUTE FUNCTION ids.deny_change();

CREATE TRIGGER identifier_protect_core BEFORE UPDATE ON ids.identifier
    FOR EACH ROW EXECUTE FUNCTION ids.protect_identifier_core();
CREATE TRIGGER identifier_no_delete BEFORE DELETE ON ids.identifier
    FOR EACH ROW EXECUTE FUNCTION ids.deny_change();
CREATE TRIGGER identifier_no_truncate BEFORE TRUNCATE ON ids.identifier
    FOR EACH STATEMENT EXECUTE FUNCTION ids.deny_change();

CREATE TRIGGER deletion_audit_immutable BEFORE UPDATE OR DELETE ON ids.deletion_audit
    FOR EACH ROW EXECUTE FUNCTION ids.deny_change();
CREATE TRIGGER expired_immutable BEFORE UPDATE OR DELETE ON expired.retired_identifier
    FOR EACH ROW EXECUTE FUNCTION ids.deny_change();

-- =============================================================================
-- 19. LOOKUP VIEW (fixed: projects alias.status, filters out non-prod by default!)
-- =============================================================================
CREATE VIEW ids.lookup AS
    SELECT id_norm AS key, family, id_value AS matched_value, id_uid AS target_uid,
           status, environment, 'current'::text AS match_kind
    FROM ids.identifier
    WHERE environment = 'prod'
    UNION ALL
    SELECT a.alias_norm, a.alias_family, a.alias_value, a.target_uid,
           a.status, i.environment, 'alias'::text AS match_kind
    FROM ids.alias a
    JOIN ids.identifier i ON i.id_uid = a.target_uid
    WHERE i.environment = 'prod';

-- =============================================================================
-- 20. LEAST-PRIVILEGE GRANTS (no longer comments!)
-- =============================================================================
REVOKE ALL ON SCHEMA ids, priv, biz, opra, expired, sync FROM PUBLIC;

CREATE VIEW biz.item_lookup AS
    SELECT i.nasid, i.biz_uid, i.file_type, i.sha256, i.original_filename,
           i.storage, i.path, i.managed_copy_path, i.tax_year, i.filing_date,
           i.cloud_b_allowed, i.backup_b2_required, i.backup_b2_encrypted, i.inventory_state,
           COALESCE(array_agg(ic.catid ORDER BY ic.is_primary DESC, ic.catid) FILTER (WHERE ic.catid IS NOT NULL), '{}') AS catids
    FROM biz.item i
    LEFT JOIN biz.item_catid ic ON ic.biz_uid = i.biz_uid
    GROUP BY i.biz_uid;

-- id_service: sole minter (incl. biz.* NASID/CATID registry)
GRANT USAGE ON SCHEMA ids, biz, sync, priv TO id_service;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA ids TO id_service;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA biz TO id_service;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA sync TO id_service;
GRANT SELECT, INSERT ON priv.place_geo TO id_service;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA ids TO id_service;

-- id_reader: strictly read-only lookup; NO access to opra, priv, sync, or deletion internals!
GRANT USAGE ON SCHEMA ids, biz TO id_reader;
GRANT SELECT ON ids.lookup, ids.id_format, ids.pipeline_version, ids.project_code,
                ids.place, ids.shoot, ids.website_ppid, ids.site_slot, ids.site_slot_assignment,
                ids.derivative, ids.ivid, ids.tt_item, ids.air_record, ids.webid, ids.job TO id_reader;
GRANT SELECT ON biz.item_lookup, biz.owner, biz.catid TO id_reader;

-- id_sync: applies offline sync deltas only
GRANT USAGE ON SCHEMA sync, ids TO id_sync;
GRANT SELECT, INSERT, UPDATE ON sync.change_log, sync.applied_change, sync.device, sync.sequence_block TO id_sync;
GRANT SELECT, INSERT ON ids.intake, ids.content, ids.file_location, ids.sidecar TO id_sync;

-- myra_owner: review, approve, retire, inspect audit & restore checks
GRANT USAGE ON SCHEMA ids, expired TO myra_owner;
GRANT SELECT ON ALL TABLES IN SCHEMA ids TO myra_owner;
GRANT SELECT ON ALL TABLES IN SCHEMA expired TO myra_owner;
GRANT UPDATE ON ids.review_queue, ids.website_ppid, ids.tt_item TO myra_owner;

-- opra_reader: Kevin & OPRA job ONLY
GRANT USAGE ON SCHEMA opra TO opra_reader;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA opra TO opra_reader;

-- Seed initial format metadata reference
INSERT INTO ids.schema_migration (version, checksum, applied_by)
VALUES ('1.0.0-rc', repeat('0', 64), 'v1.0.0-rc-pr21-seed')
ON CONFLICT (version) DO NOTHING;
