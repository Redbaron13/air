# Operator procedures

## First session

From the repository root, run `./airfile-run demo --open`. The demo uses a temporary store and clears inherited AIRFILE service bindings. Go to **Workflow desk** to see a populated label register, rendered master, client ZIP, protected archive and restore drill. For ongoing work, use a dedicated directory on a local filesystem.

```sh
export AIRFILE_STATE=/srv/airfile/general
./airfile-run desk serve --open
```

Use `./airfile-run desk --state /absolute/path COMMAND` to target another store for one command. Global options come before the stage name. The service opens on **127.0.0.1:8765**. For Windows, launch from Debian in WSL2. Use the Linux filesystem for SQLite. The existing Bun review console on port 3000 serves a different role in AIR media analysis.

## Choose the entry point

| What you have | Where it goes | What proves completion |
|---|---|---|
| Closed scanner session or card | General current intake | A receipt per source path and matching preserved SHA-256 |
| Frozen drive or old folder | Historical lane under a stable source and snapshot key | Source listing compared with stored manifest and exact members restored if protection is being claimed |
| Paper to label before scanning | Workflow desk → Paper labels | Reserved ASN → bound family on first matching scan, or retained void |
| Agency production | Private console on port 8776 under its own OS identity | Separate ORQ receipt per production and OPR verification inside the private boundary |
| Finished client master | General source named `finished-masters` | A reviewed, hash-pinned rendition, approved package, delivery evidence and optional confirmation |
| In-progress revision | Checkout by operation and check in against base | Original retained, revision stored, or conflict preserved for review |
| Existing provider download | `desk cloud-stage` with provider revision and SHA-256 | Exact provider/account/object/revision reused on replay |
| Need only to find or verify an item | General Repository tab or private OPR verification | Match in the correct registry and a fresh byte comparison |

## 1. Receive and route a delivery

A **source** identifies a scanner, camera card origin, account or drive. A **delivery key** identifies one real upstream event. Reuse its key when a worker retries. Assign a different key for a new arrival, including the same attachment arriving on another day.

```sh
./airfile-run desk stage "/mnt/readonly/card" --lane current --source dji-air2s --delivery flight-001
./airfile-run desk stage "/mnt/readonly/old-drive" --lane historical --source wd05 --delivery snapshot-001
./airfile-run desk run --historical
./airfile-run desk status
```

Alternatively write each delivery to `$AIRFILE_STATE/drop/current/SOURCE/KEY.partial/`. Close the files, then rename the directory to `KEY.ready` on the same filesystem. Keep the closed directory immutable. The watcher checks approximately five seconds after the previous cycle. Historical scanning can be enabled independently. If the producer supplies a declared object version and checksum, `cloud-stage` takes a *completed local download* and enforces its identity:

```sh
./airfile-run desk cloud-stage "/incoming/contract.pdf" --provider onedrive --account business --object OBJECT_ID --revision PROVIDER_REV --sha256 EXPECTED_SHA256
```

Stage computes SHA-256 while copying, rehashes the destination, inventories source paths, and publishes a closed manifest by rename. Ingest creates one arrival per batch/path, reuses exact content within the allowed store and retains the source-relative path. The local queue can finish while OCR is still pending. Use the per-file stage, event history and source checksum to answer an operator inquiry.

## 2. Reserve, print, scan and file

December 11, 2026 physical-record rule: inventory existing Paperless ASNs first, pre-reserve serials at label print, and bind on the first verified scan. Production mode refuses a new reservation until `cutover_inventory` is recorded. A reserved serial stays reserved until a barcode scan matches it. Typing a family id does not bind it. Production cutover itself stays off until Kevin approves the paired inventory. See [the December 11 decisions](../DECISIONS-2026-12-11.md).

1. In **Paper labels**, enter a stable label key. For a sheet choose 2–50 labels and a sheet key. Repeating the same key and size returns the same identifiers. A different count requires a new key.
2. Open the printable SVG or **Print unused labels in this series**. Print at actual size. Attach the label, and mark any spoiled unused label **Void**. A series reprint omits bound and void labels. Confirm the physical sheet before sticking labels on originals.
3. Set `AIRFILE_BARCODE_SOURCES` to scanner source slugs. Install Poppler (`pdfinfo`, `pdftoppm`), Pillow and zxing-cpp in the scanner interpreter. Set `AIRFILE_BARCODE_PYTHON` if that interpreter differs from the worker. The scanner processes all pages within its budget, one PDF raster at a time. Default limit is 100 pages, configurable to 1–500 with `AIRFILE_SCAN_MAX_PAGES`. The subprocess also has an elapsed-time limit.
4. Stage one family per document. To require a physical barcode on a watched source, add `--barcode ASN0000042` with the actual reserved serial. A missing expected barcode, multiple ASNs, a voided label or an unknown serial sends the file to review. Other files continue.
5. Same bytes under a bound label reuse the logical operation. Changed bytes under that label in **production mode** wait under **Workflow desk → Held intake**. Compare the staged scan to the existing family and approve its displayed filename, DOCID and digest. Resolve mislabeling before retry. The pilot preserves the v2 automatic-version behavior for staging compatibility.
6. Enable the **Paperless filing** module after reviewed pairing. V01 owns the ASN. Each later version is a separate document with the same family and its own version. Completion requires the remote original SHA-256, operation, version, DOCID and expected ASN to match. The current adapter has a 32 MiB upload limit per document. Keep the large original and review the filing route if exceeded.

