#!/usr/bin/env python3
"""Dry-run-first subfolder scaffolder for `bamnas` CATID folders (Decision 2A).

Reads `default_nas_folder` values from `STARTER_CATIDS` (or an existing `nasid.sqlite`).
Refuses to touch protected top-level shares (`G_OriginalMedia`, `M_Medialibrary`,
`R_OPRA`, `A_Archives`). Prints planned folders by default; pass `--apply` to create them.
"""

from __future__ import annotations

import argparse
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
        rel = (entry or "").strip().strip("/\\").replace("\\", "/")
        if not rel:
            continue
        top = rel.split("/", 1)[0]
        if top in PROTECTED_SHARES:
            raise ValueError(f"Refusing to scaffold inside protected share: {rel!r}")
        cleaned.add(rel)
    return sorted(cleaned)


def scaffold(nas_root: Path, folders: list[str], *, apply: bool = False) -> dict[str, list[str]]:
    created: list[str] = []
    existing: list[str] = []
    planned: list[str] = []
    for rel in folders:
        target = nas_root / Path(rel)
        if target.is_dir():
            existing.append(rel)
        elif apply:
            target.mkdir(parents=True, exist_ok=True)
            created.append(rel)
        else:
            planned.append(rel)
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
