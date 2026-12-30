import contextlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engine import db,init,stage,cycle
import evidence
import managed
import media_ids
import recovery
import repository


class Extended(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.base=Path(tmp.name)
        env=patch.dict(os.environ,{k:v for k,v in os.environ.items() if not k.startswith("AIRFILE_")},clear=True)
        env.start();self.addCleanup(env.stop)
        self.root=self.base/"general";init(self.root);self.src=self.base/"source";self.src.mkdir()

    def batch(self):
        stage(self.root,self.src,"current","unit","first");cycle(self.root)
        with contextlib.closing(db(self.root)) as c:return c.execute("SELECT id FROM batches").fetchone()[0]

    def test_tmp_variants_and_duplicate_primary(self):
        self.assertEqual(media_ids.parse("TMP-A0001-AA-26N18-KQ7P-0N0001N"),("media",1,1))
        self.assertEqual(media_ids.parse("TMP-Y0001-AA-26D02-AB2C-0L0001N"),("training",1,1))
        (self.src/"x.ppm").write_bytes(b"P6\n1 1\n255\nabc")
        (self.src/"y.ppm").write_bytes((self.src/"x.ppm").read_bytes())
        (self.src/"x.srt").write_text("unit caption")
        b=self.batch()
        with self.assertRaisesRegex(ValueError,"small"):media_ids.identify(self.root,b,True)
        result=media_ids.identify(self.root,b,True,True);self.assertEqual(result["allocated"],1)
        self.assertEqual(media_ids.identify(self.root,b,True,True)["allocated"],0)
        self.assertEqual(len(repository.lookup(self.root,result["ids"][0])["receipts"]),2)
        with contextlib.closing(db(self.root)) as c:self.assertEqual(c.execute("SELECT status FROM companions").fetchone()[0],"linked")

    def test_conflicting_returns_preserve_both(self):
        (self.src/"paper.txt").write_text("first");self.batch()
        with contextlib.closing(db(self.root)) as c:op=c.execute("SELECT id FROM ops").fetchone()[0]
        a=managed.checkout(self.root,op,"desk-one");b=managed.checkout(self.root,op,"desk-two")
        Path(a["file"]).write_text("revision one");Path(b["file"]).write_text("other edit")
        self.assertEqual(managed.checkin(self.root,a["checkout"])["status"],"committed")
        self.assertEqual(managed.checkin(self.root,b["checkout"])["status"],"conflict")
        self.assertEqual((self.src/"paper.txt").read_text(),"first")

    def test_disposable_restore_activation_and_tamper(self):
        snap=self.base/"set";digest=recovery.snapshot(self.root,snap)
        dst=self.base/"recovered";recovery.restore(snap,dst,digest)
        with self.assertRaisesRegex(ValueError,"latest"):recovery.activate(dst,snap,digest,"old")
        recovery.activate(dst,snap,digest,digest)
        with contextlib.closing(db(dst)) as c:self.assertEqual(c.execute("SELECT value FROM settings WHERE key='current'").fetchone()[0],"0")

    def test_candidate_is_locked_until_reopened(self):
        from PIL import Image
        import controls,similarity
        for name,size in [("source",(60,40)),("export",(120,80))]:
            Image.new("RGB",size,color=(30,80,40)).save(self.src/(name+".png"))
        batch=self.batch()
        self.assertEqual(similarity.propose(self.root,batch)["new_candidates"],1)
        with contextlib.closing(db(self.root)) as c:identifier=c.execute("SELECT id FROM candidates").fetchone()[0]
        decide=lambda choice:controls.act(self.root,dict(action="candidate",id=identifier,decision=choice,reason="Compared source and export"))
        decide("related")
        with self.assertRaisesRegex(ValueError,"locked"):decide("distinct")
        decide("review");decide("distinct")
        self.assertEqual(similarity.propose(self.root,batch)["new_candidates"],0)

    def test_cloud_replay_and_partial(self):
        import exchange
        from engine import sha
        path=self.src/"download.txt";path.write_text("completed")
        def ingest():return exchange.stage_revision(self.root,path,"local","training","object1","r1",sha(path))
        self.assertEqual(ingest(),ingest())
        cycle(self.root)
        self.assertEqual(len(repository.lookup(self.root,"download.txt")["receipts"]),1)
        path.write_text("changed")
        with self.assertRaisesRegex(ValueError,"different contents"):ingest()

    def test_capacity_refusal_never_publishes_destination(self):
        actual=os.statvfs(self.base)
        from types import SimpleNamespace
        tiny=SimpleNamespace(f_frsize=4096,f_bavail=0,f_files=100,f_favail=1)
        dest=self.base/"too-small"
        with patch("recovery.os.statvfs",return_value=tiny),self.assertRaisesRegex(ValueError,"larger volume"):
            recovery.snapshot(self.root,dest)
        self.assertFalse(dest.exists())

    def test_container_and_product_ancestry(self):
        import products,zipfile
        from engine import sha
        with zipfile.ZipFile(self.src/"archive.zip","w") as z:z.writestr("folder/note.txt","hello")
        (self.src/"a.ppm").write_bytes(b"P6\n1 1\n255\nabc");self.batch()
        receipt=repository.lookup(self.root,"archive.zip")["receipts"][0]["id"]
        delivery=products.expand(self.root,receipt,"open")["delivery"];cycle(self.root)
        self.assertEqual(repository.lookup(self.root,delivery)["containers"][0]["container"],receipt)
        with contextlib.closing(db(self.root)) as c:op=c.execute("SELECT id FROM ops WHERE kind='media'").fetchone()[0]
        with self.assertRaisesRegex(ValueError,"units"):products.product(self.root,op,"terrain",[receipt],"reviewed")
        product=products.product(self.root,op,"terrain",[receipt],"reviewed","EPSG:4326","metres")
        self.assertEqual(product["source_receipts"],[receipt]);self.assertEqual(repository.lookup(self.root,receipt)["products"][0]["master"],op)

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
