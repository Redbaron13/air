"""Reserved paper serials, printable Code 39, and scan correlation."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from bamid import issue,parse

SCHEMA="""CREATE TABLE IF NOT EXISTS labels(token TEXT PRIMARY KEY,asn INTEGER UNIQUE,doc TEXT UNIQUE,status TEXT,first_hash TEXT);
CREATE TABLE IF NOT EXISTS label_series(token TEXT PRIMARY KEY,count INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS scan_cache(hash TEXT PRIMARY KEY,result TEXT NOT NULL);"""
PATTERNS=dict(zip('0123456789ASN*',('bsbSBsBsb','BsbSbsbsB','bsBSbsbsB','BsBSbsbsb','bsbSBsbsB','BsbSBsbsb','bsBSBsbsb','bsbSbsBsB','BsbSbsBsb','bsBSbsBsb','BsbsbSbsB','bsBsbsBSb','bsbsBsbSB','bSbsBsBsb')))
def serial(text):
    if not re.fullmatch(r'ASN[0-9]{1,7}',text) or int(text[3:])==0:raise ValueError('Expected ASN followed by 1–7 digits.')
    return int(text[3:])
def _production_inventory(c):
    """Production serials are pre-reserved only after Paperless ASNs are inventoried."""
    if os.environ.get('AIRFILE_MODE')!='production':return
    row=c.execute("SELECT value FROM settings WHERE key='cutover_inventory'").fetchone()
    if not row or not str(row[0]).strip():
        raise ValueError('Inventory existing Paperless ASNs before pre-reserving serials. Production cutover stays inactive until that inventory is paired.')
def reserve(c,request):
    if not re.fullmatch('[a-zA-Z0-9_.-]{1,80}',request):raise ValueError('Enter a stable reservation key.')
    row=c.execute('SELECT doc FROM labels WHERE token=?',(request,)).fetchone()
    if row:return row[0]
    _production_inventory(c)
    doc=issue(c,'record','barcode',request)
    _,asn=parse('record',doc)
    c.execute("INSERT INTO labels VALUES(?,?,?,'reserved',NULL)",(request,asn,doc))
    return doc
def label_svg(asn):
    value=f'ASN{asn:07}';x=16;bars=[]
    for char in '*'+value+'*':
        for part in PATTERNS[char]:
            width=3 if part.isupper() else 1
            if part.lower()=='b':bars.append(f'<rect x="{x}" y="4" width="{width}" height="31"/>')
            x+=width
        x+=1
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="78mm" height="20mm" viewBox="0 0 {x+16} 50"><rect width="100%" height="100%" fill="white"/>'+''.join(bars)+f'<text x="{(x+16)//2}" y="47" text-anchor="middle" font-family="monospace" font-size="9">{value}</text></svg>'
def scan_file(path):
    from PIL import Image
    import zxingcpp
    max_pages=int(os.environ.get('AIRFILE_SCAN_MAX_PAGES','100'))
    if not 1<=max_pages<=500:raise ValueError('Choose a scan page budget between 1 and 500.')
    codes=set()
    def decode(im):
        for code in zxingcpp.read_barcodes(im):
            if code.text.startswith('ASN'):codes.add(serial(code.text))
    with tempfile.TemporaryDirectory() as td:
        if path.suffix.lower()=='.pdf':
            info=subprocess.check_output(['pdfinfo',str(path)],timeout=15,env={**os.environ,'LC_ALL':'C'},text=True)
            pages=re.search(r'^Pages:\s+(\d+)',info,re.M)
            if not pages or not 1<=int(pages[1])<=max_pages:raise ValueError('PDF exceeds scan page budget or has an unreadable page count. Split and review it.')
            out=Path(td)/'page'
            for n in range(1,int(pages[1])+1):
                subprocess.run(['pdftoppm','-f',str(n),'-l',str(n),'-singlefile','-scale-to','2400','-gray',str(path),str(out)],check=True,stderr=subprocess.PIPE,timeout=30)
                with Image.open(out.with_suffix('.pgm')) as im:decode(im)
        else:
            with Image.open(path) as im:
                count=getattr(im,'n_frames',1)
                if count>max_pages:raise ValueError('Image sequence exceeds scan page budget.')
                for n in range(count):
                    im.seek(n);decode(im)
    return sorted(codes)
def resolve(c,source,entry,path,explicit):
    requested=serial(explicit) if explicit else None
    watched={x.strip() for x in os.environ.get('AIRFILE_BARCODE_SOURCES','').split(',') if x.strip()}
    scanned=source in watched and path.suffix.lower() in {'.pdf','.png','.jpg','.jpeg','.tif','.tiff'}
    if scanned:
        cached=c.execute('SELECT result FROM scan_cache WHERE hash=?',(entry['hash'],)).fetchone()
        if cached:codes=json.loads(cached[0])
        else:
            proc=subprocess.run([os.environ.get('AIRFILE_BARCODE_PYTHON',sys.executable),str(Path(__file__).resolve()),str(path)],capture_output=True,timeout=150)
            if proc.returncode:
                detail=proc.stderr.decode(errors='replace').strip().splitlines()
                raise ValueError('Barcode scan failed. Check Poppler, zxing-cpp and page budget. '+(detail[-1][:240] if detail else ''))
            codes=json.loads(proc.stdout)
            c.execute('INSERT OR IGNORE INTO scan_cache VALUES(?,?)',(entry['hash'],json.dumps(codes)))
        if len(codes)>1 or (codes and requested and requested!=codes[0]):raise ValueError('Conflicting ASNs. Separate documents or correct the supplied barcode.')
        if requested and not codes:raise ValueError('Expected a reserved barcode, but none was readable. Rescan before filing.')
        requested=codes[0] if codes else requested
    if not requested:return None
    row=c.execute('SELECT doc,status FROM labels WHERE asn=?',(requested,)).fetchone()
    if row:
        if row[1]=='void':raise ValueError('Voided ASN requires operator review.')
        return row[0]
    existing=c.execute('SELECT doc FROM families WHERE asn=?',(requested,)).fetchone()
    if existing:return existing[0]
    raise ValueError('Unreserved ASN; reconcile the label before intake.')
if __name__=='__main__':print(json.dumps(scan_file(Path(sys.argv[1]))))
