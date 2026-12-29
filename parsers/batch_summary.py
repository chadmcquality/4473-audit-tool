"""
Batch Summary / Reconciliation Engine

Takes the full set of A&D book records (from one date-range export) and the
full set of audited 4473 results, and reconciles them:
- Total A&D lines vs. total 4473s actually processed
- A&D records with NO matching 4473 at all (missing paperwork)
- 4473s with NO matching A&D record (extra/unexplained form)
- Handwritten/unreadable 4473s that were skipped
- Overall Good / Potential Error / Actual Error counts
"""

from dataclasses import dataclass, field
import re
from audit_engine import _final_nics_response, _expand_nfa_code


@dataclass
class BatchSummary:
    ad_date_range: str = ""
    total_ad_lines: int = 0
    total_4473_files_provided: int = 0
    total_4473_processed: int = 0
    total_handwritten_skipped: int = 0

    # A&D firearm disposition breakdown (left column)
    ad_firearms_disposed: int = 0           # total non-voided A&D lines
    ad_disposed_via_4473: int = 0           # matched to a 4473
    ad_disposed_to_dealer: int = 0          # transferred to another FFL
    ad_no_matching_4473: int = 0            # neither matched nor dealer

    # Form status counts (middle + right columns)
    forms_with_actual_errors: int = 0       # distinct forms (not individual findings)
    forms_with_potential_errors: int = 0
    good_count: int = 0
    nfa_forms_count: int = 0               # 4473s with NFA item
    form4_count: int = 0                   # Form 4 PDFs provided
    unmatched_form4s: list = field(default_factory=list)  # Form 4s with no matching 4473
    form3310_count: int = 0                # ATF Form 3310.4/3310.12 multiple-sale reports
    forms_requiring_3310: list = field(default_factory=list)  # buyers triggering 3310.4 handgun requirement
    forms_requiring_3310_12: list = field(default_factory=list)  # border-state 3310.12 certain rifles
    not_transferred_count: int = 0
    outside_ad_range_count: int = 0

    # Legacy counts (kept for compat with text summary)
    potential_error_count: int = 0
    actual_error_count: int = 0

    # Detail lists
    missing_4473_for_ad_record: list = field(default_factory=list)
    missing_4473_detail: list = field(default_factory=list)  # dicts with firearm breakdown
    extra_4473_no_ad_match: list = field(default_factory=list)
    outside_ad_range_forms: list = field(default_factory=list)
    duplicate_ntn_numbers: list = field(default_factory=list)
    handwritten_files: list = field(default_factory=list)        # filenames
    handwritten_paths: list = field(default_factory=list)        # full paths (parallel to handwritten_files)
    supporting_files: list = field(default_factory=list)         # correction/scan sheets kept for linking
    supporting_paths: list = field(default_factory=list)
    skipped_reasons: dict = field(default_factory=dict)          # filename -> eligibility reason
    eligibility_stats: dict = field(default_factory=dict)        # purge / keep counts for report
    duplicate_ad_entries: list = field(default_factory=list)
    non_4473_skipped: list = field(default_factory=list)
    superseded_versions: dict = field(default_factory=dict)
    version_warnings: list = field(default_factory=list)
    form3310_files: list = field(default_factory=list)
    ad_book_files: list = field(default_factory=list)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().upper()


def _parse_mdy(s: str):
    from datetime import datetime
    try:
        return datetime.strptime((s or "").strip(), "%m/%d/%Y").date()
    except Exception:
        return None


def _header_disposed_between(ad_records: list):
    """Returns (start_date, end_date) parsed from the literal 'Disposed
    between X and Y' header text if any record captured it, else None."""
    from datetime import datetime
    for r in ad_records:
        if r.disposed_between_start and r.disposed_between_end:
            try:
                start = datetime.strptime(r.disposed_between_start.strip(), "%m/%d/%Y").date()
                end = datetime.strptime(r.disposed_between_end.strip(), "%m/%d/%Y").date()
                return (start, end)
            except ValueError:
                continue
    return None


