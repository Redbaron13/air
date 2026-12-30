---
title: "Pipeline Processing Status"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Pipeline Processing Status

Back to [[00 Start Here]]

Source: repo `Redbaron13/air` README section 8 and `docs/AIRFILE/Pipeline-Audit-And-Recommendations.md` (audit Dec 11 to 12, 2026), as of `main` `b69c88f` (PR #17 merge, Dec 18, 6:55 PM ET). Nothing newer is on `main` [V from commit list]. The status below is the repo's own report; roK did not rerun the tests.

## Live vs scaffolded vs blocked (README section 8)

| Component | Status | Notes |
| --- | --- | --- |
| AIRFILE core, `bamid` and ledger, barcode scan, private OPRA, Tier A and restic Tier B, deletion gate | LIVE (local pilot) | 44 airfile tests; 5,204-file stress benchmark |
| AIR offline prep, EXIF, PP IDs, location_id and shoot_code, watermarked WebP, manifest | LIVE (local) | 49 pipeline tests; 240-asset stress test |
| `R2DatabaseConnection` (R2 SigV4, PostgreSQL 26-table sync, publication receipts) | LIVE against local Postgres 16 and local HTTP SigV4 R2 | Production target is self-hosted PostgreSQL 17 on bam-core-02 (`SELECT version();` to verify). Neon is no longer the system of record. |
| `GCSStorage` | READY, needs bucket and token | Awaiting GCP credentials |
| media-review catalog, `mint-ppid`, vault export | LIVE (local) | 41 tests; 1,000-item stress test |
| Bun review console (`server.ts`) | PARTIAL / HYBRID | Some panels still read an in-memory demo store; no user auth middleware |
| Live vision AI, unattended auto-merge, production cutover | HELD / BLOCKED | Vision defaults to `skip`; cutover held pending Gate 1 inventory and site trials |

## Blockers (audit section 2)

1. No vision model (`OLLAMA_URL` or Azure key), so automated publishing yields 0 items.
2. Photos without GPS get no location; grouping, compiled IDs, derivatives and manifest come out empty.
3. Review console partly simulated and unauthenticated (loopback default fixed on the branch).
4. Per-item SQLite commits make AI stages slow (88.82 s on 240 assets).
5. Split state: the Windows checkout `/home/admin/development/github/air` holds an uncommitted Dec 8 to 9 patchset, and its `assign_ids()` required approval while `main` compiles unreviewed assets with location and confidence >= 0.7.
6. Paperless staging containers `airfile-paperless-staging-paperless-1` and `paperless-webserver-1` unhealthy; no Ollama running; no live R2, GCS or Neon credentials. *(Note: local Paperless staging was tested at `3.5.1` (API 9); `bamnas` live version is `[U]`.)*
7. GCP auth waits for human credentials.

## Site evidence still due (audit section 3)

Canon DR-C225 label contrast trial, real DJI SD card benchmark, NAS UGOS reboot mount persistence, external TLS gateway playback, Gate 1 signed Paperless inventory.

## Mode

`AIRFILE_MODE` stays `pilot` until Kevin approves a paired inventory, a pinned issuer and separate operator and restore secrets (Dec 11 decisions).

## Before the first real ID

bamnas hardening (2FA, vaulting, `rokbot` split, `UGREENlink`) stays deferred until the project is complete and is not a go-live or ingest blocker. The checklist remains in [[17 Access and Go-Live Security Gate]].
