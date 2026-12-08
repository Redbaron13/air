"""Pinned encrypted restic adapter for ordinary tier B archives."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


def command(*args,**kwargs):
    env=dict(os.environ,RESTIC_REPOSITORY=os.environ["AIRFILE_RESTIC_REPOSITORY"])
    if not env.get("RESTIC_PASSWORD_FILE") and not env.get("RESTIC_PASSWORD_COMMAND"):
        raise ValueError("Set the restic password file or password command for the backup identity.")
    try:
        return subprocess.run(["restic",*args],env=env,check=True,timeout=3600,stderr=subprocess.PIPE,**kwargs)
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError("Restic failed. Check credentials, connectivity, repository lock and free space.") from exc


def identity():
    configured=os.environ.get("AIRFILE_RESTIC_ID","")
    if not re.fullmatch("[a-f0-9]{64}",configured):raise ValueError("Pin the full restic repository ID before backup.")
    current=json.loads(command("cat","config",stdout=subprocess.PIPE).stdout)["id"]
    if current!=configured:raise ValueError("Wrong restic repository. Restore the registered target configuration.")
    return "restic-"+current


def protect(source,name,expected,task,target):
    if target!=identity():raise ValueError("Restic target changed.")
    tag="airfile-"+task
    def snapshots():
        return json.loads(command("snapshots","--json","--tag",tag,stdout=subprocess.PIPE).stdout) or []
    saved=snapshots()
    if not saved:
        with source.open("rb") as f:command("backup","--stdin","--stdin-filename",name,"--tag",tag,stdin=f,stdout=subprocess.DEVNULL)
        saved=snapshots()
    if not saved:raise ValueError("No committed restic snapshot found.")
    return sorted(saved,key=lambda r:r["time"])[-1]["id"]


@contextlib.contextmanager
def recover(proof):
    if proof["target"]!=identity():raise ValueError("Restic target differs from protected-copy receipt.")
    if not re.fullmatch("[a-f0-9]{64}",proof["snapshot"]):raise ValueError("Invalid pinned restic snapshot.")
    with tempfile.TemporaryDirectory() as d:
        path=Path(d)/"archive.zip"
        with path.open("xb") as out:command("dump",proof["snapshot"],"/"+proof["name"],stdout=out)
        yield path
