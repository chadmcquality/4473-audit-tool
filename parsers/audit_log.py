"""
Audit Log — Shared Drive Coverage Tracking

Every completed bulk audit writes a small JSON log entry to the configured
shared folder. The coverage checker reads those logs and determines whether
a given A&D date range has been audited.

Log filename format:  audit_YYYYMMDD_HHMMSS_<store>.json
"""

import json
import re
from datetime import datetime, date
from pathlib import Path


def _parse_date(s: str):
    """Parse MM/DD/YYYY or YYYY-MM-DD, return date or None."""
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except (ValueError, AttributeError):
            pass
    return None


def write_audit_log(shared_folder: str, store_name: str, summary,
                    operator: str = "") -> bool:
    """
    Write a completion record to the shared folder after a bulk audit.
    Returns True on success, False on failure (folder missing, no permission, etc.)
    """
    if not shared_folder:
        return False
    try:
        folder = Path(shared_folder)
        folder.mkdir(parents=True, exist_ok=True)
        ts = datetime.now()
        record = {
            "store":             store_name or "Unknown",
            "completed":         ts.strftime("%Y-%m-%d %H:%M:%S"),
            "operator":          operator,
            "ad_date_range":     getattr(summary, "ad_date_range", ""),
            "forms_processed":   getattr(summary, "total_4473_processed", 0),
            "good_count":        getattr(summary, "good_count", 0),
            "error_count":       getattr(summary, "actual_error_count", 0),
            "potential_count":   getattr(summary, "potential_error_count", 0),
            "missing_ad":        getattr(summary, "ad_no_matching_4473", 0),
        }
        fname = f"audit_{ts.strftime('%Y%m%d_%H%M%S')}_{(store_name or 'store').replace(' ','_')}.json"
        (folder / fname).write_text(json.dumps(record, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def check_coverage(shared_folder: str, ad_range_str: str) -> dict:
    """
    Check whether the shared folder contains a completed audit that covers
    the given A&D date range.

    ad_range_str: "MM/DD/YYYY - MM/DD/YYYY"  (from detect_ad_date_range)

    Returns a dict:
      {
        "covered":   bool,
        "logs":      [matching log records],
        "all_logs":  [all log records in folder],
        "error":     str or None,
      }
    """
    if not shared_folder:
        return {"covered": False, "logs": [], "all_logs": [],
                "error": "No shared folder configured. Set it in Settings."}

    folder = Path(shared_folder)
    if not folder.exists():
        return {"covered": False, "logs": [], "all_logs": [],
                "error": f"Shared folder not found: {shared_folder}"}

    # Parse the target range from the A&D export
    parts = [p.strip() for p in ad_range_str.split("-", 1)] if "-" in ad_range_str else []
    target_start = _parse_date(parts[0]) if len(parts) >= 1 else None
    target_end   = _parse_date(parts[1]) if len(parts) >= 2 else None

    all_logs = []
    matching = []

    for f in sorted(folder.glob("audit_*.json")):
        try:
            record = json.loads(f.read_text(encoding="utf-8"))
            all_logs.append(record)

            # Check if this log's date range overlaps/covers the target
            if target_start and target_end:
                log_range = record.get("ad_date_range", "")
                log_parts = [p.strip() for p in log_range.split("-", 1)] if "-" in log_range else []
                log_start = _parse_date(log_parts[0]) if len(log_parts) >= 1 else None
                log_end   = _parse_date(log_parts[1]) if len(log_parts) >= 2 else None

                if log_start and log_end:
                    # Audit covers the target if its range fully contains the target range
                    if log_start <= target_start and log_end >= target_end:
                        matching.append(record)
        except Exception:
            continue

    return {
        "covered":  bool(matching),
        "logs":     matching,
        "all_logs": all_logs,
        "error":    None,
    }
