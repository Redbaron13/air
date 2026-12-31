"""Separate private OPRA worker. Run under the dedicated OPRA OS identity."""
import argparse
import contextlib
import hashlib
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from bamid import issue,setup_client
from engine import listfiles,sha,slug,uid,now

def connect(root):
    if root.is_symlink():raise ValueError('Private root must be a real directory.')
    root=root.resolve()
    if (root/'.recovery-inspection').exists():raise ValueError('Recovery copy is locked for inspection.')
    if (root/'.airfile-production').exists() and os.environ.get('AIRFILE_MODE')!='production':
        raise ValueError('Production state requires AIRFILE_MODE=production.')
    public=Path(os.environ.get('AIRFILE_STATE',Path(__file__).parent/'pilot-state')).resolve()
    if root==public or root.is_relative_to(public) or public.is_relative_to(root) or any((p/'registry.sqlite').exists() for p in (root,*root.parents)):raise ValueError('Use a separate private root.')
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    if root.stat().st_uid!=os.getuid() or root.stat().st_mode & 0o077:raise ValueError('Private root must be owner-only (0700).')
    (root/'.airfile-private').touch(mode=0o600)
    for name in ('intake','objects'): (root/name).mkdir(exist_ok=True,mode=0o700)
    c=sqlite3.connect(root/'opra.sqlite',timeout=30);c.row_factory=sqlite3.Row
    existing=c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='records'").fetchone()
    if existing and 'orq' not in (existing[0] or ''):
        raise ValueError('This private store uses the pre-December 11 one-OPR-per-hash layout. Do not rewrite it in place. Production cutover stays inactive. Open a new private root for one OPR per received production.')
    c.executescript("""PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS requests(ref TEXT PRIMARY KEY,orq TEXT UNIQUE,agency TEXT);
        CREATE TABLE IF NOT EXISTS content(hash TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS records(opr TEXT PRIMARY KEY,orq TEXT NOT NULL,delivery TEXT NOT NULL,manifest TEXT NOT NULL,UNIQUE(orq,delivery));
        CREATE TABLE IF NOT EXISTS tracking(orq TEXT PRIMARY KEY,due TEXT,closed INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS productions(orq TEXT,delivery TEXT,manifest TEXT,PRIMARY KEY(orq,delivery));
        CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,orq TEXT,delivery TEXT,path TEXT,hash TEXT,opr TEXT,received TEXT,UNIQUE(orq,delivery,path));
        CREATE TABLE IF NOT EXISTS errors(orq TEXT,delivery TEXT,note TEXT,PRIMARY KEY(orq,delivery));""")
    with c:setup_client(c)
    import production
    if production.enabled():
        production.check(c,private=True)
        (root/'.airfile-production').touch(mode=0o600)
    c.execute("CREATE TABLE IF NOT EXISTS tracking_history(id INTEGER PRIMARY KEY,orq TEXT,due TEXT,closed INTEGER,at TEXT,note TEXT)")
    c.execute('CREATE INDEX IF NOT EXISTS private_receipt_opr ON receipts(opr)')
    c.execute('CREATE TABLE IF NOT EXISTS receipt_sources(orq TEXT,delivery TEXT,sender TEXT,PRIMARY KEY(orq,delivery))')
    return c
def _us_eastern_date(dt_utc):
    try:
        from airfile.eastern_time import eastern_date
    except ImportError:
        from eastern_time import eastern_date
    return eastern_date(dt_utc)
def default_due_date(submitted_on=None,business_days=7,request=None):
    """Compute NJ OPRA due date & return (iso_date, note) flagging any missing holiday year."""
    if submitted_on is None:
        submitted_on=_us_eastern_date(datetime.now(timezone.utc))
    elif isinstance(submitted_on,str):
        submitted_on=date.fromisoformat(submitted_on)
    try:
        from airfile.opra_calendar import add_opra_business_days
    except ImportError:
        from opra_calendar import add_opra_business_days
    res=add_opra_business_days(submitted_on,business_days,request=request)
    missing=res.get('fallback_weekends_only_years') or []
    if missing:
        note=f"auto {business_days}-business-day deadline (weekends only — verify NJ holidays for {missing})"
    else:
        note=f"auto {business_days}-business-day NJ OPRA deadline"
    if res.get('dual_due_dates'):
        note+=f"; dual due dates {res['deadline_on_without_closure_skip']} / {res['deadline_on_with_closure_skip']} ({res.get('dual_due_dates_reason')})"
    if res.get('deadline_suspended'):
        note+=f"; deadline_suspended under {res.get('deadline_suspended_citation')}"
    if res.get('closure_scope_ambiguous'):
        note+='; closure scope ambiguous (request has no agency level)'
    return res['deadline_on'],note
