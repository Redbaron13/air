"""Fail closed on production startup. Probe the configured issuer without allocating."""
import json
import os
import subprocess
import uuid

import bamid


def enabled():
    mode = os.environ.get("AIRFILE_MODE", "pilot")
    if mode not in {"pilot", "production"}:
        raise ValueError("AIRFILE_MODE must be pilot or production.")
    return mode == "production"


def authority():
    identity = str(uuid.UUID(os.environ.get("AIRFILE_BAMID_ID", "")))
    args = json.loads(os.environ.get("AIRFILE_BAMID_COMMAND", "[]"))
    if not isinstance(args,list) or not args or not all(isinstance(a,str) for a in args):
        raise ValueError("Configure the NAS bamid RPC argument array and pinned UUID.")
    req = dict(protocol=1,authority=identity,action="coverage",codes=[])
    response = subprocess.run(args, input=bamid.canonical(req), capture_output=True, timeout=20)
    if response.returncode:
        raise ValueError("Issuer unavailable or locked. Check the service and reconcile its independent ledger.")
    data = json.loads(response.stdout)
    if data.get("authority")!=identity or data.get("request_hash")!=bamid.key(req) or data.get("missing")!=[]:
        raise ValueError("Issuer handshake failed. Verify protocol 1 and the pinned authority UUID.")
    if data.get("independent_ledger") is not True:
        raise ValueError("Production issuer must confirm independent issuance logging.")
    return identity


def check(c, private=False):
    if not enabled():
        return
    identity = authority()
    bound = c.execute("SELECT value FROM issuer WHERE name='binding'").fetchone()
    if not bound or bound[0]!=identity:
        raise ValueError("Wrong authority binding. Pair a fresh registry against the reviewed inventory.")
    if not private:
        if not c.execute("SELECT 1 FROM settings WHERE key='cutover_inventory'").fetchone():
            raise ValueError("Production requires reviewed Paperless inventory. Run cutover.py pair on the frozen clone.")
        if not os.environ.get("AIRFILE_OPERATOR_SECRET") or not os.environ.get("AIRFILE_RESTORE_SECRET"):
            raise ValueError("Set separate operator and restore approver secrets.")
        if os.environ["AIRFILE_OPERATOR_SECRET"] == os.environ["AIRFILE_RESTORE_SECRET"]:
            raise ValueError("Use an independent restore approver secret.")
