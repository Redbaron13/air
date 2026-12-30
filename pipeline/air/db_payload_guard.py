"""Reject media-sync payloads that must never reach the Postgres DB host.

Scope: this guard applies only to the media tables written by
``pipeline/air/sync.py``. It must NOT be applied to ``opra.*``
(custodian/agency contact names), ``biz.*`` (client names), or
``priv.place_geo`` (GPS by design). Tables outside the media allowlist
are out of scope and are a no-op: they are not inspected or rewritten.

Allowed on media tables: NAS-relative paths such as G_OriginalMedia/BAM/...
Refused on media tables: original media bytes, thumbnails, base64 blobs,
absolute or machine-local paths, GPS, XMP, camera serials, OneDrive IDs,
personal names.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath, PureWindowsPath

# Media tables written by pipeline/air/sync.py. Other schemas are out of scope.
MEDIA_SYNC_TABLES = frozenset(
    {
        "assets",
        "filename_history",
        "duplicates",
        "keyframes",
        "tag_definitions",
        "tag_assignments",
        "tag_overrides",
        "tag_proposals",
        "ai_passes",
        "locations",
        "before_after_candidates",
        "before_after_members",
        "similar_shot_groups",
        "similar_shot_members",
        "overlap_links",
        "overlap_members",
        "model_view_sets",
        "model_view_members",
        "asset_copies",
        "public_copy_approvals",
        "place_shoots",
        "place_audit",
        "case_studies",
        "publication_records",
        "identifier_registry",
        "asset_relations",
    }
)

NAS_SHARE_PREFIXES = (
    "G_OriginalMedia/",
    "M_Medialibrary/",
    "R_OPRA/",
    "A_Archives/",
    "K_Personal/",
    "B_BAM/",
    "E_Education/",
    "L_Library/",
    "W_WorkDir/",
    "C_CopyBackups/",
    "T_Transfer/",
    "N_MediaPipeliNe/",
    "paperless/",
    "F_FileShare/",
    "D_Development/",
)

PATH_KEYS = frozenset(
    {
        "original_path",
        "resize_path",
        "staging_path",
        "duplicate_path",
        "path",
        "original_store",
    }
)
GPS_KEYS = frozenset({"latitude", "longitude", "altitude_m", "gps", "gps_lat", "gps_lon", "gpslatitude", "gpslongitude"})
SERIAL_KEYS = frozenset({"camera_serial", "serial", "serial_number", "device_serial", "body_serial"})
XMP_KEYS = frozenset({"xmp", "xmp_blob", "xmp_xml", "xmp_packet"})
ONEDRIVE_KEYS = frozenset({"onedrive_id", "onedrive_item_id", "drive_item_id", "driveid", "item_id"})
NAME_KEYS = frozenset(
    {
        "personal_name",
        "person_name",
        "full_name",
        "owner_name",
        "client_name",
        "first_name",
        "last_name",
        "given_name",
        "family_name",
    }
)
MEDIA_KEYS = frozenset(
    {
        "bytes",
        "media_bytes",
        "original_bytes",
        "thumbnail",
        "thumbnail_bytes",
        "thumb_bytes",
        "preview_bytes",
        "image_bytes",
        "base64",
        "blob",
    }
)

_ABS_UNIX = re.compile(r"^(/|\\\\)")
_ABS_WIN = re.compile(r"^[A-Za-z]:[\\/]")
_HOME = re.compile(r"^~(/|\\|$)")
_FILE_URI = re.compile(r"^file:", re.I)
_BASE64_BLOB = re.compile(r"^(?:data:[^;]+;base64,)?[A-Za-z0-9+/]{80,}={0,2}$")
_XMP_MARK = re.compile(r"<x:xmpmeta|<rdf:RDF|xmlns:xmp", re.I)
_GPS_MARK = re.compile(r"\bGPS(Latitude|Longitude|Altitude)\b", re.I)


class DbPayloadRefused(ValueError):
    """Postgres write refused because the payload contains forbidden content."""


def _as_posix(value: str) -> str:
    return value.replace("\\", "/")


def is_machine_local_path(value: str) -> bool:
    text = value.strip()
    if not text:
        return False
    if _ABS_UNIX.search(text) or _ABS_WIN.search(text) or _HOME.search(text) or _FILE_URI.search(text):
        return True
    if text.startswith("//") or text.startswith("\\\\"):
        return True
    lowered = text.lower()
    if "/users/" in lowered or "/home/" in lowered or "/tmp/" in lowered or "/var/folders/" in lowered:
        return True
    if "appdata\\" in lowered or "appdata/" in lowered:
        return True
    return False


def is_allowed_nas_relative_path(value: str) -> bool:
    text = _as_posix(value.strip()).lstrip("./")
    return any(text.startswith(prefix) for prefix in NAS_SHARE_PREFIXES)


def to_nas_or_library_relative(value: str, *, library_root: str | None = None) -> str | None:
    """Return a NAS-relative or library-relative path, or None if it cannot be stored."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return text
    posix = _as_posix(text)
    if is_allowed_nas_relative_path(posix) and not is_machine_local_path(posix):
        return posix
    for prefix in NAS_SHARE_PREFIXES:
        marker = "/" + prefix
        idx = posix.find(marker)
        if idx >= 0:
            return posix[idx + 1 :]
        if posix.startswith(prefix):
            return posix
    if library_root:
        root = _as_posix(str(library_root)).rstrip("/")
        if posix == root:
            return "."
        if posix.startswith(root + "/"):
            return posix[len(root) + 1 :]
    if not is_machine_local_path(posix) and not PureWindowsPath(text).is_absolute() and not PurePosixPath(posix).is_absolute():
        return posix
    return None


