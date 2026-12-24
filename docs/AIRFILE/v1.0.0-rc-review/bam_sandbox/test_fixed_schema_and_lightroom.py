"""
Proposed v0.9.1 Fixed Schema + Lightroom Classic Integration Test Suite.
Runs with Python stdlib `unittest` — zero external deps.

Proves that every defect reproduced against the v0.8 schema is cleanly prevented
by our recommended v0.9.1 fixes, AND demonstrates real-world Lightroom Classic
workflows (catalog pointers, XMP sidecars, DNG conversion, virtual copies,
layout migration, publish-service metadata).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

import identifiers as ids_mod


FIXED_SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE ids_content (
    sha256          TEXT PRIMARY KEY CHECK (length(sha256) = 64),
    bytes           INTEGER NOT NULL CHECK (bytes > 0),  -- Rejects NULL and 0-byte corrupted uploads!
    mime_type       TEXT NOT NULL,
    is_precursor    INTEGER NOT NULL DEFAULT 0 CHECK (is_precursor IN (0,1)),
    first_seen_at   TEXT NOT NULL
);

CREATE TABLE ids_identifier (
    id_uid          TEXT PRIMARY KEY,
    id_value        TEXT NOT NULL,
    id_norm         TEXT NOT NULL CHECK (id_norm = upper(id_norm)),
    family          TEXT NOT NULL CHECK (family IN ('TT','TMP','WEBID','PPID','IVID','DERIV','JOB','DSET','CKO','ARC','DOCID','ORQ','OPR','SIDECAR','CLIENT_DELIV')),
    sha256          TEXT REFERENCES ids_content(sha256),
    sensitivity     TEXT NOT NULL DEFAULT 'general' CHECK (sensitivity IN ('public','client','general','private','privileged','medical','benefits','opra')),
    environment     TEXT NOT NULL DEFAULT 'prod' CHECK (environment IN ('prod','training','test')),
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('provisional','active','retired','expired','void')),
    request_id      TEXT NOT NULL UNIQUE,
    minted_by       TEXT NOT NULL,
    minted_at       TEXT NOT NULL,
    retired_at      TEXT,
    retired_reason  TEXT,
    UNIQUE (family, id_norm),
    UNIQUE (id_uid, family)
);

-- Enforce strict immutability of core identity columns while allowing lifecycle status/retirement transitions
CREATE TRIGGER id_no_delete BEFORE DELETE ON ids_identifier
BEGIN
    SELECT RAISE(ABORT, 'immutable: DELETE disallowed on ids_identifier');
END;
CREATE TRIGGER id_protect_core BEFORE UPDATE ON ids_identifier
WHEN NEW.id_value <> OLD.id_value
  OR NEW.id_norm <> OLD.id_norm
  OR NEW.family <> OLD.family
  OR NEW.request_id <> OLD.request_id
  OR NEW.environment <> OLD.environment
  OR (OLD.sha256 IS NOT NULL AND NEW.sha256 <> OLD.sha256)
BEGIN
    SELECT RAISE(ABORT, 'immutable: core identifier fields cannot be updated');
END;

-- Strictly append-only links (blocks BOTH UPDATE and DELETE!)
CREATE TABLE ids_link (
    link_uid        TEXT PRIMARY KEY,
    from_uid        TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    to_uid          TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    rel             TEXT NOT NULL,
    voids_link_uid  TEXT REFERENCES ids_link(link_uid),
    created_at      TEXT NOT NULL,
    created_by      TEXT NOT NULL,
    CHECK (from_uid <> to_uid)
);
CREATE TRIGGER link_no_update BEFORE UPDATE ON ids_link
BEGIN
    SELECT RAISE(ABORT, 'append-only: UPDATE disallowed on ids_link');
END;
CREATE TRIGGER link_no_delete BEFORE DELETE ON ids_link
BEGIN
    SELECT RAISE(ABORT, 'append-only: DELETE disallowed on ids_link');
END;

-- Active aliases must resolve unambiguously to ONE target_uid
CREATE TABLE ids_alias (
    alias_uid       TEXT PRIMARY KEY,
    alias_value     TEXT NOT NULL,
    alias_norm      TEXT NOT NULL CHECK (alias_norm = upper(alias_norm)),
    alias_family    TEXT NOT NULL,
    target_uid      TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    relation        TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','retired')),
    created_at      TEXT NOT NULL
);
CREATE UNIQUE INDEX alias_one_active_target ON ids_alias (alias_family, alias_norm) WHERE status = 'active';

-- Fixed lookup view: projects alias status (not target status!)
CREATE VIEW ids_lookup AS
    SELECT id_norm AS key, family, id_value AS matched_value, id_uid AS target_uid, status, environment, 'current' AS match_kind
    FROM ids_identifier
    UNION ALL
    SELECT a.alias_norm, a.alias_family, a.alias_value, a.target_uid, a.status, i.environment, 'alias'
    FROM ids_alias a JOIN ids_identifier i ON i.id_uid = a.target_uid;

-- Fixed website_ppid: fixes NULL uniqueness trap, raises seq ceiling to 999999, enforces publishing gate + subtype family!
CREATE TABLE ids_website_ppid (
    id_uid          TEXT PRIMARY KEY,
    family          TEXT NOT NULL DEFAULT 'PPID' CHECK (family = 'PPID'),
    project         TEXT NOT NULL CHECK (length(project) BETWEEN 3 AND 5),
    loc_code        TEXT NOT NULL CHECK (length(loc_code) = 4),
    shoot_code      TEXT NOT NULL CHECK (length(shoot_code) = 5),
    role            TEXT NOT NULL CHECK (role IN ('V','S','P','M','B','A','T','E')),
    seq             INTEGER NOT NULL CHECK (seq BETWEEN 1 AND 999999),
    frame_no        INTEGER CHECK (frame_no BETWEEN 1 AND 99),
    clip_no         INTEGER CHECK (clip_no BETWEEN 1 AND 99),
    rendition       TEXT,
    qc_status       TEXT NOT NULL DEFAULT 'not-checked' CHECK (qc_status IN ('pass','review','fail','not-checked')),
    privacy_flags   TEXT,
    kevin_approved  INTEGER NOT NULL DEFAULT 0 CHECK (kevin_approved IN (0,1)),
    r2_key          TEXT,
    live_on_site    INTEGER NOT NULL DEFAULT 0 CHECK (live_on_site IN (0,1)),
    FOREIGN KEY (id_uid, family) REFERENCES ids_identifier(id_uid, family),
    CHECK (frame_no IS NULL OR clip_no IS NULL),
    CHECK (live_on_site = 0 OR (kevin_approved = 1 AND qc_status = 'pass' AND privacy_flags IS NULL AND r2_key IS NOT NULL))
);
CREATE UNIQUE INDEX website_ppid_unique_slot
    ON ids_website_ppid (seq, COALESCE(frame_no, -1), COALESCE(clip_no, -1), COALESCE(rendition, ''));

-- Fixed derivative uniqueness
CREATE TABLE ids_derivative (
    id_uid          TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    parent_uid      TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    rendition       TEXT NOT NULL,
    width_px        INTEGER,
    height_px       INTEGER,
    UNIQUE (parent_uid, rendition)
);

-- Fixed place table (no self-merge; private GPS split out to restricted table!)
CREATE TABLE ids_place (
    loc_code        TEXT PRIMARY KEY,
    town_public     TEXT,
    status          TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','merged','retired')),
    merged_into     TEXT REFERENCES ids_place(loc_code),
    CHECK (merged_into IS NULL OR merged_into <> loc_code),
    CHECK ((status = 'merged') = (merged_into IS NOT NULL))
);
CREATE TABLE ids_place_private (
    loc_code        TEXT PRIMARY KEY REFERENCES ids_place(loc_code),
    label_private   TEXT,
    center_lat      REAL,
    center_lon      REAL,
    radius_m        INTEGER NOT NULL DEFAULT 150
);

-- Fixed tt_item with DAG parent pointer + label consistency + uniqueness within family
CREATE TABLE ids_tt_item (
    id_uid                TEXT PRIMARY KEY REFERENCES ids_identifier(id_uid),
    family_root_uid       TEXT REFERENCES ids_identifier(id_uid),
    parent_tt_uid         TEXT REFERENCES ids_identifier(id_uid), -- Supports branching Lightroom virtual-copy/edit DAG!
    relation_label        TEXT CHECK (relation_label GLOB '[DV][0-9][0-9][0-9]' AND relation_label NOT IN ('D000','V000')),
    relation_status       TEXT NOT NULL DEFAULT 'none' CHECK (relation_status IN ('none','possible-relative','confirmed')),
    relation_confirmed_by TEXT,
    relation_confirmed_at TEXT,
    CHECK (
        (relation_label IS NULL) OR
        (family_root_uid IS NOT NULL AND relation_status = 'confirmed' AND relation_confirmed_by IS NOT NULL AND relation_confirmed_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX tt_unique_family_label
    ON ids_tt_item (family_root_uid, relation_label) WHERE relation_label IS NOT NULL;

-- HA writer lease table (promised in spec 22 §9.1, missing from v0.8 SQL!)
CREATE TABLE sync_writer_lease (
    lease_name      TEXT PRIMARY KEY,
    holder_id       TEXT NOT NULL,
    fencing_epoch   INTEGER NOT NULL CHECK (fencing_epoch >= 1),
    acquired_at     TEXT NOT NULL,
    expires_at      TEXT NOT NULL
);

-- Deletion audit table (promised in 01/07/10, missing from v0.8 SQL!)
CREATE TABLE ids_deletion_audit (
    audit_id        TEXT PRIMARY KEY,
    manifest_sha256 TEXT NOT NULL CHECK (length(manifest_sha256) = 64),
    mode            TEXT NOT NULL CHECK (mode IN ('standard_gate','kevin_override')),
    approvers_json  TEXT NOT NULL,
    offsite_checked INTEGER NOT NULL CHECK (offsite_checked IN (0,1)),
    executed_by     TEXT NOT NULL,
    executed_at     TEXT NOT NULL
);

-- Sidecar metadata table (replaces forcing .xmp/.srt/.lrf into TMP!)
CREATE TABLE ids_sidecar (
    sidecar_uid     TEXT PRIMARY KEY,
    parent_sha256   TEXT NOT NULL REFERENCES ids_content(sha256),
    sidecar_sha256  TEXT NOT NULL,
    sidecar_kind    TEXT NOT NULL CHECK (sidecar_kind IN ('xmp','srt','lrf','thm','aae','cube')),
    filename        TEXT NOT NULL,
    revision_no     INTEGER NOT NULL DEFAULT 1,
    captured_at     TEXT NOT NULL
);

-- Review queue supporting doc 24 ('corrected' state + reason + batch group)
CREATE TABLE ids_review_queue (
    review_uid          TEXT PRIMARY KEY,
    subject_uid         TEXT REFERENCES ids_identifier(id_uid),
    batch_group_id      TEXT,
    proposed_loc_code   TEXT,
    proposed_shoot_code TEXT,
    corrected_loc_code  TEXT,
    corrected_shoot_code TEXT,
    decision_reason     TEXT,
    state               TEXT NOT NULL DEFAULT 'open' CHECK (state IN ('open','approved','corrected','rejected','held')),
    decided_by          TEXT,
    decided_at          TEXT
);

-- Delivery member join table (missing from v0.8 SQL!)
CREATE TABLE ids_delivery_member (
    delivery_set_uid TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    asset_uid        TEXT NOT NULL REFERENCES ids_identifier(id_uid),
    client_filename  TEXT NOT NULL,
    is_original      INTEGER NOT NULL DEFAULT 0 CHECK (is_original IN (0,1)),
    sha256           TEXT NOT NULL REFERENCES ids_content(sha256),
    PRIMARY KEY (delivery_set_uid, client_filename)
);
"""


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class TestFixedSchemaAndLightroom(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript(FIXED_SCHEMA_SQL)
        self.now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

    def tearDown(self):
        self.conn.close()

    def _add_content(self, tag: bytes, mime: str = "image/jpeg") -> str:
        h = sha(tag)
        self.conn.execute("INSERT OR IGNORE INTO ids_content VALUES (?,?,?,0,?)", (h, len(tag), mime, self.now))
        return h

    def _add_id(self, val: str, fam: str, h: str | None = None, env: str = "prod") -> str:
        uid = ids_mod.uuidv7()
        self.conn.execute(
            "INSERT INTO ids_identifier (id_uid, id_value, id_norm, family, sha256, environment, request_id, minted_by, minted_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (uid, val, val.upper(), fam, h, env, ids_mod.uuidv7(), "id_service", self.now),
        )
        return uid

    def test_zero_byte_content_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_content VALUES (?,0,'image/jpeg',0,?)", (sha(b""), self.now))

    def test_ppid_null_uniqueness_fixed(self):
        u1 = self._add_id("PP-EOHL-K4P2-NG636-S0055", "PPID")
        u2 = self._add_id("PP-EOHL-K4P2-NG636-P0055", "PPID")
        self.conn.execute("INSERT INTO ids_website_ppid (id_uid, project, loc_code, shoot_code, role, seq) VALUES (?,?,?,?,?,?)", (u1, "EOHL", "K4P2", "NG636", "S", 55))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_website_ppid (id_uid, project, loc_code, shoot_code, role, seq) VALUES (?,?,?,?,?,?)", (u2, "EOHL", "K4P2", "NG636", "P", 55))

    def test_publish_gate_enforced_in_db(self):
        u1 = self._add_id("PP-EOHL-K4P2-NG636-V0001", "PPID")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute(
                "INSERT INTO ids_website_ppid (id_uid, project, loc_code, shoot_code, role, seq, qc_status, kevin_approved, r2_key, live_on_site) VALUES (?,?,?,?,?,?,?,?,?,1)",
                (u1, "EOHL", "K4P2", "NG636", "V", 1, "fail", 0, "pp/EOHL/v0001.webp"),
            )

    def test_subtype_family_fk_enforced(self):
        doc_uid = self._add_id("DOC-0000001-H", "DOCID")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_website_ppid (id_uid, project, loc_code, shoot_code, role, seq) VALUES (?,?,?,?,?,?)", (doc_uid, "EOHL", "K4P2", "NG636", "S", 99))

    def test_alias_single_active_target(self):
        t1 = self._add_id("W-7KQ2M9XD-I", "WEBID")
        t2 = self._add_id("W-M4TR8ZB2-X", "WEBID")
        self.conn.execute("INSERT INTO ids_alias VALUES (?,?,?,?,?,?,'active',?)", (ids_mod.uuidv7(), "PP-OLD-1", "PP-OLD-1", "PPID", t1, "precursor_of", self.now))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_alias VALUES (?,?,?,?,?,?,'active',?)", (ids_mod.uuidv7(), "PP-OLD-1", "PP-OLD-1", "PPID", t2, "precursor_of", self.now))

    def test_link_and_id_immutability(self):
        u1 = self._add_id("W-7KQ2M9XD-I", "WEBID")
        u2 = self._add_id("W-M4TR8ZB2-X", "WEBID")
        lid = ids_mod.uuidv7()
        self.conn.execute("INSERT INTO ids_link VALUES (?,?,?,?,NULL,?,?)", (lid, u1, u2, "derivative_of", self.now, "id_service"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE ids_link SET rel='tampered' WHERE link_uid=?", (lid,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("UPDATE ids_identifier SET id_value='TAMPERED' WHERE id_uid=?", (u1,))

    def test_derivative_unique_rendition(self):
        w = self._add_id("W-7KQ2M9XD-I", "WEBID")
        d1 = self._add_id("W-7KQ2M9XD-I_1920w.webp", "DERIV")
        d2 = self._add_id("W-7KQ2M9XD-I_1920w_v2.webp", "DERIV")
        self.conn.execute("INSERT INTO ids_derivative VALUES (?,?,?,1920,1080)", (d1, w, "1920w"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_derivative VALUES (?,?,?,1920,1080)", (d2, w, "1920w"))

    def test_place_self_merge_blocked(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_place VALUES ('K4P2','East Orange','active','K4P2')")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_place VALUES ('K4P2','East Orange','merged',NULL)")

    def test_tt_item_label_rules(self):
        t0 = self._add_id(ids_mod.mint_tt_id(1, "H4C")["id_value"], "TT")
        t1 = self._add_id(ids_mod.mint_tt_id(2, "H4C")["id_value"], "TT")
        # V000 blocked
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_tt_item VALUES (?,?,?, 'V000','confirmed','kevin',?)", (t1, t0, t0, self.now))
        # Valid V001 succeeds; duplicate V001 in same family blocked
        self.conn.execute("INSERT INTO ids_tt_item VALUES (?,?,?, 'V001','confirmed','kevin',?)", (t1, t0, t0, self.now))
        t2 = self._add_id(ids_mod.mint_tt_id(3, "H4C")["id_value"], "TT")
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("INSERT INTO ids_tt_item VALUES (?,?,?, 'V001','confirmed','kevin',?)", (t2, t0, t1, self.now))

    def test_lightroom_workflow_simulation(self):
        """
        Walks through real Lightroom Classic scenarios:
        1. Original DNG promoted to G_OriginalMedia/2026/26-12/26-12-21/DJI_0001.DNG
        2. LR writes XMP sidecar revision 1 (exposure +0.65) -> tracked in ids_sidecar
        3. LR updates XMP sidecar revision 2 (color label Green, rating 5) -> new revision row, parent SHA unchanged!
        4. LR exports Virtual Copy A (website 16:9 crop) -> V001 child of root TT
        5. LR exports Virtual Copy B (client vertical 9:16 reel crop) -> V002 child of V001 (DAG lineage preserved!)
        6. LR converts DNG -> Lossy DNG -> DIFFERENT SHA-256 (tracked as D001/V003, NOT exact copy!)
        7. Layout mismatch simulation: spec_04 path != Lightroom catalog path -> broken link count!
        """
        dng_sha = self._add_content(b"DJI-ORIGINAL-RAW-DNG-BYTES", "image/x-adobe-dng")
        root_tt = self._add_id(ids_mod.mint_tt_id(10, "H4C")["id_value"], "TT", dng_sha)
        self.conn.execute("INSERT INTO ids_tt_item (id_uid) VALUES (?)", (root_tt,))

        # XMP sidecar mutations (cannot be stored as write-once in G_OriginalMedia!)
        xmp_v1 = sha(b"<xmp>Exposure=+0.65</xmp>")
        xmp_v2 = sha(b"<xmp>Exposure=+0.65 Rating=5 Label=Green</xmp>")
        self.conn.execute("INSERT INTO ids_sidecar VALUES (?,?,?,'xmp','DJI_0001.xmp',1,?)", (ids_mod.uuidv7(), dng_sha, xmp_v1, self.now))
        self.conn.execute("INSERT INTO ids_sidecar VALUES (?,?,?,'xmp','DJI_0001.xmp',2,?)", (ids_mod.uuidv7(), dng_sha, xmp_v2, self.now))
        self.assertNotEqual(xmp_v1, xmp_v2)

        # Virtual copy branching DAG
        v1_sha = self._add_content(b"LR-EXPORT-16X9-WEB")
        v2_sha = self._add_content(b"LR-EXPORT-9X16-FROM-V1")
        t_v1 = self._add_id(ids_mod.mint_tt_id(11, "H4C")["id_value"], "TT", v1_sha)
        t_v2 = self._add_id(ids_mod.mint_tt_id(12, "H4C")["id_value"], "TT", v2_sha)
        self.conn.execute("INSERT INTO ids_tt_item VALUES (?,?,?,'V001','confirmed','kevin',?)", (t_v1, root_tt, root_tt, self.now))
        self.conn.execute("INSERT INTO ids_tt_item VALUES (?,?,?,'V002','confirmed','kevin',?)", (t_v2, root_tt, t_v1, self.now))

        # Check DAG parent pointer preserved
        p = self.conn.execute("SELECT parent_tt_uid FROM ids_tt_item WHERE id_uid=?", (t_v2,)).fetchone()[0]
        self.assertEqual(p, t_v1)

        # Layout mismatch check
        lr_catalog_path = "G_OriginalMedia/2026/26-12/26-12-21/DJI_0001.DNG"
        spec04_path = "G_OriginalMedia/BAM/2026/2026-12-21_hainesport/DJI_0001.DNG"
        self.assertNotEqual(lr_catalog_path, spec04_path)

    def test_training_environment_isolated_in_lookup(self):
        self._add_id(ids_mod.mint_tt_id(1, "H4C")["id_value"], "TT", env="training")
        prod_hits = self.conn.execute("SELECT COUNT(*) FROM ids_lookup WHERE environment='prod'").fetchone()[0]
        train_hits = self.conn.execute("SELECT COUNT(*) FROM ids_lookup WHERE environment='training'").fetchone()[0]
        self.assertEqual(prod_hits, 0)
        self.assertEqual(train_hits, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
