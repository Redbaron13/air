"""AIRFILE authority protocol v1. Only an initialized authority may answer RPC."""
import argparse
import contextlib
import hashlib
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import uuid
import zlib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pathlib import Path

KINDS={'record':('DOC',7),'opra-request':('ORQ',4),'opra-record':('OPR',6),'archive':('ARC',5),'webid':('W',8),'checkout':('CKO',8),'media':('TMP',0)}
ALPHABET='0123456789ABCDEFGHJKMNPQRSTVWXYZ'
DDL="""
CREATE TABLE IF NOT EXISTS issuer(name TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS issued(token TEXT PRIMARY KEY,kind TEXT NOT NULL,code TEXT NOT NULL UNIQUE);
CREATE TABLE IF NOT EXISTS counters(scope TEXT PRIMARY KEY,n INTEGER NOT NULL);
"""
def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def key(*parts):
    return hashlib.sha256(canonical(parts)).hexdigest()
def checked_iso7064(stem):
    try:
        from airfile.v1_ids import with_check_mod37_36
    except ImportError:
        from v1_ids import with_check_mod37_36
    return with_check_mod37_36(stem)
def checked(stem):
    # Default is ISO 7064 Mod 37,36 (v1.0.0-rc). crc32_mod26 is kept strictly for explicit legacy reads/parse().
    algo=os.environ.get('AIRFILE_CHECK_ALGO','iso7064_mod37_36').strip().lower()
    if algo=='crc32_mod26':
        return stem+'-'+chr(65+zlib.crc32(stem.replace('-','').encode('ascii'))%26)
    if algo!='iso7064_mod37_36':
        raise ValueError(f'Unsupported AIRFILE_CHECK_ALGO: {algo!r}')
    return checked_iso7064(stem)
def parse(kind,code,*,allow_legacy=False):
    if kind=='media':
        import media_ids
        scope,seq,_=media_ids.parse(code)
        return scope+'-seq',seq
    prefix,width=KINDS[kind]
    pattern={'checkout':r'CKO-(['+ALPHABET+']{8})','record':r'DOC-(\d{7})','webid':r'W-(['+ALPHABET+']{8})','archive':r'ARC-(\d{4})-(\d{5})','opra-record':r'OPR-(\d{2})-(\d{6})','opra-request':r'ORQ-(\d{2})-(\d{4})'}[kind]
    m=re.fullmatch(pattern+'-[0-9A-Z]',code,re.ASCII)
    stem=code.rsplit('-',1)[0] if m else ''
    valid=bool(m) and (checked_iso7064(stem)==code or (allow_legacy and checked(stem)==code))
    if not valid: raise ValueError('Invalid '+kind+' authority response.')
    if kind in ('webid','checkout'):return prefix,0
    n=int(m.groups()[-1])
    if not n:raise ValueError('Sequence zero is reserved.')
    return code.rsplit('-',2)[0],n
def adopt(c,kind,code):
    scope,n=parse(kind,code)
    if kind=='media':
        import media_ids
        media_ids.high_water(c,code)
    c.execute('INSERT OR IGNORE INTO issued VALUES(?,?,?)',(key('adopt',code),kind,code))
    if n:c.execute('INSERT INTO counters VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET n=max(n,excluded.n)',(scope,n))
def allocate(c,kind,token):
    if kind=='media':raise ValueError('Use the media-batch protocol for TMP allocation.')
    if kind not in KINDS or not re.fullmatch('[0-9a-f]{64}',token): raise ValueError('Invalid allocation request.')
    try:
        from airfile.restore_gate import require_successful_restore_test
    except ImportError:
        from restore_gate import require_successful_restore_test
    require_successful_restore_test()
    row=c.execute('SELECT kind,code FROM issued WHERE token=?',(token,)).fetchone()
    if row:
        if row[0]!=kind: raise ValueError('Operation reused for another kind.')
        return row[1]
    prefix,width=KINDS[kind]
    if kind in ('webid','checkout'):
        while True:
            code=checked_iso7064(prefix+'-'+''.join(secrets.choice(ALPHABET) for _ in range(width)))
            if not c.execute('SELECT 1 FROM issued WHERE code=?',(code,)).fetchone():break
    else:
        # Decision 5bA: business/legal ID year prefixes use America/New_York; DB timestamps stay UTC.
        year=_eastern_now_year()
        scope=prefix if kind=='record' else f'{prefix}-{year}' if kind=='archive' else f'{prefix}-{year%100:02}'
        row=c.execute('SELECT n FROM counters WHERE scope=?',(scope,)).fetchone()
        n=(row[0] if row else 0)+1
        if n>=10**width:raise ValueError('Authority range exhausted.')
        code=checked_iso7064(f'{scope}-{n:0{width}}')
        c.execute('INSERT OR REPLACE INTO counters VALUES(?,?)',(scope,n))
    c.execute('INSERT INTO issued VALUES(?,?,?)',(token,kind,code))
    return code
