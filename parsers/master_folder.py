"""Copy audit artifacts into the optional master audit folder (local only)."""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path


def master_root(settings: dict) -> Path | None:
    raw = (settings or {}).get("master_audit_folder") or ""
    if not raw.strip():
        return None
    path = Path(raw.strip())
    try:
        path.mkdir(parents=True, exist_ok=True)
        (path / "reports").mkdir(exist_ok=True)
        (path / "debug").mkdir(exist_ok=True)
        (path / "rule_feedback").mkdir(exist_ok=True)
        (path / "verifications").mkdir(exist_ok=True)
        (path / "coverage").mkdir(exist_ok=True)
        return path
    except Exception:
        return None


def copy_report_bundle(settings: dict, report_path: str, *, label: str = "") -> list[str]:
    """Copy HTML report + sibling .debug.json into master folder. Returns copied paths."""
    root = master_root(settings)
    if not root:
        return []
    src = Path(report_path)
    if not src.is_file():
        return []
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    store = (settings.get("store_name") or "store").strip() or "store"
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in (label or src.stem))[:60]
    copied = []
    dest = root / "reports" / f"{stamp}_{store}_{safe}{src.suffix}"
    try:
        shutil.copy2(src, dest)
        copied.append(str(dest))
    except Exception:
        return copied
    debug = src.with_suffix(src.suffix + ".debug.json")
    if not debug.is_file():
        debug = Path(str(src) + ".debug.json")
    if debug.is_file():
        try:
            ddest = root / "debug" / (dest.stem + ".debug.json")
            shutil.copy2(debug, ddest)
            copied.append(str(ddest))
        except Exception:
            pass
    return copied


def save_rule_feedback(settings: dict, payload: dict) -> str:
    """Persist exported incorrect-rule feedback JSON into master folder."""
    root = master_root(settings)
    if not root:
        return ""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = root / "rule_feedback" / f"rule_feedback_{stamp}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(path)


def write_index_line(settings: dict, kind: str, path: str, note: str = "") -> None:
    root = master_root(settings)
    if not root:
        return
    index = root / "INDEX.txt"
    line = f"{datetime.now().isoformat()} | {kind} | {path} | {note}\n"
    with index.open("a", encoding="utf-8") as f:
        f.write(line)
