"""Read-only operator lookups. All filesystem targets come from stored digests."""
import contextlib
import hashlib
import json
import re
import subprocess
from pathlib import Path

from engine import db, sha

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = "https://github.com/Redbaron13/air.git"


def code_status(online=False):
    def git(*args):
        return subprocess.run(["git", "-c", "credential.interactive=false", *args],
                              cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=12, check=True, text=True).stdout.strip()
    release = json.loads((ROOT / "airfile/release.json").read_text())
    changed = []
    for name, expected in release["files"].items():
        path = ROOT / name
        if not path.is_file() or sha(path) != expected:
            changed.append(name)
    report = {"release": release["version"], "files": len(release["files"]), "changed": changed,
              "checkout": None, "upstream": None, "comparison": "Remote not checked"}
    try:
        report["checkout"] = git("rev-parse", "HEAD")
        if online:
            report["upstream"] = git("ls-remote", "--exit-code", UPSTREAM, "refs/heads/main").split()[0]
            report["comparison"] = ("Matches GitHub main" if report["checkout"] == report["upstream"]
                                    else "Different commits. Review GitHub history before updating.")
    except (OSError, subprocess.SubprocessError, IndexError):
        report["comparison"] = "Git checkout or upstream unavailable. Check Git and connectivity."
    return report


def lookup(root, query):
    term = query.strip()
    if not 1 <= len(term) <= 512:
        raise ValueError("Enter a filename, receipt, operation, DOCID, SHA-256, WEBID, ARC or delivery ID.")
    with contextlib.closing(db(root)) as c:
        rows = c.execute("""SELECT r.id,r.path,r.hash,o.doc,o.version,o.status,b.source,b.delivery
            FROM receipts r JOIN ops o ON o.id=r.op JOIN batches b ON b.id=r.batch
            WHERE r.path=? OR o.title=? OR r.id=? OR r.op=? OR r.hash=? OR o.doc=? OR b.delivery=? OR r.hash IN (SELECT hash FROM media_ids WHERE tmp=?)
            ORDER BY r.rowid DESC LIMIT 51""", [term]*8).fetchall()
        jobs = c.execute("""SELECT id,kind,status,result,error FROM jobs WHERE id=? OR
            json_extract(result,'$.webid')=? OR json_extract(result,'$.arc')=? OR
            json_extract(result,'$.delivery')=? OR json_extract(result,'$.hash')=?
            ORDER BY rowid DESC LIMIT 51""", [term]*5).fetchall()
        label = c.execute("SELECT doc,asn,status FROM labels WHERE doc=? OR token=?", (term,term)).fetchone()
        products=[dict(r) for r in c.execute("SELECT * FROM products WHERE master=? OR master IN (SELECT op FROM receipts WHERE hash=?) OR EXISTS (SELECT 1 FROM json_each(products.parents) WHERE value=?) LIMIT 50",(term,term,term))]
        containers=[dict(r) for r in c.execute("SELECT container,delivery FROM expansions WHERE container=? OR delivery=? LIMIT 50",(term,term))]
        return {"products":products,"containers":containers,"receipts": [dict(r) for r in rows[:50]], "jobs": [
            {**dict(j),"result":json.loads(j["result"] or "{}")} for j in jobs[:50]],
            "label":dict(label) if label else None, "limited":len(rows)>50 or len(jobs)>50}


def verify(root, receipt):
    with contextlib.closing(db(root)) as c:
        row = c.execute("SELECT hash FROM receipts WHERE id=?", (receipt,)).fetchone()
    if not row or not re.fullmatch("[a-f0-9]{64}", row[0]):
        raise ValueError("Select a registered receipt before verifying.")
    expected = row[0]
    path = root / "objects" / expected[:2] / expected
    if path.is_symlink() or not path.is_file():
        raise ValueError("Preserved object missing. Inspect the mounted store and recover from a verified copy.")
    actual = sha(path)
    return {"match":actual==expected,"expected":expected,"actual":actual,"bytes":path.stat().st_size}


def export_identifiers(root):
    """Persist all active AIRFILE identifiers into a repository JSON.

    v1.0.0-rc / N15 (Dec 21, 2026): PR #17 ``PP-`` link labels on AIRFILE
    codes (e.g. ``PP-DOC-0000001-A``) are explicitly retired to the read-only
    ``expired`` schema and are no longer emitted here.
    """
    out = Path(root) / "identifier-repository.json"
    records = []
    with contextlib.closing(db(root)) as c:
        for row in c.execute("SELECT token, kind, code FROM issued ORDER BY rowid").fetchall():
            records.append({"id_value": row["code"], "id_kind": row["kind"], "status": "active", "token": row["token"]})
        for row in c.execute("SELECT token, asn, doc, status, first_hash FROM labels ORDER BY asn").fetchall():
            records.append({"id_value": row["doc"], "id_kind": "label", "asn": row["asn"], "status": row["status"], "sha256": row["first_hash"]})
        for row in c.execute("SELECT hash, training, tmp, batch FROM media_ids ORDER BY rowid").fetchall():
            records.append({"id_value": row["tmp"], "id_kind": "tmp_training" if row["training"] else "tmp", "status": "legacy_crosswalk", "sha256": row["hash"], "batch": row["batch"]})
    payload = {
        "schema": "airfile-identifier-repository/v2",
        "retired_pr17_pp_prefix": True,
        "count": len(records),
        "identifiers": records,
    }
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out
