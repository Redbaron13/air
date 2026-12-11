#!/usr/bin/env python3
"""AIRFILE prototype operator console and intake CLI."""
import base64
import hmac
import argparse
import labels
import workflows
import controls
import repository
import production
from recovery import gate
import re
import shutil
import contextlib
import json
import os
import secrets
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from engine import LANES, change, cycle, db, event, init, now, paperless_identity, stage
from paperless import Paperless
from runtime import allowed_hosts, bind_host

APP=Path(__file__).resolve().parent
MODULES=('current','historical','records','media','render_auto','archive_auto','backup_auto')

def demo(root):
    with tempfile.TemporaryDirectory() as scratch:
        d=Path(scratch)
        (d/'Agreement.txt').write_text('Synthetic agreement for the AIRFILE prototype.\n')
        (d/'Rooftop.ppm').write_bytes(b'P6\n2 1\n255\n'+bytes([44,96,86,98,160,148]))
        stage(root,d,'current','training','daily-001')
        (d/'Rooftop.ppm').unlink()
        (d/'Unclassified.demo').write_text('Synthetic historical attachment, awaiting a routing decision.\n')
        stage(root,d,'historical','training','drive-001')
def overview(root):
    with contextlib.closing(db(root)) as c:
        cfg=dict(c.execute('SELECT key,value FROM settings'))
        select=lambda sql:[dict(x) for x in c.execute(sql)]
        counts=dict(c.execute('SELECT status,count(*) FROM ops GROUP BY status'))
        return dict(workflows=controls.status(c),config={k:cfg.get(k,'') for k in (*MODULES,'last_scan','last_error')},counts=counts,
            stats=dict(receipts=c.execute('SELECT count(*) FROM receipts').fetchone()[0],
                       unique=c.execute('SELECT count(DISTINCT hash) FROM receipts').fetchone()[0],
                       batches=c.execute('SELECT count(*) FROM batches').fetchone()[0]),
            batches=select("""SELECT b.*,count(r.id) AS received FROM batches b LEFT JOIN receipts r ON r.batch=b.id GROUP BY b.id ORDER BY b.rowid DESC LIMIT 50"""),
            receipts=select("""SELECT r.id,r.path,r.hash,b.delivery,b.source,b.lane,o.id operation,o.status,o.kind,o.detail,o.doc,o.version,o.task,o.remote,o.updated
                FROM receipts r JOIN ops o ON r.op=o.id JOIN batches b ON r.batch=b.id ORDER BY r.rowid DESC LIMIT 300"""),
            reviews=select("SELECT * FROM ops WHERE status IN ('review','uncertain') ORDER BY rowid DESC LIMIT 100"),
            events=select('SELECT * FROM events ORDER BY n DESC LIMIT 100'),
            connected=bool(cfg.get('paperless_identity')),configured=bool(os.environ.get('AIRFILE_PAPERLESS_URL') and os.environ.get('AIRFILE_PAPERLESS_TOKEN')))
def recover(root,oid,remote):
    with contextlib.closing(db(root)) as c:
        op=c.execute('SELECT * FROM ops WHERE id=?',(oid,)).fetchone()
        if not op or op['kind']!='record' or op['status'] not in ('uncertain','review','submitted'):
            raise ValueError('Select an unresolved Paperless operation.')
        api=Paperless(); fields=paperless_identity(c,root,api)
        api.verify(op,int(remote),fields)
        with c: change(c,oid,'filed','Operator reconciled remote original and all metadata.',remote=int(remote))
