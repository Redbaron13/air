"""Pre-pipeline permanent identifier (PP) generator and repository helpers.

Every identifier generated for the pre-pipeline permanent system is hard-encoded
with ``PP`` at the front (``PP-...``). Generated identifiers are persisted into
the journal's ``identifier_registry`` table and exported to an identifier
repository JSON ledger under ``exports/identifier-repository.json``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

PP_PREFIX = "PP"
_TOKEN_RE = re.compile(r"[^A-Z0-9]+")
_PP_VALID_RE = re.compile(r"^PP(?:-[A-Z0-9_]+)+$|^PP[A-Z0-9_]{4,}$")

KIND_CODES = {
    "still": "PHO",
    "photo": "PHO",
    "video": "VID",
    "model3d": "MOD",
    "other": "OTH",
    "keyframe": "KFM",
    "location": "LOC",
    "place": "PLC",
    "shoot": "SHT",
    "overlap": "OVL",
    "case": "CAS",
    "copy": "CPY",
    "compiled": "CMP",
    "record": "DOC",
    "archive": "ARC",
    "media": "TMP",
    "webid": "WEB",
    "opra-request": "ORQ",
    "opra-record": "OPR",
    "checkout": "CKO",
}


def _clean_token(value: str | None, fallback: str, max_len: int = 12) -> str:
    cleaned = _TOKEN_RE.sub("", (value or "").upper())
    return (cleaned[:max_len] or fallback)


def build_pp_id(
    kind: str,
    *,
    project: str = "GEN",
    place: str = "0000",
    shoot: str = "00000",
    seq: int = 1,
    sha256: str | None = None,
    unique: str | None = None,
) -> str:
    """Mint a pre-pipeline permanent identifier hard-encoded with ``PP-``."""
    kind_code = KIND_CODES.get((kind or "").strip().lower(), _clean_token(kind, "GEN", 6))
    proj_tok = _clean_token(project, "GEN", 8)
    place_tok = _clean_token(place, "0000", 8)
    shoot_tok = _clean_token(shoot, "00000", 8)
    if seq < 1:
        raise ValueError("sequence must be >= 1")
    if unique:
        tail = _clean_token(unique, "0000", 8)
    elif sha256:
        tail = sha256.strip().upper()[:6]
    else:
        seed = f"{kind_code}:{proj_tok}:{place_tok}:{shoot_tok}:{seq}"
        tail = hashlib.sha256(seed.encode("utf-8")).hexdigest().upper()[:6]
    candidate = f"{PP_PREFIX}-{proj_tok}-{place_tok}-{shoot_tok}-{kind_code}{seq:04d}-{tail}"
    return validate_pp_id(candidate)


def ensure_pp_prefix(raw_id: str) -> str:
    """Hard-encode ``PP`` at the front of any pre-pipeline permanent identifier."""
    cleaned = str(raw_id or "").strip()
    if not cleaned:
        raise ValueError("Cannot prefix an empty identifier.")
    if cleaned.startswith(f"{PP_PREFIX}-"):
        return validate_pp_id(cleaned)
    if cleaned.startswith(PP_PREFIX):
        body = cleaned[len(PP_PREFIX) :].lstrip("-")
        return validate_pp_id(f"{PP_PREFIX}-{body}" if body else cleaned)
    return validate_pp_id(f"{PP_PREFIX}-{cleaned.upper()}")


def validate_pp_id(value: str) -> str:
    """Verify that ``value`` is a valid ``PP``-prefixed permanent identifier."""
    text = str(value or "").strip()
    if not text.startswith(PP_PREFIX):
        raise ValueError(f"Pre-pipeline permanent identifier must start with '{PP_PREFIX}': {value!r}")
    if not _PP_VALID_RE.fullmatch(text):
        raise ValueError(f"Invalid pre-pipeline permanent identifier format: {value!r}")
    return text


def now_utc_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def write_identifier_repository(
    records: list[dict],
    output_path: Path,
    *,
    mirror_path: Path | None = None,
) -> Path:
    """Write a deterministic identifier repository JSON snapshot."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "air-identifier-repository/v1",
        "pp_prefix": PP_PREFIX,
        "generated_at": now_utc_iso(),
        "count": len(records),
        "identifiers": records,
    }
    encoded = json.dumps(payload, indent=2, sort_keys=False) + "\n"
    output_path.write_text(encoded, encoding="utf-8")
    env_repo = os.environ.get("AIR_IDENTIFIER_REPO_PATH")
    target = mirror_path or (Path(env_repo).expanduser() if env_repo else None)
    if target is not None and target.resolve() != output_path.resolve():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(encoded, encoding="utf-8")
    return output_path


# ---------------------------------------------------------------------------
# v1.0.0-rc merged Website PPID helpers (PR #17 `build_pp_id` above is RETIRED
# into `expired` schema per Dec 21, 2026 — retained here only for legacy reads).
# ---------------------------------------------------------------------------
from pipeline.air._v1_ids_loader import load_v1_ids  # noqa: E402

_v1_ids = load_v1_ids()
WEBSITE_PPID_RE = _v1_ids.WEBSITE_PPID_RE
build_website_ppid = _v1_ids.build_website_ppid
validate_website_ppid = _v1_ids.validate_website_ppid
