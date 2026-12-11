# AIRFILE setup reference

For release 3.0.0, start with the [operator procedures](../docs/AIRFILE/Procedures.md) and [production recovery policy](../docs/AIRFILE/Recovery.md). The staging examples below also support older prototype clients.

AIRFILE inventories deliveries, preserves source bytes, tracks work across retries, and files eligible documents in Paperless. The prototype is a single-user, local-only application for staging. The console and its worker share one SQLite registry. Closing the browser leaves the worker running while the server process is alive.

## Open the populated workflow desk

With Python 3.11+, FFmpeg and ffprobe on your PATH, run `python3 demo_workflows.py --open` and select **Workflow desk**. This creates disposable demo state with a reserved label, rendered master, client set, sealed archive, test backup and completed restore. Restarting creates a new example. The persistent pilot below starts empty. See [WORKFLOW-GUIDE.md](WORKFLOW-GUIDE.md) for deployment, control points and tests.

## Start on the Mac or Debian/WSL

Requires Python 3.11 or later. The AIRFILE application uses the standard library. Extract the ZIP and open **Start-AIRFILE.command** on macOS, or run the following inside the extracted directory.

    python3 airfile.py serve --open

Open http://127.0.0.1:8765. Click **Load sample deliveries**, then **Scan backlog once**. The demo produces four receipts for three distinct byte sequences. Current intake runs by default. Historical intake can run once or continuously. A local document in **ready** is waiting for Paperless filing. Select an item for its digest, IntakeTag, operation, family, and external task. Select **Review → Keep local** to preserve the unknown demo file and record that decision. The independent **Events** view retains the sequence of actions.

Data lives under `pilot-state/` alongside the code by default. Set `AIRFILE_STATE` or supply `--state /absolute/path` before a subcommand to choose another local directory. SQLite stays on a local disk. Run one console per state directory. The prototype retains staged copies and preserved objects; size the pilot for both. Keep this synthetic pilot separate from production identifiers.

## Two real intake routes

| Route | How it starts | What follows |
|---|---|---|
| Historical drive or document folder | Stage a read-only source with a stable source slug and delivery key. Use **Scan backlog once**. | Inventory, copy, compare source/destination SHA-256, seal the manifest, record every arrival, route records and media. Repeating the same delivery preserves the receipt count. A changed manifest under the same key raises an error. |
| Upcoming scanner or camera delivery | A producer writes a complete delivery under `pilot-state/drop/current/<source>/<key>.partial/`, closes it, then renames that directory to `<key>.ready` on the same filesystem. | The running worker detects it on the next pass (five seconds between completed passes). The next delivery gets a fresh key even when it contains the same attachment. A source configured for flat-file output needs a small producer adapter to create completed batch directories. |

After marking a directory ready, treat it as immutable. New or corrected files require a new delivery key. A source slug identifies a stable origin, such as `dr-c225-01` or `dji-air2s-card-a`. A delivery key identifies one scan session, card unload, source snapshot, or external production. Two distinct receipts with identical names and bytes still need different delivery keys. Assign a different key only when the arrival is genuinely new.

    python3 airfile.py stage "/path/to/old-files" --lane historical --source drive-wd05 --delivery snapshot-001
    python3 airfile.py run --historical
    python3 airfile.py status

For example, a 2023 drone card staged today gets today's arrival time. The manifest preserves its relative camera paths. Production EXIF capture time and project dates are separate metadata fields to add; the prototype does not infer them. A TIFF scanner export and a TIFF drone image require different routing policies; this prototype catalogs TIFF/JPEG as media. Export scans to PDF for the tested Paperless workflow.

A historical scan, a new signed revision, and a second copy of the original can create three arrivals and two Paperless documents. To mark a single-file delivery as a new version of a known family:

    python3 airfile.py stage "/path/to/revised-file-folder" --lane current --source dr-c225-01 --delivery scan-002 --family DOC-0000001-H

Use a DOCID actually present in the pilot. Family assignment is explicit. The prototype does not guess whether a similar-looking document is a revision. Unassigned records default to new families; exactly repeated record bytes from the same source reuse the existing operation. Cross-source duplicates can require review. Files are classified by extension in this prototype. PDF/TXT/CSV route to Paperless, supported media and sidecars stay local, and other types enter review.

## Pair an isolated Paperless installation

The verified stack was Paperless-ngx 3.5.1 with API version 9, a real worker, local Redis and SQLite. The AIRFILE adapter sends a token-authenticated multipart upload, saves the returned task ID, polls until consumption finishes, reads document metadata, downloads the **original**, and compares SHA-256. V01 receives the ASN. Later versions are separate Paperless documents with the same DOCID and their own version field. The local family is searchable using those fields; automatic Paperless Document Link population is future work.

For an empty staging target, follow the steps below. For a **populated** staging clone, use the reviewed inventory and external-authority procedure in the workflow guide. The default local authority and numbers are disposable.

1. Start a staging instance with its own database, media, consume folder and credentials. An optional Compose definition is included. It binds only to loopback and uses named staging volumes. Its Compose syntax was validated; integration tests used the same application release running natively. With Docker running, generate a unique persistent staging key, store it locally and keep it for restarts.

       umask 077
       python3 -c 'import secrets;print("AIRFILE_LAB_SECRET="+secrets.token_urlsafe(48))' > .env.staging
       docker compose --env-file .env.staging -f compose.staging.yaml up -d
       docker compose --env-file .env.staging -f compose.staging.yaml exec paperless python manage.py createsuperuser

   Generate the key file once. At http://localhost:18762 create the fields and service account. On a different machine, use HTTPS or a loopback SSH tunnel to the staging server.
