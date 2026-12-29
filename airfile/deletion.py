"""Source retirement gate. Production cutover is not activated here.

Normal and bot callers may retire files only when every manifest member has a
file-by-file SHA-256 backup and a verified offsite restore readback of those
same bytes (intentionally stricter than pack-level readback). The dedicated
human admin account bamadmin may bypass that blocker from an interactive
session after the warnings and a manifest-bound confirmation.
Bots, service accounts, and the HTTP desk cannot invoke the bypass.
Note: OS account/ACL separation (dedicated bamadmin user, read-only service accounts)
remains the real security boundary; this module is defense-in-depth.
"""
import hashlib
import json
import os
import getpass
import re
from pathlib import Path

from engine import now

HUMAN_ADMIN = "bamadmin"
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


def retire(root, c, request):
    """Authorize, audit, then unlink. A refused request leaves the files in place."""
    digest, files = manifest_digest(request.get("files"))
    evidence = request.get("evidence") or {}
    try:
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
    except (ImportError, AttributeError, KeyError):
        user = getpass.getuser()
    if backup_verified(files, evidence):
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
