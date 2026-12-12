"""Versioned store-settings profiles via the Shared Audit Folder (local/Drive).

PawnCo / store admin publishes a JSON profile to the shared folder. Each PC
pulls it on startup and from Settings → Check for settings updates.

Layout under shared_audit_folder:
  settings_profiles/
    all.json              # applies to every store (lowest precedence for store keys)
    store_PF1.json        # optional per-store overlay (store_name match)
    README.txt

Profiles carry settings_profile_version (int). Local settings track
applied_settings_profile_version. Only SYNCABLE_KEYS are imported — never
passwords, licenses, FFL/EIN, paths unique to one PC.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

SYNCABLE_KEYS = (
    "open_weekdays",
    "require_form4_for_nfa",
    "cwp_check_enabled",
    "serial_verify_enabled",
    "nics_paste_check_enabled",
    "bulk_parser_workers",
    "business_state",
    "support_contact",
    "support_guides_path",
    "support_remote_url",
    # Sell-package Phase 1 (no FFL / passwords / license / PC paths).
    "ntn_verify_enabled",
    "prc_verify_enabled",
    "cwp_transfers_allowed",
    "product_mode",
    "release_policy_enabled",
    "release_allow_proceed",
    "release_allow_cwp",
    "release_allow_form4",
    "session_disclaimer_mode",
    # Deliberately NOT synced: ffl_number, ein_number, store_name, license_*,
    # password hashes, pc_role, master_audit_folder, shared_audit_folder.
)

PROFILE_DIRNAME = "settings_profiles"


def profiles_dir(shared_folder: str) -> Path | None:
    raw = (shared_folder or "").strip()
    if not raw:
        return None
    path = Path(raw) / PROFILE_DIRNAME
    try:
        path.mkdir(parents=True, exist_ok=True)
        readme = path / "README.txt"
        if not readme.exists():
            readme.write_text(
                "PawnCo 4473 Audit Tool — shared settings profiles\n"
                "================================================\n"
                "Publish all.json and/or store_<STORE>.json from Settings.\n"
                "Each file needs settings_profile_version (integer).\n"
                "PCs pull updates when the remote version is newer than\n"
                "applied_settings_profile_version in local settings.json.\n"
                "Passwords, licenses, FFL/EIN, and PC paths are never synced.\n",
                encoding="utf-8",
            )
        return path
    except Exception:
        return None


def _profile_payload(settings: dict, *, scope: str, store_name: str = "") -> dict:
    body = {k: settings.get(k) for k in SYNCABLE_KEYS if k in settings}
    version = int(settings.get("settings_profile_version") or 1)
    return {
        "export_type": "settings_profile",
        "settings_profile_version": version,
        "scope": scope,  # "all" | "store"
        "store_name": (store_name or settings.get("store_name") or "").strip(),
        "published_at": datetime.now().isoformat(timespec="seconds"),
        "syncable_keys": list(SYNCABLE_KEYS),
        "settings": body,
    }


def publish_profile(
    shared_folder: str,
    settings: dict,
    *,
    target: str = "all",
) -> str:
    """
    Write profile JSON. target='all' → all.json; target='store' → store_<name>.json.
    Bumps settings_profile_version on the local settings dict before write.
    Returns path written.
    """
    root = profiles_dir(shared_folder)
    if not root:
        raise ValueError("Set Shared Audit Folder in Settings before publishing.")
    store = (settings.get("store_name") or "").strip() or "STORE"
    current = int(settings.get("settings_profile_version") or 0)
    settings["settings_profile_version"] = current + 1
    if target == "store":
        payload = _profile_payload(settings, scope="store", store_name=store)
        path = root / f"store_{store}.json"
    else:
        payload = _profile_payload(settings, scope="all")
        path = root / "all.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(path)


def _read_profile(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        return data
    except Exception:
        return None


def remote_profile_candidates(shared_folder: str, store_name: str = "") -> list[dict]:
    root = profiles_dir(shared_folder)
    if not root:
        return []
    out = []
    for name in ("all.json",):
        data = _read_profile(root / name)
        if data:
            out.append(data)
    store = (store_name or "").strip()
    if store:
        data = _read_profile(root / f"store_{store}.json")
        if data:
            out.append(data)
    return out


def best_remote_version(shared_folder: str, store_name: str = "") -> int:
    vers = [
        int(p.get("settings_profile_version") or 0)
        for p in remote_profile_candidates(shared_folder, store_name)
    ]
    return max(vers) if vers else 0


def apply_remote_profiles(settings: dict, shared_folder: str) -> dict:
    """
    Merge remote profiles into settings if remote version > applied version.
    Returns {updated: bool, from_version, to_version, keys, message}.
    """
    store = (settings.get("store_name") or "").strip()
    applied = int(settings.get("applied_settings_profile_version") or 0)
    candidates = remote_profile_candidates(shared_folder, store)
    if not candidates:
        return {
            "updated": False,
            "from_version": applied,
            "to_version": applied,
            "keys": [],
            "message": "No shared settings profiles found.",
        }
    remote_ver = max(int(p.get("settings_profile_version") or 0) for p in candidates)
    if remote_ver <= applied:
        return {
            "updated": False,
            "from_version": applied,
            "to_version": remote_ver,
            "keys": [],
            "message": f"Already up to date (applied v{applied}, remote v{remote_ver}).",
        }
    # Apply all.json first, then store overlay (later wins).
    changed = []
    for payload in sorted(
        candidates,
        key=lambda p: (0 if p.get("scope") == "all" else 1, int(p.get("settings_profile_version") or 0)),
    ):
        body = payload.get("settings") or {}
        for key in SYNCABLE_KEYS:
            if key not in body:
                continue
            if settings.get(key) != body[key]:
                settings[key] = body[key]
                changed.append(key)
    settings["applied_settings_profile_version"] = remote_ver
    settings["settings_profile_version"] = max(
        int(settings.get("settings_profile_version") or 0), remote_ver
    )
    return {
        "updated": True,
        "from_version": applied,
        "to_version": remote_ver,
        "keys": sorted(set(changed)),
        "message": f"Applied settings profile v{remote_ver} ({len(set(changed))} key(s)).",
    }
