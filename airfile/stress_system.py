"""Repeatable end-user workload using actual files. Writes only inside a fresh temp root.

Optional packages: Pillow, zxing-cpp, Playwright and a Chromium executable.
"""
import argparse
import concurrent.futures
import contextlib
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
import uuid
import zipfile

import controls
import private_opra
import recovery
import repository
import workflows
from restore_gate import install_unit_test_restore_record
from airfile import overview
from engine import cycle,db,init,sha,stage
from media_bridge import handoff
from test_live_workflows import barcode_pdf

APP=Path(__file__).resolve().parent


def exercise(base,args):
    timings={}
    counts={}
    @contextlib.contextmanager
    def measure(name):
        start=time.perf_counter()
        yield
        timings[name]=round(time.perf_counter()-start,4)
    root=base/"general";init(root)
    target=base/"drive-A";target.mkdir()
    (target/".airfile-target.json").write_text(json.dumps({"tier":"A","id":str(uuid.uuid4())}))
    os.environ.update(AIRFILE_BACKUP_A=str(target),AIRFILE_RESTORE_SECRET=uuid.uuid4().hex,
                      AIRFILE_BARCODE_SOURCES="scanner",AIRFILE_ANALYSIS_LIBRARY=str(base/"analysis"))
    source=base/"snapshot";source.mkdir()
    for i in range(args.count):
        (source/f"entry-{i:05}.txt").write_text(f"batch content {i%max(1,args.count//4)}\n")
    (source/"zero.dat").touch()
    (source/"café").mkdir()
    shutil.copyfile(args.document,source/"café"/"overview.pdf")
    (source/"nested").mkdir()
    shutil.copyfile(args.document,source/"nested"/"overview.pdf")
    with (source/"large.bin").open("wb") as f:
        for _ in range(args.mib):f.write(bytes(range(256))*4096)
    counts["input_files"]=len(list(p for p in source.rglob("*") if p.is_file()))
    counts["input_bytes"]=sum(p.stat().st_size for p in source.rglob("*") if p.is_file())
    with measure("stage"):stage(root,source,"historical","archive-restricted","snapshot")
    with contextlib.closing(db(root)) as c,c:
        c.execute("UPDATE settings SET value='1' WHERE key IN ('render_auto','archive_auto','backup_auto')")
    with measure("ingest"):cycle(root,True)
    def receipts():
        with contextlib.closing(db(root)) as c:
            return c.execute("SELECT count(*), count(DISTINCT hash) FROM receipts").fetchone()[:]
    first=receipts()
    assert first[0]==counts["input_files"] and first[1]==max(1,args.count//4)+3
    counts["unique"]=first[1]
    with measure("replay"):cycle(root,True)
    assert first==receipts()
    counts["replay_added"]=receipts()[0]-first[0]
    with measure("reservations"):
        def reserve(i):
            return controls.act(root,dict(action="reserve",key="slot-"+str(i%40)))["doc"]
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            docs=list(pool.map(reserve,range(480)))
    assert len(set(docs))==40 and all(d==docs[i%40] for i,d in enumerate(docs))
    counts.update(reservation_calls=480,unique_reservations=40,threads=8)
    with measure("barcode_decode"):
        scans=base/"scans";scans.mkdir();asn=int(docs[1].split("-")[1])
        for i in (1,2):
            (scans/"scan.pdf").write_bytes(barcode_pdf(asn,f"revision {i}"))
            stage(root,scans,"current","scanner","scan-"+str(i));cycle(root)
        assert {r["version"] for r in repository.lookup(root,docs[1])["receipts"]}=={"V01","V02"}
    # The private fixture is kept off the general intake by filesystem boundary.
    with measure("private_receipts"):
        priv=base/"private";private_source=base/"production";private_source.mkdir()
        shutil.copyfile(args.document,private_source/"response.pdf")
        with contextlib.closing(private_opra.connect(priv)) as c:
            for i in (1,2):
                q=private_opra.request(c,"request-"+str(i),"Fixture Agency "+str(i))
                assert private_opra.receive(c,priv,q,"delivery",private_source,"Sender "+str(i))==1
                assert private_opra.receive(c,priv,q,"delivery",private_source,"Sender "+str(i))==0
            oprs=[row[0] for row in c.execute("SELECT opr FROM records ORDER BY opr")]
            assert len(oprs)==2 and c.execute("SELECT count(*) FROM content").fetchone()[0]==1
            for record in oprs:
                assert len(private_opra.verify(c,priv,record)["receipts"])==1
                assert not repository.lookup(root,record)["receipts"]
        private_set=base/"private-set";private_pin=recovery.snapshot(priv,private_set)
        recovered=base/"private-recovered";recovery.restore(private_set,recovered,private_pin)
        with contextlib.closing(__import__("sqlite3").connect(recovered/"opra.sqlite")) as c:
            c.row_factory=__import__("sqlite3").Row
            for record in oprs:
                assert len(private_opra.verify(c,recovered,record)["receipts"])==1
    media=base/"media";media.mkdir()
    shutil.copyfile(args.image,media/("photo"+args.image.suffix.lower()))
    subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-f","lavfi","-i","testsrc2=size=640x360:rate=24","-t","6","-c:v","libx264","-threads","2",str(media/"movie.mp4")],check=True)
    (media/"bad.jpg").write_bytes(b"Not an image")
    stage(root,media,"current","finished-masters","masters");cycle(root)
    def drain():
        while workflows.run_one(root):pass
    def jobs(kind):
        return [j for j in overview(root)["workflows"]["jobs"] if j["kind"]==kind]
    with measure("archive_and_render"):drain()
    cycle(root)
    with measure("protect"):drain()
    renders=[j for j in jobs("render") if j["status"]=="complete"]
    assert len(renders)==2 and len([j for j in jobs("render") if j["status"]=="failed"])==1
    still=next(j for j in renders if j["result"]["name"].endswith(".jpg"))
    with measure("air_handoff"):
        handoff(root,still["params"]["op"])
        subprocess.run([sys.executable,"-m","pipeline.air","--library",str(base/"analysis"),"prep","scan"],cwd=APP.parent,check=True,stdout=subprocess.DEVNULL)
        assert handoff(root,still["params"]["op"])["temp_id"]
    video=next(j for j in renders if j["result"]["name"].endswith(".mp4"))
    with measure("interval_frames"):
        jf=controls.act(root,dict(action="frames",render=video["id"]))["id"];drain()
        with contextlib.closing(db(root)) as c:
            intervals=workflows.finished(c,jf,"frames")
            assert len(intervals["frames"])==5 and all(f["time_base"] for f in intervals["frames"])
    def act(action,**params):return controls.act(root,dict(action=action,**params))
    with measure("delivery"):
        job=act("deliver",job="BAM-TEST",items=[{"id":x["id"],"hash":x["result"]["hash"]} for x in renders])["id"];drain()
        signed=act("link",id=job)["url"]
        with contextlib.closing(db(root)) as c:
            path=workflows.download(root,c,*signed.split("/")[2:])
            with zipfile.ZipFile(path) as z:
                import hashlib
                for item in json.loads(z.read("delivery.json"))["items"]:
                    assert hashlib.sha256(z.read(item["name"])).hexdigest()==item["sha256"]
        act("revoke",id=job)
        with contextlib.closing(db(root)) as c:
            try:workflows.download(root,c,*signed.split("/")[2:])
            except ValueError:pass
            else:raise AssertionError("Revoked link remained usable")
    protected=jobs("protect")[0]
    restore_args=dict(backup=protected["id"],hash=protected["result"]["hash"],approve=True,drill="stress")
    try:act("restore",**restore_args)
    except ValueError as exc:assert "authorization" in str(exc)
    else:raise AssertionError("Unauthorized restore")
    with measure("restore"):
        job=act("restore",authorization=os.environ["AIRFILE_RESTORE_SECRET"],**restore_args)["id"];drain()
        files=workflows.output(root,job)/"files"
        assert recovery.inventory(files)==recovery.inventory(source)
        counts["restored_files"]=len(recovery.inventory(files))
        from evidence import coverage
        with contextlib.closing(db(root)) as c:batch=c.execute("SELECT id FROM batches WHERE delivery='snapshot'").fetchone()[0]
        assert coverage(root,batch,source)["covered"]
        (source/"new-after-seal.dat").touch()
        assert not coverage(root,batch,source)["covered"]
    with measure("state_snapshot"):
        snap=base/"recovery-set";pin=recovery.snapshot(root,snap)
    with measure("state_restore"):
        restored=base/"roll-back";counts["snapshot_files"]=recovery.restore(snap,restored,pin)
        assert (restored/recovery.MARKER).exists()
    with measure("browser"):
        browser_checks=http_smoke_trial(root) if getattr(args,"skip_browser",False) else browser_trial(root)
    return {"counts":counts,"seconds":timings,"browser":browser_checks,"host":{"system":platform.system(),"architecture":platform.machine(),"python":platform.python_version()},
            "large_file_mib":args.mib,"fixtures":{"existing_document_bytes":args.document.stat().st_size,"existing_image_bytes":args.image.stat().st_size,"generated_video":"640x360 H.264, 24 fps, 6 s"},
            "checks":["two versioned scans","private dedup across two requests","private snapshot restore","two successful renders and one isolated decode failure","AIR media handoff and ID lookup","approved ZIP member hashes","revocation","unauthorized restore rejected","exact source inventory restored","general snapshot restored locked"]}


def http_smoke_trial(root):
    import re
    from urllib.request import Request
    with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    url=f"http://127.0.0.1:{port}"
    server=subprocess.Popen([sys.executable,str(APP/"airfile.py"),"--state",str(root),"serve","--port",str(port)],stdout=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with urlopen(url+"/api/status",timeout=1) as resp:
                    if resp.status==200:break
            except OSError:time.sleep(.05)
        with urlopen(url+"/",timeout=5) as resp:
            html=resp.read().decode("utf-8")
            m=re.search(r"const token='([^']+)'",html)
            assert m,"session token missing"
            token=m.group(1)
        def post(path,payload):
            req=Request(url+path,data=json.dumps(payload).encode("utf-8"),headers={"Content-Type":"application/json","X-Airfile-Session":token},method="POST")
            with urlopen(req,timeout=10) as r:return json.loads(r.read().decode("utf-8"))
        with urlopen(url+"/api/status",timeout=5) as resp:
            status_data=json.loads(resp.read().decode("utf-8"))
            assert status_data["stats"]["receipts"]>0,status_data
        code_data=post("/api/code",{"online":False})
        assert code_data["changed"]==[],code_data
        lookup=post("/api/lookup",{"query":"café/overview.pdf"})
        assert lookup["receipts"],lookup
        ver=post("/api/verify",{"receipt":lookup["receipts"][0]["id"]})
        assert ver["match"] is True,ver
        res=post("/api/workflow",{"action":"reserve-series","key":"http-smoke-sheet","count":3})
        assert len(res["docs"])==3,res
        return ["http api status","release checksums","full-index lookup","object sha256 verify","reserve three labels (http)","no browser (headless smoke)"]
    finally:server.terminate();server.wait(timeout=8)


def browser_trial(root):
    from playwright.sync_api import sync_playwright
    with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
    url=f"http://127.0.0.1:{port}"
    server=subprocess.Popen([sys.executable,str(APP/"airfile.py"),"--state",str(root),"serve","--port",str(port)],stdout=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with urlopen(url+"/api/status",timeout=1):break
            except OSError:time.sleep(.05)
        with sync_playwright() as p:
            browser=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or shutil.which("chromium") or None,args=["--no-sandbox"])
            page=browser.new_page(viewport={"width":1280,"height":850})
            errors=[];page.on("pageerror",lambda error:errors.append(str(error)))
            page.goto(url);page.get_by_role("button",name="Repository",exact=True).click()
            page.locator("#revision").get_by_text("release files match",exact=False).wait_for()
            page.locator("#lookup-term").fill("café/overview.pdf");page.get_by_role("button",name="Look up").click()
            page.get_by_role("button",name="Verify SHA-256").click()
            page.get_by_text("Verified ·",exact=False).wait_for()
            page.get_by_role("button",name="Workflow desk").click()
            page.locator("#reservation").fill("browser-sheet");page.locator("#label-count").fill("3")
            page.get_by_role("button",name="Reserve ASN").click()
            page.get_by_text("3 label reservations available",exact=False).wait_for()
            page.set_viewport_size({"width":390,"height":844})
            page.get_by_role("button",name="Intake",exact=True).click()
            assert page.locator("html").evaluate("(e)=>e.scrollWidth<=window.innerWidth")
            assert not errors,errors
            browser.close()
            return ["full-index search","object verification","release checksums","reserve three labels","mobile intake width","no browser exceptions"]
    finally:server.terminate();server.wait(timeout=8)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--document",type=Path,required=True);p.add_argument("--image",type=Path,required=True)
    p.add_argument("--count",type=int,default=1200);p.add_argument("--mib",type=int,default=64)
    p.add_argument("--skip-browser",action="store_true")
    args=p.parse_args()
    if args.count<4 or args.mib<1:p.error("Use at least four small files and one MiB.")
    for k in list(os.environ):
        if k.startswith("AIRFILE_"):del os.environ[k]
    install_unit_test_restore_record()
    with tempfile.TemporaryDirectory() as d:print(json.dumps(exercise(Path(d),args),indent=2))
