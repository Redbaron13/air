"""Shared media-review catalog for Baron Aerial Media (owner: Myra Media Manager).

Python 3 standard library only. SQLite (WAL) + FTS5.

Access model
------------
* Non-owner bots open ``media_review.db`` read-only (``?mode=ro``) and write only
  append-only JSON files into ``inbox/findings/`` and ``inbox/corrections/``.
* Myra's owner commands open the DB read-write. Writes to ``media_items`` and
  ``review_notes`` happen only inside ``owner_write()``, which unlocks the
  ``write_gate`` row for one transaction and relocks it before commit. Guard
  triggers abort any other INSERT/UPDATE on those tables.

The gate is a guardrail against accidental edits by bots that share one Linux
user. It is not a security boundary: anyone who can open the file read-write
can also edit the schema.
"""

from __future__ import annotations

import contextlib
import csv
import datetime as _dt
import hashlib
import io
import json
import os
import re
import sqlite3
import tempfile
import uuid
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SCHEMA_PATH = BASE_DIR / "schema.sql"
DB_NAME = "media_review.db"
OWNER_ACTOR = "myra"

SUBDIRS = (
    "inbox/findings",
    "inbox/corrections",
    "inbox/processed",
    "vault/shoots",
    "vault/items",
    "exports",
)

ITEM_COLUMNS = [
    "item_id", "src_id", "sha256", "pp_id", "source_system", "file_path",
    "original_source_path", "filename", "media_type", "project_slug", "loc_id",
    "location_id", "shoot_id", "location_label", "capture_datetime", "description", "shot_angle",
    "width_px", "height_px", "duration_s", "tags", "metadata_json", "qc_status",
    "clearance_status", "client_status", "ownership", "cloud_ok", "privacy_flags", "kevin_approved",
    "review_status", "reviewed_by_bot", "reviewed_at", "updated_by", "updated_at",
]

ENUMS = {
    "source_system": {"onedrive", "nas", "box-staging", "gdrive", "local", "other"},
    "media_type": {"photo", "video", "render", "hyperlapse", "report", "other"},
    "shot_angle": {"oblique", "nadir", "horizon", "interior", "hyperlapse", "orbit",
                   "vertical", "ortho", "dem", "3d", "still-frame", "other"},
    "qc_status": {"pass", "review", "fail", "not-checked"},
    "clearance_status": {"cleared", "needs-cody", "needs-blur", "hold", "rejected", "unchecked"},
    "client_status": {"self-initiated", "client-cleared", "client-private", "unknown"},
    "ownership": {"own", "client"},
    "kevin_approved": {"y", "n"},
    "review_status": {"reviewed", "needs-recheck", "superseded"},
}

# Fields a bot may propose in a new finding or a correction patch.
CONTENT_FIELDS = [
    "src_id", "sha256", "pp_id", "source_system", "file_path", "original_source_path",
    "filename", "media_type", "project_slug", "loc_id", "location_id", "shoot_id", "location_label",
    "capture_datetime", "description", "shot_angle", "width_px", "height_px",
    "duration_s", "tags", "metadata_json", "qc_status", "clearance_status",
    "client_status", "ownership", "cloud_ok", "privacy_flags", "kevin_approved", "review_status",
]
NEW_REQUIRED = ["source_system", "file_path", "filename", "media_type"]
NULLABLE_FIELDS = {"src_id", "sha256", "pp_id", "original_source_path", "project_slug",
                   "loc_id", "location_id", "shoot_id", "location_label", "capture_datetime",
                   "shot_angle", "width_px", "height_px", "duration_s", "ownership"}
INT_FIELDS = {"width_px", "height_px"}
FLOAT_FIELDS = {"duration_s"}
# Accepted aliases from earlier drafts, normalized to the signed-off column names.
ALIASES = {
    "id": "item_id",
    "source_path": "file_path",
    "project": "project_slug",
    "view_type": "shot_angle",
    "privacy_status": "clearance_status",
    "privacy_notes": "privacy_flags",
    "location": "location_label",
    "shoot": "shoot_id",
    "added_by_bot": "reviewed_by_bot",
    "added_at": "reviewed_at",
}
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
# Same public-name boundary as pipeline/air/naming.py. Kept here so the catalog stays on the standard library.
_HOUSE = re.compile(
    r"\b\d{1,6}\s+[A-Za-z0-9.'-]+(?:\s+[A-Za-z0-9.'-]+){0,5}\s+"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Boulevard|Blvd|Court|Ct|Way|Place|Pl|Terrace|Ter|Circle|Cir)\b",
    re.IGNORECASE,
)
_UNIT = re.compile(r"\b(?:house|apt|apartment|unit)\s+#?\s*\d{1,6}\b", re.IGNORECASE)
_GPS = re.compile(r"\b-?\d{1,3}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}\b")
_MAC = re.compile(r"\b(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}\b")
_SERIAL = re.compile(
    r"\b(?:camera|device)?\s*serial(?:\s*(?:no\.?|number))?\s*[:#]?\s*[A-Z0-9-]{4,}\b|\bS/?N\s*[:#]?\s*[A-Z0-9-]{4,}\b",
    re.IGNORECASE,
)
_SETUP = re.compile(r"\b(?:setup|pairing)\s+code\b", re.IGNORECASE)
_ENDORSE = re.compile(
    r"\b(?:our client|client status|endorsed by|official partner|sponsored by|paid partnership)\b",
    re.IGNORECASE,
)
_PRIVATE_TEXT = (
    "filename", "file_path", "original_source_path", "location_label", "description",
    "tags", "privacy_flags", "project_slug", "shoot_id", "review_note",
)
_FORBIDDEN_META = {
    "camera_serial", "device_serial", "serial", "mac", "mac_address", "setup_code",
    "pairing_code", "latitude", "longitude", "gps", "house_number", "street_address",
}


def assert_public_place_text(value, field: str) -> None:
    """Place and brand names are allowed. Private addresses and endorsement claims are not."""
    if not isinstance(value, str) or not value:
        return
    if any(pattern.search(value) for pattern in (_HOUSE, _UNIT, _GPS, _MAC, _SERIAL, _SETUP)):
        raise CatalogError(
            f"{field} excludes private street addresses, house numbers, GPS metadata, device serials, MACs, and setup codes"
        )
    if _ENDORSE.search(value):
        raise CatalogError(f"{field} must label a place and must not imply client status or endorsement")


class CatalogError(Exception):
    """User-facing error; the CLI prints it and exits with code 2."""

    def __init__(self, message: str, code: int = 2, data: dict | None = None):
        super().__init__(message)
        self.code = code
        self.data = data or {}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def utc_stamp() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def new_id() -> str:
    return str(uuid.uuid4())


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s or "ungrouped"


