Version 1.3.9 — focused audit review fixes
- Adds 'No Errors — Forms With Attachments' section for GOOD forms with detectable correction/supporting pages or possible embedded files. Includes local-only review dropdown and notes. This is a conservative detector, not a complete attachment scanner; scanned/unlabeled corrections may be missed.
- Blank Box 36 plus a non-voided A&D disposition for the SAME buyer and serial is now an actual error. Without that evidence, blank Box 36 remains a pending/not-transferred warning.
- If all A&D serial matches are voided, the error now explicitly says no valid disposition exists, instead of generic missing serial.
- Does not yet solve all firearm-row extraction, watermark, name matching, and bulk reconciliation issues. Do not treat a GOOD result as proof of compliance.
- All document processing and report review remain local. No cloud upload.
