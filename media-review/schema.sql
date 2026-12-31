-- Baron Aerial Media: shared media-review catalog (owner: Myra Media Manager)
-- Aligned with PPI v1.3 column names. Does not mint PP IDs or touch the AIRFILE production hold.
-- Applied idempotently by `bin/media-review init --owner-myra`.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- Master table: one row per reviewed photo / video / render / report
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS media_items (
  item_id              TEXT PRIMARY KEY,                 -- UUID4
  src_id               TEXT,                             -- source item id (e.g. OneDrive item ID)
  sha256               TEXT,                             -- lowercase hex of the file the row describes
  pp_id                TEXT,                             -- nullable until PPI v1.3 minting is approved
  source_system        TEXT NOT NULL CHECK (source_system IN ('onedrive','nas','box-staging','gdrive','local','other')),
  file_path            TEXT NOT NULL CHECK (file_path <> ''),
  original_source_path TEXT,
  filename             TEXT NOT NULL CHECK (filename <> ''),
  media_type           TEXT NOT NULL CHECK (media_type IN ('photo','video','render','hyperlapse','report','other')),
  project_slug         TEXT,
  loc_id               TEXT,
  location_id          TEXT,                             -- random place code: type 1 A#a#/a#A#/a#a#/A#A# or type 2 #a#A/#A#a/#aA#/#Aa#
  shoot_id             TEXT,                             -- DDY## even years, YDD## odd years; legacy dates still queryable
  location_label       TEXT,
  capture_datetime     TEXT,                             -- ISO-8601
  description          TEXT NOT NULL DEFAULT '',
  shot_angle           TEXT CHECK (shot_angle IS NULL OR shot_angle IN
                         ('oblique','nadir','horizon','interior','hyperlapse','orbit','vertical','ortho','dem','3d','still-frame','other')),
  width_px             INTEGER CHECK (width_px IS NULL OR width_px > 0),
  height_px            INTEGER CHECK (height_px IS NULL OR height_px > 0),
  duration_s           REAL CHECK (duration_s IS NULL OR duration_s >= 0),
  tags                 TEXT NOT NULL DEFAULT '',         -- comma-separated
  metadata_json        TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json)),
  qc_status            TEXT NOT NULL DEFAULT 'not-checked' CHECK (qc_status IN ('pass','review','fail','not-checked')),
  clearance_status     TEXT NOT NULL DEFAULT 'unchecked' CHECK (clearance_status IN ('cleared','needs-cody','needs-blur','hold','rejected','unchecked')),
  client_status        TEXT NOT NULL DEFAULT 'unknown' CHECK (client_status IN ('self-initiated','client-cleared','client-private','unknown')),
  ownership            TEXT CHECK (ownership IS NULL OR ownership IN ('own','client')),
  cloud_ok             INTEGER NOT NULL DEFAULT 0 CHECK (cloud_ok IN (0,1)),
  privacy_flags        TEXT NOT NULL DEFAULT '',
  kevin_approved       TEXT NOT NULL DEFAULT 'n' CHECK (kevin_approved IN ('y','n')),
  review_status        TEXT NOT NULL DEFAULT 'reviewed' CHECK (review_status IN ('reviewed','needs-recheck','superseded')),
  reviewed_by_bot      TEXT NOT NULL,
  reviewed_at          TEXT NOT NULL,                    -- ISO-8601 UTC
  updated_by           TEXT NOT NULL,
  updated_at           TEXT NOT NULL                     -- ISO-8601 UTC
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_media_items_src_id ON media_items(src_id) WHERE src_id IS NOT NULL AND src_id <> '';
CREATE UNIQUE INDEX IF NOT EXISTS ux_media_items_sha256 ON media_items(sha256) WHERE sha256 IS NOT NULL AND sha256 <> '';
CREATE UNIQUE INDEX IF NOT EXISTS ux_media_items_pp_id  ON media_items(pp_id)  WHERE pp_id  IS NOT NULL AND pp_id  <> '';
CREATE INDEX IF NOT EXISTS ix_media_items_sha256           ON media_items(sha256);
CREATE INDEX IF NOT EXISTS ix_media_items_file_path        ON media_items(file_path);
CREATE INDEX IF NOT EXISTS ix_media_items_original_path    ON media_items(original_source_path);
CREATE INDEX IF NOT EXISTS ix_media_items_filename         ON media_items(filename);
CREATE INDEX IF NOT EXISTS ix_media_items_project_slug     ON media_items(project_slug);
CREATE INDEX IF NOT EXISTS ix_media_items_location_label   ON media_items(location_label);
CREATE INDEX IF NOT EXISTS ix_media_items_shoot_id         ON media_items(shoot_id);
CREATE INDEX IF NOT EXISTS ix_media_items_loc_id           ON media_items(loc_id);
CREATE INDEX IF NOT EXISTS ix_media_items_location_id      ON media_items(location_id);

