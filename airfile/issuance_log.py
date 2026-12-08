"""Independent SQLite issuance ledger for the reference authority.

The issuer holds its writer lock while it commits the ledger first. A crash
between commits is repaired from the ledger before another number is chosen.
"""
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import uuid


def open_log(path):
    if path.is_symlink():
        raise ValueError("Use a pinned local ledger on the independent volume.")
    return sqlite3.connect(path.resolve().as_uri()+"?mode=rw",uri=True,timeout=20)


def attach(c, path):
    if c.execute("SELECT 1 FROM issuer WHERE name='ledger_id'").fetchone():
        raise ValueError("Authority already has an independent ledger.")
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)
    with contextlib.closing(open_log(path)) as log, log:
        log.executescript("""CREATE TABLE metadata(id TEXT PRIMARY KEY,authority TEXT);
            CREATE TABLE entries(n INTEGER PRIMARY KEY,token TEXT UNIQUE,kind TEXT,code TEXT UNIQUE);""")
        identity=c.execute("SELECT value FROM issuer WHERE name='identity'").fetchone()[0]
        identifier=str(uuid.uuid4())
        log.execute("INSERT INTO metadata VALUES(?,?)",(identifier,identity))
        log.executemany("INSERT INTO entries(token,kind,code) VALUES(?,?,?)",
                        c.execute("SELECT token,kind,code FROM issued ORDER BY rowid"))
        high=log.execute("SELECT coalesce(max(n),0) FROM entries").fetchone()[0]
    c.executemany("INSERT INTO issuer VALUES(?,?)",[("ledger_id",identifier),("ledger_offset",str(high))])


@contextlib.contextmanager
def catch_up(c, meta):
    import bamid
    if "ledger_id" not in meta:
        yield None
        return
    path=os.environ.get("AIRFILE_ISSUANCE_LEDGER")
    if not path:
        raise ValueError("Mount the paired issuance ledger and set AIRFILE_ISSUANCE_LEDGER.")
    with contextlib.closing(open_log(Path(path))) as log:
        binding=log.execute("SELECT id,authority FROM metadata").fetchone()
        offset=int(meta["ledger_offset"])
        high=log.execute("SELECT coalesce(max(n),0) FROM entries").fetchone()[0]
        if binding!=(meta["ledger_id"],meta["identity"]) or high<offset:
            raise ValueError("Ledger is stale or belongs to another issuer. Stop and reconcile.")
        for n,token,kind,code in log.execute("SELECT n,token,kind,code FROM entries WHERE n>? ORDER BY n",(offset,)):
            scope,seq=bamid.parse(kind,code)
            if kind=="media":
                import media_ids
                media_ids.high_water(c,code)
            c.execute("INSERT INTO issued(token,kind,code) VALUES(?,?,?) ON CONFLICT(token) DO NOTHING",(token,kind,code))
            if c.execute("SELECT kind,code FROM issued WHERE token=?",(token,)).fetchone()!=(kind,code):
                raise ValueError("Independent ledger and issuer disagree.")
            if seq:
                c.execute("INSERT INTO counters VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET n=max(n,excluded.n)",(scope,seq))
        c.execute("UPDATE issuer SET value=? WHERE name='ledger_offset'",(str(high),))
        yield log


def append(c,log,token,kind,code):
    if log is None:
        return
    with log:
        log.execute("INSERT INTO entries(token,kind,code) VALUES(?,?,?) ON CONFLICT(token) DO NOTHING",(token,kind,code))
        row=log.execute("SELECT n,kind,code FROM entries WHERE token=?",(token,)).fetchone()
        if row[1:]!=(kind,code):
            raise ValueError("Ledger replay conflict.")
    c.execute("UPDATE issuer SET value=max(cast(value AS INTEGER),?) WHERE name='ledger_offset'",(row[0],))


def export(path):
    with contextlib.closing(open_log(path)) as log:
        log.execute("BEGIN")
        return {"authority":log.execute("SELECT authority FROM metadata").fetchone()[0],
                "rows":list(log.execute("SELECT token,kind,code FROM entries ORDER BY n"))}
