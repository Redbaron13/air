"""Single-worker, copy-only AIRFILE staging prototype. Python 3.11+, macOS/Linux."""
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
import uuid
import bamid
import labels
from datetime import datetime, timezone
from pathlib import Path
from paperless import Paperless, MAX_UPLOAD

LANES = ('current','historical')
MEDIA = {'.jpg','.jpeg','.png','.tif','.tiff','.heic','.dng','.mp4','.mov','.ppm','.srt','.xmp','.lrf','.aae'}
DOCS = {'.txt','.pdf','.csv'}
SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY,lane TEXT,source TEXT,delivery TEXT,manifest TEXT,total INTEGER,UNIQUE(lane,source,delivery));
CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY,batch TEXT REFERENCES batches(id),path TEXT,hash TEXT,kind TEXT,op TEXT,UNIQUE(batch,path));
CREATE TABLE IF NOT EXISTS families(asn INTEGER PRIMARY KEY AUTOINCREMENT,doc TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS ops(id TEXT PRIMARY KEY,hash TEXT,kind TEXT,context TEXT,title TEXT,suffix TEXT,doc TEXT,asn INTEGER,version TEXT,status TEXT,detail TEXT,task TEXT,remote INTEGER,updated TEXT,UNIQUE(hash,kind,context),UNIQUE(doc,version));
CREATE TABLE IF NOT EXISTS events(n INTEGER PRIMARY KEY,at TEXT,entity TEXT,state TEXT,note TEXT);
CREATE TABLE IF NOT EXISTS version_floor(doc TEXT PRIMARY KEY,n INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS intake_holds(batch TEXT,path TEXT,note TEXT,PRIMARY KEY(batch,path));
CREATE INDEX IF NOT EXISTS receipt_hash ON receipts(hash);
CREATE INDEX IF NOT EXISTS receipt_path ON receipts(path);
CREATE INDEX IF NOT EXISTS operation_title ON ops(title);
CREATE TABLE IF NOT EXISTS barcode_reviews(batch TEXT,path TEXT,hash TEXT,doc TEXT,approved INTEGER DEFAULT 0,PRIMARY KEY(batch,path));
CREATE INDEX IF NOT EXISTS receipt_op ON receipts(op);
"""
def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds')
def uid():
    bits=(int(time.time()*1000)<<80)|(7<<76)|(secrets.randbits(12)<<64)|(2<<62)|secrets.randbits(62)
    return str(uuid.UUID(int=bits))
def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def slug(value):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}',value): raise ValueError('Use a stable 1–80 character letter/number source or delivery key.')
    return value
def db(root):
    conn=sqlite3.connect(root/'registry.sqlite',timeout=25)
    conn.row_factory=sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    return conn
def init(root):
    import production
    if any((p/'.airfile-private').exists() for p in (root,*root.parents)):
        raise ValueError('Use the dedicated private OPRA root.')
    if (root/'.recovery-inspection').exists():
        raise ValueError('Recovery copy is locked. Inspect and reconcile before promotion.')
    if production.enabled() and not all(os.environ.get(k) for k in ('AIRFILE_BAMID_COMMAND','AIRFILE_BAMID_ID')):
        raise ValueError('Configure the pinned production issuer. Local allocation is disabled.')
    if (root/'.airfile-production').exists() and not production.enabled():
        raise ValueError('Production state requires AIRFILE_MODE=production.')
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    for p in ('objects','inbox/current','inbox/historical','drop/current','drop/historical'): (root/p).mkdir(parents=True,exist_ok=True)
    with contextlib.closing(db(root)) as c, c:
        c.executescript(SCHEMA)
        import workflows, managed, media_ids, similarity, exchange, products
        import deletion
        c.executescript(labels.SCHEMA + workflows.SCHEMA + managed.SCHEMA + media_ids.SCHEMA + similarity.SCHEMA + exchange.SCHEMA + products.SCHEMA + deletion.SCHEMA)
        c.execute("CREATE TABLE IF NOT EXISTS manifest_cache(path TEXT PRIMARY KEY,signature TEXT NOT NULL)")
        bamid.setup_client(c,[r[0] for r in c.execute('SELECT doc FROM families')])
        c.executemany('INSERT OR IGNORE INTO settings VALUES(?,?)',[(k,'0') for k in ('render_auto','archive_auto','backup_auto')])
        c.executemany('INSERT OR IGNORE INTO settings VALUES(?,?)', [('current','1'),('historical','0'),('media','1'),('records','0')])
def event(c,entity,state,note): c.execute('INSERT INTO events(at,entity,state,note) VALUES(?,?,?,?)',(now(),entity,state,note))
def change(c,op,state,detail,**extra):
    assert set(extra)<= {'task','remote'}
    values={'status':state,'detail':detail,'updated':now(),**extra}
    c.execute('UPDATE ops SET '+','.join(k+'=?' for k in values)+' WHERE id=?',(*values.values(),op))
    event(c,op,state,detail)
def listfiles(folder):
    result=[]
    def fail(e): raise e
    for path,dirs,names in os.walk(folder,onerror=fail):
        if '.airfile-private' in names: raise ValueError('Private repository excluded from general intake.')
        for name in dirs+names:
            p=Path(path)/name
            if p.is_symlink() or not(p.is_file() or p.is_dir()): raise ValueError('Source contains a link or special entry: '+str(p))
        result.extend(Path(path)/n for n in names)
    return sorted(result)
def stage(root,folder,lane,source,delivery,family=None,barcode=None):
    """Build a closed batch in a sibling directory and publish it by atomic rename."""
    root=root.resolve(); folder=folder.resolve()
    if not folder.is_dir() or folder==root or (folder.is_relative_to(root) and not folder.is_relative_to(root/'drop')) or root.is_relative_to(folder):
        raise ValueError('Choose a separate source folder outside the prototype state.')
    if any((p/'.airfile-private').exists() for p in (folder,*folder.parents)):raise ValueError('Use the private OPRA worker.')
    if barcode:labels.serial(barcode)
    if lane not in LANES: raise ValueError('Unknown lane')
    base=root/'inbox'/lane/slug(source);base.mkdir(parents=True,exist_ok=True)
    final=base/slug(delivery)
    with tempfile.TemporaryDirectory(prefix='.stage-',dir=base) as scratch:
        work=Path(scratch)/'batch'; work.mkdir()
        items=listfiles(folder)
        if not items: raise ValueError('No files in delivery.')
        if (family or barcode) and len(items)!=1:
            raise ValueError('A family assignment requires exactly one supported document.')
        manifest=[]
        for p in items:
            rel=p.relative_to(folder).as_posix()
            dest=work/'files'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
            before=p.stat();digest=hashlib.sha256()
            with p.open('rb') as src,dest.open('xb') as out:
                for chunk in iter(lambda:src.read(1024*1024),b''):
                    digest.update(chunk);out.write(chunk)
            after=p.stat();expected=digest.hexdigest()
            if (before.st_ino,before.st_mtime_ns,before.st_ctime_ns,before.st_size)!=(after.st_ino,after.st_mtime_ns,after.st_ctime_ns,after.st_size) or sha(dest)!=expected: raise ValueError('Source changed during copy: '+rel)
            manifest.append(dict(path=rel,hash=expected,size=dest.stat().st_size))
        if items!=listfiles(folder): raise ValueError('Source listing changed during staging.')
        data=json.dumps(dict(files=manifest,family=family,**({"barcode":barcode} if barcode else {})),sort_keys=True,ensure_ascii=False).encode()
        (work/'manifest.json').write_bytes(data)
        if final.exists():
            if (final/'manifest.json').read_bytes()!=data: raise ValueError('Delivery key already exists with different contents or family.')
        else: work.rename(final)
    return final
def verified_copy(root,path,h):
    obj=root/'objects'/h[:2]/h
    if sha(path)!=h: raise ValueError('Staged bytes differ from sealed manifest.')
    if not obj.exists():
        obj.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=obj.parent,delete=False) as tmp: tmp_path=Path(tmp.name)
        try:
            shutil.copyfile(path,tmp_path)
            if sha(tmp_path)!=h: raise ValueError('Destination hash mismatch.')
            tmp_path.replace(obj)
        finally: tmp_path.unlink(missing_ok=True)
    elif sha(obj)!=h: raise ValueError('Existing preserved copy differs from registry.')
    return obj
def register(c,bid,entry,context,family,scanner_image=False,verified_scan=False):
    rel,h=entry['path'],entry['hash']
    suffix=Path(rel).suffix.lower()
    kind='record' if suffix in DOCS or scanner_image else 'media' if suffix in MEDIA else 'unknown'
    if family and kind!='record': raise ValueError('Family can only be assigned to a record.')
    # A requested family may be re-ingested independently. An identical file in that
    # family remains the same version, with a separate arrival for each delivery.
    scope=family or context
    op=c.execute('SELECT * FROM ops WHERE hash=? AND kind=? AND context=?',(h,kind,scope)).fetchone()
    if family and not op: op=c.execute('SELECT * FROM ops WHERE doc=? AND hash=?',(family,h)).fetchone()
    if not op:
        asn=version=doc=None
        if kind=='record':
            if family:
                row=c.execute('SELECT asn FROM families WHERE doc=?',(family,)).fetchone()
                if not row:
                    label=c.execute("SELECT asn FROM labels WHERE doc=? AND status='reserved'",(family,)).fetchone()
                    if not label:raise ValueError('Unknown or unavailable DOCID: '+family)
                    if not verified_scan:raise ValueError('Reserved serials bind on the first verified scan.')
                    c.execute('INSERT INTO families VALUES(?,?)',(label[0],family))
                    c.execute("UPDATE labels SET status='bound',first_hash=? WHERE doc=?",(h,family))
                    row=label
                asn=row[0];doc=family
                v=1+c.execute("SELECT max(n) FROM (SELECT 0 n UNION ALL SELECT n FROM version_floor WHERE doc=? UNION ALL SELECT cast(substr(version,2) AS INTEGER) FROM ops WHERE doc=?)",(doc,doc)).fetchone()[0]
            else:
                doc=bamid.issue(c,'record','content',context,h)
                _,asn=bamid.parse('record',doc)
                c.execute('INSERT INTO families VALUES(?,?)',(asn,doc));v=1
            if v>99: raise ValueError('Two-digit document version exhausted.')
            version=f'V{v:02}'
        opid=uid();state='review' if kind=='unknown' else 'ready'
        info='Unknown type; retained for review.' if kind=='unknown' else 'Verified local copy; awaiting module.'
        c.execute('INSERT INTO ops VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                  (opid,h,kind,scope,Path(rel).name,suffix,doc,asn,version,state,info,None,None,now()))
        event(c,opid,state,info)
    else: opid=op['id']
    receipt=uid()
    c.execute('INSERT INTO receipts VALUES(?,?,?,?,?,?)',(receipt,bid,rel,h,kind,opid))
    event(c,receipt,'received',rel)
def ingest(c,root,m,lane):
    source=m.parent.parent.name; delivery=m.parent.name
    stat=m.stat();signature=f'{stat.st_dev}:{stat.st_ino}:{stat.st_ctime_ns}:{stat.st_mtime_ns}:{stat.st_size}'
    cached=c.execute('SELECT signature FROM manifest_cache WHERE path=?',(str(m),)).fetchone()
    if cached and cached[0]==signature:return
    payload=m.read_bytes(); mh=hashlib.sha256(payload).hexdigest(); data=json.loads(payload)
    key=(lane,source,delivery)
    row=c.execute('SELECT * FROM batches WHERE lane=? AND source=? AND delivery=?',key).fetchone()
    if row and row['manifest']!=mh: raise ValueError('Sealed manifest changed: '+delivery)
    if not row:
        with c:
            bid=uid();c.execute('INSERT INTO batches VALUES(?,?,?,?,?,?)',(bid,*key,mh,len(data['files'])))
            event(c,bid,'opened',f'{lane} / {source} / {delivery}')
    else:
        bid=row['id']
        if c.execute('SELECT count(*) FROM receipts WHERE batch=?',(bid,)).fetchone()[0]==row['total']:
            with c:c.execute('INSERT OR REPLACE INTO manifest_cache VALUES(?,?)',(str(m),signature))
            return
    for item in data['files']:
        rel=Path(item['path'])
        if rel.is_absolute() or '..' in rel.parts or not re.fullmatch('[0-9a-f]{64}',item['hash']): raise ValueError('Invalid manifest entry.')
        if c.execute('SELECT 1 FROM receipts WHERE batch=? AND path=?',(bid,str(rel))).fetchone(): continue
        f=m.parent/'files'/rel
        if not f.resolve().is_relative_to((m.parent/'files').resolve()) or f.is_symlink(): raise ValueError('Invalid source link.')
        if c.execute('SELECT 1 FROM intake_holds WHERE batch=? AND path=?',(bid,str(rel))).fetchone(): continue
        try:
            verified_copy(root,f,item['hash'])
            with c:
                scanned=labels.resolve(c,source,item,f,data.get('barcode'))
            with c:
                c.execute('BEGIN IMMEDIATE')
                if scanned and data.get('family') and scanned!=data['family']:raise ValueError('Scan and supplied family disagree.')
                scanner_image=(source in os.environ.get('AIRFILE_BARCODE_SOURCES','').split(',') or bool(scanned)) and f.suffix.lower() in {'.png','.jpg','.jpeg','.tif','.tiff'}
                if scanned and os.environ.get('AIRFILE_MODE')=='production':
                    prior=c.execute('SELECT 1 FROM families WHERE doc=?',(scanned,)).fetchone()
                    same=c.execute('SELECT 1 FROM ops WHERE doc=? AND hash=?',(scanned,item['hash'])).fetchone()
                    approved=c.execute('SELECT approved FROM barcode_reviews WHERE batch=? AND path=? AND hash=? AND doc=?',(bid,str(rel),item['hash'],scanned)).fetchone()
                    if prior and not same and not (approved and approved[0]):
                        c.execute('INSERT OR REPLACE INTO barcode_reviews VALUES(?,?,?,?,0)',(bid,str(rel),item['hash'],scanned))
                        c.execute('INSERT OR REPLACE INTO intake_holds VALUES(?,?,?)',(bid,str(rel),'Changed scan for '+scanned+'. Inspect the scan and approve this version.'))
                        event(c,bid,'review',str(rel)+': changed barcode scan')
                        continue
                register(c,bid,item,source,scanned or data.get('family'),scanner_image,verified_scan=bool(scanned))
        except Exception as exc:
            with c:
                c.execute('INSERT OR REPLACE INTO intake_holds VALUES(?,?,?)',(bid,str(rel),str(exc)))
                event(c,bid,'held',f'{rel}: {exc}')
    holds=c.execute('SELECT path,note FROM intake_holds WHERE batch=?',(bid,)).fetchall()
    if holds:raise ValueError(f'{len(holds)} held; {holds[0][0]}: {holds[0][1]}')
    with c:c.execute('INSERT OR REPLACE INTO manifest_cache VALUES(?,?)',(str(m),signature))
def paperless_identity(c,root,api):
    fields=api.fields()
    marker=json.dumps([api.base,fields],sort_keys=True)
    existing=c.execute("SELECT value FROM settings WHERE key='paperless_identity'").fetchone()
    if existing and existing[0]!=marker: raise ValueError('This registry is bound to a different Paperless URL or field mapping.')
    if not existing:
        # An empty new pilot registry must never start its ASN sequence on a populated target.
        docs=api.get('documents/?page_size=1')
        if docs['count']: raise ValueError('Initial pairing requires an empty, isolated staging instance visible to the service account.')
        with c: c.execute('INSERT INTO settings VALUES(?,?)',('paperless_identity',marker))
    return fields
def process(c,root,settings):
    if settings['media']=='1':
        with c:
            for row in c.execute("SELECT id FROM ops WHERE kind='media' AND status='ready'").fetchall():
                change(c,row['id'],'preserved','Local media catalogued; preserved copy hash matched.')
    if settings['records']!='1': return
    ops=c.execute("SELECT * FROM ops WHERE kind='record' AND status IN ('ready','submitted') ORDER BY updated,rowid LIMIT 50").fetchall()
    if not ops: return
    api=Paperless(); fields=paperless_identity(c,root,api)
    for op in ops:
        oid=op['id']
        if op['status']=='ready':
            blob=root/'objects'/op['hash'][:2]/op['hash']
            if blob.stat().st_size>MAX_UPLOAD or sha(blob)!=op['hash']:
                with c: change(c,oid,'review','Upload limit exceeded or local bytes failed verification.')
                continue
            # Commit before issuing a non-idempotent external POST.
            with c: change(c,oid,'uncertain','Submission started; reconcile before any resend.')
            try: task=api.submit(op,blob,fields)
            except Exception as e:
                with c: change(c,oid,'uncertain',str(e))
                continue
            with c: change(c,oid,'submitted','Paperless accepted upload; waiting for consumption.',task=task)
        else:
            task=api.task(op['task'])
            if not task or task['status'] not in ('SUCCESS','FAILURE','REVOKED'):
                with c: c.execute('UPDATE ops SET updated=? WHERE id=?',(now(),oid))
                continue
            if task['status'] in ('FAILURE','REVOKED'):
                reason=str(task.get('result') or 'Inspect the staging task log.')[:400]
                with c: change(c,oid,'review','Paperless '+task['status']+' · '+reason)
            if task['status']!='SUCCESS': continue
            try:
                remote=int(task['related_document']);api.verify(op,remote,fields)
            except (ValueError,TypeError,KeyError) as e:
                with c: change(c,oid,'review','Verification needs attention: '+str(e))
                continue
            with c: change(c,oid,'filed','Original SHA-256, DOCID, version, operation and ASN verified.',remote=remote)
def cycle(root, historical=False):
    with (root/'worker.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return
        with contextlib.closing(db(root)) as c:
            cfg=dict(c.execute('SELECT key,value FROM settings'))
            issues=[]
            for lane in LANES:
                if cfg[lane]!='1' and not (historical and lane=='historical'): continue
                for packet in sorted((root/'drop'/lane).glob('*/*.ready')):
                    try:
                        if packet.is_symlink() or packet.parent.is_symlink() or not packet.is_dir(): raise ValueError('Expected a completed delivery directory.')
                        source=slug(packet.parent.name); delivery=slug(packet.name[:-6])
                        if not (root/'inbox'/lane/source/delivery/'manifest.json').exists():
                            stage(root,packet,lane,source,delivery)
                    except Exception as e: issues.append(f'{packet.name}: {e}')
                for manifest in sorted((root/'inbox'/lane).glob('*/*/manifest.json')):
                    if manifest.parent.name.startswith('.'): continue
                    try: ingest(c,root,manifest,lane)
                    except Exception as e: issues.append(f'{manifest.parent.name}: {e}')
            import workflows
            for module,run in [('filing',lambda:process(c,root,cfg)),('automation',lambda:workflows.automate(c,cfg))]:
                try:run()
                except Exception as e:issues.append(module+': '+str(e))
            with c:
                msg=' | '.join(issues)
                if msg and msg!=cfg.get('last_error'): event(c,'worker','attention',msg)
                c.executemany('INSERT OR REPLACE INTO settings VALUES(?,?)',[('last_scan',now()),('last_error',msg)])