def request(c,ref,agency,submitted_on=None,auto_track=True):
    slug(ref)
    if not agency.strip():raise ValueError('Agency required.')
    with c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT orq,agency FROM requests WHERE ref=?',(ref,)).fetchone()
        if row:
            if row[1]!=agency:raise ValueError('Request key already used for another agency.')
            orq=row[0]
            if auto_track and not c.execute('SELECT 1 FROM tracking WHERE orq=?',(orq,)).fetchone():
                due,note=default_due_date(submitted_on,request={'agency':agency})
                c.execute('INSERT INTO tracking_history(orq,due,closed,at,note) VALUES(?,?,?,?,?)',(orq,due,0,now(),note))
                c.execute('INSERT OR REPLACE INTO tracking VALUES(?,?,?)',(orq,due,0))
            return orq
        orq=issue(c,'opra-request','private',ref)
        c.execute('INSERT INTO requests VALUES(?,?,?)',(ref,orq,agency))
        if auto_track:
            due,note=default_due_date(submitted_on,request={'agency':agency})
            c.execute('INSERT INTO tracking_history(orq,due,closed,at,note) VALUES(?,?,?,?,?)',(orq,due,0,now(),note))
            c.execute('INSERT OR REPLACE INTO tracking VALUES(?,?,?)',(orq,due,0))
        return orq
def track(c,orq,due,closed,note=None):
    if due:
        due=date.fromisoformat(due).isoformat()
    if not isinstance(closed,bool):raise ValueError('Expected an explicit closed state.')
    with c:
        if not c.execute('SELECT 1 FROM requests WHERE orq=?',(orq,)).fetchone():raise ValueError('Unknown request.')
        c.execute('INSERT INTO tracking_history(orq,due,closed,at,note) VALUES(?,?,?,?,?)',(orq,due or None,int(closed),now(),note))
        c.execute('INSERT OR REPLACE INTO tracking VALUES(?,?,?)',(orq,due or None,int(closed)))

def receive(c,root,orq,delivery,folder,sender=None):
    slug(delivery)
    if not c.execute('SELECT 1 FROM requests WHERE orq=?',(orq,)).fetchone():raise ValueError('Unknown ORQ.')
    if folder.is_symlink() or not folder.is_dir():raise ValueError('Expected a closed source directory.')
    if folder.resolve().is_relative_to(root.resolve()) and not folder.resolve().is_relative_to((root/'intake').resolve()):
        raise ValueError('Use a closed production under private intake or an external source.')
    if root.resolve().is_relative_to(folder.resolve()):raise ValueError('Source overlaps the private store.')
    files=listfiles(folder)
    if not files:raise ValueError('Empty production.')
    members=[(f.relative_to(folder).as_posix(),sha(f)) for f in files]
    manifest=hashlib.sha256(json.dumps(members).encode()).hexdigest()
    with c:
        c.execute('BEGIN IMMEDIATE')
        prev=c.execute('SELECT manifest FROM productions WHERE orq=? AND delivery=?',(orq,delivery)).fetchone()
        if prev:
            if prev[0]!=manifest:raise ValueError('Production changed after acceptance.')
            previous=c.execute('SELECT sender FROM receipt_sources WHERE orq=? AND delivery=?',(orq,delivery)).fetchone()
            if sender and (not previous or previous[0]!=sender):raise ValueError('Sender differs from the accepted production.')
            return 0
        # One OPR per received production. Identical bytes keep one content object.
        opr=issue(c,'opra-record','production',orq,delivery)
        c.execute('INSERT INTO records VALUES(?,?,?,?)',(opr,orq,delivery,manifest))
        for name,h in members:
            dest=root/'objects'/h
            if not dest.exists():
                with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:tmp=Path(f.name)
                try:
                    shutil.copyfile(folder/name,tmp)
                    if sha(tmp)!=h:raise ValueError('Source changed during receipt.')
                    tmp.replace(dest)
                finally:tmp.unlink(missing_ok=True)
            elif sha(dest)!=h:raise ValueError('Private object hash mismatch.')
            c.execute('INSERT OR IGNORE INTO content VALUES(?)',(h,))
            c.execute('INSERT INTO receipts VALUES(?,?,?,?,?,?,?)',(uid(),orq,delivery,name,h,opr,now()))
        if files!=listfiles(folder):raise ValueError('Source inventory changed.')
        c.execute('INSERT INTO receipt_sources VALUES(?,?,?)',(orq,delivery,sender))
        c.execute('INSERT INTO productions VALUES(?,?,?)',(orq,delivery,manifest))
        return len(members)
