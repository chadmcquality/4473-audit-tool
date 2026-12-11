# Changelog

## v1.3.35

- **A&D ghost dedupe:** Collapse parser ghost copies of the same A&D firearm line (same serial, disposition date/name, receipt date, manufacturer, model, voided flag), keeping the highest `(page, row)`.
- Call `dedupe_ad_records` at the end of `parse_ad_book` and again after merging A&D parses in the audit pipeline.
- Suppress overlapping firearm table detections via `_firearm_tables_on_page` to reduce ghost rows at parse time.
- Clarify unmatched “already paired” wording: only one 4473 exists and it is already paired to a different A&D line (not a second form).
- Skip duplicate A&D detection for placeholder serials `NONE` / `N/A` / `NA` / `-`.
- Bump audit recovery parse-cache key prefix to `1.3.35:`.

## v1.3.34

- Privacy-scrubbed audit debug export for mismatch debugging without customer PII.