-- ---------------------------------------------------------------------------
-- review_notes: append-only bot notes, 1-to-many per item
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS review_notes (
  note_id       TEXT PRIMARY KEY,                        -- UUID4
  item_id       TEXT NOT NULL REFERENCES media_items(item_id),
  bot           TEXT NOT NULL,
  note          TEXT NOT NULL CHECK (note <> ''),
  created_at    TEXT NOT NULL,
  submission_id TEXT
);
CREATE INDEX IF NOT EXISTS ix_review_notes_item ON review_notes(item_id);

-- ---------------------------------------------------------------------------
-- submissions: append-only intake and correction queue
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS submissions (
  id               TEXT PRIMARY KEY,                     -- UUID4
  submission_type  TEXT NOT NULL CHECK (submission_type IN ('new','correction')),
  target_item_id   TEXT REFERENCES media_items(item_id),
  submitted_by_bot TEXT NOT NULL,
  submitted_at     TEXT NOT NULL,
  payload_json     TEXT NOT NULL CHECK (json_valid(payload_json)),
  reason           TEXT NOT NULL DEFAULT '',
  inbox_file       TEXT UNIQUE,                          -- archived inbox filename (dedupes re-ingest)
  status           TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
  reviewed_by      TEXT,
  reviewed_at      TEXT,
  review_note      TEXT
);
CREATE INDEX IF NOT EXISTS ix_submissions_status ON submissions(status);
CREATE INDEX IF NOT EXISTS ix_submissions_target ON submissions(target_item_id);

-- ---------------------------------------------------------------------------
-- audit_log: immutable, append-only
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_log (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp     TEXT NOT NULL,
  actor         TEXT NOT NULL,
  action        TEXT NOT NULL,
  item_id       TEXT,
  submission_id TEXT,
  before_json   TEXT,
  after_json    TEXT,
  note          TEXT
);

-- ---------------------------------------------------------------------------
-- sync_log: one row per export (Obsidian vault, CSV, Notion payload)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sync_log (
  id        INTEGER PRIMARY KEY AUTOINCREMENT,
  timestamp TEXT NOT NULL,
  target    TEXT NOT NULL CHECK (target IN ('obsidian-vault','csv','notion-payload','notion')),
  row_count INTEGER NOT NULL,
  sha256    TEXT NOT NULL,
  result    TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- write_gate: persistent 1-row gate. Myra's owner CLI sets unlocked=1 inside a
-- single transaction and resets it to 0 before commit. Persistent triggers cannot
-- see TEMP tables, which is why this is a normal table.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS write_gate (
  id       INTEGER PRIMARY KEY CHECK (id = 1),
  unlocked INTEGER NOT NULL DEFAULT 0 CHECK (unlocked IN (0,1)),
  actor    TEXT
);
INSERT OR IGNORE INTO write_gate(id, unlocked, actor) VALUES (1, 0, NULL);

-- Guard triggers: media_items
CREATE TRIGGER IF NOT EXISTS media_items_guard_insert BEFORE INSERT ON media_items
WHEN NOT EXISTS (SELECT 1 FROM write_gate WHERE id = 1 AND unlocked = 1 AND actor = 'myra')
BEGIN
  SELECT RAISE(ABORT, 'media_items is read-only; use submit-new or Myra owner CLI');
END;

CREATE TRIGGER IF NOT EXISTS media_items_guard_update BEFORE UPDATE ON media_items
WHEN NOT EXISTS (SELECT 1 FROM write_gate WHERE id = 1 AND unlocked = 1 AND actor = 'myra')
BEGIN
  SELECT RAISE(ABORT, 'media_items is read-only; use submit-correction or Myra owner CLI');
END;

CREATE TRIGGER IF NOT EXISTS media_items_guard_delete BEFORE DELETE ON media_items
BEGIN
  SELECT RAISE(ABORT, 'media_items rows cannot be deleted; mark review_status=superseded via correction');
END;

-- review_notes: inserts only through the gate, never edited or deleted
CREATE TRIGGER IF NOT EXISTS review_notes_guard_insert BEFORE INSERT ON review_notes
WHEN NOT EXISTS (SELECT 1 FROM write_gate WHERE id = 1 AND unlocked = 1 AND actor = 'myra')
BEGIN
  SELECT RAISE(ABORT, 'review_notes is read-only; use submit-correction with a review_note');
END;
CREATE TRIGGER IF NOT EXISTS review_notes_no_update BEFORE UPDATE ON review_notes
BEGIN SELECT RAISE(ABORT, 'review_notes is append-only'); END;
CREATE TRIGGER IF NOT EXISTS review_notes_no_delete BEFORE DELETE ON review_notes
BEGIN SELECT RAISE(ABORT, 'review_notes is append-only'); END;

-- audit_log: immutable
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is immutable'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is immutable'); END;