def review_action(root,oid,action):
    from urllib.parse import urlencode
    with contextlib.closing(db(root)) as c:
        op=c.execute('SELECT * FROM ops WHERE id=?',(oid,)).fetchone()
        if not op or op['status'] not in ('review','uncertain'): raise ValueError('Item is no longer in review.')
        if action=='keep' and op['kind']=='unknown':
            with c: change(c,oid,'preserved','Operator chose local preservation only.')
            return
        if op['kind']!='record': raise ValueError('Unsupported review action.')
        api=Paperless();fields=paperless_identity(c,root,api)
        query=urlencode({'custom_field_query':json.dumps(['AIRFILE Operation','exact',oid])})
        hits=api.get('documents/?'+query)
        if hits['count']==1:
            remote=hits['results'][0]['id'];api.verify(op,remote,fields)
            with c: change(c,oid,'filed','Recovered matching operation and verified remote original.',remote=remote)
            return
        if hits['count']: raise ValueError('Multiple remote documents match this operation. Compare them manually.')
        if action!='retry' or not op['task']: raise ValueError('No matching remote document yet. Check pending Paperless tasks; resubmission held.')
        t=api.task(op['task'])
        if not t or t['status']!='FAILURE' or t.get('related_document') or t.get('duplicate_documents'):
            raise ValueError('Retry requires a confirmed failed task with no document or duplicate result.')
        with c:
            if c.execute('SELECT status FROM ops WHERE id=?',(oid,)).fetchone()[0]!='review': raise ValueError('State changed; refresh.')
            change(c,oid,'ready','Operator approved retry after correcting a confirmed failed task.',task=None)

