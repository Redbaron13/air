#!/usr/bin/env python3
"""AIRID (`AIR-`) — system-wide universal file/record ID across the entire Baron RMS.

Locked format (2026-12-29):
    `AIR-{UUID8}-{C}-{LL}{NNNN}`  (21 chars)

- `AIR-`     : Literal namespace prefix (collision-free across all active/retired AIR prefixes).
- `{UUID8}`  : Last 8 uppercase hex chars of the full RFC 9562 UUIDv7 (`air_uid` stored in DB).
- `{C}`      : ISO 7064 Mod 37,36 check character splitting `{UUID8}` and `{LL}{NNNN}`,
               computed over `AIR{UUID8}{LL}{NNNN}` (catches 100% single-char substitutions,
               ~99.84% adjacent transpositions across either half).
- `{LL}{NNNN}`: Natural A->Z sorting counter in exact 10,000-file segments
                (`AA0001..AA9999`, `AB0000..ZZ9999`; `AA0000` reserved; 6,759,999 cap).

Boundary rule:
- `AIRID` (`AIR-`) applies across the ENTIRE Baron RMS (`bamnas`, Mac/PC, SD cards,
  Paperless, external cold drives, OneDrive/Google/Dropbox, Backblaze B2, Cloudflare R2).
- `NASID` (`N-...`) applies strictly to durable files stored on the `bamnas` drive.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from airfile.v1_ids import iso7064_mod37_36_check, iso7064_mod37_36_verify
    from airfile.nasid import uuid7_hex
except (ImportError, ModuleNotFoundError):
    import sys as _sys
    _dir = str(Path(__file__).resolve().parent)
    if _dir not in _sys.path:
        _sys.path.insert(0, _dir)
    from v1_ids import iso7064_mod37_36_check, iso7064_mod37_36_verify  # type: ignore[no-redef]
    from nasid import uuid7_hex  # type: ignore[no-redef]

ALPHA26 = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
AIRID_MAX_SEQ = 6_759_999  # AA0001..ZZ9999 (AA0000 reserved; 676 * 10,000 - 1)
AIRID_RE = re.compile(r"^AIR-([0-9A-F]{8})-([0-9A-Z])-([A-Z]{2})([0-9]{4})$")

DDL = """
CREATE TABLE IF NOT EXISTS air_counters (
    scope TEXT PRIMARY KEY,
    next_val INTEGER NOT NULL CHECK (next_val >= 1)
);

