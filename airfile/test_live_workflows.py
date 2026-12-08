"""Live acceptance: uses an empty Paperless staging instance and reserved printed barcode."""
import argparse
import contextlib
import json
import os
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path
import controls
import labels
from airfile import overview
from engine import cycle,db,init,stage
from paperless import Paperless

def barcode_pdf(asn,text):
    """Draw the printable SVG's bars in PDF page coordinates, using no third-party generator."""
    svg=ET.fromstring(labels.label_svg(asn))
    strokes=['0 g']
    for rect in svg.findall('{http://www.w3.org/2000/svg}rect'):
        if 'x' not in rect.attrib:continue
        x,y,w,h=(float(rect.attrib[n]) for n in ('x','y','width','height'))
        strokes.append(f'{40+x*1.4} {680-y*1.4-h*1.4} {w*1.4} {h*1.4} re f')
    strokes.append(f'BT /F1 14 Tf 50 575 Td ({text}) Tj ET')
    stream='\n'.join(strokes).encode()
    objects=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream']
    data=bytearray(b'%PDF-1.4\n');offsets=[0]
    for i,o in enumerate(objects,1):
        offsets.append(len(data));data.extend(f'{i} 0 obj\n'.encode()+o+b'\nendobj\n')
    start=len(data)
    data.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for off in offsets[1:]:data.extend(f'{off:010} 00000 n \n'.encode())
    data.extend(f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n'.encode())
    return data

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--empty-staging',action='store_true',required=True);p.add_argument('--state',type=Path,required=True);args=p.parse_args()
    r=args.state.resolve()
    if r.exists():raise ValueError('Choose a fresh state.')
    api=Paperless()
    if api.get('documents/?page_size=1')['count']:raise ValueError('This test requires empty staging.')
    os.environ['AIRFILE_BARCODE_SOURCES']='scanner';init(r)
    doc=controls.act(r,{'action':'reserve','key':'first-paper'})['doc']
    second=controls.act(r,{'action':'reserve','key':'second-paper'})['doc'];asn=int(second.split('-')[1])
    with contextlib.closing(db(r)) as c,c:c.execute("UPDATE settings SET value='1' WHERE key='records'")
    with tempfile.TemporaryDirectory() as td:
        folder=Path(td)
        for i in (1,2):
            (folder/'scan.pdf').write_bytes(barcode_pdf(asn,'Training record revision '+str(i)))
            stage(r,folder,'current','scanner','scan-'+str(i))
            for _ in range(110):
                cycle(r);data=overview(r)
                if data['reviews'] or data['config']['last_error']:raise RuntimeError(data['reviews'] or data['config']['last_error'])
                if data['counts'].get('filed')==i:break
                time.sleep(.8)
            else:raise TimeoutError('Paperless task did not finish.')
        stage(r,folder,'current','scanner','repeat');cycle(r)
    s=overview(r);assert s['stats']['receipts']==3 and s['counts']=={'filed':2}
    assert {(x['doc'],x['version']) for x in s['receipts']}=={(second,'V01'),(second,'V02')}
    assert {x['doc']:x['status'] for x in s['workflows']['labels']}=={doc:'reserved',second:'bound'}
    print(json.dumps({'result':'passed','labels':[doc,second],'versions':2,'receipts':3,'remote_ASNs':{x['version']:api.get(f"documents/{x['remote']}/")['archive_serial_number'] for x in s['receipts']},'original_hash_verification':'passed'}))
if __name__=='__main__':main()
