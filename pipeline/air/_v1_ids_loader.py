"""Working-directory-independent loader for airfile/v1_ids.py.

Avoids colliding with sibling `airfile/airfile.py` when launched from inside `airfile/`.
"""

from __future__ import annotations

import importlib.util
from functools import lru_cache
from pathlib import Path
from types import ModuleType


@lru_cache(maxsize=1)
def load_v1_ids() -> ModuleType:
    path = Path(__file__).resolve().parents[2] / "airfile" / "v1_ids.py"
    spec = importlib.util.spec_from_file_location("_air_v1_ids_shared", path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load v1_ids module from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
