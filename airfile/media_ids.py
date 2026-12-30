"""AIRFILE TMP scheme. A batch is committed as a unit through the pinned issuer."""
import contextlib
import json
import os
import re
import secrets
import string
import subprocess
import zlib
from datetime import date
from pathlib import Path

import bamid
from engine import db, event

LETTERS="NOPQRSTUVWXYZABCDEFGHIJKLM"
MONTHS="JFRAMEYGSOND"
PRIMARY={".jpg",".jpeg",".png",".tif",".tiff",".heic",".dng",".mp4",".mov",".ppm"}
SIDECARS={".srt",".lrf",".xmp",".aae"}
SCHEMA="""
CREATE TABLE IF NOT EXISTS media_ids(hash TEXT,training INTEGER,tmp TEXT UNIQUE,batch TEXT,PRIMARY KEY(hash,training));
CREATE TABLE IF NOT EXISTS companions(receipt TEXT PRIMARY KEY,parent_receipt TEXT,status TEXT);
"""


def check_date(value):
    if value=="00U00":return
    if not re.fullmatch(r"[0-9]{2}["+MONTHS+r"][0-9]{2}",value):raise ValueError("Invalid TMP capture date.")
    date(2000+int(value[:2]),MONTHS.index(value[2])+1,int(value[3:]))


def check_letter(stem,sequence):
    return chr(65+zlib.crc32((stem.replace("-","")+sequence).encode("ascii"))%26)


def parse(code):
    match=re.fullmatch(r"TMP-([A-Za-z])([0-9]{4})-([A-Z]{2})-([0-9]{2}[A-Z][0-9]{2})-([A-Z]{2}[0-9][A-Z])-([0-9])([A-Z])([0-9]{4})([A-Z])",code)
    if not match:raise ValueError("Invalid TMP format.")
    letter,digits,pos,stamp,block,first,check,rest,last=match.groups()
    check_date(stamp)
    serial=int(first+rest)
    training=letter.upper() in "YZ"
    alphabet="YZyz" if training else string.ascii_uppercase[:24]+string.ascii_lowercase[:24]
    if pos>"XB" or int(digits)==0 or not serial or check!=check_letter(code.rsplit("-",1)[0],first+rest+last):
        raise ValueError("Invalid TMP range or check letter.")
    return ("training" if training else "media"),LETTERS.index(last)*99999+serial,alphabet.index(letter)*9999+int(digits)


def high_water(c,code):
    scope,seq,batch=parse(code)
    for k,n in [(scope+"-seq",seq),(scope+"-batch",batch)]:
        c.execute("INSERT INTO counters VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET n=max(n,excluded.n)",(k,n))


