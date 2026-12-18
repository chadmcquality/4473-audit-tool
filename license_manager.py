"""
Per-store license keys for commercial EXE distribution.

License string format:
  4473LIC1.<base64url(json_payload)>.<hmac_sha256_hex>

Payload fields:
  store          — store id / name this key is bound to (e.g. PF3)
  issued         — YYYY-MM-DD
  expires        — YYYY-MM-DD or "" for no expiry
  min_version    — optional minimum app version (e.g. "1.3.37")
  note           — optional

This is a practical sales control, not military-grade DRM. Pair with
EXE-only distribution, Terms of Use, and not shipping source to customers.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
from datetime import datetime, date
from pathlib import Path
from typing import Optional


LICENSE_PREFIX = "4473LIC1"
# Signing secret for issued keys. Rotate only with a coordinated app+issuer update.
_LICENSE_SECRET = b"pawnco-4473-audit-license-v1-do-not-ship-source-to-customers"


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def _parse_version(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).strip().lstrip("vV").split(".") if x != "")
    except Exception:
        return (0,)


def issue_license(
    store: str,
    *,
    expires: str = "",
    min_version: str = "",
    note: str = "",
    issued: str = "",
) -> str:
    """Create a signed license key string (owner/issuer use)."""
    store = (store or "").strip()
    if not store:
        raise ValueError("store is required")
    payload = {
        "store": store,
        "issued": issued or date.today().isoformat(),
        "expires": (expires or "").strip(),
        "min_version": (min_version or "").strip(),
        "note": (note or "").strip(),
    }
    body = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = hmac.new(_LICENSE_SECRET, f"{LICENSE_PREFIX}.{body}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{LICENSE_PREFIX}.{body}.{sig}"


def parse_license(key: str) -> dict:
    """
    Validate signature and return payload.
    Raises ValueError on bad format/signature.
    """
    text = (key or "").strip().replace("\n", "").replace(" ", "")
    parts = text.split(".")
    if len(parts) != 3 or parts[0] != LICENSE_PREFIX:
        raise ValueError("License key format is invalid.")
    prefix, body, sig = parts
    expected = hmac.new(_LICENSE_SECRET, f"{prefix}.{body}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig.lower()):
        raise ValueError("License signature is invalid.")
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception as exc:
        raise ValueError("License payload is invalid.") from exc
    if not isinstance(payload, dict) or not payload.get("store"):
        raise ValueError("License is missing store.")
    return payload


def license_status(payload: dict, *, app_version: str = "", store_name: str = "") -> dict:
    """
    Evaluate a parsed payload.
    Returns dict: ok, reason, payload, expired, store_mismatch, version_blocked
    """
    result = {
        "ok": True,
        "reason": "Licensed",
        "payload": payload,
        "expired": False,
        "store_mismatch": False,
        "version_blocked": False,
    }
    expires = (payload.get("expires") or "").strip()
    if expires:
        try:
            exp = datetime.strptime(expires, "%Y-%m-%d").date()
            if date.today() > exp:
                result.update(ok=False, expired=True, reason=f"License expired {expires}.")
                return result
        except ValueError:
            result.update(ok=False, reason="License expiry date is invalid.")
            return result

    lic_store = (payload.get("store") or "").strip().upper()
    cfg_store = (store_name or "").strip().upper()
    if cfg_store and lic_store and cfg_store != lic_store:
        result.update(
            ok=False,
            store_mismatch=True,
            reason=f"License is for store '{payload.get('store')}', settings store is '{store_name}'.",
        )
        return result

    min_v = (payload.get("min_version") or "").strip()
    if min_v and app_version and _parse_version(app_version) < _parse_version(min_v):
        result.update(
            ok=False,
            version_blocked=True,
            reason=f"This license requires app v{min_v}+ (installed {app_version}). Update the app.",
        )
        return result

    return result


def read_policy(app_dir: Path) -> dict:
    """Optional license.policy.json next to the EXE for paid builds."""
    path = Path(app_dir) / "license.policy.json"
    if not path.exists():
        return {"enforce": False}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"enforce": False}
        return {"enforce": bool(data.get("enforce", False)), "raw": data}
    except Exception:
        return {"enforce": False}


def load_license_key(app_dir: Path, settings: dict = None) -> str:
    settings = settings or {}
    key = (settings.get("license_key") or "").strip()
    if key:
        return key
    path = Path(app_dir) / "license.key"
    if path.exists():
        try:
            return path.read_text(encoding="utf-8").strip()
        except Exception:
            return ""
    return ""


def evaluate_license(app_dir: Path, settings: dict, app_version: str) -> dict:
    """
    Full license evaluation for app startup / settings.
    Returns:
      enforced, present, ok, reason, payload, can_continue
    """
    policy = read_policy(app_dir)
    enforced = bool(policy.get("enforce")) or bool(settings.get("license_enforced"))
    # Dev / source runs can skip hard enforcement unless explicitly enforced
    if not getattr(sys, "frozen", False) and os.environ.get("4473_REQUIRE_LICENSE", "").strip() != "1":
        # Still report status, but allow continue when not enforced
        pass

    key = load_license_key(app_dir, settings)
    if not key:
        if enforced:
            return {
                "enforced": True,
                "present": False,
                "ok": False,
                "reason": "A license key is required. Paste it in Settings or place license.key next to the app.",
                "payload": None,
                "can_continue": False,
            }
        return {
            "enforced": False,
            "present": False,
            "ok": True,
            "reason": "Running without a license key (allowed).",
            "payload": None,
            "can_continue": True,
        }

    try:
        payload = parse_license(key)
        status = license_status(
            payload,
            app_version=app_version,
            store_name=settings.get("store_name", ""),
        )
        ok = bool(status["ok"])
        return {
            "enforced": enforced,
            "present": True,
            "ok": ok,
            "reason": status["reason"],
            "payload": payload,
            # Paid builds (enforce): must be valid. Free/legacy: warn but do not hard-lock.
            "can_continue": ok if enforced else True,
            **{k: status[k] for k in ("expired", "store_mismatch", "version_blocked")},
        }
    except ValueError as exc:
        return {
            "enforced": enforced,
            "present": True,
            "ok": False,
            "reason": str(exc),
            "payload": None,
            "can_continue": not enforced,
            "expired": False,
            "store_mismatch": False,
            "version_blocked": False,
        }


def save_license_key_file(app_dir: Path, key: str) -> Path:
    path = Path(app_dir) / "license.key"
    path.write_text((key or "").strip() + "\n", encoding="utf-8")
    return path


def needs_setup(settings: dict) -> bool:
    """Live store edition: never show the first-run wizard.

    Store PCs open with existing settings.json values, or factory defaults
    (state AZ, verification toggles on, Mon–Sat open days). Store name and
    Shared Audit Folder stay editable in Settings.
    """
    return False
