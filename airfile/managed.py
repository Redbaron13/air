"""Copy-only single-asset checkouts with immutable revisions and conflict holds."""
import contextlib
import json
from pathlib import Path
import shutil

import bamid
from engine import db, event, now, sha, slug, verified_copy
from workflows import verified

SCHEMA="""
CREATE TABLE IF NOT EXISTS edit_heads(op TEXT PRIMARY KEY,hash TEXT NOT NULL,revision INTEGER);
CREATE TABLE IF NOT EXISTS checkouts(id TEXT PRIMARY KEY,op TEXT,token TEXT UNIQUE,base TEXT,
    revision INTEGER,name TEXT,status TEXT,returned TEXT,UNIQUE(op,token));
"""


def checkout(root,op,token):
    slug(token)
    with contextlib.closing(db(root)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT hash,title FROM ops WHERE id=? AND status IN ('filed','preserved','ready')",(op,)).fetchone()
        if not row:raise ValueError("Choose a verified local operation.")
        c.execute("INSERT OR IGNORE INTO edit_heads VALUES(?,?,1)",(op,row["hash"]))
        head=c.execute("SELECT hash,revision FROM edit_heads WHERE op=?",(op,)).fetchone()
        existing=c.execute("SELECT * FROM checkouts WHERE token=?",(token,)).fetchone()
        if existing and existing["op"]!=op:raise ValueError("Checkout key belongs to another operation.")
        if existing:
            ident=existing["id"];base=existing["base"]
        else:
            ident=bamid.issue(c,"checkout","edit",op,token);base=head["hash"]
            c.execute("INSERT INTO checkouts VALUES(?,?,?,?,?,?,'open',NULL)",(ident,op,token,base,head["revision"],row["title"]))
        folder=root/"active"/ident;folder.mkdir(parents=True,exist_ok=True)
        file=folder/row["title"]
        if file.name==".airfile-checkout.json":raise ValueError("Reserved checkout filename.")
        original=root/"objects"/base[:2]/base;verified(original,base)
        if not file.exists() and not existing:
            with original.open("rb") as inp,file.open("xb") as out:shutil.copyfileobj(inp,out)
            verified(file,base)
        (folder/".airfile-checkout.json").write_text(json.dumps({"checkout":ident,"operation":op,"base_hash":base,"filename":file.name}))
        return {"checkout":ident,"file":str(file),"base":base}


def checkin(root,ident,filename=None):
    bamid.parse("checkout",ident)
    with contextlib.closing(db(root)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT * FROM checkouts WHERE id=?",(ident,)).fetchone()
        if not row:raise ValueError("Unknown checkout.")
        if row["status"]!="open":return {"status":row["status"],"hash":row["returned"]}
        name=filename or row["name"]
        if Path(name).name!=name or name in (".","..",".airfile-checkout.json"):
            raise ValueError("Select a single returned file in the checkout.")
        path=root/"active"/ident/name
        if path.is_symlink() or not path.is_file():raise ValueError("Returned file missing. Map a renamed file with --file BASENAME.")
        digest=sha(path);verified_copy(root,path,digest)
        if digest==row["base"]:status="unchanged"
        elif c.execute("UPDATE edit_heads SET hash=?,revision=revision+1 WHERE op=? AND hash=? AND revision=?",
                       (digest,row["op"],row["base"],row["revision"])).rowcount:status="committed"
        else:status="conflict"
        c.execute("UPDATE checkouts SET status=?,returned=? WHERE id=?",(status,digest,ident))
        event(c,ident,status,"Returned bytes retained "+digest)
        return {"status":status,"hash":digest,"next":"Compare both retained revisions and check out the current head." if status=="conflict" else "Complete"}
