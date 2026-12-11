"""Object storage selection for local disk, S3-compatible buckets, and GCS.

R2 is the S3 adapter with a custom endpoint. No vendor SDK is imported until a
caller actually builds an S3 client.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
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
        return StorageSelection(
            "s3",
            _first(env, "S3_BUCKET", "R2_BUCKET"),
            _first(env, "S3_ENDPOINT", "R2_ENDPOINT"),
            None,
            _first(env, "S3_ACCESS_KEY_ID", "R2_ACCESS_KEY_ID"),
            _first(env, "S3_SECRET_ACCESS_KEY", "R2_SECRET_ACCESS_KEY"),
        )
    if provider == "gcs":
        return StorageSelection("gcs", env.get("GCS_BUCKET") or None, None, None, token=env.get("GCS_BEARER_TOKEN") or None)
    raise ValueError("AIR_STORAGE_PROVIDER must be filesystem, s3, or gcs.")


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

    def put_bytes(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()


class S3Storage:
    def __init__(self, bucket: str, client):
        self.bucket = bucket
        self.client = client

    def put_bytes(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data)

    def get_bytes(self, key: str) -> bytes:
        body = self.client.get_object(Bucket=self.bucket, Key=key)["Body"]
        return body.read()


class GCSStorage:
    def __init__(self, bucket: str, transport):
        self.bucket = bucket
        self.transport = transport

    def put_bytes(self, key: str, data: bytes) -> None:
        self.transport.put(self.bucket, key, data)

    def get_bytes(self, key: str) -> bytes:
        return self.transport.get(self.bucket, key)


def build_s3_client(selection: StorageSelection):
    import boto3

    return boto3.client(
        "s3",
        endpoint_url=selection.endpoint or None,
        aws_access_key_id=selection.access_key,
        aws_secret_access_key=selection.secret_key,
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
            raise ValueError("GCS storage needs a transport. Set one in the caller or pass GCS_BEARER_TOKEN to a deployment transport.")
        return GCSStorage(selection.bucket, transport)
    raise ValueError("Unknown storage provider.")