def allocate(c,req,ledger=None):
    import issuance_log
    try:
        from airfile.restore_gate import require_successful_restore_test
    except ImportError:
        from restore_gate import require_successful_restore_test
    require_successful_restore_test()
    training=req["training"];items=req["items"];small=req["force_small"]
    if type(training)!=bool or type(small)!=bool or not isinstance(items,list) or not 1<=len(items)<=600 or len(items)<5 and not small:
        raise ValueError("Select 5–600 unique primaries or explicitly authorize a small batch.")
    if len({i["token"] for i in items})!=len(items):raise ValueError("Duplicate media operation in batch.")
    scope="training" if training else "media"
    alphabet="YZyz" if training else string.ascii_uppercase[:24]+string.ascii_lowercase[:24]
    def counter(s):
        row=c.execute("SELECT n FROM counters WHERE scope=?",(scope+s,)).fetchone()
        return row[0] if row else 0
    batch=counter("-batch")+1
    codes=[]
    for pos,item in enumerate(items):
        token=item["token"];stamp=item["date"];check_date(stamp)
        if not re.fullmatch("[a-f0-9]{64}",token):raise ValueError("Invalid media operation token.")
        previous=c.execute("SELECT code,kind FROM issued WHERE token=?",(token,)).fetchone()
        if previous:
            code=previous[0]
            stored,_,issued_batch=parse(code)
            if previous[1]!="media" or scope!=stored or (pos and issued_batch!=batch):raise ValueError("Media batch replay conflict.")
            batch=issued_batch
        else:
            seq=counter("-seq")+1
            if batch>len(alphabet)*9999 or seq>26*99999:raise ValueError("TMP counter capacity exhausted.")
            letter=alphabet[(batch-1)//9999]
            bid=f"{letter}{(batch-1)%9999+1:04}"
            position=chr(65+pos//26)+chr(65+pos%26)
            block="".join(secrets.choice(chars) for chars in [string.ascii_uppercase,string.ascii_uppercase,string.digits,string.ascii_uppercase])
            stem=f"TMP-{bid}-{position}-{stamp}-{block}"
            tail=f"{(seq-1)%99999+1:05}{LETTERS[(seq-1)//99999]}"
            code=stem+"-"+tail[0]+check_letter(stem,tail)+tail[1:]
            high_water(c,code)
            c.execute("INSERT INTO issued VALUES(?,?,?)",(token,"media",code))
        issuance_log.append(c,ledger,token,"media",code)
        codes.append(code)
    return codes


def capture(path,suffix):
    if suffix not in {".jpg",".jpeg",".tif",".tiff",".png"}:return "00U00"
    try:
        from PIL import Image
        from datetime import datetime
        with Image.open(path) as im:
            exif=im.getexif()
            raw=exif.get_ifd(34665).get(36867) or exif.get(36867)
        when=datetime.strptime(raw,"%Y:%m:%d %H:%M:%S")
        return f"{when.year%100:02}{MONTHS[when.month-1]}{when.day:02}"
    except (ImportError,OSError,ValueError,TypeError,KeyError):return "00U00"


def identify(root,bid,training=False,small=False):
    with contextlib.closing(db(root)) as c,c:
        c.execute("BEGIN IMMEDIATE")
        batch=c.execute("SELECT * FROM batches WHERE id=?",(bid,)).fetchone()
        rows=c.execute("SELECT r.* FROM receipts r WHERE batch=? ORDER BY path",(bid,)).fetchall()
        if not batch or len(rows)!=batch["total"]:raise ValueError("Select a fully received batch.")
        primaries={};stems={}
        for r in rows:
            path=Path(r["path"])
            if r["kind"]=="media" and path.suffix.lower() in PRIMARY:
                primaries.setdefault(r["hash"],r)
                stems.setdefault((path.parent,path.stem.casefold()),[]).append(r["id"])
        for r in rows:
            path=Path(r["path"])
            if path.suffix.lower() in SIDECARS:
                matches=stems.get((path.parent,path.stem.casefold()),[])
                c.execute("INSERT OR REPLACE INTO companions VALUES(?,?,?)",(r["id"],matches[0] if len(matches)==1 else None,"linked" if len(matches)==1 else "review"))
        base=[batch["lane"],batch["source"],batch["delivery"],batch["manifest"]]
        pending=[r for h,r in primaries.items() if not c.execute("SELECT 1 FROM media_ids WHERE hash=? AND training=?",(h,int(training))).fetchone()]
        result=[]
        for offset in range(0,len(pending),600):
            group=pending[offset:offset+600]
            items=[{"token":bamid.key("tmp-v1",base,training,r["hash"]),"date":capture(root/"objects"/r["hash"][:2]/r["hash"],Path(r["path"]).suffix.lower())} for r in group]
            binding=c.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()[0]
            req=dict(protocol=1,authority=binding,action="media-batch",items=items,training=training,force_small=small)
            if binding=="local":
                if not training:raise ValueError("Pilot media uses Y/Z training batches. Select --training.")
                codes=allocate(c,req)
            else:
                if binding!=os.environ.get("AIRFILE_BAMID_ID"):raise ValueError("External authority binding changed.")
                args=json.loads(os.environ["AIRFILE_BAMID_COMMAND"])
                reply=json.loads(subprocess.check_output(args,input=bamid.canonical(req),timeout=60))
                if reply.get("authority")!=binding or reply.get("request_hash")!=bamid.key(req):raise ValueError("Wrong media allocation receipt.")
                codes=reply["codes"]
            if len(codes)!=len(group) or len(set(codes))!=len(codes):raise ValueError("Incomplete media allocation.")
            for r,item,code in zip(group,items,codes):
                scope,_,_=parse(code)
                if (scope=="training")!=training:raise ValueError("Wrong training namespace.")
                if binding!="local":c.execute("INSERT INTO issued VALUES(?,?,?)",(item["token"],"media",code))
                c.execute("INSERT INTO media_ids VALUES(?,?,?,?)",(r["hash"],int(training),code,bid))
            result.extend(codes)
        event(c,bid,"media-identified",f"{len(result)} new TMP identifiers")
        return {"allocated":len(result),"primaries":len(primaries),"ids":result}
