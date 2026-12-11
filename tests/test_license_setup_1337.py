"""v1.3.37: HMAC licenses, setup detection, coverage HTML export, settings defaults."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "config"))
sys.path.insert(0, str(ROOT / "parsers"))

from license_manager import (  # noqa: E402
    evaluate_license,
    issue_license,
    load_policy,
    needs_setup,
    parse_license,
    startup_gate,
    verify_license_signature,
)
from settings_manager import _DEFAULTS, load_settings, save_settings  # noqa: E402
from activity_ledger import build_coverage_report_html  # noqa: E402


SECRET = "unit-test-license-secret-1337"


def _complete_settings(**overrides):
    base = {
        "store_name": "PF1",
        "business_state": "AZ",
        "shared_audit_folder": "/tmp/shared-audit",
        "license_key": "",
        "license_enforced": False,
        "setup_complete": True,
        "terms_accepted": True,
        "terms_accepted_at": "2026-03-11 10:00:00",
    }
    base.update(overrides)
    return base


def test_issue_parse_verify_roundtrip():
    key = issue_license(
        secret=SECRET,
        store="PF1",
        customer="Unit Test FFL",
        expires="2027-12-31",
        seats=2,
        features=["audit", "coverage"],
    )
    assert key.startswith("4473L1.")
    claims = parse_license(key)
    assert claims is not None
    assert claims["store"] == "PF1"
    assert claims["customer"] == "Unit Test FFL"
    assert claims["expires"] == "2027-12-31"
    assert claims["seats"] == 2
    assert verify_license_signature(key, secret=SECRET) is True
    assert verify_license_signature(key, secret="wrong") is False


def test_evaluate_enforced_requires_valid_key(tmp_path):
    policy = {
        "enforce": True,
        "require_license_when_enforced": True,
        "signing_secret": SECRET,
    }
    missing = evaluate_license(
        "",
        app_dir=tmp_path,
        settings={"license_enforced": True, "store_name": "PF1"},
        policy=policy,
    )
    assert missing.ok is False
    assert missing.allowed is False
    assert missing.reason == "missing"

    key = issue_license(secret=SECRET, store="PF1", expires="2099-01-01")
    ok = evaluate_license(
        key,
        app_dir=tmp_path,
        settings={"license_enforced": True, "store_name": "PF1"},
        policy=policy,
    )
    assert ok.ok is True
    assert ok.allowed is True
    assert ok.reason == "valid"


def test_evaluate_expired_and_store_mismatch():
    policy = {"enforce": True, "grace_days": 0, "signing_secret": SECRET}
    expired_key = issue_license(
        secret=SECRET, store="PF1", expires="2020-01-01"
    )
    status = evaluate_license(
        expired_key,
        settings={"license_enforced": True, "store_name": "PF1"},
        policy=policy,
        today=date(2026, 3, 11),
    )
    assert status.ok is False
    assert status.reason == "expired"
    assert status.allowed is False

    key = issue_license(secret=SECRET, store="PF1", expires="2099-01-01")
    mismatch = evaluate_license(
        key,
        settings={"license_enforced": True, "store_name": "PF2"},
        policy=policy,
    )
    assert mismatch.ok is False
    assert mismatch.reason == "store_mismatch"


def test_grace_days_allows_recent_expiry():
    policy = {"enforce": True, "grace_days": 10, "signing_secret": SECRET}
    expires = date.today() - timedelta(days=5)
    key = issue_license(secret=SECRET, store="PF1", expires=expires)
    status = evaluate_license(
        key,
        settings={"license_enforced": True, "store_name": "PF1"},
        policy=policy,
        today=date.today(),
    )
    assert status.ok is True
    assert status.allowed is True


def test_unenforced_allows_missing_key():
    status = evaluate_license(
        "",
        settings={"license_enforced": False},
        policy={"enforce": False},
    )
    assert status.ok is False
    assert status.allowed is True
    assert status.reason == "missing_unenforced"


def test_needs_setup_and_startup_gate(tmp_path):
    policy = {
        "require_setup": True,
        "require_terms": True,
        "require_store_name": True,
        "require_business_state": True,
        "require_shared_folder": True,
        "enforce": False,
        "signing_secret": SECRET,
    }
    empty = {}
    assert needs_setup(tmp_path, empty, policy=policy) is True

    partial = _complete_settings(terms_accepted=False)
    assert needs_setup(tmp_path, partial, policy=policy) is True

    complete = _complete_settings()
    assert needs_setup(tmp_path, complete, policy=policy) is False

    gate = startup_gate(tmp_path, complete, policy=policy)
    assert gate.allowed is True

    enforced_policy = dict(policy)
    enforced_policy["enforce"] = True
    bad = _complete_settings(license_enforced=True, license_key="")
    assert needs_setup(tmp_path, bad, policy=enforced_policy) is True
    gate_bad = startup_gate(tmp_path, bad, policy=enforced_policy)
    assert gate_bad.allowed is False
    assert gate_bad.reason in {"needs_setup", "missing"}


def test_load_policy_example_and_defaults(tmp_path):
    example = ROOT / "license.policy.json.example"
    assert example.exists()
    data = json.loads(example.read_text(encoding="utf-8"))
    (tmp_path / "license.policy.json").write_text(
        json.dumps(data), encoding="utf-8"
    )
    policy = load_policy(tmp_path)
    assert "enforce" in policy
    assert policy["require_setup"] is True
    assert policy["signing_secret_env"] == "AUDIT_TOOL_LICENSE_SECRET"


def test_settings_defaults_include_license_fields(tmp_path):
    assert "license_key" in _DEFAULTS
    assert "license_enforced" in _DEFAULTS
    assert _DEFAULTS["setup_complete"] is False
    settings = load_settings(tmp_path)
    assert settings["license_key"] == ""
    assert settings["license_enforced"] is False
    settings["license_key"] = "4473L1.test"
    settings["license_enforced"] = True
    settings["setup_complete"] = True
    settings["terms_accepted"] = True
    save_settings(tmp_path, settings)
    reloaded = load_settings(tmp_path)
    assert reloaded["license_key"] == "4473L1.test"
    assert reloaded["license_enforced"] is True
    assert reloaded["terms_accepted"] is True


def test_coverage_html_export_is_pii_free():
    result = {
        "start": "2024-03-01",
        "end": "2024-03-31",
        "events_in_range": 2,
        "missing_in": [
            {
                "serial": "IN_MISSING",
                "receipt_date": "03/11/2024",
                "make": "GLOCK",
                "model": "19",
            }
        ],
        "missing_out": [
            {
                "serial": "OUT_MISSING",
                "disposition_date": "03/16/2024",
                "make": "SIG",
                "model": "P365",
            }
        ],
        "covered_in": [],
        "covered_out": [],
    }
    html_text = build_coverage_report_html(
        result,
        store_name="PF1",
        start_text="03/01/2024",
        end_text="03/31/2024",
        ad_filename="ad.pdf",
    )
    assert "Daily / Range Coverage Report" in html_text
    assert "IN_MISSING" in html_text
    assert "OUT_MISSING" in html_text
    assert "PF1" in html_text
    assert "PII-free report" in html_text
    # No buyer PII values in the report body (disclaimer may mention field names).
    for banned in ("JANE DOE", "JOHN SMITH", "1 Main St", "123-45-6789"):
        assert banned not in html_text


def test_docs_and_issuer_tool_exist():
    assert (ROOT / "TERMS_OF_USE.md").exists()
    assert (ROOT / "COMMERCIAL_PROTECTION.md").exists()
    assert (ROOT / "license.policy.json.example").exists()
    assert (ROOT / "license_manager.py").exists()
    assert (ROOT / "setup_wizard.py").exists()
    assert (ROOT / "tools" / "issue_license.py").exists()
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "issue_license_cli", ROOT / "tools" / "issue_license.py"
    )
    issuer = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(issuer)
    rc = issuer.main(
        ["--store", "PF3", "--secret", SECRET, "--expires", "2099-06-01", "--verify"]
    )
    assert rc == 0


def test_version_is_1337():
    assert (ROOT / "version.txt").read_text(encoding="utf-8").strip() == "v1.3.37"
    # main_app patch constant
    text = (ROOT / "main_app.py").read_text(encoding="utf-8")
    assert 'VERSION = "v1.3.37"' in text
    assert "Gun Book Audit — BETA (not Standard Bulk)" in text
    assert "license_enforced" in text
    assert "run_setup_wizard" in text or "_run_setup_wizard" in text