def detect_ad_date_bounds(ad_records: list):
    """Returns (start_date, end_date) date objects for range-checking
    individual 4473s against, or None if no date could be determined.

    Prefers the literal 'Disposed between X and Y' text printed in the
    A&D export's own header -- that's the export's own ground-truth claim
    about what it covers. Falls back to inferring a range from the actual
    disposition dates in the data rows only if that header text wasn't
    found (e.g. a differently-formatted export). Receipt dates are
    deliberately excluded from the fallback inference: a firearm logged in
    this export can have a much older receipt date (taken into inventory
    months earlier) while its disposition falls squarely inside the real
    covered window -- including receipt dates would wrongly stretch the
    apparent range back to whenever the oldest item in inventory arrived.
    """
    header_range = _header_disposed_between(ad_records)
    if header_range:
        return header_range

    from datetime import datetime
    all_dates = []
    for r in ad_records:
        if r.disposition_date:
            try:
                all_dates.append(datetime.strptime(r.disposition_date.strip(), "%m/%d/%Y").date())
            except ValueError:
                continue
    if not all_dates:
        return None
    return (min(all_dates), max(all_dates))


def detect_ad_date_range(ad_records: list) -> str:
    """Display-string version of detect_ad_date_bounds() -- same logic,
    same preference for the literal header text over inferring from data."""
    bounds = detect_ad_date_bounds(ad_records)
    if not bounds:
        return "Unknown"
    return f"{bounds[0].strftime('%m/%d/%Y')} - {bounds[1].strftime('%m/%d/%Y')}"


def detect_duplicate_ad_entries(ad_records: list) -> list:
    """
    Flag A&D rows that share the same serial number AND disposition date --
    a likely double-logged entry -- excluding rows already marked voided
    (struck-through) in the source PDF, since those are known corrections.
    """
    from collections import defaultdict
    groups = defaultdict(list)
    for r in ad_records:
        if r.voided:
            continue
        key = (_norm(r.serial_number), r.disposition_date)
        groups[key].append(r)

    duplicates = []
    for (serial, date), rows in groups.items():
        # "NONE" / blank serials are not unique firearm identities.
        if len(rows) > 1 and serial and serial not in {"NONE", "N/A", "NA", "-"}:
            names = {_norm(row.disposition_name) for row in rows}
            entry_details = []
            for i, row in enumerate(rows, start=1):
                buyer = row.disposition_name or "no buyer name"
                disp_date = row.disposition_date or "no disposition date"
                page = f", A&D page {row.source_page}" if getattr(row, "source_page", 0) else ""
                entry_details.append(f"Entry {i}: disposed to {buyer} on {disp_date}{page}")
            buyer_note = (
                f"Same buyer listed on all entries: {rows[0].disposition_name}"
                if len(names) == 1 else
                "Different buyers are listed -- verify both entries"
            )
            duplicates.append(
                f"Serial {serial} appears {len(rows)} times in the A&D book. "
                + "; ".join(entry_details)
                + f". {buyer_note}."
            )
    return duplicates


def detect_duplicate_ntns(forms: list) -> list:
    """
    Flag NTN used on multiple distinct transactions. Exempt:
    - Same transaction number (same 4473 exported twice — already handled
      by version selection; if both made it through, NTN mismatch isn't
      the issue to flag).
    - Same transaction AND same firearm serials (re-export of identical data).
    """
    from collections import defaultdict

    def _serials(f):
        return frozenset(_norm(fl.serial_number) for fl in f.firearms if fl.serial_number)

    groups = defaultdict(list)
    for f in forms:
        if f.skipped_unreadable or not f.box27b_ntn:
            continue
        groups[_norm(f.box27b_ntn)].append(f)

    duplicates = []
    for ntn, form_list in groups.items():
        if len(form_list) <= 1:
            continue
        # All share same transaction number AND same serials → re-exports, skip
        txns    = [f.transaction_number or f.source_filename for f in form_list]
        serials = [_serials(f) for f in form_list]
        if len(set(txns)) == 1 and len(set(serials)) == 1:
            continue
        duplicates.append(
            f"NTN {ntn} appears on {len(form_list)} forms: {', '.join(txns)}"
        )
    return duplicates