An **uncertain** upload may already exist. Use **Find in Paperless**. Retry only after the service confirms a failed task with no resulting document. A known hash identifies bytes and does not establish that a remote filing finished.

## 3. Identify and review media

The AIRFILE TMP command works on a complete batch. Local pilot issuance uses training letters Y/Z and a distinct counter. Production uses the pinned authority. A group holds up to 600 distinct primary files; small groups require an explicit override. Missing capture dates are `00U00`. The client reuses exact primary hashes and correlates sidecars by folder and basename; ambiguous companions stay in review.

```sh
./airfile-run desk identify-media BATCH_UUID --training --force-small
./airfile-run desk compare BATCH_UUID
```

**Image comparison** proposes local still-image pairs with a 64-bit difference hash and similar aspect ratios. Open both thumbnails. Record **Related** or **Distinct** and a reason. Reopen an existing decision explicitly. The threshold is a candidate filter; it has no measured domain accuracy on DJI bursts. Neither choice deletes media.

For EXIF, AI, grouping or website work, set `AIRFILE_ANALYSIS_LIBRARY` to a dedicated absolute AIR library. Select a supported preserved still or video and click **Send to AIR analysis**, or use the CLI:

```sh
./airfile-run desk handoff OPERATION_UUID
./airfile-run media --library "$AIRFILE_ANALYSIS_LIBRARY" prep scan
./airfile-run desk handoff OPERATION_UUID
```

The first call writes a verified disposable input copy. After AIR indexes it, replay returns its temp ID and compiled ID if available. AIR's prep may move its own duplicate input. The AIRFILE original stays under its verified content hash. Run the stages in [the AIR media reference](https://github.com/Redbaron13/air/blob/main/pipeline/README.md) for EXIF, tags, human review, locations, before/after, model candidates, case studies and website manifests. Public-site selection has its own rights workflow. A private delivery approval does not trigger website publication.

To register a stitched or derived product, use `desk product MASTER_OP orthomosaic --parent RECEIPT_1 --parent RECEIPT_2 --crs EPSG:3424 --units "US survey feet" --reason "Reviewed project export"`. Supply the actual CRS and units for the job. Inputs may span batches. Look up the master or contributing receipt to inspect ancestry. This declaration describes an existing master and its sources.

## 4. Edit with a recoverable base

```sh
./airfile-run desk checkout OPERATION_UUID edit-session-01
./airfile-run desk checkin CKO-CODE-C
./airfile-run desk checkin CKO-CODE-C --file renamed-final.tif
```

Edit the returned file under `active/CKO…/`. The checkout manifest records its operation, name and base digest. Check-in stores returned bytes and uses the base revision and hash to update the current head. An unchanged file closes cheaply. If another editor advanced the same head, the later return is retained as a **conflict**. Compare the two copies and check out the current head to resolve it. Explicitly map a renamed file. The revised head is a working revision; stage a reviewed export as a finished master when it is ready for delivery.

## 5. Render, approve and deliver

Turn on **Render finished masters** to enqueue eligible media from the `finished-masters` source. Other sources can stay catalogued or be selected manually. The standard preset makes a JPEG still or silent H.264 preview up to 1920 pixels wide. FFprobe checks the output streams and location/serial tags. Review visible addresses, faces, signs and the actual output. Use this preset only for a preview contract. Mapping, scientific rasters, inspection metadata and audio-preserving masters need a matching deliverable policy.

For a video select **Extract IVIDs**. The worker indexes the original selected video stream, chooses the applicable default times (poster, 5 s, 10 s, 30 s, 60 s, start, midpoint, 90%), and records frame index, stream, PTS and time base. Aliases pointing to the same frame share the output file. Frame indexing is bounded to one-hour inputs.

Select reviewed renditions, enter a client job key, then **Approve selected files for client**. Approvals bind to exact hashes. Use an optional, stable **release key** for a deliberate reissue of the same selection. The ZIP contains a manifest and SHA-256 for each selected rendition. **Get link** issues a signed, expiring download. **Block delivery** revokes affected existing sets. Clearing the block requires fresh approval for a new set. **Revoke** disables future requests.