def _eastern_now_year(now_utc: datetime | None = None) -> int:
    try:
        from airfile.eastern_time import eastern_year
    except ImportError:
        from eastern_time import eastern_year
    return eastern_year(now_utc)
def initialize(c,identity):
    c.execute('PRAGMA journal_mode=WAL')
    c.executescript(DDL)
    c.execute('INSERT OR IGNORE INTO issuer VALUES(?,?)',('identity',str(uuid.UUID(identity))))
def issue(c,kind,*parts):
    """Call in caller's write transaction. Timeouts are replayed with identical tokens."""
    token=key(kind,*parts)
    bound=c.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()[0]
    configured=os.environ.get('AIRFILE_BAMID_ID')
    command=os.environ.get('AIRFILE_BAMID_COMMAND')
    if bound=='local':
        if configured or command:raise ValueError('Local pilot is already bound. Pair a fresh registry to the reconciled authority.')
        return allocate(c,kind,token)
    if not command or configured!=bound:raise ValueError('Bound bamid authority unavailable; mint paused.')
    args=json.loads(command)
    if not isinstance(args,list) or not args or not all(isinstance(x,str) for x in args): raise ValueError('Invalid bamid argument list.')
    request=dict(protocol=1,authority=bound,kind=kind,operation=token)
    result=subprocess.run(args,input=canonical(request),capture_output=True,timeout=20)
    if result.returncode:raise ValueError('bamid refused or is unavailable; mint paused.')
    resp=json.loads(result.stdout)
    if any(resp.get(k)!=v for k,v in request.items()):raise ValueError('Unexpected bamid authority or operation.')
    code=resp['code'];parse(kind,code)
    seen=c.execute('SELECT code FROM issued WHERE token=?',(token,)).fetchone()
    if seen and seen[0]!=code: raise ValueError('Authority changed a committed allocation.')
    if not seen:c.execute('INSERT INTO issued VALUES(?,?,?)',(token,kind,code))
    return code
