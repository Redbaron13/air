"""Bounded optional perceptual comparison. Only the operator resolves a candidate."""
import contextlib
from itertools import combinations
import json
from pathlib import Path

from engine import db,event,now
from workflows import verified

SCHEMA="""
CREATE TABLE IF NOT EXISTS fingerprints(hash TEXT PRIMARY KEY,bits TEXT,width INTEGER,height INTEGER);
CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY,first TEXT,second TEXT,distance INTEGER,
    rule TEXT,status TEXT,reason TEXT,actor TEXT,at TEXT);
"""


def propose(root,batch):
    from PIL import Image,ImageOps
    from bamid import key
    with contextlib.closing(db(root)) as c:
        rows=c.execute("""SELECT DISTINCT o.hash FROM ops o JOIN receipts r ON r.op=o.id
            WHERE r.batch=? AND o.kind='media' AND o.suffix IN ('.jpg','.jpeg','.png','.tif','.tiff') LIMIT 601""",(batch,)).fetchall()
        if len(rows)>600:raise ValueError("Compare at most 600 distinct stills in a batch.")
        signatures=[];unreadable=0
        for (digest,) in rows:
            r=c.execute("SELECT bits,width,height FROM fingerprints WHERE hash=?",(digest,)).fetchone()
            if not r:
                path=root/"objects"/digest[:2]/digest;verified(path,digest)
                try:
                    with Image.open(path) as image:
                        im=ImageOps.exif_transpose(image);width,height=im.size
                        px=list(im.convert("L").resize((9,8)).get_flattened_data()) if hasattr(Image.Image,"get_flattened_data") else list(im.convert("L").resize((9,8)).getdata())
                    bits=sum(int(px[y*9+x]>px[y*9+x+1])<<(y*8+x) for y in range(8) for x in range(8))
                except (OSError,Image.DecompressionBombError):
                    unreadable+=1;continue
                r=(f"{bits:016x}",width,height)
                with c:c.execute("INSERT OR IGNORE INTO fingerprints VALUES(?,?,?,?)",(digest,*r))
            signatures.append((digest,int(r[0],16),r[1]/r[2]))
        candidates=0
        with c:
            for a,b in combinations(signatures,2):
                distance=(a[1]^b[1]).bit_count()
                if distance>5 or abs(a[2]-b[2])/max(a[2],b[2])>.05:continue
                one,two=sorted((a[0],b[0]));rule="dhash64-v1"
                candidates+=c.execute("INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?,'review',NULL,NULL,?)",
                                      (key(rule,one,two),one,two,distance,rule,now())).rowcount
        return {"stills":len(rows),"unreadable":unreadable,"new_candidates":candidates}


def decide(c,p):
    import getpass
    decision=p["decision"];reason=p["reason"].strip()
    if decision not in ("related","distinct","review") or not 1<=len(reason)<=500:raise ValueError("Choose a disposition and give a reason (1–500 characters).")
    expected="status!='review'" if decision=="review" else "status='review'"
    changed=c.execute("UPDATE candidates SET status=?,reason=?,actor=?,at=? WHERE id=? AND "+expected,
                      (decision,reason,getpass.getuser(),now(),p["id"])).rowcount
    if not changed:raise ValueError("Decision changed or locked. Reopen it explicitly before changing the result.")
    event(c,p["id"],decision,reason)
