"""Object storage selection for local disk, S3-compatible buckets (including Cloudflare R2), and GCS.

R2 uses the S3-compatible adapter with a custom endpoint. When ``boto3`` is
installed it is used with SigV4; otherwise a pure-Python AWS SigV4 HTTPS
client handles ``put_object``, ``get_object``, ``head_object``, and
``list_objects_v2`` using only the Python standard library.
"""
from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class StorageSelection:
    provider: str
    bucket: str | None
    endpoint: str | None
    root: str | None
    access_key: str | None = None
    secret_key: str | None = None
    token: str | None = None
    region: str = "auto"

    @property
    def configured(self) -> bool:
        if self.provider == "filesystem":
            return bool(self.root)
        if self.provider == "s3":
            return bool(self.bucket and self.access_key and self.secret_key)
        if self.provider == "gcs":
            return bool(self.bucket)
        return False


def _environ(environ):
    return os.environ if environ is None else environ


def _first(env, *names):
    for name in names:
        value = env.get(name)
        if value:
            return value
    return None


def select_storage(environ=None) -> StorageSelection:
    env = _environ(environ)
    provider = (env.get("AIR_STORAGE_PROVIDER") or "").strip().lower()
    if provider in {"", "auto"}:
        if _first(env, "S3_BUCKET", "R2_BUCKET"):
            provider = "s3"
        elif env.get("GCS_BUCKET"):
            provider = "gcs"
        else:
            provider = "filesystem"
    if provider == "filesystem":
        return StorageSelection("filesystem", None, None, env.get("AIR_STORAGE_ROOT") or None)
    if provider == "s3":
        region = _first(env, "S3_REGION", "R2_REGION", "AWS_REGION") or "auto"
        return StorageSelection(
            "s3",
            _first(env, "S3_BUCKET", "R2_BUCKET"),
            _first(env, "S3_ENDPOINT", "R2_ENDPOINT"),
            None,
            _first(env, "S3_ACCESS_KEY_ID", "R2_ACCESS_KEY_ID"),
            _first(env, "S3_SECRET_ACCESS_KEY", "R2_SECRET_ACCESS_KEY"),
            region=region,
        )
    if provider == "gcs":
        token = _resolve_gcs_token(env)
        return StorageSelection("gcs", env.get("GCS_BUCKET") or None, None, None, token=token)
    raise ValueError("AIR_STORAGE_PROVIDER must be filesystem, s3, or gcs.")


def _resolve_gcs_token(env) -> str | None:
    direct = _first(env, "GCS_BEARER_TOKEN", "CLOUDSDK_AUTH_ACCESS_TOKEN")
    if direct:
        return direct
    token_file = env.get("CLOUDSDK_AUTH_ACCESS_TOKEN_FILE")
    if token_file and Path(token_file).is_file():
        return Path(token_file).read_text(encoding="utf-8").strip() or None
    return None


class FilesystemStorage:
    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        if not key or key.startswith("/") or ".." in key.split("/"):
            raise ValueError("Object key must stay inside the storage root.")
        path = (self.root / key).resolve()
        if not path.is_relative_to(self.root.resolve()):
            raise ValueError("Object key must stay inside the storage root.")
        return path

    def put_bytes(self, key: str, data: bytes) -> dict:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        return {"etag": digest, "sha256": digest, "byte_size": len(data)}

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def head_object(self, key: str) -> dict:
        path = self._path(key)
        if not path.is_file():
            raise FileNotFoundError(key)
        data = path.read_bytes()
        return {
            "etag": hashlib.sha256(data).hexdigest(),
            "content_length": len(data),
        }

    def list_keys(self, prefix: str = "") -> list[str]:
        base = self.root.resolve()
        if not base.exists():
            return []
        keys = []
        for item in sorted(base.rglob("*")):
            if item.is_file():
                rel = item.relative_to(base).as_posix()
                if rel.startswith(prefix):
                    keys.append(rel)
        return keys


