"""
HMAC license issue / parse / evaluate + first-run setup detection (v1.3.37).

License tokens are signed with HMAC-SHA256. Evaluation consults license.policy.json
(when present) and settings.json fields license_key / license_enforced.

Does not alter Form 4473 / A&D compliance rules.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

LICENSE_PREFIX = "4473L1"
POLICY_FILENAME = "license.policy.json"
DEFAULT_POLICY = {
    "enforce": False,
    "require_setup": True,
    "require_terms": True,
    "require_store_name": True,
    "require_business_state": True,
    "require_shared_folder": True,
    "require_license_when_enforced": True,
    "grace_days": 0,
    "signing_secret_env": "AUDIT_TOOL_LICENSE_SECRET",
    # Optional: set only on issuer machines / tests — never ship a production
    # signing secret in the customer policy file.
    "signing_secret": "",
}

# Development / offline fallback used only when env + policy secret are empty.
# Issuers should override via AUDIT_TOOL_LICENSE_SECRET.
_DEV_FALLBACK_SECRET = "4473-audit-tool-dev-license-secret-v1"


@dataclass
class LicenseStatus:
    """Result of evaluate_license / startup gate checks."""

    ok: bool
    allowed: bool
    reason: str = ""
    message: str = ""
    claims: dict = field(default_factory=dict)
    enforced: bool = False
    expires: str = ""

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "allowed": self.allowed,
            "reason": self.reason,
            "message": self.message,
            "claims": dict(self.claims or {}),
            "enforced": self.enforced,
            "expires": self.expires,
        }


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + pad).encode("ascii"))


def _parse_iso_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def app_dir_from(path: Any) -> Path:
    return Path(path)


def policy_path(app_dir: Any) -> Path:
    return app_dir_from(app_dir) / POLICY_FILENAME


def load_policy(app_dir: Any) -> dict:
    """Load license.policy.json next to the app; merge with defaults."""
    merged = dict(DEFAULT_POLICY)
    path = policy_path(app_dir)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged.update(data)
        except Exception:
            pass
    return merged


def get_signing_secret(policy: Optional[dict] = None, *, secret: str = "") -> str:
    """Resolve HMAC secret: explicit arg → env → policy → dev fallback."""
    if secret and str(secret).strip():
        return str(secret).strip()
    pol = dict(policy or {})
    env_name = str(pol.get("signing_secret_env") or "AUDIT_TOOL_LICENSE_SECRET").strip()
    if env_name:
        env_val = (os.environ.get(env_name) or "").strip()
        if env_val:
            return env_val
    pol_secret = str(pol.get("signing_secret") or "").strip()
    if pol_secret:
        return pol_secret
    return _DEV_FALLBACK_SECRET


def _sign_payload(payload_b64: str, secret: str) -> str:
    digest = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return _b64url_encode(digest)


def issue_license(
    claims: Optional[dict] = None,
    *,
    secret: str = "",
    policy: Optional[dict] = None,
    store: str = "",
    customer: str = "",
    issued: Any = None,
    expires: Any = None,
    seats: int = 1,
    features: Optional[list] = None,
) -> str:
    """
    Issue an HMAC license token.

    Token format: 4473L1.<payload_b64url>.<sig_b64url>
    """
    data = dict(claims or {})
    if store:
        data["store"] = str(store).strip()
    if customer:
        data["customer"] = str(customer).strip()
    if issued is not None:
        d = _parse_iso_date(issued)
        data["issued"] = d.isoformat() if d else str(issued)
    else:
        data.setdefault("issued", date.today().isoformat())
    if expires is not None:
        d = _parse_iso_date(expires)
        data["expires"] = d.isoformat() if d else str(expires)
    data.setdefault("seats", int(seats) if seats else 1)
    if features is not None:
        data["features"] = list(features)
    else:
        data.setdefault("features", ["audit", "coverage"])
    data["v"] = int(data.get("v") or 1)

    payload_raw = json.dumps(data, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_raw)
    sig = _sign_payload(payload_b64, get_signing_secret(policy, secret=secret))
    return f"{LICENSE_PREFIX}.{payload_b64}.{sig}"


def parse_license(license_key: str) -> Optional[dict]:
    """
    Parse a license token without verifying the signature.

    Returns claims dict or None if the token is malformed.
    """
    key = (license_key or "").strip()
    if not key:
        return None
    parts = key.split(".")
    if len(parts) != 3:
        return None
    prefix, payload_b64, _sig = parts
    if prefix != LICENSE_PREFIX:
        return None
    try:
        raw = _b64url_decode(payload_b64)
        data = json.loads(raw.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    return data


def verify_license_signature(
    license_key: str,
    *,
    secret: str = "",
    policy: Optional[dict] = None,
) -> bool:
    key = (license_key or "").strip()
    parts = key.split(".")
    if len(parts) != 3 or parts[0] != LICENSE_PREFIX:
        return False
    payload_b64, sig = parts[1], parts[2]
    expected = _sign_payload(payload_b64, get_signing_secret(policy, secret=secret))
    return hmac.compare_digest(expected, sig)


def evaluate_license(
    license_key: str = "",
    *,
    app_dir: Any = None,
    settings: Optional[dict] = None,
    policy: Optional[dict] = None,
    secret: str = "",
    today: Any = None,
) -> LicenseStatus:
    """
    Evaluate a license key against policy + settings.

    When enforcement is off, missing/invalid keys are reported but still allowed.
    When enforcement is on, a valid unexpired signature is required.
    """
    settings = dict(settings or {})
    if policy is None:
        policy = load_policy(app_dir) if app_dir is not None else dict(DEFAULT_POLICY)
    else:
        policy = {**DEFAULT_POLICY, **dict(policy)}

    enforced = bool(settings.get("license_enforced")) or bool(policy.get("enforce"))
    key = (license_key or settings.get("license_key") or "").strip()
    today_d = _parse_iso_date(today) or date.today()
    grace = int(policy.get("grace_days") or 0)

    if not key:
        if enforced and policy.get("require_license_when_enforced", True):
            return LicenseStatus(
                ok=False,
                allowed=False,
                reason="missing",
                message="A license key is required. Enter one in Setup or Settings.",
                enforced=enforced,
            )
        return LicenseStatus(
            ok=False,
            allowed=True,
            reason="missing_unenforced",
            message="No license key on file (enforcement is off).",
            enforced=enforced,
        )

    claims = parse_license(key)
    if claims is None:
        return LicenseStatus(
            ok=False,
            allowed=not enforced,
            reason="malformed",
            message="License key is malformed.",
            enforced=enforced,
        )

    if not verify_license_signature(key, secret=secret, policy=policy):
        return LicenseStatus(
            ok=False,
            allowed=not enforced,
            reason="bad_signature",
            message="License signature is invalid.",
            claims=claims,
            enforced=enforced,
        )

    expires_s = str(claims.get("expires") or "").strip()
    expires_d = _parse_iso_date(expires_s) if expires_s else None
    if expires_d is not None:
        effective_end = expires_d + timedelta(days=max(0, grace))
        if today_d > effective_end:
            return LicenseStatus(
                ok=False,
                allowed=not enforced,
                reason="expired",
                message=f"License expired on {expires_d.isoformat()}.",
                claims=claims,
                enforced=enforced,
                expires=expires_d.isoformat(),
            )

    # Optional store binding — soft match when both present
    claim_store = str(claims.get("store") or "").strip().upper()
    setting_store = str(settings.get("store_name") or "").strip().upper()
    if claim_store and setting_store and claim_store != setting_store:
        return LicenseStatus(
            ok=False,
            allowed=not enforced,
            reason="store_mismatch",
            message=(
                f"License store '{claims.get('store')}' does not match "
                f"configured store '{settings.get('store_name')}'."
            ),
            claims=claims,
            enforced=enforced,
            expires=expires_d.isoformat() if expires_d else "",
        )

    return LicenseStatus(
        ok=True,
        allowed=True,
        reason="valid",
        message="License valid.",
        claims=claims,
        enforced=enforced,
        expires=expires_d.isoformat() if expires_d else "",
    )


def needs_setup(
    app_dir: Any = None,
    settings: Optional[dict] = None,
    policy: Optional[dict] = None,
) -> bool:
    """
    True when first-run setup should run before the main landing screen.

    Controlled by license.policy.json require_* flags and settings completeness.
    """
    settings = dict(settings or {})
    if policy is None:
        policy = load_policy(app_dir) if app_dir is not None else dict(DEFAULT_POLICY)
    else:
        policy = {**DEFAULT_POLICY, **dict(policy)}

    if not policy.get("require_setup", True):
        return False

    if settings.get("setup_complete"):
        # Still re-check hard requirements that may have been cleared.
        pass
    else:
        return True

    if policy.get("require_terms", True) and not settings.get("terms_accepted"):
        return True
    if policy.get("require_store_name", True) and not str(
        settings.get("store_name") or ""
    ).strip():
        return True
    if policy.get("require_business_state", True) and not str(
        settings.get("business_state") or ""
    ).strip():
        return True
    if policy.get("require_shared_folder", True) and not str(
        settings.get("shared_audit_folder") or ""
    ).strip():
        return True

    enforced = bool(settings.get("license_enforced")) or bool(policy.get("enforce"))
    if enforced and policy.get("require_license_when_enforced", True):
        status = evaluate_license(
            settings.get("license_key") or "",
            app_dir=app_dir,
            settings=settings,
            policy=policy,
        )
        if not status.ok:
            return True

    return False


def startup_gate(
    app_dir: Any,
    settings: Optional[dict] = None,
    *,
    policy: Optional[dict] = None,
    today: Any = None,
) -> LicenseStatus:
    """
    Combined startup check used by AuditApp.

    Returns allowed=False when setup is incomplete or an enforced license fails.
    """
    settings = dict(settings or {})
    if policy is None:
        policy = load_policy(app_dir)
    else:
        policy = {**DEFAULT_POLICY, **dict(policy)}

    if needs_setup(app_dir, settings, policy=policy):
        return LicenseStatus(
            ok=False,
            allowed=False,
            reason="needs_setup",
            message="First-run setup is required before using the audit tool.",
            enforced=bool(settings.get("license_enforced")) or bool(policy.get("enforce")),
        )

    return evaluate_license(
        settings.get("license_key") or "",
        app_dir=app_dir,
        settings=settings,
        policy=policy,
        today=today,
    )