def serve(root,port,launch=False):
    admin=os.environ.get('AIRFILE_OPERATOR_SECRET')
    with contextlib.closing(db(root)) as conn:
        binding=conn.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()[0]
    if binding!="local" and not admin:raise ValueError('Set AIRFILE_OPERATOR_SECRET for an externally paired console.')
    wake=threading.Event();historical=threading.Event();stop=threading.Event()
    session=secrets.token_urlsafe(24)
    def worker():
        while not stop.is_set():
            wake.clear()
            one=historical.is_set()
            if one: historical.clear()
            try: cycle(root,one)
            except Exception as e:
                with contextlib.closing(db(root)) as c,c:
                    c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',('last_error',str(e)))
                    event(c,'worker','attention',str(e))
            wake.wait(5)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,code,body,typ):
            self.send_response(code);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
        def allowed_host(self):
            return self.headers.get('Host') in allowed_hosts(port)
        def operator(self):
            if not admin:return True
            expected='Basic '+base64.b64encode(('operator:'+admin).encode()).decode()
            if hmac.compare_digest(self.headers.get('Authorization',''),expected):return True
            self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="AIRFILE operator"');self.end_headers();return False
        def do_GET(self):
            if not self.allowed_host(): return self.send_error(403)
            if not self.path.startswith('/delivery/') and not self.operator():return
            if self.path=='/':
                self.send(200,(APP/'console.html').read_text().replace('__SESSION__',session).encode(),'text/html; charset=utf-8')
            elif self.path=='/workflows.js':
                self.send(200,(APP/'workflows.js').read_bytes(),'text/javascript; charset=utf-8')
            elif re.fullmatch(r'/sheet/[a-zA-Z0-9_.-]{1,75}',self.path):
                key=self.path.split('/')[-1]
                with contextlib.closing(db(root)) as c:
                    series=c.execute('SELECT count FROM label_series WHERE token=?',(key,)).fetchone()
                    if not series:return self.send_error(404)
                    labels_on_sheet=[]
                    for i in range(1,series[0]+1):
                        row=c.execute('SELECT asn FROM labels WHERE token=? AND status=?',(f'{key}.{i:03}','reserved')).fetchone()
                        if row:labels_on_sheet.append(labels.label_svg(row[0]))
                body='<title>Reserved labels</title><style>svg{break-inside:avoid;display:inline-block;margin:2mm}</style>'+''.join(labels_on_sheet)
                self.send(200,body.encode(),'text/html; charset=utf-8')
            elif re.fullmatch(r'/label/[0-9]+',self.path):
                asn=int(self.path.rsplit('/',1)[1])
                with contextlib.closing(db(root)) as c:
                    row=c.execute("SELECT 1 FROM labels WHERE asn=? AND status!='void'",(asn,)).fetchone()
                if not row:return self.send_error(404)
                self.send(200,labels.label_svg(asn).encode(),'image/svg+xml')
            elif re.fullmatch(r'/rendition/[a-f0-9]{64}',self.path):
                jid=self.path.split('/')[-1]
                try:
                    with contextlib.closing(db(root)) as c:asset=workflows.finished(c,jid,'render')
                    path=workflows.output(root,jid)/asset['name'];workflows.verified(path,asset['hash'])
                except Exception:return self.send_error(404)
                self.send_response(200);self.send_header('Content-Type','video/mp4' if path.suffix=='.mp4' else 'image/jpeg')
                self.send_header('Content-Length',str(path.stat().st_size));self.send_header('Cache-Control','no-store');self.end_headers()
                with path.open('rb') as f:shutil.copyfileobj(f,self.wfile,1024*1024)
            elif self.path.startswith('/delivery/'):
                try:
                    _,_,jid,expiry,sig=self.path.split('/')
                    with contextlib.closing(db(root)) as c:path=workflows.download(root,c,jid,expiry,sig)
                except Exception:return self.send_error(403)
                self.send_response(200);self.send_header('Content-Type','application/zip')
                self.send_header('Content-Length',str(path.stat().st_size));self.send_header('Cache-Control','no-store')
                self.send_header('Content-Disposition','attachment; filename="'+path.name+'"');self.end_headers()
                with path.open('rb') as f:shutil.copyfileobj(f,self.wfile,1024*1024)
            elif re.fullmatch(r'/candidate-image/[a-f0-9]{64}',self.path):
                digest=self.path.rsplit('/',1)[1]
                with contextlib.closing(db(root)) as c:
                    if not c.execute('SELECT 1 FROM candidates WHERE first=? OR second=? LIMIT 1',(digest,digest)).fetchone():return self.send_error(404)
                try:
                    import io
                    from PIL import Image,ImageOps
                    path=root/'objects'/digest[:2]/digest
                    workflows.verified(path,digest)
                    with Image.open(path) as im:
                        thumb=ImageOps.exif_transpose(im).convert('RGB');thumb.thumbnail((960,960))
                        out=io.BytesIO();thumb.save(out,format='JPEG')
                    self.send(200,out.getvalue(),'image/jpeg')
                except (OSError,ValueError):return self.send_error(422)
            elif self.path=='/repository.js':
                self.send(200,(APP/'repository.js').read_bytes(),'text/javascript; charset=utf-8')
            elif self.path=='/api/status':
                self.send(200,json.dumps(overview(root)).encode(),'application/json')
            else:self.send_error(404)
        def do_POST(self):
            if not self.operator():return
            if not self.allowed_host() or self.headers.get('X-Airfile-Session')!=session: return self.send_error(403)
            try:
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<65536: raise ValueError('Invalid request length.')
                action=json.loads(self.rfile.read(length))
                if self.path in ('/api/lookup','/api/verify','/api/code'):
                    if self.path=='/api/lookup':result=repository.lookup(root,action['query'])
                    elif self.path=='/api/verify':result=repository.verify(root,action['receipt'])
                    else:result=repository.code_status(action.get('online') is True)
                    return self.send(200,json.dumps(result).encode(),'application/json')
                if self.path=='/api/compare':
                    from similarity import propose
                    return self.send(200,json.dumps(propose(root,action['batch'])).encode(),'application/json')
                if self.path=='/api/handoff':
                    from media_bridge import handoff
                    return self.send(200,json.dumps(handoff(root,action['op'])).encode(),'application/json')
                if self.path=='/api/workflow':
                    if isinstance(action,dict):
                        action.pop('interactive',None)
                        action['via']='http'
                    result=controls.act(root,action);jobwake.set()
                    return self.send(200,json.dumps(result).encode(),'application/json')
                if self.path=='/api/modules':
                    key=action['key']
                    if key not in MODULES or not isinstance(action['enabled'],bool): raise ValueError('Invalid module.')
                    if key=='records' and action['enabled'] and not overview(root)['configured']: raise ValueError('Set staging URL and token before enabling Paperless.')
                    with contextlib.closing(db(root)) as c,c:
                        c.execute('UPDATE settings SET value=? WHERE key=?',('1' if action['enabled'] else '0',key))
                        event(c,'console','configuration',key+(' enabled' if action['enabled'] else ' paused'))
                elif self.path=='/api/scan': historical.set()
                elif self.path=='/api/demo':
                    if production.enabled() or binding!='local':raise ValueError('Load sample data in a disposable demo.')
                    demo(root)
                elif self.path=='/api/review': review_action(root,action['op'],action['action'])
                elif self.path=='/api/recover': recover(root,action['op'],action['remote'])
                else:return self.send_error(404)
                wake.set(); self.send(200,b'{}','application/json')
            except Exception as e:self.send(400,json.dumps({'error':str(e)}).encode(),'application/json')
    server=ThreadingHTTPServer((bind_host(),port),Handler)
    jobwake=threading.Event()
    def heavy_worker():
        while not stop.is_set():
            jobwake.clear()
            if not workflows.run_one(root):jobwake.wait(2)
    t=threading.Thread(target=worker,daemon=True);t.start()
    heavy=threading.Thread(target=heavy_worker,daemon=True);heavy.start()
    print(f'AIRFILE console http://127.0.0.1:{port}   State: {root}',flush=True)
    if launch:webbrowser.open(f'http://127.0.0.1:{port}')
    try:server.serve_forever()
    finally:stop.set();wake.set();server.server_close();t.join(timeout=2)
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',type=Path,default=Path(os.environ.get('AIRFILE_STATE',APP/'pilot-state')))
    sub=parser.add_subparsers(dest='cmd',required=True)
    s=sub.add_parser('serve');s.add_argument('--port',type=int,default=8765);s.add_argument('--open',action='store_true')
    s=sub.add_parser('stage');s.add_argument('folder',type=Path);s.add_argument('--lane',choices=LANES,required=True);s.add_argument('--source',required=True);s.add_argument('--delivery',required=True);s.add_argument('--family');s.add_argument('--barcode')
    s=sub.add_parser('run');s.add_argument('--historical',action='store_true')
    s=sub.add_parser('workflow');s.add_argument('request',help='Action as JSON')
    for name in ['work','demo','status','preflight']:sub.add_parser(name)
    s=sub.add_parser('module');s.add_argument('key',choices=MODULES);s.add_argument('mode',choices=['on','off'])
    s=sub.add_parser('review');s.add_argument('operation');s.add_argument('action',choices=['keep','find','retry'])
    s=sub.add_parser('reconcile');s.add_argument('operation');s.add_argument('remote',type=int)
    s=sub.add_parser('expand');s.add_argument('receipt');s.add_argument('key')
    s=sub.add_parser('product');s.add_argument('op');s.add_argument('type');s.add_argument('--parent',action='append',required=True);s.add_argument('--reason',required=True);s.add_argument('--crs');s.add_argument('--units')
    s=sub.add_parser('cloud-stage');s.add_argument('file',type=Path)
    for name in ('provider','account','object','revision','sha256'):s.add_argument('--'+name,required=True)
    s=sub.add_parser('dispatch');s.add_argument('job');s.add_argument('attempt');s.add_argument('status',choices=['confirmed','uncertain']);s.add_argument('reference')
    s=sub.add_parser('compare');s.add_argument('batch')
    s=sub.add_parser('identify-media');s.add_argument('batch');s.add_argument('--training',action='store_true');s.add_argument('--force-small',action='store_true')
    s=sub.add_parser('checkout');s.add_argument('operation');s.add_argument('key')
    s=sub.add_parser('checkin');s.add_argument('checkout');s.add_argument('--file')
    s=sub.add_parser('coverage');s.add_argument('batch');s.add_argument('source',type=Path)
    s=sub.add_parser('inspect-container');s.add_argument('receipt')
    s=sub.add_parser('handoff');s.add_argument('operation')
    s=sub.add_parser('lookup');s.add_argument('query')
    s=sub.add_parser('verify');s.add_argument('receipt')
    a=parser.parse_args();root=a.state.expanduser().resolve()
    with gate(root):
        init(root)
        if production.enabled():
            with contextlib.closing(db(root)) as c:production.check(c)
            (root/'.airfile-production').touch(mode=0o600)
        if a.cmd=='demo' and (production.enabled() or os.environ.get('AIRFILE_BAMID_ID')):
            raise ValueError('Use the disposable demo workspace for samples.')
        dispatch(root,a)

