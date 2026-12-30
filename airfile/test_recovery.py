import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import bamid
import controls
import cutover
import workflows as w
from airfile import demo,overview
from engine import init,db,cycle
import test_workflows

class RecoveryTests(unittest.TestCase):
    setUp=test_workflows.WorkflowTests.setUp
    external=test_workflows.WorkflowTests.external
    act=test_workflows.WorkflowTests.act
    job=test_workflows.WorkflowTests.job
    seed=test_workflows.WorkflowTests.seed
    def test_missing_backup_tier_does_not_starve_other_tier(self):
        test_workflows.WorkflowTests.target(self,'B')
        first,second=self.seed()['batches']
        self.job('archive',batch=first['id'],**{'class':'restricted'})
        with self.assertRaisesRegex(ValueError,'classification'):
            self.act('archive',batch=first['id'],**{'class':'ordinary'})
        self.job('archive',batch=second['id'],**{'class':'ordinary'})
        with contextlib.closing(db(self.r)) as c:
            with self.assertRaisesRegex(ValueError,'Tier A'):
                w.automate(c,{'backup_auto':'1'})
            row=c.execute("SELECT params FROM jobs WHERE kind='protect' AND status='queued'").fetchone()
            self.assertEqual(json.loads(row[0])['tier'],'B')
    def test_locked_snapshot_and_later_issuance(self):
        cmd,ident=self.external()
        self.act('reserve',key='old')
        snap=self.base/'offline.sqlite';subprocess.run(cmd+['snapshot',str(snap)],check=True)
        later=self.act('reserve',key='new')['doc']
        restored=cmd.copy();restored[-1]=str(snap)
        os.environ['AIRFILE_BAMID_COMMAND']=json.dumps(restored+['rpc'])
        with self.assertRaisesRegex(ValueError,'unavailable'):self.act('reserve',key='after')
        ledger=self.base/'ledger';ledger.write_bytes(subprocess.check_output(cmd+['ledger']))
        subprocess.run(restored+['reconcile','--ledger',str(ledger),'--inventory',str(self.base/'inventory'),'--commit'],check=True)
        self.assertEqual(self.act('reserve',key='after')['doc'],bamid.checked('DOC-0000045'))
        self.assertEqual(later,bamid.checked('DOC-0000044'))
    def test_client_block_retroactively_revokes_existing_delivery(self):
        op=next(x['operation'] for x in self.seed()['receipts'] if x['kind']=='media')
        j,a=self.job('render',op=op)
        d,_=self.job('deliver',job='BAM-DEMO',items=[dict(id=j,hash=a['hash'])])
        path=self.act('link',id=d)['url']
        self.act('policy',op=op,blocked=True)
        with self.assertRaisesRegex(ValueError,'restricted'):self.act('deliver',job='OTHER',items=[dict(id=j,hash=a['hash'])])
        with contextlib.closing(db(self.r)) as c:
            with self.assertRaisesRegex(ValueError,'revoked'):w.download(self.r,c,*path.split('/')[2:])
        self.act('policy',op=op,blocked=False)
        with self.assertRaisesRegex(ValueError,'revoked'):self.act('link',id=d)
    def test_cutover_detects_change_or_uncovered_old_asn(self):
        self.external()
        api=type('Api',(),{'base':'http://localhost:8000'})()
        report={'url':api.base,'fields':{},'rows':[{'area':'trash','remote':9,'doc':None,'version':None,'asn':999}]}
        with patch('cutover.inventory',return_value=report):
            with self.assertRaisesRegex(ValueError,'changed'):cutover.pair(self.r,{},api)
            with self.assertRaisesRegex(ValueError,'accounted'):cutover.pair(self.r,report,api)
        with contextlib.closing(db(self.r)) as c:self.assertFalse(c.execute("SELECT 1 FROM settings WHERE key='paperless_identity'").fetchone())
    def test_duplicate_content_and_member_names_survive_restore(self):
        from engine import stage
        self.target=test_workflows.WorkflowTests.target.__get__(self);self.target('A')
        source=self.base/'docs';source.mkdir()
        for name in ('one/file.txt','two/file.txt'):
            dest=source/name;dest.parent.mkdir();dest.write_text('Repeated synthetic data.')
        stage(self.r,source,'current','scanner','nested');cycle(self.r)
        b=overview(self.r)['batches'][0]['id'];j,a=self.job('archive',batch=b,**{'class':'ordinary'})
        k,proof=self.job('protect',archive=j,tier='A')
        r,_=self.job('restore',backup=k,approve=True,drill='d1',hash=proof['hash'])
        files=w.output(self.r,r)/'files'
        self.assertEqual((files/'one/file.txt').read_bytes(),(files/'two/file.txt').read_bytes())
if __name__=='__main__':unittest.main()

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
