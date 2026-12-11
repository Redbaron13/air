# Workflow prototype v2 reference

This is the December 8 baseline and its historical test evidence. For release 3.0.0, use the [current procedures](../docs/AIRFILE/Procedures.md), [acceptance register](../docs/AIRFILE/Acceptance.md), and [new measurements](../docs/AIRFILE/Stress-Report.md).
## Try the complete operator loop

Extract the ZIP and open a terminal in the folder containing `airfile.py`. On macOS or Debian/WSL use Python 3.11 or newer and install FFmpeg with ffprobe and libx264 support. The sample desk works with all external services disconnected.

```sh
python3 demo_workflows.py --open
```

Choose **Workflow desk**. Reserve a label using a stable key, open its printable SVG, then click **Reserve ASN** with the same key. The same serial returns. Open a rendition, select it, enter a job name and approve the client ZIP. Under **Archive and restore**, inspect the target and authorize a scratch restore. Each operation has its own job record. The sample drive is a directory on the same machine. Stopping the demo discards its temporary state. For a persistent pilot use `python3 airfile.py --state /absolute/path/to/pilot serve --open`.

## How files move

```mermaid
flowchart TD
    H[Historical snapshot] --> I[Stage and hash]
    N[Closed scanner or camera batch] --> I
    I --> R{Route by source and type}
    L[Reserved paper label] --> D[Resolve document family]
    R -->|Record| D
    D --> P[File and verify Paperless original]
    R -->|Finished master| M[Render verified preview]
    M --> S[Operator approves selects]
    S --> G[Signed client ZIP]
    I -->|Complete classified batch| A[Seal archive]
    A --> B[Copy to allowed target]
    B --> T[Authorize and verify scratch restore]
    O[Private agency production] --> Q[Private request and receipt register]
```

| Component | Automatic work | Decision or outstanding dependency |
|---|---|---|
| Intake | Polls closed batches. Keeps a receipt per arrival, stores exact content by hash and holds an affected file for review. | The scanner/card/drive adapter must close each delivery. Apply a stable source and delivery key. |
| IDs and Paperless | Pinned authority issues by operation key. Paperless tasks are polled and downloaded originals compared. | Complete the existing ID inventory and pair a clone. Review uncertain uploads. |
| Paper | A matching reservation binds to the document family. Only V01 receives the Paperless archive serial number. | Print and attach the correct label. Multiple or unreserved identifiers require review. |
| OPRA | Private watcher imports request-scoped productions, deduplicates content and records separate arrivals. | Enter the agency, confirmed due date and closure. No statutory deadline calculation or outbound alerts. |
| Media | Eligible finished masters can automatically queue a JPEG or H.264 preview. | Review the actual rendition, set client restrictions and approve selected hashes. |
| Archive | A complete classified batch can seal automatically and copy to its allowed tier. | Authorize a restore against the specified target and digest. Drive reuse is outside this workflow. |

A delivery key represents one upstream event. Reusing it on a rerun preserves receipts. Use a new key for a genuinely new arrival, even when its contents match. For historical data, stage a closed snapshot and run `python3 airfile.py run --historical`. Current producers finish under `drop/current/<source>/<delivery>.partial`, close the files and rename that directory to `<delivery>.ready`. The frontend enables or pauses each module. The process must remain running. Use an OS supervisor with restart and host-mount checks for unattended operation. The pilot scans every five seconds while active. The timed schedule in the design is a deployment setting still to add.

## Connect the ID authority and Paperless

1. Collect a **complete** issuance inventory, including active and trashed Paperless records, unused printed labels, retired serials, prior private IDs, WEBIDs and archives. Inventory a clone using the URL, token and three text fields in README. Run `python3 cutover.py inventory reviewed.json`. Check the account can see every owner and the trash. Paperless cannot enumerate physical labels. Freeze other allocators and intake writers during final pairing.
2. Use one authority on the NAS-local filesystem. SQLite over SMB is unsuitable for this design. The supplied `bamid.py` is a reference service for five namespaces. An existing production executable needs a compatible adapter for protocol 1, authority UUID, replay by operation key, check-letter validation and inventory coverage. Validate it in a clone first. Do not initialize another competing production counter.
3. For a **new reference authority**, prepare reviewed JSON with arrays named `record`, `opra-request`, `opra-record`, `archive`, and `webid`. Values are the complete checked ID strings. Run the following on the issuer host. It creates a new database, seeds the counters, and prints the authority UUID.

   ```sh
   python3 bamid.py --db /absolute/local/issuer.sqlite init --inventory complete.json
   ```

