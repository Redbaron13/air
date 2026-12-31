"""Assign, reuse, and regroup location_id and shoot_id. File bytes stay where they are."""

from __future__ import annotations

import place_ids as ids

import catalog as C


def _taken_locations(conn) -> set[str]:
    return {row["location_id"] for row in conn.execute("SELECT location_id FROM place_locations")}


def _location_by_id(conn, location_id: str):
    row = conn.execute("SELECT * FROM place_locations WHERE location_id = ?", (location_id,)).fetchone()
    while row and row.get("merged_into"):
        row = conn.execute("SELECT * FROM place_locations WHERE location_id = ?", (row["merged_into"],)).fetchone()
    return row


def _location_by_key(conn, key: str):
    if not key:
        return None
    row = conn.execute("SELECT * FROM place_locations WHERE normalized_key = ?", (key,)).fetchone()
    while row and row.get("merged_into"):
        row = conn.execute("SELECT * FROM place_locations WHERE location_id = ?", (row["merged_into"],)).fetchone()
    return row


def _register_location(conn, location_id: str, label: str, key: str) -> None:
    kind = ids.location_type(ids.validate_location_id(location_id))
    conn.execute(
        "INSERT INTO place_locations(location_id, normalized_key, location_label, pattern_type, created_at) VALUES (?,?,?,?,?)",
        (location_id, key or location_id.casefold(), label or location_id, kind, C.utc_now()),
    )


def _shoots_for(conn, location_id: str, year: int) -> list[str]:
    rows = conn.execute(
        "SELECT shoot_id FROM place_shoots WHERE location_id = ? AND year = ?",
        (location_id, year),
    ).fetchall()
    return [row["shoot_id"] for row in rows]


def _rebalance(conn, location_id: str, actor: str) -> None:
    rows = _dated_rows(conn, location_id)
    if not rows:
        return
    moments = [ids.parse_capture(row["capture_datetime"]) for row in rows]
    codes = ids.shoot_ids_for_moments(moments)
    _apply_shoot_codes(conn, location_id, rows, moments, codes, actor)


def _remember_shoot(conn, location_id: str, shoot_id: str, year: int) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO place_shoots(location_id, shoot_id, year, created_at) VALUES (?,?,?,?)",
        (location_id, shoot_id, year, C.utc_now()),
    )


def _matching_shoot(conn, location_id: str, capture: str | None, year: int) -> str | None:
    if ids.parse_capture(capture) is None:
        return None
    rows = conn.execute(
        """SELECT m.shoot_id, m.capture_datetime FROM media_items m
           WHERE m.location_id = ? AND m.shoot_id IS NOT NULL AND m.capture_datetime IS NOT NULL""",
        (location_id,),
    ).fetchall()
    for row in rows:
        if ids.calendar_year(row["capture_datetime"]) != year:
            continue
        if ids.is_legacy_shoot(row["shoot_id"]):
            continue
        if ids.same_visit(capture, row["capture_datetime"]):
            return row["shoot_id"]
    return None


def _dated_rows(conn, location_id: str) -> list[dict]:
    rows = []
    for row in conn.execute(
        "SELECT item_id, capture_datetime, shoot_id, file_path FROM media_items WHERE location_id = ?",
        (location_id,),
    ):
        if ids.is_legacy_shoot(row["shoot_id"]):
            continue
        if ids.parse_capture(row["capture_datetime"]) is None:
            continue
        rows.append(row)
    return rows


def _apply_shoot_codes(conn, location_id: str, rows: list[dict], moments: list, codes: list[str], actor: str) -> None:
    for row, code in zip(rows, codes):
        year = ids.calendar_year(row["capture_datetime"]) or moments[0].year
        _remember_shoot(conn, location_id, code, year)
        if row["shoot_id"] == code:
            continue
        before = {"location_id": location_id, "shoot_id": row["shoot_id"], "file_path": row["file_path"]}
        conn.execute(
            "UPDATE media_items SET shoot_id = ?, updated_by = ?, updated_at = ? WHERE item_id = ?",
            (code, actor, C.utc_now(), row["item_id"]),
        )
        C._audit(
            conn, "shoot-order", item_id=row["item_id"], before=before,
            after={"location_id": location_id, "shoot_id": code, "file_path": row["file_path"]},
            note="capture order", actor=actor,
        )


def _assign_shoot(conn, location_id: str, fields: dict) -> None:
    explicit = fields.get("shoot_id")
    if ids.is_legacy_shoot(explicit):
        return
    if explicit:
        ids.validate_shoot_id(explicit)
        moment = ids.resolve_timestamp(fields.get("capture_datetime"))
        if moment is None:
            # Decision 8A: do not invent a shoot year from ingestion time.
            fields["review_status"] = "needs-recheck"
            fields["qc_status"] = "review"
            return
        _remember_shoot(conn, location_id, explicit, moment.year)
        return
    moment = ids.resolve_timestamp(fields.get("capture_datetime"))
    if moment is None:
        # Decision 8A: do NOT invent a shoot_id from file mtime or ingestion time.
        fields["shoot_id"] = None
        return
    rows = _dated_rows(conn, location_id)
    moments = [ids.parse_capture(row["capture_datetime"]) for row in rows] + [moment]
    codes = ids.shoot_ids_for_moments(moments)
    _apply_shoot_codes(conn, location_id, rows, moments, codes[:-1], "myra")
    fields["shoot_id"] = codes[-1]
    _remember_shoot(conn, location_id, codes[-1], moment.year)


