"""Local regression tests. No network, accounts or existing media required."""
import contextlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from airfile import demo, overview, review_action
from engine import cycle, db, init, sha, stage

class PilotTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'pilot'
        self.src=Path(self.tmp.name)/'src'
        self.src.mkdir();init(self.root)
    def test_current_and_history_replay(self):
        demo(self.root);cycle(self.root)
        self.assertEqual(overview(self.root)['stats']['receipts'],2)
        cycle(self.root,True);cycle(self.root,True)
        self.assertEqual(overview(self.root)['stats'],dict(receipts=4,unique=3,batches=2))
    def test_manifest_changes_are_held(self):
        p=self.src/'note.txt';p.write_text('first')
        batch=stage(self.root,self.src,'current','scanner','one')
        p.write_text('different')
        with self.assertRaisesRegex(ValueError,'already exists'):stage(self.root,self.src,'current','scanner','one')
        (batch/'files'/'note.txt').write_text('changed')
        cycle(self.root)
        self.assertIn('differ',overview(self.root)['config']['last_error'])
        self.assertEqual(overview(self.root)['stats']['receipts'],0)
    def test_closed_drop_only_and_pause(self):
        drop=self.root/'drop/current/camera/run.partial'
        drop.mkdir(parents=True);(drop/'file.jpg').write_bytes(b'photo fixture')
        cycle(self.root);self.assertEqual(overview(self.root)['stats']['receipts'],0)
        drop.rename(drop.with_suffix('.ready'))
        with contextlib.closing(db(self.root)) as c,c:c.execute("UPDATE settings SET value='0' WHERE key='media'")
        cycle(self.root);self.assertEqual(overview(self.root)['counts'],{'ready':1})
        with contextlib.closing(db(self.root)) as c,c:c.execute("UPDATE settings SET value='1' WHERE key='media'")
        cycle(self.root);self.assertEqual(overview(self.root)['counts'],{'preserved':1})
    def test_manual_family_and_duplicate(self):
        p=self.src/'letter.txt';p.write_text('old')
        stage(self.root,self.src,'historical','scanner','one');cycle(self.root,True)
        r=overview(self.root)['receipts'][0]
        stage(self.root,self.src,'current','scanner','again');cycle(self.root)
        p.write_text('new');stage(self.root,self.src,'current','scanner','second',r['doc']);cycle(self.root)
        s=overview(self.root);self.assertEqual(s['stats']['receipts'],3)
        self.assertEqual({(x['doc'],x['version']) for x in s['receipts']},{(r['doc'],'V01'),(r['doc'],'V02')})
    def test_preserve_unknown(self):
        demo(self.root);cycle(self.root,True)
        r=overview(self.root)['reviews'][0]
        review_action(self.root,r['id'],'keep')
        self.assertFalse(overview(self.root)['reviews'])
    def test_ambiguous_remote_submission_is_held(self):
        (self.src/'note.txt').write_text('test')
        stage(self.root,self.src,'current','scanner','one')
        with contextlib.closing(db(self.root)) as c,c:c.execute("UPDATE settings SET value='1' WHERE key='records'")
        with patch('engine.Paperless') as fake:
            api=fake.return_value;api.base='http://127.0.0.1:1'
            api.fields.return_value={};api.get.return_value={'count':0}
            api.submit.side_effect=TimeoutError('No response after POST')
            cycle(self.root);cycle(self.root)
            self.assertEqual(api.submit.call_count,1)
            self.assertEqual(overview(self.root)['counts'],{'uncertain':1})
if __name__=='__main__':unittest.main()

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
