"""
Settings Manager
Handles password-protected app configuration stored in settings.json
next to the exe. Password is stored as a SHA-256 hash.
"""

import json
import hashlib
from pathlib import Path

# Password hash for "ai4473"
_PASSWORD_HASH = hashlib.sha256("ai4473".encode()).hexdigest()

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
}


def _settings_path(app_dir: Path) -> Path:
    return app_dir / "settings.json"


def check_password(entered: str) -> bool:
    return hashlib.sha256(entered.strip().encode()).hexdigest() == _PASSWORD_HASH


def load_settings(app_dir: Path) -> dict:
    path = _settings_path(app_dir)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            # Merge with defaults so new keys always exist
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