def _refuse(reason: str) -> None:
    raise DbPayloadRefused(f"Postgres write refused: {reason}")


def _check_scalar(key: str, value, *, table: str) -> None:
    key_l = str(key).lower()
    if value is None or value == "":
        if key_l in GPS_KEYS and value not in (None, ""):
            _refuse(f"{table}.{key} contains GPS")
        return
    if isinstance(value, (bytes, bytearray, memoryview)):
        _refuse(f"{table}.{key} contains original media bytes or a binary blob")
    if key_l in MEDIA_KEYS:
        _refuse(f"{table}.{key} contains media bytes, a thumbnail, or a blob field")
    if key_l in GPS_KEYS:
        _refuse(f"{table}.{key} contains GPS ({value!r})")
    if key_l in SERIAL_KEYS:
        _refuse(f"{table}.{key} contains a camera or device serial")
    if key_l in XMP_KEYS:
        _refuse(f"{table}.{key} contains XMP")
    if key_l in ONEDRIVE_KEYS:
        _refuse(f"{table}.{key} contains a OneDrive ID")
    if key_l in NAME_KEYS:
        _refuse(f"{table}.{key} contains a personal name")
    if isinstance(value, str):
        if key_l in PATH_KEYS or key_l.endswith("_path") or key_l.endswith("_store"):
            if is_machine_local_path(value) and not is_allowed_nas_relative_path(value):
                _refuse(f"{table}.{key} contains an absolute or machine-local path ({value!r})")
        if _BASE64_BLOB.fullmatch(value.strip()):
            _refuse(f"{table}.{key} contains a base64 blob")
        if _XMP_MARK.search(value):
            _refuse(f"{table}.{key} contains XMP")
        if _GPS_MARK.search(value):
            _refuse(f"{table}.{key} contains GPS metadata")
        if "onedrive" in key_l and value.strip():
            _refuse(f"{table}.{key} contains a OneDrive ID")


def in_media_sync_scope(table: str) -> bool:
    """True when the table is written by pipeline/air/sync.py."""
    return str(table) in MEDIA_SYNC_TABLES


def audit_payload(payload: dict) -> list[str]:
    """Return human-readable findings. Empty list means the payload is allowed.

    Tables outside MEDIA_SYNC_TABLES are out of scope and produce no findings.
    """
    findings = []
    if not isinstance(payload, dict):
        return ["payload is not a table map"]
    for table, rows in payload.items():
        if not in_media_sync_scope(table):
            continue
        if not isinstance(rows, list):
            findings.append(f"{table} is not a row list")
            continue
        for index, row in enumerate(rows):
            if not isinstance(row, dict):
                findings.append(f"{table}[{index}] is not a row object")
                continue
            for key, value in row.items():
                try:
                    if isinstance(value, dict):
                        _check_mapping(f"{table}.{key}", value, table=table)
                    elif isinstance(value, list):
                        for item in value:
                            if isinstance(item, dict):
                                _check_mapping(f"{table}.{key}", item, table=table)
                            else:
                                _check_scalar(key, item, table=table)
                    else:
                        _check_scalar(key, value, table=table)
                except DbPayloadRefused as exc:
                    findings.append(str(exc))
    return findings


def _check_mapping(label: str, mapping: dict, *, table: str) -> None:
    for key, value in mapping.items():
        if isinstance(value, dict):
            _check_mapping(f"{label}.{key}", value, table=table)
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    _check_mapping(f"{label}.{key}", item, table=table)
                else:
                    _check_scalar(key, item, table=table)
        else:
            _check_scalar(key, value, table=table)


def assert_safe_for_postgres(payload: dict) -> None:
    findings = audit_payload(payload)
    if findings:
        raise DbPayloadRefused(findings[0] if len(findings) == 1 else "Postgres write refused: " + "; ".join(findings[:8]))


def sanitize_payload(payload: dict, *, library_root: str | None = None) -> dict:
    """Return a copy safe to send to Postgres. GPS is nulled; paths rewritten or refused."""
    cleaned: dict = {}
    for table, rows in payload.items():
        if not in_media_sync_scope(table):
            cleaned[table] = rows
            continue
        out_rows = []
        for row in rows:
            item = dict(row)
            for key in list(item):
                key_l = str(key).lower()
                value = item[key]
                if key_l in GPS_KEYS:
                    item[key] = None
                    continue
                if key_l in SERIAL_KEYS or key_l in XMP_KEYS or key_l in ONEDRIVE_KEYS or key_l in NAME_KEYS or key_l in MEDIA_KEYS:
                    if value not in (None, "", [], {}):
                        _refuse(f"{table}.{key} contains forbidden field content")
                    item[key] = None if value == "" else value
                    continue
                if isinstance(value, (bytes, bytearray, memoryview)):
                    _refuse(f"{table}.{key} contains original media bytes or a binary blob")
                if isinstance(value, str) and (key_l in PATH_KEYS or key_l.endswith("_path") or key_l.endswith("_store")):
                    rewritten = to_nas_or_library_relative(value, library_root=library_root)
                    if rewritten is None:
                        _refuse(f"{table}.{key} contains an absolute or machine-local path ({value!r})")
                    item[key] = rewritten
            out_rows.append(item)
        cleaned[table] = out_rows
    assert_safe_for_postgres(cleaned)
    return cleaned
