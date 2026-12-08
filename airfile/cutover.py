"""Read-only Paperless inventory and explicitly reviewed external-authority pairing."""
import argparse
import contextlib
import json
import os
import re
import subprocess
from pathlib import Path
import bamid
from engine import db,init
from paperless import FIELDS,Paperless

def inventory(api):
    fields=api.fields();rows=[]
    for area in ('documents','trash'):
        page=1
        while True:
            resp=api.get(f'{area}/?page={page}&page_size=100')
            for r in resp['results']:
                meta={f['field']:f.get('value') for f in r.get('custom_fields',[])}
                doc=meta.get(fields[FIELDS[0]]);version=meta.get(fields[FIELDS[1]])
                asn=r.get('archive_serial_number')
                if asn is not None:bamid.parse('record',bamid.checked(f'DOC-{asn:07}'))
                if doc:
                    _,number=bamid.parse('record',doc)
                    if not isinstance(version,str) or not re.fullmatch(r'V(0[1-9]|[1-9][0-9])',version):raise ValueError('Resolve incomplete family metadata at document '+str(r['id']))
                    if (version=='V01' and asn!=number) or (version!='V01' and asn is not None):raise ValueError('Resolve ASN/version mismatch at document '+str(r['id']))
                rows.append(dict(area=area,remote=r['id'],asn=asn,doc=doc,version=version))
            if not resp.get('next'):break
            page+=1
    return dict(url=api.base,fields=fields,rows=sorted(rows,key=lambda x:(x['area'],x['remote'])))
def record_codes(report):
    codes=set()
    for row in report['rows']:
        if row['asn'] is not None:codes.add(bamid.checked(f"DOC-{row['asn']:07}"))
        if row['doc']:codes.add(row['doc'])
    return sorted(codes)
def pair(root,approved,api):
    current=inventory(api)
    if current!=approved:raise ValueError('Paperless inventory changed; review a fresh report.')
    with contextlib.closing(db(root)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        bound=c.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()[0]
        if bound=='local' or os.environ.get('AIRFILE_BAMID_ID')!=bound:raise ValueError('Pair with a reconciled external bamid authority.')
        if c.execute('SELECT 1 FROM families UNION ALL SELECT 1 FROM ops UNION ALL SELECT 1 FROM labels LIMIT 1').fetchone():raise ValueError('Pair before processing local records or reserving labels.')
        codes=record_codes(current)
        for i in range(0,max(1,len(codes)),500):
            req=dict(protocol=1,authority=bound,action='coverage',codes=codes[i:i+500])
            reply=json.loads(subprocess.check_output(json.loads(os.environ['AIRFILE_BAMID_COMMAND']),input=bamid.canonical(req),timeout=30))
            if reply.get('authority')!=bound or reply.get('request_hash')!=bamid.key(req) or reply.get('missing')!=[]:raise ValueError('Authority has not accounted for all Paperless serials.')
        families={}
        for row in current['rows']:
            if row['doc']:
                versions=families.setdefault(row['doc'],{})
                if row['version'] in versions:raise ValueError('Duplicate existing document version.')
                versions[row['version']]=row['area']
        for doc,versions in families.items():
            # Families without an active root remain reserved at the issuer only.
            if versions.get('V01')!='documents':continue
            c.execute('INSERT INTO families VALUES(?,?)',(bamid.parse('record',doc)[1],doc))
            c.execute('INSERT INTO version_floor VALUES(?,?)',(doc,max(int(v[1:]) for v in versions)))
        c.execute("INSERT OR REPLACE INTO settings VALUES('paperless_identity',?)",(json.dumps([api.base,current['fields']],sort_keys=True),))
        c.execute("INSERT OR REPLACE INTO settings VALUES('cutover_inventory',?)",(bamid.key(current),))
def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='action',required=True)
    e=s.add_parser('inventory');e.add_argument('output',type=Path)
    r=s.add_parser('pair');r.add_argument('--state',type=Path,required=True);r.add_argument('--reviewed',type=Path,required=True)
    a=p.parse_args();api=Paperless()
    if a.action=='inventory':
        report=inventory(api)
        with a.output.open('x') as f:json.dump(report,f,indent=2)
        print(json.dumps({'record':record_codes(report)}))
    else:
        from recovery import gate
        with gate(a.state):
            init(a.state);pair(a.state,json.loads(a.reviewed.read_text()),api)
        print('Reviewed target paired.')
if __name__=='__main__':main()
