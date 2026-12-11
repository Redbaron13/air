"""Operator-only OPRA console. Shares neither cookies, database nor routes with the main UI."""
import base64
from datetime import datetime
from zoneinfo import ZoneInfo
import contextlib
import hmac
import html
import os
import secrets
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import parse_qs,urlparse,quote

def serve_private(root,port):
    from private_opra import connect,request,sweep,track,verify
    secret=os.environ.get('AIRFILE_OPRA_SECRET')
    if not secret:raise ValueError('Set a separate AIRFILE_OPRA_SECRET before starting the private console.')
    auth='Basic '+base64.b64encode(('operator:'+secret).encode()).decode()
    csrf=secrets.token_urlsafe(24);wake=threading.Event();stop=threading.Event()
    def worker():
        with contextlib.closing(connect(root)) as c:
            while not stop.is_set():
                wake.clear();sweep(c,root);wake.wait(5)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def permit(self):
            from runtime import allowed_hosts
            if self.headers.get('Host') not in allowed_hosts(port):
                self.send_error(403);return False
            if hmac.compare_digest(auth,self.headers.get('Authorization','')):return True
            self.send_response(401);self.send_header('WWW-Authenticate','Basic realm="AIRFILE private OPRA"');self.end_headers();return False
        def do_GET(self):
            if not self.permit():return
            query=urlparse(self.path)
            if query.path!='/':return self.send_error(404)
            esc=lambda x:html.escape(str(x),quote=True)
            proof=None
            chosen=parse_qs(query.query).get('request',[''])[0]
            with contextlib.closing(connect(root)) as c:
                record=parse_qs(query.query).get('verify',[''])[0]
                if record:
                    try:proof=verify(c,root,record)
                    except ValueError as exc:proof={'error':str(exc)}
                requests=c.execute("""SELECT q.orq,q.agency,q.ref,count(r.id) n,t.due,t.closed FROM requests q LEFT JOIN tracking t ON t.orq=q.orq LEFT JOIN receipts r ON q.orq=r.orq GROUP BY q.orq ORDER BY q.orq DESC LIMIT 200""").fetchall()
                rows=c.execute('SELECT path,delivery,opr,received FROM receipts WHERE orq=? ORDER BY rowid DESC LIMIT 200',(chosen,)).fetchall()
                history=c.execute("SELECT at,due,closed,note FROM tracking_history WHERE orq=? ORDER BY id DESC LIMIT 100",(chosen,)).fetchall()
                tracking=c.execute('SELECT due,closed FROM tracking WHERE orq=?',(chosen,)).fetchone()
                errors=c.execute('SELECT orq,delivery,note FROM errors ORDER BY rowid DESC LIMIT 20').fetchall()
            today=datetime.now(ZoneInfo("America/New_York")).date().isoformat()
            def request_row(r):
                state='Closed' if r[5] else 'Partial' if r[3] else 'Open'
                due=('Overdue · ' if r[4] and r[4]<today and not r[5] else '')+(r[4] or '—')
                return f'<tr><td><a href="/?request={quote(r[0])}">{esc(r[0])}</a></td><td>{esc(r[1])}</td><td>{esc(r[2])}</td><td>{r[3]}</td><td>{state}</td><td>{due}</td></tr>'
            requests_html=''.join(request_row(r) for r in requests)
            table=lambda arr:''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in arr)
            text=f"""<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Private OPRA register</title><style>
            *{{box-sizing:border-box}}body{{margin:0;color:#183533;background:#f4f7f5;font:16px/1.45 system-ui}}header{{background:#173337;color:white;padding:17px 5%;font-weight:750}}main{{max-width:1100px;margin:32px auto;padding:0 20px}}section{{background:white;border:1px solid #cadbd2;padding:18px;margin:15px 0;border-radius:8px;overflow:auto}}h1,h2{{margin:0 0 12px}}table{{width:100%;border-collapse:collapse}}td,th{{text-align:left;padding:8px;border-bottom:1px solid #ddd}}button,input{{padding:8px;margin:3px}}a{{color:#086553}}small{{color:#546966}}form{{display:flex;gap:8px;align-items:end;flex-wrap:wrap}}label,input{{display:block}}</style>
            <header>AIRFILE / PRIVATE RECORDS</header><main><h1>OPRA request register</h1><section><h2>Register a request</h2>
            <form method="post"><input type="hidden" name="csrf" value="{csrf}"><label>Request key<input required name="ref" maxlength="80"></label><label>Agency<input required name="agency" maxlength="200"></label><button>Register request</button></form></section>
            <section><h2>Requests</h2><table><tr><th>Request</th><th>Agency</th><th>Key</th><th>Arrivals</th><th>Status</th><th>Due</th></tr>{requests_html}</table></section>"""
            if chosen:text+=f'<section><h2>{esc(chosen)}</h2><small>Closed production folder: intake/{esc(chosen)}/&lt;delivery&gt;.ready</small><table><tr><th>File</th><th>Production</th><th>Record</th><th>Received</th></tr>{table(rows)}</table></section>'
            if chosen and any(r[0]==chosen for r in requests):
                due=tracking[0] if tracking and tracking[0] else ''
                checked='checked' if tracking and tracking[1] else ''
                text+=f'<section><h2>Request tracking</h2><form method="post"><input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="orq" value="{esc(chosen)}"><label>Confirmed due date<input type="date" name="due" value="{esc(due)}"></label><label>Closed<input type="checkbox" name="closed" {checked}></label><label>Extension or decision reason<input name="note" maxlength="350"></label><button>Save tracking</button></form></section>'
            if chosen and history:text+='<section><h2>Tracking history</h2><table><tr><th>Recorded</th><th>Due</th><th>Closed</th><th>Reason</th></tr>'+table(history)+'</table></section>'
            if chosen and rows:
                text+='<section><h2>Verify private bytes</h2><form><input type="hidden" name="request" value="'+esc(chosen)+'"><label>Record ID<input required name="verify" placeholder="OPR-…"></label><button>Verify record</button></form></section>'
            if proof:
                import json
                text+='<section><h2>Verification result</h2><pre style="white-space:pre-wrap">'+esc(json.dumps(proof,indent=2))+'</pre></section>'
            if errors:text+='<section><h2>Needs review</h2><table>'+table(errors)+'</table></section>'
            data=(text+'</main></html>').encode()
            self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
        def do_POST(self):
            if not self.permit():return
            if self.path!='/':return self.send_error(404)
            try:
                size=int(self.headers.get('Content-Length',0))
                if not 0<size<=4096:raise ValueError('Invalid form size.')
                p=parse_qs(self.rfile.read(size).decode())
                if not hmac.compare_digest(csrf,p['csrf'][0]):return self.send_error(403)
                with contextlib.closing(connect(root)) as c:
                    if 'orq' in p:
                        orq=p['orq'][0]
                        track(c,orq,p.get('due',[''])[0],'closed' in p,p.get('note',[None])[0])
                    else:orq=request(c,p['ref'][0],p['agency'][0])
                (root/'intake'/orq).mkdir(mode=0o700,exist_ok=True)
                wake.set();self.send_response(303);self.send_header('Location','/?request='+quote(orq));self.end_headers()
            except (KeyError,ValueError) as e:self.send_error(400,str(e))
    from runtime import bind_host
    server=ThreadingHTTPServer((bind_host(),port),Handler)
    t=threading.Thread(target=worker,daemon=True);t.start()
    try:server.serve_forever()
    finally:stop.set();wake.set();server.server_close();t.join(2)
