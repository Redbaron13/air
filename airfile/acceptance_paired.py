"""Run after test_paperless.py on its dedicated three-document staging instance."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

import bamid
import controls
import cutover
import production
from airfile import overview
from engine import db,init,stage,cycle
from paperless import Paperless
from test_live_workflows import barcode_pdf


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--dedicated-staging",action="store_true",required=True)
    p.parse_args()
    api=Paperless()
    names={doc["title"] for doc in api.get("documents/?page_size=10")["results"]}
    if names!={"Agreement.txt","Contract.pdf","Receipt.pdf"} or api.get("documents/?page_size=1")["count"]!=3:
        raise ValueError("Use the disposable target produced by test_paperless.py.")
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp);root=base/"paired";issuer=base/"issuer";ledger=base/"ledger"
        reviewed=cutover.inventory(api);inv={k:[] for k in bamid.KINDS};inv["record"]=cutover.record_codes(reviewed)
        inventory=base/"inventory.json";inventory.write_text(json.dumps(inv))
        cmd=[sys.executable,str(Path(bamid.__file__).resolve()),"--db",str(issuer)]
        ident=subprocess.check_output(cmd+["init","--inventory",str(inventory)],text=True).strip()
        subprocess.run(cmd+["attach-ledger",str(ledger)],check=True)
        os.environ.update(AIRFILE_MODE="production",AIRFILE_BAMID_COMMAND=json.dumps(cmd+["rpc"]),AIRFILE_BAMID_ID=ident,
                          AIRFILE_ISSUANCE_LEDGER=str(ledger),AIRFILE_OPERATOR_SECRET=secrets.token_urlsafe(),
                          AIRFILE_RESTORE_SECRET=secrets.token_urlsafe(),AIRFILE_BARCODE_SOURCES="scanner")
        init(root);cutover.pair(root,reviewed,api)
        with contextlib.closing(db(root)) as c,c:
            production.check(c)
            c.execute("UPDATE settings SET value='1' WHERE key='records'")
        docs=controls.act(root,{"action":"reserve-series","key":"paired","count":2})["docs"]
        asn=int(docs[1].split("-")[1]);src=base/"source";src.mkdir()
        versions=[]
        for i in (1,2):
            (src/"scan.pdf").write_bytes(barcode_pdf(asn,"production route staging version "+str(i)))
            stage(root,src,"current","scanner",f"delivery-{i}");cycle(root)
            if i==2:
                holds=overview(root)["workflows"]["holds"];assert len(holds)==1
                controls.act(root,{**holds[0],"action":"approve-version"})
            for _ in range(180):
                cycle(root);state=overview(root)
                if state["reviews"] or state["config"]["last_error"]:raise RuntimeError(state["reviews"] or state["config"]["last_error"])
                if state["counts"].get("filed")==i:break
                time.sleep(1)
            else:raise TimeoutError("Paperless did not finish.")
            latest=state["receipts"][0];remote=api.get(f"documents/{latest['remote']}/")
            versions.append({"version":latest["version"],"asn":remote["archive_serial_number"],"original_verified":latest["status"]=="filed"})
        assert versions==[{"version":"V01","asn":asn,"original_verified":True},{"version":"V02","asn":None,"original_verified":True}]
        print(json.dumps({"existing_documents":len(reviewed["rows"]),"labels":2,"scanned_second_first":True,
                          "changed_scan_held_and_approved":True,"versions":versions},indent=2))


if __name__=="__main__":main()
