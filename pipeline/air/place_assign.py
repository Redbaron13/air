"""Attach December 11 place and shoot codes to AIR location clusters.

The cluster id (`locations.location_id`, `L` plus 6 characters) stays the key
compiled filenames already use. `place_code` is the public location_id.
`shoot_code` is the 5-character capture-day shoot_id (DDY## in even years, YDD## in odd years).
Regrouping updates those codes and the audit table. It does not rewrite bytes.
"""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone

from pipeline.air.pp_ids import ensure_pp_prefix
from pipeline.air.place_ids import (
    PlaceIdError,
    generate_location_id,
    parse_capture,
    resolve_timestamp,
    shoot_id_for,
    shoot_ids_for_moments,
    validate_location_id,
    validate_shoot_id,
)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _column(journal, table: str, name: str, definition: str) -> None:
    present = {row[1] for row in journal.conn.execute(f"PRAGMA table_info({table})")}
    if name not in present:
        journal.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def ensure_schema(journal) -> None:
    _column(journal, "locations", "place_code", "TEXT")
    _column(journal, "assets", "place_code", "TEXT")
    _column(journal, "assets", "shoot_code", "TEXT")
    journal.execute(
        """
        CREATE TABLE IF NOT EXISTS place_shoots (
            cluster_id TEXT NOT NULL,
            year INTEGER NOT NULL,
            shoot_code TEXT NOT NULL,
            visit_key TEXT NOT NULL,
            PRIMARY KEY (cluster_id, year, visit_key)
        )
        """
    )
    journal.execute(
        """
        CREATE TABLE IF NOT EXISTS place_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            at TEXT NOT NULL,
            actor TEXT NOT NULL,
            action TEXT NOT NULL,
            temp_id TEXT,
            before_json TEXT,
            after_json TEXT,
            note TEXT
        )
        """
    )
    journal.execute(
        """
        CREATE TRIGGER IF NOT EXISTS place_audit_no_update BEFORE UPDATE ON place_audit
        BEGIN SELECT RAISE(ABORT, 'place audit is immutable'); END
        """
    )
    journal.execute(
        """
        CREATE TRIGGER IF NOT EXISTS place_audit_no_delete BEFORE DELETE ON place_audit
        BEGIN SELECT RAISE(ABORT, 'place audit is immutable'); END
        """
    )


def _audit(journal, action: str, *, temp_id: str | None, before: dict, after: dict, actor: str, note: str) -> None:
    journal.execute(
        "INSERT INTO place_audit(at, actor, action, temp_id, before_json, after_json, note) VALUES (?,?,?,?,?,?,?)",
        (_now(), actor, action, temp_id, json.dumps(before, sort_keys=True), json.dumps(after, sort_keys=True), note),
    )


def assign_place_and_shoots(journal) -> dict:
    """Reuse a place code for an existing cluster. A later visit gets the next shoot code."""
    ensure_schema(journal)
    taken = {
        row["place_code"]
        for row in journal.query("SELECT place_code FROM locations WHERE place_code IS NOT NULL")
    }
    locations = 0
    for row in journal.query("SELECT location_id, place_code FROM locations"):
        if row["place_code"]:
            continue
        code = generate_location_id(taken)
        taken.add(code)
        journal.execute("UPDATE locations SET place_code = ? WHERE location_id = ?", (code, row["location_id"]))
        journal.register_identifier(
            code,
            "place_code",
            ensure_pp_prefix(f"PLC-{code}"),
            metadata={"cluster_id": row["location_id"]},
        )
        locations += 1
    clusters = defaultdict(list)
    for asset in journal.assets():
        if asset["location_id"]:
            clusters[asset["location_id"]].append(asset)
    shoots = 0
    for cluster_id, members in clusters.items():
        place = journal.query("SELECT place_code FROM locations WHERE location_id = ?", (cluster_id,))
        if not place or not place[0]["place_code"]:
            continue
        place_code = place[0]["place_code"]
        dated_members = []
        moments = []
        for member in members:
            moment = parse_capture(member["captured_at"])
            if moment is None:
                # Decision 8A: never invent a shoot_code from file mtime or ingestion time.
                journal.execute(
                    "UPDATE assets SET place_code = ?, shoot_code = NULL WHERE temp_id = ?",
                    (place_code, member["temp_id"]),
                )
                continue
            dated_members.append(member)
            moments.append(moment)
        if not dated_members:
            continue
        codes = shoot_ids_for_moments(moments)
        seen = set()
        for member, moment, code in zip(dated_members, moments, codes):
            if code not in seen:
                seen.add(code)
                journal.execute(
                    "INSERT OR IGNORE INTO place_shoots(cluster_id, year, shoot_code, visit_key) VALUES (?,?,?,?)",
                    (cluster_id, moment.year, code, moment.isoformat()),
                )
                shoots += 1
            journal.execute(
                "UPDATE assets SET place_code = ?, shoot_code = ? WHERE temp_id = ?",
                (place_code, code, member["temp_id"]),
            )
            pp_ref = journal.tracking_ref_for(member)
            journal.register_identifier(
                code,
                "shoot_code",
                pp_ref,
                temp_id=member["temp_id"],
                metadata={"place_code": place_code, "cluster_id": cluster_id},
            )
    return {"locations": locations, "shoots": shoots}


def regroup_assets(journal, temp_ids: list[str], *, place_code: str | None = None, shoot_code: str | None = None,
                   actor: str, reason: str) -> dict:
    if not temp_ids or not reason.strip():
        raise PlaceIdError("regroup needs items and a reason")
    ensure_schema(journal)
    if place_code:
        validate_location_id(place_code)
    updated = []
    for temp_id in temp_ids:
        rows = journal.query("SELECT temp_id, place_code, shoot_code, location_id, original_name, captured_at FROM assets WHERE temp_id = ?", (temp_id,))
        if not rows:
            raise PlaceIdError(f"unknown asset {temp_id}")
        row = rows[0]
        target = place_code or row["place_code"]
        if not target:
            raise PlaceIdError(f"{temp_id} has no place code")
        validate_location_id(target)
        chosen = shoot_code or row["shoot_code"]
        if not chosen:
            moment = parse_capture(row["captured_at"])
            if moment is None:
                raise PlaceIdError(f"{temp_id} has no verified capture time; pass an explicit shoot_code")
            chosen = shoot_id_for(moment, moment.hour * 4)
        validate_shoot_id(chosen)
        before = {"place_code": row["place_code"], "shoot_code": row["shoot_code"], "original_name": row["original_name"]}
        journal.execute("UPDATE assets SET place_code = ?, shoot_code = ? WHERE temp_id = ?", (target, chosen, temp_id))
        after = {"place_code": target, "shoot_code": chosen, "original_name": row["original_name"]}
        _audit(journal, "regroup", temp_id=temp_id, before=before, after=after, actor=actor, note=reason.strip())
        updated.append(temp_id)
    return {"updated": updated}