2. Create three **Text** custom fields named exactly **AIRFILE DOCID**, **AIRFILE Version**, and **AIRFILE Operation**. Create a dedicated account with document view/add/change, custom-field view, and task view permissions. Grant visibility of its uploaded documents and the fields. Generate its API token in the Paperless profile. Keep automatic ASN assignment and barcode rewriting disabled in this isolated test.
3. Export the base URL and service token in the same Terminal session used to launch AIRFILE. The example uses a hidden prompt and avoids saving the token in shell history.

       export AIRFILE_PAPERLESS_URL=http://localhost:18762
       export AIRFILE_PAPERLESS_TOKEN="$(python3 -c 'from getpass import getpass; print(getpass("Staging Paperless token: "))')"
       python3 airfile.py preflight
       python3 airfile.py serve --open

   If a console was already running without those variables, stop that console with Ctrl+C and restart it from this session. Enable **Paperless filing**. The token stays server-side. Enabling the module releases queued eligible records in this pilot to the configured target. **Media catalog** only changes the local media processing stage. Pausing discovery affects new work on the next worker pass.
4. On a fresh target, the included acceptance test can exercise the actual adapter instead of the interactive demo. Run it **before** using the target for other documents.

       python3 test_paperless.py --empty-staging --state ./acceptance-state
       python3 airfile.py --state ./acceptance-state serve --open

   The test files include an agreement, its text-bearing PDF revision and a raster-only scan. A successful run verifies four arrivals, three remote documents, the V01-only ASN rule, original hashes, and recognized OCR text. Use the same state afterward. For local regression tests run `python3 -m unittest -v test_prototype`.

## State, retries and review

| State | What happened | Next action |
|---|---|---|
| ready | Source and preserved bytes matched. A downstream operation is waiting. | Its enabled module takes the work automatically. |
| submitted | Paperless returned a task UUID. | The worker polls and verifies the resulting document. |
| filed | Remote original SHA-256, operation, DOCID, version and expected ASN all matched. | View the receipt or continue downstream. |
| uncertain | A submission started, but AIRFILE has no confirmed response. | **Find in Paperless** searches the operation field and verifies any unique match. If no match appears, inspect the remote task queue; a second upload is held. |
| review | Unsupported format, terminal remote failure or verification error. | Preserve an unknown file locally, reconcile an external match, or retry a confirmed failed upload after correcting the cause. |
| preserved | Local media was catalogued, or the operator elected local preservation. | Remains available with its receipt and content digest. |

The processing queue shows up to 300 recent receipts, 100 events and 50 deliveries. The database retains older rows. A delivery progress bar measures verified local arrivals. It can reach 100% while a document is still OCRing. Inspect the per-file state for filing completion. If an error blocks a file, the worker retains the last error and continues with other deliveries. An operator can authorize an archive restore from the Workflow desk. Source retirement and public publication remain separate deployment decisions.

## Repository and identifier design

Keep **one code repository** for the worker, Paperless adapter, frontend, schemas, migrations and synthetic tests. Keep **one local operational registry** for arrivals, content references, domain IDs, external IDs, operations, manifests and events within an access boundary. Paperless remains the record repository and full-text search surface. Its internal document ID is a mapping and can change after reimport. The private OPRA worker keeps its request, receipt and content stores separate.

| Identifier or mapping | Cardinality and purpose |
|---|---|
| Source slug + delivery key | Stable upstream source and one real-world delivery. In the prototype, lane/source/delivery identifies a batch. Reroutes across lanes must preserve the producer receipt or be treated as a new arrival. |
| IntakeTag | One internal UUIDv7 per file arrival. A rescan of the same closed batch reuses the existing receipt. |
| content_id | SHA-256 of bytes. Exact duplicate detection and integrity verification. |
| Operation ID | One durable internal UUIDv7 per logical unit of work. Its filing operation survives queue restarts and remote timeouts. It also identifies the Paperless submission. |
| DOCID / version / ASN | Human document family, revision label, and physical paper reference. V01 owns the ASN; later revisions retain the DOCID. December 11, 2026: inventory Paperless ASNs first, pre-reserve the serial at label print, and bind it on the first verified scan. |
| OPR | One private record per received production. Member bytes are deduplicated by SHA-256 underneath. |
| Place code / shoot code | Public `location_id` and sequential `shoot_id` live on the media-review catalog and the AIR journal (`place_code`, `shoot_code`). They are not DOC, ASN, or OPR values, and assigning them does not change `AIRFILE_MODE`. |
| External mapping | Store target instance, API task UUID, remote document ID, verified digest and time. Archive jobs also retain the target UUID, protected digest and scratch restore evidence. |

Production additions worth making are a versioned source-profile table (owner, domain, connector, routing rules and permissions), a workflow-definition table, and a bounded retry/event journal. Keep these in the operational registry; introduce separate databases only for a concrete access or ownership boundary. Preserve existing AIRFILE identifiers for TMP, WEBID, ORQ, OPR and ARC.

## Installation and production acceptance

Follow the [workflow guide](WORKFLOW-GUIDE.md) for production ID reconciliation, preprinted barcodes, OPRA isolation, media delivery, backup targets and restore authorization. The guide identifies what still needs a site-specific test.

References: [Paperless REST API](https://docs.paperless-ngx.com/api/), [Paperless configuration](https://docs.paperless-ngx.com/configuration/), [Paperless-ngx 3.5.1 source](https://github.com/paperless-ngx/paperless-ngx/tree/v3.5.1).