def build_batch_summary(ad_records: list, audit_results: list, forms: list,
                        form4_records: list = None,
                        form3310_files: list = None,
                        form3310_records: list = None,
                        business_state: str = "") -> BatchSummary:
    from ad_book_parser import is_dealer_disposition
    summary = BatchSummary()
    summary.ad_date_range = detect_ad_date_range(ad_records)
    summary.total_4473_files_provided = len(forms)
    summary.duplicate_ad_entries = detect_duplicate_ad_entries(ad_records)
    summary.duplicate_ntn_numbers = detect_duplicate_ntns(forms)
    summary.form4_count = len(form4_records) if form4_records else 0
    summary.form3310_count = len(form3310_files) if form3310_files else 0
    summary.forms_requiring_3310 = check_3310_required(forms, audit_results)
    # Border states (AZ/CA/NM/TX) — ATF Form 3310.12 certain rifles
    summary.forms_requiring_3310_12 = check_3310_12_required(
        forms, audit_results, business_state=business_state or ""
    )

    # Match submitted 3310 PDFs to flagged transactions by serial numbers
    if form3310_records and summary.forms_requiring_3310:
        # Build a map of serial → 3310 source path for linking
        serial_to_3310_path = {}
        submitted_serials = set()
        for r in form3310_records:
            for s in r.serials:
                norm_s = s.upper().replace(" ", "")
                submitted_serials.add(norm_s)
                serial_to_3310_path[norm_s] = r.source_path
        for flag in summary.forms_requiring_3310:
            flag_serials = set()
            for t in flag["transactions"]:
                for s in t["serials"]:
                    flag_serials.add(s.upper().replace(" ", ""))
            matched_serials = flag_serials & submitted_serials
            flag["has_3310"] = bool(matched_serials)
            # Store path to matched 3310 PDF so the report can show an Open button
            if matched_serials:
                flag["form3310_path"] = serial_to_3310_path.get(next(iter(matched_serials)), "")

    # Find Form 4s with no matching 4473
    if form4_records:
        all_4473_serials = set()
        for form in forms:
            if not form.skipped_unreadable:
                for fl in form.firearms:
                    if fl.serial_number:
                        all_4473_serials.add(_norm(fl.serial_number))
        for f4 in form4_records:
            if not f4.serial_number or _norm(f4.serial_number) not in all_4473_serials:
                summary.unmatched_form4s.append({
                    "serial":       f4.serial_number or "(no serial)",
                    "manufacturer": f4.manufacturer or "",
                    "model":        f4.model or "",
                    "caliber":      f4.caliber or "",
                    "firearm_type": f4.firearm_type or "",
                    "transferee":   f4.transferee_name or "",
                    "atf_control":  f4.atf_control_number or "",
                    "source_path":  f4.source_path or "",
                    "source_filename": f4.source_filename or "",
                })

    # --- A&D book disposition breakdown ---
    non_voided = [r for r in ad_records if not r.voided and (r.disposition_date or "").strip()]
    # Exclude records with null/empty serials from all counts — they can't
    # be matched to anything and would just inflate totals.
    non_voided = [r for r in non_voided if _norm(r.serial_number)]
    summary.total_ad_lines      = len(non_voided)
    summary.ad_firearms_disposed = len(non_voided)

    dealer_serials = set()
    for r in non_voided:
        if is_dealer_disposition(r):
            summary.ad_disposed_to_dealer += 1
            dealer_serials.add(_norm(r.serial_number))

    # ── One-to-one A&D ↔ 4473 matching ──────────────────────────────────────
    # Build a list of (form, result) pairs that actually transferred a firearm
    transferred_forms = []
    for form, result in zip(forms, audit_results):
        if form.skipped_unreadable:
            summary.total_handwritten_skipped += 1
            summary.handwritten_files.append(form.source_filename)
            summary.handwritten_paths.append(form.source_path or "")
            continue
        summary.total_4473_processed += 1

        _NFA_TYPES = ("SILENCER", "SUPPRESSOR", "SBR", "SBS", "AOW",
                      "MACHINEGUN", "MACHINE GUN", "SHORT BARREL",
                      "SHORT-BARREL", "SHORT BARRELED RIFLE", "SHORT BARRELED SHOTGUN",
                      "DESTRUCTIVE", "ANY OTHER WEAPON")
        is_nfa = (
            getattr(form, "box28_nfa_exempt", False)
            or any(any(n in _expand_nfa_code(fl.firearm_type) for n in _NFA_TYPES)
                   for fl in getattr(form, "firearms", []))
        )
        if is_nfa:
            summary.nfa_forms_count += 1

        if result.outside_ad_range:
            form_date = form.box36_date_transferred or form.box23_certification_date or "unknown date"
            summary.outside_ad_range_forms.append(
                f"{form.transaction_number or form.source_filename} ({form_date})")
            summary.outside_ad_range_count += 1
            continue

        if result.status == "GOOD":
            summary.good_count += 1
        elif result.status == "POTENTIAL ERROR":
            summary.potential_error_count += 1
            summary.forms_with_potential_errors += 1
        elif result.status == "ACTUAL ERROR":
            summary.actual_error_count += 1
            summary.forms_with_actual_errors += 1
        elif result.status == "NOT TRANSFERRED":
            summary.not_transferred_count += 1

        # Blank Box 36, incomplete watermark, or Denied/Cancelled NICS => not a transfer.
        watermark = getattr(form, "nontransfer_watermark", False)
        is_denied_or_cancelled = (
            watermark
            or _norm(_final_nics_response(form)) in ("DENIED", "CANCELLED", "CANCELED")
        )
        is_not_transferred = not form.box36_date_transferred
        if is_denied_or_cancelled or is_not_transferred:
            continue

        transferred_forms.append((form, result))

    # Match each A&D record to a transferred form with the same serial.
    # One-to-one so a return/resale needs its own 4473 per A&D row.
    #
    # Important: per-form audit already pairs forms to A&D rows (and can show
    # GOOD + Open A&D). Reconciliation must honor those pairs first — otherwise
    # a form can look disposed/good while its A&D row still appears under
    # "No Matching 4473" (exact-date-only matching used to cause that).
    from datetime import datetime as _dt_match
    from collections import defaultdict

    def _parse_date_safe(s):
        if not s:
            return None
        cleaned = re.sub(r"[\s\u00a0\u2000-\u200b\u202f\u205f\u3000]+", "", str(s)).strip()
        if not cleaned:
            return None
        for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m-%d-%Y", "%m/%d/%y"):
            try:
                return _dt_match.strptime(cleaned, fmt).date()
            except Exception:
                pass
        return None

    def _form_serial_key(form, serial_norm):
        return (form.source_path or form.source_filename, serial_norm)

    def _ad_fingerprint(r):
        return (
            _norm(r.serial_number),
            (r.disposition_date or "").strip(),
            _norm(r.disposition_name),
            r.source_page or 0,
            r.source_row or 0,
        )

    forms_by_serial = defaultdict(list)
    form_date_by_key = {}
    for form, result in transferred_forms:
        for fl in form.firearms:
            if not fl.serial_number:
                continue
            serial_norm = _norm(fl.serial_number)
            form_date = _parse_date_safe(form.box36_date_transferred)
            forms_by_serial[serial_norm].append((form, result, form_date))
            form_date_by_key[_form_serial_key(form, serial_norm)] = (
                form, form_date, form.box36_date_transferred or ""
            )

    consumed_form_serials = set()  # (form source_path, serial_norm)
    matched_ad_records = set()  # index into non_voided
    match_meta = {}  # idx -> {"txn": ..., "form_date": ..., "delta": ...}
    matched_pairs = {}  # idx -> (form, result); read-only export for NFA reconciliation

    # Pass 0 — honor pairs already made during per-form audit.
    ad_index_by_fp = {_ad_fingerprint(r): idx for idx, r in enumerate(non_voided)}
    for form, result in zip(forms, audit_results):
        if form.skipped_unreadable:
            continue
        for key in getattr(result, "matched_ad_keys", []) or []:
            fp = (
                _norm(key.get("serial")),
                (key.get("disposition_date") or "").strip(),
                _norm(key.get("disposition_name")),
                key.get("source_page") or 0,
                key.get("source_row") or 0,
            )
            idx = ad_index_by_fp.get(fp)
            if idx is None or idx in matched_ad_records:
                continue
            r = non_voided[idx]
            if is_dealer_disposition(r):
                matched_ad_records.add(idx)
                continue
            serial_norm = _norm(r.serial_number)
            fkey = _form_serial_key(form, serial_norm)
            if fkey in consumed_form_serials:
                continue
            if serial_norm not in {_norm(fl.serial_number) for fl in form.firearms}:
                continue
            consumed_form_serials.add(fkey)
            matched_ad_records.add(idx)
            matched_pairs[idx] = (form, result)
            match_meta[idx] = {
                "txn": form.transaction_number or form.source_filename,
                "form_date": form.box36_date_transferred or "",
                "delta": 0,
                "via": "audit",
            }

    def _try_match_ad(idx, r, require_exact: bool) -> bool:
        serial_norm = _norm(r.serial_number)
        candidates = forms_by_serial.get(serial_norm, [])
        if not candidates:
            return False
        ad_date = _parse_date_safe(r.disposition_date)
        best = None
        best_delta = None
        for form, result, form_date in candidates:
            fkey = _form_serial_key(form, serial_norm)
            if fkey in consumed_form_serials:
                continue
            if ad_date and form_date:
                delta = abs((form_date - ad_date).days)
            else:
                # Same fallback as per-form audit: still allow a serial-only
                # pairing when dates can't be compared, but rank it last.
                delta = 10**6
            if require_exact and delta != 0:
                continue
            if best_delta is None or delta < best_delta:
                best = (form, result, form_date, delta)
                best_delta = delta
        if not best:
            return False
        form, result, form_date, delta = best
        fkey = _form_serial_key(form, serial_norm)
        consumed_form_serials.add(fkey)
        matched_ad_records.add(idx)
        match_meta[idx] = {
            "txn": form.transaction_number or form.source_filename,
            "form_date": form.box36_date_transferred or "",
            "delta": delta if delta < 10**6 else None,
            "via": "exact" if delta == 0 else "closest",
        }
        return True

    # Pass 1 — exact transfer/disposition date matches.
    for idx, r in enumerate(non_voided):
        if idx in matched_ad_records:
            continue
        if is_dealer_disposition(r):
            matched_ad_records.add(idx)
            continue
        _try_match_ad(idx, r, require_exact=True)

    # Pass 2 — closest remaining same-serial form, assigned globally by
    # smallest date gap so an older orphaned disposition cannot steal the
    # form that belongs to a nearer A&D row just because it appears first.
    pass2_pairs = []
    for idx, r in enumerate(non_voided):
        if idx in matched_ad_records or is_dealer_disposition(r):
            continue
        serial_norm = _norm(r.serial_number)
        ad_date = _parse_date_safe(r.disposition_date)
        for form, result, form_date in forms_by_serial.get(serial_norm, []):
            fkey = _form_serial_key(form, serial_norm)
            if fkey in consumed_form_serials:
                continue
            if ad_date and form_date:
                delta = abs((form_date - ad_date).days)
            else:
                delta = 10**6
            pass2_pairs.append((delta, idx, form, fkey, serial_norm))
    pass2_pairs.sort(key=lambda t: (t[0], t[1]))
    for delta, idx, form, fkey, serial_norm in pass2_pairs:
        if idx in matched_ad_records or fkey in consumed_form_serials:
            continue
        consumed_form_serials.add(fkey)
        matched_ad_records.add(idx)
        matched_pairs[idx] = (form, result)
        match_meta[idx] = {
            "txn": form.transaction_number or form.source_filename,
            "form_date": form.box36_date_transferred or "",
            "delta": delta if delta < 10**6 else None,
            "via": "closest",
        }

    # Side channel (not a dataclass field) so other workflows reuse these exact pairs.
    summary.ad_form_matches = [(non_voided[i], f, res) for i, (f, res) in matched_pairs.items()]

    # Track which forms matched something for the "4473 with no A&D" check
    matched_form_serials = set()
    for idx in matched_ad_records:
        r = non_voided[idx]
        if not is_dealer_disposition(r):
            matched_form_serials.add(_norm(r.serial_number))

    # Forms with no A&D match
    for form, result in transferred_forms:
        form_serials = {_norm(fl.serial_number) for fl in form.firearms}
        if not (form_serials & matched_form_serials):
            summary.extra_4473_no_ad_match.append(
                form.transaction_number or form.source_filename)

    summary.ad_disposed_via_4473 = sum(
        1 for idx, r in enumerate(non_voided)
        if idx in matched_ad_records and not is_dealer_disposition(r)
    )

    def _skipped_hints_for_date(disp_date: str) -> list:
        """Same-calendar-day skipped/handwritten filenames (Bravo search still fine)."""
        d = _parse_mdy(disp_date) if disp_date else None
        if not d:
            return []
        stamp = f"{d.year}{d.month:02d}{d.day:02d}"
        hints = []
        for f in forms:
            if not getattr(f, "skipped_unreadable", False):
                continue
            name = getattr(f, "source_filename", "") or ""
            base = name.rsplit("\\", 1)[-1].rsplit("/", 1)[-1]
            if stamp in base or stamp in (getattr(f, "source_path", "") or ""):
                hints.append(base or name)
        # Unique, stable order
        return list(dict.fromkeys(hints))[:8]

    def _unmatched_reason(r) -> str:
        serial_norm = _norm(r.serial_number)
        candidates = forms_by_serial.get(serial_norm, [])
        if not candidates:
            msg = (
                "Serial not found among eligible completed forms; check unreadable, "
                "skipped, superseded and unimported files"
            )
            skipped = _skipped_hints_for_date(r.disposition_date or "")
            if skipped:
                msg += (
                    ". Same-day skipped/scanned file(s) to check first (or search this "
                    f"serial/txn in Bravo): {', '.join(skipped)}"
                )
            return msg
        # Same serial exists on at least one completed form — explain why it
        # did not cover THIS A&D row.
        available = []
        consumed = []
        for form, result, form_date in candidates:
            fkey = _form_serial_key(form, serial_norm)
            txn = form.transaction_number or form.source_filename or "form"
            form_date_s = form.box36_date_transferred or "no Box 36 date"
            if fkey in consumed_form_serials:
                consumed.append(f"{txn} (Box 36 {form_date_s})")
            else:
                available.append(f"{txn} (Box 36 {form_date_s})")
        ad_date_s = r.disposition_date or "no disposition date"
        if consumed and not available:
            return (
                f"Only one completed 4473 exists for this serial and it is already paired "
                f"to a different A&D line: {', '.join(consumed)}. This A&D line's "
                f"disposition date is {ad_date_s}. There is not a second 4473 — if this "
                f"A&D line is a parser/export ghost or duplicate book row, ignore it; if "
                f"this is a real return/resale, import the 4473 for this disposition."
            )
        if available:
            return (
                f"Completed 4473 with this serial was not paired to this A&D row "
                f"(A&D {ad_date_s}; form(s): {', '.join(available)})."
            )
        return (
            "Completed form with this serial already matched another disposition "
            "or has a different transfer date"
        )

    # A&D records with no matching 4473
    for idx, r in enumerate(non_voided):
        if idx in matched_ad_records:
            continue
        if is_dealer_disposition(r):
            continue
        summary.ad_no_matching_4473 += 1
        summary.missing_4473_for_ad_record.append(
            f"{r.serial_number} ({r.disposition_name or 'no name'}, disposed {r.disposition_date})"
        )
        full_line = (
            f"Acq {r.receipt_date or '—'} | From: {r.receipt_source or '—'} || "
            f"{r.manufacturer or '—'} | {r.model or '—'} | SN {r.serial_number or '—'} | "
            f"{r.firearm_type or '—'} | {r.caliber or '—'} || "
            f"Disp {r.disposition_date or '—'} | To: {r.disposition_name or '—'} | "
            f"{r.disposition_address or '—'} || "
            f"A&D p.{r.source_page or '?'} row {r.source_row or '?'}"
        )
        skipped_hints = _skipped_hints_for_date(r.disposition_date or "")
        summary.missing_4473_detail.append({
            "reason":            _unmatched_reason(r),
            "serial":            r.serial_number,
            "manufacturer":      r.manufacturer,
            "model":             r.model,
            "caliber":           r.caliber,
            "type":              r.firearm_type,
            "receipt_date":      r.receipt_date,
            "receipt_source":    r.receipt_source,
            "disposition_date":  r.disposition_date,
            "disposition_name":  r.disposition_name,
            "disposition_address": r.disposition_address,
            "source_page":       r.source_page,
            "source_row":        r.source_row,
            "full_line":         full_line,
            "skipped_file_hints": skipped_hints,
        })

    return summary


