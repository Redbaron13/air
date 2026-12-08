"""Explicit container expansion and composite-master lineage."""
import contextlib
import json
from pathlib import Path,PurePosixPath
import tempfile
import zipfile
import stat
import shutil

from engine import db,stage,sha,event,now
from evidence import inspect_container
from repository import verify

SCHEMA="""
CREATE TABLE IF NOT EXISTS expansions(container TEXT,delivery TEXT UNIQUE,manifest TEXT,PRIMARY KEY(container,delivery));
CREATE TABLE IF NOT EXISTS products(master TEXT PRIMARY KEY,type TEXT,crs TEXT,units TEXT,parents TEXT,operator_reason TEXT,at TEXT);
"""


def expand(root,receipt,key):
    checked=verify(root,receipt);digest=checked["expected"];blob=root/"objects"/digest[:2]/digest
    if not checked["match"] or inspect_container(blob)["structure"]!="CRC verified":
        raise ValueError("Choose a verified, readable ZIP within the inspection budget.")
    import bamid
    delivery=bamid.key("expand",receipt,key)
    with tempfile.TemporaryDirectory() as temp,zipfile.ZipFile(blob) as z:
        folder=Path(temp);members={}
        for entry in z.infolist():
            path=PurePosixPath(entry.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in entry.filename or not path.parts or ":" in path.parts[0]:
                raise ValueError("Unexpected container member path. Preserve the original for review.")
            kind=stat.S_IFMT(entry.external_attr>>16)
            if kind not in (0,stat.S_IFREG,stat.S_IFDIR):raise ValueError("Container includes special members. Use manual review.")
            target=folder.joinpath(*path.parts)
            if entry.is_dir():target.mkdir(parents=True,exist_ok=True);continue
            target.parent.mkdir(parents=True,exist_ok=True)
            with z.open(entry) as f,target.open("xb") as out:shutil.copyfileobj(f,out,1024*1024)
            members[path.as_posix()]=sha(target)
        stage(root,folder,"current","expanded-container",delivery)
    with contextlib.closing(db(root)) as c,c:
        c.execute("INSERT OR IGNORE INTO expansions VALUES(?,?,?)",(receipt,delivery,json.dumps(members,sort_keys=True)))
        event(c,receipt,"expanded",delivery)
    return {"delivery":delivery,"members":len(members),"parent":receipt}


def product(root,op,kind,parents,reason,crs=None,units=None):
    if kind not in {"still","video","orthomosaic","terrain","model","tour"} or not reason.strip():raise ValueError("Choose a product type and enter a provenance note.")
    if kind in {"orthomosaic","terrain"} and not (crs and units):raise ValueError("Mapping products require coordinate reference system and units.")
    parents=sorted(set(parents))
    if not parents:raise ValueError("Select the contributing source receipts.")
    for receipt in parents:
        if not verify(root,receipt)["match"]:raise ValueError("Source receipt failed verification.")
    with contextlib.closing(db(root)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT hash FROM ops WHERE id=? AND status='preserved'",(op,)).fetchone()
        if not row:raise ValueError("Select a preserved master operation.")
        values=(kind,crs,units,json.dumps(parents),reason)
        previous=c.execute("SELECT type,crs,units,parents,operator_reason FROM products WHERE master=?",(op,)).fetchone()
        if previous and tuple(previous)!=values:raise ValueError("Product description already sealed. Register a new master revision.")
        c.execute("INSERT OR IGNORE INTO products VALUES(?,?,?,?,?,?,?)",(op,*values,now()))
        return {"master":op,"sha256":row[0],"type":kind,"crs":crs,"units":units,"source_receipts":parents}
