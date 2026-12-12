"""
Settings Manager
Handles password-protected app configuration stored in settings.json
next to the exe. Password / recovery PIN stored as SHA-256 hashes.
"""

import json
import hashlib
import secrets
from pathlib import Path

# Legacy factory default (still accepted until the store sets a custom password).
_DEFAULT_PASSWORD = "ai4473"
_PASSWORD_HASH = hashlib.sha256(_DEFAULT_PASSWORD.encode()).hexdigest()

_DEFAULTS = {
    "cwp_check_enabled":        True,
    "serial_verify_enabled":    True,
    "nics_paste_check_enabled": True,
    "shared_audit_folder":      "",
    "business_state":           "AZ",
    "store_name":               "",   # PF1 / PF2 / PF3
    "license_key":              "",
    "license_enforced":         False,  # paid builds can also ship license.policy.json
    "setup_completed":          False,
    "terms_accepted":           False,
    # Bulk Standard Audit only — Single Form always uses 1 parser worker.
    "bulk_parser_workers":      10,
    # Store identity matched against each 4473 Box 33 (and email templates).
    "ffl_number":               "",
    "ein_number":               "",
    # If True: NFA / Box 28 items require a Form 4. If False: treat like handgun
    # (21+, same-state resident, CWP or NICS) and do not require Form 4 / 3310.4.
    "require_form4_for_nfa":    True,
    # daily_use = front-counter PCs; backup_hub = the PC with the full daily backup dump.
    "pc_role":                  "daily_use",
    # Master folder for copies of HTML reports, debug JSON, rule feedback, coverage.
    "master_audit_folder":      "",
    # Support tab fields (editable in Settings).
    "support_contact":          "",
    "support_guides_path":      "",
    "support_remote_url":       "",  # TeamViewer / Quick Assist / etc.
    # Password: empty settings_password_hash means factory default ai4473.
    "settings_password_hash":   "",
    "settings_recovery_hash":   "",
    # Weekdays the FFL / State offices are open (0=Mon … 6=Sun). Brady delays
    # and under-21 10-day windows count only these days.
    "open_weekdays":            [0, 1, 2, 3, 4, 5],  # Mon–Sat default
    # Shared settings profile versioning (see parsers/settings_sync.py).
    "settings_profile_version": 0,
    "applied_settings_profile_version": 0,
    # Sell-package Phase 1 (see parsers/sell_setup.py). Defaults keep internal
    # PawnCo installs unchanged; sell mode surfaces setup gaps on the landing.
    "ntn_verify_enabled": True,
    "prc_verify_enabled": True,
    "cwp_transfers_allowed": "",  # "", "yes", or "no" — required when product_mode=sell
    "product_mode": "internal",  # "internal" | "sell"
    "release_policy_enabled": False,
    "release_allow_proceed": True,
    "release_allow_cwp": True,
    "release_allow_form4": True,
    "session_disclaimer_mode": "off",  # "off" | "once" | "every_session"
}


def _settings_path(app_dir: Path) -> Path:
    return app_dir / "settings.json"


def _hash_secret(value: str) -> str:
    return hashlib.sha256((value or "").strip().encode()).hexdigest()


def check_password(entered: str, settings: dict = None) -> bool:
    """Accept custom settings password, else factory default ai4473."""
    settings = settings or {}
    custom = (settings.get("settings_password_hash") or "").strip()
    digest = _hash_secret(entered)
    if custom:
        return digest == custom
    return digest == _PASSWORD_HASH


def check_recovery_pin(entered: str, settings: dict) -> bool:
    stored = (settings.get("settings_recovery_hash") or "").strip()
    if not stored or not (entered or "").strip():
        return False
    return _hash_secret(entered) == stored


def set_password(settings: dict, new_password: str) -> None:
    pw = (new_password or "").strip()
    if len(pw) < 4:
        raise ValueError("Password must be at least 4 characters.")
    settings["settings_password_hash"] = _hash_secret(pw)


def set_recovery_pin(settings: dict, pin: str) -> None:
    pin = (pin or "").strip()
    if len(pin) < 4:
        raise ValueError("Recovery PIN must be at least 4 characters.")
    settings["settings_recovery_hash"] = _hash_secret(pin)


def generate_recovery_pin() -> str:
    return f"{secrets.randbelow(1000000):06d}"


def load_settings(app_dir: Path) -> dict:
    path = _settings_path(app_dir)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            merged = dict(_DEFAULTS)
            merged.update(data)
            return merged
        except Exception:
            pass
    return dict(_DEFAULTS)


def save_settings(app_dir: Path, settings: dict) -> None:
    _settings_path(app_dir).write_text(
        json.dumps(settings, indent=2), encoding="utf-8"
    )


def factory_password_hint() -> str:
    return "Factory default password is ai4473 until you change it in Settings."