CREATE TABLE IF NOT EXISTS air_records (
    airid TEXT PRIMARY KEY,
    air_uid TEXT NOT NULL UNIQUE,
    seq_val INTEGER NOT NULL UNIQUE CHECK (seq_val BETWEEN 1 AND 6759999),
    uuid8 TEXT NOT NULL,
    check_char TEXT NOT NULL,
    segment_letters TEXT NOT NULL,
    segment_num TEXT NOT NULL,
    sha256 TEXT,
    location_kind TEXT NOT NULL,
    location_ref TEXT NOT NULL,
    nasid TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_air_records_sha256 ON air_records(sha256);
CREATE INDEX IF NOT EXISTS ix_air_records_nasid ON air_records(nasid);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def encode_air_seq(seq_val: int) -> tuple[str, str]:
    """Encode 1..6,759,999 -> (LL, NNNN) in exact 10,000-file segments sorting naturally A->Z."""
    if seq_val < 1 or seq_val > AIRID_MAX_SEQ:
        raise ValueError(f"AIRID sequence out of range: {seq_val} (allowed 1..{AIRID_MAX_SEQ})")
    seg_idx, num = divmod(seq_val, 10_000)
    first, second = divmod(seg_idx, 26)
    return ALPHA26[first] + ALPHA26[second], f"{num:04d}"


def decode_air_seq(ll: str, nnnn: str) -> int:
    if len(ll) != 2 or not ll.isalpha() or not nnnn.isdigit() or len(nnnn) != 4:
        raise ValueError(f"Invalid AIRID counter segment: {ll}{nnnn}")
    seg_idx = ALPHA26.index(ll[0]) * 26 + ALPHA26.index(ll[1])
    return seg_idx * 10_000 + int(nnnn)


def tail8_uuid7(uid_hex: str) -> str:
    cleaned = uid_hex.replace("-", "").upper()
    if not re.fullmatch(r"[0-9A-F]{32}", cleaned):
        raise ValueError(f"Invalid UUID hex: {uid_hex!r}")
    return cleaned[-8:]


def mint_airid(seq_val: int, uid_hex: str | None = None) -> tuple[str, str]:
    """Mint locked 21-char `AIR-{UUID8}-{C}-{LL}{NNNN}` (returns `(airid, full_uuid7_hex)`)."""
    ll, nnnn = encode_air_seq(seq_val)
    uid = (uid_hex or uuid7_hex()).replace("-", "").upper()
    u8 = tail8_uuid7(uid)
    payload = f"AIR{u8}{ll}{nnnn}"
    chk = iso7064_mod37_36_check(payload)
    return f"AIR-{u8}-{chk}-{ll}{nnnn}", uid


def validate_airid(airid: str) -> bool:
    """Strictly validate `AIR-{UUID8}-{C}-{LL}{NNNN}` (rejects AA0000 and bad check chars)."""
    m = AIRID_RE.fullmatch(airid)
    if not m:
        return False
    u8, chk, ll, nnnn = m.groups()
    if ll == "AA" and nnnn == "0000":
        return False
    return iso7064_mod37_36_verify(f"AIR{u8}{ll}{nnnn}{chk}")


class AirIdRegistry:
    """Local SQLite registry for system-wide `AIR-` (`AIRID`) records (pure stdlib)."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, timeout=30)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(DDL)

    def close(self) -> None:
        self.conn.close()

    def register(
        self,
        *,
        location_kind: str,
        location_ref: str,
        sha256: str | None = None,
        nasid: str | None = None,
    ) -> dict[str, Any]:
        """Mint and record one system-wide `AIRID` (serialized with BEGIN IMMEDIATE)."""
        if not location_kind.strip() or not location_ref.strip():
            raise ValueError("location_kind and location_ref are required.")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute("SELECT next_val FROM air_counters WHERE scope='air_seq'").fetchone()
            seq = int(row["next_val"]) if row else 1
            if seq > AIRID_MAX_SEQ:
                raise ValueError("AIRID counter exhausted (max 6,759,999).")
            airid, uid = mint_airid(seq)
            m = AIRID_RE.fullmatch(airid)
            assert m is not None
            u8, chk, ll, nnnn = m.groups()
            self.conn.execute(
                "INSERT INTO air_counters(scope, next_val) VALUES ('air_seq', ?) "
                "ON CONFLICT(scope) DO UPDATE SET next_val=excluded.next_val",
                (seq + 1,),
            )
            self.conn.execute(
                "INSERT INTO air_records(airid, air_uid, seq_val, uuid8, check_char, segment_letters, segment_num, "
                "sha256, location_kind, location_ref, nasid, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (airid, uid, seq, u8, chk, ll, nnnn, sha256, location_kind.strip(), location_ref.strip(), nasid, _now_iso()),
            )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return self.lookup(airid)[0]

    def link_nasid(self, airid: str, nasid: str) -> dict[str, Any]:
        """Link a `bamnas`-only `NASID` to an existing system-wide `AIRID`."""
        aid = airid.strip().upper()
        with self.conn:
            cur = self.conn.execute("UPDATE air_records SET nasid=? WHERE airid=?", (nasid.strip().upper(), aid))
            if cur.rowcount == 0:
                raise ValueError(f"Unknown AIRID: {airid!r}")
        return self.lookup(aid)[0]

    def lookup(self, query: str) -> list[dict[str, Any]]:
        q = (query or "").strip()
        if not q:
            return []
        qu = q.upper()
        like = f"%{q}%"
        rows = self.conn.execute(
            "SELECT * FROM air_records WHERE airid=? OR air_uid=? OR LOWER(COALESCE(sha256,''))=LOWER(?) "
            "OR UPPER(COALESCE(nasid,''))=? OR location_ref LIKE ? ORDER BY seq_val",
            (qu, qu, q, qu, like),
        ).fetchall()
        return [dict(r) for r in rows]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, required=True)
    sub = p.add_subparsers(dest="cmd", required=True)
    reg = sub.add_parser("register")
    reg.add_argument("--kind", required=True)
    reg.add_argument("--ref", required=True)
    reg.add_argument("--sha256", default=None)
    reg.add_argument("--nasid", default=None)
    lk = sub.add_parser("lookup")
    lk.add_argument("query")
    ln = sub.add_parser("link-nasid")
    ln.add_argument("airid")
    ln.add_argument("nasid")
    a = p.parse_args()
    db = AirIdRegistry(a.db)
    try:
        if a.cmd == "register":
            res = db.register(location_kind=a.kind, location_ref=a.ref, sha256=a.sha256, nasid=a.nasid)
        elif a.cmd == "link-nasid":
            res = db.link_nasid(a.airid, a.nasid)
        else:
            res = db.lookup(a.query)
        print(json.dumps(res, indent=2))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
