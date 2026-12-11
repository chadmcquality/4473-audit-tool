#!/usr/bin/env python3
"""Issue a per-store license key for 4473 Audit Tool commercial builds.

Usage:
  python tools/issue_license.py --store PF3
  python tools/issue_license.py --store PF3 --expires 2027-12-31 --min-version 1.3.37
  python tools/issue_license.py --store PF3 --out /path/to/license.key

Keep this script private. Customers receive only the resulting key / license.key file.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from license_manager import issue_license, parse_license, license_status  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="Issue 4473 Audit Tool store license keys")
    p.add_argument("--store", required=True, help="Store id/name bound to this key (e.g. PF3)")
    p.add_argument("--expires", default="", help="YYYY-MM-DD or blank for no expiry")
    p.add_argument("--min-version", default="", help="Minimum app version required")
    p.add_argument("--note", default="", help="Optional note stored in payload")
    p.add_argument("--out", default="", help="Optional path to write license.key")
    p.add_argument(
        "--write-policy",
        default="",
        help="Optional folder that also receives license.policy.json with enforce=true",
    )
    args = p.parse_args()

    key = issue_license(
        args.store,
        expires=args.expires,
        min_version=args.min_version,
        note=args.note,
    )
    payload = parse_license(key)
    status = license_status(payload, app_version=args.min_version or "9.9.9", store_name=args.store)
    print(key)
    print(f"# store={payload.get('store')} expires={payload.get('expires') or 'never'} "
          f"min_version={payload.get('min_version') or '-'} ok={status['ok']}", file=sys.stderr)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(key + "\n", encoding="utf-8")
        print(f"# wrote {args.out}", file=sys.stderr)
    if args.write_policy:
        folder = Path(args.write_policy)
        folder.mkdir(parents=True, exist_ok=True)
        policy = folder / "license.policy.json"
        policy.write_text('{\n  "enforce": true\n}\n', encoding="utf-8")
        print(f"# wrote {policy}", file=sys.stderr)


if __name__ == "__main__":
    main()
