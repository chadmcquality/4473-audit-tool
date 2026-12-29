"""
Audit Engine
Matches a parsed Form4473 against its A&D book record(s) by serial number,
detects which transaction scenario applies, and runs all rule checks from
config/rules_config.json.

Output: a list of Finding objects, each tagged as 'actual_error',
'potential_error', or informational, which the report generator turns into
the final summary.
"""

import json
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from spell_check import find_misspellings

def _resource_base_dir() -> Path:
    """Returns the correct base directory for bundled resources (like
    config/rules_config.json) whether running as a normal Python script or
    as a PyInstaller-bundled executable. PyInstaller extracts bundled data
    files to a temporary directory at runtime (sys._MEIPASS) -- a plain
    Path(__file__).parent.parent lookup, which works fine for a normal
    script, silently breaks inside a frozen executable since __file__
    doesn't point to a real on-disk location backed by sibling files in
    that case."""
    if getattr(sys, "frozen", False):
        return Path(sys._MEIPASS)
    return Path(__file__).parent.parent


CONFIG_PATH = _resource_base_dir() / "config" / "rules_config.json"


@dataclass
class Finding:
    severity: str  # 'actual_error' | 'potential_error' | 'info'
    code: str
    message: str
    box_reference: str = ""


@dataclass
class AuditResult:
    transaction_number: str
    buyer_name: str = ""
    scenario: str = ""
    findings: list = field(default_factory=list)  # list[Finding]
    outside_ad_range: bool = False  # True if this form's date falls outside the A&D book export's covered range
    matched_form4: object = None  # Form4Record if this form has a matched NFA Form 4 attachment
    matched_ad_page: int = None   # source_page of the matched A&D record (for direct page link)
    # Fingerprints of A&D rows paired during per-form audit — used by batch
    # reconciliation so a GOOD form cannot leave its paired A&D row unmatched.
    matched_ad_keys: list = field(default_factory=list)

    @property
    def has_actual_errors(self) -> bool:
        return any(f.severity == "actual_error" for f in self.findings)

    @property
    def has_potential_errors(self) -> bool:
        return any(f.severity == "potential_error" for f in self.findings)

    @property
    def status(self) -> str:
        if self.scenario == "skipped_handwritten_unreadable":
            return "SKIPPED - HANDWRITTEN/UNREADABLE"
        if self.outside_ad_range:
            return "OUTSIDE A&D DATE RANGE"
        if self.scenario in (
            "scenario_nics_run_not_transferred",
            "scenario_pending_incomplete",
            "scenario_denied_or_cancelled",
        ):
            # Cancelled / denied / blank-36 are not completed transfers.
            if self.has_actual_errors:
                return "ACTUAL ERROR"
            return "NOT TRANSFERRED"
        if self.has_actual_errors:
            return "ACTUAL ERROR"
        if self.has_potential_errors:
            return "POTENTIAL ERROR"
        return "GOOD"


def load_rules() -> dict:
    with open(CONFIG_PATH) as f:
        return json.load(f)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().upper()



def _box29_permit_wording_valid(value: str, business_state: str) -> bool:
    """Strict wording only; this is NOT a determination of NICS-exemption eligibility.

    Accepted: exactly one configured-state token (abbreviation or full name)
    AND exactly one permit token (CWP or CONCEALED WEAPONS PERMIT), either order.
    No other words, punctuation, duplicates or abbreviations (e.g. CCW).
    """
    states = {
        "AL":"ALABAMA", "AK":"ALASKA", "AZ":"ARIZONA", "AR":"ARKANSAS",
        "CA":"CALIFORNIA", "CO":"COLORADO", "CT":"CONNECTICUT", "DE":"DELAWARE",
        "FL":"FLORIDA", "GA":"GEORGIA", "HI":"HAWAII", "ID":"IDAHO",
        "IL":"ILLINOIS", "IN":"INDIANA", "IA":"IOWA", "KS":"KANSAS",
        "KY":"KENTUCKY", "LA":"LOUISIANA", "ME":"MAINE", "MD":"MARYLAND",
        "MA":"MASSACHUSETTS", "MI":"MICHIGAN", "MN":"MINNESOTA", "MS":"MISSISSIPPI",
        "MO":"MISSOURI", "MT":"MONTANA", "NE":"NEBRASKA", "NV":"NEVADA",
        "NH":"NEW HAMPSHIRE", "NJ":"NEW JERSEY", "NM":"NEW MEXICO", "NY":"NEW YORK",
        "NC":"NORTH CAROLINA", "ND":"NORTH DAKOTA", "OH":"OHIO", "OK":"OKLAHOMA",
        "OR":"OREGON", "PA":"PENNSYLVANIA", "RI":"RHODE ISLAND", "SC":"SOUTH CAROLINA",
        "SD":"SOUTH DAKOTA", "TN":"TENNESSEE", "TX":"TEXAS", "UT":"UTAH",
        "VT":"VERMONT", "VA":"VIRGINIA", "WA":"WASHINGTON", "WV":"WEST VIRGINIA",
        "WI":"WISCONSIN", "WY":"WYOMING", "DC":"DISTRICT OF COLUMBIA",
    }
    state = (business_state or "AZ").strip().upper()
    if state not in states:
        return False
    state_tokens = {state, states[state]}
    permit_tokens = {"CWP", "CONCEALED WEAPONS PERMIT"}
    permitted = set()
    permitted.update(a + " " + b for a in state_tokens for b in permit_tokens)
    permitted.update(b + " " + a for a in state_tokens for b in permit_tokens)
    return _norm(value) in permitted


def _extract_id_state(id_type: str) -> str:
    """Extracts the issuing state abbreviation from a Box 26.a ID type string
    (e.g. 'AZ DL' -> 'AZ', 'TX DL' -> 'TX', 'KANSAS DL' -> 'KS').
    Returns empty string if not determinable (e.g. US Passport, Military ID)."""
    if not id_type:
        return ""
    s = id_type.strip().upper()
    # Full state name mappings for states that buyers sometimes write out
    state_names = {
        "ALABAMA": "AL", "ALASKA": "AK", "ARIZONA": "AZ", "ARKANSAS": "AR",
        "CALIFORNIA": "CA", "COLORADO": "CO", "CONNECTICUT": "CT", "DELAWARE": "DE",
        "FLORIDA": "FL", "GEORGIA": "GA", "HAWAII": "HI", "IDAHO": "ID",
        "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA", "KANSAS": "KS",
        "KENTUCKY": "KY", "LOUISIANA": "LA", "MAINE": "ME", "MARYLAND": "MD",
        "MASSACHUSETTS": "MA", "MICHIGAN": "MI", "MINNESOTA": "MN", "MISSISSIPPI": "MS",
        "MISSOURI": "MO", "MONTANA": "MT", "NEBRASKA": "NE", "NEVADA": "NV",
        "NEW HAMPSHIRE": "NH", "NEW JERSEY": "NJ", "NEW MEXICO": "NM", "NEW YORK": "NY",
        "NORTH CAROLINA": "NC", "NORTH DAKOTA": "ND", "OHIO": "OH", "OKLAHOMA": "OK",
        "OREGON": "OR", "PENNSYLVANIA": "PA", "RHODE ISLAND": "RI",
        "SOUTH CAROLINA": "SC", "SOUTH DAKOTA": "SD", "TENNESSEE": "TN", "TEXAS": "TX",
        "UTAH": "UT", "VERMONT": "VT", "VIRGINIA": "VA", "WASHINGTON": "WA",
        "WEST VIRGINIA": "WV", "WISCONSIN": "WI", "WYOMING": "WY",
    }
    for name, abbr in state_names.items():
        if s.startswith(name + " "):
            return abbr
    # Two-letter abbreviation at the start: "AZ DL", "TX ID", etc.
    m = re.match(r"^([A-Z]{2})\s+(DL|ID|DRIVER|STATE)", s)
    if m:
        return m.group(1)
    return ""


def _trailing_state_code(s: str) -> str | None:
    """Extracts a trailing 2-letter state code from a 'CITY, ST' style
    string (e.g. 'SEATTLE, WA' -> 'WA'). Returns None if no such code is
    present (e.g. a foreign country name, or a bare city with no state)."""
    if not s:
        return None
    m = re.search(r",\s*([A-Za-z]{2})\s*$", s)
    return m.group(1).upper() if m else None


def _norm_nospace(s: str) -> str:
    """Like _norm(), but strips ALL whitespace (not just collapsing
    repeated whitespace) and punctuation. Some A&D book PDF exports have a
    text-extraction quirk that plants a stray space in the middle of a
    word (e.g. 'CREEDMOOR' extracts as 'CREEDMOO R') -- that's a PDF
    artifact, not a real data difference, and _norm()'s whitespace-
    collapsing alone won't catch it since the space isn't a *repeated*
    one. No legitimate firearm field genuinely differs only in where its
    whitespace or punctuation falls (e.g. 'HOWA, LEGACY SPORTS' vs 'HOWA
    LEGACY SPORTS'), so stripping both entirely before comparing is safe."""
    s = re.sub(r"[.,]", "", s or "")
    return re.sub(r"\s+", "", s).strip().upper()


