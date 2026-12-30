#!/usr/bin/env python3
"""Dry-run-first subfolder scaffolder for `bamnas` CATID folders (Decision 2A).

Reads `default_nas_folder` values from `STARTER_CATIDS` (or an existing `nasid.sqlite`).
Refuses to touch protected top-level shares (`G_OriginalMedia`, `M_Medialibrary`,
`R_OPRA`, `A_Archives`). Prints planned folders by default; pass `--apply` to create them.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

_ROOT = str(Path(__file__).resolve().parents[1])
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    from airfile.nasid import NasRegistry, STARTER_CATIDS
except (ImportError, ModuleNotFoundError):
    _AIRFILE = str(Path(__file__).resolve().parents[1] / "airfile")
    if _AIRFILE not in sys.path:
        sys.path.insert(0, _AIRFILE)
    from nasid import NasRegistry, STARTER_CATIDS  # type: ignore[no-redef]

PROTECTED_SHARES = frozenset({"G_OriginalMedia", "M_Medialibrary", "R_OPRA", "A_Archives"})


def _safe_rel_folder(entry: str) -> str:
    """Validate relative folder string; reject absolute paths, drive prefixes, and `..` traversal."""
    raw = (entry or "").strip().replace("\\", "/")
    if not raw:
        return ""
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise ValueError(f"Absolute path not allowed in NAS folder: {entry!r}")
    parts = [p for p in raw.split("/") if p and p != "."]
    if any(p == ".." for p in parts):
        raise ValueError(f"Path traversal ('..') not allowed in NAS folder: {entry!r}")
    return "/".join(parts)


def collect_folders(db_path: Path | None = None) -> list[str]:
    if db_path and db_path.is_file():
        reg = NasRegistry(db_path)
        try:
            raw = [c["default_nas_folder"] for c in reg.list_catids(include_inactive=False)]
        finally:
            reg.close()
    else:
        raw = [row[4] for row in STARTER_CATIDS]
    cleaned: set[str] = set()
    for entry in raw:
        rel = _safe_rel_folder(entry)
        if not rel:
            continue
        top = rel.split("/", 1)[0]
        if top in PROTECTED_SHARES:
            raise ValueError(f"Refusing to scaffold inside protected share: {rel!r}")
        cleaned.add(rel)
    return sorted(cleaned)


def scaffold(nas_root: Path, folders: list[str], *, apply: bool = False) -> dict[str, list[str]]:
    root = nas_root.resolve()
    created: list[str] = []
    existing: list[str] = []
    planned: list[str] = []
    for rel in folders:
        safe_rel = _safe_rel_folder(rel)
        if not safe_rel:
            continue
        target = (root / Path(safe_rel)).resolve()
        if not target.is_relative_to(root):
            raise ValueError(f"Resolved scaffold path escapes NAS root: {rel!r}")
        if safe_rel.split("/", 1)[0] in PROTECTED_SHARES:
            raise ValueError(f"Refusing to scaffold inside protected share: {safe_rel!r}")
        if target.is_dir():
            existing.append(safe_rel)
        elif apply:
            target.mkdir(parents=True, exist_ok=True)
            created.append(safe_rel)
        else:
            planned.append(safe_rel)
    return {"created": created, "existing": existing, "planned": planned}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--nas-root", type=Path, required=True, help="Root mount containing top-level bamnas shares")
    p.add_argument("--db", type=Path, default=None, help="Optional nasid.sqlite (defaults to STARTER_CATIDS)")
    p.add_argument("--apply", action="store_true", help="Actually create folders (default is dry-run)")
    a = p.parse_args()
    folders = collect_folders(a.db)
    res = scaffold(a.nas_root, folders, apply=a.apply)
    mode = "APPLY" if a.apply else "DRY-RUN"
    print(f"[{mode}] root={a.nas_root} total={len(folders)}")
    for k in ("planned", "created", "existing"):
        if res[k]:
            print(f"  {k} ({len(res[k])}):")
            for rel in res[k]:
                print(f"    {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
