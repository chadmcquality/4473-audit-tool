#!/usr/bin/env python3
"""
Issue HMAC license keys for 4473 Audit Tool (v1.3.37).

Examples:
  python tools/issue_license.py --store PF1 --customer "Demo FFL" --expires 2027-12-31
  AUDIT_TOOL_LICENSE_SECRET=... python tools/issue_license.py --store PF2 --days 365

The signing secret comes from --secret, AUDIT_TOOL_LICENSE_SECRET, or
license.policy.json signing_secret (issuer machines only).
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from license_manager import (  # noqa: E402
    evaluate_license,
    get_signing_secret,
    issue_license,
    load_policy,
    parse_license,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Issue a 4473 Audit Tool license key")
    parser.add_argument("--store", default="", help="Store code (PF1 / PF2 / PF3)")
    parser.add_argument("--customer", default="", help="Customer / FFL display name")
    parser.add_argument("--issued", default="", help="Issued date YYYY-MM-DD (default today)")
    parser.add_argument("--expires", default="", help="Expiry date YYYY-MM-DD (optional)")
    parser.add_argument("--days", type=int, default=0, help="Expire N days from today")
    parser.add_argument("--seats", type=int, default=1, help="Seat count")
    parser.add_argument(
        "--features",
        default="audit,coverage",
        help="Comma-separated feature flags",
    )
    parser.add_argument("--secret", default="", help="HMAC signing secret override")
    parser.add_argument(
        "--app-dir",
        default=str(ROOT),
        help="Directory containing license.policy.json (default: repo root)",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Print parse/evaluate details after issuing",
    )
    args = parser.parse_args(argv)

    policy = load_policy(args.app_dir)
    secret = get_signing_secret(policy, secret=args.secret)

    expires = args.expires.strip()
    if not expires and args.days > 0:
        expires = (date.today() + timedelta(days=args.days)).isoformat()

    features = [f.strip() for f in (args.features or "").split(",") if f.strip()]
    key = issue_license(
        secret=secret,
        policy=policy,
        store=args.store,
        customer=args.customer,
        issued=args.issued or None,
        expires=expires or None,
        seats=args.seats,
        features=features,
    )
    print(key)

    if args.verify:
        claims = parse_license(key) or {}
        status = evaluate_license(
            key,
            app_dir=args.app_dir,
            settings={"store_name": args.store, "license_enforced": True},
            policy=policy,
            secret=secret,
        )
        print("---")
        print("claims:", claims)
        print("ok:", status.ok, "allowed:", status.allowed, "reason:", status.reason)
        print("message:", status.message)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
