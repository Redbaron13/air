"""Durable media and archive jobs. Heavy I/O runs outside SQLite transactions."""
import contextlib
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path
from bamid import canonical,issue,key
from engine import db,event,now,sha,slug,uid

SCHEMA="""
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,kind TEXT,params TEXT,status TEXT,result TEXT,error TEXT,updated TEXT);
CREATE TABLE IF NOT EXISTS media_policy(op TEXT PRIMARY KEY,blocked INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS release_members(task TEXT,op TEXT,PRIMARY KEY(task,op));
CREATE TABLE IF NOT EXISTS decisions(job TEXT PRIMARY KEY,actor TEXT,approved_at TEXT,action TEXT);
CREATE INDEX IF NOT EXISTS job_queue ON jobs(status,updated);
CREATE TABLE IF NOT EXISTS releases(id TEXT PRIMARY KEY,job TEXT,revision INTEGER,task TEXT UNIQUE,revoked INTEGER DEFAULT 0,UNIQUE(job,revision));
CREATE TABLE IF NOT EXISTS discovery_done(batch TEXT PRIMARY KEY,manifest TEXT);
"""
PRESET='client-preview-v1'
IMAGE={'.jpg','.jpeg','.png','.ppm','.tif','.tiff'}
VIDEO={'.mp4','.mov'}
def output(root,job):
    return root/'outputs'/job
def finished(c,jid,kind=None):
    row=c.execute("SELECT kind,result FROM jobs WHERE id=? AND status='complete'",(jid,)).fetchone()
    if not row or kind and row['kind']!=kind:raise ValueError('Selected job is incomplete or the wrong type.')
    return json.loads(row['result'])
def queue(c,kind,params):
    jid=key(kind,params)
    if c.execute('INSERT OR IGNORE INTO jobs VALUES(?,?,?, ?,NULL,NULL,?)',(jid,kind,canonical(params).decode(),'queued',now())).rowcount:
        event(c,jid,'queued',kind)
    return jid
def enqueue(c,action,p):
    if action=='frames':
        asset=finished(c,p['render'],'render')
        if not asset['name'].endswith('.mp4'):raise ValueError('Select a completed video preview.')
        return queue(c,action,dict(render=p['render'],digest=asset['master_hash'],preset='default-ivid-v1'))
    if action=='render':
        row=c.execute('SELECT * FROM ops WHERE id=?',(p['op'],)).fetchone()
        if not row or row['status']!='preserved' or row['kind']!='media' or row['suffix'] not in IMAGE|VIDEO:raise ValueError('Select a preserved image or video master.')
        return queue(c,action,dict(op=row['id'],digest=row['hash'],preset=PRESET))
    if action=='deliver':
        name=slug(p['job'])
        chosen=p['items']
        if not isinstance(chosen,list) or not 1<=len(chosen)<=100:raise ValueError('Select 1–100 reviewed renditions.')
        items=[]
        for pick in chosen:
            asset=finished(c,pick['id'],'render')
            check_policy(c,pick['id'])
            if pick['hash']!=asset['hash']:raise ValueError('Rendition changed; review again.')
            items.append([pick['id'],asset['hash']])
        if len({x[0] for x in items})!=len(items):raise ValueError('Repeated rendition.')
        params=dict(job=name,items=items,audience='private-client')
        if p.get('release_key'):params['release_key']=slug(p['release_key'])
        return queue(c,action,params)
    if action=='archive':
        row=c.execute('SELECT * FROM batches WHERE id=?',(p['batch'],)).fetchone()
        if not row or c.execute('SELECT count(*) FROM receipts WHERE batch=?',(row['id'],)).fetchone()[0]!=row['total']:raise ValueError('Only a fully received batch can be sealed.')
        if row['source']=='archive-restricted' and p['class']!='restricted':raise ValueError('Restricted source cannot be downgraded.')
        if p['class'] not in ('ordinary','restricted'):raise ValueError('Choose the highest applicable member classification.')
        previous=c.execute("SELECT json_extract(params,'$.classification') FROM jobs WHERE kind='archive' AND json_extract(params,'$.batch')=? LIMIT 1",(row['id'],)).fetchone()
        if previous and previous[0]!=p['class']:raise ValueError('This batch already has a recorded classification. Review before reclassification.')
        return queue(c,action,dict(batch=row['id'],manifest=row['manifest'],classification=p['class']))
    if action=='protect':
        archive=finished(c,p['archive'],'archive')
        if p['tier'] not in ('A','B') or (archive['classification']=='restricted' and p['tier']!='A'):raise ValueError('Restricted archives require tier A.')
        target=backup_target(p['tier'])
        return queue(c,action,dict(archive=p['archive'],digest=archive['hash'],tier=p['tier'],target=target[1]))
    if action=='restore':
        proof=finished(c,p['backup'],'protect')
        if p.get('approve') is not True or p.get('hash')!=proof['hash']:raise ValueError('Approve the exact protected archive digest.')
        # Repeated authorization for one drill reuses its result. A new drill needs a new key.
        return queue(c,action,dict(backup=p['backup'],digest=proof['hash'],target=proof['target'],drill=slug(p['drill'])))
    raise ValueError('Unknown workflow action.')
