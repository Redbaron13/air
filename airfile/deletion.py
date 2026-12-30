"""Source retirement gate. Production cutover is not activated here.

Normal and bot callers may retire files only when every manifest member has a
file-by-file SHA-256 backup and a verified offsite restore readback of those
same bytes (intentionally stricter than pack-level readback). The dedicated
human admin account bamadmin may bypass that blocker from an interactive
session after the warnings and a manifest-bound confirmation.
Bots, service accounts, and the HTTP desk cannot invoke the bypass.
SOP-09: disposal loads the retention register from a fixed path, checks its
SHA-256 against a pinned value, and refuses a request-supplied register.
retain_until is computed per item from trigger_date plus the class hold.
Legal hold, a non-computable hold, disposable=false, an unexpired hold, a
scratch path that overlaps a stricter class, or a request kind that disagrees
with the register approval_tier all refuse deletion. Permanent archival
destruction also requires roK plus all 8 approvers, and any no-go blocks.
Break-glass cannot bypass retention or legal hold.
Note: OS account/ACL separation (dedicated bamadmin user, read-only service accounts)
remains the real security boundary; this module is defense-in-depth.
"""
import hashlib
import json
import os
import getpass
import re
from datetime import date, timedelta
from pathlib import Path

from engine import now

HUMAN_ADMIN = "bamadmin"
RETENTION_OWNER = "roK"
APPROVERS = ("Lenny", "Fin", "Vera", "Bob", "Rex IT", "Myra", "Hector", "Rose")
REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTER_PATH = REPO_ROOT / "config" / "retention-register.json"
PINNED_REGISTER_SHA256 = "61b23e27b56564cebebd818095e064abe5140e3ccf1a2062a846098743e606a3"
REPOSITORY_HOLD = "permanent_unless_kevin_marks_obsolete_or_outdated"
# Provisional allowlist for Kevin/Rose to confirm. Anything else is refused as unknown.
KNOWN_NON_PERMANENT_DOCUMENT_TYPES = frozenset({
    "correspondence",
    "discovery",
    "exhibit",
    "invoice",
    "other_non_pleading",
})
MARK_VALUES = frozenset({"obsolete", "outdated"})
OPTIONAL_NAS_REGISTER = "A_Archives/_admin/retention/retention-register.json"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SKIP_SHARES = {"various", "offline_drives"}
WARNINGS = (
    "I understand this bypasses the backup and deletion blockers.",
    "I understand deleted bytes may be unrecoverable.",
    "I understand this action is written to the immutable audit trail under bamadmin.",
)
BOT_ENV = (
    "AIRFILE_BOT",
    "AIRFILE_SERVICE_ACCOUNT",
    "AIRFILE_AUTOMATION",
    "CI",
    "GITHUB_ACTIONS",
    "GITLAB_CI",
    "CURSOR_AGENT",
    "BUILDKITE",
    "JENKINS_URL",
    "TF_BUILD",
)
SERVICE_USERS = {
    "root",
    "nobody",
    "www-data",
    "airfile",
    "paperless",
    "node",
    "daemon",
    "systemd-network",
    "sshd",
    "nginx",
    "redis",
    "postgres",
    "cloudrun",
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS deletion_audit(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    previous_hash TEXT NOT NULL,
    record_hash TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS deletion_audit_no_update BEFORE UPDATE ON deletion_audit
BEGIN SELECT RAISE(ABORT, 'deletion audit is immutable'); END;
CREATE TRIGGER IF NOT EXISTS deletion_audit_no_delete BEFORE DELETE ON deletion_audit
BEGIN SELECT RAISE(ABORT, 'deletion audit is immutable'); END;
CREATE TABLE IF NOT EXISTS retention_record_meta(
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    record_class TEXT,
    document_type TEXT,
    keep_forever INTEGER NOT NULL DEFAULT 0,
    obsolete_status TEXT,
    marked_date TEXT,
    marked_by TEXT,
    source_record_class TEXT,
    source_trigger_date TEXT,
    source_document_type TEXT,
    source_path TEXT,
    source_sha256 TEXT,
    legal_hold INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(path, sha256)
);
CREATE INDEX IF NOT EXISTS retention_record_meta_hash ON retention_record_meta(sha256);
CREATE TABLE IF NOT EXISTS retention_mark_log(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    detail TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS retention_mark_log_no_update BEFORE UPDATE ON retention_mark_log
BEGIN SELECT RAISE(ABORT, 'retention mark log is immutable'); END;
CREATE TRIGGER IF NOT EXISTS retention_mark_log_no_delete BEFORE DELETE ON retention_mark_log
BEGIN SELECT RAISE(ABORT, 'retention mark log is immutable'); END;
"""


def manifest_digest(files):
    if not isinstance(files, list) or not files:
        raise ValueError("Retirement requires a manifest of files.")
    rows = []
    for item in files:
        if not isinstance(item, dict):
            raise ValueError("Each manifest entry needs a path and SHA-256.")
        path = str(item.get("path") or "")
        digest = str(item.get("sha256") or "")
        if not path or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Each manifest entry needs a path and lowercase SHA-256.")
        rows.append({"path": path, "sha256": digest})
    rows.sort(key=lambda row: (row["path"], row["sha256"]))
    payload = json.dumps(rows, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest(), rows


def confirmation_phrase(digest):
    return "BREAK-GLASS " + digest


def backup_verified(files, evidence):
    if not isinstance(evidence, dict):
        return False
    for item in files:
        proof = evidence.get(item["sha256"])
        if not isinstance(proof, dict):
            return False
        if proof.get("backup_sha256") != item["sha256"]:
            return False
        if proof.get("readback_sha256") != item["sha256"]:
            return False
        if proof.get("offsite") is not True:
            return False
    return True


def _service_account(user):
    low = (user or "").lower()
    if low in SERVICE_USERS:
        return True
    return low.endswith("$") or low.endswith("-bot") or low.startswith("bot-") or "service" in low


def _bot_environment():
    return any(os.environ.get(name) for name in BOT_ENV)


def break_glass_blocked(user, request):
    if request.get("via") == "http" or request.get("interactive") is not True:
        return "Break-glass requires an interactive session owned by bamadmin. The HTTP desk and non-interactive callers cannot use it."
    if request.get("bot") or request.get("service_account") or request.get("caller") in {"bot", "service", "automation"}:
        return "Bots and service accounts cannot use break-glass."
    if _bot_environment() or _service_account(user) or user != HUMAN_ADMIN:
        return "Break-glass is limited to the human admin bamadmin and cannot be called by bots or service accounts."
    return None


def _append_audit(c, actor, action, digest, detail):
    previous_row = c.execute("SELECT record_hash FROM deletion_audit ORDER BY id DESC LIMIT 1").fetchone()
    previous = previous_row[0] if previous_row else "0" * 64
    body = json.dumps(
        {"action": action, "actor": actor, "detail": detail, "manifest_sha256": digest, "previous_hash": previous},
        sort_keys=True,
        separators=(",", ":"),
    )
    record_hash = hashlib.sha256(body.encode()).hexdigest()
    c.execute(
        "INSERT INTO deletion_audit(at,actor,action,manifest_sha256,previous_hash,record_hash,detail) VALUES(?,?,?,?,?,?,?)",
        (now(), actor, action, digest, previous, record_hash, body),
    )
    return record_hash


def _checked_paths(root, files):
    base = Path(root).resolve()
    checked = []
    for item in files:
        path = Path(item["path"]).resolve()
        if not path.is_relative_to(base) or not path.is_file() or path.is_symlink():
            raise ValueError("Retirement path must be a real file inside the designated root.")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != item["sha256"]:
            raise ValueError("File bytes differ from the retirement manifest.")
        checked.append(path)
    return checked


def _today():
    return now()[:10]


def _parse_date(value, field):
    text = str(value or "").strip()
    if not DATE_RE.fullmatch(text):
        raise ValueError(f"Each retirement item needs a valid {field} (YYYY-MM-DD).")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Each retirement item needs a valid {field} (YYYY-MM-DD).") from exc


def _add_years(start, years):
    try:
        return start.replace(year=start.year + int(years))
    except ValueError:
        return start.replace(year=start.year + int(years), month=2, day=28)


def _configured_register_path():
    override = str(os.environ.get("AIRFILE_RETENTION_REGISTER") or "").strip()
    if override:
        return Path(override)
    return Path(REGISTER_PATH)


def _validate_register(register):
    if not isinstance(register, dict) or not isinstance(register.get("classes"), dict) or not register.get("classes"):
        raise ValueError("Retention register is required. Missing or unreadable register; disposal is refused.")
    for key in ("version", "status", "retention_owner", "permanent_destruction_approvers"):
        if key not in register:
            raise ValueError("Retention register failed schema validation; disposal is refused.")
    if not isinstance(register.get("permanent_destruction_approvers"), list):
        raise ValueError("Retention register failed schema validation; disposal is refused.")
    buffer = register.get("buffer")
    if buffer is not None:
        if not isinstance(buffer, dict):
            raise ValueError("Retention register failed schema validation; disposal is refused.")
        if "decision" in buffer and not isinstance(buffer.get("decision"), (str, dict)):
            raise ValueError("Retention register failed schema validation; disposal is refused.")
        if "scope" in buffer and not isinstance(buffer.get("scope"), str):
            raise ValueError("Retention register failed schema validation; disposal is refused.")
    after_appeals = register.get("after_appeals_default")
    if after_appeals is not None:
        if not isinstance(after_appeals, dict) or not isinstance(after_appeals.get("years"), int):
            raise ValueError("Retention register failed schema validation; disposal is refused.")
    for name, entry in register["classes"].items():
        if not isinstance(entry, dict):
            raise ValueError(f"Record class {name!r} is invalid in the retention register.")
        if "legal_hold" not in entry or "disposable" not in entry or "approval_tier" not in entry:
            raise ValueError(f"Record class {name!r} is missing required retention fields.")
        if entry.get("approval_tier") not in {"permanent", "scratch"}:
            raise ValueError(f"Record class {name!r} has an unknown approval_tier.")
        if "decision" in entry and not isinstance(entry.get("decision"), (str, dict)):
            raise ValueError(f"Record class {name!r} has an invalid decision field.")
        if "buffer_years" in entry:
            raise ValueError(
                f"Record class {name!r} has per-row buffer_years; hold_years must be the full period."
            )
        if "decision_history" in entry and not isinstance(entry.get("decision_history"), list):
            raise ValueError(f"Record class {name!r} has an invalid decision_history field.")
        if "permanent_subset" in entry and not isinstance(entry.get("permanent_subset"), dict):
            raise ValueError(f"Record class {name!r} has an invalid permanent_subset field.")
        if "obsolete_mark" in entry and not isinstance(entry.get("obsolete_mark"), dict):
            raise ValueError(f"Record class {name!r} has an invalid obsolete_mark field.")
        if name == "litigation_repository":
            if entry.get("hold") != REPOSITORY_HOLD:
                raise ValueError("litigation_repository must use the obsolete-or-outdated hold.")
            if entry.get("auto_delete") is not False:
                raise ValueError("litigation_repository must not auto-delete.")
    return register


def _retention_register():
    path = _configured_register_path()
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError(
            "Retention register is required. No readable retention register exists at the fixed path, so disposal is refused."
        ) from exc
    digest = hashlib.sha256(raw).hexdigest()
    if digest != PINNED_REGISTER_SHA256:
        raise ValueError("Retention register hash does not match the pinned SHA-256; disposal is refused.")
    try:
        register = json.loads(raw.decode())
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Retention register is unreadable JSON; disposal is refused.") from exc
    return _validate_register(register)


def _prefix_token(prefix):
    text = str(prefix or "").replace("\\", "/").strip()
    if not text or text in SKIP_SHARES or text.startswith("offsite:"):
        return ""
    if "<" in text:
        text = text.split("<", 1)[0]
    return text


def _class_prefixes(entry):
    prefixes = []
    share = _prefix_token(entry.get("share"))
    if share:
        prefixes.append(share)
    for item in entry.get("paths") or []:
        token = _prefix_token(item)
        if token:
            prefixes.append(token)
    return prefixes


def _path_overlaps(path, prefixes):
    hay = str(path or "").replace("\\", "/")
    for prefix in prefixes:
        if prefix and prefix in hay:
            return True
    return False


def _current_user():
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, AttributeError, KeyError):
        return getpass.getuser()


def _kevin_gate(request):
    user = _current_user()
    reason = break_glass_blocked(user, request)
    if reason:
        raise ValueError("Retention marks require the human admin bamadmin interactive session. " + reason)
    return user


def _row_dict(row):
    return dict(row) if row is not None else None


def _normalize_store_path(path):
    text = str(path or "").strip().replace("\\", "/")
    if not text:
        return ""
    return str(Path(text).resolve())


def _catalog_fields(meta):
    return {
        "record_class": str(meta.get("record_class") or "").strip(),
        "document_type": str(meta.get("document_type") or "").strip() or None,
        "source_record_class": str(meta.get("source_record_class") or "").strip() or None,
        "source_trigger_date": str(meta.get("source_trigger_date") or "").strip() or None,
        "source_document_type": str(meta.get("source_document_type") or "").strip() or None,
        "source_path": _normalize_store_path(meta.get("source_path")) or None,
        "source_sha256": str(meta.get("source_sha256") or "").strip() or None,
        "legal_hold": int(bool(meta.get("legal_hold"))),
    }


def put_record_metadata(c, meta):
    """Insert stored retention metadata. No ingest path populates this table yet.

    Existing rows cannot change class, type, source, or hold, except that
    legal_hold may be turned on. Obsolete marks are never copied onto a new row.
    """
    path = _normalize_store_path(meta.get("path"))
    digest = str(meta.get("sha256") or "").strip()
    fields = _catalog_fields(meta)
    if not path or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Stored retention metadata needs a path and lowercase SHA-256.")
    if not fields["record_class"]:
        raise ValueError("Stored retention metadata needs a non-empty record_class.")
    existing = c.execute(
        "SELECT * FROM retention_record_meta WHERE path=? AND sha256=?",
        (path, digest),
    ).fetchone()
    if existing:
        current = _row_dict(existing)
        same = all(
            (current.get(key) or None) == (fields[key] or None)
            for key in (
                "record_class",
                "document_type",
                "source_record_class",
                "source_trigger_date",
                "source_document_type",
                "source_path",
                "source_sha256",
            )
        )
        if same and fields["legal_hold"] and not current.get("legal_hold"):
            c.execute(
                "UPDATE retention_record_meta SET legal_hold=1 WHERE path=? AND sha256=?",
                (path, digest),
            )
            return
        raise ValueError("Stored retention metadata is insert-only; class, type, source, and hold cannot be changed.")
    c.execute(
        """INSERT INTO retention_record_meta(
            path,sha256,record_class,document_type,keep_forever,obsolete_status,marked_date,marked_by,
            source_record_class,source_trigger_date,source_document_type,source_path,source_sha256,legal_hold
        ) VALUES(?,?,?,?,0,NULL,NULL,NULL,?,?,?,?,?,?)""",
        (
            path,
            digest,
            fields["record_class"],
            fields["document_type"],
            fields["source_record_class"],
            fields["source_trigger_date"],
            fields["source_document_type"],
            fields["source_path"],
            fields["source_sha256"],
            fields["legal_hold"],
        ),
    )


def _matching_rows(c, path, sha256):
    path = _normalize_store_path(path)
    digest = str(sha256 or "")
    by_path = [_row_dict(row) for row in c.execute("SELECT * FROM retention_record_meta WHERE path=?", (path,))]
    by_hash = [_row_dict(row) for row in c.execute("SELECT * FROM retention_record_meta WHERE sha256=?", (digest,))]
    return list({(row["path"], row["sha256"]): row for row in by_path + by_hash}.values())


def _flagged(rows):
    return any(row.get("keep_forever") or row.get("legal_hold") for row in rows)


def _linked_pair(rows):
    if len(rows) != 2:
        return None
    left, right = rows
    if left.get("record_class") == "litigation_repository" and right.get("record_class") != "litigation_repository":
        repo, source = left, right
    elif right.get("record_class") == "litigation_repository" and left.get("record_class") != "litigation_repository":
        repo, source = right, left
    else:
        return None
    if (
        _normalize_store_path(repo.get("source_path")) == source.get("path")
        and str(repo.get("source_sha256") or "") == str(source.get("sha256") or "")
    ):
        return repo, source
    return None


def _lookup_metadata(c, path, sha256, required=False):
    if c is None:
        if required:
            raise ValueError("Stored retention metadata is required; disposal is refused.")
        return None
    path = _normalize_store_path(path)
    digest = str(sha256 or "")
    rows = _matching_rows(c, path, digest)
    if not rows:
        if required:
            raise ValueError("Stored retention metadata is missing; disposal is refused.")
        return None
    exact = [row for row in rows if row.get("path") == path and row.get("sha256") == digest]
    if len(exact) != 1:
        raise ValueError("Same-hash file at an unrecorded path; disposal is refused.")
    if len(rows) == 1:
        return exact[0]
    pair = _linked_pair(rows)
    if not pair:
        raise ValueError("Stored retention metadata disagrees across path and hash; disposal is refused.")
    return exact[0]


def _exact_row(c, path, sha256):
    path = _normalize_store_path(path)
    digest = str(sha256 or "").strip()
    row = c.execute(
        "SELECT * FROM retention_record_meta WHERE path=? AND sha256=?",
        (path, digest),
    ).fetchone()
    if not row:
        raise ValueError("Stored retention metadata is missing; disposal is refused.")
    return _row_dict(row)


def _disagree(item, meta, field):
    if field in item and item.get(field) not in (None, "") and str(item.get(field)) != str(meta.get(field) or ""):
        raise ValueError(f"Request {field} disagrees with stored record metadata.")


def _permanent_types(entry):
    subset = entry.get("permanent_subset") if isinstance(entry.get("permanent_subset"), dict) else {}
    return {str(value).strip().lower() for value in (subset.get("document_types") or []) if str(value).strip()}


def _needs_litigation_metadata(record_class, meta):
    if record_class in {"litigation_other_matters", "litigation_repository"}:
        return True
    if meta and meta.get("record_class") in {"litigation_other_matters", "litigation_repository"}:
        return True
    return False


def _source_is_permanent(source_class, source_type, classes):
    entry = classes.get(source_class)
    if not isinstance(entry, dict):
        return True
    if entry.get("disposition") == "permanent" or (isinstance(entry.get("hold"), str) and entry.get("hold") == "permanent"):
        return True
    if source_type and source_type in _permanent_types(entry):
        return True
    if source_class == "litigation_repository":
        return True
    return False


def _apply_source_class_rules(meta, classes, today):
    source_class = str(meta.get("record_class") or "").strip()
    source_entry = classes.get(source_class)
    if not isinstance(source_entry, dict):
        raise ValueError("Litigation repository source class is unknown; disposal is refused.")
    if source_entry.get("legal_hold") is True or meta.get("legal_hold"):
        raise ValueError("Litigation repository source is under legal hold.")
    if meta.get("keep_forever"):
        raise ValueError("Litigation repository source item is permanent.")
    document_type = str(meta.get("document_type") or "").strip().lower()
    if source_class == "litigation_other_matters" or source_entry.get("permanent_subset"):
        if not document_type:
            raise ValueError("Litigation document type is missing; disposal is refused.")
        if document_type in _permanent_types(source_entry) or document_type in {"complaint", "answer", "pleading"}:
            raise ValueError("Complaint, answer, pleading, or other permanent litigation file cannot be deleted.")
        if document_type not in KNOWN_NON_PERMANENT_DOCUMENT_TYPES:
            raise ValueError("Litigation document type is unknown; disposal is refused.")


def _linked_repository_blocks_source(c, source, classes, today):
    rows = _matching_rows(c, source.get("path"), source.get("sha256"))
    pair = _linked_pair(rows)
    if not pair:
        return
    repo, linked_source = pair
    if linked_source.get("path") != source.get("path") or linked_source.get("sha256") != source.get("sha256"):
        return
    marked = None
    try:
        marked = _valid_kevin_mark(repo, today)
    except ValueError:
        raise ValueError("Source deletion refused while a linked repository copy is marked with an invalid date.")
    if marked is None:
        raise ValueError("Source deletion refused while a linked repository copy is unmarked.")
    hold_years = classes.get("litigation_repository", {}).get("hold_years")
    until = _add_years(marked, hold_years if isinstance(hold_years, int) else 4)
    if today <= until:
        raise ValueError("Source deletion refused while a linked repository copy is still inside its 4 years.")


def _check_litigation_rules(item, record_class, entry, classes, c, today):
    if c is not None:
        rows = _matching_rows(c, item.get("path"), item.get("sha256"))
        if _flagged(rows):
            raise ValueError("Stored keep_forever or legal_hold refuses deletion.")
    meta = _lookup_metadata(c, item.get("path"), item.get("sha256"), required=False)
    stored_class = str((meta or {}).get("record_class") or "").strip()
    effective = stored_class or record_class
    if stored_class and stored_class != record_class:
        raise ValueError("Record class disagrees with stored record metadata.")
    if meta and stored_class != "litigation_repository":
        _linked_repository_blocks_source(c, meta, classes, today)
    if not _needs_litigation_metadata(effective, meta):
        return None
    if meta is None:
        raise ValueError("Stored retention metadata is missing; disposal is refused.")
    for field in ("document_type", "keep_forever", "obsolete_status", "marked_date", "marked_by",
                  "source_record_class", "source_trigger_date", "source_document_type"):
        _disagree(item, meta, field)
    if meta.get("legal_hold") or meta.get("keep_forever"):
        raise ValueError("Stored keep_forever or legal_hold refuses deletion.")
    effective_entry = classes.get(effective) or entry
    document_type = str(meta.get("document_type") or "").strip().lower()
    if effective == "litigation_other_matters" or effective_entry.get("permanent_subset"):
        if not document_type:
            raise ValueError("Litigation document type is missing; disposal is refused.")
        if document_type in _permanent_types(effective_entry) or document_type in {"complaint", "answer", "pleading"}:
            raise ValueError("Complaint, answer, pleading, or other permanent litigation file cannot be deleted.")
        if document_type not in KNOWN_NON_PERMANENT_DOCUMENT_TYPES:
            raise ValueError("Litigation document type is unknown; disposal is refused.")
    if effective == "litigation_repository" or effective_entry.get("hold") == REPOSITORY_HOLD:
        pair = _linked_pair(_matching_rows(c, item.get("path"), item.get("sha256"))) if c is not None else None
        if pair:
            _apply_source_class_rules(pair[1], classes, today)
        return _repository_retain_until(meta, effective_entry, classes, c, today)
    return None


def _valid_kevin_mark(meta, today):
    status = str(meta.get("obsolete_status") or "").strip().lower()
    marked_by = str(meta.get("marked_by") or "").strip()
    marked_date = str(meta.get("marked_date") or "").strip()
    if status not in MARK_VALUES or marked_by != "Kevin" or not marked_date:
        return None
    marked = _parse_date(marked_date, "marked_date")
    if marked > today:
        raise ValueError("Repository mark date is in the future; disposal is refused.")
    return marked


def _repository_retain_until(meta, entry, classes, c, today):
    marked = _valid_kevin_mark(meta, today)
    if marked is None:
        raise ValueError("Litigation repository item is permanent until Kevin marks it obsolete or outdated.")
    source_class = str(meta.get("source_record_class") or "").strip()
    source_trigger = str(meta.get("source_trigger_date") or "").strip()
    source_type = str(meta.get("source_document_type") or "").strip().lower()
    if not source_class or not source_trigger:
        raise ValueError("Litigation repository source is unknown; disposal is refused.")
    if source_class == "litigation_repository":
        raise ValueError("Litigation repository source cannot itself be litigation_repository.")
    source_entry = classes.get(source_class)
    if not isinstance(source_entry, dict):
        raise ValueError("Litigation repository source class is unknown; disposal is refused.")
    if source_entry.get("permanent_for") or source_entry.get("conditional"):
        raise ValueError("Litigation repository source class has permanent_for or conditional rules that are not evaluated.")
    if source_entry.get("legal_hold") is True:
        raise ValueError("Litigation repository source is under legal hold.")
    if _noncomputable_hold(source_entry, source_class) and source_class != "litigation_other_matters":
        raise ValueError("Litigation repository source item is permanent.")
    source_meta = None
    if meta.get("source_path") and meta.get("source_sha256"):
        source_meta = c.execute(
            "SELECT * FROM retention_record_meta WHERE path=? AND sha256=?",
            (_normalize_store_path(meta.get("source_path")), str(meta.get("source_sha256") or "")),
        ).fetchone()
        source_meta = _row_dict(source_meta)
        if source_meta:
            if str(source_meta.get("record_class") or "") != source_class:
                raise ValueError("Litigation repository source class disagrees with the linked source row.")
            if str(source_meta.get("document_type") or "").strip().lower() != source_type:
                raise ValueError("Litigation repository source document type disagrees with the linked source row.")
            if source_meta.get("legal_hold"):
                raise ValueError("Litigation repository source item is under legal hold.")
            if source_meta.get("keep_forever"):
                raise ValueError("Litigation repository source item is permanent.")
    if _source_is_permanent(source_class, source_type, classes):
        raise ValueError("Litigation repository source item is permanent.")
    if source_class == "litigation_other_matters":
        if not source_type:
            raise ValueError("Litigation repository source document type is unknown; disposal is refused.")
        if source_type in _permanent_types(source_entry) or source_type not in KNOWN_NON_PERMANENT_DOCUMENT_TYPES:
            raise ValueError("Litigation repository source item is permanent or unknown.")
    source_end = _hold_end(_parse_date(source_trigger, "source_trigger_date"), source_entry)
    if today <= source_end:
        raise ValueError("Litigation repository source matter is still under retention.")
    own_end = _add_years(marked, entry.get("hold_years") if isinstance(entry.get("hold_years"), int) else 4)
    return max(own_end, source_end)


def _append_mark_log(c, actor, action, path, sha256, detail):
    c.execute(
        "INSERT INTO retention_mark_log(at,actor,action,path,sha256,detail) VALUES(?,?,?,?,?,?)",
        (now(), actor, action, path, sha256, detail),
    )


def designate_keep_forever(c, request):
    _kevin_gate(request)
    path = str(request.get("path") or "").strip()
    digest = str(request.get("sha256") or "").strip()
    meta = _exact_row(c, path, digest)
    c.execute(
        "UPDATE retention_record_meta SET keep_forever=1 WHERE path=? AND sha256=?",
        (meta["path"], meta["sha256"]),
    )
    _append_mark_log(c, "Kevin", "keep_forever", meta["path"], meta["sha256"], "Kevin designated keep_forever")
    return {"keep_forever": True, "marked_by": "Kevin", "marked_date": _today()}


def mark_obsolete(c, request):
    _kevin_gate(request)
    status = str(request.get("obsolete_status") or "").strip().lower()
    if status not in MARK_VALUES:
        raise ValueError("Obsolete mark must be 'obsolete' or 'outdated'.")
    path = str(request.get("path") or "").strip()
    digest = str(request.get("sha256") or "").strip()
    meta = _exact_row(c, path, digest)
    if meta.get("record_class") != "litigation_repository":
        raise ValueError("Only a litigation_repository row can be marked obsolete or outdated.")
    if meta.get("obsolete_status") or meta.get("marked_date") or meta.get("marked_by"):
        raise ValueError("Repository item is already marked; re-marking is refused.")
    marked_date = _today()
    c.execute(
        """UPDATE retention_record_meta
           SET obsolete_status=?, marked_date=?, marked_by=?
           WHERE path=? AND sha256=?""",
        (status, marked_date, "Kevin", meta["path"], meta["sha256"]),
    )
    _append_mark_log(c, "Kevin", "mark", meta["path"], meta["sha256"], status)
    return {"obsolete_status": status, "marked_by": "Kevin", "marked_date": marked_date}


def unmark_obsolete(c, request):
    _kevin_gate(request)
    path = str(request.get("path") or "").strip()
    digest = str(request.get("sha256") or "").strip()
    meta = _exact_row(c, path, digest)
    if meta.get("record_class") != "litigation_repository":
        raise ValueError("Only a litigation_repository row can be unmarked.")
    c.execute(
        """UPDATE retention_record_meta
           SET obsolete_status=NULL, marked_date=NULL, marked_by=NULL
           WHERE path=? AND sha256=?""",
        (meta["path"], meta["sha256"]),
    )
    _append_mark_log(c, "Kevin", "unmark", meta["path"], meta["sha256"], "returned to permanent")
    return {"obsolete_status": None, "marked_by": "Kevin"}


def removal_queue(c, register=None):
    register = register or _retention_register()
    today = date.fromisoformat(_today())
    queued = []
    rows = c.execute("SELECT * FROM retention_record_meta WHERE record_class=?", ("litigation_repository",)).fetchall()
    for row in rows:
        meta = _row_dict(row)
        if _flagged(_matching_rows(c, meta.get("path"), meta.get("sha256"))):
            continue
        try:
            retain_until = _repository_retain_until(
                meta, register["classes"]["litigation_repository"], register["classes"], c, today
            )
        except ValueError:
            continue
        if today > retain_until:
            queued.append({
                "path": meta["path"],
                "sha256": meta["sha256"],
                "retain_until": retain_until.isoformat(),
                "queued": True,
                "auto_delete": False,
            })
    return queued


def _noncomputable_hold(entry, record_class=None):
    hold = entry.get("hold")
    if record_class == "litigation_repository" and hold == REPOSITORY_HOLD:
        return False
    if isinstance(hold, str) and hold.strip():
        return True
    years = entry.get("hold_years", "missing")
    days = entry.get("hold_days", "missing")
    has_years = isinstance(years, int)
    has_days = isinstance(days, int)
    if not has_years and not has_days:
        return True
    return False


def _hold_end(trigger, entry):
    if isinstance(entry.get("hold_years"), int):
        end = _add_years(trigger, entry["hold_years"])
    elif isinstance(entry.get("hold_days"), int):
        end = trigger + timedelta(days=entry["hold_days"])
    else:
        raise ValueError("Record class has no computable hold period.")
    # hold_years / hold_days is the full period. bam_insurance_claims and the
    # litigation classes use 7 years total after the trigger. Do not add the
    # global 1-year buffer on top of those rows.
    return end


def _item_retain_until(item, entry, classes):
    trigger = _parse_date(item.get("trigger_date"), "trigger_date")
    ends = [_hold_end(trigger, entry)]
    conditional = entry.get("conditional") if isinstance(entry.get("conditional"), dict) else None
    if item.get("tied_to_claim") is True or (conditional and item.get("tied_to_claim") is True):
        follow = (conditional or {}).get("follow_class") or "bam_insurance_claims"
        other = classes.get(follow)
        if not isinstance(other, dict) or _noncomputable_hold(other):
            raise ValueError("COI tied to a claim cannot compute the claims retention date.")
        claim_trigger = item.get("claim_trigger_date") or item.get("trigger_date")
        ends.append(_hold_end(_parse_date(claim_trigger, "claim_trigger_date"), other))
    minimum = entry.get("minimum_also")
    if minimum:
        other = classes.get(minimum)
        if not isinstance(other, dict) or _noncomputable_hold(other):
            raise ValueError(f"Record class minimum {minimum!r} has no computable hold period.")
        minimum_trigger = item.get("minimum_trigger_date") or item.get("trigger_date")
        ends.append(_hold_end(_parse_date(minimum_trigger, "minimum_trigger_date"), other))
    return max(ends)


def _scratch_overlap(path, record_class, classes):
    entry = classes[record_class]
    if entry.get("approval_tier") != "scratch":
        return
    for name, other in classes.items():
        if name == record_class or not isinstance(other, dict):
            continue
        if other.get("approval_tier") == "scratch":
            continue
        if _path_overlaps(path, _class_prefixes(other)):
            raise ValueError(
                f"Scratch-tier deletion refused: path overlaps stricter class {name!r}."
            )


def _check_retention(manifest_files, register, c=None):
    classes = register["classes"]
    today = date.fromisoformat(_today())
    tiers = []
    for item in manifest_files:
        if not isinstance(item, dict):
            raise ValueError("Each manifest entry needs a path and SHA-256.")
        record_class = str(item.get("record_class") or "").strip()
        if not record_class:
            raise ValueError("Each retirement item needs a record class for the retention register check.")
        if not str(item.get("trigger_date") or "").strip():
            raise ValueError("Each retirement item needs a trigger_date for the retention register check.")
        entry = classes.get(record_class)
        if not isinstance(entry, dict):
            raise ValueError(f"Record class {record_class!r} is missing from the retention register.")
        if entry.get("legal_hold") is True or item.get("legal_hold") is True:
            raise ValueError(f"Record class {record_class!r} is under legal hold.")
        if c is not None and _flagged(_matching_rows(c, item.get("path"), item.get("sha256"))):
            raise ValueError("Stored keep_forever or legal_hold refuses deletion.")
        repository_until = _check_litigation_rules(item, record_class, entry, classes, c, today)
        if entry.get("disposable") is False:
            raise ValueError(f"Record class {record_class!r} is not disposable under the retention register.")
        if entry.get("permanent_for") and item.get("filed_return") is True:
            raise ValueError(f"Record class {record_class!r} is permanent for this filed return.")
        if _noncomputable_hold(entry, record_class):
            raise ValueError(f"Record class {record_class!r} has a permanent or non-computable hold.")
        _scratch_overlap(item.get("path"), record_class, classes)
        retain_until = repository_until or _item_retain_until(item, entry, classes)
        if today <= retain_until:
            raise ValueError(
                f"Record class {record_class!r} is under retention until {retain_until.isoformat()}."
            )
        tiers.append(entry.get("approval_tier"))
    return tiers


def _register_tier(tiers):
    if any(tier == "permanent" for tier in tiers):
        return "permanent"
    if tiers and all(tier == "scratch" for tier in tiers):
        return "scratch"
    raise ValueError("Retention register approval_tier is missing or unknown.")


def _require_approvals(request, tier):
    kind = str(request.get("kind") or tier).strip().lower()
    if kind not in {"permanent", "scratch"}:
        raise ValueError("Retirement kind must be 'permanent' or 'scratch'.")
    if kind != tier:
        raise ValueError("Retirement kind disagrees with the retention register approval_tier.")
    if tier == "scratch":
        return
    approvals = request.get("approvals")
    if not isinstance(approvals, dict):
        raise ValueError("Permanent archival destruction requires roK plus all 8 approvers.")
    owner = str(approvals.get(RETENTION_OWNER) or "").strip().lower()
    if owner == "no-go":
        raise ValueError("Retention owner roK recorded a no-go; destruction is blocked.")
    if owner != "approve":
        raise ValueError("Permanent archival destruction requires roK approval.")
    for name in APPROVERS:
        vote = str(approvals.get(name) or "").strip().lower()
        if vote == "no-go":
            raise ValueError(f"Approver {name} recorded a no-go; destruction is blocked.")
        if vote != "approve":
            raise ValueError(f"Permanent archival destruction requires approval from {name}.")


def retire(root, c, request):
    """Authorize, audit, then unlink. A refused request leaves the files in place."""
    digest, files = manifest_digest(request.get("files"))
    register = _retention_register()
    tiers = _check_retention(request.get("files") or [], register, c)
    tier = _register_tier(tiers)
    evidence = request.get("evidence") or {}
    user = _current_user()
    if backup_verified(files, evidence):
        _require_approvals(request, tier)
        record_hash = _append_audit(c, user, "verified-backup", digest, "file-by-file backup and offsite readback passed")
        decision = {"authorized": True, "path": "verified-backup", "manifest_sha256": digest, "audit": record_hash}
    else:
        reason = break_glass_blocked(user, request)
        if reason:
            raise ValueError("Deletion blocked. Every file needs a SHA-256 backup and a verified offsite restore readback. " + reason)
        acknowledgements = request.get("acknowledgements")
        if acknowledgements != list(WARNINGS):
            raise ValueError("Break-glass requires each warning, in order, before the manifest confirmation.")
        import hmac
        phrase = confirmation_phrase(digest)
        supplied = str(request.get("confirmation") or "")
        if len(supplied) != len(phrase) or not hmac.compare_digest(supplied, phrase):
            raise ValueError("Confirmation must be the manifest-bound phrase for this exact file list.")
        record_hash = _append_audit(c, user, "break-glass", digest, "bamadmin bypassed backup and deletion blockers")
        decision = {"authorized": True, "path": "break-glass", "manifest_sha256": digest, "audit": record_hash}
    for path in _checked_paths(root, files):
        path.unlink()
    return decision