def format_summary_text(summary: BatchSummary) -> str:
    lines = [
        "=" * 60,
        "BATCH AUDIT SUMMARY",
        "=" * 60,
        f"A&D book date range covered: {summary.ad_date_range}",
        f"Total A&D book lines: {summary.total_ad_lines}",
        f"Total 4473 files provided: {summary.total_4473_files_provided}",
        f"  - Successfully processed: {summary.total_4473_processed}",
        f"  - Handwritten/unreadable (skipped): {summary.total_handwritten_skipped}",
        "",
        f"Results: {summary.good_count} Good | {summary.potential_error_count} Potential Error | "
        f"{summary.actual_error_count} Actual Error",
        "",
    ]

    if summary.duplicate_ad_entries:
        lines.append(f"⚠ Possible duplicate A&D entries ({len(summary.duplicate_ad_entries)}):")
        for item in summary.duplicate_ad_entries:
            lines.append(f"   - {item}")
        lines.append("")

    if summary.missing_4473_for_ad_record:
        lines.append(f"⚠ A&D records with NO matching 4473 found ({len(summary.missing_4473_for_ad_record)}):")
        for item in summary.missing_4473_for_ad_record:
            lines.append(f"   - {item}")
        lines.append("")

    if summary.extra_4473_no_ad_match:
        lines.append(f"⚠ 4473 forms with NO matching A&D record ({len(summary.extra_4473_no_ad_match)}):")
        for item in summary.extra_4473_no_ad_match:
            lines.append(f"   - {item}")
        lines.append("")

    if summary.handwritten_files:
        lines.append(f"Handwritten/unreadable forms requiring manual review ({len(summary.handwritten_files)}):")
        for item in summary.handwritten_files:
            lines.append(f"   - {item}")
        lines.append("")

    return "\n".join(lines)