def backup_target(tier):
    if tier=='B' and os.environ.get('AIRFILE_RESTIC_REPOSITORY'):
        import cold
        return None,cold.identity()
    if tier=='B' and os.environ.get('AIRFILE_MODE')=='production':
        raise ValueError('Production tier B requires the pinned encrypted restic adapter.')
    env=os.environ.get('AIRFILE_BACKUP_'+tier)
    if not env:raise ValueError('Configure a backup target for tier '+tier)
    p=Path(env)
    if not p.is_absolute() or p.is_symlink():raise ValueError('Use an absolute backup directory.')
    p=p.resolve(strict=True)
    marker=json.loads((p/'.airfile-target.json').read_text())
    if marker['tier']!=tier:raise ValueError('Backup target tier mismatch.')
    import uuid
    return p,str(uuid.UUID(marker['id']))
def with_target(root,tier,expected):
    p,ident=backup_target(tier)
    if ident!=expected or p.is_relative_to(root.resolve()) or root.resolve().is_relative_to(p):raise ValueError('Backup media missing, changed, or overlapping the working store.')
    return p
def verified(path,digest):
    if path.is_symlink() or not path.is_file() or sha(path)!=digest:raise ValueError('Artifact failed SHA-256 verification.')
def copy_member(z,name,source,expected):
    h=hashlib.sha256()
    with z.open(name,'w',force_zip64=True) as target,source.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk);target.write(chunk)
    if h.hexdigest()!=expected:raise ValueError('Source bytes changed while packaging.')
def check_policy(c,render_id):
    row=c.execute('SELECT params FROM jobs WHERE id=?',(render_id,)).fetchone()
    op=json.loads(row[0])['op']
    if c.execute('SELECT 1 FROM media_policy WHERE op=? AND blocked=1',(op,)).fetchone():raise ValueError('Master restricted for client delivery.')
    return op

def write_archive(root,c,p,folder,jid):
    with c:arc=issue(c,'archive','batch',jid)
    b=c.execute('SELECT * FROM batches WHERE id=?',(p['batch'],)).fetchone()
    source_manifest=root/'inbox'/b['lane']/b['source']/b['delivery']/'manifest.json'
    verified(source_manifest,p['manifest'])
    expected={x['path']:x['hash'] for x in json.loads(source_manifest.read_bytes())['files']}
    rows=c.execute('SELECT id,path,hash FROM receipts WHERE batch=? ORDER BY path',(p['batch'],)).fetchall()
    if {r['path']:r['hash'] for r in rows}!=expected:raise ValueError('Source manifest and receipts disagree.')
    members=[dict(path=r['path'],hash=r['hash'],receipt=r['id']) for r in rows]
    name=arc+'.zip'
    with zipfile.ZipFile(folder/name,'w') as z:
        for h in sorted(set(expected.values())):
            obj=root/'objects'/h[:2]/h;copy_member(z,'objects/'+h,obj,h)
        manifest=dict(arc=arc,batch=p['batch'],source_manifest=p['manifest'],classification=p['classification'],members=members)
        z.writestr('manifest.json',canonical(manifest))
    return dict(name=name,arc=arc,hash=sha(folder/name),classification=p['classification'],members=len(members),manifest_hash=key(manifest))
