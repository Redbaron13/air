"""Paperless-ngx REST v9 adapter, verified on 3.5.1. No dependencies outside Python."""
import hashlib
import json
import mimetypes
import os
import uuid
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError

FIELDS = ("AIRFILE DOCID", "AIRFILE Version", "AIRFILE Operation")
MAX_UPLOAD = 32 * 1024 * 1024

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

class Paperless:
    def __init__(self):
        self.base = os.environ.get("AIRFILE_PAPERLESS_URL", "").rstrip("/")
        self.token = os.environ.get("AIRFILE_PAPERLESS_TOKEN", "")
        url = urlsplit(self.base)
        if not self.token or not url.hostname:
            raise ValueError("Configure the staging Paperless URL and token.")
        if url.username or url.password or url.query or url.fragment:
            raise ValueError("Use the Paperless base URL without embedded credentials or query.")
        if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("127.0.0.1","localhost","::1")):
            raise ValueError("Use HTTPS or a loopback HTTP tunnel to staging.")
        self.http = build_opener(NoRedirect)

    def request(self, path, data=None, content_type=None):
        headers = {"Authorization":"Token "+self.token,"Accept":"application/json; version=9"}
        if content_type: headers["Content-Type"] = content_type
        req = Request(self.base+"/api/"+path, data=data, headers=headers)
        try:
            return self.http.open(req, timeout=30)
        except HTTPError as e:
            raise ValueError(f"Paperless HTTP {e.code} on {path.split('?')[0]}; check permissions, fields and server logs.") from e

    def get(self, path):
        with self.request(path) as response: return json.load(response)

    def fields(self):
        found = {}
        page = 1
        while True:
            response = self.get(f"custom_fields/?page={page}&page_size=100")
            for f in response["results"]:
                if f["name"] in FIELDS and f["data_type"] == "string":
                    found[f["name"]] = f["id"]
            if not response.get("next"): break
            page += 1
        missing = set(FIELDS)-found.keys()
        if missing: raise ValueError("Create staging Text fields: "+", ".join(sorted(missing)))
        return found

    def submit(self, op, blob, fields):
        if blob.stat().st_size > MAX_UPLOAD: raise ValueError("Document exceeds prototype 32 MiB upload limit.")
        boundary = uuid.uuid4().hex
        meta = dict(zip((fields[n] for n in FIELDS), (op["doc"],op["version"],op["id"])))
        parts = {"title":op["title"],"custom_fields":json.dumps(meta)}
        if op["version"] == "V01": parts["archive_serial_number"] = op["asn"]
        buf = bytearray()
        for name, value in parts.items():
            buf.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        filename = op["id"] + op["suffix"]
        mime = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        buf.extend(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{filename}"\r\nContent-Type: {mime}\r\n\r\n'.encode())
        buf.extend(blob.read_bytes())
        buf.extend(f'\r\n--{boundary}--\r\n'.encode())
        with self.request("documents/post_document/", bytes(buf), "multipart/form-data; boundary="+boundary) as r:
            return str(uuid.UUID(json.load(r)))

    def task(self, task_id):
        response = self.get("tasks/?task_id="+str(uuid.UUID(task_id)))
        rows = response if isinstance(response,list) else response["results"]
        return next((r for r in rows if str(r["task_id"]) == task_id), None)

    def verify(self, op, remote, fields):
        remote = int(remote)
        info = self.get(f"documents/{remote}/")
        actual = {f["field"]: str(f["value"]) for f in info.get("custom_fields",[])}
        expected = dict(zip((fields[n] for n in FIELDS), (op["doc"],op["version"],op["id"])))
        if any(actual.get(k)!=v for k,v in expected.items()):
            raise ValueError("Paperless metadata differs from the operation, DOCID or version.")
        expected_asn = op["asn"] if op["version"]=="V01" else None
        if info.get("archive_serial_number")!=expected_asn: raise ValueError("Paperless ASN differs from the expected family binding.")
        with self.request(f"documents/{remote}/download/?original=true") as r:
            h = hashlib.file_digest(r,"sha256").hexdigest()
        if h != op["hash"]: raise ValueError("Downloaded original differs from intake SHA-256.")