def _business_days_between(date1, date2) -> int:
    """
    Count business days between two dates, inclusive of both endpoints.
    Monday-Saturday count as business days; Sunday does not.
    This matches the ATF 3310.4 rule: same buyer, 2+ handguns, within
    5 consecutive business days (Sundays excluded per the rule).
    """
    from datetime import timedelta
    if date1 > date2:
        date1, date2 = date2, date1
    count = 0
    current = date1
    while current <= date2:
        if current.weekday() != 6:   # 6 = Sunday
            count += 1
        current += timedelta(days=1)
    return count


def check_3310_required(forms, results) -> list:
    """
    Checks all processed 4473s for transactions that require an ATF Form
    3310.4 (Multiple Handgun Sale Report).

    A 3310.4 is required when the same buyer purchases 2 or more handguns
    from the same FFL within 5 consecutive business days (Sundays excluded).

    Excluded from the count:
    - Pawn redemptions (Box 7 checked)
    - Denied / cancelled transactions (no transfer occurred)
    - Transactions with no Box 36 date (never transferred)
    - Non-handgun firearms

    Returns a list of dicts, one per group that triggers the requirement:
      { buyer, transactions: [{txn, date, serials}], date_range, business_days }
    """
    from datetime import datetime

    # Collect handgun transfers that are NOT pawn redemptions and completed
    handgun_transfers = []
    for form, result in zip(forms, results):
        if form.skipped_unreadable:
            continue
        if getattr(form, "is_pawn_redemption", False):
            continue
        if not form.box36_date_transferred:
            continue
        if getattr(form, "nontransfer_watermark", False):
            continue
        final_response = (form.box27d_response if form.box27d_used else form.box27c_response or "")
        if final_response.strip().upper() in ("DENIED", "CANCELLED", "CANCELED"):
            continue
        # Must be a handgun transaction — Box 24 handgun checked OR
        # firearm type on each line is pistol/revolver.
        # Count only the actual handgun firearms on this form (not rifles
        # that may be on the same 4473).
        _HG_TYPES = ("PISTOL", "REVOLVER", "HANDGUN")
        handgun_firearm_count = 0
        for fl in form.firearms:
            ftype_up = (fl.firearm_type or "").upper()
            if ftype_up.strip() in _HG_TYPES:
                handgun_firearm_count += 1

        # Box 24 is a category indicator, not a firearm count. Never
        # convert every Section A row into a handgun when types are unknown.
        # Pistol-grip firearms, frames and receivers are not pistols/revolvers
        # for the 3310.4 multiple-handgun count.
        if handgun_firearm_count == 0:
            continue   # no handguns on this form

        try:
            xfer_date = datetime.strptime(form.box36_date_transferred, "%m/%d/%Y").date()
        except ValueError:
            continue

        # Normalize buyer name for grouping
        buyer_key = " ".join(filter(None, [
            (form.last_name or "").strip().upper(),
            (form.first_name or "").strip().upper(),
            (form.middle_name or "").strip().upper(),
        ]))

        handgun_transfers.append({
            "buyer_key":   buyer_key,
            "txn":         result.transaction_number or form.source_filename,
            "date":        xfer_date,
            "serials":     [fl.serial_number for fl in form.firearms
                            if any(h in (fl.firearm_type or "").upper()
                                   for h in ("PISTOL", "REVOLVER", "HANDGUN"))],
            "gun_count":   handgun_firearm_count,
            "source_path": form.source_path or "",
        })

    if not handgun_transfers:
        return []

    # Deduplicate by txn — the same transaction should never appear twice
    # (can happen if two versions of the same form both made it through)
    seen_txns = set()
    deduped = []
    for t in handgun_transfers:
        if t["txn"] not in seen_txns:
            seen_txns.add(t["txn"])
            deduped.append(t)
    handgun_transfers = deduped

    # Group by buyer
    from collections import defaultdict
    by_buyer = defaultdict(list)
    for t in handgun_transfers:
        by_buyer[t["buyer_key"]].append(t)

    flags = []
    for buyer_key, transfers in by_buyer.items():
        transfers.sort(key=lambda t: t["date"])
        n = len(transfers)
        for i in range(n):
            window     = [transfers[i]]
            total_guns = transfers[i]["gun_count"]
            for j in range(i + 1, n):
                bd = _business_days_between(transfers[i]["date"], transfers[j]["date"])
                if bd <= 5:
                    window.append(transfers[j])
                    total_guns += transfers[j]["gun_count"]
                else:
                    break
            # 2+ handguns total (2 on day 1 counts; 1+1 across days counts)
            if total_guns >= 2:
                flags.append({
                    "buyer":          buyer_key,
                    "transactions":   window,
                    "date_from":      window[0]["date"].strftime("%m/%d/%Y"),
                    "date_to":        window[-1]["date"].strftime("%m/%d/%Y"),
                    "business_days":  _business_days_between(window[0]["date"], window[-1]["date"]),
                    "total_handguns": total_guns,
                })
                break

    return flags


