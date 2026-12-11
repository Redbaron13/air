# AIRFILE

AIRFILE takes a closed camera, scanner, drive or digital delivery, preserves the original bytes, and records what happens to each arrival. It routes documents to Paperless, media to review and rendering, and classified archives to a protected copy. OPRA has its own service, registry and object store. The code for both the AIRFILE workflow desk and the AIR media analysis pipeline lives here.

**Current operator release: 3.0.0.** This release incorporates the December 8 workflow prototype, preserves the existing AIR review stack, and adds production issuer checks, independent issuance logging, multi-label reservations, private verification, source-to-restore evidence, recovery sets and repository verification. Local integration tests and production deployment have separate acceptance records.

## Start here

On macOS, Linux or Debian in WSL2, use Python 3.11 or newer. Install FFmpeg with ffprobe and libx264 for media. The populated demo uses disposable state and a simulated backup device.

```sh
./airfile-run demo --open
```

Open **Workflow desk** to reserve a label, review a rendition, approve a package or authorize a scratch restore. Open **Repository** to find a receipt beyond the recent queue, rehash the local original, inspect the installed release or compare the checkout with GitHub main. The software check reads the fixed upstream and leaves the checkout untouched.

| Entry point | When to use it |
|---|---|
| `./airfile-run desk --state /absolute/state serve --open` | Persistent general operator desk on loopback port 8765. The browser can close while the service continues. |
| `./airfile-run desk --state /absolute/state --help` | Stage, scan, resume, inspect, identify, compare, check out, check in, or verify individual items. |
| `./airfile-run private --root /absolute/private serve` | Separately authenticated OPRA workspace on 8776. Use a dedicated OS account and private credential. |
| `./airfile-run media --library /absolute/analysis --help` | AIR analysis journal, EXIF, vision, grouping, case studies and approved website output. |
| `./airfile-run doctor --online` | Check installed components, local release checksums, pinned issuer, Git checkout and upstream revision. |
| `./airfile-run issuer --help` / `cutover --help` / `recovery --help` | Prepare a reviewed authority, pair a Paperless clone, create a clean test store, snapshot, restore or activate a verified copy. |

The repository includes operator procedures, diagrams, test data and a recovery runbook as an Obsidian project. Open **docs/AIRFILE** as a vault, starting at [Start Here](docs/AIRFILE/Start-Here.md). Read the [procedures](docs/AIRFILE/Procedures.md), [recovery policy](docs/AIRFILE/Recovery.md), [acceptance register](docs/AIRFILE/Acceptance.md) and [stress report](docs/AIRFILE/Stress-Report.md). December 11, 2026 rules are in [the decision record](docs/DECISIONS-2026-12-11.md). They do not activate production cutover. Provider swaps are in [the provider guide](docs/PROVIDERS.md).

## Components and compatibility

* **airfile/** holds general intake, SQLite state, Paperless integration, barcode decoding, private OPRA register, issuer protocol, media derivatives, delivery gateway, protected-copy jobs and recovery tools. The [setup reference](airfile/README.md) and [workflow reference](airfile/WORKFLOW-GUIDE.md) include API fields and dependency setup.
* **pipeline/air/** holds the AIR media analysis pipeline. Its journal uses a separate identifier scheme. The verified handoff uses the original SHA-256 to correlate the AIRFILE receipt and AIR temp/compiled IDs. Its [stage reference](pipeline/README.md) covers optional external services.
* **server.ts, src/, public/** provide the Bun/TypeScript review console. Run `bun install --frozen-lockfile && bun run dev` and open port 3000. Pending human review can come from the AIR journal alongside sample-store routes. The AIRFILE desk reads its persistent general registry.
* **tools/** includes release checksum generation and example systemd units. Install units only after the host mounts and identities pass acceptance.
* **media-review/** is the Myra Media Manager catalog. Other bots query it read-only and append inbox findings with their bot name. It can feed AIRFILE later and does not activate production cutover. Runtime databases, inbox files, vault pages, and exports are not committed.
* **pipeline/adapters/** selects SQLite or a Postgres connection string (Supabase, Neon, Cloud SQL, or any standard URL) and filesystem, S3-compatible, or GCS storage. Business rules stay in the AIR and AIRFILE modules.

## Verify a checkout

```sh
python3 -m unittest discover -s pipeline/tests
(cd airfile && python3 -m unittest discover -v)
python3 -m unittest discover -s media-review/tests
./airfile-run doctor
```

The full disk-and-browser workload is reproducible using the [stress report](docs/AIRFILE/Stress-Report.md). Production state, credentials, client packages and OPRA records belong outside Git. Checkpoints have separate recovery procedures for source code, general operations, private OPRA, the issuer ledger, AIR analysis and Paperless.
