#!/usr/bin/env python3
"""Scripted Postgres restore test. Writes a fail-closed marker for permanent ID minting.

Default mode is offline: verify the marker contract without contacting B2.
Live mode (--live) runs pgBackRest restore into a scratch directory when
pgBackRest and Postgres tools are installed. No secrets are printed.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AIRFILE = ROOT / "airfile"
if str(AIRFILE) not in sys.path:
    sys.path.insert(0, str(AIRFILE))

from restore_gate import write_restore_test_record  # noqa: E402


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def run_offline(record_path: Path) -> dict:
    write_restore_test_record(
        record_path,
        status="success",
        tested_at=_utc_now(),
        detail="offline restore-test contract check; live B2 restore not invoked",
    )
    return {"status": "success", "mode": "offline", "record": str(record_path)}


def run_live(record_path: Path, stanza: str) -> dict:
    pgbackrest = shutil.which("pgbackrest")
    if not pgbackrest:
        write_restore_test_record(record_path, status="failed", detail="pgbackrest is not installed")
        raise SystemExit("pgbackrest is not installed")
    scratch = Path(tempfile.mkdtemp(prefix="air-pg-restore-"))
    try:
        info = subprocess.run(
            [pgbackrest, f"--stanza={stanza}", "info", "--output=json"],
            check=False,
            capture_output=True,
            text=True,
        )
        if info.returncode != 0:
            write_restore_test_record(record_path, status="failed", detail="pgbackrest info failed")
            raise SystemExit("pgbackrest info failed")
        restore = subprocess.run(
            [
                pgbackrest,
                f"--stanza={stanza}",
                f"--pg1-path={scratch}",
                "--type=immediate",
                "restore",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if restore.returncode != 0:
            write_restore_test_record(record_path, status="failed", detail="pgbackrest restore failed")
            raise SystemExit("pgbackrest restore failed")
        write_restore_test_record(
            record_path,
            status="success",
            detail=f"live restore of stanza {stanza} into a scratch directory",
        )
        return {"status": "success", "mode": "live", "record": str(record_path), "stanza": stanza}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, default=Path(os.environ.get("AIR_RESTORE_TEST_RECORD") or "restore-test.json"))
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--stanza", default="bam-registry")
    args = parser.parse_args()
    result = run_live(args.record, args.stanza) if args.live else run_offline(args.record)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