def _sigv4_sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_key(secret: str, datestamp: str, region: str, service: str) -> bytes:
    k_date = _sigv4_sign(("AWS4" + secret).encode("utf-8"), datestamp)
    k_region = _sigv4_sign(k_date, region)
    k_service = _sigv4_sign(k_region, service)
    return _sigv4_sign(k_service, "aws4_request")


class PurePythonS3Client:
    """Minimal SigV4 S3/R2 HTTP client using Python stdlib only."""

    def __init__(
        self,
        *,
        endpoint_url: str | None,
        aws_access_key_id: str,
        aws_secret_access_key: str,
        region_name: str = "auto",
        timeout: float = 30.0,
    ):
        if not endpoint_url:
            raise ValueError("Set R2_ENDPOINT or S3_ENDPOINT when using the built-in S3/R2 client.")
        self.endpoint_url = endpoint_url.rstrip("/")
        self.access_key = aws_access_key_id
        self.secret_key = aws_secret_access_key
        self.region = region_name or "auto"
        self.timeout = timeout

    def _request(self, method: str, bucket: str, key: str = "", *, query: dict[str, str] | None = None, body: bytes = b"") -> tuple[int, dict[str, str], bytes]:
        parsed = urllib.parse.urlsplit(self.endpoint_url)
        scheme = parsed.scheme or "https"
        host = parsed.netloc
        base_path = parsed.path.rstrip("/")
        encoded_key = urllib.parse.quote(key.lstrip("/"), safe="/~_-.")
        object_path = f"{base_path}/{bucket}/{encoded_key}" if key else f"{base_path}/{bucket}"
        if not object_path.startswith("/"):
            object_path = "/" + object_path

        qs = ""
        if query:
            qs = "&".join(
                f"{urllib.parse.quote(k, safe='~')}={urllib.parse.quote(v, safe='~')}"
                for k, v in sorted(query.items())
            )

        now = datetime.now(timezone.utc)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        datestamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(body).hexdigest()

        headers = {
            "host": host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if body:
            headers["content-length"] = str(len(body))
        canonical_headers = "".join(f"{k}:{v}\n" for k, v in sorted(headers.items()))
        signed_headers = ";".join(sorted(headers))
        canonical_request = "\n".join([method, object_path, qs, canonical_headers, signed_headers, payload_hash])

        scope = f"{datestamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
            ]
        )
        signing_key = _sigv4_key(self.secret_key, datestamp, self.region, "s3")
        signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
        auth_header = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )

        req_headers = {
            "Authorization": auth_header,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if body:
            req_headers["Content-Length"] = str(len(body))

        target = f"{object_path}?{qs}" if qs else object_path
        conn_cls = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
        conn = conn_cls(host, timeout=self.timeout)
        try:
            conn.request(method, target, body=body if body else None, headers=req_headers)
            resp = conn.getresponse()
            resp_body = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, resp_body
        finally:
            conn.close()

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str = "application/octet-stream") -> dict:
        del ContentType
        status, headers, resp_body = self._request("PUT", Bucket, Key, body=Body)
        if status not in (200, 201, 204):
            raise RuntimeError(f"R2/S3 PUT {Key} failed ({status}): {resp_body.decode('utf-8', errors='replace')[:240]}")
        return {"ETag": headers.get("etag", "").strip('"')}

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        status, headers, resp_body = self._request("GET", Bucket, Key)
        if status != 200:
            raise RuntimeError(f"R2/S3 GET {Key} failed ({status}): {resp_body.decode('utf-8', errors='replace')[:240]}")

        class _Body:
            def __init__(self, payload: bytes):
                self._payload = payload

            def read(self) -> bytes:
                return self._payload

            def close(self) -> None:
                return None

        return {
            "Body": _Body(resp_body),
            "ETag": headers.get("etag", "").strip('"'),
            "ContentLength": len(resp_body),
        }

    def head_object(self, *, Bucket: str, Key: str) -> dict:
        status, headers, _ = self._request("HEAD", Bucket, Key)
        if status == 404:
            raise FileNotFoundError(Key)
        if status != 200:
            raise RuntimeError(f"R2/S3 HEAD {Key} failed ({status})")
        return {
            "ETag": headers.get("etag", "").strip('"'),
            "ContentLength": int(headers.get("content-length") or 0),
        }

    def list_objects_v2(self, *, Bucket: str, Prefix: str = "", MaxKeys: int = 1000) -> dict:
        query = {"list-type": "2", "max-keys": str(MaxKeys)}
        if Prefix:
            query["prefix"] = Prefix
        status, _, resp_body = self._request("GET", Bucket, "", query=query)
        if status != 200:
            raise RuntimeError(f"R2/S3 LIST failed ({status}): {resp_body.decode('utf-8', errors='replace')[:240]}")
        root = ET.fromstring(resp_body)
        contents = []
        for elem in root.iter():
            if elem.tag.endswith("Contents"):
                key_el = next((c for c in elem if c.tag.endswith("Key")), None)
                size_el = next((c for c in elem if c.tag.endswith("Size")), None)
                etag_el = next((c for c in elem if c.tag.endswith("ETag")), None)
                if key_el is not None and key_el.text:
                    contents.append(
                        {
                            "Key": key_el.text,
                            "Size": int(size_el.text) if size_el is not None and size_el.text else 0,
                            "ETag": (etag_el.text or "").strip('"') if etag_el is not None else "",
                        }
                    )
        return {"Contents": contents}


