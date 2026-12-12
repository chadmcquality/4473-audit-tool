"""Sell-package setup helpers (v1.3.45 Phase 1).

Settings-only controls for getting a store ready to sell. Does **not** change
compliance finding codes, severities, or pass/fail rules.
"""

from __future__ import annotations

from typing import Any

# Info-tip copy shown via Settings (i) buttons.
SETTING_TIPS: dict[str, str] = {
    "ntn_verify_enabled": (
        "NTN verify (Single Form): after the audit, paste the NICS/POC result and "
        "confirm the NTN matches Box 27.b. Turn off only for stores that never "
        "run that helper step."
    ),
    "prc_verify_enabled": (
        "PRC verify (Single Form): physical reconciliation — type the serial from "
        "the firearm (and related physical/document checks gated with this pack). "
        "Default on for sell packages."
    ),
    "cwp_transfers_allowed": (
        "Store policy: does this FFL allow CWP / permit-exempt transfers (Box 29)? "
        "Choose Yes or No before a sell-mode install is considered set up. "
        "This does not change audit finding rules — it records store policy."
    ),
    "product_mode": (
        "internal = PawnCo / development (no sell setup banner). "
        "sell = customer-facing package; landing shows MUST COMPLETE SETUP when "
        "required sell settings are still blank or unsafe."
    ),
    "release_policy_enabled": (
        "Optional release-path pack. When enabled, record which release paths this "
        "store uses (NICS Proceed, CWP exempt, Form 4 / NFA). Phase 1 stores the "
        "policy only — it does not alter compliance flags."
    ),
    "release_allow_proceed": (
        "Allow NICS/POC Proceed (or equivalent) as a release path for this store."
    ),
    "release_allow_cwp": (
        "Allow CWP / permit-exempt release path for this store (when state law allows)."
    ),
    "release_allow_form4": (
        "Allow Form 4 / NFA approval as a release path for this store."
    ),
    "session_disclaimer_mode": (
        "How often to surface the compliance disclaimer after first-run Terms: "
        "off (default), once (one more acknowledgment), or every_session "
        "(each app launch). Phase 1 stores the mode; dialog wiring may follow."
    ),
    "serial_verify_enabled": (
        "Prompt to type the serial from the physical firearm on Single Form Check."
    ),
    "cwp_check_enabled": (
        "When Box 29 is used, prompt to confirm CWP / permit expiration on Single Form."
    ),
    "nics_paste_check_enabled": (
        "Legacy NICS paste toggle. Prefer NTN verify for sell packages; both must "
        "be on for the NICS paste helper to run."
    ),
}

_CWP_YES = frozenset({"yes", "y", "true", "1", "allowed"})
_CWP_NO = frozenset({"no", "n", "false", "0", "not_allowed", "disallowed"})
_PRODUCT_MODES = frozenset({"internal", "sell"})
_DISCLAIMER_MODES = frozenset({"off", "once", "every_session"})

BASIC_CHECK_KEYS = (
    "serial_verify_enabled",
    "cwp_check_enabled",
    "nics_paste_check_enabled",
    "ntn_verify_enabled",
    "prc_verify_enabled",
)

SELL_SYNCABLE_KEYS = (
    "ntn_verify_enabled",
    "prc_verify_enabled",
    "cwp_transfers_allowed",
    "product_mode",
    "release_policy_enabled",
    "release_allow_proceed",
    "release_allow_cwp",
    "release_allow_form4",
    "session_disclaimer_mode",
)


def is_sell_mode(settings: dict | None) -> bool:
    settings = settings or {}
    return (settings.get("product_mode") or "").strip().lower() == "sell"


def cwp_transfers_allowed(settings: dict | None) -> str:
    """Normalize to 'yes', 'no', or '' (unset)."""
    settings = settings or {}
    raw = settings.get("cwp_transfers_allowed", "")
    if raw is True:
        return "yes"
    if raw is False:
        return "no"
    s = str(raw or "").strip().lower()
    if s in _CWP_YES:
        return "yes"
    if s in _CWP_NO:
        return "no"
    return ""


def default_basic_checks_ok(settings: dict | None) -> bool:
    """True when default Single Form verification toggles are all enabled."""
    settings = settings or {}
    for key in BASIC_CHECK_KEYS:
        if not bool(settings.get(key, True)):
            return False
    return True


def sell_setup_gaps(settings: dict | None) -> list[str]:
    """Human-readable sell-readiness gaps. Empty when not in sell mode."""
    settings = settings or {}
    if not is_sell_mode(settings):
        return []
    gaps: list[str] = []
    if not cwp_transfers_allowed(settings):
        gaps.append("CWP transfers policy not set (choose Yes or No)")
    if not default_basic_checks_ok(settings):
        gaps.append("One or more basic Single Form verification checks are off")
    if not (settings.get("store_name") or "").strip():
        gaps.append("Store name is blank")
    if not (settings.get("business_state") or "").strip():
        gaps.append("Business state is blank")
    mode = (settings.get("session_disclaimer_mode") or "off").strip().lower()
    if mode == "off":
        gaps.append("Session disclaimer mode is off (set once or every_session for sell)")
    return gaps


def sell_setup_blocking_gaps(settings: dict | None) -> list[str]:
    """Gaps that block considering sell setup complete (subset of sell_setup_gaps)."""
    settings = settings or {}
    if not is_sell_mode(settings):
        return []
    blocking: list[str] = []
    if not cwp_transfers_allowed(settings):
        blocking.append("CWP transfers policy not set (choose Yes or No)")
    if not default_basic_checks_ok(settings):
        blocking.append("One or more basic Single Form verification checks are off")
    if not (settings.get("store_name") or "").strip():
        blocking.append("Store name is blank")
    return blocking


def normalize_product_mode(value: Any) -> str:
    s = str(value or "internal").strip().lower()
    return s if s in _PRODUCT_MODES else "internal"


def normalize_disclaimer_mode(value: Any) -> str:
    s = str(value or "off").strip().lower().replace("-", "_").replace(" ", "_")
    if s in ("every", "always", "each_session", "each_launch"):
        s = "every_session"
    return s if s in _DISCLAIMER_MODES else "off"


def validate_sell_settings(settings: dict) -> str | None:
    """Return an error message if Settings values are invalid, else None."""
    mode = normalize_product_mode(settings.get("product_mode"))
    settings["product_mode"] = mode
    disc = normalize_disclaimer_mode(settings.get("session_disclaimer_mode"))
    settings["session_disclaimer_mode"] = disc
    cwp = cwp_transfers_allowed(settings)
    settings["cwp_transfers_allowed"] = cwp
    if mode == "sell" and not cwp:
        return "Sell mode requires CWP transfers policy: choose Yes or No."
    if mode == "sell" and not default_basic_checks_ok(settings):
        return (
            "Sell mode expects basic Single Form checks on "
            "(serial, CWP check, NICS paste, NTN verify, PRC verify)."
        )
    return None


def tip_for(key: str) -> str:
    return SETTING_TIPS.get(key, "")