def dispatch(root,a):
    if a.cmd=='expand':
        from products import expand
        print(json.dumps(expand(root,a.receipt,a.key)));return
    if a.cmd=='product':
        from products import product
        print(json.dumps(product(root,a.op,a.type,a.parent,a.reason,a.crs,a.units)));return
    if a.cmd=='cloud-stage':
        from exchange import stage_revision
        print(json.dumps(stage_revision(root,a.file,a.provider,a.account,a.object,a.revision,a.sha256)));return
    if a.cmd=='dispatch':
        from exchange import dispatch as record_dispatch
        with contextlib.closing(db(root)) as c,c:print(json.dumps(record_dispatch(c,a.job,a.attempt,a.status,a.reference)))
        return
    if a.cmd=='compare':
        from similarity import propose
        print(json.dumps(propose(root,a.batch)));return
    if a.cmd=='identify-media':
        from media_ids import identify
        print(json.dumps(identify(root,a.batch,a.training,a.force_small)));return
    if a.cmd in ('checkout','checkin'):
        import managed
        result=managed.checkout(root,a.operation,a.key) if a.cmd=='checkout' else managed.checkin(root,a.checkout,a.file)
        print(json.dumps(result));return
    if a.cmd=='coverage':
        from evidence import coverage
        result=coverage(root,a.batch,a.source);print(json.dumps(result,indent=2));raise SystemExit(0 if result['covered'] else 2)
    if a.cmd=='inspect-container':
        from evidence import inspect_container
        check=repository.verify(root,a.receipt)
        if not check['match']:raise ValueError('Preserved bytes failed verification.')
        h=check['expected'];print(json.dumps(inspect_container(root/'objects'/h[:2]/h)));return
    if a.cmd=='handoff':
        from media_bridge import handoff
        print(json.dumps(handoff(root,a.operation)));return
    if a.cmd=='lookup':print(json.dumps(repository.lookup(root,a.query),indent=2));return
    if a.cmd=='verify':
        result=repository.verify(root,a.receipt);print(json.dumps(result));raise SystemExit(0 if result['match'] else 2)
    if a.cmd=='serve':serve(root,a.port,a.open)
    elif a.cmd=='stage':print(stage(root,a.folder,a.lane,a.source,a.delivery,a.family,a.barcode))
    elif a.cmd=='workflow':print(json.dumps(controls.act(root,json.loads(a.request))))
    elif a.cmd=='work':
        while workflows.run_one(root):pass
    elif a.cmd=='demo':demo(root)
    elif a.cmd=='run':cycle(root,a.historical);print(json.dumps(overview(root)['config']))
    elif a.cmd=='status':print(json.dumps(overview(root),indent=2))
    elif a.cmd=='module':
        with contextlib.closing(db(root)) as c,c:
            c.execute('UPDATE settings SET value=? WHERE key=?',('1' if a.mode=='on' else '0',a.key))
            event(c,'cli','configuration',a.key+' '+a.mode)
    elif a.cmd=='preflight':
        with contextlib.closing(db(root)) as c:print('Staging field IDs:',paperless_identity(c,root,Paperless()))
    elif a.cmd=='review':review_action(root,a.operation,a.action)
    elif a.cmd=='reconcile':recover(root,a.operation,a.remote)
if __name__=='__main__':
    os.umask(0o077)
    try:main()
    except (ValueError,OSError) as exc:
        if os.environ.get('AIRFILE_DEBUG')=='1':raise
        raise SystemExit('AIRFILE: '+str(exc))