def safe_bot(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", (name or "").strip()).strip("-").lower()
    if not s:
        raise CatalogError("--bot must contain at least one letter or digit")
    return s[:40]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def fts_query(text: str) -> str:
    """Turn free text into a safe FTS5 query: each token quoted, prefix match, AND."""
    tokens = re.findall(r"[\w.\-]+", text or "", flags=re.UNICODE)
    tokens = [t.strip(".-_") for t in tokens]
    tokens = [t for t in tokens if t]
    if not tokens:
        raise CatalogError("--q has no searchable words")
    return " ".join('"%s"*' % t.replace('"', '""') for t in tokens)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


# ---------------------------------------------------------------------------
# paths and connections
# ---------------------------------------------------------------------------

class Paths:
    def __init__(self, base: str | os.PathLike | None = None):
        self.base = Path(base).resolve() if base else BASE_DIR

    @property
    def db(self) -> Path:
        return self.base / DB_NAME

    @property
    def findings(self) -> Path:
        return self.base / "inbox" / "findings"

    @property
    def corrections(self) -> Path:
        return self.base / "inbox" / "corrections"

    @property
    def processed(self) -> Path:
        return self.base / "inbox" / "processed"

    @property
    def vault(self) -> Path:
        return self.base / "vault"

    @property
    def exports(self) -> Path:
        return self.base / "exports"


def _row_factory(cursor, row):
    return {col[0]: row[i] for i, col in enumerate(cursor.description)}


def connect_ro(paths: Paths) -> sqlite3.Connection:
    if not paths.db.exists():
        raise CatalogError(f"database not found: {paths.db} (Myra runs: init --owner-myra)")
    conn = sqlite3.connect(f"file:{paths.db}?mode=ro", uri=True, timeout=10)
    conn.row_factory = _row_factory
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA query_only = ON")
    return conn


def connect_rw(paths: Paths) -> sqlite3.Connection:
    if not paths.db.exists():
        raise CatalogError(f"database not found: {paths.db} (run: init --owner-myra)")
    conn = sqlite3.connect(str(paths.db), timeout=30, isolation_level=None)
    conn.row_factory = _row_factory
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


@contextlib.contextmanager
def owner_write(conn: sqlite3.Connection):
    """Run writes as Myra inside one transaction with the write gate unlocked."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("UPDATE write_gate SET unlocked = 1, actor = ? WHERE id = 1", (OWNER_ACTOR,))
        yield conn
        conn.execute("UPDATE write_gate SET unlocked = 0, actor = NULL WHERE id = 1")
        conn.execute("COMMIT")
    except BaseException:
        with contextlib.suppress(sqlite3.Error):
            conn.execute("ROLLBACK")
        raise


def init_catalog(paths: Paths) -> dict:
    for sub in SUBDIRS:
        (paths.base / sub).mkdir(parents=True, exist_ok=True)
    created = not paths.db.exists()
    conn = sqlite3.connect(str(paths.db), timeout=30, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        columns = {row[1] for row in conn.execute("PRAGMA table_info(media_items)")}
        if "ownership" not in columns:
            conn.execute("ALTER TABLE media_items ADD COLUMN ownership TEXT")
        if "cloud_ok" not in columns:
            conn.execute("ALTER TABLE media_items ADD COLUMN cloud_ok INTEGER NOT NULL DEFAULT 0")
        mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        conn.close()
    return {"base": str(paths.base), "db": str(paths.db), "created": created, "journal_mode": mode}


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------

def normalize_fields(raw: dict, *, partial: bool) -> dict:
    if not isinstance(raw, dict):
        raise CatalogError("payload must be a JSON object")
    out: dict = {}
    for key, value in raw.items():
        col = ALIASES.get(key, key)
        if col in ("review_note", "note"):
            out["review_note"] = value
            continue
        if col not in CONTENT_FIELDS:
            raise CatalogError(f"field not allowed: {key}")
        if col in out:
            raise CatalogError(f"field given twice (alias): {key}")
        out[col] = value

    note = out.get("review_note")
    if note is not None and (not isinstance(note, str) or not note.strip()):
        raise CatalogError("review_note must be a non-empty string")

    for col, value in list(out.items()):
        if col == "review_note":
            continue
        if value is None or (isinstance(value, str) and value.strip() == ""):
            if col in NULLABLE_FIELDS:
                out[col] = None
                continue
            if col in ("description", "tags", "privacy_flags"):
                out[col] = ""
                continue
            if col == "metadata_json":
                out[col] = "{}"
                continue
            if col == "cloud_ok":
                out[col] = 0
                continue
            raise CatalogError(f"{col} cannot be empty")
        if col in INT_FIELDS:
            try:
                out[col] = int(value)
            except (TypeError, ValueError):
                raise CatalogError(f"{col} must be an integer")
            if out[col] <= 0:
                raise CatalogError(f"{col} must be > 0")
        elif col in FLOAT_FIELDS:
            try:
                out[col] = float(value)
            except (TypeError, ValueError):
                raise CatalogError(f"{col} must be a number")
            if out[col] < 0:
                raise CatalogError(f"{col} must be >= 0")
        elif col == "metadata_json":
            if isinstance(value, (dict, list)):
                out[col] = dumps(value)
            else:
                try:
                    json.loads(value)
                except (TypeError, ValueError):
                    raise CatalogError("metadata_json must be valid JSON")
                out[col] = str(value)
        elif col == "cloud_ok":
            if isinstance(value, bool):
                out[col] = 1 if value else 0
            elif str(value).strip().lower() in {"1", "true", "y", "yes"}:
                out[col] = 1
            elif str(value).strip().lower() in {"0", "false", "n", "no"}:
                out[col] = 0
            else:
                raise CatalogError("cloud_ok must be true or false")
        elif col == "media_type" and str(value).strip().lower() == "still":
            out[col] = "photo"  # older inventories use "still"
        elif col == "tags" and isinstance(value, list):
            out[col] = ", ".join(str(v).strip() for v in value if str(v).strip())
        else:
            if isinstance(value, (dict, list)):
                raise CatalogError(f"{col} must be a string")
            out[col] = str(value).strip()
        if col in ENUMS and out[col] is not None and out[col] not in ENUMS[col]:
            raise CatalogError(f"{col} must be one of: {', '.join(sorted(ENUMS[col]))}")
        if col == "sha256" and out[col] is not None:
            h = out[col].lower()
            if h.startswith("sha256:"):
                h = h[7:]
            if not SHA256_RE.match(h):
                raise CatalogError("sha256 must be 64 hex characters")
            out[col] = h

    if not partial:
        missing = [f for f in NEW_REQUIRED if not out.get(f)]
        if missing:
            raise CatalogError("missing required field(s): " + ", ".join(missing))
    elif not out:
        raise CatalogError("patch is empty")
    for field in _PRIVATE_TEXT:
        assert_public_place_text(out.get(field), field)
    raw_meta = out.get("metadata_json")
    if isinstance(raw_meta, str) and raw_meta not in ("", "{}"):
        parsed = json.loads(raw_meta)
        if isinstance(parsed, dict):
            for key in parsed:
                if str(key).lower() in _FORBIDDEN_META:
                    raise CatalogError("metadata_json excludes GPS, device serials, MACs, setup codes, and house numbers")
    return out


# ---------------------------------------------------------------------------
# lookups and duplicate detection
# ---------------------------------------------------------------------------

def get_item(conn, key: str) -> dict | None:
    row = conn.execute("SELECT * FROM media_items WHERE item_id = ?", (key,)).fetchone()
    if row:
        return row
    row = conn.execute("SELECT * FROM media_items WHERE src_id = ?", (key,)).fetchone()
    if row:
        return row
    row = conn.execute("SELECT * FROM media_items WHERE pp_id = ?", (key,)).fetchone()
    if row:
        return row
    h = key.lower()
    h = h[7:] if h.startswith("sha256:") else h
    if SHA256_RE.match(h):
        row = conn.execute("SELECT * FROM media_items WHERE sha256 = ?", (h,)).fetchone()
        if row:
            return row
    rows = conn.execute(
        "SELECT * FROM media_items WHERE file_path = ? OR original_source_path = ? ORDER BY reviewed_at",
        (key, key)).fetchall()
    return rows[0] if rows else None


def filename_matches(conn, fields: dict, exclude_item_id: str | None = None) -> list[str]:
    """Soft signal: same filename at a different path (possible copy or renamed file)."""
    fn = fields.get("filename")
    if not fn:
        return []
    rows = conn.execute("SELECT item_id FROM media_items WHERE LOWER(filename) = LOWER(?)", (fn,)).fetchall()
    ids = [r["item_id"] for r in rows if r["item_id"] != exclude_item_id]
    hard = {d["item_id"] for d in find_duplicates(conn, fields, exclude_item_id)}
    return [i for i in ids if i not in hard]


def find_duplicates(conn, fields: dict, exclude_item_id: str | None = None) -> list[dict]:
    """Return [{item_id, matched_on}] for existing rows matching sha256, src_id or a path."""
    hits: dict[str, set] = {}
    checks = []
    if fields.get("sha256"):
        checks.append(("sha256", "sha256 = ?", fields["sha256"]))
    if fields.get("src_id"):
        checks.append(("src_id", "src_id = ?", fields["src_id"]))
    for p in (fields.get("file_path"), fields.get("original_source_path")):
        if p:
            checks.append(("path", "(file_path = ? OR original_source_path = ?)", p))
    for label, where, val in checks:
        params = (val, val) if label == "path" else (val,)
        for r in conn.execute(f"SELECT item_id FROM media_items WHERE {where}", params).fetchall():
            if exclude_item_id and r["item_id"] == exclude_item_id:
                continue
            hits.setdefault(r["item_id"], set()).add(label)
    return [{"item_id": k, "matched_on": sorted(v)} for k, v in hits.items()]


def notes_for(conn, item_id: str) -> list[dict]:
    return conn.execute(
        "SELECT note_id, bot, note, created_at, submission_id FROM review_notes WHERE item_id = ? "
        "ORDER BY created_at, rowid", (item_id,)).fetchall()


# ---------------------------------------------------------------------------
# inbox
# ---------------------------------------------------------------------------

def read_inbox(paths: Paths) -> tuple[list[dict], list[dict]]:
    """Return (entries, problems). Entries carry _file and _kind."""
    entries, problems = [], []
    for kind, folder in (("new", paths.findings), ("correction", paths.corrections)):
        if not folder.is_dir():
            continue
        for f in sorted(folder.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("not a JSON object")
            except (OSError, ValueError) as exc:
                problems.append({"file": str(f), "error": str(exc)})
                continue
            data["_file"] = f.name
            data["_kind"] = kind
            entries.append(data)
    return entries, problems


def pending_findings(paths: Paths) -> list[dict]:
    entries, _ = read_inbox(paths)
    out = []
    for e in entries:
        if e["_kind"] != "new":
            continue
        payload = e.get("payload") if isinstance(e.get("payload"), dict) else {}
        rec = {c: None for c in ITEM_COLUMNS}
        rec.update({k: v for k, v in payload.items() if k in ITEM_COLUMNS})
        rec.update({
            "source": "pending_inbox",
            "inbox_file": e["_file"],
            "submission_id": e.get("submission_id"),
            "submitted_by_bot": e.get("submitted_by_bot"),
            "submitted_at": e.get("submitted_at"),
            "review_note": payload.get("review_note"),
        })
        out.append(rec)
    return out


def _pending_duplicate(paths: Paths, fields: dict) -> dict | None:
    for rec in pending_findings(paths):
        for label, key in (("sha256", "sha256"), ("src_id", "src_id")):
            if fields.get(key) and rec.get(key) == fields[key]:
                return {"inbox_file": rec["inbox_file"], "matched_on": label}
        paths_new = {p for p in (fields.get("file_path"), fields.get("original_source_path")) if p}
        paths_old = {p for p in (rec.get("file_path"), rec.get("original_source_path")) if p}
        if paths_new & paths_old:
            return {"inbox_file": rec["inbox_file"], "matched_on": "path"}
    return None


def _write_inbox_file(folder: Path, bot: str, record: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    short = uuid.uuid4().hex[:8]
    name = f"{utc_stamp()}_{safe_bot(bot)}_{short}.json"
    target = folder / name
    text = json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    # Exclusive create: never overwrite an existing inbox file (append-only).
    fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o664)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    return target


def submit_new(paths: Paths, bot: str, raw: dict) -> dict:
    if not bot or not bot.strip():
        raise CatalogError("--bot is required")
    fields = normalize_fields(raw, partial=False)
    conn = connect_ro(paths)
    try:
        dups = find_duplicates(conn, fields)
    finally:
        conn.close()
    if dups:
        raise CatalogError(
            "already in catalog as item_id %s; do not re-review, use submit-correction to propose changes"
            % ", ".join(d["item_id"] for d in dups),
            code=3, data={"duplicates": dups})
    pend = _pending_duplicate(paths, fields)
    if pend:
        raise CatalogError(
            f"already submitted and waiting in inbox: {pend['inbox_file']} (matched on {pend['matched_on']}); "
            "do not re-review", code=3, data={"pending": pend})
    sid = new_id()
    record = {
        "submission_id": sid,
        "submission_type": "new",
        "submitted_by_bot": bot.strip(),
        "submitted_at": utc_now(),
        "payload": fields,
    }
    conn = connect_ro(paths)
    try:
        soft = filename_matches(conn, fields)
    finally:
        conn.close()
    record["same_filename_item_ids"] = soft
    path = _write_inbox_file(paths.findings, bot, record)
    res = {"ok": True, "submission_id": sid, "inbox_file": str(path), "status": "pending_inbox"}
    if soft:
        res["warning"] = ("same filename already in catalog under another path (item_id %s); confirm it is a "
                          "different file, otherwise submit-correction" % ", ".join(soft))
    return res


def submit_correction(paths: Paths, bot: str, target: str, reason: str, patch_text: str) -> dict:
    if not bot or not bot.strip():
        raise CatalogError("--bot is required")
    if not reason or not reason.strip():
        raise CatalogError("--reason is required")
    try:
        patch_raw = json.loads(patch_text)
    except ValueError as exc:
        raise CatalogError(f"--patch is not valid JSON: {exc}")
    if not isinstance(patch_raw, dict):
        raise CatalogError("--patch must be a JSON object")
    patch = normalize_fields(patch_raw, partial=True)
    conn = connect_ro(paths)
    try:
        item = get_item(conn, target)
    finally:
        conn.close()
    if not item:
        # It may be a finding still waiting in the inbox.
        for rec in pending_findings(paths):
            if target in (rec.get("submission_id"), rec.get("src_id"), rec.get("file_path")):
                raise CatalogError(
                    f"target is a pending finding ({rec['inbox_file']}), not yet in the catalog; "
                    "wait for Myra to ingest it, then submit the correction")
        raise CatalogError(f"target not found in catalog: {target}")
    sid = new_id()
    record = {
        "submission_id": sid,
        "submission_type": "correction",
        "target_item_id": item["item_id"],
        "target_ref": target,
        "submitted_by_bot": bot.strip(),
        "submitted_at": utc_now(),
        "reason": reason.strip(),
        "payload": patch,
    }
    path = _write_inbox_file(paths.corrections, bot, record)
    return {"ok": True, "submission_id": sid, "target_item_id": item["item_id"],
            "inbox_file": str(path), "status": "pending_inbox"}


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------

FILTERS = {
    "shoot": "shoot_id",
    "project": "project_slug",
    "shot_angle": "shot_angle",
    "qc_status": "qc_status",
    "clearance_status": "clearance_status",
    "client_status": "client_status",
}


def _matches_filters(rec: dict, f: dict) -> bool:
    for key, col in FILTERS.items():
        val = f.get(key)
        if val:
            cur = (rec.get(col) or "")
            if not cur.lower().startswith(val.lower()) and not (key == "project" and val.lower() in cur.lower()):
                return False
    loc = f.get("location")
    if loc:
        l = loc.lower()
        if not ((rec.get("location_label") or "").lower().find(l) >= 0 or (rec.get("loc_id") or "").lower() == l or (rec.get("location_id") or "").lower() == l):
            return False
    if f.get("ppid") and not (rec.get("pp_id") or "").lower().startswith(f["ppid"].lower()):
        return False
    if f.get("src_id") and (rec.get("src_id") or "") != f["src_id"]:
        return False
    if f.get("path"):
        p = f["path"].lower()
        hay = " ".join(str(rec.get(c) or "") for c in ("file_path", "original_source_path", "filename")).lower()
        if p not in hay:
            return False
    q = f.get("q")
    if q:
        words = [w.lower() for w in re.findall(r"[\w.\-]+", q) if w.strip(".-_")]
        hay = " ".join(str(rec.get(c) or "") for c in (
            "filename", "file_path", "original_source_path", "description", "project_slug",
            "location_label", "shoot_id", "pp_id", "shot_angle", "tags", "privacy_flags",
            "clearance_status", "client_status", "qc_status", "review_note")).lower()
        toks = re.findall(r"[\w.\-]+", hay)
        for w in words:
            if not any(t.startswith(w) or w in t for t in toks):
                return False
    return True


def query(paths: Paths, filters: dict, limit: int = 50, include_inbox: bool = True) -> list[dict]:
    conn = connect_ro(paths)
    try:
        where, params = [], []
        if filters.get("q"):
            where.append("m.item_id IN (SELECT item_id FROM media_fts WHERE media_fts MATCH ?)")
            params.append(fts_query(filters["q"]))
        for key, col in FILTERS.items():
            val = filters.get(key)
            if not val:
                continue
            if key == "project":
                where.append(f"(LOWER(m.{col}) LIKE LOWER(?) OR LOWER(m.{col}) LIKE LOWER(?))")
                params += [val + "%", "%" + val + "%"]
            else:
                where.append(f"LOWER(m.{col}) LIKE LOWER(?)")
                params.append(val + "%")
        if filters.get("location"):
            where.append("(LOWER(m.location_label) LIKE LOWER(?) OR LOWER(m.loc_id) = LOWER(?) OR LOWER(COALESCE(m.location_id,'')) = LOWER(?))")
            params += ["%" + filters["location"] + "%", filters["location"], filters["location"]]
        if filters.get("ppid"):
            where.append("LOWER(m.pp_id) LIKE LOWER(?)")
            params.append(filters["ppid"] + "%")
        if filters.get("src_id"):
            where.append("m.src_id = ?")
            params.append(filters["src_id"])
        if filters.get("path"):
            where.append("(LOWER(m.file_path) LIKE LOWER(?) OR LOWER(COALESCE(m.original_source_path,'')) LIKE LOWER(?) "
                         "OR LOWER(m.filename) LIKE LOWER(?))")
            params += ["%" + filters["path"] + "%"] * 3
        sql = "SELECT m.* FROM media_items m"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY m.project_slug, m.shoot_id, m.filename, m.item_id LIMIT ?"
        params.append(max(1, int(limit)))
        try:
            rows = conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError as exc:
            raise CatalogError(f"query failed: {exc}")
        for r in rows:
            r["source"] = "catalog"
    finally:
        conn.close()
    if include_inbox:
        pend = [p for p in pending_findings(paths) if _matches_filters(p, filters)]
        rows = pend + rows
    return rows[: max(1, int(limit))] if len(rows) > limit and not include_inbox else rows


def stats(paths: Paths) -> dict:
    conn = connect_ro(paths)
    try:
        one = lambda sql, *p: conn.execute(sql, p).fetchone()
        def group(col):
            return {r[col] if r[col] is not None else "(none)": r["n"] for r in conn.execute(
                f"SELECT {col}, COUNT(*) AS n FROM media_items GROUP BY {col} ORDER BY {col}").fetchall()}
        out = {
            "media_items": one("SELECT COUNT(*) AS n FROM media_items")["n"],
            "review_notes": one("SELECT COUNT(*) AS n FROM review_notes")["n"],
            "audit_log": one("SELECT COUNT(*) AS n FROM audit_log")["n"],
            "submissions": {r["status"]: r["n"] for r in conn.execute(
                "SELECT status, COUNT(*) AS n FROM submissions GROUP BY status").fetchall()},
            "by_project": group("project_slug"),
            "by_qc_status": group("qc_status"),
            "by_clearance_status": group("clearance_status"),
            "by_client_status": group("client_status"),
            "by_shot_angle": group("shot_angle"),
            "last_sync": conn.execute(
                "SELECT timestamp, target, row_count, result FROM sync_log ORDER BY id DESC LIMIT 3").fetchall(),
        }
    finally:
        conn.close()
    entries, problems = read_inbox(paths)
    out["inbox_pending_findings"] = sum(1 for e in entries if e["_kind"] == "new")
    out["inbox_pending_corrections"] = sum(1 for e in entries if e["_kind"] == "correction")
    out["inbox_unreadable"] = len(problems)
    return out


# ---------------------------------------------------------------------------
# owner: audit helpers and writes
# ---------------------------------------------------------------------------

def _audit(conn, action, *, item_id=None, submission_id=None, before=None, after=None, note=None,
           actor="myra"):
    conn.execute(
        "INSERT INTO audit_log(timestamp, actor, action, item_id, submission_id, before_json, after_json, note) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (utc_now(), actor, action, item_id, submission_id,
         dumps(before) if before is not None else None,
         dumps(after) if after is not None else None, note))


def _insert_item(conn, fields: dict, reviewed_by: str, reviewed_at: str | None, submission_id=None,
                 action="insert") -> str:
    now = utc_now()
    item_id = new_id()
    import places
    fields = places.assign_fields(conn, dict(fields))
    row = {c: None for c in ITEM_COLUMNS}
    row.update({k: v for k, v in fields.items() if k in ITEM_COLUMNS})
    defaults = {"description": "", "tags": "", "metadata_json": "{}", "qc_status": "not-checked",
                "clearance_status": "unchecked", "client_status": "unknown", "ownership": None,
                "cloud_ok": 0, "privacy_flags": "",
                "kevin_approved": "n", "review_status": "reviewed"}
    for k, v in defaults.items():
        if row.get(k) is None:
            row[k] = v
    row.update({"item_id": item_id, "reviewed_by_bot": reviewed_by,
                "reviewed_at": reviewed_at or now, "updated_by": "myra", "updated_at": now})
    cols = ", ".join(ITEM_COLUMNS)
    marks = ", ".join("?" for _ in ITEM_COLUMNS)
    conn.execute(f"INSERT INTO media_items({cols}) VALUES ({marks})", [row[c] for c in ITEM_COLUMNS])
    _audit(conn, action, item_id=item_id, submission_id=submission_id, after=row)
    note = fields.get("review_note")
    if note:
        _add_note(conn, item_id, reviewed_by, note, submission_id)
    return item_id


def _add_note(conn, item_id, bot, note, submission_id=None):
    conn.execute("INSERT INTO review_notes(note_id, item_id, bot, note, created_at, submission_id) VALUES (?,?,?,?,?,?)",
                 (new_id(), item_id, bot, note.strip(), utc_now(), submission_id))
    _audit(conn, "add_note", item_id=item_id, submission_id=submission_id, after={"bot": bot, "note": note})


def _apply_patch(conn, item_id: str, patch: dict, by_bot: str, submission_id=None) -> dict:
    before = conn.execute("SELECT * FROM media_items WHERE item_id = ?", (item_id,)).fetchone()
    if not before:
        raise CatalogError(f"target item no longer exists: {item_id}")
    changes = {k: v for k, v in patch.items() if k in CONTENT_FIELDS}
    if changes:
        dups = find_duplicates(conn, {k: v for k, v in changes.items()
                                      if k in ("sha256", "src_id", "file_path", "original_source_path")},
                               exclude_item_id=item_id)
        if dups:
            raise CatalogError("correction would duplicate another item: " +
                               ", ".join(d["item_id"] for d in dups))
        sets = ", ".join(f"{k} = ?" for k in changes)
        conn.execute(f"UPDATE media_items SET {sets}, updated_by = ?, updated_at = ? WHERE item_id = ?",
                     list(changes.values()) + ["myra", utc_now(), item_id])
    after = conn.execute("SELECT * FROM media_items WHERE item_id = ?", (item_id,)).fetchone()
    if changes:
        _audit(conn, "update", item_id=item_id, submission_id=submission_id, before=before, after=after)
    if patch.get("review_note"):
        _add_note(conn, item_id, by_bot, patch["review_note"], submission_id)
    return after


def _archive(src: Path, dest_dir: Path, suffix: str = "") -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / (src.stem + suffix + src.suffix)
    n = 1
    while dest.exists():
        dest = dest_dir / f"{src.stem}{suffix}.{n}{src.suffix}"
        n += 1
    os.replace(src, dest)
    return dest


def ingest_inbox(paths: Paths, auto_approve_new: bool = False) -> dict:
    conn = connect_rw(paths)
    report = {"ingested": [], "auto_approved": [], "left_pending": [], "errors": [], "skipped": []}
    try:
        for kind, folder in (("new", paths.findings), ("correction", paths.corrections)):
            if not folder.is_dir():
                continue
            for f in sorted(folder.glob("*.json")):
                try:
                    data = json.loads(f.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError("not a JSON object")
                    sid = data.get("submission_id") or new_id()
                    bot = data.get("submitted_by_bot")
                    if not bot:
                        raise ValueError("missing submitted_by_bot")
                    payload = data.get("payload")
                    if not isinstance(payload, dict):
                        raise ValueError("missing payload object")
                    if kind == "correction" and not data.get("target_item_id"):
                        raise ValueError("missing target_item_id")
                except (OSError, ValueError) as exc:
                    report["errors"].append({"file": f.name, "error": str(exc)})
                    continue
                if conn.execute("SELECT 1 FROM submissions WHERE inbox_file = ? OR id = ?",
                                (f.name, sid)).fetchone():
                    _archive(f, paths.processed, ".dup")
                    report["skipped"].append({"file": f.name, "reason": "already ingested"})
                    continue
                try:
                    with owner_write(conn):
                        target = data.get("target_item_id") if kind == "correction" else None
                        if target and not conn.execute("SELECT 1 FROM media_items WHERE item_id = ?",
                                                       (target,)).fetchone():
                            target = None
                        conn.execute(
                            "INSERT INTO submissions(id, submission_type, target_item_id, submitted_by_bot, "
                            "submitted_at, payload_json, reason, inbox_file, status) VALUES (?,?,?,?,?,?,?,?, 'pending')",
                            (sid, kind, target, bot, data.get("submitted_at") or utc_now(), dumps(payload),
                             data.get("reason") or "", f.name))
                        _audit(conn, "ingest_" + kind, submission_id=sid, item_id=target,
                               after=payload, note=f.name, actor=bot)
                        if kind == "correction" and target is None:
                            conn.execute("UPDATE submissions SET review_note = ? WHERE id = ?",
                                         ("target item not found at ingest", sid))
                except sqlite3.Error as exc:
                    report["errors"].append({"file": f.name, "error": str(exc)})
                    continue
                _archive(f, paths.processed)
                report["ingested"].append({"submission_id": sid, "type": kind, "file": f.name})

        if auto_approve_new:
            pend = conn.execute("SELECT * FROM submissions WHERE status = 'pending' AND submission_type = 'new' "
                                "ORDER BY submitted_at, id").fetchall()
            for sub in pend:
                try:
                    fields = normalize_fields(json.loads(sub["payload_json"]), partial=False)
                except (CatalogError, ValueError) as exc:
                    report["left_pending"].append({"submission_id": sub["id"], "reason": f"invalid: {exc}"})
                    continue
                dups = find_duplicates(conn, fields)
                if dups:
                    report["left_pending"].append({"submission_id": sub["id"], "reason": "duplicate",
                                                   "duplicates": dups})
                    continue
                soft = filename_matches(conn, fields)
                if soft:
                    report["left_pending"].append({"submission_id": sub["id"], "reason": "same filename elsewhere",
                                                   "same_filename_item_ids": soft})
                    continue
                with owner_write(conn):
                    item_id = _insert_item(conn, fields, sub["submitted_by_bot"], sub["submitted_at"],
                                           submission_id=sub["id"], action="insert_from_submission")
                    conn.execute("UPDATE submissions SET status = 'approved', reviewed_by = 'myra', reviewed_at = ?, "
                                 "review_note = 'auto-approved new finding' WHERE id = ?", (utc_now(), sub["id"]))
                    _audit(conn, "approve_submission", item_id=item_id, submission_id=sub["id"],
                           note="auto-approved new finding")
                report["auto_approved"].append({"submission_id": sub["id"], "item_id": item_id})
    finally:
        conn.close()
    return report


def review_queue(paths: Paths, status: str = "pending") -> list[dict]:
    conn = connect_ro(paths)
    try:
        sql = "SELECT * FROM submissions"
        params: tuple = ()
        if status != "all":
            sql += " WHERE status = ?"
            params = (status,)
        sql += " ORDER BY submitted_at, id"
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()
    for r in rows:
        r["payload"] = json.loads(r.pop("payload_json"))
    return rows


def approve_submission(paths: Paths, sid: str, note: str | None = None) -> dict:
    conn = connect_rw(paths)
    try:
        sub = conn.execute("SELECT * FROM submissions WHERE id = ?", (sid,)).fetchone()
        if not sub:
            matches = conn.execute("SELECT id FROM submissions WHERE id LIKE ?", (sid + "%",)).fetchall()
            if len(matches) == 1:
                sub = conn.execute("SELECT * FROM submissions WHERE id = ?", (matches[0]["id"],)).fetchone()
            elif len(matches) > 1:
                raise CatalogError("submission id prefix is ambiguous")
        if not sub:
            raise CatalogError(f"submission not found: {sid}")
        if sub["status"] != "pending":
            raise CatalogError(f"submission already {sub['status']}")
        payload = json.loads(sub["payload_json"])
        if sub["submission_type"] == "new":
            fields = normalize_fields(payload, partial=False)
            dups = find_duplicates(conn, fields)
            if dups:
                raise CatalogError("new finding duplicates existing item(s): " +
                                   ", ".join(d["item_id"] for d in dups) +
                                   "; reject it or ask the bot for a correction", data={"duplicates": dups})
            with owner_write(conn):
                item_id = _insert_item(conn, fields, sub["submitted_by_bot"], sub["submitted_at"],
                                       submission_id=sub["id"], action="insert_from_submission")
                conn.execute("UPDATE submissions SET status='approved', reviewed_by='myra', reviewed_at=?, "
                             "review_note=? WHERE id=?", (utc_now(), note, sub["id"]))
                _audit(conn, "approve_submission", item_id=item_id, submission_id=sub["id"], note=note)
            return {"ok": True, "submission_id": sub["id"], "item_id": item_id, "type": "new"}
        if not sub["target_item_id"]:
            raise CatalogError("correction has no valid target item; reject it")
        patch = normalize_fields(payload, partial=True)
        with owner_write(conn):
            _apply_patch(conn, sub["target_item_id"], patch, sub["submitted_by_bot"], submission_id=sub["id"])
            conn.execute("UPDATE submissions SET status='approved', reviewed_by='myra', reviewed_at=?, "
                         "review_note=? WHERE id=?", (utc_now(), note, sub["id"]))
            _audit(conn, "approve_submission", item_id=sub["target_item_id"], submission_id=sub["id"], note=note)
        return {"ok": True, "submission_id": sub["id"], "item_id": sub["target_item_id"], "type": "correction"}
    finally:
        conn.close()


def reject_submission(paths: Paths, sid: str, note: str) -> dict:
    if not note or not note.strip():
        raise CatalogError("--note is required to reject")
    conn = connect_rw(paths)
    try:
        sub = conn.execute("SELECT * FROM submissions WHERE id = ? OR id LIKE ?", (sid, sid + "%")).fetchall()
        if not sub:
            raise CatalogError(f"submission not found: {sid}")
        if len(sub) > 1:
            exact = [s for s in sub if s["id"] == sid]
            if not exact:
                raise CatalogError("submission id prefix is ambiguous")
            sub = exact
        sub = sub[0]
        if sub["status"] != "pending":
            raise CatalogError(f"submission already {sub['status']}")
        with owner_write(conn):
            conn.execute("UPDATE submissions SET status='rejected', reviewed_by='myra', reviewed_at=?, "
                         "review_note=? WHERE id=?", (utc_now(), note.strip(), sub["id"]))
            _audit(conn, "reject_submission", item_id=sub["target_item_id"], submission_id=sub["id"], note=note)
        return {"ok": True, "submission_id": sub["id"], "status": "rejected"}
    finally:
        conn.close()


def import_json(paths: Paths, json_path: str) -> dict:
    p = Path(json_path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CatalogError(f"cannot read {p}: {exc}")
    if isinstance(data, dict):
        for key in ("items", "media_items", "assets"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        raise CatalogError("import file must be a JSON array of item objects")
    report = {"inserted": [], "duplicates": [], "invalid": []}
    conn = connect_rw(paths)
    try:
        with owner_write(conn):
            for i, raw in enumerate(data):
                label = raw.get("filename") or raw.get("file_path") or raw.get("source_path") if isinstance(raw, dict) else None
                try:
                    if not isinstance(raw, dict):
                        raise CatalogError("entry is not an object")
                    raw = dict(raw)
                    reviewer = raw.pop("reviewed_by_bot", None) or raw.pop("added_by_bot", None) or "myra"
                    reviewed_at = raw.pop("reviewed_at", None) or raw.pop("added_at", None)
                    raw.pop("item_id", None)
                    raw.pop("id", None)
                    raw.pop("updated_by", None)
                    raw.pop("updated_at", None)
                    fields = normalize_fields(raw, partial=False)
                except CatalogError as exc:
                    report["invalid"].append({"index": i, "label": label, "error": str(exc)})
                    continue
                dups = find_duplicates(conn, fields)
                if dups:
                    report["duplicates"].append({"index": i, "label": label, "duplicates": dups})
                    continue
                item_id = _insert_item(conn, fields, str(reviewer), reviewed_at, action="import")
                report["inserted"].append({"index": i, "item_id": item_id, "label": label})
            _audit(conn, "import_json", note=f"{p.name}: inserted={len(report['inserted'])} "
                   f"duplicates={len(report['duplicates'])} invalid={len(report['invalid'])}")
    finally:
        conn.close()
    return report


# ---------------------------------------------------------------------------
# exports
# ---------------------------------------------------------------------------

def _yaml_scalar(v) -> str:
    if v is None or v == "":
        return '""' if isinstance(v, str) else "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v)
    return json.dumps(s, ensure_ascii=False)  # JSON string is valid YAML double-quoted scalar


def _md_cell(v) -> str:
    s = "" if v is None else str(v)
    return s.replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def shoot_slug(item: dict) -> str:
    proj = item.get("project_slug") or ""
    shoot = item.get("shoot_id") or ""
    if not proj and not shoot:
        return "ungrouped"
    return slugify("-".join(x for x in (proj, shoot) if x))


def _load_all(conn):
    items = conn.execute("SELECT * FROM media_items ORDER BY project_slug, shoot_id, filename, item_id").fetchall()
    notes: dict[str, list] = {}
    for n in conn.execute("SELECT * FROM review_notes ORDER BY created_at, rowid").fetchall():
        notes.setdefault(n["item_id"], []).append(n)
    subs = conn.execute("SELECT * FROM submissions ORDER BY submitted_at, id").fetchall()
    return items, notes, subs


GENERATED = "<!-- generated by bin/media-review export-all; edits here are overwritten -->"


def build_vault(paths: Paths, items, notes, subs, stamp: str) -> dict[str, str]:
    files: dict[str, str] = {}
    groups: dict[str, list] = {}
    for it in items:
        groups.setdefault(shoot_slug(it), []).append(it)

    # items
    for it in items:
        slug = shoot_slug(it)
        fm_keys = ["item_id", "pp_id", "src_id", "sha256", "project_slug", "location_id", "shoot_id", "loc_id",
                   "location_label", "media_type", "shot_angle", "qc_status", "clearance_status",
                   "client_status", "kevin_approved", "review_status", "reviewed_by_bot", "reviewed_at",
                   "updated_by", "updated_at"]
        lines = ["---"] + [f"{k}: {_yaml_scalar(it.get(k))}" for k in fm_keys]
        lines += [f"shoot_page: {_yaml_scalar('shoots/' + slug)}", "---", ""]
        lines += [f"# {it['filename']}", ""]
        lines += [it["description"].strip() or "_No description recorded._", ""]
        lines += ["## File", "",
                  f"- Source system: {it['source_system']}",
                  f"- File path: `{it['file_path']}`"]
        if it.get("original_source_path"):
            lines.append(f"- Original source path: `{it['original_source_path']}`")
        dims = []
        if it.get("width_px") and it.get("height_px"):
            dims.append(f"{it['width_px']}x{it['height_px']}")
        if it.get("duration_s") is not None:
            dims.append(f"{it['duration_s']} s")
        if dims:
            lines.append("- Size: " + ", ".join(dims))
        if it.get("capture_datetime"):
            lines.append(f"- Captured: {it['capture_datetime']}")
        lines += ["", "## Review", "",
                  f"- Shot angle: {it.get('shot_angle') or ''}",
                  f"- QC: {it['qc_status']}",
                  f"- Clearance: {it['clearance_status']}",
                  f"- Client status: {it['client_status']}",
                  f"- Privacy flags: {it['privacy_flags'] or '(none)'}",
                  f"- Kevin approved: {it['kevin_approved']}",
                  f"- Tags: {it['tags'] or '(none)'}"]
        if it["metadata_json"] and it["metadata_json"] != "{}":
            lines += ["", "## Metadata", "", "```json", json.dumps(json.loads(it["metadata_json"]), indent=2,
                                                                   ensure_ascii=False, sort_keys=True), "```"]
        ns = notes.get(it["item_id"], [])
        if ns:
            lines += ["", "## Review notes", ""]
            lines += [f"- {n['created_at']} ({n['bot']}): {n['note']}" for n in ns]
        lines += ["", f"Shoot: [[shoots/{slug}]]", "", GENERATED, ""]
        files[f"items/{it['item_id']}.md"] = "\n".join(lines)

    # shoots
    for slug, group in sorted(groups.items()):
        first = group[0]
        projects = sorted({g.get("project_slug") or "" for g in group} - {""})
        shoots = sorted({g.get("shoot_id") or "" for g in group} - {""})
        locs = sorted({g.get("location_label") or "" for g in group} - {""})
        lines = ["---",
                 f"slug: {_yaml_scalar(slug)}",
                 "projects: [" + ", ".join(_yaml_scalar(p) for p in projects) + "]",
                 "shoot_ids: [" + ", ".join(_yaml_scalar(s) for s in shoots) + "]",
                 "locations: [" + ", ".join(_yaml_scalar(l) for l in locs) + "]",
                 f"item_count: {len(group)}",
                 "---", "",
                 f"# {', '.join(projects) or 'Ungrouped'}{' / ' + ', '.join(shoots) if shoots else ''}", "",
                 "| Item | Type | Shot angle | QC | Clearance | Client | Description |",
                 "| --- | --- | --- | --- | --- | --- | --- |"]
        for g in group:
            lines.append("| [[items/{id}\\|{fn}]] | {mt} | {sa} | {qc} | {cl} | {cs} | {d} |".format(
                id=g["item_id"], fn=_md_cell(g["filename"]), mt=g["media_type"], sa=g.get("shot_angle") or "",
                qc=g["qc_status"], cl=g["clearance_status"], cs=g["client_status"], d=_md_cell(g["description"])))
        lines += ["", "Back to [[_Index]]", "", GENERATED, ""]
        files[f"shoots/{slug}.md"] = "\n".join(lines)

    # corrections queue
    corr = [s for s in subs if s["submission_type"] == "correction"]
    new_pending = [s for s in subs if s["submission_type"] == "new" and s["status"] == "pending"]
    inbox_entries, _ = read_inbox(paths)
    lines = ["---", f"generated_at: {_yaml_scalar(stamp)}",
             f"pending_corrections: {sum(1 for s in corr if s['status'] == 'pending')}", "---", "",
             "# Corrections Queue", "", "## Corrections", ""]
    if corr:
        lines += ["| Submitted (UTC) | Bot | Status | Target | Reason | Proposed change | Review note |",
                  "| --- | --- | --- | --- | --- | --- | --- |"]
        order = {"pending": 0, "approved": 1, "rejected": 2}
        for s in sorted(corr, key=lambda s: (order[s["status"]], s["submitted_at"])):
            tgt = f"[[items/{s['target_item_id']}]]" if s["target_item_id"] else "(missing)"
            lines.append("| {} | {} | {} | {} | {} | `{}` | {} |".format(
                s["submitted_at"], _md_cell(s["submitted_by_bot"]), s["status"], tgt, _md_cell(s["reason"]),
                _md_cell(s["payload_json"]), _md_cell(s["review_note"])))
    else:
        lines.append("_No corrections submitted._")
    lines += ["", "## New findings waiting for Myra", ""]
    if new_pending or any(e["_kind"] == "new" for e in inbox_entries):
        lines += ["| Submitted (UTC) | Bot | File | Where |", "| --- | --- | --- | --- |"]
        for s in new_pending:
            pl = json.loads(s["payload_json"])
            lines.append(f"| {s['submitted_at']} | {_md_cell(s['submitted_by_bot'])} | "
                         f"{_md_cell(pl.get('filename'))} | ingested, pending approval |")
        for e in inbox_entries:
            if e["_kind"] == "new":
                pl = e.get("payload") or {}
                lines.append(f"| {e.get('submitted_at', '')} | {_md_cell(e.get('submitted_by_bot'))} | "
                             f"{_md_cell(pl.get('filename'))} | inbox (not yet ingested) |")
    else:
        lines.append("_None._")
    inbox_corr = [e for e in inbox_entries if e["_kind"] == "correction"]
    if inbox_corr:
        lines += ["", "## Corrections still in inbox (not yet ingested)", ""]
        lines += [f"- {e.get('submitted_at', '')} ({e.get('submitted_by_bot')}): {_md_cell(e.get('reason'))} "
                  f"-> {e.get('target_item_id')}" for e in inbox_corr]
    lines += ["", "Back to [[_Index]]", "", GENERATED, ""]
    files["Corrections-Queue.md"] = "\n".join(lines)

    # index
    def count(col):
        c: dict[str, int] = {}
        for it in items:
            c[it.get(col) or "(none)"] = c.get(it.get(col) or "(none)", 0) + 1
        return c
    lines = ["---", "title: \"Media Review Catalog\"", f"generated_at: {_yaml_scalar(stamp)}",
             f"item_count: {len(items)}", "---", "",
             "# Media Review Catalog", "",
             f"Last exported (UTC): {stamp}", "",
             f"- Items: {len(items)}",
             f"- Shoots/projects: {len(groups)}",
             f"- Pending corrections: {sum(1 for s in corr if s['status'] == 'pending')}",
             f"- Pending new findings: {len(new_pending) + sum(1 for e in inbox_entries if e['_kind'] == 'new')}",
             "", "See [[Corrections-Queue]].", ""]
    for title, col in (("QC status", "qc_status"), ("Clearance", "clearance_status"),
                       ("Client status", "client_status")):
        c = count(col)
        lines.append(f"- {title}: " + (", ".join(f"{k} {v}" for k, v in sorted(c.items())) or "none"))
    lines += ["", "## Shoots and projects", ""]
    if groups:
        lines += ["| Page | Items |", "| --- | --- |"]
        lines += [f"| [[shoots/{slug}]] | {len(g)} |" for slug, g in sorted(groups.items())]
    else:
        lines.append("_No items yet._")
    lines += ["", GENERATED, ""]
    files["_Index.md"] = "\n".join(lines)
    return files


def write_vault(paths: Paths, files: dict[str, str]) -> str:
    v = paths.vault
    for sub in ("items", "shoots"):
        (v / sub).mkdir(parents=True, exist_ok=True)
    for rel, text in sorted(files.items()):
        atomic_write(v / rel, text)
    # remove stale generated files so the vault stays 1:1 with the DB
    for sub in ("items", "shoots"):
        for f in (v / sub).glob("*.md"):
            if f"{sub}/{f.name}" not in files:
                f.unlink()
    h = hashlib.sha256()
    for rel in sorted(files):
        h.update(rel.encode())
        h.update(b"\0")
        h.update(files[rel].encode("utf-8"))
    return h.hexdigest()


def build_csv(items) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=ITEM_COLUMNS, lineterminator="\n")
    w.writeheader()
    for it in items:
        w.writerow({c: ("" if it.get(c) is None else it.get(c)) for c in ITEM_COLUMNS})
    return buf.getvalue()


NOTION_PROPS = {
    "item_id": "title", "filename": "rich_text", "pp_id": "rich_text", "src_id": "rich_text",
    "sha256": "rich_text", "project_slug": "select", "location_id": "rich_text", "shoot_id": "select", "loc_id": "select",
    "location_label": "rich_text", "media_type": "select", "shot_angle": "select",
    "qc_status": "select", "clearance_status": "select", "client_status": "select",
    "review_status": "select", "kevin_approved": "checkbox", "description": "rich_text",
    "tags": "multi_select", "privacy_flags": "rich_text", "file_path": "rich_text",
    "original_source_path": "rich_text", "source_system": "select", "capture_datetime": "date",
    "reviewed_by_bot": "rich_text", "reviewed_at": "date", "updated_at": "date",
}


def build_notion_payload(items, notes, stamp: str) -> str:
    pages = []
    for it in items:
        props = {}
        for col, kind in NOTION_PROPS.items():
            v = it.get(col)
            if kind == "checkbox":
                props[col] = v == "y"
            elif kind == "multi_select":
                props[col] = [t.strip() for t in (v or "").split(",") if t.strip()]
            else:
                props[col] = v
        props["review_notes"] = "\n".join(f"{n['created_at']} ({n['bot']}): {n['note']}"
                                          for n in notes.get(it["item_id"], []))
        pages.append({"key": it["item_id"], "properties": props})
    payload = {
        "generated_at": stamp,
        "target_database": "Media Review Catalog (inside Notion hub 'Baron Aerial Media - Media Registry')",
        "property_types": dict(NOTION_PROPS, review_notes="rich_text"),
        "row_count": len(pages),
        "pages": pages,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def export_all(paths: Paths) -> dict:
    conn = connect_rw(paths)
    try:
        items, notes, subs = _load_all(conn)
        stamp = utc_now()
        results = []
        vault_files = build_vault(paths, items, notes, subs, stamp)
        vault_sha = write_vault(paths, vault_files)
        results.append(("obsidian-vault", len(items), vault_sha, str(paths.vault)))
        csv_text = build_csv(items)
        csv_path = paths.exports / "media_items.csv"
        atomic_write(csv_path, csv_text)
        results.append(("csv", len(items), sha256_text(csv_text), str(csv_path)))
        notion_text = build_notion_payload(items, notes, stamp)
        notion_path = paths.exports / "notion-sync-payload.json"
        atomic_write(notion_path, notion_text)
        results.append(("notion-payload", len(items), sha256_text(notion_text), str(notion_path)))
        with owner_write(conn):
            for target, n, sha, where in results:
                conn.execute("INSERT INTO sync_log(timestamp, target, row_count, sha256, result) VALUES (?,?,?,?,?)",
                             (stamp, target, n, sha, "ok"))
        return {"ok": True, "exported_at": stamp, "items": len(items),
                "vault_files": len(vault_files),
                "outputs": [{"target": t, "row_count": n, "sha256": s, "path": w} for t, n, s, w in results]}
    finally:
        conn.close()


def regroup_items(paths, item_ids, **kwargs):
    import places
    return places.regroup_items(paths, item_ids, **kwargs)


def merge_locations(paths, source_id, target_id, **kwargs):
    import places
    return places.merge_locations(paths, source_id, target_id, **kwargs)


def _pp_token(value: str | None, fallback: str, limit: int = 8) -> str:
    cleaned = re.sub(r"[^A-Z0-9]+", "", (value or "").upper())
    return cleaned[:limit] or fallback


def build_catalog_pp_id(item: dict, seq: int) -> str:
    """Hard-encode PP- at the front of any pre-pipeline permanent identifier."""
    kind_map = {
        "photo": "PHO",
        "video": "VID",
        "render": "RND",
        "hyperlapse": "HYP",
        "report": "RPT",
        "other": "OTH",
    }
    proj = _pp_token(item.get("project_slug"), "GEN", 8)
    place = _pp_token(item.get("location_id") or item.get("loc_id"), "0000", 8)
    shoot = _pp_token(item.get("shoot_id"), "00000", 8)
    kind = kind_map.get(item.get("media_type") or "", "OTH")
    tail = (item.get("sha256") or item.get("item_id") or "").replace("-", "").upper()[:6] or f"{seq:06d}"
    pp_id = f"PP-{proj}-{place}-{shoot}-{kind}{seq:04d}-{tail}"
    if not pp_id.startswith("PP-"):
        raise ValueError("Pre-pipeline permanent identifier must start with PP-")
    return pp_id


def export_identifier_repository(paths: Paths, items=None) -> Path:
    if items is None:
        conn = connect_ro(paths)
        try:
            items = [dict(r) for r in conn.execute("SELECT * FROM media_items ORDER BY reviewed_at, item_id").fetchall()]
        finally:
            conn.close()
    records = []
    for it in items:
        if not it.get("pp_id"):
            continue
        records.append({
            "id_value": it["pp_id"],
            "id_kind": "pp_id",
            "pp_id": it["pp_id"],
            "item_id": it["item_id"],
            "location_id": it.get("location_id"),
            "shoot_id": it.get("shoot_id"),
            "sha256": it.get("sha256"),
            "source_system": it.get("source_system") or "media-review",
            "file_path": it.get("file_path"),
        })
    out = paths.exports / "identifier-repository.json"
    atomic_write(out, json.dumps({
        "schema": "air-identifier-repository/v1",
        "pp_prefix": "PP",
        "generated_at": utc_now(),
        "count": len(records),
        "identifiers": records,
    }, indent=2, ensure_ascii=False) + "\n")
    return out


def mint_pp_ids(paths: Paths, *, item_ids: list[str] | None = None, actor: str = "myra") -> dict:
    """Legacy PR #17 mint-ppid is retired per v1.0.0-rc / N15 / Decision 8A."""
    del paths, item_ids, actor
    raise CatalogError(
        "Legacy PR #17 mint-ppid is retired (v1.0.0-rc / N15). "
        "Issue merged 6-digit Website PPIDs via id_service instead.",
        code=4,
    )


def _legacy_mint_pp_ids_retired(paths: Paths, *, item_ids: list[str] | None = None, actor: str = "myra") -> dict:
    conn = connect_rw(paths)
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM media_items ORDER BY reviewed_at, item_id").fetchall()]
        target_set = set(item_ids) if item_ids else None
        existing_pp = {r["pp_id"] for r in rows if r.get("pp_id")}
        seq = len(existing_pp) + 1
        minted = []
        stamp = utc_now()
        with owner_write(conn):
            for it in rows:
                if target_set is not None and it["item_id"] not in target_set:
                    continue
                if it.get("pp_id"):
                    if not str(it["pp_id"]).startswith("PP"):
                        raise CatalogError(f"Existing pp_id {it['pp_id']} violates PP prefix rule", code=2)
                    continue
                candidate = build_catalog_pp_id(it, seq)
                while candidate in existing_pp:
                    seq += 1
                    candidate = build_catalog_pp_id(it, seq)
                existing_pp.add(candidate)
                seq += 1
                conn.execute(
                    "UPDATE media_items SET pp_id = ?, updated_by = ?, updated_at = ? WHERE item_id = ?",
                    (candidate, actor, stamp, it["item_id"]),
                )
                conn.execute(
                    "INSERT INTO audit_log(timestamp, actor, action, item_id, submission_id, before_json, after_json, note) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (stamp, actor, "mint-ppid", it["item_id"], None,
                     json.dumps({"pp_id": None}), json.dumps({"pp_id": candidate}), "pre-pipeline permanent ID"),
                )
                minted.append({"item_id": it["item_id"], "pp_id": candidate})
        repo_path = export_identifier_repository(paths)
        return {"ok": True, "minted": len(minted), "items": minted, "repository": str(repo_path)}
    finally:
        conn.close()
