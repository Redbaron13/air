"""Exercise the real restic CLI on a newly initialized encrypted local repository."""
import contextlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import controls
from engine import init,db,stage,cycle
from workflows import finished,run_one,output


@unittest.skipUnless(shutil.which("restic"),"install restic to exercise encrypted repository")
class ColdTest(unittest.TestCase):
    def test_ordinary_restore_and_wrong_repository(self):
        with tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{},clear=False):
            base=Path(tmp);root=base/"state";cold=base/"restic";key=base/"key"
            for k in list(os.environ):
                if k.startswith("AIRFILE_") or k.startswith("RESTIC_"):del os.environ[k]
            key.write_text(secrets.token_hex(32));key.chmod(0o600)
            os.environ.update(AIRFILE_RESTIC_REPOSITORY=str(cold),RESTIC_REPOSITORY=str(cold),RESTIC_PASSWORD_FILE=str(key),RESTIC_CACHE_DIR=str(base/"cache"))
            subprocess.run(["restic","init"],check=True,stdout=subprocess.DEVNULL)
            os.environ["AIRFILE_RESTIC_ID"]=json.loads(subprocess.check_output(["restic","cat","config"]))["id"]
            init(root);src=base/"source";src.mkdir();(src/"file.txt").write_text("Independent restore fixture")
            stage(root,src,"current","ordinary","one");cycle(root)
            with contextlib.closing(db(root)) as c:b=c.execute("SELECT id FROM batches").fetchone()[0]
            def complete(action,**kw):
                j=controls.act(root,{"action":action,**kw})["id"];run_one(root)
                with contextlib.closing(db(root)) as c:return j,finished(c,j,action)
            arc,_=complete("archive",batch=b,**{"class":"ordinary"})
            copy,proof=complete("protect",archive=arc,tier="B");self.assertEqual(len(proof["snapshot"]),64)
            j,_=complete("restore",backup=copy,hash=proof["hash"],approve=True,drill="verify")
            self.assertEqual((output(root,j)/"files/file.txt").read_bytes(),(src/"file.txt").read_bytes())
            os.environ["AIRFILE_RESTIC_ID"]="0"*64
            with self.assertRaisesRegex(ValueError,"Wrong restic"):controls.act(root,dict(action="protect",archive=arc,tier="B"))

try:
    from restore_gate import install_unit_test_restore_record
except ImportError:
    from airfile.restore_gate import install_unit_test_restore_record
install_unit_test_restore_record()