class S3Storage:
    def __init__(self, bucket: str, client):
        self.bucket = bucket
        self.client = client

    def put_bytes(self, key: str, data: bytes) -> dict:
        resp = self.client.put_object(Bucket=self.bucket, Key=key, Body=data)
        etag = (resp or {}).get("ETag", "") if isinstance(resp, dict) else ""
        return {"etag": str(etag).strip('"'), "sha256": hashlib.sha256(data).hexdigest(), "byte_size": len(data)}

    def get_bytes(self, key: str) -> bytes:
        body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
        return body.read()

    def head_object(self, key: str) -> dict:
        resp = self.client.head_object(Bucket=self.bucket, Key=key)
        return {
            "etag": str(resp.get("ETag", "")).strip('"'),
            "content_length": int(resp.get("ContentLength") or 0),
        }

    def list_keys(self, prefix: str = "") -> list[str]:
        resp = self.client.list_objects_v2(Bucket=self.bucket, Prefix=prefix)
        return [item["Key"] for item in resp.get("Contents", [])]


class GCSHttpTransport:
    """Google Cloud Storage JSON/Media REST transport using a bearer token."""

    def __init__(self, token: str, timeout: float = 30.0):
        self.token = token
        self.timeout = timeout

    def _open(self, url: str, *, method: str = "GET", data: bytes | None = None, content_type: str | None = None) -> bytes:
        headers = {"Authorization": f"Bearer {self.token}"}
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read()

    def put(self, bucket: str, key: str, data: bytes) -> dict:
        encoded_bucket = urllib.parse.quote(bucket, safe="")
        encoded_key = urllib.parse.quote(key, safe="")
        url = f"https://storage.googleapis.com/upload/storage/v1/b/{encoded_bucket}/o?uploadType=media&name={encoded_key}"
        raw = self._open(url, method="POST", data=data, content_type="application/octet-stream")
        return json.loads(raw.decode("utf-8"))

    def get(self, bucket: str, key: str) -> bytes:
        encoded_bucket = urllib.parse.quote(bucket, safe="")
        encoded_key = urllib.parse.quote(key, safe="")
        url = f"https://storage.googleapis.com/storage/v1/b/{encoded_bucket}/o/{encoded_key}?alt=media"
        return self._open(url, method="GET")

    def head(self, bucket: str, key: str) -> dict:
        encoded_bucket = urllib.parse.quote(bucket, safe="")
        encoded_key = urllib.parse.quote(key, safe="")
        url = f"https://storage.googleapis.com/storage/v1/b/{encoded_bucket}/o/{encoded_key}"
        return json.loads(self._open(url, method="GET").decode("utf-8"))

    def list_keys(self, bucket: str, prefix: str = "") -> list[str]:
        encoded_bucket = urllib.parse.quote(bucket, safe="")
        encoded_prefix = urllib.parse.quote(prefix, safe="")
        url = f"https://storage.googleapis.com/storage/v1/b/{encoded_bucket}/o?prefix={encoded_prefix}"
        payload = json.loads(self._open(url, method="GET").decode("utf-8"))
        return [item["name"] for item in payload.get("items", []) if "name" in item]