# Southwest border states required to file ATF Form 3310.12 for certain rifles.
_3310_12_BORDER_STATES = {"AZ", "CA", "NM", "TX", "ARIZONA", "CALIFORNIA", "NEW MEXICO", "TEXAS"}


def _is_3310_12_rifle(fl) -> bool:
    """Semiautomatic rifle > .22 with detachable magazine — conservative type/caliber gate."""
    ftype = (getattr(fl, "firearm_type", "") or "").upper()
    cal = (getattr(fl, "caliber", "") or "").upper().replace(" ", "")
    if "RIFLE" not in ftype and "RIF" != ftype.strip():
        return False
    # Exclude rimfire .22 / .22LR when clearly labeled
    if cal in {".22", "22", "22LR", ".22LR", "22LONGRIFLE", ".22LONGRIFLE"}:
        return False
    # Common centerfire markers / larger than .22
    return True


def check_3310_12_required(forms, results, business_state: str = "") -> list:
    """
    ATF Form 3310.12 — multiple sale of certain rifles.
    Only FFLs in AZ, CA, NM, TX must file (border-state demand letter).
    Triggers when the same buyer receives 2+ qualifying rifles in one
    transaction or within 5 consecutive business days.
    """
    from datetime import datetime
    from collections import defaultdict

    state = (business_state or "").strip().upper()
    if state and state not in _3310_12_BORDER_STATES:
        return []  # not a border state — no 3310.12 obligation for this store

    # If state blank, still compute candidates but mark needs_state_confirm
    transfers = []
    for form, result in zip(forms, results):
        if form.skipped_unreadable:
            continue
        if getattr(form, "is_pawn_redemption", False):
            continue
        if not form.box36_date_transferred:
            continue
        if getattr(form, "nontransfer_watermark", False):
            continue
        final_response = (form.box27d_response if form.box27d_used else form.box27c_response or "")
        if final_response.strip().upper() in ("DENIED", "CANCELLED", "CANCELED"):
            continue
        rifles = [fl for fl in form.firearms if _is_3310_12_rifle(fl)]
        if len(rifles) < 1:
            continue
        try:
            xfer_date = datetime.strptime(form.box36_date_transferred, "%m/%d/%Y").date()
        except ValueError:
            continue
        buyer_key = " ".join(filter(None, [
            (form.last_name or "").strip().upper(),
            (form.first_name or "").strip().upper(),
            (form.middle_name or "").strip().upper(),
        ]))
        transfers.append({
            "buyer_key": buyer_key,
            "txn": result.transaction_number or form.source_filename,
            "date": xfer_date,
            "serials": [fl.serial_number for fl in rifles],
            "gun_count": len(rifles),
            "source_path": form.source_path or "",
            "form": "3310.12",
        })

    if not transfers:
        return []

    by_buyer = defaultdict(list)
    for t in transfers:
        by_buyer[t["buyer_key"]].append(t)

    flags = []
    for buyer_key, items in by_buyer.items():
        items.sort(key=lambda t: t["date"])
        n = len(items)
        for i in range(n):
            window = [items[i]]
            total = items[i]["gun_count"]
            for j in range(i + 1, n):
                bd = _business_days_between(items[i]["date"], items[j]["date"])
                if bd <= 5:
                    window.append(items[j])
                    total += items[j]["gun_count"]
                else:
                    break
            if total >= 2:
                flags.append({
                    "buyer": buyer_key,
                    "transactions": window,
                    "date_from": window[0]["date"].strftime("%m/%d/%Y"),
                    "date_to": window[-1]["date"].strftime("%m/%d/%Y"),
                    "business_days": _business_days_between(window[0]["date"], window[-1]["date"]),
                    "total_rifles": total,
                    "form": "3310.12",
                    "border_state_only": True,
                    "state_confirmed": bool(state and state in _3310_12_BORDER_STATES),
                    "has_3310": False,
                })
                break
    return flags
