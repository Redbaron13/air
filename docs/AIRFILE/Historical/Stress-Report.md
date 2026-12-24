# AIRFILE 3.0.0 stress and recovery report

**December 8, 2026 · Linux x86-64 · Python 3.12.16.** The larger physical-file run processed **4,004 arrivals**, preserved **1,003 distinct contents**, and restored **4,004 of 4,004 source files** with matching relative paths and SHA-256 values. Replaying the same delivery added **zero** receipts. Local staging and routing took **8.14 seconds**. Making a complete operational snapshot took **12.33 seconds** and restoring that snapshot took **6.77 seconds**.

**Deployment decision:** the local operator workflows passed, including a real Paperless worker and an encrypted restic repository. Use a copy-only pilot for the NAS cutover. A local directory acting as a backup target cannot establish offsite recoverability or production throughput.

![Elapsed time by stage at two physical file loads](assets/stress-results.png)

## What ran

Each profile used a fresh state and a dedicated working filesystem. The larger created 4,000 text files from 1,000 byte sequences, two copies of the supplied 145,174-byte design-review PDF in different directories, a zero-byte unknown file and a 256 MiB binary. The smaller used 1,200 text files, 300 byte sequences and a 64 MiB binary. Names included a Unicode path and repeated basenames. Files were opened, copied, hashed, packaged, restored and reopened. The historical batch counts below exclude the additional cross-workflow fixtures.

Each run also processed a real 61,306-byte sample photograph, a generated six-second 640×360 H.264 clip, a malformed JPEG, two barcode-bearing PDFs, two private agency requests sharing an attachment, an independent private snapshot and a verified media-analysis handoff. All requests, approvals and deliveries were test-only. The existing photo came from Matplotlib's Grace Hopper sample. The user's source PDF, per-file production paths and private databases are excluded from the published evidence.

| Result | Smaller run | Larger run |
|---|---:|---:|
| Physical arrivals in historical batch | 1,204 | 4,004 |
| Input bytes | 67,420,372 | 268,797,364 |
| Distinct byte sequences | 303 | 1,003 |
| Additional arrivals sharing known bytes | 901 | 3,001 |
| Arrivals added by replay | 0 | 0 |
| Exact archive members restored | 1,204 / 1,204 | 4,004 / 4,004 |
| Files in verified general recovery set | 2,742 | 9,042 |
| Reservation calls → unique reservation keys / labels | 480 → 40 / 40 | 480 → 40 / 40 |

## Measured time

Wall-clock seconds, one measured run per profile. Times include filesystem cache effects and host load. These are observations, without confidence intervals or a claim about maximum capacity. Restore timing includes the drill, independent inventory/hash comparisons, and a coverage denial after adding a source path. Archive-and-render drains a mixed queue. Browser time includes browser startup. The table excludes fixture construction unless the operation itself constructs a fixture.

| Operation | 1,204 files | 4,004 files |
|---|---:|---:|
| Stage and verify source copy | 0.3847 | 1.6800 |
| Ingest, deduplicate and route | 2.5292 | 6.4613 |
| Repeat completed scan | 0.0073 | 0.0046 |
| 480 label requests, 8 threads | 0.2557 | 0.2538 |
| Decode two real barcode PDFs and run intake | 0.5790 | 0.5652 |
| Private receipts, replay and private recovery | 0.0452 | 0.0415 |
| Drain archive and media queue | 1.3209 | 3.3787 |
| Copy sealed package and verify it | 0.3381 | 2.5787 |
| Hand off a still, run AIR prep, resolve AIR ID | 0.8613 | 0.3031 |
| Produce five applicable IVID aliases | 1.5698 | 1.3084 |
| Approve, package, verify members and revoke | 0.0329 | 0.0284 |
| Restore and compare original source inventories | 1.6777 | 6.2429 |
| Snapshot complete general repository | 2.5095 | 12.3256 |
| Rebuild and verify locked inspection copy | 3.6984 | 6.7709 |
| Chromium operator journey | 2.6076 | 1.7319 |

