---
title: "Archives"
version: 1.0.0-rc
date: 2026-12-23
status: "Release Candidate v1.0.0-rc — scrubbed for consistency; pending Kevin approval & live-host checks"
owner: roK
---

# Archives

Back to [[00 Start Here]]

Archives get their own IDs (`ARC-YYYY-NNNNN-C`, ISO 7064 Mod 37,36; e.g. `ARC-2026-00001-Z`) and separate storage [K, Dec 2]. Rex places `A_Archives/` on Volume 2; Rose owns what goes inside. Write-once means permissions plus snapshots, not true WORM.

## Tree (AIRFILE spec section 7)

```
A_Archives/
  _intake/                 landing for containers (svc-archive create-only)
  _review/                 encrypted, damaged or unexpected items
  _index/                  archives.csv, archive_members.csv, .sha256
  _registry/               dated copies, never overwritten
  containers/YYYY/<ARC>/   found zips, pst, mbox, tar, iso, disk images, unopened
  packages/
    bam/YYYY/<ARC>_job_<job_id>/
    legal/YYYY/<ARC>_matter_<matter_id>/
    school/YYYY/<ARC>_term_<term>/
    personal/YYYY/<ARC>_year_<YYYY>/
    media/
  paper/box-index.csv
```

## Inside a package

- `files/`: final versions (and drafts Kevin chooses to keep, decision 18), PDF/A copies of records, WEBID masters.
- `manifest.csv`: path, ID, content_id, size, original filename.
- `manifest.sha256`: `sha256sum` format.
- `package.json`: arc_id, scope, archive_kind, sealed date, versions, privilege classes, `supersedes`, member count, total bytes.

## Historical archives (5.3)

Zips, PSTs, MBOXes, tars, ISOs and disk images are registered as found, without opening them. Job I6 on demand plus daily 9:00 PM ET sweep. Password-protected containers are flagged `encrypted`; nothing is cracked. Expansion (I7) only when Kevin asks; members copied out, never moved.

## Current to archive (5.10)

- Trigger [K, Dec 21, Decision 15]: archive only when a job or matter is **marked done**. Add to the archive pipeline, but do not begin archiving until **90 days after complete and delivered**; hosted jobs (e.g. real estate) stay live until hosting ends.
- Copy first, verify SHA-256, remove the current copy only after the archive copy has one verified backup. Records stay live in Paperless, tagged `arc:<ARC>`, until the retention register allows removal.
- Media originals never move; they are already permanent in `G_OriginalMedia/`. Closed-job sets move from `M_Medialibrary/current/` to `M_Medialibrary/archive/`.
- A sealed package is never edited. A correction is a new package with `supersedes`.
