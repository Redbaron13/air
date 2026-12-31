"""Regression cases for the v3 operator and recovery boundaries."""
import contextlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import bamid
import controls
import private_opra
import production
import recovery
import repository
from engine import init,cycle,db,stage


class Operations(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base=Path(t.name);self.root=self.base/"state"
        env=patch.dict(os.environ,{k:v for k,v in os.environ.items() if not k.startswith("AIRFILE_")},clear=True)
        env.start();self.addCleanup(env.stop)
        init(self.root)

    def test_replay_series_with_changed_size(self):
        reserve=lambda n: controls.act(self.root,dict(action="reserve-series",key="box",count=n))
        self.assertEqual(reserve(10),reserve(10))
        with self.assertRaisesRegex(ValueError,"size changed"):reserve(9)

    def test_lookup_old_receipt_and_detect_damage(self):
        src=self.base/"source";src.mkdir()
        (src/"one.txt").write_text("hello")
        stage(self.root,src,"current","unit","first");cycle(self.root)
        r=repository.lookup(self.root,"one.txt")["receipts"][0]
        self.assertTrue(repository.verify(self.root,r["id"])["match"])
        (self.root/"objects"/r["hash"][:2]/r["hash"]).write_text("wrong")
        self.assertFalse(repository.verify(self.root,r["id"])["match"])

    def test_recovery_set_and_lock(self):
        dest=self.base/"set"
        with recovery.gate(self.root),self.assertRaisesRegex(ValueError,"in use"):
            recovery.snapshot(self.root,dest)
        digest=recovery.snapshot(self.root,dest)
        recovered=self.base/"recovered"
        self.assertGreater(recovery.restore(dest,recovered,digest),0)
        with self.assertRaisesRegex(ValueError,"locked"):init(recovered)
        (dest/"data"/"unlisted").touch()
        with self.assertRaisesRegex(ValueError,"mismatch"):recovery.restore(dest,self.base/"bad",digest)

    def test_issuer_log_replays_unacknowledged_allocation(self):
        inv=self.base/"inventory";inv.write_text(json.dumps({k:[] for k in bamid.KINDS}))
        issuer=self.base/"issuer";ledger=self.base/"separate-ledger"
        cmd=[sys.executable,str(Path(bamid.__file__).resolve()),"--db",str(issuer)]
        identity=subprocess.check_output(cmd+["init","--inventory",str(inv)],text=True).strip()
        subprocess.run(cmd+["attach-ledger",str(ledger)],check=True)
        os.environ.update(AIRFILE_ISSUANCE_LEDGER=str(ledger),AIRFILE_BAMID_ID=identity,AIRFILE_BAMID_COMMAND=json.dumps(cmd+["rpc"]))
        self.assertEqual(production.authority(),identity)
        def rpc(token,args=()):
            return subprocess.run(cmd+["rpc",*args],input=json.dumps(dict(protocol=1,authority=identity,kind="record",operation=token)),text=True,capture_output=True)
        # Simulate the durable ledger entry immediately before issuer commit.
        with sqlite3.connect(ledger) as l:
            l.execute("INSERT INTO entries(token,kind,code) VALUES(?,?,?)",(bamid.key("one"),"record",bamid.checked("DOC-0000001")))
        self.assertEqual(json.loads(rpc(bamid.key("two")).stdout)["code"],bamid.checked("DOC-0000002"))
        self.assertEqual(json.loads(rpc(bamid.key("one")).stdout)["code"],bamid.checked("DOC-0000001"))
        self.assertNotEqual(rpc(bamid.key("three"),["--allow-kind","opra-record"]).returncode,0)
        ledger.rename(self.base/"unmounted")
        self.assertNotEqual(rpc(bamid.key("three")).returncode,0)

    def test_production_barcode_change_needs_exact_approval(self):
        doc=controls.act(self.root,{"action":"reserve","key":"box"})["doc"]
        src=self.base/"source";src.mkdir()
        with patch.dict(os.environ,{"AIRFILE_MODE":"production"}):
            for i in (1,2):
                (src/"scan.txt").write_text(str(i))
                stage(self.root,src,"current","scanner","batch"+str(i),barcode="ASN1")
                cycle(self.root)
            with contextlib.closing(db(self.root)) as c:
                hold=controls.status(c)["holds"][0]
            self.assertEqual(hold["doc"],doc)
            with self.assertRaisesRegex(ValueError,"changed"):
                controls.act(self.root,{**hold,"hash":"wrong","action":"approve-version"})
            controls.act(self.root,{**hold,"action":"approve-version"});cycle(self.root)
        self.assertEqual({x["version"] for x in repository.lookup(self.root,doc)["receipts"]},{"V01","V02"})

    def test_private_receipt_provenance(self):
        source=self.base/"agency";source.mkdir();(source/"production.pdf").write_text("fixture")
        private=self.base/"private"
        with contextlib.closing(private_opra.connect(private)) as c:
            for i in (1,2):
                orq=private_opra.request(c,"req"+str(i),"Agency "+str(i))
                private_opra.receive(c,private,orq,"first",source,"Custodian "+str(i))
            oprs=[row[0] for row in c.execute("SELECT opr FROM records ORDER BY opr")]
            self.assertEqual(len(oprs),2)
            self.assertEqual(c.execute("SELECT count(*) FROM content").fetchone()[0],1)
            senders=set()
            digests=set()
            for opr in oprs:
                result=private_opra.verify(c,private,opr)
                self.assertEqual(len(result["receipts"]),1)
                senders.add(result["receipts"][0]["sender"])
                digests.update(result["content_digests"])
                self.assertFalse(repository.lookup(self.root,opr)["receipts"])
            self.assertEqual(senders,{"Custodian 1","Custodian 2"})
            self.assertEqual(len(digests),1)

    def test_wrong_approver_fails_before_queuing(self):
        with patch.dict(os.environ,{"AIRFILE_RESTORE_SECRET":"unit-secret"}):
            with self.assertRaisesRegex(ValueError,"authorization"):
                controls.act(self.root,dict(action="restore",authorization="wrong"))

    def test_external_tmp_ledger_snapshot_reconciliation(self):
        import media_ids
        command=[sys.executable,str(Path(bamid.__file__).resolve()),"--db",str(self.base/"issuer")]
        inventory=self.base/"all";inventory.write_text(json.dumps({k:[] for k in bamid.KINDS}))
        ident=subprocess.check_output(command+["init","--inventory",str(inventory)],text=True).strip()
        ledger=self.base/"ledger";subprocess.run(command+["attach-ledger",str(ledger)],check=True)
        os.environ.update(AIRFILE_BAMID_ID=ident,AIRFILE_BAMID_COMMAND=json.dumps(command+["rpc"]),AIRFILE_ISSUANCE_LEDGER=str(ledger))
        def allocate(k):
            req=dict(protocol=1,authority=ident,action="media-batch",training=False,force_small=True,
                     items=[dict(token=bamid.key(k),date="00U00")])
            return json.loads(subprocess.check_output(command+["rpc"],input=bamid.canonical(req)))["codes"][0]
        a=allocate("one")
        snap=self.base/"locked.sqlite";subprocess.run(command+["snapshot",str(snap)],check=True)
        b=allocate("two");self.assertEqual(b,allocate("two"))
        export=self.base/"ledger.json";export.write_bytes(subprocess.check_output(command+["export-ledger",str(ledger)]))
        command[-1]=str(snap)
        subprocess.run(command+["reconcile","--ledger",str(export),"--inventory",str(inventory),"--commit"],check=True)
        self.assertEqual(b,allocate("two"))
        self.assertEqual(media_ids.parse(allocate("three")),("media",3,3))

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
