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

## Media-review catalog

`media-review/` is the shared bot catalog owned by Myra Media Manager. Other bots query it read-only and append inbox findings or corrections with their bot name. It aligns with PPI v1.3 column names and does not mint PPI IDs. It can feed AIRFILE later. It does not activate production cutover. Runtime databases, inbox files, vault pages, and exports are gitignored.
