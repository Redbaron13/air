# Locked decisions, December 11, 2026

These decisions are pre-implementation rules for AIRFILE. They do not activate production cutover. `AIRFILE_MODE` stays `pilot` until Kevin approves a paired inventory, a pinned issuer, and the separate operator and restore secrets.

## OPRA, Option B

One `OPR` is issued for each received production (`ORQ` + delivery). The private object store still keeps one copy of each SHA-256. Two productions of the same bytes get two OPRs, two receipts, and one content row. Replaying a closed production does not mint another OPR. Verification checks that production's receipts against the shared content digests. General repository lookup still does not search the private store.

A private database created with the earlier one-OPR-per-hash table is refused in place. Open a new private root for the December 11 layout. Do not rewrite the old store.

## Physical records, Option A

1. Inventory existing Paperless ASNs, including trash, before pairing.
2. In production mode, pre-reserve serials at label print only after that inventory is recorded as `cutover_inventory`.
3. A reserved serial stays `reserved` until the first verified barcode scan. A typed family id does not bind it. The scan then sets `bound` and `first_hash`.

Pilot reservation still works without a Paperless inventory so local tests and the disposable desk keep their current path.

## Deletion gate and break-glass

Normal callers and bots may retire files only when every manifest member has a backup SHA-256 and a verified offsite restore readback of those same bytes (`offsite: true`). Anything short of that is refused and the files stay in place.

`KevinBaron` can bypass a backup or deletion blocker only from an interactive session, after acknowledging the three warnings in order and supplying the confirmation `BREAK-GLASS` plus the SHA-256 of the exact manifest. The HTTP desk strips that interactive flag. Bots, automation environments, and service accounts cannot use the bypass. Each authorization is appended to `deletion_audit`. Updates and deletes on that table abort.

The bypass does not switch the registry into production mode.

## Brand and location names

Titles, file names, and metadata may include brand and location names when they are labeled as a place, a description, or a file name. Examples: `Embark at East Orange Station`, `ShopRite`, `Milltown`, `I-280`, and town names. The text must not say the name is a client or an endorsement.

Private street addresses, house numbers, GPS coordinates, device serials, MAC addresses, and setup codes stay excluded. Rendered derivatives still drop GPS and serial tags. Public website manifests still omit GPS and street address fields.

## Place codes and shoot codes

`location_id` is a random 4-character code for one established place. It is not a timeline.

* Type 1, letter-first: `A#a#`, `a#A#`, `a#a#`, or `A#A#`. Example: `K4p2`.
* Type 2, digit-first: `#a#A`, `#A#a`, `#aA#`, or `#Aa#`. Example: `4Kp2`.

A new photo or video reuses that code when its normalized place name matches a place already in the catalog, or when the AIR pipeline cluster (`L` plus 6 characters) already has a `place_code`. Otherwise it gets a new code that is not already taken. The pipeline cluster id stays on the asset. Compiled filenames still use it. `place_code` is the public `location_id`.

`shoot_id` comes from the capture timestamp. File mtime is used only when capture metadata is missing, and the ingestion time is used only when the file cannot be read. Ingesting days out of order still sorts in calendar order inside one year.

`day_index = day_of_year - 1`. `DD = chr(65 + day_index // 26) + chr(65 + day_index % 26)`.

* `AA` is 1 January (day 1).
* `NG` is day 345, which is 11 December in a non-leap year.
* `OA` is day 365. `OB` is day 366.

`Y` is the last digit of the year. `##` is the hour in steps of 4: midnight is `00`, 1:00 is `04`, 9:00 is `36`, 14:00 is `56`, and 23:00 is `92`. The first visit in that hour uses the base. The next three visits in the same hour are `base + 1`, `base + 2`, and `base + 3`, so a normal day uses `00` through `95`. A fifth distinct visit in one hour takes the next unused number through `99`. If `00`–`99` are all used, assignment stops. Captures within 600 seconds on that date share a code.

Even years are five characters, `DDY##`. 11 December 2026 at 9:00, first visit, is `NG636`. The next visit that hour is `NG637`. The first visit at 14:00 is `NG656`. Odd years are `YDD##`. 11 December 2027 at 9:00, first visit, is `7NG36`; the next is `7NG37`; 14:00 is `7NG56`.

A plain sort of one year's codes follows the calendar down to the hour. These codes are five characters and uppercase, so they stay distinct from the mixed-case 4-character `location_id`. A date-shaped `shoot_id` from an older catalog row stays searchable and is not rewritten just because a place code is added. The same place on another day keeps the `location_id`.

`regroup` and `merge-locations` on `media-review/bin/media-review` move items between codes. The AIR journal has `regroup_assets` for the same job. Both append an audit row and leave the source path and file bytes unchanged. Production cutover stays off.

## Media-review catalog

`media-review/` is the shared bot catalog owned by Myra Media Manager. Other bots query it read-only and append inbox findings or corrections with their bot name. It aligns with PPI v1.3 column names and does not mint PPI IDs. It can feed AIRFILE later. It does not activate production cutover. Runtime databases, inbox files, vault pages, and exports are gitignored.