def _norm_loose(s: str) -> str:
    """Strip punctuation too, for fields where formatting varies (e.g. 'GLOCK, INC.' vs 'GLOCK INC').
    Punctuation is replaced with a space, not deleted outright -- deleting it
    outright would merge two separate words that happen to be joined by a
    comma with no following space (e.g. an A&D book export rendering two
    middle names as 'GREGORY,LEE' would otherwise collapse into the single
    token 'GREGORYLEE', breaking any word-set name comparison against it)."""
    s = _norm(s)
    s = re.sub(r"[.,]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


_CALIBER_SYNONYMS = {
    "ACP": "AUTO",  # 45 ACP == 45 AUTO == .45 ACP
}


def _normalize_caliber(s: str) -> str:
    """Strip punctuation, parenthetical alt-names, and apply known
    caliber synonyms (e.g. ACP <-> AUTO) so formatting differences between
    the 4473 and A&D book don't register as a real mismatch."""
    s = _norm_loose(s)
    s = re.sub(r"\(.*?\)", "", s)  # drop parenthetical alt-spelling, e.g. "(45 AUTO)"
    s = re.sub(r"\s+", " ", s).strip()
    for word, replacement in _CALIBER_SYNONYMS.items():
        s = re.sub(rf"\b{word}\b", replacement, s)
    # Unit suffixes: 7.62MM ~= 7.62 (MM often glued to the number token)
    s = re.sub(r"(?<=\d)MM\b", "", s)
    s = re.sub(r"\bMM\b", "", s)
    s = re.sub(r"\bCAL\b", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _caliber_core(s: str) -> str:
    """Digits/letters only core for caliber equality (7.62MM vs 7.62)."""
    return re.sub(r"[^A-Z0-9]", "", _normalize_caliber(s))


def _nfa_text_soft_match(left: str, right: str) -> bool:
    """True when NFA make/model strings match after loose normalize, or one
    contains the other / is a token subset (Form 4 often truncates make)."""
    a = _norm_loose(left)
    b = _norm_loose(right)
    if not a or not b:
        return True
    if a == b:
        return True
    a_ns, b_ns = a.replace(" ", ""), b.replace(" ", "")
    if a_ns in b_ns or b_ns in a_ns:
        return True
    aw, bw = set(a.split()), set(b.split())
    return bool(aw and bw and (aw <= bw or bw <= aw))


def _calibers_match(form_caliber: str, ad_caliber: str) -> bool:
    """
    True if calibers are equivalent after normalization, OR if one is a
    word-subset of the other -- this absorbs cases where the 4473 caliber
    was only partially extracted (e.g. "COLT" instead of "45 LONG COLT"
    due to a line-wrap in the source PDF) rather than flagging it as a
    genuine data mismatch.
    """
    if not form_caliber:
        return True  # nothing to compare -- handled separately as an extraction gap
    f = _normalize_caliber(form_caliber)
    a = _normalize_caliber(ad_caliber)
    if f == a:
        return True
    if _caliber_core(form_caliber) and _caliber_core(form_caliber) == _caliber_core(ad_caliber):
        return True
    f_words = set(f.split())
    a_words = set(a.split())
    return f_words and (f_words <= a_words or a_words <= f_words)


def _fmt_firearm(manufacturer: str = "", model: str = "", serial: str = "", caliber: str = "", ftype: str = "") -> str:
    """Formats firearm details as clearly labeled fields instead of a bare
    slash-joined string (e.g. 'Make: HENRY REPEATING ARMS | Model: H006GRC |
    Serial #: BB001225GCR | Caliber: 45 LONG COLT'), so it reads correctly
    without needing to remember field order."""
    parts = []
    if manufacturer:
        parts.append(f"Make: {manufacturer}")
    if model:
        parts.append(f"Model: {model}")
    if serial:
        parts.append(f"Serial #: {serial}")
    if caliber:
        parts.append(f"Caliber: {caliber}")
    if ftype:
        parts.append(f"Type: {ftype}")
    return " | ".join(parts) if parts else "(no details)"


def _names_match(form_full_name: str, ad_name: str) -> bool:
    """Compare intact name sequences, allowing cyclic name order and PDF wraps.
    Never compare sorted letters: anagrams are not equivalent names.
    Explicit initial-only markers must not match a full middle name.
    Mid-word PDF wraps (e.g. long Polynesian names split across A&D cells)
    are handled by joining alphanumeric tokens before cyclic compare.
    """
    def tokens(value):
        value = (value or '').upper()
        value = re.sub(r'\b([A-Z])\s*["“”]\s*IO\s*["“”]', r'\1', value)
        value = re.sub(r'\bNMN\b', '', value)
        # Hyphenated / spaced surname fragments stay separable tokens; the
        # joined cyclic compare below absorbs A&D mid-word wraps.
        return re.findall(r'[A-Z0-9]+', value)
    left, right = tokens(form_full_name), tokens(ad_name)
    if not left or not right:
        return False
    target = ''.join(left)
    compact_right = ''.join(right)
    if target == compact_right:
        return True
    return any(target == ''.join(right[i:] + right[:i]) for i in range(len(right)))


def _manufacturers_match(form_make: str, ad_make: str) -> bool:
    """True if manufacturers are equivalent after normalization. Handles the
    common case where the 4473 has just the manufacturer name while the A&D
    book has 'MANUFACTURER MANUFACTURER' (the manufacturer name repeated, once
    for the 'manufacturer' field and once for 'importer' when they're the same
    company) -- e.g. 'WEATHERBY' vs 'WEATHERBY WEATHERBY'. The words of the
    shorter name must all appear in the longer, and the longer must not add
    any words that aren't in the shorter."""
    if not form_make:
        return True
    f_words = set(_norm_loose(form_make).upper().split()) if form_make else set()
    a_words = set(_norm_loose(ad_make).upper().split()) if ad_make else set()
    if not f_words or not a_words:
        return True
    # Exact match after stripping
    if f_words == a_words:
        return True
    # One is a subset of the other (handles repeated-word case)
    if f_words <= a_words or a_words <= f_words:
        return True
    return False


def _dates_equal(*dates: str) -> bool:
    """Compare dates regardless of format (M/D/YYYY vs MM/DD/YYYY etc)."""
    parsed = []
    for d in dates:
        if not d:
            return False
        try:
            parsed.append(datetime.strptime(d.strip(), "%m/%d/%Y").date())
        except ValueError:
            return False
    return len(set(parsed)) == 1


def _parse_date_safe(s: str):
    """Parses an M/D/YYYY-style date string, returning None on blank/unparseable input.

    Strips ordinary and Unicode spaces (NBSP, thin space, etc.) that Bravo PDF
    extraction sometimes leaves inside date fields.
    """
    if not s:
        return None
    cleaned = re.sub(r"[\s\u00a0\u2000-\u200b\u202f\u205f\u3000]+", "", str(s)).strip()
    if not cleaned:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _ad_match_key(ad) -> dict:
    """Stable fingerprint for an A&D row paired to a 4473 during audit."""
    return {
        "serial": _norm(getattr(ad, "serial_number", "")),
        "disposition_date": (getattr(ad, "disposition_date", "") or "").strip(),
        "disposition_name": _norm(getattr(ad, "disposition_name", "")),
        "source_page": getattr(ad, "source_page", None) or 0,
        "source_row": getattr(ad, "source_row", None) or 0,
    }


def _final_nics_response(form) -> str:
    """The authoritative final NICS/State response for this transaction:
    27.d if a delayed response was later recorded there, otherwise 27.c."""
    return form.box27d_response if form.box27d_used else form.box27c_response


def _is_cancelled_or_denied(form) -> bool:
    """Owner policy: incomplete/cancelled watermark, blank Box 36, or Denied/Cancelled NICS."""
    if getattr(form, "nontransfer_watermark", False):
        return True
    if not (form.box36_date_transferred or "").strip():
        return True
    return _norm(_final_nics_response(form)) in ("DENIED", "CANCELLED", "CANCELED")


def _cancelled_label(form) -> str:
    """Human label for cancelled/denied info findings."""
    resp = _norm(_final_nics_response(form))
    if resp in ("DENIED", "CANCELLED", "CANCELED"):
        return resp.title().replace("Canceled", "Cancelled")
    if getattr(form, "nontransfer_watermark", False):
        return "Cancelled"
    if not (form.box36_date_transferred or "").strip():
        return "Cancelled"
    return "Cancelled"


# Owner-approved v1.3.50: ATF two-letter NFA codes, matched as the whole type field.
_ATF_NFA_CODES = {"SI": "SILENCER", "SR": "SBR", "SS": "SBS", "AW": "AOW",
                  "MG": "MACHINE GUN", "DD": "DESTRUCTIVE DEVICE"}


def _expand_nfa_code(firearm_type: str) -> str:
    """Upper-cased type with a standalone ATF NFA code expanded."""
    text = (firearm_type or "").upper()
    return _ATF_NFA_CODES.get(re.sub(r"[^A-Z0-9]+", " ", text).strip(), text)


def detect_scenario(form) -> str:
    # Owner policy (2026-12): any incomplete watermark OR any blank Box 36 means
    # the transfer did not complete — treat as cancelled, not as a completed 4473.
    # Legacy incomplete watermarks still appear on older forms only.
    if getattr(form, "nontransfer_watermark", False) or not (form.box36_date_transferred or "").strip():
        return "scenario_denied_or_cancelled"
    if form.box29_permit_exempt:
        return "scenario_permit_exempt_box29"
    if form.box28_nfa_exempt:
        return "scenario_nfa_exempt_box28"
    if _norm(_final_nics_response(form)) in ("DENIED", "CANCELLED", "CANCELED"):
        return "scenario_denied_or_cancelled"
    if form.box27d_used:
        return "scenario_nics_delayed_then_resign"
    # Proceed came back but transfer happened a different day -- customer left
    # and came back later, re-certified via Section D. 23/27a match each other
    # (original submission day), and 31 must match 36 (recert = transfer day).
    if (_norm(form.box27c_response) == "PROCEED"
            and form.box31_recertification_date
            and form.box36_date_transferred
            and not _dates_equal(form.box23_certification_date, form.box36_date_transferred)):
        return "scenario_nics_proceed_later_transfer"
    return "scenario_nics_same_day_proceed"



def run_audit(form, ad_records: list, rules: dict = None, ad_date_bounds: tuple = None,
              form4_records: list = None, business_state: str = "AZ",
              *,
              configured_ffl: str = "",
              require_form4_for_nfa: bool = True,
              open_weekdays=None) -> AuditResult:
    """
    form: Form4473 instance
    ad_records: list[ADRecord] - the candidate A&D rows for this transaction
                (typically filtered by e4473_transaction id before calling this)
    ad_date_bounds: optional (start_date, end_date) tuple (date objects) for
                the A&D book export being audited against. If this form's
                own date falls outside that range, it's not relevant to this
                A&D export at all -- it gets routed to its own
                "OUTSIDE A&D DATE RANGE" status instead of generating
                confusing "missing/mismatched A&D record" errors for a
                transaction that was never going to be in this export.
    form4_records: optional list[Form4Record] -- ATF Form 4 (NFA transfer/
                registration) attachments for this batch. If this 4473 has
                Box 28 checked (NFA exempt -- background check already done
                during NFA approval), a matching Form 4 is expected for each
                NFA firearm on it, matched by serial number.
    configured_ffl: Settings FFL number — compared to Box 33 when both present.
    require_form4_for_nfa: Settings toggle. True = Form 4 required for NFA /
                Box 28 items. False = treat like handgun (21+, same-state,
                CWP or NICS) and do not raise Form 4 missing findings.
    open_weekdays: weekdays the FFL/State offices are open (0=Mon…6=Sun).
                Used for Brady 3-day and under-21 10-day delay windows.
    """
    business_state = (business_state or "AZ").upper()
    rules = rules or load_rules()
    from open_days import (
        normalize_open_weekdays, DEFAULT_OPEN_WEEKDAYS,
        standard_brady_allowed_date, under21_additional_delay_allowed_date,
        parse_date as _parse_open_date, open_days_label,
    )
    open_weekdays = normalize_open_weekdays(
        open_weekdays if open_weekdays is not None else DEFAULT_OPEN_WEEKDAYS
    )
    buyer_full_name = f"{form.last_name} {form.first_name} {form.middle_name}".strip()
    result = AuditResult(transaction_number=form.transaction_number or form.source_filename, buyer_name=buyer_full_name)

    if form.skipped_unreadable:
        result.scenario = "skipped_handwritten_unreadable"
        if form.unreadable_reason == "no_table_grid":
            message = (
                f"'{form.source_filename}' has a text layer, but no detectable firearm table grid on its "
                f"data pages -- likely an old scan with a flattened background image and an OCR-derived text "
                f"layer riding on top (can look fine on screen but the embedded text and field positions "
                f"aren't reliable). Skipped automated audit; requires manual review."
            )
        else:
            message = (
                f"'{form.source_filename}' has no extractable text -- likely handwritten, scanned, or "
                f"a flattened image. Skipped automated audit; requires manual review."
            )
        result.findings.append(Finding("potential_error", "handwritten_or_unreadable", message, ""))
        return result

    scenario = detect_scenario(form)
    result.scenario = scenario

    # ---- Store FFL (Settings) vs Box 33 — owner-requested identity match ----
    configured_ffl = (configured_ffl or "").strip()
    form_ffl = (getattr(form, "box33_ffl_number", "") or "").strip()
    if configured_ffl and form_ffl:
        try:
            from nfa_email import ffl_matches
            ok_ffl = ffl_matches(configured_ffl, form_ffl)
        except Exception:
            ok_ffl = configured_ffl.replace("-", "").upper() in form_ffl.replace("-", "").upper()
        if not ok_ffl:
            result.findings.append(Finding(
                "actual_error", "ffl_number_mismatch",
                f"Settings FFL '{configured_ffl}' does not match Box 33 on this 4473 "
                f"('{form_ffl}'). Verify the correct store form / Settings FFL number.",
                "33",
            ))
    elif configured_ffl and not form_ffl and scenario != "scenario_denied_or_cancelled":
        result.findings.append(Finding(
            "potential_error", "ffl_number_unreadable",
            f"Settings FFL is set to '{configured_ffl}', but Box 33 could not be read on this form. "
            f"Verify the FFL number on the original PDF.",
            "33",
        ))

    # Completed Section E with unreadable Box 23 is treated as extraction failure,
    # not a handwritten blank certification date (Bravo always fills Box 23).
    box23_parse_failure = (
        scenario != "scenario_denied_or_cancelled"
        and not (form.box23_certification_date or "").strip()
        and bool((form.box36_date_transferred or "").strip() or (form.box34_seller_name or "").strip())
    )
    if box23_parse_failure:
        result.findings.append(Finding(
            "potential_error", "box23_parse_failure",
            "Box 23 (Certification Date) could not be read, but Box 34/36 transfer data is present. "
            "On completed Bravo e4473 forms Box 23 should always contain a date — verify the original "
            "PDF. Date-mismatch Actual Errors that depend on Box 23 are not raised until the date can "
            "be extracted.",
            "23"
        ))

    def _box23_date_mismatch(other_date: str, message: str, box_ref: str):
        """Emit Actual Error only when Box 23 was readable; otherwise keep parse-failure potential."""
        if box23_parse_failure or not (form.box23_certification_date or "").strip():
            if not any(f.code == "box23_parse_failure" for f in result.findings):
                result.findings.append(Finding(
                    "potential_error", "date_unreadable_manual_review",
                    "Cannot reliably extract Box 23 for date comparison. Verify the original form.",
                    box_ref,
                ))
            return
        if not _dates_equal(form.box23_certification_date, other_date):
            result.findings.append(Finding(
                "actual_error", "date_mismatch_required_scenario", message, box_ref
            ))

    # ---- Scenario-specific date matching ----
    if scenario == "scenario_nics_same_day_proceed":
        # If Box 31 (Section D recertification) is filled and matches Box 36,
        # this is a valid different-day transfer — buyer certified on Box 23 date,
        # NICS was run same day (Box 27a), and transfer happened later (Box 31=Box 36).
        # Don't flag as a date mismatch in this case.
        has_section_d = bool(form.box31_recertification_date and
                             _dates_equal(form.box31_recertification_date, form.box36_date_transferred))
        required_dates = (form.box23_certification_date, form.box27a_date_transmitted,
                          form.box36_date_transferred)
        if box23_parse_failure:
            pass  # already recorded; do not also fire Actual date-mismatch on blank 23
        elif not has_section_d and not all(_parse_date_safe(d) for d in required_dates):
            result.findings.append(Finding(
                "potential_error", "date_unreadable_manual_review",
                "Cannot reliably extract one or more of Boxes 23, 27.a, and 36. "
                "Verify these dates against the original Form 4473 before determining "
                "whether there is a date mismatch.", "23/27a/36"
            ))
        elif not has_section_d and not _dates_equal(*required_dates):
            result.findings.append(Finding(
                "actual_error", "date_mismatch_required_scenario",
                f"Same-day proceed requires Box 23 ({form.box23_certification_date}), "
                f"27.a ({form.box27a_date_transmitted}), and 36 ({form.box36_date_transferred}) to all match. "
                f"If the transfer occurred on a different day, Box 31 (Section D recertification) must be completed.",
                "23/27a/36"
            ))

    elif scenario == "scenario_nics_proceed_later_transfer":
        # Proceed came same day, but customer re-certified and picked up on a
        # different day (Section D). 23/27a must match (original submission day)
        # and 31/36 must match (recert day = transfer day).
        _box23_date_mismatch(
            form.box27a_date_transmitted,
            f"Box 23 ({form.box23_certification_date}) and 27.a "
            f"({form.box27a_date_transmitted}) must match (day buyer certified and NICS was contacted).",
            "23/27a",
        )
        if not _dates_equal(form.box31_recertification_date, form.box36_date_transferred):
            result.findings.append(Finding(
                "actual_error", "date_mismatch_required_scenario",
                f"Proceed was received but transfer occurred on a different day -- "
                f"Box 31 recertification ({form.box31_recertification_date}) "
                f"and Box 36 transfer date ({form.box36_date_transferred}) must match.",
                "31/36"
            ))

    elif scenario == "scenario_nics_delayed_then_resign":
        _box23_date_mismatch(
            form.box27a_date_transmitted,
            f"Initial Box 23 ({form.box23_certification_date}) and 27.a "
            f"({form.box27a_date_transmitted}) must match (day of original NICS submission).",
            "23/27a",
        )
        # Box 31 blank with Box 36 present = delayed but proceed came back
        # the same day and the gun was transferred same day -- 36 must equal
        # 27.a in that case. Only flag 31/36 if 31 is actually populated.
        if form.box31_recertification_date and not _dates_equal(form.box31_recertification_date, form.box36_date_transferred):
            result.findings.append(Finding(
                "actual_error", "date_mismatch_required_scenario",
                f"After a delayed/later response, Box 31 ({form.box31_recertification_date}) "
                f"and Box 36 ({form.box36_date_transferred}) must match (day buyer re-certified and took possession).",
                "31/36"
            ))

    elif scenario == "scenario_denied_or_cancelled":
        # Only flag Box 23/27a mismatch when NICS was actually contacted
        # (Box 27a has a date). If the form was cancelled before NICS was run,
        # Box 27a is correctly blank and should NOT be flagged as a mismatch.
        if form.box27a_date_transmitted and (form.box23_certification_date or "").strip():
            if not _dates_equal(form.box23_certification_date, form.box27a_date_transmitted):
                result.findings.append(Finding(
                    "actual_error", "date_mismatch_required_scenario",
                    f"Box 23 ({form.box23_certification_date}) and 27.a "
                    f"({form.box27a_date_transmitted}) must match (day buyer certified and NICS was contacted).",
                    "23/27a"
                ))
        if form.box36_date_transferred and _norm(_final_nics_response(form)) in ("DENIED", "CANCELLED", "CANCELED"):
            # NICS Denied/Cancelled with a transfer date filled is still an Actual Error.
            # Blank-36 cancelled path (owner policy) never hits this branch.
            result.findings.append(Finding(
                "actual_error", "date_mismatch_required_scenario",
                f"Transaction was {_final_nics_response(form)} -- Box 36 (Date Transferred) should be blank "
                f"since the firearm was never transferred, but it's recorded as "
                f"{form.box36_date_transferred}. Verify this wasn't accidentally completed.",
                "36"
            ))
        elif form.box36_date_transferred and getattr(form, "nontransfer_watermark", False):
            result.findings.append(Finding(
                "actual_error", "date_mismatch_required_scenario",
                f"Form has an incomplete/cancelled watermark but Box 36 is recorded as "
                f"{form.box36_date_transferred}. Verify whether this transfer actually completed.",
                "36"
            ))

        # Cancelled / blank-36 forms are not completed 4473s. Skip completed-
        # transfer field audits; only emit cancelled info + same-buyer A&D safety net.
        #
        # Safety-net Actual Error applies when Box 36 is blank with NO incomplete
        # watermark (true electronic gap vs A&D). If the PDF has an incomplete/
        # cancelled watermark, this file is not treated as the completed transfer
        # evidence — disposition stays unmatched / needs the completed 4473
        # (or handwritten correction) instead of a blank-36 Actual Error on the
        # cancelled scan.
        has_watermark = bool(getattr(form, "nontransfer_watermark", False))
        lines = form.firearms or [None]
        for fl in lines:
            if (
                fl is not None
                and not (form.box36_date_transferred or "").strip()
                and not has_watermark
            ):
                active = [r for r in ad_records if
                          _norm(r.serial_number) == _norm(fl.serial_number) and not r.voided]
                buyer_dispositions = [r for r in active if
                                      r.disposition_name and buyer_full_name and
                                      _names_match(buyer_full_name, r.disposition_name)]
                if buyer_dispositions:
                    result.findings.append(Finding(
                        "actual_error", "box36_missing_confirmed_disposition",
                        f"Box 36 (Date Transferred) is blank, but A&D shows a disposition "
                        f"to this buyer for serial '{fl.serial_number}'. Verify the original "
                        f"4473 and complete/correct the transfer date as appropriate.", "36"))
                    continue
            if has_watermark and fl is not None and not (form.box36_date_transferred or "").strip():
                result.findings.append(Finding(
                    "info", "cancelled_watermark_not_transfer_evidence",
                    f"This PDF has an incomplete/cancelled watermark and blank Box 36 — it is not "
                    f"used as completed-transfer evidence for serial '{getattr(fl, 'serial_number', '')}'. "
                    f"If A&D shows a disposition, locate the completed 4473 or handwritten correction "
                    f"instead of treating this cancelled file as the transfer record.",
                    "36"
                ))
            else:
                result.findings.append(Finding(
                    "info", "transaction_denied_or_cancelled",
                    f"Transaction was {_cancelled_label(form)} — no A&D book disposition entry expected since "
                    f"the firearm was never transferred to this buyer.",
                    "27"
                ))
        return result

    elif scenario in ("scenario_nfa_exempt_box28", "scenario_permit_exempt_box29"):
        _box23_date_mismatch(
            form.box36_date_transferred,
            f"For this exemption type, Box 23 ({form.box23_certification_date}) and "
            f"36 ({form.box36_date_transferred}) must match.",
            "23/36",
        )

    # ---- Box 29 specific checks ----
    if scenario == "scenario_permit_exempt_box29":
        if not _box29_permit_wording_valid(form.box29_permit_type, business_state):
            result.findings.append(Finding(
                "actual_error", "box29_invalid_permit_type",
                f"Box 29 issuing state / permit type '{form.box29_permit_type or '[MISSING]'}' "
                f"is invalid for the configured business state {business_state}. "
                "Both the configured business state (abbreviation or full name) AND "
                "the permit type (CWP or Concealed Weapons Permit) are required. "
                "CCW, missing components, and other wording are not accepted.",
                "29"
            ))
        # Wording alone never establishes eligibility for a NICS permit exemption.
        if business_state != "AZ":
            result.findings.append(Finding(
                "potential_error", "permit_exemption_state_review",
                f"Verify whether {business_state} issues a permit recognized by ATF "
                "as a NICS alternative; matching wording is not sufficient.", "29"
            ))
        if (form.box29_permit_type or form.box29_permit_number) and not form.box29_permit_exempt:
            result.findings.append(Finding(
                "actual_error", "box29_data_without_checkbox",
                "Box 29 has permit data but the exemption checkbox is not marked.",
                "29"
            ))
        if form.box27a_date_transmitted or form.box27b_ntn or form.box27c_response:
            result.findings.append(Finding(
                "actual_error", "date_mismatch_required_scenario",
                "Box 29 (permit exemption) is used, but Box 27 (NICS) also has data. Box 27 should be entirely blank.",
                "27/29"
            ))

    # ---- NTN length and format (only applies when NICS was actually run) ----
    if scenario in ("scenario_nics_same_day_proceed", "scenario_nics_delayed_then_resign",
                    "scenario_nics_proceed_later_transfer"):
        if form.box27b_ntn and len(form.box27b_ntn) < rules["ntn_rules"]["min_length"]:
            result.findings.append(Finding(
                "actual_error", "ntn_too_short",
                f"Box 27.b NTN '{form.box27b_ntn}' is shorter than the required "
                f"{rules['ntn_rules']['min_length']} characters.",
                "27b"
            ))
        if form.box27b_ntn and " " in form.box27b_ntn:
            result.findings.append(Finding(
                "actual_error", "ntn_contains_space",
                f"Box 27.b NTN '{form.box27b_ntn}' contains a space — NICS transaction numbers "
                f"should never contain spaces. This may indicate a transcription error.",
                "27b"
            ))

    # ---- Brady / under-21 delay windows vs Box 36 (open days from Settings) ----
    # Transfer before the allowed open-day date is an Actual Error when the
    # form used a delay / no-response path (not an immediate Proceed).
    _final = _norm(_final_nics_response(form))
    _delayed_initial = _norm(form.box27c_response) == "DELAYED"
    _no_resp_3 = "NO RESPONSE WITHIN 3" in _norm(form.box27d_response)
    _u21_notice = bool(getattr(form, "box27d_under21_delay_notice", False))
    _u21_no_resp_10 = bool(getattr(form, "box27d_under21_no_response_10_days", False))
    _proceed_later = _final in ("PROCEED", "OVERTURNED")
    if (
        form.box36_date_transferred
        and form.box27a_date_transmitted
        and (_delayed_initial or _no_resp_3 or _u21_notice or _u21_no_resp_10)
        and not _proceed_later
    ):
        xfer = _parse_open_date(form.box36_date_transferred)
        contact = _parse_open_date(form.box27a_date_transmitted)
        if xfer and contact:
            if _u21_notice or _u21_no_resp_10:
                allowed = under21_additional_delay_allowed_date(contact, open_weekdays)
                window_label = "10 open days (under-21 additional delay)"
                code = "brady_under21_early_transfer"
            else:
                allowed = standard_brady_allowed_date(contact, open_weekdays)
                window_label = "3 open days (Brady / no NICS response)"
                code = "brady_early_transfer"
            if allowed and xfer < allowed:
                result.findings.append(Finding(
                    "actual_error", code,
                    f"Box 36 transfer date ({form.box36_date_transferred}) is before the "
                    f"earliest allowed date {allowed.strftime('%m/%d/%Y')} after {window_label} "
                    f"from Box 27.a ({form.box27a_date_transmitted}). "
                    f"Open days counted: {open_days_label(open_weekdays)} "
                    f"(closed weekdays are excluded).",
                    "27/36",
                ))
            elif allowed and (_no_resp_3 or _u21_no_resp_10 or _delayed_initial):
                result.findings.append(Finding(
                    "info", "brady_delay_window_ok",
                    f"Delay window OK — transfer {form.box36_date_transferred} is on/after "
                    f"allowed {allowed.strftime('%m/%d/%Y')} ({window_label}; "
                    f"open {open_days_label(open_weekdays)}).",
                    "27/36",
                ))
    elif _u21_notice and form.box36_date_transferred and form.box27a_date_transmitted and _proceed_later:
        # Proceed later still fine; note under-21 notice was recorded
        result.findings.append(Finding(
            "info", "brady_under21_notice_with_proceed",
            "Box 27.d under-21 additional delay notice is marked, but a later Proceed/"
            "Overturned response is also recorded — Proceed controls the transfer.",
            "27d",
        ))

    # ---- Parse coverage summary (informational — does not fail the form) ----
    try:
        from parse_coverage import coverage_summary
        cov = coverage_summary(form)
        if cov.get("gaps"):
            labels = ", ".join(g["label"] for g in cov["gaps"][:8])
            more = f" (+{len(cov['gaps'])-8} more)" if len(cov["gaps"]) > 8 else ""
            result.findings.append(Finding(
                "info", "parse_coverage_gaps",
                f"Parse coverage: {cov['ok']}/{cov['checked']} expected fields extracted. "
                f"Blank/unreadable: {labels}{more}. Verify on the original PDF.",
                "",
            ))
    except Exception:
        pass

    # ---- ID type / number / expiration (Box 26.a) ----
    from form4473_parser import normalize_id_type_text
    # Re-normalize at audit time in case older cached parses still have spaced text.
    id_type_norm = _norm(normalize_id_type_text(form.box26a_id_type))
    if id_type_norm and id_type_norm != _norm(form.box26a_id_type):
        form.box26a_id_type = normalize_id_type_text(form.box26a_id_type)
        id_type_norm = _norm(form.box26a_id_type)
    valid_ids = [v.upper() for v in rules["id_rules"]["valid_id_types"]]
    flagged_ids = [v.upper() for v in rules["id_rules"]["flagged_id_types"]]
    id_state = _extract_id_state(form.box26a_id_type)
    residence_state = _norm(form.state)

    def _id_type_recognized(norm_value: str) -> bool:
        if any(v in norm_value for v in valid_ids):
            return True
        # Compact compare absorbs residual spacing (AZDL vs AZ DL).
        compact = re.sub(r"[^A-Z0-9]", "", norm_value)
        return any(re.sub(r"[^A-Z0-9]", "", v) in compact or compact in re.sub(r"[^A-Z0-9]", "", v)
                   for v in valid_ids)

    if any(f in id_type_norm for f in flagged_ids):
        result.findings.append(Finding(
            "potential_error", "flagged_id_type_military",
            f"Box 26.a ID type '{form.box26a_id_type}' is flagged for manual review (Military ID).",
            "26a"
        ))
    elif not _id_type_recognized(id_type_norm):
        result.findings.append(Finding(
            "actual_error", "id_type_unrecognized",
            f"Box 26.a ID type '{form.box26a_id_type}' is not a recognized government-issued photo ID type — verify.",
            "26a"
        ))
    else:
        # US Passport used as ID: Box 26.b must have a supplemental address
        # document since a passport does not show a residential address.
        _PASSPORT_TYPES = ("PASSPORT",)
        if any(p in id_type_norm.upper() for p in _PASSPORT_TYPES):
            has_26b = bool(form.box26b_supplemental and form.box26b_supplemental.strip())
            if not has_26b:
                result.findings.append(Finding(
                    "actual_error", "passport_id_no_26b",
                    f"Box 26.a shows a passport ('{form.box26a_id_type}'). Passports do not contain a residential address — "
                    f"Box 26.b must have a supplemental government-issued address document.",
                    "26a/26b"
                ))
        elif id_state and residence_state and id_state != residence_state and residence_state not in ("", "AZ"):
            has_26b = bool(form.box26b_supplemental and form.box26b_supplemental.strip())
            if not has_26b:
                result.findings.append(Finding(
                    "actual_error", "id_state_mismatch_no_26b",
                    f"Box 26.a ID is from '{id_state}' but Box 10 residence state is '{form.state}'. "
                    f"Box 26.b (supplemental address documentation) is blank — required when ID state differs from residence state.",
                    "26a/26b"
                ))
            else:
                result.findings.append(Finding(
                    "potential_error", "id_state_mismatch_with_26b",
                    f"Box 26.a ID is from '{id_state}' but Box 10 residence state is '{form.state}'. "
                    f"Box 26.b is populated ('{form.box26b_supplemental}') — verify the supplemental documentation covers the address difference.",
                    "26a/26b"
                ))

    # Box 26.b: the word 'lease' in supplemental ID documentation is a red flag --
    # a lease is not a valid government-issued address document for this purpose.
    if form.box26b_supplemental and re.search(r"\blease\b", form.box26b_supplemental, re.IGNORECASE):
        result.findings.append(Finding(
            "actual_error", "id_26b_lease_document",
            f"Box 26.b contains the word 'lease' ('{form.box26b_supplemental}') -- a lease is not an acceptable "
            f"government-issued supplemental identification document.",
            "26b"
        ))

    if form.box26a_id_number and len(re.sub(r"\s", "", form.box26a_id_number)) < rules["id_rules"]["id_number_min_length"]:
        result.findings.append(Finding(
            "actual_error", "id_number_too_short",
            f"Box 26.a ID number '{form.box26a_id_number}' is shorter than "
            f"{rules['id_rules']['id_number_min_length']} characters.",
            "26a"
        ))

    if form.box26a_id_expiration:
        try:
            exp_date = datetime.strptime(form.box26a_id_expiration, "%m/%d/%Y").date()
            cert_date = datetime.strptime(form.box23_certification_date, "%m/%d/%Y").date() \
                if form.box23_certification_date else None
            if cert_date and exp_date < cert_date:
                result.findings.append(Finding(
                    "actual_error", "id_expired",
                    f"Box 26.a ID expired {form.box26a_id_expiration}, before transaction date {form.box23_certification_date}.",
                    "26a"
                ))
        except ValueError:
            pass

    # ---- SSN ----
    if form.ssn:
        digits = re.sub(r"\D", "", form.ssn)
        if len(digits) != rules["ssn_rules"]["required_length_if_present"]:
            result.findings.append(Finding(
                "actual_error", "ssn_wrong_length",
                f"Box 16 SSN '{form.ssn}' does not have "
                f"{rules['ssn_rules']['required_length_if_present']} digits.",
                "16"
            ))

    # ---- UPIN should be blank (actual error per your policy) ----
    if form.upin and rules["upin_rules"]["flag_if_populated"]:
        result.findings.append(Finding(
            "actual_error", "upin_populated",
            f"Box 17 (UPIN/AMD ID) is populated ('{form.upin}') — this is an actual error; "
            f"UPIN should only be used when the buyer is enrolled in the FBI NICS Voluntary Appeal File.",
            "17"
        ))

    # ---- Business-state residency: firearms other than ordinary rifles/shotguns ----
    # 18 U.S.C. 922(b)(3): an FFL generally may not transfer a firearm to a
    # nonresident, except a rifle/shotgun meeting the interstate long-gun rules.
    # NFA status does not turn an SBR/SBS/silencer/AOW into an ordinary long gun.
    # Classification comes from Section A; never infer an NFA type from Box 24.
    # Unknown residence/type must be reviewed, not silently treated as compliant.
    _NONRESIDENT_RESTRICTED = (
        ("silencer/suppressor", ("SILENCER", "SUPPRESSOR", "SILENCER/SUPPRESSOR")),
        ("short-barreled rifle", ("SBR", "SHORT BARREL RIFLE", "SHORT BARRELED RIFLE", "SHORT-BARRELED RIFLE", "SHORT-BARREL RIFLE")),
        ("short-barreled shotgun", ("SBS", "SHORT BARREL SHOTGUN", "SHORT BARRELED SHOTGUN", "SHORT-BARRELED SHOTGUN", "SHORT-BARREL SHOTGUN")),
        ("any other weapon", ("AOW", "ANY OTHER WEAPON")),
        ("pistol-grip firearm", ("PISTOL GRIP", "PISTOL-GRIP", "PISTOLGRIP", "FIREARM PISTOL GRIP", "PISTOL GRIP FIREARM")),
        ("handgun", ("HANDGUN", "PISTOL", "REVOLVER")),
        ("frame/receiver", ("FRAME", "RECEIVER", "LOWER RECEIVER", "FIREARM FRAME")),
        ("other firearm", ("OTHER FIREARM", "FIREARM (OTHER)", "FIREARM-OTHER", "FIREARM OTHER")),
        ("destructive device", ("DESTRUCTIVE DEVICE",)),
        ("machine gun", ("MACHINEGUN", "MACHINE GUN")),
    )
    buyer_state = re.sub(r"[^A-Z]", "", _norm(form.state).upper())
    for fl in form.firearms:
        ftype_upper = re.sub(r"\s+", " ", _expand_nfa_code(fl.firearm_type)).strip()
        classification = next((label for label, terms in _NONRESIDENT_RESTRICTED
                               if any(re.search(r"(?<![A-Z])" + re.escape(term) + r"(?![A-Z])", ftype_upper)
                                      for term in terms)), None)
        if not classification:
            continue
        serial = fl.serial_number or "unknown"
        if not buyer_state:
            result.findings.append(Finding(
                "potential_error", "restricted_firearm_residency_unreadable",
                f"Serial '{serial}' is classified as {classification} ('{fl.firearm_type}'), "
                "but Box 10 buyer residence state is blank or unreadable. Verify residency "
                "and whether the transfer is lawful before clearing this item.", "Sec A/10"))
        elif buyer_state != business_state and not (business_state == "AZ" and buyer_state == "ARIZONA"):
            result.findings.append(Finding(
                "actual_error", "restricted_firearm_transfer_nonresident",
                f"Serial '{serial}' is classified as {classification} ('{fl.firearm_type}'). "
                f"Box 10 buyer residence state is '{form.state}' (not {business_state}). "
                f"An FFL in {business_state} generally cannot transfer this firearm directly to a "
                "nonresident under 18 U.S.C. 922(b)(3). Verify any applicable "
                "exception and disposition records.", "Sec A/10"))


    # ---- Citizenship / alien number ----
    # Box 20 (alien number) is only required when Other Country is checked
    # *without* U.S.A. also checked -- a dual citizen who checks both boxes
    # is still a U.S. citizen and doesn't need an alien/admission number.
    if form.citizenship_other_country and not form.citizenship_usa and not form.alien_number:
        result.findings.append(Finding(
            "actual_error", "box19_other_country_but_box20_blank",
            "Box 19 indicates other country of citizenship, but Box 20 (alien number) is blank.",
            "19/20"
        ))

    # ---- Place of birth ----
    if form.place_of_birth_foreign_country and re.search(r",", form.place_of_birth_foreign_country):
        result.findings.append(Finding(
            "potential_error", "place_of_birth_city_with_foreign_country",
            f"Box 11 foreign country field '{form.place_of_birth_foreign_country}' "
            f"appears to include a city — should be country only.",
            "11"
        ))

    # Spelling is only checked for Arizona places. There's no reliable way
    # to validate every U.S. city name against a general English
    # dictionary -- real towns (Raritan, Kankakee, etc.) aren't in it and
    # get flagged as "misspelled" just as often as actual typos, which is
    # worse than not checking at all. AZ place names are a fixed, known
    # list (the whitelist), so checking those stays reliable; anywhere
    # else, skip the check rather than generate noise.
    whitelist = rules.get("spelling_rules", {}).get("whitelist_words", [])
    pob_text = form.place_of_birth_city_state or form.place_of_birth_foreign_country
    pob_state = _trailing_state_code(pob_text)
    if pob_text and (pob_state is None or pob_state == "AZ"):
        misspelled = find_misspellings(pob_text, whitelist)
        if misspelled:
            result.findings.append(Finding(
                "potential_error", "place_of_birth_spelling_uncertain",
                f"Box 11 place of birth '{pob_text}' contains possible misspelling(s): {', '.join(misspelled)}.",
                "11"
            ))

    # ---- City spelling (Box 10) ----
    if form.city and (not form.state or _norm(form.state) == "AZ"):
        misspelled_city = find_misspellings(form.city, whitelist)
        if misspelled_city:
            result.findings.append(Finding(
                "potential_error", "city_spelling_uncertain",
                f"Box 10 city '{form.city}' contains possible misspelling(s): {', '.join(misspelled_city)}.",
                "10"
            ))

    # ---- County / Country confusion (Box 10) ----
    county_mistake_flags = [v.upper() for v in rules.get("spelling_rules", {}).get("county_common_mistake_flags", [])]
    if form.county and _norm(form.county) in county_mistake_flags:
        result.findings.append(Finding(
            "actual_error", "county_country_confusion",
            f"Box 10 County field contains '{form.county}' — this looks like the buyer answered "
            f"'country' instead of 'county'. Verify and correct.",
            "10"
        ))

    # ---- Middle name single letter without IO notation -- ACTUAL ERROR ----
    mn = form.middle_name.strip()
    if mn and len(mn.replace('"', "").split()[0]) == 1 and not form.middle_name_is_initial_only:
        result.findings.append(Finding(
            "actual_error", "middle_name_single_letter_no_io",
            f"Box 9 middle name is a single letter ('{mn}') without 'IO' (Initial Only) notation. "
            f"ATF requires the buyer to write the initial followed by \"IO\" in quotes (e.g. {mn}\"IO\") "
            f"to confirm it is an initial and not a one-letter first name.",
            "9"
        ))

    # ---- Box 6 total firearms count vs actual lines found ----
    # Bravo e4473 auto-fills Box 6 from the firearm table. Owner policy:
    # electronic forms should not raise an Actual Error for count mismatch
    # (that almost always means parser over/under-count). Handwritten forms
    # are skipped before this point. Keep a potential finding for diagnostics.
    from form4473_parser import box6_word_to_int
    stated_total = box6_word_to_int(form.total_firearms)
    actual_total = len(form.firearms)
    if stated_total is not None and stated_total != actual_total:
        result.findings.append(Finding(
            "potential_error", "firearm_count_mismatch",
            f"Box 6 states '{form.total_firearms}' ({stated_total}) firearms, "
            f"but {actual_total} firearm line(s) were extracted across the form and any "
            f"continuation sheet(s). On Bravo e4473 exports Box 6 is auto-filled — treat "
            f"this as an extraction review item, not a handwritten count error.",
            "6"
        ))
    elif form.total_firearms and stated_total is None:
        result.findings.append(Finding(
            "potential_error", "firearm_count_format_issue",
            f"Box 6 total firearms ('{form.total_firearms}') should be spelled out "
            f"(e.g. 'four') per form instructions — verify this isn't a numeral or typo.",
            "6"
        ))

    # ---- NFA Form 4 attachment (Box 28 checked) ----
    # Box 28 means a NICS check wasn't required because a background check
    # was already completed during the NFA approval process -- every NFA
    # firearm on a Box-28 form should have a corresponding ATF Form 4
    # (5320.4, the NFA transfer/registration application) attached,
    # matched by serial number.
    if require_form4_for_nfa and form.box28_nfa_exempt and form4_records:
        for fl in form.firearms:
            f4_matches = [f4 for f4 in form4_records if _norm_nospace(f4.serial_number) == _norm_nospace(fl.serial_number)]
            if not f4_matches:
                result.findings.append(Finding(
                    "actual_error", "nfa_form4_missing",
                    f"Box 28 (NFA exempt) is checked for serial '{fl.serial_number}', but no matching "
                    f"ATF Form 4 (5320.4) attachment was found for that serial.",
                    "28"
                ))
                continue

            f4 = f4_matches[0]
            result.matched_form4 = f4

            mismatched_fields = []
            # Soft-match make/model/caliber: absorb truncations like
            # "RUGGED SUPPRESSORS" vs "RUGGED" and "7.62MM" vs "7.62".
            if fl.manufacturer and f4.manufacturer and not _nfa_text_soft_match(
                fl.manufacturer, f4.manufacturer
            ):
                mismatched_fields.append(
                    f"Make: 4473 says '{fl.manufacturer}', Form 4 says '{f4.manufacturer}'"
                )
            if fl.model and f4.model and not _nfa_text_soft_match(fl.model, f4.model):
                mismatched_fields.append(
                    f"Model: 4473 says '{fl.model}', Form 4 says '{f4.model}'"
                )
            if fl.caliber and f4.caliber and not _calibers_match(fl.caliber, f4.caliber):
                mismatched_fields.append(
                    f"Caliber: 4473 says '{fl.caliber}', Form 4 says '{f4.caliber}'"
                )

            buyer_full_name_nospace = _norm_nospace(buyer_full_name)
            f4_name_words = {w for w in _norm_loose(f4.transferee_name).split() if w != "NMN"}
            form_name_words = {w for w in _norm_loose(buyer_full_name).split() if w != "NMN"}
            if f4.transferee_name and form_name_words != f4_name_words:
                mismatched_fields.append(
                    f"Buyer name: 4473 says '{buyer_full_name}', Form 4 transferee says '{f4.transferee_name}'"
                )

            if f4.transferee_dob and form.birth_date and not _dates_equal(form.birth_date, f4.transferee_dob):
                mismatched_fields.append(
                    f"Date of birth: 4473 says '{form.birth_date}', Form 4 says '{f4.transferee_dob}'"
                )

            if mismatched_fields:
                result.findings.append(Finding(
                    "actual_error", "nfa_form4_mismatch",
                    f"NFA Form 4 attachment for serial '{fl.serial_number}' differs from the 4473 — "
                    + "; ".join(mismatched_fields) + ".",
                    "28"
                ))
    elif require_form4_for_nfa and form.box28_nfa_exempt and form4_records is not None and not form4_records:
        for fl in form.firearms:
            result.findings.append(Finding(
                "actual_error", "nfa_form4_missing",
                f"Box 28 (NFA exempt) is checked for serial '{fl.serial_number}', but no ATF Form 4 "
                f"PDFs were provided for this batch at all.",
                "28"
            ))
    elif (not require_form4_for_nfa) and (form.box28_nfa_exempt or form.category_other):
        nics_ok = bool(
            form.box27a_date_transmitted and form.box27b_ntn and
            (form.box27c_response or "").strip().upper() in ("PROCEED",)
        ) or form.box29_permit_exempt
        if not nics_ok:
            result.findings.append(Finding(
                "actual_error", "nfa_handgun_like_background_required",
                "Settings: Form 4 not required for NFA — transfer must still have a completed "
                "NICS Proceed + NTN or a valid CWP/permit exemption (Box 29), same as a handgun.",
                "27/29",
            ))

    # ---- Blank Section A firearm type (owner-directed v1.3.43) ----
    # Type (pistol/revolver/rifle/shotgun/suppressor/etc.) must be present on
    # completed-transfer forms. Blank 4473 type flags even if A&D type is also blank.
    if (
        not _is_cancelled_or_denied(form)
        and scenario not in (
            "scenario_nics_run_not_transferred",
            "scenario_pending_incomplete",
            "scenario_denied_or_cancelled",
        )
    ):
        for fl in form.firearms:
            if not (fl.firearm_type or "").strip():
                result.findings.append(Finding(
                    "potential_error", "firearm_type_blank",
                    f"Section A firearm type is blank for serial '{fl.serial_number}' "
                    f"(expected pistol/revolver/rifle/shotgun/suppressor/etc.). "
                    f"Verify on the original 4473.",
                    "Sec A",
                ))

    # ---- NFA firearm type rules (Section A firearm type field) ----
    # Owner-approved v1.3.49:
    #   SBR, SBS, AOW before 10/09/2026 (or unreadable Box 36): Box 28 and Form 4.
    #   SBR, SBS, AOW on/after 10/09/2026: NICS or CWP instead, unless the
    #   voluntary Box 28 / Form 4 path was used.
    #   Machine guns and destructive devices: Box 28 and Form 4 on any date.
    # Silencers follow normal NICS rules (no Box 28 or Form 4 required here).
    _REQUIRE_BOX28_AND_FORM4 = (
        "SBR", "SBS", "AOW",
        "SHORT BARREL RIFLE", "SHORT BARRELED RIFLE",
        "SHORT BARREL SHOTGUN", "SHORT BARRELED SHOTGUN",
        "ANY OTHER WEAPON",
    )
    _ALWAYS_REQUIRE_BOX28_AND_FORM4 = ("MACHINEGUN", "MACHINE GUN", "DESTRUCTIVE DEVICE")
    _SILENCER_TYPES = ("SILENCER", "SUPPRESSOR")
    _nfa_transfer_date = _parse_date_safe(form.box36_date_transferred)
    _nfa_guidance_applies = bool(_nfa_transfer_date and _nfa_transfer_date >= datetime(2026, 10, 9).date())

    for fl in form.firearms:
        ftype_upper = _expand_nfa_code(fl.firearm_type)
        # "SHORT-BARRELED RIFLE" is treated like "SHORT BARRELED RIFLE".
        ftype_spaced = re.sub(r"[\s\-\u2010-\u2015]+", " ", ftype_upper)

        is_mg_dd = any(t in ftype_spaced for t in _ALWAYS_REQUIRE_BOX28_AND_FORM4)
        is_sbr_sbs_aow = any(t in ftype_upper or t in ftype_spaced for t in _REQUIRE_BOX28_AND_FORM4)
        is_silencer    = any(t in ftype_upper for t in _SILENCER_TYPES)

        if is_sbr_sbs_aow and not is_mg_dd and _nfa_guidance_applies:
            if not form.box28_nfa_exempt:
                final_resp = _norm(_final_nics_response(form))
                nics_ok = bool(
                    form.box27a_date_transmitted and form.box27b_ntn and
                    (final_resp in ("PROCEED", "OVERTURNED")
                     or (form.box27d_used and final_resp.startswith("NO RESPONSE")))
                ) or form.box29_permit_exempt
                if not nics_ok:
                    result.findings.append(Finding(
                        "actual_error", "nfa_background_required",
                        f"Firearm type '{fl.firearm_type}' (serial {fl.serial_number}) was transferred "
                        f"on or after 10/09/2026 without Box 28. It requires a completed NICS check "
                        f"(Box 27.a date, NTN and a response allowing transfer) or a CWP exemption (Box 29).",
                        "27/29"
                    ))

        elif is_sbr_sbs_aow or is_mg_dd:
            # Box 28 must be checked
            if not form.box28_nfa_exempt:
                result.findings.append(Finding(
                    "actual_error", "nfa_box28_required",
                    f"Firearm type '{fl.firearm_type}' (serial {fl.serial_number}) is an NFA item "
                    f"that requires Box 28 to be checked (NFA approval background check). "
                    f"Box 28 is not checked on this form.",
                    "28"
                ))
            # A Form 4 must be present when Settings require it
            if require_form4_for_nfa and form4_records is not None:
                has_f4 = any(
                    _norm_nospace(f4.serial_number) == _norm_nospace(fl.serial_number)
                    for f4 in form4_records
                ) if form4_records else False
                if not has_f4:
                    result.findings.append(Finding(
                        "actual_error", "nfa_form4_required",
                        f"Firearm type '{fl.firearm_type}' (serial {fl.serial_number}) is an NFA item "
                        f"that requires an ATF Form 4 (5320.4) — no matching Form 4 was found in this batch.",
                        "28"
                    ))

        elif is_silencer:
            # Silencer/suppressor: no Box 28 or Form 4 required by this store's policy,
            # but normal NICS background check rules still apply.
            # If Box 28 IS checked, that's fine (some silencer transfers do use the NFA
            # approval process). If not, verify the standard NICS checks are in order.
            if not form.box28_nfa_exempt:
                # Normal NICS must have been run: 27a date + NTN + Proceed
                # (or CWP exempt via Box 29)
                nics_ok = bool(
                    form.box27a_date_transmitted and form.box27b_ntn and
                    (form.box27c_response or "").strip().upper() in ("PROCEED",)
                ) or form.box29_permit_exempt
                if not nics_ok:
                    result.findings.append(Finding(
                        "potential_error", "silencer_nics_verify",
                        f"Firearm type '{fl.firearm_type}' (serial {fl.serial_number}): "
                        f"silencer/suppressor transferred without Box 28 NFA exemption — "
                        f"verify that a standard NICS background check (Proceed + NTN) or "
                        f"valid CWP exemption (Box 29) is on file.",
                        "27/28"
                    ))

    # ---- Age 21 requirement — Box 24 handgun or other firearm ----
    # Federal law (18 U.S.C. § 922(b)(1)): FFLs may not sell a handgun or
    # "other firearm" (receivers, frames, NFA items) to anyone under 21.
    # Long guns (rifles and shotguns) may be sold to buyers 18 and older.
    if form.category_handgun or form.category_other:
        # Use Box 36 transfer date if available, otherwise Box 23 certification date
        ref_date_str = form.box36_date_transferred or form.box23_certification_date or ""
        if form.birth_date and ref_date_str:
            try:
                from datetime import datetime as _dt
                dob      = _dt.strptime(form.birth_date, "%m/%d/%Y")
                ref_date = _dt.strptime(ref_date_str, "%m/%d/%Y")
                age      = (ref_date - dob).days // 365
                if age < 21:
                    cat_label = "handgun" if form.category_handgun else "other firearm (Box 24)"
                    result.findings.append(Finding(
                        "actual_error", "buyer_under_21_handgun",
                        f"Buyer's date of birth ({form.birth_date}) makes them {age} years old at "
                        f"the time of this transaction — must be 21 or older to purchase a {cat_label}. "
                        f"Federal law 18 U.S.C. § 922(b)(1) prohibits this transfer.",
                        "15/24"
                    ))
            except (ValueError, TypeError):
                pass   # can't parse dates — skip silently

    # ---- Match to A&D book ----
    # If this form's own date falls outside the date range this A&D book
    # export actually covers, it was never going to have a matching entry
    # in it -- that's not a compliance problem, it's just a different
    # audit period. Skip A&D matching entirely rather than generate a
    # "missing/mismatched A&D record" error for a transaction this export
    # was never going to contain.
    #
    # Box 36 (Date Transferred) is the right date to check here, not Box 23
    # (Certification Date) -- the A&D book logs a disposition by the date
    # the firearm actually left the store, which is Box 36. A form
    # certified on the 27th but transferred on the 29th (e.g. a delayed
    # NICS response, or Section D recertification) belongs in an A&D
    # export covering the 29th, not the 27th. Falls back to Box 23 only if
    # Box 36 isn't filled in yet (a still-pending transaction).
    if ad_date_bounds:
        form_date = _parse_date_safe(form.box36_date_transferred) or _parse_date_safe(form.box23_certification_date)
        if form_date and not (ad_date_bounds[0] <= form_date <= ad_date_bounds[1]):
            result.outside_ad_range = True
            result.findings.append(Finding(
                "potential_error", "outside_ad_date_range",
                f"This transaction's date ({form_date.strftime('%m/%d/%Y')}) falls outside the A&D book "
                f"export's covered range ({ad_date_bounds[0].strftime('%m/%d/%Y')} - "
                f"{ad_date_bounds[1].strftime('%m/%d/%Y')}). Not matched against this A&D book; "
                f"audit it against the correct export instead.",
                ""
            ))
            return result

    # Denied/cancelled / blank-36 transactions never get a disposition entry
    # in the A&D book for THIS buyer -- missing A&D is expected. Same-serial
    # A&D rows often belong to a later unrelated sale after denial/cancel.
    is_denied_or_cancelled = _is_cancelled_or_denied(form) or scenario == "scenario_denied_or_cancelled"

    matched_ad = None
    for fl in form.firearms:
        if is_denied_or_cancelled:
            # Safety net: blank Box 36 classified cancelled, but A&D shows a
            # non-voided disposition to this same buyer for the serial.
            if not (form.box36_date_transferred or "").strip():
                active = [r for r in ad_records if
                          _norm(r.serial_number) == _norm(fl.serial_number) and not r.voided]
                buyer_dispositions = [r for r in active if
                                      r.disposition_name and buyer_full_name and
                                      _names_match(buyer_full_name, r.disposition_name)]
                if buyer_dispositions:
                    result.findings.append(Finding(
                        "actual_error", "box36_missing_confirmed_disposition",
                        f"Box 36 (Date Transferred) is blank, but A&D shows a disposition "
                        f"to this buyer for serial '{fl.serial_number}'. Verify the original "
                        f"4473 and complete/correct the transfer date as appropriate.", "36"))
                    continue
            result.findings.append(Finding(
                "info", "transaction_denied_or_cancelled",
                f"Transaction was {_cancelled_label(form)} — no A&D book disposition entry expected since "
                f"the firearm was never transferred to this buyer.",
                "27"
            ))
            continue

        candidates = [r for r in ad_records if _norm(r.serial_number) == _norm(fl.serial_number) and not r.voided]
        if not candidates:
            voided_matches = [r for r in ad_records if
                              _norm(r.serial_number) == _norm(fl.serial_number) and r.voided]
            message = (f"Serial '{fl.serial_number}' has {len(voided_matches)} matching A&D "
                       f"record(s), but all are voided; no valid disposition exists."
                       if voided_matches else
                       f"Serial '{fl.serial_number}' on the 4473 has no matching A&D book record.")
            # Exact match still required — optional human hint only.
            try:
                from serial_hints import find_near_serial_ad_hints, format_near_serial_hint
                hints = find_near_serial_ad_hints(
                    fl.serial_number,
                    ad_records,
                    transfer_date=form.box36_date_transferred or "",
                )
                message += format_near_serial_hint(hints)
            except Exception:
                pass
            result.findings.append(Finding(
                "actual_error", "serial_mismatch_ad_book", message, "Sec A"))
            continue

        # When the same serial appears more than once (gun was sold, returned,
        # then resold), pick the A&D entry whose disposition date is closest to
        # the 4473's transfer date. Without this, the first match wins regardless
        # of date, pairing the second sale's 4473 with the first sale's A&D entry
        # and leaving the second A&D entry orphaned as "no matching 4473."
        if len(candidates) > 1 and form.box36_date_transferred:
            try:
                xfer_date = datetime.strptime(form.box36_date_transferred, "%m/%d/%Y").date()
                def _date_distance(r):
                    try:
                        return abs((_parse_date_safe(r.disposition_date) - xfer_date).days)
                    except Exception:
                        return 9999
                candidates = sorted(candidates, key=_date_distance)
            except Exception:
                pass

        ad = candidates[0]
        matched_ad = ad
        if ad.source_page:
            result.matched_ad_page = ad.source_page
        result.matched_ad_keys.append(_ad_match_key(ad))

        manufacturer_mismatch = bool(fl.manufacturer) and not _manufacturers_match(fl.manufacturer, ad.manufacturer)
        model_mismatch = bool(fl.model) and _norm_nospace(fl.model) != _norm_nospace(ad.model)
        caliber_mismatch = bool(fl.caliber) and _norm_nospace(fl.caliber) != _norm_nospace(ad.caliber)

        if manufacturer_mismatch or model_mismatch or caliber_mismatch:
            mismatched_fields = []
            if manufacturer_mismatch:
                mismatched_fields.append(f"Make error: 4473 is '{fl.manufacturer}', A&D is '{ad.manufacturer}'")
            if model_mismatch:
                mismatched_fields.append(f"Model error: 4473 is '{fl.model}', A&D is '{ad.model}'")
            if caliber_mismatch:
                mismatched_fields.append(f"Caliber error: 4473 is '{fl.caliber}', A&D is '{ad.caliber}'")
            result.findings.append(Finding(
                "actual_error", "serial_mismatch_ad_book",
                f"Serial # {fl.serial_number} — " + "; ".join(mismatched_fields) + ".",
                "Sec A"
            ))
        elif not fl.manufacturer or not fl.caliber:
            result.findings.append(Finding(
                "potential_error", "firearm_field_extraction_incomplete",
                f"Could not fully extract manufacturer/caliber for serial '{fl.serial_number}' from the 4473 "
                f"(likely a long/wrapped manufacturer name) -- verify manually against A&D book record: "
                f"{_fmt_firearm(ad.manufacturer, ad.model, ad.serial_number, ad.caliber, ad.firearm_type)}.",
                "Sec A"
            ))

        # Only compare Box 36 to A&D date when Box 36 is actually filled in.
        # A blank Box 36 means the transfer never happened (cancelled/denied)
        # so comparing to an A&D date would always be wrong.
        if (form.box36_date_transferred and
                scenario != "scenario_pending_incomplete" and
                not _dates_equal(form.box36_date_transferred, ad.disposition_date)):
            result.findings.append(Finding(
                "actual_error", "disposition_date_mismatch",
                f"Box 36 ({form.box36_date_transferred}) does not match A&D disposition date "
                f"({ad.disposition_date}) for serial '{fl.serial_number}'.",
                "36"
            ))

        ad_name_norm = _norm(ad.disposition_name)
        if ad_name_norm and buyer_full_name and not _names_match(buyer_full_name, ad.disposition_name):
            result.findings.append(Finding(
                "actual_error", "name_address_mismatch_ad_book",
                f"Buyer name on 4473 ('{buyer_full_name}') does not exactly match "
                f"A&D book disposition name ('{ad.disposition_name}').",
                "9"
            ))

        ad_addr_raw    = _norm(ad.disposition_address)
        form_addr_raw  = f"{form.address_number_street} {form.city} {form.state} {form.zip_code}"
        form_addr_raw  = _norm(form_addr_raw)

        def _norm_addr(s: str) -> str:
            s = s.upper()
            # Collapse any spaces around hyphens first so "1037- 1" and "1037-1" both become "1037-1"
            s = re.sub(r"\s*-\s*", "-", s)
            # Strip remaining punctuation (periods, commas, apostrophes)
            s = re.sub(r"[.,'#]", " ", s)
            # Street-type aliases. CIR/CIRCLE/CR are treated as the same suffix
            # because Bravo A&D exports often store Circle as CR (e.g. KELLEY CIR vs KELLEY CR).
            # Full word CREEK is normalized separately to CK so it does not collide with Circle.
            aliases = {
                "EAST": "E", "WEST": "W", "NORTH": "N", "SOUTH": "S",
                "ROAD": "RD", "STREET": "ST", "LANE": "LN", "AVENUE": "AVE",
                "DRIVE": "DR", "COURT": "CT", "BOULEVARD": "BLVD",
                "CIRCLE": "CIR", "CR": "CIR",
                "CREEK": "CK",
                "PLACE": "PL", "TERRACE": "TER", "PARKWAY": "PKWY",
                "HIGHWAY": "HWY", "TRAIL": "TRL", "MOUNT": "MT",
            }
            s = " ".join(aliases.get(w, w) for w in s.split())
            return re.sub(r"\s+", " ", s).strip()

        ad_addr_norm   = _norm_addr(ad_addr_raw)
        form_addr_norm = _norm_addr(form_addr_raw)
        # PDF extraction can insert a space in the middle of a word/number when
        # long text wraps.  Ignore whitespace placement for the equality test,
        # but keep the readable normalized values in the report.  This does not
        # make different addresses equivalent; it only removes layout whitespace.
        ad_addr_compact = re.sub(r"\s+", "", ad_addr_norm)
        form_addr_compact = re.sub(r"\s+", "", form_addr_norm)
        addr_matches = bool(ad_addr_compact and form_addr_compact and (
            ad_addr_compact in form_addr_compact or form_addr_compact in ad_addr_compact
        ))
        if ad_addr_norm and form_addr_norm and not addr_matches:
            result.findings.append(Finding(
                "actual_error", "name_address_mismatch_ad_book",
                f"Buyer address on 4473 ('{form_addr_norm}') does not match "
                f"A&D book disposition address ('{ad_addr_norm}').",
                "10"
            ))

    return result