def render(root,c,p,folder,jid):
    op=c.execute('SELECT * FROM ops WHERE id=?',(p['op'],)).fetchone()
    obj=root/'objects'/p['digest'][:2]/p['digest'];verified(obj,p['digest'])
    with c:web=issue(c,'webid','master',op['id'],op['hash'])
    video=op['suffix'] in VIDEO
    name=web+('_preview.mp4' if video else '_preview.jpg')
    args=['ffmpeg','-nostdin','-loglevel','error','-i',str(obj),'-map','0:v:0','-map_metadata','-1','-map_chapters','-1','-an','-sn','-dn']
    if video:args+=['-c:v','libx264','-vf',"scale=w='max(2,trunc(min(iw,1920)/2)*2)':h=-2",'-pix_fmt','yuv420p','-movflags','+faststart']
    else:args+=['-vf',"scale=w='min(iw,1920)':h=-2",'-frames:v','1','-q:v','3']
    run=subprocess.run(args+[str(folder/name)],capture_output=True,timeout=1800)
    if run.returncode:raise ValueError('FFmpeg failed: '+run.stderr.decode(errors='replace')[-260:])
    meta=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(folder/name)],timeout=30))
    streams=meta['streams']
    if len(streams)!=1 or streams[0]['codec_type']!='video':raise ValueError('Unapproved output streams.')
    for block in (meta['format'],*streams):
        for k in block.get('tags',{}):
            if any(x in k.lower() for x in ('gps','location','serial','latitude','longitude')):raise ValueError('Location or serial metadata found.')
    return dict(name=name,webid=web,hash=sha(folder/name),master_hash=p['digest'],preset=PRESET,width=streams[0]['width'],height=streams[0]['height'])
def deliver(root,c,p,folder,jid):
    with c:
        c.execute('BEGIN IMMEDIATE')
        row=c.execute('SELECT id FROM releases WHERE task=?',(jid,)).fetchone()
        if row:rid=row[0]
        else:
            n=c.execute('SELECT coalesce(max(revision),0)+1 FROM releases WHERE job=?',(p['job'],)).fetchone()[0]
            if n>99:raise ValueError('Delivery set sequence exhausted.')
            rid=f"{p['job']}_D{n:02}"
            c.execute('INSERT INTO releases VALUES(?,?,?,?,0)',(rid,p['job'],n,jid))
    name=rid+'.zip';manifest=[]
    with zipfile.ZipFile(folder/name,'w') as z:
        for i,(r,h) in enumerate(p['items'],1):
            item=finished(c,r,'render');path=output(root,r)/item['name']
            with c:c.execute('INSERT OR IGNORE INTO release_members VALUES(?,?)',(jid,check_policy(c,r)))
            fname=f"{p['job']}_{i:03}_{item['name']}";copy_member(z,fname,path,h)
            manifest.append(dict(name=fname,webid=item['webid'],sha256=h))
        z.writestr('delivery.json',canonical(dict(delivery=rid,items=manifest)))
    return dict(name=name,delivery=rid,hash=sha(folder/name),items=len(manifest))
def protect(root,c,p,folder,jid):
    a=finished(c,p['archive'],'archive');src=output(root,p['archive'])/a['name'];verified(src,p['digest'])
    if p['target'].startswith('restic-'):
        import cold
        snapshot=cold.protect(src,a['name'],a['hash'],jid,p['target'])
        return dict(archive=p['archive'],arc=a['arc'],tier=p['tier'],target=p['target'],hash=a['hash'],name=a['name'],snapshot=snapshot)
    dest=with_target(root,p['tier'],p['target']);final=dest/a['name']
    if not final.exists():
        with tempfile.NamedTemporaryFile(dir=dest,delete=False) as t:tmp=Path(t.name)
        try:
            shutil.copyfile(src,tmp);verified(tmp,a['hash'])
            try:os.link(tmp,final)
            except FileExistsError:pass
        finally:tmp.unlink(missing_ok=True)
    verified(final,a['hash'])
    return dict(archive=p['archive'],arc=a['arc'],tier=p['tier'],target=p['target'],hash=a['hash'],name=a['name'])
