import concurrent.futures
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import bamid
import controls
import labels
import private_opra
import workflows as w
from engine import cycle,db,init,sha,stage
from airfile import demo,overview

class WorkflowTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.base=Path(t.name);self.r=self.base/'state'
        env=patch.dict(os.environ,{},clear=False);env.start();self.addCleanup(env.stop)
        for k in list(os.environ):
            if k.startswith('AIRFILE_'):os.environ.pop(k)
        init(self.r)
    def act(self,action,**args):return controls.act(self.r,dict(action=action,**args))
    def seed(self):
        demo(self.r);cycle(self.r,True)
        return overview(self.r)
    def job(self,action,**args):
        jid=self.act(action,**args)['id'];w.run_one(self.r)
        with contextlib.closing(db(self.r)) as c:return jid,w.finished(c,jid,action)
    def target(self,tier):
        p=self.base/tier;p.mkdir(exist_ok=True)
        (p/'.airfile-target.json').write_text(json.dumps(dict(tier=tier,id=str(uuid.uuid4()))))
        os.environ['AIRFILE_BACKUP_'+tier]=str(p);return p
    def external(self):
        data={k:[] for k in bamid.KINDS};data['record']=['DOC-0000042-P']
        f=self.base/'inventory';f.write_text(json.dumps(data))
        cmd=[sys.executable,str(Path(bamid.__file__).resolve()),'--db',str(self.base/'issuer.sqlite')]
        ident=subprocess.check_output(cmd+['init','--inventory',str(f)],text=True).strip()
        os.environ.update(AIRFILE_BAMID_COMMAND=json.dumps(cmd+['rpc']),AIRFILE_BAMID_ID=ident)
        self.r=self.base/'paired';init(self.r);return cmd,ident
    def test_external_seed_and_lost_binding(self):
        self.external()
        doc=self.act('reserve',key='a')['doc'];self.assertEqual(bamid.parse('record',doc)[1],43)
        self.assertEqual(doc,self.act('reserve',key='a')['doc'])
        os.environ.pop('AIRFILE_BAMID_COMMAND')
        with self.assertRaisesRegex(ValueError,'unavailable'):self.act('reserve',key='b')
    def test_dry_run_and_same_plan_commit(self):
        cmd,ident=self.external();token=bamid.key('stable')
        plan=subprocess.check_output(cmd+['plan','--authority',ident,'--kind','record','--operation',token])
        f=self.base/'plan.json';f.write_bytes(plan)
        sub=cmd+['mint','--plan',str(f)]
        self.assertNotIn('code',json.loads(subprocess.check_output(sub)))
        a=json.loads(subprocess.check_output(sub+['--commit']))
        self.assertEqual(a,json.loads(subprocess.check_output(sub+['--commit'])))
        self.assertEqual(bamid.parse('record',a['code'])[1],43)
    def test_parallel_label_reservation(self):
        keys=['one']*6+['two']*6
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            ids=list(pool.map(lambda k:self.act('reserve',key=k)['doc'],keys))
        self.assertEqual(len(set(ids)),2);self.assertEqual(len(set(ids[:6])),1)
    def test_void_label_and_unaffected_sibling(self):
        doc=self.act('reserve',key='one')['doc'];self.act('void',doc=doc)
        with contextlib.closing(db(self.r)) as c:
            with self.assertRaisesRegex(ValueError,'Voided'):labels.resolve(c,'x',{},Path('x.txt'),'ASN0000001')
        src=self.base/'source';src.mkdir()
        for n in ('a.txt','b.txt'):(src/n).write_text(n)
        batch=stage(self.r,src,'current','scanner','two')
        (batch/'files/a.txt').write_text('damage');cycle(self.r)
        s=overview(self.r);self.assertEqual(s['stats']['receipts'],1);hold=s['workflows']['holds'][0]
        (batch/'files/a.txt').write_text('a.txt');self.act('retry-intake',batch=hold['batch'],path=hold['path']);cycle(self.r)
        self.assertEqual(overview(self.r)['stats']['receipts'],2)
    def test_old_registry_high_water(self):
        legacy=self.base/'legacy';legacy.mkdir()
        with contextlib.closing(db(legacy)) as c,c:
            c.execute('CREATE TABLE families(asn INTEGER PRIMARY KEY AUTOINCREMENT,doc TEXT UNIQUE)')
            c.execute("INSERT INTO families VALUES(42,'DOC-0000042-P')")
        init(legacy)
        self.assertEqual(controls.act(legacy,dict(action='reserve',key='after'))['doc'],bamid.checked('DOC-0000043'))
    def test_private_productions_and_public_boundary(self):
        self.external();priv=self.base/'private'
        with contextlib.closing(private_opra.connect(priv)) as c:
            ids=[private_opra.request(c,'case'+str(i),'Agency '+str(i)) for i in (1,2)]
            for q in ids:
                drop=priv/'intake'/q/'release-1.ready';drop.mkdir(parents=True)
                (drop/'restricted-note.txt').write_text('same synthetic record')
            private_opra.sweep(c,priv);private_opra.sweep(c,priv)
            self.assertEqual(c.execute('SELECT count(*) FROM records').fetchone()[0],2)
            self.assertEqual(c.execute('SELECT count(*) FROM content').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(DISTINCT opr),count(*) FROM receipts').fetchone()[:],(2,2))
            self.assertNotIn('restricted-note',json.dumps(overview(self.r)))
            with self.assertRaisesRegex(ValueError,'private'):stage(self.r,drop,'current','scanner','bad')
    def test_image_delivery_hash_and_revocation(self):
        s=self.seed();op=next(r['operation'] for r in s['receipts'] if r['kind']=='media')
        j,a=self.job('render',op=op)
        with self.assertRaisesRegex(ValueError,'changed'):self.act('deliver',job='BAM-TEST',items=[dict(id=j,hash='bad')])
        d,b=self.job('deliver',job='BAM-TEST',items=[dict(id=j,hash=a['hash'])])
        self.assertEqual(b['delivery'],'BAM-TEST_D01')
        _,_,jid,expiry,sig=self.act('link',id=d)['url'].split('/')
        with contextlib.closing(db(self.r)) as c:
            self.assertTrue(w.download(self.r,c,jid,expiry,sig).exists())
            with self.assertRaises(ValueError):w.download(self.r,c,jid,'0',sig)
            self.act('revoke',id=d)
            with self.assertRaisesRegex(ValueError,'revoked'):w.download(self.r,c,jid,expiry,sig)
    def test_tampered_render_blocks_release(self):
        s=self.seed();op=next(r['operation'] for r in s['receipts'] if r['kind']=='media')
        j,a=self.job('render',op=op);(w.output(self.r,j)/a['name']).write_text('changed')
        d=self.act('deliver',job='BAM-TEST',items=[dict(id=j,hash=a['hash'])])['id']
        self.assertTrue(w.run_one(self.r))
        with contextlib.closing(db(self.r)) as c:self.assertEqual(c.execute('SELECT status FROM jobs WHERE id=?',(d,)).fetchone()[0],'failed')
        with self.assertRaises(ValueError):self.act('link',id=d)
    def test_video_render_and_automatic_queue(self):
        src=self.base/'master';src.mkdir()
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=64x48:rate=5:duration=1','-metadata','location=+40.1-074.2/','-c:v','mpeg4',str(src/'clip.mp4')],check=True)
        with contextlib.closing(db(self.r)) as c,c:c.execute("UPDATE settings SET value='1' WHERE key='render_auto'")
        stage(self.r,src,'current','finished-masters','video')
        cycle(self.r);w.run_one(self.r);cycle(self.r)
        jobs=overview(self.r)['workflows']['jobs'];self.assertEqual(len(jobs),1);self.assertEqual(jobs[0]['status'],'complete',jobs[0]['error'])
        self.assertEqual(jobs[0]['result']['width'],64)
    def test_restore_authorization_policy_and_target(self):
        self.target('A');self.target('B');batch=self.seed()['batches'][0]
        j,a=self.job('archive',batch=batch['id'],**{'class':'restricted'})
        with self.assertRaisesRegex(ValueError,'tier A'):self.act('protect',archive=j,tier='B')
        b,proof=self.job('protect',archive=j,tier='A')
        with self.assertRaisesRegex(ValueError,'Approve'):self.act('restore',backup=b,approve=False,hash=proof['hash'],drill='test')
        r,e=self.job('restore',backup=b,approve=True,hash=proof['hash'],drill='test')
        self.assertEqual(e['restored'],batch['total'])
        self.assertEqual(len(list((w.output(self.r,r)/'files').iterdir())),batch['total'])
        self.target('A')
        jid=self.act('restore',backup=b,approve=True,hash=proof['hash'],drill='test2')['id'];w.run_one(self.r)
        with contextlib.closing(db(self.r)) as c:self.assertEqual(c.execute('SELECT status FROM jobs WHERE id=?',(jid,)).fetchone()[0],'failed')
    def test_corrupt_backup_prevents_restore(self):
        dest=self.target('A');b=self.seed()['batches'][0]
        a,_=self.job('archive',batch=b['id'],**{'class':'ordinary'})
        j,p=self.job('protect',archive=a,tier='A');(dest/p['name']).write_bytes(b'damaged')
        jid=self.act('restore',backup=j,approve=True,hash=p['hash'],drill='bad')['id'];w.run_one(self.r)
        self.assertFalse(w.output(self.r,jid).exists());self.assertEqual(overview(self.r)['workflows']['jobs'][0]['status'],'failed')
if __name__=='__main__':unittest.main()

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