def assign_fields(conn, fields: dict) -> dict:
    """Fill location_id and, when shoot_id is empty, the capture-day shoot code."""
    label = fields.get("location_label")
    requested = fields.get("location_id")
    key = ids.normalize_location_key(label or "")
    if not requested and not key:
        return fields
    if requested:
        ids.validate_location_id(requested)
        current = _location_by_id(conn, requested)
        if current is None:
            if requested in _taken_locations(conn):
                raise C.CatalogError(f"location_id already exists: {requested}")
            _register_location(conn, requested, label or requested, key or requested.casefold())
            current = _location_by_id(conn, requested)
        elif key and current["normalized_key"] != key and not current.get("merged_into"):
            # The supplied code wins. The label is an alias only when it is new.
            pass
        location_id = current["location_id"]
    else:
        current = _location_by_key(conn, key)
        if current is None:
            location_id = ids.generate_location_id(_taken_locations(conn))
            _register_location(conn, location_id, label, key)
        else:
            location_id = current["location_id"]
    fields["location_id"] = location_id
    _assign_shoot(conn, location_id, fields)
    return fields


def _items(conn, item_ids: list[str]) -> list[dict]:
    rows = []
    for item_id in item_ids:
        row = conn.execute("SELECT * FROM media_items WHERE item_id = ?", (item_id,)).fetchone()
        if not row:
            raise C.CatalogError(f"item not found: {item_id}")
        rows.append(row)
    return rows


def regroup_items(paths, item_ids: list[str], *, location_id: str | None = None, shoot_id: str | None = None,
                  actor: str = "myra", reason: str = "") -> dict:
    if not item_ids:
        raise C.CatalogError("regroup needs at least one item")
    if not reason.strip():
        raise C.CatalogError("a regroup needs a reason")
    if location_id:
        ids.validate_location_id(location_id)
    conn = C.connect_rw(paths)
    updated = []
    try:
        with C.owner_write(conn):
            rows = _items(conn, item_ids)
            for row in rows:
                before = {key: row[key] for key in ("location_id", "shoot_id", "location_label", "file_path")}
                target = location_id or row["location_id"]
                if not target:
                    raise C.CatalogError(f"{row['item_id']} has no location_id to keep")
                if _location_by_id(conn, target) is None:
                    label = row["location_label"] or target
                    _register_location(conn, target, label, ids.normalize_location_key(label) or target.casefold())
                chosen = shoot_id or row["shoot_id"]
                if ids.is_legacy_shoot(chosen):
                    chosen = None
                if chosen:
                    ids.validate_shoot_id(chosen)
                    year = ids.calendar_year(row["capture_datetime"])
                    if year is None:
                        raise C.CatalogError(f"{row['item_id']} has no verified capture time; cannot assign a shoot year")
                    _remember_shoot(conn, target, chosen, year)
                else:
                    placeholder = {"capture_datetime": row["capture_datetime"], "file_path": row["file_path"], "shoot_id": None}
                    _assign_shoot(conn, target, placeholder)
                    chosen = placeholder["shoot_id"]
                conn.execute(
                    "UPDATE media_items SET location_id = ?, shoot_id = ?, updated_by = ?, updated_at = ? WHERE item_id = ?",
                    (target, chosen, actor, C.utc_now(), row["item_id"]),
                )
                after = conn.execute("SELECT location_id, shoot_id, location_label, file_path FROM media_items WHERE item_id = ?", (row["item_id"],)).fetchone()
                if after["file_path"] != before["file_path"]:
                    raise C.CatalogError("regroup must not change the source path")
                C._audit(conn, "regroup", item_id=row["item_id"], before=before, after=dict(after), note=reason.strip(), actor=actor)
                updated.append(row["item_id"])
    finally:
        conn.close()
    return {"ok": True, "updated": updated, "location_id": location_id, "shoot_id": shoot_id}


def merge_locations(paths, source_id: str, target_id: str, *, actor: str = "myra", reason: str = "") -> dict:
    if not reason.strip():
        raise C.CatalogError("a merge needs a reason")
    ids.validate_location_id(source_id)
    ids.validate_location_id(target_id)
    if source_id == target_id:
        raise C.CatalogError("choose two different location ids")
    conn = C.connect_rw(paths)
    moved = []
    try:
        with C.owner_write(conn):
            source = _location_by_id(conn, source_id)
            target = _location_by_id(conn, target_id)
            if source is None or target is None:
                raise C.CatalogError("both locations must already exist")
            rows = conn.execute("SELECT * FROM media_items WHERE location_id = ?", (source["location_id"],)).fetchall()
            for row in rows:
                before = {"location_id": row["location_id"], "shoot_id": row["shoot_id"], "file_path": row["file_path"]}
                conn.execute(
                    "UPDATE media_items SET location_id = ?, updated_by = ?, updated_at = ? WHERE item_id = ?",
                    (target["location_id"], actor, C.utc_now(), row["item_id"]),
                )
                C._audit(conn, "merge-locations", item_id=row["item_id"], before=before,
                         after={"location_id": target["location_id"], "shoot_id": row["shoot_id"], "file_path": row["file_path"]},
                         note=reason.strip(), actor=actor)
                moved.append(row["item_id"])
            _rebalance(conn, target["location_id"], actor)
            conn.execute("UPDATE place_locations SET merged_into = ? WHERE location_id = ?", (target["location_id"], source["location_id"]))
            C._audit(conn, "merge-locations", before={"location_id": source["location_id"]},
                     after={"location_id": target["location_id"]}, note=reason.strip(), actor=actor)
    finally:
        conn.close()
    return {"ok": True, "moved": moved, "into": target_id}