@contextlib.contextmanager
def protected_source(root,proof):
    if proof.get('snapshot'):
        import cold
        with cold.recover(proof) as path:
            verified(path,proof['hash']);yield path
    else:
        path=with_target(root,proof['tier'],proof['target'])/proof['name']
        verified(path,proof['hash']);yield path

def restore(root,c,p,folder,jid):
    b=finished(c,p['backup'],'protect');a=finished(c,b['archive'],'archive')
    with protected_source(root,b) as src, zipfile.ZipFile(src) as z:
        m=json.loads(z.read('manifest.json'))
        if key(m)!=a['manifest_hash']:raise ValueError('Archive manifest differs from sealed registry.')
        for item in m['members']:
            path=Path(item['path'])
            if path.is_absolute() or '..' in path.parts or not re.fullmatch('[a-f0-9]{64}',item['hash']):raise ValueError('Invalid archive member.')
            target=folder/'files'/path;target.parent.mkdir(parents=True,exist_ok=True)
            with z.open('objects/'+item['hash']) as f,target.open('xb') as out:shutil.copyfileobj(f,out,1024*1024)
            verified(target,item['hash'])
    return dict(arc=a['arc'],hash=p['digest'],target=b['target'],tier=b['tier'],restored=len(m['members']),drill=p['drill'],evidence_at=now())
