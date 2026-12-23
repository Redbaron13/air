> [!WARNING]
> **RETIRED (Dec 21, 2026):** The PR #17 `PP-` identifier repository format documented below was retired into the read-only `expired` schema. `PP-` is now exclusively for merged **website PPIDs** (6-digit `SEQ`), and pipeline tracking uses **`TT-ID`** (`TT{L}{NNNN}-{VVV}{RRRRRR}-{C}`, ISO 7064 Mod 37,36). See [`docs/AIRFILE/Start-Here.md`](../Start-Here.md).

# Pre-Pipeline Permanent (`PP-`) Identifier System & Repository

**Effective:** December 12, 2026  
**Prefix Rule:** Every pre-pipeline permanent identifier generated across AIR, `media-review`, and AIRFILE is **hard-encoded with `PP` at the front** (`PP-...`).

---

## 1. Design & Format Specification

### Code Modules
- **AIR Pipeline (`pipeline/air/pp_ids.py`):**
  - `PP_PREFIX = "PP"` (hard-encoded constant)
  - `build_pp_id(kind, *, project="GEN", place="0000", shoot="00000", seq=1, sha256=None, unique=None) -> str`
    - Format: `PP-<PROJECT>-<PLACE>-<SHOOT>-<KIND_CODE><SEQ4>-<TAIL6>`
    - Example: `PP-AA-0000-261211-PHO0001-U9YT`
  - `ensure_pp_prefix(raw_id: str) -> str`: guarantees any pre-pipeline permanent identifier starts with `PP-`.
  - `validate_pp_id(value: str) -> str`: strictly rejects any value not starting with `PP` (`ValueError`).
- **Myra Media Review (`media-review/lib/catalog.py` & `bin/media-review`):**
  - `mint-ppid --owner-myra [--item ITEM_ID] [--actor myra] [--json]`
  - Populates `media_items.pp_id` (`PP-...`), logs an immutable `audit_log` entry, and writes `exports/identifier-repository.json`.
- **AIRFILE Registry (`airfile/repository.py`):**
  - `export_identifiers(root)` writes `<AIRFILE_STATE>/identifier-repository.json` mapping every `issued`, `labels`, and `media_ids` code (`DOC-...`, `WEB-...`, `ARC-...`, `ORQ-...`, `OPR-...`, `CKO-...`, `TMP-...`) to its `PP-` pre-pipeline link (`PP-<code_or_prefix>`).

---

## 2. Central Identifier Repository Persistence

All generated identifiers are stored in **three synchronized layers**:
1. **SQLite Journal (`Database/tempID.db` -> table `identifier_registry`):**
   - Columns: `id_value` (PK), `id_kind` (`pp_id`, `temp_id`, `keyframe_id`, `location_id`, `place_code`, `shoot_code`, `compiled_id`, `copy_id`), `pp_id`, `temp_id`, `compiled_id`, `sha256`, `source_system`, `metadata_json`, `created_at`.
2. **PostgreSQL (`pipeline/sql/init_schema.sql` -> table `identifier_registry`):**
   - Synced automatically by `pipeline/air/sync.py` and `R2DatabaseConnection.sync_to_database()`.
3. **JSON Repository Files:**
   - AIR pipeline: `<AIR_LIBRARY>/exports/identifier-repository.json` (exported automatically during `prep scan`, `id`, and `./airfile-run media ids export`)
   - Media review: `media-review/exports/identifier-repository.json` (exported during `mint-ppid`)
   - Optional external mirror: set `AIR_IDENTIFIER_REPO_PATH=/path/to/vault/identifier-repository.json`
   - Verified sample snapshot in this vault: [identifier-repository-sample.json](results/identifier-repository-sample.json)

---

## 3. CLI Usage & Debugging

```sh
# List all persisted identifiers in an AIR library
./airfile-run media --library /srv/media-pipeline/airfile/analysis ids list

# Export identifier repository JSON (optionally mirrored to Obsidian vault)
./airfile-run media --library /srv/media-pipeline/airfile/analysis ids export \
  --out /mnt/c/Users/kevin/Downloads/AIRFILE-Obsidian-Project/AIRFILE/results/identifier-repository-live.json

# Mint PP- IDs in Myra media-review catalog
python3 media-review/bin/media-review --db-dir ./media-review mint-ppid --owner-myra --json
```
