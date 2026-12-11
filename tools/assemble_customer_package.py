#!/usr/bin/env python3
"""Assemble a paid-customer folder (EXE + license + policy + terms).

Example:
  py -3.13 tools/assemble_customer_package.py --store PF3 \\
      --exe dist\\4473_Audit_Tool.exe --out packaging\\out

Never include source ZIPs or issue_license.py in the customer folder.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from license_manager import issue_license  # noqa: E402


def main():
    p = argparse.ArgumentParser(description="Assemble customer sales package folder")
    p.add_argument("--store", required=True, help="Store id (e.g. PF3)")
    p.add_argument("--exe", required=True, help="Path to built 4473_Audit_Tool.exe")
    p.add_argument("--out", default=str(ROOT / "packaging" / "out"), help="Output root")
    p.add_argument("--expires", default="", help="Optional license expiry YYYY-MM-DD")
    p.add_argument("--min-version", default="", help="Optional min app version on license")
    p.add_argument("--version-file", default=str(ROOT / "version.txt"))
    args = p.parse_args()

    exe = Path(args.exe)
    if not exe.is_file():
        raise SystemExit(f"EXE not found: {exe}")

    version = Path(args.version_file).read_text(encoding="utf-8").strip()
    dest = Path(args.out) / args.store.strip().upper()
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)

    shutil.copy2(exe, dest / "4473_Audit_Tool.exe")
    (dest / "version.txt").write_text(version + "\n", encoding="utf-8")
    (dest / "license.policy.json").write_text(
        json.dumps({"enforce": True}, indent=2) + "\n", encoding="utf-8"
    )
    key = issue_license(
        args.store,
        expires=args.expires,
        min_version=args.min_version or version.lstrip("vV"),
        note="customer-package",
    )
    (dest / "license.key").write_text(key + "\n", encoding="utf-8")

    for name in ("TERMS_OF_USE.md",):
        src = ROOT / name
        if src.is_file():
            shutil.copy2(src, dest / name)
    readme = ROOT / "packaging" / "CUSTOMER_README.txt"
    if readme.is_file():
        shutil.copy2(readme, dest / "CUSTOMER_README.txt")

    print(dest)
    print(f"# packaged store={args.store} version={version} enforce=true", file=sys.stderr)


if __name__ == "__main__":
    main()