HANDLERS={'render':render,'deliver':deliver,'archive':write_archive,'protect':protect,'restore':restore}
def run_one(root):
    (root/'outputs').mkdir(exist_ok=True)
    with (root/'jobs.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return False
        with contextlib.closing(db(root)) as c:
            row=c.execute("SELECT * FROM jobs WHERE status IN ('running','queued') ORDER BY CASE status WHEN 'running' THEN 0 ELSE 1 END,rowid LIMIT 1").fetchone()
            if not row:return False
            jid=row['id'];final=output(root,jid)
            with c:c.execute("UPDATE jobs SET status='running',updated=? WHERE id=?",(now(),jid))
            try:
                if row['kind'] in ('deliver','restore') and not c.execute('SELECT 1 FROM decisions WHERE job=? AND action=?',(jid,row['kind'])).fetchone():
                    raise ValueError('Missing approval. Review the exact package and record the decision again.')
                if not final.exists():
                    with tempfile.TemporaryDirectory(dir=final.parent) as td:
                        work=Path(td)/'work';work.mkdir()
                        if row['kind']=='frames':
                            from frames import render as handler
                        else:handler=HANDLERS[row['kind']]
                        result=handler(root,c,json.loads(row['params']),work,jid)
                        (work/'result.json').write_bytes(canonical(result));work.rename(final)
                result=json.loads((final/'result.json').read_bytes())
                if row['kind']=='frames':
                    for frame in result['frames']:verified(final/frame['name'],frame['sha256'])
                if row['kind']=='protect':
                    with protected_source(root,result):pass
                if row['kind']=='restore':
                    params=json.loads(row['params']);proof=finished(c,params['backup'],'protect')
                    arc=finished(c,proof['archive'],'archive')
                    with protected_source(root,proof) as src,zipfile.ZipFile(src) as package:
                        manifest=json.loads(package.read('manifest.json'))
                    if key(manifest)!=arc['manifest_hash']:raise ValueError('Restored evidence mismatch.')
                    for entry in manifest['members']:verified(final/'files'/entry['path'],entry['hash'])
                if row['kind'] in ('render','deliver','archive'):verified(final/result['name'],result['hash'])
                with c:
                    c.execute("UPDATE jobs SET status='complete',result=?,error=NULL,updated=? WHERE id=?",(canonical(result).decode(),now(),jid));event(c,jid,'complete',row['kind'])
            except Exception as e:
                with c:
                    c.execute("UPDATE jobs SET status='failed',error=?,updated=? WHERE id=?",(str(e),now(),jid));event(c,jid,'failed',str(e))
            return True
def restricted_release(c,jid):
    return c.execute('SELECT 1 FROM release_members m JOIN media_policy p ON p.op=m.op WHERE m.task=? AND p.blocked=1',(jid,)).fetchone() is not None
def link(c,jid,days=14):
    if not 1<=days<=14:raise ValueError('Choose 1–14 days.')
    result=finished(c,jid,'deliver')
    if restricted_release(c,jid) or c.execute('SELECT revoked FROM releases WHERE task=?',(jid,)).fetchone()[0]:raise ValueError('Delivery revoked.')
    c.execute("INSERT OR IGNORE INTO settings VALUES('delivery_secret',?)",(secrets.token_hex(32),))
    secret=c.execute("SELECT value FROM settings WHERE key='delivery_secret'").fetchone()[0]
    expiry=int(time.time())+days*86400
    sig=hmac.new(bytes.fromhex(secret),canonical([jid,result['hash'],expiry]),'sha256').hexdigest()
    return f'/delivery/{jid}/{expiry}/{sig}'
def download(root,c,jid,expiry,sig):
    result=finished(c,jid,'deliver')
    if int(expiry)<=int(time.time()) or restricted_release(c,jid) or c.execute('SELECT revoked FROM releases WHERE task=?',(jid,)).fetchone()[0]:raise ValueError('Expired or revoked delivery.')
    secret=c.execute("SELECT value FROM settings WHERE key='delivery_secret'").fetchone()[0]
    expected=hmac.new(bytes.fromhex(secret),canonical([jid,result['hash'],int(expiry)]),'sha256').hexdigest()
    if not hmac.compare_digest(expected,sig):raise ValueError('Invalid delivery link.')
    path=output(root,jid)/result['name'];verified(path,result['hash']);return path

def automate(c,cfg):
    """Only explicitly designated source profiles can trigger automatic downstream work."""
    with c:
        if cfg.get('render_auto')=='1':
            rows=c.execute("""SELECT o.id,o.suffix FROM ops o WHERE o.kind='media' AND o.status='preserved' AND o.context='finished-masters' AND NOT EXISTS (SELECT 1 FROM discovery_done d WHERE d.batch=o.id) LIMIT 50""").fetchall()
            for oid,suffix in rows:
                if suffix in IMAGE|VIDEO:enqueue(c,'render',{'op':oid})
                c.execute('INSERT OR IGNORE INTO discovery_done VALUES(?,?)',(oid,'render-v1'))
        if cfg.get('archive_auto')=='1':
            rows=c.execute("""SELECT b.id,b.source FROM batches b WHERE b.source IN ('archive-ordinary','archive-restricted') AND b.total=(SELECT count(*) FROM receipts WHERE batch=b.id)
            AND NOT EXISTS (SELECT 1 FROM discovery_done d WHERE d.batch=b.id) LIMIT 20""").fetchall()
            for bid,source in rows:
                enqueue(c,'archive',{'batch':bid,'class':source.split('-')[1]})
                c.execute('INSERT INTO discovery_done VALUES(?,?)',(bid,'archive-v1'))
        if cfg.get('backup_auto')=='1':
            issues=[]
            for classification,tier in (('restricted','A'),('ordinary','B')):
                rows=c.execute("""SELECT id FROM jobs WHERE kind='archive' AND status='complete'
                    AND json_extract(result,'$.classification')=?
                    AND NOT EXISTS (SELECT 1 FROM discovery_done d WHERE d.batch=jobs.id)
                    ORDER BY rowid LIMIT 20""",(classification,)).fetchall()
                for row in rows:
                    jid=row['id']
                    try:enqueue(c,'protect',dict(archive=jid,tier=tier))
                    except (ValueError,OSError,KeyError) as exc:
                        issues.append(f'Tier {tier}: {exc}')
                        break
                    c.execute('INSERT OR IGNORE INTO discovery_done VALUES(?,?)',(jid,'protect-v1'))
    if cfg.get('backup_auto')=='1' and issues:raise ValueError(' | '.join(issues))
