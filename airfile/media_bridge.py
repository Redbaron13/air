"""Copy a verified master to a configured AIR analysis library. Never move it."""
import contextlib
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from engine import db, sha
from workflows import verified, IMAGE, VIDEO


def library(root):
    value=os.environ.get("AIRFILE_ANALYSIS_LIBRARY")
    if not value or not Path(value).is_absolute():
        raise ValueError("Set AIRFILE_ANALYSIS_LIBRARY to a dedicated absolute AIR library path.")
    dest=Path(value).resolve()
    if dest.is_relative_to(root.resolve()) or root.resolve().is_relative_to(dest) or any((p/".airfile-private").exists() for p in (dest,*dest.parents)):
        raise ValueError("Choose a separate general media analysis library.")
    return dest


def mapping(dest,digest):
    journal=dest/"Database/tempID.db"
    if not journal.is_file():return None
    with contextlib.closing(sqlite3.connect(journal.as_uri()+"?mode=ro",uri=True)) as c:
        row=c.execute("SELECT temp_id,compiled_id FROM assets WHERE sha256=?",(digest,)).fetchone()
    return {"temp_id":row[0],"compiled_id":row[1]} if row else None


def handoff(root,operation):
    dest=library(root)
    with contextlib.closing(db(root)) as c:
        row=c.execute("SELECT hash,suffix FROM ops WHERE id=? AND kind='media' AND status='preserved'",(operation,)).fetchone()
    if not row or row[1] not in (IMAGE|VIDEO)-{".ppm"}:raise ValueError("Choose a preserved supported still or video.")
    digest,suffix=row
    origin=root/"objects"/digest[:2]/digest
    verified(origin,digest)
    ids=mapping(dest,digest)
    if ids:return {"state":"indexed","sha256":digest,**ids}
    inbox=dest/"input"/"airfile"
    inbox.mkdir(parents=True,exist_ok=True)
    out=inbox/(digest+suffix)
    if not out.exists():
        with tempfile.NamedTemporaryFile(dir=dest,delete=False) as f:tmp=Path(f.name)
        try:
            shutil.copy2(origin,tmp);verified(tmp,digest)
            try:os.link(tmp,out)
            except FileExistsError:pass
        finally:tmp.unlink(missing_ok=True)
    verified(out,digest)
    return {"state":"ready for AIR prep scan","sha256":digest}
