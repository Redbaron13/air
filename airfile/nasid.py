#!/usr/bin/env python3
"""NASID & CATID v1.0 — immutable NAS file IDs decoupled from editable category tags.

Locked spec (2026-12-29):
- NASID: `N-{T}-{UUID6}-{SEQ6}-{C}` (19 chars, ISO 7064 Mod 37,36, per-file-type counter).
- CATID: `{OWNER}-{SCOPE}` (editable allow-list in `catids`, e.g. `SHU-INDL7550`, `KB-TAX-TY25`).
- Tax Year Rule (T2): `TAX-TY{YY}` ALWAYS encodes the Tax Year, never Filing Year.
- Hybrid Filenames:
  - M1 (originals): untouched human filename; MUST be tagged with >=1 active CATID
    (optional non-destructive `.air.json` sidecar preserves original SHA-256).
  - M2 (managed copies): auto-generated `<stem>__<NASID><ext>` with 240-char path guard.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from airfile.v1_ids import iso7064_mod37_36_verify, with_check_mod37_36
except (ImportError, ModuleNotFoundError):
    import sys as _sys
    _dir = str(Path(__file__).resolve().parent)
    if _dir not in _sys.path:
        _sys.path.insert(0, _dir)
    from v1_ids import iso7064_mod37_36_verify, with_check_mod37_36  # type: ignore[no-redef]

NASID_MAX_SEQ = 999_999
MAX_MANAGED_PATH = 240
NASID_RE = re.compile(r"^N-([DSPIVACEKBX])-([0-9A-F]{6})-([0-9]{6})-([0-9A-Z])$")
OWNER_RE = re.compile(r"^[A-Z]{2,4}$")
RESERVED_OWNERS = frozenset({"DOC", "ORQ", "OPR", "ARC", "CKO", "TMP", "WEB", "PP", "TT"})
SENSITIVE_SCOPES = frozenset({"MED", "BEN", "LGL", "FIN", "OPRA"})

EXT_TO_TYPE: dict[str, str] = {
    # D: Document / text / PDF
    ".pdf": "D", ".docx": "D", ".doc": "D", ".txt": "D", ".md": "D", ".rtf": "D", ".odt": "D",
    # S: Spreadsheet / tabular
    ".xlsx": "S", ".xls": "S", ".csv": "S", ".ods": "S", ".parquet": "S",
    # P: Presentation / deck
    ".pptx": "P", ".ppt": "P", ".key": "P", ".odp": "P",
    # I: Image / still / graphic
    ".jpg": "I", ".jpeg": "I", ".png": "I", ".heic": "I", ".dng": "I", ".tif": "I", ".tiff": "I",
    ".svg": "I", ".webp": "I", ".psd": "I",
    # V: Video / motion
    ".mp4": "V", ".mov": "V", ".mkv": "V", ".avi": "V", ".mxf": "V",
    # A: Audio / music
    ".mp3": "A", ".wav": "A", ".flac": "A", ".m4a": "A", ".aac": "A", ".ogg": "A",
    # C: Container / archive
    ".zip": "C", ".tar": "C", ".gz": "C", ".7z": "C", ".iso": "C", ".pst": "C", ".mbox": "C",
    # E: Email / message
    ".eml": "E", ".msg": "E",
    # K: Code / config / structured
    ".py": "K", ".ts": "K", ".js": "K", ".json": "K", ".yaml": "K", ".yml": "K", ".sql": "K", ".html": "K",
    # B: Binary / installer / CAD
    ".exe": "B", ".dmg": "B", ".pkg": "B", ".msi": "B", ".stl": "B", ".obj": "B", ".glb": "B", ".db": "B",
}
VALID_FILE_TYPES = frozenset({"D", "S", "P", "I", "V", "A", "C", "E", "K", "B", "X"})

STARTER_OWNERS: tuple[tuple[str, str, str], ...] = (
    ("KB", "Kevin Baron — Personal", "K_Personal"),
    ("BAM", "Baron Aerial Media LLC", "B_BAM"),
    ("RBR", "Red Baron Rides", "V_Ventures"),
    ("WBRB", "Works By Red Baron", "V_Ventures"),
    ("SHU", "Seton Hall University", "E_Education"),
    ("RU", "Rutgers University", "E_Education"),
    ("EDU", "Other Schooling & Certifications", "E_Education"),
    ("OPH", "OPRAHouse (never OPR; strictly separate from R_OPRA)", "V_Ventures"),
    ("EST", "Estate Inventory / App", "V_Ventures"),
    ("DEV", "Software / Development", "D_Development"),
    ("INF", "Infrastructure / Homelab", "I_Infrastructure"),
)

# (catid, owner, scope, label, default_nas_folder, default_cloud_ai_allowed)
# Decision 3A clarification: `default_cloud_b_allowed` governs external Cloud AI / public R2
# ONLY (never B2 backup). ALL durable files default to `backup_b2_encrypted = true` (restic + 60d lock).
STARTER_CATIDS: tuple[tuple[str, str, str, str, str, int], ...] = (
    ("KB-TAX-GEN", "KB", "TAX-GEN", "Kevin Tax — Multi-Year / General", "K_Personal/Taxes/General", 0),
    ("KB-TAX-TY25", "KB", "TAX-TY25", "Kevin Tax Year 2025 (never filing year)", "K_Personal/Taxes/TY25", 0),
    ("KB-TAX-TY26", "KB", "TAX-TY26", "Kevin Tax Year 2026 (never filing year)", "K_Personal/Taxes/TY26", 0),
    ("KB-FIN", "KB", "FIN", "Kevin Finance & Banking", "K_Personal/Finance", 0),
    ("KB-LGL", "KB", "LGL", "Kevin Legal", "K_Personal/Legal", 0),
    ("KB-MED", "KB", "MED", "Kevin Medical & Health", "K_Personal/Medical", 0),
    ("KB-BEN", "KB", "BEN", "Kevin Benefits & Insurance", "K_Personal/Benefits", 0),
    ("KB-GEN", "KB", "GEN", "Kevin General / Uncategorized", "K_Personal/General", 0),
    ("KB-MUS", "KB", "MUS", "Kevin Music & Audio", "K_Personal/Music", 1),
    ("KB-PHO", "KB", "PHO", "Kevin Personal Photos/Videos", "K_Personal/Photos", 0),
    ("KB-SYS", "KB", "SYS", "Kevin System / Installers", "K_Personal/System", 0),
    ("BAM-TAX-GEN", "BAM", "TAX-GEN", "BAM Tax — Multi-Year / General", "B_BAM/Taxes/General", 0),
    ("BAM-TAX-TY25", "BAM", "TAX-TY25", "BAM Tax Year 2025", "B_BAM/Taxes/TY25", 0),
    ("BAM-FIN", "BAM", "FIN", "BAM Finance & Bookkeeping", "B_BAM/Finance", 0),
    ("BAM-LGL", "BAM", "LGL", "BAM Legal & Contracts", "B_BAM/Legal", 0),
    ("BAM-MKT", "BAM", "MKT", "BAM Marketing & Branding", "B_BAM/Marketing", 1),
    ("BAM-OPS", "BAM", "OPS", "BAM Operations & SOPs", "B_BAM/Operations", 0),
    ("BAM-PRJ", "BAM", "PRJ", "BAM Projects & Templates", "B_BAM/Projects", 0),
    ("BAM-SYS", "BAM", "SYS", "BAM System / Installers", "B_BAM/System", 0),
    ("RBR-FIN", "RBR", "FIN", "Red Baron Rides Finance", "V_Ventures/RBR/Finance", 0),
    ("RBR-MKT", "RBR", "MKT", "Red Baron Rides Marketing", "V_Ventures/RBR/Marketing", 1),
    ("RBR-OPS", "RBR", "OPS", "Red Baron Rides Operations", "V_Ventures/RBR/Operations", 0),
    ("WBRB-FIN", "WBRB", "FIN", "Works By Red Baron Finance", "V_Ventures/WBRB/Finance", 0),
    ("WBRB-MKT", "WBRB", "MKT", "Works By Red Baron Marketing", "V_Ventures/WBRB/Marketing", 1),
    ("WBRB-PRJ", "WBRB", "PRJ", "Works By Red Baron Projects", "V_Ventures/WBRB/Projects", 0),
    ("OPH-GEN", "OPH", "GEN", "OPRAHouse General (NOT R_OPRA)", "V_Ventures/OPRAHouse/General", 0),
    ("EST-GEN", "EST", "GEN", "Estate Inventory General", "V_Ventures/Estate/General", 0),
    ("SHU-EDU", "SHU", "EDU", "Seton Hall — General Education", "E_Education/SetonHall/General", 0),
    ("SHU-FIN", "SHU", "FIN", "Seton Hall — Tuition & Aid", "E_Education/SetonHall/Finance", 0),
    ("SHU-GEN", "SHU", "GEN", "Seton Hall — General Admin", "E_Education/SetonHall/Admin", 0),
    ("RU-GEN", "RU", "GEN", "Rutgers University — General", "E_Education/Rutgers/General", 0),
    ("EDU-GEN", "EDU", "GEN", "Other Schooling & Certifications", "E_Education/Other/General", 0),
)

DDL = """
CREATE TABLE IF NOT EXISTS owners (
    owner_code TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    default_nas_share TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS catids (
    catid TEXT PRIMARY KEY,
    owner_code TEXT NOT NULL REFERENCES owners(owner_code),
    scope_code TEXT NOT NULL,
    label TEXT NOT NULL,
    default_nas_folder TEXT NOT NULL DEFAULT '',
    default_cloud_b_allowed INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nasid_counters (
    file_type TEXT PRIMARY KEY,
    next_val INTEGER NOT NULL CHECK (next_val >= 1)
);

CREATE TABLE IF NOT EXISTS items (
    nasid TEXT PRIMARY KEY,
    biz_uid TEXT NOT NULL UNIQUE,
    file_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    nas_share TEXT NOT NULL,
    nas_rel_path TEXT NOT NULL,
    managed_copy_path TEXT,
    byte_size INTEGER NOT NULL CHECK (byte_size >= 0),
    tax_year INTEGER,
    filing_date TEXT,
    cloud_b_allowed INTEGER NOT NULL DEFAULT 0,
    backup_b2_required INTEGER NOT NULL DEFAULT 1,
    backup_b2_encrypted INTEGER NOT NULL DEFAULT 0,
    sidecar_path TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_items_sha256 ON items(sha256);
CREATE INDEX IF NOT EXISTS ix_items_filename ON items(original_filename);

CREATE TABLE IF NOT EXISTS item_catids (
    nasid TEXT NOT NULL REFERENCES items(nasid),
    catid TEXT NOT NULL REFERENCES catids(catid),
    is_primary INTEGER NOT NULL DEFAULT 0,
    assigned_by TEXT NOT NULL DEFAULT 'kevin',
    assigned_at TEXT NOT NULL,
    PRIMARY KEY (nasid, catid)
);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def uuid7_hex() -> str:
    """RFC 9562 UUIDv7 as 32 uppercase hex chars (pure stdlib)."""
    ms = time.time_ns() // 1_000_000
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    val = ((ms & ((1 << 48) - 1)) << 80) | (0x7 << 76) | (rand_a << 64) | (0x2 << 62) | rand_b
    return f"{val:032X}"


def tail6_uuid7(uid_hex: str) -> str:
    cleaned = uid_hex.replace("-", "").upper()
    if not re.fullmatch(r"[0-9A-F]{32}", cleaned):
        raise ValueError(f"Invalid UUID hex: {uid_hex!r}")
    return cleaned[-6:]


def classify_extension(filename: str) -> str:
    name = filename.lower()
    if name.endswith(".tar.gz") or name.endswith(".tar.bz2") or name.endswith(".tar.xz"):
        return "C"
    ext = Path(name).suffix.lower()
    return EXT_TO_TYPE.get(ext, "X")


def mint_nasid(file_type: str, seq_val: int, uid_hex: str | None = None) -> tuple[str, str]:
    """Mint locked 19-char `N-{T}-{UUID6}-{SEQ6}-{C}` (returns `(nasid, biz_uid_hex)`)."""
    ft = file_type.upper()
    if ft not in VALID_FILE_TYPES:
        raise ValueError(f"Invalid NASID file type: {file_type!r}")
    if seq_val < 1 or seq_val > NASID_MAX_SEQ:
        raise ValueError(f"NASID sequence out of range: {seq_val} (1..{NASID_MAX_SEQ})")
    uid = (uid_hex or uuid7_hex()).replace("-", "").upper()
    tail6 = tail6_uuid7(uid)
    nasid = with_check_mod37_36(f"N-{ft}-{tail6}-{seq_val:06d}")
    return nasid, uid


def validate_nasid(nasid: str) -> bool:
    m = NASID_RE.fullmatch(nasid)
    if not m:
        return False
    if int(m.group(3)) < 1:
        return False
    return iso7064_mod37_36_verify(nasid)


def normalize_owner(owner: str) -> str:
    code = (owner or "").strip().upper()
    if not OWNER_RE.fullmatch(code):
        raise ValueError(f"Owner code must be 2-4 uppercase A-Z letters: {owner!r}")
    if code in RESERVED_OWNERS:
        raise ValueError(f"Owner code {code!r} is reserved (conflicts with AIR protocol prefix).")
    return code


def normalize_scope(scope: str) -> str:
    """Normalize scope: preserves T2 `TAX-TY{YY}` / `TAX-GEN`; strips spaces/hyphens for course IDs."""
    raw = (scope or "").strip().upper()
    if raw == "TAX-GEN":
        return "TAX-GEN"
    m_ty = re.fullmatch(r"TAX[-\s]?TY(\d{2})", raw)
    if m_ty:
        return f"TAX-TY{m_ty.group(1)}"
    compact = re.sub(r"[\s_-]+", "", raw)
    if not re.fullmatch(r"[A-Z0-9]{2,10}", compact):
        raise ValueError(f"Invalid CATID scope: {scope!r}")
    return compact


def normalize_catid(owner: str, scope: str) -> tuple[str, str, str]:
    ow = normalize_owner(owner)
    sc = normalize_scope(scope)
    return f"{ow}-{sc}", ow, sc


def is_sensitive_scope(scope: str) -> bool:
    return scope in SENSITIVE_SCOPES or scope.startswith("TAX-")


def managed_copy_filename(
    original_name: str,
    nasid: str,
    *,
    target_dir: str | Path | None = None,
    max_path: int = MAX_MANAGED_PATH,
) -> str:
    """Locked Hybrid M2 rule: `<stem>__<NASID><ext>` with Windows `max_path` guard.

    Never truncates `__<NASID><ext>`; truncates `<stem>` cleanly if full path > `max_path`.
    """
    if not validate_nasid(nasid):
        raise ValueError(f"Invalid NASID: {nasid!r}")
    p = Path(original_name)
    name_l = p.name.lower()
    if name_l.endswith(".tar.gz"):
        stem, ext = p.name[:-7], p.name[-7:]
    else:
        stem, ext = p.stem, p.suffix
    suffix = f"__{nasid}{ext}"
    if target_dir is None:
        return f"{stem}{suffix}"
    dir_str = str(target_dir).rstrip("/\\")
    sep_len = 1 if dir_str else 0
    budget = max_path - len(dir_str) - sep_len - len(suffix)
    if budget < 1:
        raise ValueError(f"Target directory leaves no room for M2 filename within {max_path} chars.")
    trimmed = stem[:budget].rstrip(" ._-")
    if not trimmed:
        trimmed = stem[:budget]
    return f"{trimmed}{suffix}"


def _sha256_file(path: Path) -> tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


class NasRegistry:
    """SQLite registry implementing NASID & CATID v1.0 (pure stdlib)."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(DDL)
        self._migrate_schema()
        self._seed_defaults()

    def _migrate_schema(self) -> None:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(items)").fetchall()}
            for col, ddl_def in (
                ("backup_b2_required", "INTEGER NOT NULL DEFAULT 1"),
                ("backup_b2_encrypted", "INTEGER NOT NULL DEFAULT 0"),
            ):
                if col not in cols:
                    try:
                        self.conn.execute(f"ALTER TABLE items ADD COLUMN {col} {ddl_def}")
                    except sqlite3.OperationalError as exc:
                        if "duplicate column" not in str(exc).lower():
                            raise
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def close(self) -> None:
        self.conn.close()

    def _seed_defaults(self) -> None:
        ts = _now_iso()
        with self.conn:
            for code, label, share in STARTER_OWNERS:
                self.conn.execute(
                    "INSERT OR IGNORE INTO owners(owner_code, label, default_nas_share, active, updated_at) VALUES (?,?,?,1,?)",
                    (code, label, share, ts),
                )
                if share:
                    # Backfill empty default_nas_share on upgraded registries without overwriting user edits.
                    self.conn.execute(
                        "UPDATE owners SET default_nas_share=?, updated_at=? WHERE owner_code=? AND default_nas_share=''",
                        (share, ts, code),
                    )
            for catid, ow, sc, label, folder, cloud_ok in STARTER_CATIDS:
                self.conn.execute(
                    "INSERT OR IGNORE INTO catids(catid, owner_code, scope_code, label, default_nas_folder, default_cloud_b_allowed, active, updated_at) "
                    "VALUES (?,?,?,?,?,?,1,?)",
                    (catid, ow, sc, label, folder, cloud_ok, ts),
                )
                if folder:
                    # Backfill empty default_nas_folder on upgraded registries without overwriting user edits.
                    self.conn.execute(
                        "UPDATE catids SET default_nas_folder=?, updated_at=? WHERE catid=? AND default_nas_folder=''",
                        (folder, ts, catid),
                    )
            # Ensure sensitive scopes never remain cloud-enabled on existing starter rows or items.
            for sc in SENSITIVE_SCOPES:
                self.conn.execute(
                    "UPDATE catids SET default_cloud_b_allowed=0, updated_at=? WHERE (scope_code=? OR scope_code LIKE 'TAX-%') AND default_cloud_b_allowed=1",
                    (ts, sc),
                )
            self.conn.execute(
                """
                UPDATE items SET cloud_b_allowed=0
                WHERE cloud_b_allowed=1 AND EXISTS (
                    SELECT 1 FROM item_catids ic
                    JOIN catids c ON c.catid = ic.catid
                    WHERE ic.nasid = items.nasid
                      AND (c.scope_code IN ('MED','BEN','LGL','FIN','OPRA') OR c.scope_code LIKE 'TAX-%')
                )
                """
            )

    # --- Editable Owner & CATID Admin Interface (#6) ---
    def upsert_owner(self, owner_code: str, label: str, default_nas_share: str = "", active: bool = True) -> dict[str, Any]:
        code = normalize_owner(owner_code)
        if not label.strip():
            raise ValueError("Owner label is required.")
        ts = _now_iso()
        with self.conn:
            self.conn.execute(
                "INSERT INTO owners(owner_code, label, default_nas_share, active, updated_at) VALUES (?,?,?,?,?) "
                "ON CONFLICT(owner_code) DO UPDATE SET label=excluded.label, default_nas_share=excluded.default_nas_share, active=excluded.active, updated_at=excluded.updated_at",
                (code, label.strip(), default_nas_share.strip(), int(active), ts),
            )
        return dict(self.conn.execute("SELECT * FROM owners WHERE owner_code=?", (code,)).fetchone())

    def upsert_catid(
        self,
        owner_code: str,
        scope_code: str,
        label: str,
        *,
        default_nas_folder: str = "",
        default_cloud_b_allowed: bool | None = None,
        active: bool = True,
    ) -> dict[str, Any]:
        catid, ow, sc = normalize_catid(owner_code, scope_code)
        if not label.strip():
            raise ValueError("CATID label is required.")
        if not self.conn.execute("SELECT 1 FROM owners WHERE owner_code=?", (ow,)).fetchone():
            raise ValueError(f"Unknown owner {ow!r}; add it first via upsert_owner().")
        cloud_ok = (not is_sensitive_scope(sc)) if default_cloud_b_allowed is None else bool(default_cloud_b_allowed)
        ts = _now_iso()
        with self.conn:
            self.conn.execute(
                "INSERT INTO catids(catid, owner_code, scope_code, label, default_nas_folder, default_cloud_b_allowed, active, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?) "
                "ON CONFLICT(catid) DO UPDATE SET label=excluded.label, default_nas_folder=excluded.default_nas_folder, "
                "default_cloud_b_allowed=excluded.default_cloud_b_allowed, active=excluded.active, updated_at=excluded.updated_at",
                (catid, ow, sc, label.strip(), default_nas_folder.strip(), int(cloud_ok), int(active), ts),
            )
        return dict(self.conn.execute("SELECT * FROM catids WHERE catid=?", (catid,)).fetchone())

    def set_catid_active(self, catid: str, active: bool) -> dict[str, Any]:
        cid = catid.strip().upper()
        with self.conn:
            cur = self.conn.execute("UPDATE catids SET active=?, updated_at=? WHERE catid=?", (int(active), _now_iso(), cid))
            if cur.rowcount == 0:
                raise ValueError(f"Unknown CATID: {catid!r}")
        return dict(self.conn.execute("SELECT * FROM catids WHERE catid=?", (cid,)).fetchone())

    def list_owners(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        if include_inactive:
            rows = self.conn.execute("SELECT * FROM owners ORDER BY owner_code").fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM owners WHERE active=1 ORDER BY owner_code").fetchall()
        return [dict(r) for r in rows]

    def list_catids(self, include_inactive: bool = False) -> list[dict[str, Any]]:
        if include_inactive:
            rows = self.conn.execute("SELECT * FROM catids ORDER BY catid").fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM catids WHERE active=1 ORDER BY catid").fetchall()
        return [dict(r) for r in rows]

    # --- Original M1 Registration & Tagging ---
    def _next_seq(self, file_type: str) -> int:
        row = self.conn.execute("SELECT next_val FROM nasid_counters WHERE file_type=?", (file_type,)).fetchone()
        val = int(row["next_val"]) if row else 1
        if val > NASID_MAX_SEQ:
            raise ValueError(f"NASID counter exhausted for type {file_type}")
        self.conn.execute(
            "INSERT INTO nasid_counters(file_type, next_val) VALUES (?,?) "
            "ON CONFLICT(file_type) DO UPDATE SET next_val=excluded.next_val",
            (file_type, val + 1),
        )
        return val

    def register_original(
        self,
        file_path: Path,
        *,
        nas_share: str,
        nas_rel_path: str,
        catids: list[str],
        write_sidecar: bool = True,
        tax_year: int | None = None,
        filing_date: str | None = None,
        assigned_by: str = "kevin",
    ) -> dict[str, Any]:
        """Register an untouched M1 original (MUST supply >=1 active CATID)."""
        src = Path(file_path)
        if not src.is_file():
            raise FileNotFoundError(src)
        cleaned_cats = [c.strip().upper() for c in catids if c.strip()]
        if not cleaned_cats:
            raise ValueError("M1 original MUST be tagged with at least one active CATID.")
        cat_rows = []
        for cid in cleaned_cats:
            row = self.conn.execute("SELECT * FROM catids WHERE catid=? AND active=1", (cid,)).fetchone()
            if not row:
                raise ValueError(f"CATID {cid!r} does not exist or is inactive.")
            cat_rows.append(dict(row))
        sha256, byte_size = _sha256_file(src)
        ft = classify_extension(src.name)
        cloud_ok = all(bool(r["default_cloud_b_allowed"]) for r in cat_rows)
        if any(is_sensitive_scope(r["scope_code"]) for r in cat_rows):
            cloud_ok = False
        ts = _now_iso()
        with self.conn:
            seq = self._next_seq(ft)
            nasid, uid = mint_nasid(ft, seq)
            sidecar_path = None
            if write_sidecar:
                sc_file = src.parent / f"{src.name}.air.json"
                sidecar_path = str(sc_file)
            self.conn.execute(
                "INSERT INTO items(nasid, biz_uid, file_type, sha256, original_filename, nas_share, nas_rel_path, "
                "managed_copy_path, byte_size, tax_year, filing_date, cloud_b_allowed, backup_b2_required, backup_b2_encrypted, sidecar_path, created_at) "
                "VALUES (?,?,?,?,?,?,?,NULL,?,?,?,?,1,0,?,?)",
                (nasid, uid, ft, sha256, src.name, nas_share, nas_rel_path, byte_size, tax_year, filing_date, int(cloud_ok), sidecar_path, ts),
            )
            for idx, cid in enumerate(cleaned_cats):
                self.conn.execute(
                    "INSERT INTO item_catids(nasid, catid, is_primary, assigned_by, assigned_at) VALUES (?,?,?,?,?)",
                    (nasid, cid, 1 if idx == 0 else 0, assigned_by, ts),
                )
        if write_sidecar:
            payload = {
                "schema": "air-nasid-sidecar/v1",
                "nasid": nasid,
                "biz_uid": uid,
                "file_type": ft,
                "sha256": sha256,
                "original_filename": src.name,
                "nas_share": nas_share,
                "nas_rel_path": nas_rel_path,
                "catids": cleaned_cats,
                "tax_year": tax_year,
                "filing_date": filing_date,
                "created_at": ts,
            }
            (src.parent / f"{src.name}.air.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        return self.lookup(nasid)[0]

    def _recompute_cloud_allowed(self, nasid: str) -> bool:
        rows = self.conn.execute(
            "SELECT c.scope_code, c.default_cloud_b_allowed FROM item_catids ic "
            "JOIN catids c ON c.catid = ic.catid WHERE ic.nasid=?",
            (nasid,),
        ).fetchall()
        cloud_ok = bool(rows) and all(bool(r["default_cloud_b_allowed"]) for r in rows)
        if any(is_sensitive_scope(r["scope_code"]) for r in rows):
            cloud_ok = False
        return cloud_ok

    def attach_catid(self, nasid: str, catid: str, *, assigned_by: str = "kevin") -> dict[str, Any]:
        nid = nasid.strip().upper()
        cid = catid.strip().upper()
        if not self.conn.execute("SELECT 1 FROM items WHERE nasid=?", (nid,)).fetchone():
            raise ValueError(f"Unknown NASID: {nasid!r}")
        if not self.conn.execute("SELECT 1 FROM catids WHERE catid=? AND active=1", (cid,)).fetchone():
            raise ValueError(f"Unknown or inactive CATID: {catid!r}")
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO item_catids(nasid, catid, is_primary, assigned_by, assigned_at) VALUES (?,?,0,?,?)",
                (nid, cid, assigned_by, _now_iso()),
            )
            cloud_ok = self._recompute_cloud_allowed(nid)
            self.conn.execute("UPDATE items SET cloud_b_allowed=? WHERE nasid=?", (int(cloud_ok), nid))
        return self.lookup(nid)[0]

    def mark_backup_verified(self, nasid: str, verified: bool = True) -> dict[str, Any]:
        """Set `backup_b2_encrypted` ONLY after a verified encrypted restic/B2 snapshot."""
        nid = nasid.strip().upper()
        with self.conn:
            cur = self.conn.execute("UPDATE items SET backup_b2_encrypted=? WHERE nasid=?", (int(bool(verified)), nid))
            if cur.rowcount == 0:
                raise ValueError(f"Unknown NASID: {nasid!r}")
        return self.lookup(nid)[0]

    def lookup(self, query: str) -> list[dict[str, Any]]:
        """Search by NASID, CATID, SHA-256, filename, or NAS path."""
        q = (query or "").strip()
        if not q:
            return []
        qu = q.upper()
        like = f"%{q}%"
        rows = self.conn.execute(
            """
            SELECT DISTINCT i.* FROM items i
            LEFT JOIN item_catids ic ON ic.nasid = i.nasid
            WHERE i.nasid = ?
               OR UPPER(ic.catid) = ?
               OR LOWER(i.sha256) = LOWER(?)
               OR i.original_filename LIKE ?
               OR i.nas_rel_path LIKE ?
               OR COALESCE(i.managed_copy_path, '') LIKE ?
            ORDER BY i.created_at, i.nasid
            """,
            (qu, qu, q, like, like, like),
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["catids"] = [
                c["catid"] for c in self.conn.execute(
                    "SELECT catid FROM item_catids WHERE nasid=? ORDER BY is_primary DESC, catid", (item["nasid"],)
                ).fetchall()
            ]
            item["cloud_b_allowed"] = self._recompute_cloud_allowed(item["nasid"])
            item["cloud_ai_allowed"] = item["cloud_b_allowed"]
            item["backup_b2_required"] = bool(item.get("backup_b2_required", 1))
            item["backup_b2_encrypted"] = bool(item.get("backup_b2_encrypted", 0))
            out.append(item)
        return out


def write_os_metadata(file_path: Path, nasid: str, catids: list[str]) -> dict[str, Any]:
    """Attach NASID/CATID via OS metadata WITHOUT modifying file bytes or SHA-256.

    - Linux/macOS: extended attributes `user.air.nasid` & `user.air.catids` via `os.setxattr`.
    - Windows NTFS: Alternate Data Stream `<file>:air.json`.
    Falls back gracefully on unsupported filesystems (e.g., exFAT/FAT32).
    """
    p = Path(file_path)
    if not p.is_file():
        raise FileNotFoundError(p)
    payload = json.dumps({"nasid": nasid, "catids": catids}, separators=(",", ":")).encode("utf-8")
    if hasattr(os, "setxattr"):
        try:
            os.setxattr(p, "user.air.nasid", nasid.encode("ascii"))
            os.setxattr(p, "user.air.catids", ",".join(catids).encode("utf-8"))
            return {"written": True, "method": "xattr"}
        except OSError as exc:
            return {"written": False, "method": "xattr", "reason": str(exc)}
    if os.name == "nt":
        try:
            ads = Path(str(p) + ":air.json")
            ads.write_bytes(payload)
            return {"written": True, "method": "ntfs_ads"}
        except OSError as exc:
            return {"written": False, "method": "ntfs_ads", "reason": str(exc)}
    return {"written": False, "method": "none", "reason": "filesystem does not support xattr/ADS"}


def create_managed_copy_file(reg: "NasRegistry", nasid: str, source_path: Path, dest_dir: Path, *, max_path: int = MAX_MANAGED_PATH) -> dict[str, Any]:
    """Copy an M1 original to an auto-named M2 managed copy, verify SHA-256, and record its path."""
    found = reg.lookup(nasid)
    if not found:
        raise ValueError(f"Unknown NASID: {nasid!r}")
    item = found[0]
    src = Path(source_path)
    if not src.is_file():
        raise FileNotFoundError(src)
    src_sha, _ = _sha256_file(src)
    if src_sha != item["sha256"]:
        raise ValueError("Source bytes do not match registered SHA-256; refusing managed copy.")
    dst_dir = Path(dest_dir)
    dst_dir.mkdir(parents=True, exist_ok=True)
    name = managed_copy_filename(item["original_filename"], item["nasid"], target_dir=dst_dir, max_path=max_path)
    dst = dst_dir / name
    shutil.copy2(src, dst)
    dst_sha, _ = _sha256_file(dst)
    if dst_sha != src_sha:
        dst.unlink(missing_ok=True)
        raise RuntimeError("Managed copy SHA-256 readback mismatch; copy removed.")
    with reg.conn:
        reg.conn.execute("UPDATE items SET managed_copy_path=? WHERE nasid=?", (str(dst.resolve()), item["nasid"]))
    return reg.lookup(item["nasid"])[0]


def _safe_nas_subpath(entry: str) -> str:
    raw = (entry or "").strip().replace("\\", "/")
    if not raw:
        return ""
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValueError(f"Absolute path not allowed in default_nas_folder: {entry!r}")
    parts = [p for p in raw.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError(f"Path traversal ('..') not allowed in default_nas_folder: {entry!r}")
    return "/".join(parts)


def _write_pointer_exclusive(ptr: Path, payload: bytes) -> bool:
    """Atomically create `.airlink.json` without following symlinks or overwriting existing paths."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(ptr), flags, 0o644)
    except FileExistsError:
        return False
    try:
        os.write(fd, payload)
    finally:
        os.close(fd)
    return True


def create_secondary_links(
    reg: "NasRegistry",
    nasid: str,
    nas_root: Path,
    *,
    max_path: int = MAX_MANAGED_PATH,
) -> dict[str, Any]:
    """Decision 5B-Link: place lightweight links in secondary CATID folders -> canonical M2 copy.

    Uses relative symlinks where the OS/filesystem permits (Linux/macOS/btrfs, Windows Dev Mode);
    falls back cleanly to an exclusive, symlink-safe `<M2_name>.airlink.json` pointer storing a
    path relative to `nas_root` on unprivileged Windows, cross-drive moves, SMB shares, or exFAT.
    """
    found = reg.lookup(nasid)
    if not found:
        raise ValueError(f"Unknown NASID: {nasid!r}")
    item = found[0]
    m2_str = item.get("managed_copy_path")
    if not m2_str:
        raise ValueError(f"NASID {item['nasid']} has no canonical M2 managed_copy_path yet.")
    root = Path(nas_root).resolve()
    m2_path = Path(m2_str)
    target = (m2_path if m2_path.is_absolute() else (root / m2_path)).resolve()
    if not target.is_file():
        raise FileNotFoundError(target)
    try:
        canonical_rel = target.relative_to(root).as_posix()
    except ValueError:
        canonical_rel = str(target)
    cats = item["catids"]
    if len(cats) <= 1:
        return {"nasid": item["nasid"], "links": [], "count": 0}
    links: list[dict[str, str]] = []
    for cid in cats[1:]:
        row = reg.conn.execute("SELECT default_nas_folder FROM catids WHERE catid=?", (cid,)).fetchone()
        folder = _safe_nas_subpath(row["default_nas_folder"] if row else "")
        if not folder:
            continue
        sec_dir = (root / Path(folder)).resolve()
        if not sec_dir.is_relative_to(root):
            raise ValueError(f"Secondary CATID folder escapes NAS root: {folder!r}")
        sec_dir.mkdir(parents=True, exist_ok=True)
        link_name = managed_copy_filename(item["original_filename"], item["nasid"], target_dir=sec_dir, max_path=max_path)
        link_path = sec_dir / link_name
        if link_path.exists() or link_path.is_symlink():
            if link_path.is_symlink() and link_path.resolve() == target:
                links.append({"catid": cid, "path": str(link_path), "method": "existing"})
                continue
            raise ValueError(f"Existing secondary link path does not resolve to canonical M2 copy: {link_path}")
        try:
            rel_target = os.path.relpath(target, start=sec_dir)
            os.symlink(rel_target, link_path)
            links.append({"catid": cid, "path": str(link_path), "method": "symlink"})
        except FileExistsError:
            if link_path.is_symlink() and link_path.resolve() == target:
                links.append({"catid": cid, "path": str(link_path), "method": "existing"})
            else:
                raise ValueError(f"Concurrent link creation conflict at {link_path}")
        except (OSError, ValueError):
            ptr = sec_dir / f"{link_name}.airlink.json"
            body = (
                json.dumps(
                    {
                        "schema": "air-secondary-link/v1",
                        "nasid": item["nasid"],
                        "primary_catid": cats[0],
                        "secondary_catid": cid,
                        "canonical_m2_rel_path": canonical_rel,
                        "sha256": item["sha256"],
                    },
                    indent=2,
                )
                + "\n"
            ).encode("utf-8")
            created = _write_pointer_exclusive(ptr, body)
            if not created:
                if ptr.is_symlink():
                    raise ValueError(f"Refusing to trust pre-existing symlink at pointer path: {ptr}")
                existing = json.loads(ptr.read_text(encoding="utf-8"))
                if existing.get("nasid") != item["nasid"] or existing.get("canonical_m2_rel_path") != canonical_rel:
                    raise ValueError(f"Existing pointer does not match canonical M2 copy: {ptr}")
            links.append({"catid": cid, "path": str(ptr), "method": "airlink_json" if created else "existing"})
    return {"nasid": item["nasid"], "links": links, "count": len(links)}


def reconcile_moves(reg: "NasRegistry", nas_share: str, share_root: Path) -> dict[str, Any]:
    """Scan a share root by SHA-256 and update moved `nas_rel_path` rows without minting duplicates."""
    root = Path(share_root)
    if not root.is_dir():
        raise FileNotFoundError(root)
    by_sha: dict[str, list[dict[str, Any]]] = {}
    for row in reg.conn.execute("SELECT nasid, sha256, nas_rel_path FROM items WHERE nas_share=?", (nas_share,)):
        by_sha.setdefault(row["sha256"], []).append(dict(row))
    updated = []
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.name.endswith(".air.json"):
            continue
        rel = f.relative_to(root).as_posix()
        digest, _ = _sha256_file(f)
        matches = by_sha.get(digest) or []
        if len(matches) == 1 and matches[0]["nas_rel_path"] != rel:
            old_rel = matches[0]["nas_rel_path"]
            with reg.conn:
                reg.conn.execute(
                    "UPDATE items SET nas_rel_path=?, original_filename=? WHERE nasid=?",
                    (rel, f.name, matches[0]["nasid"]),
                )
            updated.append({"nasid": matches[0]["nasid"], "from": old_rel, "to": rel})
    return {"share": nas_share, "updated": updated, "count": len(updated)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, required=True)
    sub = p.add_subparsers(dest="cmd", required=True)

    o_add = sub.add_parser("owner-add")
    o_add.add_argument("code")
    o_add.add_argument("label")
    o_add.add_argument("--share", default="")
    sub.add_parser("owner-list")

    c_add = sub.add_parser("catid-add")
    c_add.add_argument("owner")
    c_add.add_argument("scope")
    c_add.add_argument("label")
    c_add.add_argument("--folder", default="")
    c_off = sub.add_parser("catid-deactivate")
    c_off.add_argument("catid")
    sub.add_parser("catid-list")

    reg = sub.add_parser("register")
    reg.add_argument("file", type=Path)
    reg.add_argument("--share", required=True)
    reg.add_argument("--rel-path", required=True)
    reg.add_argument("--catid", action="append", required=True)
    reg.add_argument("--no-sidecar", action="store_true")
    reg.add_argument("--tax-year", type=int, default=None)
    reg.add_argument("--filing-date", default=None)

    cn = sub.add_parser("copy-name")
    cn.add_argument("original_name")
    cn.add_argument("nasid")
    cn.add_argument("--target-dir", default=None)

    lk = sub.add_parser("lookup")
    lk.add_argument("query")

    a = p.parse_args()
    reg_db = NasRegistry(a.db)
    try:
        if a.cmd == "owner-add":
            res = reg_db.upsert_owner(a.code, a.label, a.share)
        elif a.cmd == "owner-list":
            res = reg_db.list_owners(include_inactive=True)
        elif a.cmd == "catid-add":
            res = reg_db.upsert_catid(a.owner, a.scope, a.label, default_nas_folder=a.folder)
        elif a.cmd == "catid-deactivate":
            res = reg_db.set_catid_active(a.catid, False)
        elif a.cmd == "catid-list":
            res = reg_db.list_catids(include_inactive=True)
        elif a.cmd == "register":
            res = reg_db.register_original(
                a.file, nas_share=a.share, nas_rel_path=a.rel_path, catids=a.catid,
                write_sidecar=not a.no_sidecar, tax_year=a.tax_year, filing_date=a.filing_date,
            )
        elif a.cmd == "copy-name":
            res = {"managed_copy_filename": managed_copy_filename(a.original_name, a.nasid, target_dir=a.target_dir)}
        else:
            res = reg_db.lookup(a.query)
        print(json.dumps(res, indent=2))
        return 0
    finally:
        reg_db.close()


if __name__ == "__main__":
    raise SystemExit(main())