def setup_client(c,old_codes=()):
    c.executescript(DDL)
    binding=c.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()
    if binding:return
    command=os.environ.get('AIRFILE_BAMID_COMMAND')
    identity=os.environ.get('AIRFILE_BAMID_ID')
    if bool(command)!=bool(identity):raise ValueError('Set both the bamid command and authority UUID.')
    if command and old_codes:raise ValueError('Existing pilot IDs require explicit reconciliation; pair a fresh client.')
    if identity:identity=str(uuid.UUID(identity))
    c.execute("INSERT INTO issuer VALUES('binding',?)",(identity or 'local',))
    for code in old_codes:adopt(c,'record',code)
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--db',type=Path,required=True)
    sub=p.add_subparsers(dest='action',required=True)
    i=sub.add_parser('init');i.add_argument('--inventory',type=Path,required=True)
    rpc=sub.add_parser('rpc')
    rpc.add_argument('--allow-kind',choices=KINDS,action='append')
    attach=sub.add_parser('attach-ledger');attach.add_argument('path',type=Path)
    export=sub.add_parser('export-ledger');export.add_argument('path',type=Path)
    bk=sub.add_parser('snapshot');bk.add_argument('destination',type=Path)
    sub.add_parser('lock')
    rec=sub.add_parser('reconcile');rec.add_argument('--ledger',type=Path,required=True);rec.add_argument('--inventory',type=Path,required=True);rec.add_argument('--commit',action='store_true')
    sub.add_parser('ledger')
    pl=sub.add_parser('plan');pl.add_argument('--kind',required=True,choices=KINDS);pl.add_argument('--operation',required=True);pl.add_argument('--authority',required=True)
    mi=sub.add_parser('mint');mi.add_argument('--plan',type=Path,required=True);mi.add_argument('--commit',action='store_true')
    a=p.parse_args()
    import issuance_log
    if a.action=='export-ledger':
        print(json.dumps(issuance_log.export(a.path)));return
    if a.action=='attach-ledger':
        with contextlib.closing(sqlite3.connect(a.db.resolve().as_uri()+'?mode=rw',uri=True)) as c,c:
            c.execute('BEGIN IMMEDIATE')
            issuance_log.attach(c,a.path)
        return
    if a.action=='plan':
        if not re.fullmatch('[a-f0-9]{64}',a.operation):raise ValueError('Expected opaque operation digest.')
        req=dict(protocol=1,kind=a.kind,operation=a.operation,authority=str(uuid.UUID(a.authority)))
        print(json.dumps(dict(request=req,plan_id=key(req))));return
    if a.action=='mint':
        plan=json.loads(a.plan.read_text());req=plan['request']
        if key(req)!=plan['plan_id']:raise ValueError('Plan digest mismatch.')
        if not a.commit:print(json.dumps(plan));return
    if a.action=='init':
        data=json.loads(a.inventory.read_text())
        # Inventory is complete across all historical issuance and barcode reservations.
        if set(data) not in (set(KINDS),set(KINDS)-{'checkout','media'}):raise ValueError('Inventory requires a list for every supported kind.')
        os.umask(0o077)
        fd=os.open(a.db,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
        with contextlib.closing(sqlite3.connect(a.db)) as c,c:
            identity=str(uuid.uuid4());initialize(c,identity)
            for kind,ids in data.items():
                if not isinstance(ids,list):raise ValueError('Inventory values must be lists.')
                for code in ids:adopt(c,kind,code)
            c.execute("INSERT INTO issuer VALUES('ready','1')")
        print(identity);return
    if a.action in ('snapshot','lock','reconcile','ledger'):
        with contextlib.closing(sqlite3.connect(a.db.resolve().as_uri()+'?mode=rw',uri=True,timeout=20)) as c:
            if a.action=='ledger':
                print(json.dumps(dict(authority=dict(c.execute('SELECT name,value FROM issuer'))['identity'],rows=list(c.execute('SELECT token,kind,code FROM issued ORDER BY code')))));return
            if a.action=='snapshot':
                with tempfile.TemporaryDirectory(dir=a.destination.parent) as td:
                    staged=Path(td)/'locked.sqlite'
                    with contextlib.closing(sqlite3.connect(staged)) as snap,snap:
                        c.backup(snap);snap.execute("UPDATE issuer SET value='0' WHERE name='ready'")
                    os.chmod(staged,0o600);os.link(staged,a.destination)
                return
            if a.action=='lock':
                with c:c.execute("UPDATE issuer SET value='0' WHERE name='ready'")
                return
            ledger=json.loads(a.ledger.read_text());inventory=json.loads(a.inventory.read_text())
            if set(inventory) not in (set(KINDS),set(KINDS)-{'checkout','media'}):raise ValueError('Incomplete inventory.')
            c.execute('BEGIN IMMEDIATE')
            if ledger['authority']!=dict(c.execute('SELECT name,value FROM issuer'))['identity']:raise ValueError('Wrong authority ledger.')
            for token,kind,code in ledger['rows']:
                if not re.fullmatch('[0-9a-f]{64}',token):raise ValueError('Invalid ledger token.')
                scope,n=parse(kind,code)
                if kind=='media':
                    import media_ids
                    media_ids.high_water(c,code)
                c.execute('INSERT OR IGNORE INTO issued VALUES(?,?,?)',(token,kind,code))
                if c.execute('SELECT kind,code FROM issued WHERE token=?',(token,)).fetchone()!=(kind,code):raise ValueError('Conflicting issuance history.')
                if n:c.execute('INSERT INTO counters VALUES(?,?) ON CONFLICT(scope) DO UPDATE SET n=max(n,excluded.n)',(scope,n))
            for kind,codes in inventory.items():
                if not isinstance(codes,list):raise ValueError('Invalid inventory list.')
                for code in codes:adopt(c,kind,code)
            if a.commit:
                meta=dict(c.execute('SELECT name,value FROM issuer'))
                with issuance_log.catch_up(c,meta) as log:
                    if log is not None:
                        for token,kind,code in c.execute('SELECT token,kind,code FROM issued'):
                            issuance_log.append(c,log,token,kind,code)
                c.execute("UPDATE issuer SET value='1' WHERE name='ready'");c.commit()
            else:c.rollback()
            return
    if a.action=='rpc':req=json.load(sys.stdin)
    with contextlib.closing(sqlite3.connect(a.db.resolve().as_uri()+'?mode=rw',uri=True,timeout=20)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        meta=dict(c.execute('SELECT name,value FROM issuer'))
        if req.get('protocol')!=1 or req.get('authority')!=meta.get('identity') or meta.get('ready')!='1':raise ValueError('Authority unavailable or mismatched.')
        allowed=getattr(a,'allow_kind',None) or list(KINDS)
        with issuance_log.catch_up(c,meta) as log:
            if req.get('action')=='media-batch':
                if 'media' not in allowed:raise ValueError('Media allocation outside service scope.')
                import media_ids
                codes=media_ids.allocate(c,req,log)
                print(json.dumps(dict(authority=meta['identity'],request_hash=key(req),codes=codes)));return
            if req.get('action')=='coverage':
                codes=req['codes']
                if not isinstance(codes,list) or len(codes)>500:raise ValueError('Invalid coverage batch.')
                missing=[]
                for code in codes:
                    row=c.execute('SELECT kind FROM issued WHERE code=?',(code,)).fetchone()
                    if not row or row[0] not in allowed:missing.append(code)
                print(json.dumps(dict(authority=meta['identity'],request_hash=key(req),missing=missing,
                                      independent_ledger=log is not None,kinds=allowed)));return
            if req['kind'] not in allowed:raise ValueError('This service cannot allocate this ID kind.')
            code=allocate(c,req['kind'],req['operation'])
            issuance_log.append(c,log,req['operation'],req['kind'],code)
    print(json.dumps({**req,'code':code}))
if __name__=='__main__':main()
