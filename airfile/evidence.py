"""Match a source manifest to current archive drill evidence. Never authorize erasure."""
import contextlib
from datetime import datetime,timezone
import json
from pathlib import Path
import zipfile

from engine import db, listfiles, sha
from workflows import finished, protected_source, verified


def coverage(root,batch,source):
    source=source.resolve()
    if any((p/".airfile-private").exists() for p in (source,*source.parents)):raise ValueError("Use the private workspace.")
    with contextlib.closing(db(root)) as c:
        b=c.execute("SELECT * FROM batches WHERE id=?",(batch,)).fetchone()
        if not b:raise ValueError("Unknown batch.")
        manifest=root/"inbox"/b["lane"]/b["source"]/b["delivery"]/"manifest.json"
        verified(manifest,b["manifest"])
        expected={x["path"]:x["hash"] for x in json.loads(manifest.read_bytes())["files"]}
        if not source.is_dir():raise ValueError("Mount the original source or its frozen snapshot.")
        observed={p.relative_to(source).as_posix():sha(p) for p in listfiles(source)}
        differences=sorted(k for k in expected.keys()|observed.keys() if expected.get(k)!=observed.get(k))
        evidence=[]
        for job in c.execute("SELECT params,result FROM jobs WHERE kind='restore' AND status='complete' ORDER BY updated DESC"):
            params=json.loads(job["params"]);result=json.loads(job["result"])
            backup=finished(c,params["backup"],"protect")
            archived=c.execute("SELECT params FROM jobs WHERE id=?",(backup["archive"],)).fetchone()
            if json.loads(archived[0])["batch"]!=batch:continue
            age=(datetime.now(timezone.utc)-datetime.fromisoformat(result["evidence_at"])).total_seconds()/86400
            archive=finished(c,backup["archive"],"archive")
            tier_ok=backup["tier"]==("A" if archive["classification"]=="restricted" else "B")
            try:
                with protected_source(root,backup):pass
                available=True
            except (OSError,ValueError,KeyError):available=False
            evidence.append({**result,"age_days":round(age,2),"current":0<=age<=35 and available and tier_ok and result["restored"]==len(expected)})
        return {"members":len(expected),"source_differences":differences,"restores":evidence,
                "covered":not differences and any(r["current"] for r in evidence),"source_removal":"manual decision outside AIRFILE"}


def inspect_container(path):
    if not zipfile.is_zipfile(path):return {"structure":"unrecognized or damaged","expanded":False}
    with zipfile.ZipFile(path) as z:
        members=z.infolist()
        if any(m.flag_bits&1 for m in members):return {"structure":"encrypted","expanded":False}
        if len(members)>10000 or sum(m.file_size for m in members)>512*1024**2:
            return {"structure":"operator review","reason":"Inspection budget exceeded","expanded":False}
        try:bad=z.testzip()
        except (RuntimeError,NotImplementedError,zipfile.BadZipFile,OSError):bad=True
        return {"structure":"damaged" if bad else "CRC verified","members":len(members),"expanded":False}