-- submissions: intake rows are never deleted; once decided they cannot change again
CREATE TRIGGER IF NOT EXISTS submissions_no_delete BEFORE DELETE ON submissions
BEGIN SELECT RAISE(ABORT, 'submissions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS submissions_decided_frozen BEFORE UPDATE ON submissions
WHEN OLD.status <> 'pending'
BEGIN SELECT RAISE(ABORT, 'submission already decided'); END;

-- ---------------------------------------------------------------------------
-- media_fts: FTS5 over media_items searchable fields plus joined review notes.
-- unicode61 with tokenchars '-_.' keeps PPI IDs (PP-...) and filenames
-- (DJI_0179.MP4) searchable as whole tokens and by prefix.
-- ---------------------------------------------------------------------------
CREATE VIRTUAL TABLE IF NOT EXISTS media_fts USING fts5(
  item_id UNINDEXED,
  filename,
  file_path,
  original_source_path,
  description,
  project_slug,
  location_label,
  shoot_id,
  pp_id,
  shot_angle,
  tags,
  privacy_flags,
  clearance_status,
  client_status,
  qc_status,
  review_notes,
  tokenize = "unicode61 remove_diacritics 2 tokenchars '-_.'"
);

CREATE TRIGGER IF NOT EXISTS media_items_fts_ai AFTER INSERT ON media_items BEGIN
  INSERT INTO media_fts(item_id, filename, file_path, original_source_path, description, project_slug,
    location_label, shoot_id, pp_id, shot_angle, tags, privacy_flags, clearance_status, client_status,
    qc_status, review_notes)
  VALUES (NEW.item_id, NEW.filename, NEW.file_path, COALESCE(NEW.original_source_path,''), NEW.description,
    COALESCE(NEW.project_slug,''), COALESCE(NEW.location_label,''), COALESCE(NEW.shoot_id,''),
    COALESCE(NEW.pp_id,''), COALESCE(NEW.shot_angle,''), NEW.tags, NEW.privacy_flags, NEW.clearance_status,
    NEW.client_status, NEW.qc_status, '');
END;

CREATE TRIGGER IF NOT EXISTS media_items_fts_au AFTER UPDATE ON media_items BEGIN
  DELETE FROM media_fts WHERE item_id = OLD.item_id;
  INSERT INTO media_fts(item_id, filename, file_path, original_source_path, description, project_slug,
    location_label, shoot_id, pp_id, shot_angle, tags, privacy_flags, clearance_status, client_status,
    qc_status, review_notes)
  VALUES (NEW.item_id, NEW.filename, NEW.file_path, COALESCE(NEW.original_source_path,''), NEW.description,
    COALESCE(NEW.project_slug,''), COALESCE(NEW.location_label,''), COALESCE(NEW.shoot_id,''),
    COALESCE(NEW.pp_id,''), COALESCE(NEW.shot_angle,''), NEW.tags, NEW.privacy_flags, NEW.clearance_status,
    NEW.client_status, NEW.qc_status,
    COALESCE((SELECT group_concat(note, ' ') FROM review_notes WHERE item_id = NEW.item_id), ''));
END;

CREATE TRIGGER IF NOT EXISTS media_items_fts_ad AFTER DELETE ON media_items BEGIN
  DELETE FROM media_fts WHERE item_id = OLD.item_id;
END;

-- Place and shoot registries. Merged locations stay as rows so the old code remains auditable.
CREATE TABLE IF NOT EXISTS place_locations (
  location_id    TEXT PRIMARY KEY,
  normalized_key TEXT NOT NULL,
  location_label TEXT NOT NULL,
  pattern_type   INTEGER NOT NULL CHECK (pattern_type IN (1, 2)),
  created_at     TEXT NOT NULL,
  merged_into    TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_place_locations_key ON place_locations(normalized_key) WHERE merged_into IS NULL;

CREATE TABLE IF NOT EXISTS place_shoots (
  location_id TEXT NOT NULL,
  shoot_id    TEXT NOT NULL,
  year        INTEGER NOT NULL,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (location_id, year, shoot_id)
);

CREATE TRIGGER IF NOT EXISTS review_notes_fts_ai AFTER INSERT ON review_notes BEGIN
  UPDATE media_fts
     SET review_notes = COALESCE((SELECT group_concat(note, ' ') FROM review_notes WHERE item_id = NEW.item_id), '')
   WHERE item_id = NEW.item_id;
END;