Source evidence: [smaller profile](results/operator-1204.json) and [larger profile](results/operator-4004.json). The December 7 review's 412,000-entry experiment measured metadata cardinality. The December 8 v2 prototype reported 1,000 tiny arrivals in 4.500 s including generation. Those workloads and machines differ; neither is a defensible speedup baseline for this test.

## Verification suites

The final local suite passed **75 tests**: 40 AIRFILE workflow and recovery tests (including real restic) and 35 legacy AIR media tests. The locked Bun dependency install and TypeScript typecheck passed. The two timed browser runs and the live Paperless rehearsals were separate acceptance exercises.

## Actual end-user outcomes

| Journey | Acceptance condition | Result |
|---|---|---|
| Discover old work | Find a PDF outside the dashboard's latest 300 receipts, including a Unicode path, then verify its stored bytes | Passed in desktop Chromium. Mobile intake fit a 390 px viewport. Browsing produced no JavaScript exceptions. |
| Print and scan | Repeated keys cannot consume extra ASNs; second label may arrive first; first revision owns serial | 480 calls allocated 40 labels. Browser reserved a three-label sheet. Live paired test scanned the second label first. |
| File a changed version | Same DOCID, changed bytes, explicit version approval in production mode | Live 3.5.1 worker held V02. After approval both remote originals verified; V01 carried ASN 4, V02 had a null ASN. |
| Receive duplicate OPRA evidence | Both agencies' receipt histories survive even when content is identical | Two requests, two receipts, one OPR. Replays added none. Private restore reproduced both receipt relationships; general lookup returned no private match. |
| Review and deliver media | Bad master cannot block healthy work; only approved bytes enter the client ZIP | Two valid renders, one visible failed decode. Package manifest and member hashes matched. Signed link rejected after revocation. |
| Restore a protected archive | Verify target, authorization, digest, member count and provenance | Missing approver credential was rejected. Authorized complete restore matched the original tree. A subsequently added source file invalidated coverage. |
| Recover a whole installation | Restore both bytes and registry; prevent accidental writes or stale IDs | General and private snapshots restored. Locked issuer snapshot required reconciliation. Independent ledger preserved later allocations and a simulated interruption between ledger and issuer commit. |
| Confirm encrypted backup and exact generation | Protect ordinary archive, pin a restic snapshot, restore, reject wrong target | Real restic 0.18.0 passed on a newly initialized encrypted repository on the test host. |
| Review software publication | Private originals stay out of the public upload path; changed public bytes are rejected | Local tests validated pre-upload digest and remote-readback behavior with a simulated object client. No real R2 upload was performed. |

## Live Paperless and recovery

A disposable native Paperless-ngx 3.5.1 instance used Redis, Celery, Tesseract and SQLite. Its first raster-only document failed because the worker's default cleanup profile needed **unpaper**. AIRFILE recorded the confirmed failure. The staging worker was restarted with optional cleaning disabled. The normal review action authorized a retry and the test verified the OCR phrase, downloaded original and document metadata. Four arrivals produced three verified documents.

A second client inventoried that populated instance, paired a scoped reference issuer, checked its independent ledger in production mode and filed two new versions of a reserved family. The native exporter subsequently exported all five documents and a fresh native importer restored them. All five titles, original hashes, ASNs and AIRFILE custom-field mappings matched. The first import attempt exposed a missing empty search-index directory; the fresh recovery run initialized the directory and completed successfully. [Paired-client evidence](results/paired-paperless.json) · [Service and recovery evidence](results/live-services.json)

## What broke and what changed

* **Recovery volume exhaustion.** During an intermediate 256 MiB test, filling the temporary filesystem interrupted the full-state copy. The restore remained unpublished. AIRFILE now estimates both destination bytes and inode availability before copying, uses a temporary output and reports a bounded error for a mid-copy failure. A zero-capacity regression verifies no final destination appears. The two reported profiles then completed on a larger working volume. Current free space can change after any estimate.
* **OCR prerequisites.** Text filing succeeded while the raster-only path failed. The exercise verified the operator's confirmed-failure retry and preserved the same operation identity. Test one actual raster scan under the intended cleanup profile before enabling unattended filing.
* **Recovery runbook dependency.** A fresh native Paperless data root needed its search index directory initialized. Recovery instructions now include the fresh-host import rehearsal and original/field comparison.
* **Isolation of faulty media.** Invalid JPEG bytes produced one identifiable FFmpeg failure. The queue continued processing the good image, video and archive. Stage-specific correction hints are visible beside failed jobs.
* **State amplification.** The system retains incoming staging files, distinct originals, archives, restored members and a complete snapshot. At the larger profile 4,004 archived arrivals led to 9,042 files in the full-state set. Size the workspace, protected target and inspection destination separately.

