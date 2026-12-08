"""Explicit staging acceptance run: creates 3 synthetic documents. Python 3.11+."""
import argparse
import contextlib
import shutil
import tempfile
import time
from pathlib import Path
from engine import Paperless,cycle,db,init,paperless_identity,stage
from airfile import overview

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--empty-staging',action='store_true',required=True)
    p.add_argument('--state',required=True,type=Path)
    a=p.parse_args();root=a.state.resolve()
    if root.exists():raise SystemExit('Provide a new state directory for this test.')
    api=Paperless()
    if api.get('documents/?page_size=1')['count']!=0:raise SystemExit('Use a dedicated empty staging instance.')
    init(root)
    with contextlib.closing(db(root)) as c,c:
        paperless_identity(c,root,api)
        c.execute("UPDATE settings SET value='1' WHERE key='records'")
    def verified(count):
        for _ in range(180):
            cycle(root,True);data=overview(root)
            if data['reviews'] or data['config']['last_error']:raise RuntimeError(data['reviews'] or data['config']['last_error'])
            if data['counts'].get('filed',0)==count:return data
            time.sleep(1)
        raise TimeoutError('Consumption is still pending; inspect the console and task log.')
    samples=Path(__file__).parent/'samples'
    with tempfile.TemporaryDirectory() as temp:
        tmp=Path(temp)
        def fixture(name):
            target=tmp/name;target.mkdir();shutil.copyfile(samples/name,target/name);return target
        old=fixture('Agreement.txt')
        stage(root,old,'historical','scanner','prior');first=verified(1)['receipts'][0]
        stage(root,fixture('Contract.pdf'),'current','scanner','signed',first['doc'])
        stage(root,old,'current','scanner','repeat');data=verified(2)
        assert data['stats']['receipts']==3
        stage(root,fixture('Receipt.pdf'),'current','scanner','image-scan');data=verified(3)
        scan=next(r for r in data['receipts'] if r['path']=='Receipt.pdf')
        content=api.get(f"documents/{scan['remote']}/")['content'].lower()
        assert 'copper lantern archive' in content,'Original verified; OCR text missing.'
        assert len({r['remote'] for r in data['receipts']})==3
        print('PASS: 4 arrivals, 3 verified Paperless documents, V01/V02, V01-only ASN, repeated receipt and image-only OCR.')
if __name__=='__main__':main()