class GCSStorage:
    def __init__(self, bucket: str, transport):
        self.bucket = bucket
        self.transport = transport

    def put_bytes(self, key: str, data: bytes) -> dict:
        resp = self.transport.put(self.bucket, key, data)
        etag = resp.get("md5Hash", "") if isinstance(resp, dict) else ""
        return {"etag": str(etag), "sha256": hashlib.sha256(data).hexdigest(), "byte_size": len(data)}

    def get_bytes(self, key: str) -> bytes:
        return self.transport.get(self.bucket, key)

    def head_object(self, key: str) -> dict:
        if hasattr(self.transport, "head"):
            meta = self.transport.head(self.bucket, key)
            return {"etag": str(meta.get("md5Hash", "")), "content_length": int(meta.get("size") or 0)}
        data = self.get_bytes(key)
        return {"etag": hashlib.sha256(data).hexdigest(), "content_length": len(data)}

    def list_keys(self, prefix: str = "") -> list[str]:
        if hasattr(self.transport, "list_keys"):
            return self.transport.list_keys(self.bucket, prefix)
        return []


def build_s3_client(selection: StorageSelection):
    if not selection.access_key or not selection.secret_key:
        raise ValueError("Set R2_ACCESS_KEY_ID/R2_SECRET_ACCESS_KEY or S3_ACCESS_KEY_ID/S3_SECRET_ACCESS_KEY.")
    try:
        import boto3
        from botocore.config import Config

        return boto3.client(
            "s3",
            endpoint_url=selection.endpoint or None,
            aws_access_key_id=selection.access_key,
            aws_secret_access_key=selection.secret_key,
            region_name=selection.region or "auto",
            config=Config(signature_version="s3v4"),
        )
    except ImportError:
        return PurePythonS3Client(
            endpoint_url=selection.endpoint,
            aws_access_key_id=selection.access_key,
            aws_secret_access_key=selection.secret_key,
            region_name=selection.region or "auto",
        )


def build_storage(selection: StorageSelection, *, client=None, transport=None, root: Path | None = None):
    if selection.provider == "filesystem":
        base = root or (Path(selection.root) if selection.root else None)
        if base is None:
            raise ValueError("Set AIR_STORAGE_ROOT for filesystem storage.")
        return FilesystemStorage(base)
    if selection.provider == "s3":
        if not selection.bucket:
            raise ValueError("Set S3_BUCKET or R2_BUCKET for S3-compatible storage.")
        return S3Storage(selection.bucket, client or build_s3_client(selection))
    if selection.provider == "gcs":
        if not selection.bucket:
            raise ValueError("Set GCS_BUCKET for Google Cloud Storage.")
        if transport is None:
            if not selection.token:
                raise ValueError(
                    "GCS storage needs a transport or bearer token. Set GCS_BEARER_TOKEN / CLOUDSDK_AUTH_ACCESS_TOKEN or pass a transport."
                )
            transport = GCSHttpTransport(selection.token)
        return GCSStorage(selection.bucket, transport)
    raise ValueError(f"Unknown storage provider: {selection.provider}")
