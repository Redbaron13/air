"""Loopback service for a TLS proxy. Exposes only signed, read-only delivery ZIPs."""
import argparse
import http.client
import re
import shutil
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
def serve(port,console_port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if not re.fullmatch(r'/delivery/[a-f0-9]{64}/[0-9]{1,12}/[a-f0-9]{64}',self.path):return self.send_error(404)
            upstream=http.client.HTTPConnection('127.0.0.1',console_port,timeout=120)
            try:
                upstream.request('GET',self.path);r=upstream.getresponse()
                if r.status!=200:return self.send_error(403 if r.status<500 else 502)
                self.send_response(200)
                for field in ('Content-Type','Content-Length','Content-Disposition','Cache-Control'):
                    if r.getheader(field):self.send_header(field,r.getheader(field))
                self.end_headers();shutil.copyfileobj(r,self.wfile,1024*1024)
            except (OSError,http.client.HTTPException):self.close_connection=True
            finally:upstream.close()
    with ThreadingHTTPServer(('127.0.0.1',port),Handler) as server:server.serve_forever()
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8777);p.add_argument('--console-port',type=int,default=8765)
    a=p.parse_args();serve(a.port,a.console_port)
