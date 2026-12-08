"""Offline recovery sets for general and private stores. Never overwrite a store."""
import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from engine import sha

MARKER = ".recovery-inspection"
EXCLUDE = {".maintenance.lock","worker.lock","jobs.lock",MARKER}
DATABASES = {"registry.sqlite","opra.sqlite","Database/tempID.db"}


@contextlib.contextmanager
def gate(root, exclusive=False):
    root.mkdir(mode=0o700,exist_ok=True,parents=True)
    with (root/".maintenance.lock").open("a") as f:
        try:
            fcntl.flock(f,(fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Store in use. Stop the console, CLI workers and private watcher, then retry.") from None
        yield


def separate(source,dest):
    if source.is_relative_to(dest) or dest.is_relative_to(source) or dest.exists():
        raise ValueError("Choose a new destination outside the source tree. Existing stores are preserved.")
    dest.parent.mkdir(parents=True,exist_ok=True)


def inventory(folder):
    rows={}
    for parent,dirs,names in os.walk(folder):
        for name in dirs+names:
            path=Path(parent)/name
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError("Snapshot contains a link or special file. Inspect "+name)
        for name in names:
            path=Path(parent)/name
            rows[path.relative_to(folder).as_posix()]=sha(path)
    return rows


def capacity(source,destination):
    """Estimate allocated blocks and directory entries before starting a full copy."""
    stats=os.statvfs(destination)
    block=stats.f_frsize or 4096
    needed=0;entries=0
    for parent,dirs,files in os.walk(source):
        needed+=block*(1+len(dirs));entries+=len(files)+len(dirs)+1
        for filename in files:
            size=(Path(parent)/filename).lstat().st_size
            needed+=max(block,((size+block-1)//block)*block)
    free=stats.f_bavail*block
    if needed>free or (stats.f_files and entries>stats.f_favail):
        raise ValueError(f"Insufficient destination capacity: estimated {needed:,} bytes / {entries:,} entries, {free:,} bytes free. Choose a larger volume.")
    return needed


def dbcopy(src,dst):
    with contextlib.closing(sqlite3.connect(src.resolve().as_uri()+"?mode=ro",uri=True)) as a, contextlib.closing(sqlite3.connect(dst)) as b:
        a.backup(b)
        if b.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
            raise ValueError("Database integrity check failed. Preserve source and inspect storage.")


def snapshot(root,dest):
    separate(root,dest)
    dbs=[n for n in DATABASES if (root/n).is_file()]
    if len(dbs)!=1 or (root/MARKER).exists():
        raise ValueError("Select one active general, private, or AIR media library.")
    database=dbs[0]
    with gate(root,True), tempfile.TemporaryDirectory(dir=dest.parent) as td:
        capacity(root,dest.parent)
        work=Path(td)/"set";data=work/"data";data.mkdir(parents=True,mode=0o700)
        for parent,dirs,names in os.walk(root):
            rel=Path(parent).relative_to(root)
            for name in dirs+names:
                path=Path(parent)/name
                if path.is_symlink() or not (path.is_dir() or path.is_file()):
                    raise ValueError("Snapshot contains unsupported link or special file: "+name)
            (data/rel).mkdir(parents=True,exist_ok=True)
            for name in names:
                if (rel/name).as_posix() in EXCLUDE|{database,database+"-wal",database+"-shm"}:continue
                src=Path(parent)/name;dst=data/rel/name
                shutil.copy2(src,dst)
                if sha(src)!=sha(dst):raise ValueError("File changed during snapshot: "+name)
        dbcopy(root/database,data/database)
        manifest={"format":1,"database":database,"source_root":str(root.resolve()),"files":inventory(data)}
        (work/"manifest.json").write_text(json.dumps(manifest,sort_keys=True))
        digest=sha(work/"manifest.json")
        work.rename(dest)
        return digest


def restore(source,dest,expected):
    separate(source,dest)
    if sha(source/"manifest.json")!=expected:
        raise ValueError("Recovery manifest digest differs from the independent receipt.")
    manifest=json.loads((source/"manifest.json").read_text())
    if manifest.get("format")!=1 or manifest.get("database") not in DATABASES:
        raise ValueError("Unsupported recovery format.")
    capacity(source/"data",dest.parent)
    if inventory(source/"data")!=manifest["files"]:
        raise ValueError("Snapshot inventory or hash mismatch. Use another verified set.")
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        work=Path(td)/"copy"
        try:shutil.copytree(source/"data",work)
        except shutil.Error as exc:
            first=exc.args[0][0][-1] if exc.args and isinstance(exc.args[0],list) and exc.args[0] else "I/O error"
            raise ValueError("Recovery copy interrupted. Check capacity and permissions, then retry a new destination. "+str(first)[:200]) from None
        if inventory(work)!=manifest["files"]:raise ValueError("Restored copy differs from snapshot.")
        (work/MARKER).write_text(expected)
        work.rename(dest)
    return len(manifest["files"])


def activate(root,source,expected,latest):
    """Promote a checked recovery copy, explicitly fencing the previous writer."""
    if latest!=expected:
        raise ValueError("Restore digest differs from the independently retained latest cutover receipt.")
    if not (root/MARKER).is_file() or (root/MARKER).read_text()!=expected:
        raise ValueError("Select the locked copy verified against this snapshot.")
    if sha(source/"manifest.json")!=expected:raise ValueError("Wrong recovery set.")
    manifest=json.loads((source/"manifest.json").read_text())
    with gate(root,True):
        files=inventory(root)
        for name in (MARKER,".maintenance.lock"):files.pop(name,None)
        if files!=manifest["files"]:raise ValueError("Recovery copy has changed. Restore a fresh copy.")
        database=manifest["database"]
        if database=="Database/tempID.db":
            if str(root.resolve())!=manifest.get("source_root"):
                raise ValueError("AIR media rows contain absolute paths. Restore to the original mount path with consumers stopped.")
            (root/MARKER).unlink()
            return
        from production import enabled,check
        with contextlib.closing(sqlite3.connect(root/database)) as c,c:
            binding=c.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()[0]
            if binding!="local" or (root/".airfile-production").exists():
                if not enabled():raise ValueError("Externally bound recovery requires production mode and an available reconciled issuer.")
                check(c,private=database=="opra.sqlite")
            if database=="registry.sqlite":
                c.execute("UPDATE settings SET value='0' WHERE key IN ('current','historical','records','render_auto','archive_auto','backup_auto')")
                c.execute("UPDATE releases SET revoked=1")
                c.execute("DELETE FROM settings WHERE key='delivery_secret'")
                c.execute("DELETE FROM decisions WHERE job IN (SELECT id FROM jobs WHERE status IN ('queued','running') AND kind IN ('deliver','restore'))")
                c.execute("UPDATE jobs SET status='failed',error='Interrupted by recovery. Inspect dependencies and approve retry.' WHERE status IN ('queued','running')")
        (root/MARKER).unlink()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    for cmd in ("snapshot","restore"):
        p=sub.add_parser(cmd);p.add_argument("source",type=Path);p.add_argument("destination",type=Path)
        if cmd=="restore":p.add_argument("--sha256",required=True)
    p=sub.add_parser("activate");p.add_argument("source",type=Path);p.add_argument("destination",type=Path)
    p.add_argument("--sha256",required=True);p.add_argument("--latest-receipt",type=Path,required=True)
    p.add_argument("--previous-writer-fenced",action="store_true",required=True)
    p=sub.add_parser("new-test");p.add_argument("destination",type=Path)
    a=parser.parse_args();os.umask(0o077)
    if a.action=="new-test":
        if any(os.environ.get(k) for k in ("AIRFILE_BAMID_ID","AIRFILE_BAMID_COMMAND","AIRFILE_PAPERLESS_URL","AIRFILE_PAPERLESS_TOKEN")) or os.environ.get("AIRFILE_MODE","pilot")!="pilot":
            raise ValueError("Use a clean test environment without production bindings.")
        a.destination.mkdir(mode=0o700,parents=True,exist_ok=False)
        from engine import init
        init(a.destination);print(a.destination.resolve());return
    src=a.source.resolve(strict=True);dst=a.destination.resolve()
    if a.action=="activate":
        activate(dst,src,a.sha256,a.latest_receipt.read_text().strip())
        print("Recovery copy activated. Restore approvals, intake and filing must be reviewed.");return
    print(snapshot(src,dst) if a.action=="snapshot" else restore(src,dst,a.sha256))

if __name__=="__main__":main()