Run `./airfile-run gateway --port 8777 --console-port 8765` behind a dedicated TLS endpoint and configure the general console with `AIRFILE_DELIVERY_ORIGIN`. The gateway serves signed package paths. Record an actual handoff using `desk dispatch JOB_ID ATTEMPT_KEY confirmed PROVIDER_RECEIPT` or record `uncertain` when a provider has not confirmed. Building a ZIP or generating a link does not prove client receipt.

## 6. Work a private OPRA production

Set a separate `AIRFILE_OPRA_SECRET`. Use owner-only storage under the private service identity, with a separately scoped issuer command. Register the request key and agency in the private console, or run:

```sh
./airfile-run private --root /srv/opra request request-001 Example-Agency
./airfile-run private --root /srv/opra receive ORQ-CODE production-01 /private/download --sender "Agency records office"
./airfile-run private --root /srv/opra verify OPR-CODE
```

A watcher accepts closed folders under `intake/ORQ/DELIVERY.ready/`. A repeated production is idempotent. December 11, 2026 OPRA rule: one OPR is issued per received production, and the bytes are stored once under their SHA-256. The same bytes from two requests keep two receipts, two OPRs, and one shared content digest. Manual receive can record the sender; a watcher receipt without a supplied sender preserves the request, agency, path, production and time without inferring a person. The private request page can rehash the object and list that production's receipts. Enter confirmed due dates, extension reasons and closure decisions. Review the tracking history. Use the private recovery procedure for this store. General repository lookup does not search it. This rule does not activate production cutover.

## 7. Archive, protect, verify

Seal a fully reconciled batch. Set the highest member classification. A restricted batch can go to tier A. An ordinary batch can use A or B. Automatic designation uses source slugs `archive-restricted` and `archive-ordinary`; automatic protection sends them to A and B respectively. Enable automation only after verifying those source assignments.

Source retirement stays blocked for operators and bots unless every file in the manifest has a SHA-256 backup and a verified offsite restore readback. The human admin `KevinBaron` can use the interactive break-glass action only after the three warnings and the manifest-bound confirmation. Bots, service accounts, and the HTTP desk cannot. The audit table is append-only. See [the December 11 decisions](../DECISIONS-2026-12-11.md).

Before a drill, read the ARC, target identity, tier and full digest. In production the designated approver supplies the independent restore credential, then authorizes a new drill key. The worker checks its recorded decision, verifies the protected archive and manifest, restores to new scratch, and rehashes every member. Repeating a drill key reuses existing evidence. A new drill gets a fresh key. `desk coverage BATCH_UUID /readonly/original-source` compares the exact present source, identifies the protected generation and reports whether a qualifying drill is within 35 days. A newly added source path or a mismatched hash invalidates coverage. See [recovery policy](Recovery.md).

For an as-received ZIP use `desk inspect-container RECEIPT_UUID`. The command verifies the stored object and distinguishes encryption, unreadable/damaged structure and a successful CRC inspection. Inspection is bounded to 10,000 entries and 512 MiB expanded size. To expand an inspected ZIP, run `desk expand RECEIPT_UUID OPERATION_KEY`. Members enter a new closed delivery. Repository lookup by that delivery or parent receipt shows the link. The original stays intact.

## Troubleshooting

| What the operator sees | What to do |
|---|---|
| No arrivals | Check the source/lane, closed `.ready` name, enabled module, service heartbeat and source permissions. Click **Scan backlog once** for historical intake. |
| Held intake or wrong label | Inspect its path, reason and original. Fix the producer, decoder or reservation. Recheck the held item. Approve a changed version only after checking the family. |
| Issuer unavailable or ledger stale | Pause new IDs. Restore the pinned issuer and independent ledger mount. Reconcile before resuming. |
| Failed render | Verify the preserved bytes and inspect codec/stream readability. A corrupt file stays visible as a failed job. Other queued jobs continue. |
| Failed copy or restore | Check selected target ID, free space and protected digest. Try another verified generation if the copy is damaged. Preserve the failed job evidence. |
| Repository lookup finds nothing | Use exact source-relative filename, basename, batch delivery key, receipt, operation, DOCID, TMP, WEBID, ARC or complete SHA-256. Private OPR lookups belong in the private console. |
| Local revision differs from GitHub | Compare the displayed commits and dirty release files. Review changes in a fresh worktree before switching versions. |
| Need debugging detail | Use **Events**, per-job error and correction hints, `desk status`, and `doctor --online`. For a CLI traceback set `AIRFILE_DEBUG=1`. Restrict debug output to the appropriate account. |