4. Configure a fresh AIRFILE state with the returned UUID in `AIRFILE_BAMID_ID`. Set `AIRFILE_BAMID_COMMAND` to a JSON argument array. A single-host example is `["python3","/opt/airfile/bamid.py","--db","/srv/airfile/issuer.sqlite","rpc"]`. Across hosts the client can use a fixed SSH command invoking that same RPC through a narrowly scoped service identity. The issuer request contains an opaque operation digest and the kind. The principal, transport, mount survival and matching authority UUID still need validation on bamnas. An unavailable authority pauses new issuance. A pilot already using local IDs needs reconciliation and a fresh client.
5. On the same reviewed clone, run `python3 cutover.py pair --state /absolute/new-state --reviewed reviewed.json`. This compares a fresh inventory against the reviewed one and checks authority coverage. Tagged active families with a V01 are adopted with their existing revision floor. Untagged historical records keep their serials reserved. Historical byte-level dedup against those external rows requires additional migration. Confirm no other app assigns ASNs independently. Set a unique `AIRFILE_OPERATOR_SECRET`, then start the general console against this state. Its username is `operator`.
6. Save authority snapshots and a separate, current issuance ledger. The commands are `snapshot <new-path>` and `ledger`, with `--db <path>` before the subcommand. A generated snapshot starts locked. After recovery, supply the complete independent ledger, including every mapping issued after that snapshot, and the complete inventory to `reconcile --ledger <file> --inventory <file>`. Repeat with `--commit` after review. Retire the previous writer before promotion. Restore locking is enforced for snapshots made by the tool. Raw disk rollback, high availability, automatic independent ledger replication and full TMP/CKO issuance require additional operations work.

## Print, scan and version a document

Reserve from the desk or use `python3 airfile.py workflow '{"action":"reserve","key":"box-03-label-017"}'`. Open the label and print it at actual size. Log voids for spoiled labels. Use scanner PDFs with one document family per closed file. In the scanner worker environment configure the source slug(s) in `AIRFILE_BARCODE_SOURCES`. Install Poppler for `pdftoppm`, and install Pillow and zxing-cpp in a Python environment. Set `AIRFILE_BARCODE_PYTHON` to its interpreter. Keep competing Paperless barcode rewriting/auto-ASN assignment disabled on the staging target used for this workflow.

A repeated scan with exactly the same bytes reuses its existing operation. A changed PDF with a bound barcode creates another version, even if only the scanner compression changed. A misapplied valid label can therefore join the wrong family. Check physical labels and use operator review before filing where that distinction matters. Unlabeled scanner files can enter as new families unless an explicit expected barcode is provided. Run a printed-label trial on each DR-C225 at the intended size before enabling unattended processing.

## Private OPRA

Use a **separate OS service account**, owner-only root and NAS-local database on the OPRA host. Deny the general ingest process and other shares access to the private root. The pilot checks directory ownership/mode and rejects marked private trees in general intake. Real UGOS/share ACLs must be independently tested.

```sh
python3 private_opra.py --root /absolute/private-opra request test-request Example-Agency
python3 private_opra.py --root /absolute/private-opra serve --port 8776
```

Set a separate `AIRFILE_OPRA_SECRET` before starting the private console. Use `operator` as username. Run the watcher **or** the private console, which has a built-in watcher. A closed delivery goes under `intake/<ORQ>/<delivery>.ready/`. Use `receive <ORQ> <delivery> <folder>` for a historical production. December 11, 2026: one OPR is one received production. The same bytes received from two agencies get two OPRs and one shared SHA-256 content object. A repeated closed delivery is skipped. Keep accepted drops immutable. The first receipt displays the request as partial. Set closure and a confirmed due date on its request page. Top-level loose files need assignment to an ORQ. OPRA publication, private backup automation and search copies in Paperless remain outside this build. Production cutover stays inactive.

## Media delivery

Designate a source named `finished-masters` to enable automatic rendering. Eligible files include JPEG, TIFF, PNG, MOV and MP4. The preview preset produces one JPEG or silent H.264 rendition up to 1920 pixels wide and verifies the output. The original stays available. Review for visible addresses, signs or faces. Stripping metadata does not remove information visible in the frame. The prototype has one delivery preset. MLS variants, inspection metadata, audio delivery, mapping exports, frame intervals, proof watermarking and public publication are future modules.

