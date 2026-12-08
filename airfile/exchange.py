"""Account-scoped provider handoff for completed downloads and approved uploads."""
import contextlib
import json
from pathlib import Path

from bamid import key
from engine import db,event,now,sha,slug,stage
from workflows import finished

SCHEMA="""
CREATE TABLE IF NOT EXISTS cloud_arrivals(provider TEXT,account TEXT,object_key TEXT,revision TEXT,
    digest TEXT,delivery TEXT UNIQUE,PRIMARY KEY(provider,account,object_key,revision));
CREATE TABLE IF NOT EXISTS dispatches(job TEXT,attempt TEXT,status TEXT,reference TEXT,at TEXT,
    PRIMARY KEY(job,attempt));
"""


def stage_revision(root,source,provider,account,object_key,revision,expected):
    slug(provider);slug(account)
    if not object_key.strip() or not revision.strip():raise ValueError("Provider object and revision are required.")
    resolved=source.resolve()
    if any((p/'.airfile-private').exists() for p in resolved.parents):raise ValueError("Private productions stay in the private workspace.")
    if source.is_symlink() or not source.is_file() or sha(source)!=expected:raise ValueError("Incomplete download or provider digest mismatch.")
    import tempfile,shutil
    delivery=key(provider,account,object_key,revision)
    with tempfile.TemporaryDirectory() as tmp:
        copy=Path(tmp)/source.name;shutil.copyfile(source,copy)
        if sha(copy)!=expected:raise ValueError("Source changed after download.")
        stage(root,Path(tmp),"current",slug("cloud-"+key(provider,account)[:16]),delivery)
    with contextlib.closing(db(root)) as c,c:
        c.execute("INSERT OR IGNORE INTO cloud_arrivals VALUES(?,?,?,?,?,?)",(provider,account,object_key,revision,expected,delivery))
        row=c.execute("SELECT digest FROM cloud_arrivals WHERE delivery=?",(delivery,)).fetchone()
        if row[0]!=expected:raise ValueError("Provider revision changed without a new revision identifier.")
    return {"delivery":delivery,"sha256":expected}


def dispatch(c,job,attempt,status,reference):
    result=finished(c,job,"deliver");slug(attempt)
    if status not in ("uncertain","confirmed") or not reference.strip():raise ValueError("Record a provider receipt or the reason confirmation is pending.")
    row=c.execute("SELECT status,reference FROM dispatches WHERE job=? AND attempt=?",(job,attempt)).fetchone()
    if row and row[0]=="confirmed" and (status,reference)!=tuple(row):raise ValueError("Confirmed send is immutable. Use a new attempt for a resend.")
    c.execute("INSERT OR REPLACE INTO dispatches VALUES(?,?,?,?,?)",(job,attempt,status,reference,now()))
    event(c,job,status,"Delivery attempt "+attempt+" · "+result["hash"])
    return {"package":result["hash"],"status":status}