## How to reproduce

Run from a fresh checkout on macOS or Linux/WSL. Use a dedicated filesystem with room for multiple copies. The regression suites use Python, Pillow and FFmpeg. The physical workload additionally needs Poppler, zxing-cpp, Playwright and a working Chromium executable. Keep real service credentials out of the benchmark. The harness clears AIRFILE variables and creates its own disposable state, approval secret and target ID.

```sh
python3 -m unittest discover -s pipeline/tests
(cd airfile && python3 -m unittest discover -v)
python3 -m playwright install chromium
TMPDIR=/absolute/spacious/scratch CHROMIUM_PATH=/absolute/chromium \
  python3 airfile/stress_system.py --count 4000 --mib 256 \
  --document /absolute/existing.pdf --image /absolute/existing.jpg
```

Use `--count 1200 --mib 64` for the smaller profile. The optional encrypted target regression requires `restic` on PATH. For the live service drill use a dedicated empty Paperless clone and the three custom fields, then run `test_paperless.py --empty-staging --state NEW_STATE` followed by `acceptance_paired.py --dedicated-staging`. Scripts and [operator procedures](Procedures.md) describe the necessary environment.

## Production evidence still due

Measure one representative drone card, a long full-resolution video, one printed sheet from each physical scanner, host mount/permission behavior across a reboot, and an off-host restore with independent keys. Capture elapsed time, peak storage, queue age, manual review time and exact restored generations. No live customer link, original retirement, external publication or production-ID migration was performed. See the [acceptance register](Acceptance.md) for code coverage and remaining deployment dependencies.

## December 11–12, 2026 Extended Stress Runs (Building on Prior Tests)

Building on the 1,204 and 4,004 physical-file profiles, two extended runs executed on WSL2 Debian (`Python 3.13.5`) after adding `R2DatabaseConnection`, `PP-` pre-pipeline permanent IDs, and `media-review` `mint-ppid`:

1. **AIRFILE 5,204-file physical workload (`--count 5200 --mib 256 --skip-browser`, [operator-5204.json](results/operator-5204.json)):**
   - Processed **5,204 arrivals** (`268,820,164` bytes, `1,303` unique byte sequences), **0** replay receipts, **480** reservation calls → **40/40** unique labels across 8 threads, restored **5,204 / 5,204** source files, and snapshotted/restored **11,742** files in `state_snapshot` (`37.3929 s`) and `state_restore` (`47.2507 s`), with HTTP API smoke verification (`http api status`, `release checksums`, `full-index lookup`, `object sha256 verify`, `reserve three labels (http)`).
2. **AIR Pipeline + `PP-` IDs + HTTP SigV4 R2 + `media-review` 1,000-item stress run ([pipeline-extended-stress.json](results/pipeline-extended-stress.json)):**
   - Ingested **240** GPS-tagged stills + deduplicated **60** duplicates (`2.1174 s`), ran `ai exif` + `describe`/`reason`/`validate` (`88.8243 s` — surfaced per-item SQLite commit overhead), grouped **4** locations & compiled **240** IDs (`0.7972 s`), rendered **120** watermarked WebP derivatives, uploaded & SHA-256 readback-verified all **120** objects over live HTTP SigV4 R2 with `publication_records` persistence (`3.0294 s`), exported **851** `identifier_registry` rows (`0.0208 s`), and imported/minted **1,000** `PP-` IDs + **48** concurrent FTS5 queries + **1,000** Obsidian vault pages in `media-review` (`16.43 s` total).