The desk binds approval to the selected rendition hashes. Changed bytes fail packaging. **Block delivery** disables existing links containing the master, and clearing the block requires a fresh delivery approval for a new set. Links expire after 14 days. Anyone holding a valid link can download. Revocation blocks future downloads. Copies already received stay with their recipient.

To run a separate client endpoint use `python3 delivery_gateway.py --port 8777 --console-port 8765`. Route a dedicated HTTPS delivery hostname to the gateway only and set its origin in the console's `AIRFILE_DELIVERY_ORIGIN`. Keep the operator and private OPRA interfaces on loopback. Installing that TLS endpoint and sending links to actual clients are separate deployment steps.

## Archives and restore authorization

Only a complete batch can seal. The package contains relative paths, intake receipts, original hashes and one blob per unique digest. Set the highest classification in the batch before sealing. Automatic sealing accepts only the named sources `archive-ordinary` and `archive-restricted`. Auto-copy sends restricted archives to A and ordinary archives to B. An operator can copy ordinary archives to A as well.

The copy adapter uses mounted directories with hard-link support. Each target root needs a unique `.airfile-target.json` file in the form `{"tier":"A","id":"<new UUID for this physical target>"}`. Pin its absolute path in `AIRFILE_BACKUP_A` or `AIRFILE_BACKUP_B`. Register markers on the intended mounted devices, never on an empty mountpoint. Check physical identity and available capacity independently. Tier B here is a **filesystem test adapter**. The production design calls for client-side encryption, independent keys, versioning/retention and a verified offsite copy. Keep B disconnected until those requirements are met.

The restore confirmation shows the ARC, target UUID and full digest. Approval is recorded against the protected copy and a drill identifier. Restored files go into a new scratch output and each is hash-checked. The approval records the OS account running the single-operator service. Multi-user attribution, role separation and signed approvals need an identity provider. The pilot seals individual intake batches. Cross-batch job closure packages, retention decisions, timed sample drills, 35-day freshness monitoring and safe source retirement are outstanding.

## Production sequence

1. Rehearse authority reconciliation and Paperless pairing on an up-to-date clone. Verify an existing serial, a reserved paper label, a revision and replay after a lost response.
2. Run one scanner and one media job on the mini PC. Measure a representative large PDF, long video and historical drive. Capture disk use, queue depth and elapsed time before raising concurrency.
3. Check private OPRA access from both OS identities. Confirm the general service cannot list the private mount and that an authorized private operator can find both agency receipts.
4. Exercise the separate TLS delivery gateway from a client device. Review a real sample for metadata, image content, quality and acceptable audio behavior.
5. Restore from a separately mounted backup onto a different host. Record the target, archive digest and verified members. Rehearse issuer recovery with a post-snapshot issuance. These are the acceptance tests that still distinguish this build from a production installation.

Run `python3 -m unittest discover -v` for the packaged regression suite. The opt-in `test_live_workflows.py --empty-staging --state <fresh-path>` and `test_paperless.py` exercise an actual Paperless worker. Each live acceptance test requires its own isolated target/state. See README for the service credentials and field setup.

## Measured results

The 24 regression tests passed. In a separate real Paperless-ngx 3.5.1 staging instance, two labels were reserved and the second was scanned first. Three arrivals produced two filed versions in the same family, with ASN 44 on V01 only. A fresh paired client then filed V03 against the populated instance. The original downloads matched the submitted hashes.

A local small-file benchmark created, staged and ingested 1,000 arrivals containing 250 different byte sequences in 4.500 seconds. Rescanning the completed backlog took 0.004 seconds and added zero arrivals. Eight threads submitted 200 reservation requests using 20 different keys and received exactly 20 serials in 0.145 seconds. Reproduce with `python3 stress_intake.py`. These text fixtures exercise queue behavior. Large-video throughput, NAS latency and scanner OCR speed require separate measurements on your hardware.

The browser test reserved a new label and approved a selected rendition, producing a new client set. Separate HTTP tests downloaded the exact approved ZIP through the gateway, confirmed revocation and exercised authenticated private OPRA request tracking. See `workflow-verification.json` for the recorded outcomes.
