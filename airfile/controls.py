"""Operator actions shared by the loopback console and CLI."""
import contextlib
import json
import getpass
import os
from engine import db,event,slug
import labels
import workflows as w

def status(c):
    records=[]
    for row in c.execute('SELECT * FROM jobs ORDER BY rowid DESC LIMIT 100'):
        d=dict(row);d['params']=json.loads(d['params']);d['result']=json.loads(d['result'] or '{}');
        if d['error']:
            from diagnostics import remedy
            d['remedy']=remedy(d['kind'])
        records.append(d)
    return dict(candidates=[dict(r) for r in c.execute("SELECT * FROM candidates ORDER BY at DESC LIMIT 100")],restore_secret=bool(os.environ.get("AIRFILE_RESTORE_SECRET")),analysis=bool(os.environ.get("AIRFILE_ANALYSIS_LIBRARY")),jobs=records,blocked=[r[0] for r in c.execute('SELECT op FROM media_policy WHERE blocked=1')],holds=[dict(r) for r in c.execute('SELECT h.*,r.doc,r.hash FROM intake_holds h LEFT JOIN barcode_reviews r ON h.batch=r.batch AND h.path=r.path LIMIT 100')],labels=[dict(r) for r in c.execute('SELECT token,doc,asn,status FROM labels ORDER BY asn DESC LIMIT 60')],
        authority=c.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()[0],
        targets=[t for t in ('A','B') if os.environ.get('AIRFILE_BACKUP_'+t) or (t=='B' and os.environ.get('AIRFILE_RESTIC_REPOSITORY'))])
def act(root,p):
    action=p['action']
    with contextlib.closing(db(root)) as c,c:
        c.execute('BEGIN IMMEDIATE')
        if action=='candidate':
            import similarity
            similarity.decide(c,p);return {}
        if action=='policy':
            val=p['blocked']
            if not isinstance(val,bool) or not c.execute("SELECT 1 FROM ops WHERE id=? AND kind='media'",(p['op'],)).fetchone():raise ValueError('Invalid media policy.')
            c.execute('INSERT OR REPLACE INTO media_policy VALUES(?,?)',(p['op'],int(val)))
            if val:
                c.execute('UPDATE releases SET revoked=1 WHERE task IN (SELECT task FROM release_members WHERE op=?)',(p['op'],))
            event(c,p['op'],'policy','Client delivery '+('blocked' if val else 'allowed for approval'))
            return {}
        if action=='approve-version':
            if not c.execute('UPDATE barcode_reviews SET approved=1 WHERE batch=? AND path=? AND hash=? AND doc=? AND approved=0',(p['batch'],p['path'],p['hash'],p['doc'])).rowcount:
                raise ValueError('Scan changed or already reviewed. Refresh the held intake.')
            event(c,p['doc'],'version-approved',p['hash'])
            c.execute('DELETE FROM intake_holds WHERE batch=? AND path=?',(p['batch'],p['path']))
            return {}
        if action=='restore':
            import hmac
            secret=os.environ.get('AIRFILE_RESTORE_SECRET')
            if (os.environ.get('AIRFILE_MODE')=='production' or secret) and not (secret and hmac.compare_digest(secret,p.get('authorization',''))):
                raise ValueError('Restore authorization required. Ask the designated approver for this drill.')
        if action=='retry-intake':
            c.execute('DELETE FROM intake_holds WHERE batch=? AND path=?',(p['batch'],p['path']))
            return {}
        if action=='reserve-series':
            prefix=slug(p['key'])
            count=p['count']
            if type(count) is not int or not 1<=count<=50 or len(prefix)>75:
                raise ValueError('Choose 1–50 labels and a key up to 75 characters.')
            existing=c.execute('SELECT count FROM label_series WHERE token=?',(prefix,)).fetchone()
            if existing and existing[0]!=count:raise ValueError('Series size changed. Use its original count or a new series key.')
            c.execute('INSERT OR IGNORE INTO label_series VALUES(?,?)',(prefix,count))
            return {'docs':[labels.reserve(c,f'{prefix}.{i:03}') for i in range(1,count+1)]}
        if action=='reserve':
            doc=labels.reserve(c,p['key']);return {'doc':doc}
        if action=='void':
            if not c.execute("UPDATE labels SET status='void' WHERE doc=? AND status='reserved'",(p['doc'],)).rowcount:raise ValueError('Only unused reservations can be voided.')
            event(c,p['doc'],'void','Paper label voided.');return {}
        if action=='retire':
            import deletion
            return deletion.retire(root,c,p)
        if action=='retention-keep-forever':
            import deletion
            return deletion.designate_keep_forever(c,p)
        if action=='retention-mark-obsolete':
            import deletion
            return deletion.mark_obsolete(c,p)
        if action=='retention-unmark-obsolete':
            import deletion
            return deletion.unmark_obsolete(c,p)
        if action=='retention-removal-queue':
            import deletion
            return {'queue': deletion.removal_queue(c), 'auto_delete': False}
        if action=='retry-job':
            if not c.execute("UPDATE jobs SET status='queued',error=NULL WHERE id=? AND status='failed'",(p['id'],)).rowcount:raise ValueError('Job is not failed.')
            return {}
        if action=='link':
            from urllib.parse import urlsplit
            origin=os.environ.get('AIRFILE_DELIVERY_ORIGIN','').rstrip('/')
            if origin:
                u=urlsplit(origin)
                if u.scheme!='https' or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:raise ValueError('Use an HTTPS gateway origin without a path.')
            return {'url':origin+w.link(c,p['id'])}
        if action=='revoke':
            if not c.execute('UPDATE releases SET revoked=1 WHERE task=?',(p['id'],)).rowcount:raise ValueError('Unknown release.')
            event(c,p['id'],'revoked','Client download disabled.');return {}
        jid=w.enqueue(c,action,p)
        if action in ('deliver','restore','archive'):
            c.execute('INSERT OR IGNORE INTO decisions VALUES(?,?,?,?)',(jid,getpass.getuser(),w.now(),action))
        return {'id':jid}