def verify(c,root,opr):
    row=c.execute('SELECT orq,delivery,manifest FROM records WHERE opr=?',(opr,)).fetchone()
    if not row:raise ValueError('No such private record. Check the OPR on its receipt.')
    receipts=c.execute('SELECT r.orq,r.delivery,r.path,r.hash,r.received,s.sender FROM receipts r LEFT JOIN receipt_sources s USING(orq,delivery) WHERE r.opr=?',(opr,))
    items=[dict(r) for r in receipts]
    if not items:raise ValueError('Private record has no receipts. Recover it inside the private boundary.')
    digests=[]
    for item in items:
        h=item['hash']
        obj=root/'objects'/h
        if obj.is_symlink() or not obj.is_file() or sha(obj)!=h:raise ValueError('Private object failed verification. Recover it inside the private boundary.')
        if not c.execute('SELECT 1 FROM content WHERE hash=?',(h,)).fetchone():raise ValueError('Shared content digest is missing for this production.')
        if h not in digests:digests.append(h)
    public=[{k:v for k,v in item.items() if k!='hash'} for item in items]
    for item,digest in zip(public, [i['hash'] for i in items]):item['content_sha256']=digest
    return {'opr':opr,'orq':row['orq'],'delivery':row['delivery'],'manifest_sha256':row['manifest'],'sha256':digests[0] if len(digests)==1 else row['manifest'],'content_digests':digests,'receipts':public}

def sweep(c,root):
    for folder in sorted((root/'intake').glob('*/*.ready')):
        orq=folder.parent.name;delivery=folder.name[:-6]
        if folder.is_symlink() or folder.parent.is_symlink():continue
        if c.execute('SELECT 1 FROM productions WHERE orq=? AND delivery=?',(orq,delivery)).fetchone():continue
        try:
            receive(c,root,orq,delivery,folder)
            with c:c.execute('DELETE FROM errors WHERE orq=? AND delivery=?',(orq,delivery))
        except Exception as e:
            with c:c.execute('INSERT OR REPLACE INTO errors VALUES(?,?,?)',(orq,delivery,str(e)))
def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True)
    sub=p.add_subparsers(dest='action',required=True)
    s=sub.add_parser('request');s.add_argument('ref');s.add_argument('agency')
    s=sub.add_parser('receive');s.add_argument('orq');s.add_argument('delivery');s.add_argument('folder',type=Path)
    s.add_argument('--sender',help='Sender recorded on the production receipt')
    s=sub.add_parser('verify');s.add_argument('opr')
    s=sub.add_parser('serve');s.add_argument('--port',type=int,default=8776)
    for action in ['status','watch','scan']:sub.add_parser(action)
    a=p.parse_args();root=a.root.absolute()
    from recovery import gate
    with gate(root),contextlib.closing(connect(root)) as c:
        if a.action=='serve':
            from opra_console import serve_private
            serve_private(root,a.port)
        elif a.action=='request':
            orq=request(c,a.ref,a.agency);(root/'intake'/orq).mkdir(mode=0o700,exist_ok=True);print(orq)
        elif a.action=='verify':print(json.dumps(verify(c,root,a.opr)))
        elif a.action=='receive':print(receive(c,root,a.orq,a.delivery,a.folder,a.sender))
        elif a.action=='status':print(json.dumps({k:[dict(r) for r in c.execute('SELECT * FROM '+k)] for k in ('requests','productions','receipts','errors')},indent=2))
        else:
            while True:
                sweep(c,root)
                if a.action=='scan':return
                time.sleep(5)
if __name__=='__main__':main()
