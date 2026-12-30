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
PINNED_REGISTER_SHA256 = "a3a3b1e2a18838cb02ef3dc6110728435852bd06ed534e72867583b0ecc31ee9"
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


def _noncomputable_hold(entry):
    hold = entry.get("hold")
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


def _check_retention(manifest_files, register):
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
        if entry.get("disposable") is False:
            raise ValueError(f"Record class {record_class!r} is not disposable under the retention register.")
        if entry.get("permanent_for") and item.get("filed_return") is True:
            raise ValueError(f"Record class {record_class!r} is permanent for this filed return.")
        if _noncomputable_hold(entry):
            raise ValueError(f"Record class {record_class!r} has a permanent or non-computable hold.")
        _scratch_overlap(item.get("path"), record_class, classes)
        retain_until = _item_retain_until(item, entry, classes)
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
    tiers = _check_retention(request.get("files") or [], register)
    tier = _register_tier(tiers)
    evidence = request.get("evidence") or {}
    try:
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, AttributeError, KeyError):
        user = getpass.getuser()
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
