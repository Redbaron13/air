"""Upload individually released derivatives. Keep source originals in the private store."""

from __future__ import annotations

import contextlib
import getpass
import hashlib
import tempfile
import os
import shutil
from pathlib import Path

from pipeline.air.journal import Journal
from pipeline.air.paths import journal_path


def _credentials() -> dict | None:
    values = {
        "endpoint": os.environ.get("R2_ENDPOINT") or "",
        "bucket": os.environ.get("R2_BUCKET") or "",
        "access_key": os.environ.get("R2_ACCESS_KEY_ID") or "",
        "secret_key": os.environ.get("R2_SECRET_ACCESS_KEY") or "",
    }
    if not all(values.values()):
        return None
    return values


def publish(root: Path) -> dict:
    creds = None if (os.environ.get("AIR_STORAGE_PROVIDER") or "").strip().lower() == "filesystem" else _credentials()
    journal = Journal(journal_path(root))
    try:
        copies = journal.query("SELECT * FROM asset_copies")
        originals = [
            row for row in journal.assets() if row["original_store"] and row["compiled_id"]
        ]
        output = root / "Output"
        output.mkdir(parents=True, exist_ok=True)
        staged = 0
        for copy in copies:
            source = Path(copy["path"]) if copy["path"] else None
            if source is None or not source.exists():
                continue
            dest = output / copy["compiled_id"] / source.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if source.resolve() != dest.resolve():
                shutil.copy2(source, dest)
            staged += 1
        provider = (os.environ.get("AIR_STORAGE_PROVIDER") or "").strip().lower()
        if creds is None and provider != "gcs" and provider != "s3":
            return {
                "status": "skipped",
                "reason": "R2 credentials are not set" if not provider else "filesystem storage keeps derivatives local",
                "watermarked_local": staged,
                "originals_local": len(originals),
            }
        approvals = journal.query("""SELECT c.* FROM asset_copies c
            JOIN public_copy_approvals p ON p.copy_id=c.copy_id AND p.digest=c.sha256 AND p.object_key=c.object_key
            JOIN assets a ON a.temp_id=c.temp_id
            WHERE a.approval_state IN ('APPROVED','AUTO_ACCEPTED') AND lower(a.rights_status)='cleared' AND coalesce(a.alt_text,'')!=''""")
        if provider in {"s3", "gcs"}:
            from pipeline.adapters.storage import build_storage, select_storage

            uploaded = _upload_storage(build_storage(select_storage()), approvals)
        else:
            uploaded = _upload(creds, approvals)
        return {"status":"uploaded", "public_objects":uploaded, "private_originals":0,
                "withheld":len(copies)-len(approvals), "verified":True}
    finally:
        journal.close()


def approve_copy(root: Path, copy_id: str, digest: str, reason: str) -> dict:
    journal = Journal(journal_path(root))
    try:
        rows=journal.query("SELECT * FROM asset_copies WHERE copy_id=?",(copy_id,))
        if not rows or not reason.strip():raise ValueError("Select a derivative and record its public rights basis.")
        item=rows[0]
        with Path(item["path"]).open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
        if digest!=actual or digest!=item["sha256"]:raise ValueError("Derivative changed. Review the current rendered bytes.")
        journal.execute("INSERT OR REPLACE INTO public_copy_approvals VALUES(?,?,?,?,?,CURRENT_TIMESTAMP)",
                        (copy_id,digest,item["object_key"],reason,getpass.getuser()))
        return {"approved_copy":copy_id,"sha256":digest}
    finally:journal.close()


def _upload_storage(storage, copies):
    count = 0
    for copy in copies:
        key = copy["object_key"]
        if not key.startswith("bam/web/stills/") or ".." in key.split("/"):
            raise ValueError("Unexpected public object key.")
        data = Path(copy["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != copy["sha256"]:
            raise ValueError("Staged derivative differs from public approval.")
        storage.put_bytes(key, data)
        if hashlib.sha256(storage.get_bytes(key)).hexdigest() != copy["sha256"]:
            raise RuntimeError("Remote public derivative failed SHA-256 verification.")
        count += 1
    return count


def _upload(creds, copies):
    import boto3
    client=boto3.client("s3",endpoint_url=creds["endpoint"],aws_access_key_id=creds["access_key"],
                        aws_secret_access_key=creds["secret_key"])
    count=0
    for copy in copies:
        key=copy["object_key"]
        if not key.startswith("bam/web/stills/") or ".." in key.split("/"):raise ValueError("Unexpected public object key.")
        with tempfile.TemporaryFile() as stable, Path(copy["path"]).open("rb") as source:
            shutil.copyfileobj(source,stable);stable.seek(0)
            if hashlib.file_digest(stable,"sha256").hexdigest()!=copy["sha256"]:raise ValueError("Staged derivative differs from public approval.")
            stable.seek(0);client.upload_fileobj(stable,creds["bucket"],key)
        with contextlib.closing(client.get_object(Bucket=creds["bucket"],Key=key)["Body"]) as remote:
            digest=hashlib.sha256()
            for chunk in iter(lambda:remote.read(1024*1024),b""):digest.update(chunk)
            if digest.hexdigest()!=copy["sha256"]:raise RuntimeError("Remote public derivative failed SHA-256 verification.")
        count+=1
    return count
