"""
Report Generator
Produces a single HTML report combining the batch summary (reconciliation,
counts, mistake tally per form) with full per-form detail below.
"""

from datetime import datetime
from pathlib import Path
import html as html_escape
import re


def _esc(s: str) -> str:
    return html_escape.escape(str(s)) if s is not None else ""


def _file_uri(path: str, page: int = None) -> str:
    """Converts a local filesystem path into a file:// URI.
    If page is given, appends #page=N so Chrome/Acrobat opens to that page."""
    if not path:
        return ""
    try:
        uri = Path(path).resolve().as_uri()
        if page and page > 1:
            uri += f"#page={page}"
        return uri
    except (OSError, ValueError):
        return ""


def _open_file_button(path: str, label: str, page: int = None) -> str:
    """Renders a clickable button that opens a local PDF in a new tab.
    Pass page= to jump to a specific page (e.g. the A&D entry's source page)."""
    uri = _file_uri(path, page=page)
    if not uri:
        return ""
    return (
        f'<a href="{_esc(uri)}" target="_blank" rel="noopener" '
        f'style="display:inline-block; margin: 4px 6px 0 0; padding: 4px 10px; '
        f'background:#0969da; color:white; border-radius:5px; font-size:12px; '
        f'text-decoration:none; font-weight:600;">{_esc(label)}</a>'
    )


def _copy_serial_button(serial: str, label: str = "Copy Serial") -> str:
    """Copy button that works on local file:// reports.

    Value lives in data-copy (not an inline JS string) so quotes/ampersands
    cannot break onclick. Clipboard API is unavailable on file://, so the
    click handler falls back to execCommand / prompt.
    """
    if not serial or not str(serial).strip():
        return '<span style="font-size:11px;color:#888;">Serial unavailable — check PDF</span>'
    safe = html_escape.escape(str(serial), quote=True)
    safe_label = html_escape.escape(label)
    title = "Copy full A&D line" if "Full Line" in label else "Copy parsed serial number"
    return (
        f'<button type="button" class="copy-audit-btn" data-copy="{safe}" '
        f'onclick="copyAuditSerial(this)" '
        f'title="{html_escape.escape(title)}" '
        f'style="margin-left:6px;padding:3px 7px;cursor:pointer;'
        f'font-size:11px;border:1px solid #bbb;border-radius:4px;">'
        f'{safe_label}</button>'
    )

def _find_related_skipped_files(txn_number: str, skipped_filenames: list) -> list:
    """If a handwritten/scanned file in this batch shares the same transaction
    number as a digitally-audited form, surface that -- the error found in the
    digital form might already be corrected on the handwritten version."""
    if not txn_number:
        return []
    return [f for f in skipped_filenames if txn_number in f]


def _files_for_txn(txn_number: str, path_by_filename: dict) -> list:
    """All batch files whose filename contains this transaction id."""
    if not txn_number:
        return []
    out = []
    for name, path in (path_by_filename or {}).items():
        if name and txn_number in str(name):
            out.append((name, path or ""))
    return out


def _copy_text_button(text: str, label: str) -> str:
    """Copy arbitrary text via the same file://-safe clipboard helper."""
    if not text:
        return ""
    safe = html_escape.escape(str(text), quote=True)
    safe_label = html_escape.escape(label)
    return (
        f'<button type="button" class="copy-audit-btn" data-copy="{safe}" '
        f'onclick="copyAuditSerial(this)" '
        f'title="Copy to clipboard" '
        f'style="margin:4px 6px 0 0;padding:4px 10px;cursor:pointer;'
        f'font-size:12px;border:1px solid #bbb;border-radius:5px;background:#fff8c5;color:#6e4f00;font-weight:600;">'
        f'{safe_label}</button>'
    )


_ATTACHMENT_PAGE_MARKERS = (
    "CORRECTION AFFIDAVIT",
    "4473 CORRECTION SHEET",
    "ATTACHED CORRECTION",
    "SUPPLEMENTAL STATEMENT",
    "STATEMENT OF CORRECTION",
    "CORRECTION SHEET",
    "AMENDMENT TO ATF FORM 4473",
    "SUPPORTING DOCUMENTATION",
    "DECLARACION JURADA",          # Spanish affidavit
    "HOJA DE CORRECCION",          # Spanish correction sheet
    "HOJA DE CORRECCIÓN",
    "FORM 5320.4",                 # Form 4 pages appended to a package
    "NFA FIREARM",
)


def _attachment_evidence(path: str, strict=False) -> list:
    """Conservative local-only evidence of supporting pages/files in a 4473 PDF.

    Only surface identifiable supplemental documents, not the ordinary 4473
    instruction pages. A PDF with no detectable extras is not proof that no
    corrections were made.
    """
    if not path or not Path(path).is_file():
        if strict: raise FileNotFoundError(path)
        return []
    evidence = []
    try:
        import pdfplumber
        with pdfplumber.open(path) as pdf:
            page_count = len(pdf.pages)
            for index, page in enumerate(pdf.pages):
                # Supporting-document page identifiers; avoid treating ATF
                # instructions or 4473 Section D as an attachment.
                content = (page.extract_text() or "")[:3000].upper()
                if any(marker in content for marker in _ATTACHMENT_PAGE_MARKERS):
                    label = "Supporting/correction page"
                    if "5320.4" in content or "NFA FIREARM" in content:
                        label = "Form 4 / NFA supporting page"
                    evidence.append((index + 1, label))
            # Extra pages beyond a normal 7-page e4473 + continuation often mean
            # a scanned correction or ID copy was appended. Flag for inspect only
            # when we already saw at least one marker OR page count is unusually high.
            if page_count >= 10 and not evidence:
                evidence.append((None, f"Extra pages ({page_count}) — inspect for attachments"))
            # Some PDF packages include actual embedded file attachments.
            catalog = getattr(pdf.doc, 'catalog', {}) or {}
            if catalog.get('Names') or catalog.get('AF'):
                # Catalog Names can also hold nonattachment trees; label as
                # possible attachment, never a verified correction.
                evidence.append((None, "Possible PDF embedded attachment — inspect"))
    except Exception:
        if strict: raise
        return []
    return evidence


def attachment_evidence_strict(path):
    return _attachment_evidence(path, strict=True)

def generate_report(summary, forms, results, output_path: str, ad_path: str = "",
                    form4_records: list = None, ad_records: list = None,
                    verification_results: list = None, attachment_reader=None, report_identity=None,
                    store_settings: dict = None, app_version: str = ""):
    """
    summary: BatchSummary from batch_summary.build_batch_summary
    forms: list[Form4473]
    results: list[AuditResult] -- same order as forms
    output_path: where to write the .html file
    ad_path: full path to the A&D book PDF used for this audit run, so the
             report can link directly to it (optional -- if omitted, the
             "Open A&D Book" button is simply not shown).
    form4_records: optional list[Form4Record] -- ATF Form 4 (NFA transfer)
             attachments provided for this batch, used for the "NFA Items
             Transferred" summary section.
    store_settings: optional Settings dict (FFL/EIN/store for NFA email + feedback export).
    app_version: app version string embedded in incorrect-rule export metadata.
    """
    store_settings = store_settings or {}
    skipped_filenames = [f.source_filename for f in forms if f.skipped_unreadable]
    # Correction/scan sheets classified during bulk eligibility — link by txn.
    skipped_filenames.extend(getattr(summary, "supporting_files", []) or [])
    # filename -> full path, so the cross-reference note can link to the
    # actual skipped/handwritten file, not just print its name as plain text.
    path_by_filename = {f.source_filename: f.source_path for f in forms}
    for name, path in zip(
        getattr(summary, "supporting_files", []) or [],
        getattr(summary, "supporting_paths", []) or [],
    ):
        if name and path:
            path_by_filename[name] = path
    for f4 in (form4_records or []):
        sp = getattr(f4, "source_path", "") or ""
        if sp:
            path_by_filename[Path(sp).name] = sp

    # ---- NFA items transferred (Box 28 firearms) vs Form 4 attachments ----
    nfa_rows = []
    for form, result in zip(forms, results):
        if not form.box28_nfa_exempt:
            continue
        for fl in form.firearms:
            has_missing = any(f.code in ("nfa_form4_missing", "nfa_form4_required") for f in result.findings)
            has_mismatch = any(f.code == "nfa_form4_mismatch" for f in result.findings)
            if has_missing:
                status = "Missing Form 4"
            elif has_mismatch:
                status = "Variance Found"
            else:
                status = "Matched"
            f4 = result.matched_form4
            nfa_rows.append({
                "txn": result.transaction_number or form.source_filename,
                "serial": fl.serial_number,
                "make": getattr(fl, "manufacturer", "") or "",
                "model": getattr(fl, "model", "") or "",
                "status": status,
                "form4_path": f4.source_path if f4 else "",
            })
    nfa_matched = sum(1 for r in nfa_rows if r["status"] == "Matched")
    nfa_variance = sum(1 for r in nfa_rows if r["status"] == "Variance Found")
    nfa_missing = sum(1 for r in nfa_rows if r["status"] == "Missing Form 4")

    # ---- Mistake tally per form (transaction # -> count + severity breakdown) ----
    mistake_rows = []
    for form, result in zip(forms, results):
        if form.skipped_unreadable:
            continue
        actual_count = sum(1 for f in result.findings if f.severity == "actual_error")
        potential_count = sum(1 for f in result.findings if f.severity == "potential_error")
        total = actual_count + potential_count
        if total > 0:
            form_date = form.box36_date_transferred or form.box23_certification_date or ""
            mistake_rows.append({
                "txn": result.transaction_number,
                "buyer": result.buyer_name,
                "date": form_date,
                "actual": actual_count,
                "potential": potential_count,
                "total": total,
            })
    mistake_rows.sort(key=lambda r: (-r["actual"], -r["total"]))

    generated_at = datetime.now().strftime("%B %d, %Y at %I:%M %p")

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>4473 / A&D Audit Report</title>
<style>
  body {{ font-family: -apple-system, Segoe UI, Arial, sans-serif; margin: 0; padding: 24px; background: #f7f7f8; color: #1a1a1a; }}
  .container {{ max-width: 1000px; margin: 0 auto; }}
  h1 {{ font-size: 22px; margin-bottom: 4px; }}
  .meta {{ color: #666; font-size: 13px; margin-bottom: 24px; }}
  .card {{ background: white; border-radius: 8px; padding: 20px 24px; margin-bottom: 20px; box-shadow: 0 1px 3px rgba(0,0,0,0.08); }}
  .card h2 {{ font-size: 16px; margin: 0 0 14px 0; border-bottom: 1px solid #eee; padding-bottom: 8px; }}
  .three-col {{ display: flex; gap: 0; border: 1px solid #eee; border-radius: 6px; overflow: hidden; margin-bottom: 12px; }}
  .col-block {{ flex: 1; padding: 14px 18px; border-right: 1px solid #eee; }}
  .col-block:last-child {{ border-right: none; }}
  .col-header {{ font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: #888; margin-bottom: 10px; }}
  .col-row {{ display: flex; align-items: baseline; gap: 8px; margin-bottom: 7px; }}
  .col-num {{ font-size: 22px; font-weight: 700; min-width: 36px; text-align: right; }}
  .col-label {{ font-size: 12px; color: #444; }}
  .stat {{ flex: 1; min-width: 140px; }}
  .stat .num {{ font-size: 28px; font-weight: 700; }}
  .stat .label {{ font-size: 12px; color: #666; text-transform: uppercase; letter-spacing: 0.04em; }}
  .good {{ color: #1a7f37; }}
  .potential {{ color: #9a6700; }}
  .actual {{ color: #cf222e; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13px; }}
  th, td {{ text-align: left; padding: 8px 10px; border-bottom: 1px solid #eee; }}
  th {{ color: #666; font-weight: 600; text-transform: uppercase; font-size: 11px; letter-spacing: 0.03em; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 11px; font-weight: 600; }}
  .badge-good {{ background: #dafbe1; color: #1a7f37; }}
  .badge-potential {{ background: #fff8c5; color: #9a6700; }}
  .badge-actual {{ background: #ffebe9; color: #cf222e; }}
  .badge-skipped {{ background: #eee; color: #555; }}
  .badge-outside-range {{ background: #ddf4ff; color: #0969da; }}
  .badge-not-transferred {{ background: #fff3cd; color: #856404; }}
  @media print {{
    body {{ background: white; }}
    .container > *:not(#verification-section) {{ display: none !important; }}
    #verification-section {{ display: block !important; box-shadow: none; border: 1px solid #ccc; }}
    button {{ display: none !important; }}
  }}
  .review-status {{ font-size: 12px; padding: 2px 6px; border-radius: 4px; border: 1px solid #ccc; margin-left: 10px; background: white; cursor: pointer; vertical-align: middle; }}
  .flag-rule-btn.active {{ background:#d4a017; color:white; border-color:#a07a00; }}
  .finding {{ display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; }}
  .finding .finding-text {{ flex: 1; }}
  .finding.review-good {{ background: #f0fff4; }}
  .finding.review-needed {{ background: #fff5f5; }}
  .review-counter {{ font-size: 12px; color: #444; margin-top: 4px; }}
  details.has-correction > summary {{ color: #cf222e; border-left: 4px solid #cf222e; padding-left: 8px; }}
  details.has-correction {{ border-left: 3px solid #cf222e; border-radius: 4px; padding-left: 4px; }}
  .form-detail {{ margin-top: 8px; }}
  .form-detail summary {{ cursor: pointer; font-weight: 600; padding: 6px 0; }}
  .finding {{ padding: 6px 0 6px 16px; border-left: 3px solid #ddd; margin: 6px 0; font-size: 13px; }}
  .finding.actual_error {{ border-left-color: #cf222e; }}
  .finding.potential_error {{ border-left-color: #9a6700; }}
  .finding.info {{ border-left-color: #888; color: #555; font-style: italic; }}
  .warn-list li {{ margin-bottom: 4px; font-size: 13px; }}
  .serial-mono {{ font-family: Consolas, Menlo, monospace; font-weight: 700; letter-spacing: 0.02em; }}
  .report-jump {{
    position: sticky; top: 0; z-index: 40;
    display: flex; flex-wrap: wrap; gap: 6px; align-items: center;
    padding: 8px 10px; margin: 0 0 14px 0;
    background: rgba(246,248,250,0.97); border: 1px solid #d0d7de; border-radius: 8px;
    backdrop-filter: blur(4px);
  }}
  .report-jump a {{
    font-size: 12px; text-decoration: none; color: #0969da;
    padding: 4px 8px; border: 1px solid #d0d7de; border-radius: 6px; background: #fff;
  }}
  .report-jump a:hover {{ background: #ddf4ff; }}
  .jump-count {{
    text-decoration: none; color: inherit; cursor: pointer;
    border-bottom: 1px dotted currentColor;
  }}
  .jump-count:hover {{ opacity: 0.85; }}
  tr.ad-nomatch-row:target, div.ad-full-line:target, details.form-detail:target {{
    outline: 2px solid #0969da; outline-offset: 2px;
    background: #ddf4ff !important;
  }}
  @media print {{
    .report-jump {{ display: none !important; }}
  }}
</style>
</head>
<body>
<div class="container">
  <h1>4473 / A&amp;D Compliance Audit Report</h1>
  <div class="meta">Generated {generated_at} &nbsp;|&nbsp; A&amp;D date range covered: {_esc(summary.ad_date_range)}
  &nbsp;|&nbsp; © PawnCo · Local compliance report — keep customer PDFs on this PC</div>
  <nav class="report-jump" aria-label="Jump to section">
    <span style="font-size:11px;color:#57606a;margin-right:4px;">Jump:</span>
    <a href="#find-filter-card">Find &amp; Filter</a>
    <a href="#debug-export-card">Save Debug JSON</a>
    <a href="#per-form-detail">Per-Form Detail</a>
    <a href="#ad-nomatch-section">No Matching 4473</a>
    <a href="#ad-nomatch-full-lines">Full A&amp;D Lines</a>
    <a href="#handwritten-section">Handwritten</a>
    <a href="#eligibility-purge">Eligibility / Purge</a>
    <a href="#audit-file-manifest">File Manifest</a>
  </nav>

"""

    summary_html = f"""  <div class="card" id="summary-card">
    <h2>Summary &nbsp;<span style="font-size:12px;font-weight:400;color:#888;">A&amp;D date range: {_esc(summary.ad_date_range)}</span></h2>
    <p style="font-size:12px;color:#666;margin:-6px 0 10px 0;">Click a count to jump to that section or filter Per-Form Detail.</p>
    <div class="three-col">
      <div class="col-block">
        <div class="col-header">A&amp;D Firearms</div>
        <div class="col-row"><span class="col-num">{summary.ad_firearms_disposed}</span><span class="col-label">Firearms Disposed</span></div>
        <div class="col-row"><span class="col-num">{summary.ad_disposed_via_4473}</span><span class="col-label">Disposed via 4473</span></div>
        <div class="col-row"><span class="col-num">{summary.ad_disposed_to_dealer}</span><span class="col-label">Disposed to Dealer</span></div>
        <div class="col-row"><a class="jump-count" href="#ad-nomatch-section"><span class="col-num actual">{summary.ad_no_matching_4473}</span></a><span class="col-label">No Matching 4473</span></div>
      </div>
      <div class="col-block">
        <div class="col-header">Forms</div>
        <div class="col-row"><a class="jump-count" href="#per-form-detail" data-filter-status="ACTUAL ERROR"><span class="col-num actual">{summary.forms_with_actual_errors}</span></a><span class="col-label">Forms with Errors</span></div>
        <div class="col-row"><a class="jump-count" href="#per-form-detail" data-filter-status="POTENTIAL ERROR"><span class="col-num potential">{summary.forms_with_potential_errors}</span></a><span class="col-label">Forms with Potential Errors</span></div>
        <div class="col-row"><a class="jump-count" href="#per-form-detail" data-filter-status="GOOD"><span class="col-num good">{summary.good_count}</span></a><span class="col-label">Good Forms</span></div>
        <div class="col-row"><span class="col-num">{summary.nfa_forms_count}</span><span class="col-label">4473s with NFA Item</span></div>
        <div class="col-row"><span class="col-num">{summary.form4_count}</span><span class="col-label">Form 4s</span></div>
        <div class="col-row"><span class="col-num actual">{nfa_variance}</span><span class="col-label">Form 4 Variances</span></div>
        <div class="col-row"><span class="col-num actual">{nfa_missing}</span><span class="col-label">Form 4 Missing</span></div>
      </div>
      <div class="col-block">
        <div class="col-header">Other</div>
        <div class="col-row"><a class="jump-count" href="#handwritten-section"><span class="col-num">{summary.total_handwritten_skipped}</span></a><span class="col-label">Handwritten Forms</span></div>
        <div class="col-row"><a class="jump-count" href="#per-form-detail" data-filter-status="NOT TRANSFERRED"><span class="col-num" style="color:#856404;">{summary.not_transferred_count}</span></a><span class="col-label">Not Transferred</span></div>
        <div class="col-row"><a class="jump-count" href="#per-form-detail" data-filter-status="OUTSIDE A&amp;D DATE RANGE"><span class="col-num">{len(summary.outside_ad_range_forms)}</span></a><span class="col-label">Outside A&amp;D Date Range</span></div>
        <div class="col-row"><span class="col-num">{summary.form3310_count}</span><span class="col-label">3310.4 / 3310.12 Reports</span></div>
      </div>
    </div>
    <div class="review-counter" id="review-counter">Review progress: loading...</div>
  </div>

  <div class="card" id="corrections-toolbar">
    <h2>Corrections &amp; Review Decisions</h2>
    <p style="font-size:13px;color:#555;">Print the top audit summary and consolidated findings with your saved review decisions and notes. The full detailed audit and file manifest are excluded.</p>
    <button type="button" onclick="printAuditCorrections()" style="background:#0969da;color:white;border:0;border-radius:6px;padding:10px 16px;font-weight:700;cursor:pointer;">🖨 Print Audit Summary &amp; Corrections</button>
    <span id="corrections-preview-count" style="font-size:12px;color:#555;margin-left:12px;"></span>
  </div>

  <div class="card" id="debug-export-card">
    <h2>Save Audit Debug Data (no customer info)</h2>
    <p style="font-size:13px;color:#555;margin-top:-6px;">
      Download a scrubbed JSON of this audit for mismatch debugging: firearm info,
      transaction #s, dates, statuses, finding codes, A&amp;D page/row, and unmatched
      rows. Buyer names, addresses, DOB, SSN, UPIN, and ID numbers are excluded.
      Share that file when something looks mis-matched.
    </p>
    <button type="button" onclick="downloadAuditDebugExport()"
      style="background:#1a7f37;color:white;border:0;border-radius:6px;padding:10px 16px;font-weight:700;cursor:pointer;">
      💾 Save Audit Debug JSON
    </button>
    <span style="font-size:12px;color:#57606a;margin-left:10px;">Also auto-saved next to this HTML report as <code>.debug.json</code></span>
  </div>

  <div class="card" id="find-filter-card">
    <h2>🔍 Find &amp; Filter</h2>
    <p style="font-size:13px;color:#666;margin:-6px 0 10px 0;">
      Search serial / transaction / filename, or filter Per-Form Detail by status and error type
      (address, name, UPIN, ID, date, etc.).
    </p>
    <input id="serial-search" type="text" placeholder="Search by serial #, transaction #, or filename…"
      style="width:100%;box-sizing:border-box;padding:8px 12px;font-size:14px;border:1px solid #ccc;border-radius:6px;margin-bottom:10px;">
    <div id="search-results" style="display:none;margin-bottom:12px;">
      <div id="search-matches"></div>
    </div>
    <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:flex-end;margin-bottom:10px;">
      <label style="font-size:12px;color:#555;">Status<br>
        <select id="filter-status" style="min-width:180px;padding:6px 8px;font-size:13px;border:1px solid #ccc;border-radius:6px;">
          <option value="">All statuses</option>
          <option value="ACTUAL ERROR">Actual Error</option>
          <option value="POTENTIAL ERROR">Potential Error</option>
          <option value="GOOD">Good</option>
          <option value="NOT TRANSFERRED">Not Transferred</option>
          <option value="OUTSIDE A&amp;D DATE RANGE">Outside A&amp;D Date Range</option>
          <option value="SKIPPED - HANDWRITTEN/UNREADABLE">Handwritten / Unreadable</option>
        </select>
      </label>
      <label style="font-size:12px;color:#555;">Error type<br>
        <select id="filter-code" style="min-width:220px;padding:6px 8px;font-size:13px;border:1px solid #ccc;border-radius:6px;">
          <option value="">All error types</option>
        </select>
      </label>
      <label style="font-size:12px;color:#555;">Keyword (upin, address, name…)<br>
        <input id="filter-keyword" type="text" placeholder="e.g. upin, address, name, id, date, ntn, cwp"
          style="min-width:260px;padding:6px 8px;font-size:13px;border:1px solid #ccc;border-radius:6px;">
      </label>
      <label style="font-size:12px;color:#555;">Sort Per-Form Detail<br>
        <select id="filter-sort" style="min-width:180px;padding:6px 8px;font-size:13px;border:1px solid #ccc;border-radius:6px;">
          <option value="severity">Severity (default)</option>
          <option value="date-asc">Date (oldest first)</option>
          <option value="date-desc">Date (newest first)</option>
          <option value="txn">Transaction #</option>
          <option value="errors">Most findings first</option>
          <option value="buyer">Buyer name</option>
        </select>
      </label>
      <button type="button" id="filter-clear" style="padding:7px 12px;font-size:12px;cursor:pointer;border:1px solid #bbb;border-radius:6px;background:#f6f8fa;">Clear filters</button>
    </div>
    <div id="error-type-chips" style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:8px;"></div>
    <div id="filter-count" style="font-size:12px;color:#555;">Showing all forms in Per-Form Detail.</div>
  </div>
"""

    # ---- NFA items transferred (Box 28 firearms) vs Form 4 attachments ----
    nfa_html = ""  # NFA data is now in the summary column, not a separate section
    nfa_recon_html = getattr(summary, "nfa_reconciliation_html", "") or ""
    if nfa_recon_html:
        html = html.replace('<a href="#handwritten-section">Handwritten</a>',
                            '<a href="#handwritten-section">Handwritten</a>\n    <a href="#nfa-reconciliation">NFA Reconciliation</a>', 1)

    mistakes_html = ""
    if mistake_rows:
        mistakes_html = """  <div class="card">
    <h2>Forms With Mistakes (by transaction #)</h2>
    <table>
      <tr><th>Transaction #</th><th>Date</th><th>Buyer</th><th>Actual Errors</th><th>Potential Errors</th><th>Total</th></tr>
"""
        for row in mistake_rows:
            txn = row.get("txn") or ""
            form_anchor = "form-" + re.sub(r"[^A-Za-z0-9._-]+", "-", str(txn)).strip("-")[:80]
            txn_cell = (
                f'<a href="#{_esc(form_anchor)}" class="jump-count" title="Jump to Per-Form Detail">'
                f'{_esc(txn)}</a>' if txn else _esc(txn)
            )
            mistakes_html += (
                f'      <tr><td>{txn_cell}</td><td>{_esc(row["date"])}</td><td>{_esc(row["buyer"])}</td>'
                f'<td class="actual">{row["actual"]}</td><td class="potential">{row["potential"]}</td>'
                f'<td><strong>{row["total"]}</strong></td></tr>\n'
            )
        mistakes_html += "    </table>\n  </div>\n"

    # ---- File manifest — accounts for every file selected ----
    from eligibility import reason_label
    superseded = getattr(summary, "superseded_versions", {}) or {}
    skipped    = getattr(summary, "non_4473_skipped", []) or []
    supporting = getattr(summary, "supporting_files", []) or []
    skip_reasons = getattr(summary, "skipped_reasons", {}) or {}
    estats = getattr(summary, "eligibility_stats", {}) or {}
    status_by_form = {id(f): r for f, r in zip(forms, results)}

    purged_n = int(estats.get("purged", len(skipped)) or 0)
    supporting_n = int(estats.get("supporting", len(supporting)) or 0)
    superseded_n = int(estats.get("superseded", sum(len(v) for v in superseded.values())) or 0)
    purge_card = (
        '<div class="card" id="eligibility-purge">'
        '<h2>Backup eligibility / purge</h2>'
        '<p style="font-size:12px;color:#555;margin:4px 0 10px 0;">'
        'Junk and non-4473 files are removed from primary audit totals. '
        'Correction/scan sheets stay available for linking. This does not change compliance flags.'
        '</p>'
        '<div class="col-row" style="gap:18px;flex-wrap:wrap;">'
        f'<div><span class="col-num">{purged_n}</span><span class="col-label">Purged (not eligible)</span></div>'
        f'<div><span class="col-num">{supporting_n}</span><span class="col-label">Supporting / correction</span></div>'
        f'<div><span class="col-num">{superseded_n}</span><span class="col-label">Superseded versions</span></div>'
        f'<div><span class="col-num">{int(estats.get("eligible_primary_4473", 0) or 0)}</span>'
        '<span class="col-label">Primary 4473 kept</span></div>'
        '</div></div>\n'
    )

    manifest_html = (
        '<div class="card" id="audit-file-manifest"><details open>'
        '<summary style="cursor:pointer;font-size:15px;font-weight:700;">'
        'Audit File Manifest — every file accounted for</summary>\n'
        '<p style="font-size:12px;color:#666;margin:6px 0 10px 0;">'
        'Every selected file and whether it was audited, linked, superseded, or purged.</p>\n'
        '<table><tr><th>File</th><th>Classification</th><th>Outcome</th></tr>\n'
    )

    # Processed 4473s
    for f in forms:
        result = status_by_form.get(id(f))
        status = getattr(result, "status", "") if result else ""
        if f.skipped_unreadable:
            outcome = '<span style="color:#856404;">Handwritten / unreadable — manual review</span>'
            cls = "4473 (scan)"
        else:
            status_color = {
                "GOOD": "#1a7f37",
                "ACTUAL ERROR": "#cf222e",
                "POTENTIAL ERROR": "#856404",
                "NOT TRANSFERRED": "#856404",
                "OUTSIDE A&D DATE RANGE": "#0969da",
            }.get(status, "#444")
            label = status or "Audited"
            outcome = f'<span style="color:{status_color};">Audited — {_esc(label)}</span>'
            cls = "4473"
        manifest_html += (
            f'<tr><td style="font-size:11px;">{_esc(f.source_filename or "unknown")}</td>'
            f'<td>{cls}</td><td>{outcome}</td></tr>\n'
        )

    # Supporting / correction sheets (kept for linking)
    for fname in supporting:
        reason = reason_label(skip_reasons.get(fname, "supporting_not_primary_4473"))
        manifest_html += (
            f'<tr><td style="font-size:11px;">{_esc(fname)}</td>'
            f'<td>Supporting</td>'
            f'<td><span style="color:#0969da;">{_esc(reason)}</span></td></tr>\n'
        )

    # Superseded versions
    for txn_id, files in superseded.items():
        for fname in files:
            manifest_html += (
                f'<tr><td style="font-size:11px;">{_esc(fname)}</td>'
                f'<td>4473 (older version)</td>'
                f'<td><span style="color:#888;">Superseded — replaced by later re-export of {_esc(txn_id)}</span></td></tr>\n'
            )

    # Purged / unrecognised files
    for fname in skipped:
        code = skip_reasons.get(fname, "not_4473_content")
        reason = reason_label(code)
        manifest_html += (
            f'<tr><td style="font-size:11px;">{_esc(fname)}</td>'
            f'<td>Purged</td>'
            f'<td><span style="color:#cf222e;">{_esc(reason)}</span></td></tr>\n'
        )

    manifest_html += '</table></details></div>\n'
    warnings_html = purge_card + manifest_html
    failed = getattr(summary, "failed_pdfs", [])
    if getattr(summary, "project_provisional", False):
        warnings_html = '<div class="card"><h2>Saved audit — provisional coverage</h2><p>Unmatched A&amp;D records may belong to batches not yet imported. Verify coverage before treating this report as final.</p></div>' + warnings_html
    if failed:
        warnings_html = '<div class="card"><h2>INCOMPLETE AUDIT — Failed / Unprocessed PDFs</h2><p>Retry in the saved audit. These files are not cleared.</p><ul>' + ''.join(f'<li>{_esc(p)} — {_esc(reason)}</li>' for p, reason in failed) + '</ul></div>' + warnings_html
    version_warnings = getattr(summary, "version_warnings", [])
    if version_warnings:
        warnings_html += '<div class="card"><h2>⚠ Transaction Version Review Required</h2><ul class="warn-list">'
        for warning in version_warnings:
            warnings_html += f'<li>{_esc(warning)}</li>'
        warnings_html += '</ul></div>'

    if summary.duplicate_ad_entries:
        warnings_html += '  <div class="card"><h2>⚠ Possible Duplicate A&amp;D Entries</h2><ul class="warn-list">'
        for item in summary.duplicate_ad_entries:
            warnings_html += f"<li>{_esc(item)}</li>"
        warnings_html += "</ul></div>\n"

    if summary.missing_4473_detail:
        def _parse_disp_date(d):
            try:
                from datetime import datetime
                return datetime.strptime(d["disposition_date"], "%m/%d/%Y")
            except Exception:
                from datetime import datetime
                return datetime.min
        sorted_detail = sorted(summary.missing_4473_detail, key=_parse_disp_date)
        total_no_match = len(sorted_detail)
        all_unmatched_serials = "\n".join(
            str(d.get("serial") or "").strip()
            for d in sorted_detail
            if str(d.get("serial") or "").strip()
        )
        warnings_html += '<div class="card" id="ad-nomatch-section"><h2>&#9888; A&amp;D Firearms With No Matching 4473</h2>'
        warnings_html += (f'<p style="font-size:13px;font-weight:700;color:#cf222e;margin-top:-6px;">'
                          f'{total_no_match} firearm(s) with no matching 4473</p>')
        warnings_html += ('<p style="font-size:12px;color:#666;margin:-8px 0 8px 0;">'
                          'Use Copy Serial to paste into Bravo search, or Open A&amp;D to jump to the page. '
                          'Dropdown marks review status. Same-day skipped scans are listed when available.</p>')
        warnings_html += (
            f'<div style="margin:0 0 10px 0;">{_copy_serial_button(all_unmatched_serials, "Copy All Unmatched Serials")}'
            f' <a href="#ad-nomatch-full-lines" style="margin-left:10px;font-size:12px;">Jump to full A&amp;D lines ↓</a></div>'
        )
        warnings_html += ('<table><tr><th>Serial # / Actions</th><th>A&amp;D Page</th><th>Row</th><th>Make</th><th>Model</th><th>Type</th>'
                          '<th>Caliber</th><th>Disposed</th><th>Disposed To</th><th>Disposed To Address</th><th>Unmatched reason</th><th>Status</th></tr>')
        for row_index, d in enumerate(sorted_detail):
            row_id = "ad__" + str(row_index) + "__" + _esc(d["serial"]).replace(" ", "_").replace("/", "_")
            anchor = f"ad-nomatch-{row_index}"
            page_num = d.get("source_page") or None
            try:
                page_num = int(page_num) if page_num not in (None, "", 0, "0") else None
            except (TypeError, ValueError):
                page_num = None
            open_ad = _open_file_button(ad_path, "Open A&D page", page=page_num) if ad_path else ""
            copy_bravo = _copy_serial_button(d.get("serial") or "", "Copy for Bravo")
            skipped = d.get("skipped_file_hints") or []
            skipped_html = ""
            if skipped:
                skipped_html = (
                    '<div style="font-size:11px;color:#9a6700;margin-top:4px;">'
                    'Same-day skipped scan(s): '
                    + _esc(", ".join(skipped))
                    + '</div>'
                )
            warnings_html += (
                f'<tr class="ad-nomatch-row" id="{anchor}" data-ad-row="{_esc(row_id)}" '
                f'data-serial="{_esc(d.get("serial") or "")}">'
                f'<td><span class="serial-mono">{_esc(d["serial"])}</span><br>'
                f'{copy_bravo} {_copy_serial_button(d.get("full_line") or d.get("serial") or "", "Copy Full Line")}'
                f'{(" " + open_ad) if open_ad else ""}'
                f' <a href="#ad-full-{row_index}" style="font-size:11px;margin-left:4px;" title="Full A&amp;D line">Full line</a>'
                f'{skipped_html}</td>'
                f'<td style="font-weight:700;font-size:14px;">{_esc(str(d.get("source_page") or "—"))}</td>'
                f'<td style="font-weight:700;font-size:14px;">{_esc(str(d.get("source_row") or "—"))}</td>'
                f'<td>{_esc(d["manufacturer"])}</td>'
                f'<td>{_esc(d["model"])}</td><td>{_esc(d["type"])}</td>'
                f'<td>{_esc(d["caliber"])}</td><td>{_esc(d["disposition_date"])}</td>'
                f'<td>{_esc(d["disposition_name"])}</td>'
                f'<td style="font-size:11px;">{_esc(d.get("disposition_address",""))}</td>'
                f'<td>{_esc(d.get("reason", "Unresolved"))}</td>'
                f'<td><select class="ad-verified-status" data-row-id="{_esc(row_id)}" '
                f'style="font-size:11px;padding:2px 4px;">'
                f'<option value="">Needs Review</option>'
                f'<option value="hw_verified">&#10003; Handwritten Form Verified</option>'
                f'<option value="correction">&#9888; Correction Needed</option>'
                f'<option value="dealer">&#8599; Dealer Transfer</option>'
                f'<option value="no_form">&#9888; No Form Found</option>'
                f'</select></td></tr>\n'
            )
        warnings_html += (f'</table>'
                          f'<p class="ad-resolved-counter" id="ad-resolved-counter" '
                          f'style="font-size:12px;color:#444;margin-top:8px;">'
                          f'Resolved: loading...</p>'
                          f'</div>\n')

        # Full A&D line lookup — acquisition + disposition + page/row so the
        # operator can find the exact gun-book entry without guessing.
        warnings_html += (
            '<div class="card" id="ad-nomatch-full-lines">'
            '<h2>Full A&amp;D Lines — No Matching 4473</h2>'
            '<p style="font-size:12px;color:#666;margin-top:-6px;">'
            'Complete acquisition and disposition text for each unmatched A&amp;D row. '
            'Use page/row to open the A&amp;D book to the exact line.</p>'
        )
        for row_index, d in enumerate(sorted_detail):
            full_line = d.get("full_line") or (
                f"Acq {d.get('receipt_date') or '—'} | From: {d.get('receipt_source') or '—'} || "
                f"{d.get('manufacturer') or '—'} | {d.get('model') or '—'} | SN {d.get('serial') or '—'} | "
                f"{d.get('type') or '—'} | {d.get('caliber') or '—'} || "
                f"Disp {d.get('disposition_date') or '—'} | To: {d.get('disposition_name') or '—'} | "
                f"{d.get('disposition_address') or '—'} || "
                f"A&D p.{d.get('source_page') or '?'} row {d.get('source_row') or '?'}"
            )
            page_num = d.get("source_page") or None
            try:
                page_num = int(page_num) if page_num not in (None, "", 0, "0") else None
            except (TypeError, ValueError):
                page_num = None
            open_btn = _open_file_button(ad_path, "Open A&D to this page", page=page_num) if ad_path else ""
            copy_btn = _copy_serial_button(full_line, "Copy Full Line")
            warnings_html += (
                f'<div class="ad-full-line" id="ad-full-{row_index}" '
                f'style="border:1px solid #d0d7de;border-radius:6px;padding:10px 12px;'
                f'margin:8px 0;background:#f6f8fa;">'
                f'<div style="font-size:12px;color:#57606a;margin-bottom:4px;">'
                f'<strong>A&amp;D page {_esc(str(d.get("source_page") or "?"))}'
                f' · row {_esc(str(d.get("source_row") or "?"))}</strong>'
                f' &nbsp; SN <span class="serial-mono">{_esc(d.get("serial") or "")}</span>'
                f'{(" &nbsp; " + open_btn) if open_btn else ""}'
                f'{(" &nbsp; " + copy_btn) if copy_btn else ""}'
                f' &nbsp; <a href="#ad-nomatch-{row_index}" style="font-size:11px;">↑ table row</a>'
                f'</div>'
                f'<div style="font-family:Consolas,Menlo,monospace;font-size:12px;'
                f'white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.45;">'
                f'{_esc(full_line)}</div>'
                f'<div style="font-size:11px;color:#666;margin-top:6px;">'
                f'Acquired: {_esc(d.get("receipt_date") or "—")} from {_esc(d.get("receipt_source") or "—")}<br>'
                f'Disposed: {_esc(d.get("disposition_date") or "—")} to {_esc(d.get("disposition_name") or "—")} '
                f'({_esc(d.get("disposition_address") or "—")})<br>'
                f'Firearm: {_esc(d.get("manufacturer") or "—")} / {_esc(d.get("model") or "—")} / '
                f'{_esc(d.get("type") or "—")} / {_esc(d.get("caliber") or "—")}<br>'
                f'Reason: {_esc(d.get("reason") or "Unresolved")}'
                f'</div></div>\n'
            )
        warnings_html += "</div>\n"

    if summary.extra_4473_no_ad_match:
        warnings_html += '  <div class="card"><h2>&#9888; 4473 Forms With No Matching A&amp;D Record</h2><ul class="warn-list">'
        for item in summary.extra_4473_no_ad_match:
            warnings_html += f"<li>{_esc(item)}</li>"
        warnings_html += "</ul></div>\n"

    if summary.outside_ad_range_forms:
        warnings_html += (
            '  <div class="card"><h2>&#128197; 4473s Outside A&amp;D Book Date Range</h2>'
            '<p style="font-size:13px; color:#666; margin-top:-6px;">These transactions\'s own dates fall '
            'outside the period this A&amp;D book export covers, so they were never going to have a '
            'matching A&amp;D entry here. Not treated as errors -- audit them against the correct A&amp;D '
            'export covering their actual date.</p><ul class="warn-list">'
        )
        for item in summary.outside_ad_range_forms:
            warnings_html += f"<li>{_esc(item)}</li>"
        warnings_html += "</ul></div>\n"

    if summary.duplicate_ntn_numbers:
        warnings_html += (
            '  <div class="card"><h2>&#9888; NTN (Box 27.b) Used on Multiple Forms</h2>'
            '<p style="font-size:13px; color:#666; margin-top:-6px;">A NICS/State transaction number should '
            'be tied to exactly one 4473. Verify whether this is a data-entry error or a legitimate '
            'corrected re-export.</p><ul class="warn-list">'
        )
        for item in summary.duplicate_ntn_numbers:
            warnings_html += f"<li>{_esc(item)}</li>"
        warnings_html += "</ul></div>\n"

    if getattr(summary, "unmatched_form4s", []):
        warnings_html += '  <div class="card"><h2>&#9888; Form 4s With No Matching 4473</h2>'
        warnings_html += ('<p style="font-size:12px;color:#666;margin-top:-6px;">'
                          'These NFA Form 4 attachments have a serial number not found on any 4473 in this batch.</p>')
        warnings_html += '<table><tr><th>Serial #</th><th>Make</th><th>Model</th><th>Caliber</th><th>Transferee</th><th>ATF Control #</th><th></th></tr>'
        for f4 in summary.unmatched_form4s:
            btn = _open_file_button(f4.get("source_path", ""), "&#128196; Open Form 4")
            warnings_html += (
                f'<tr><td style="font-family:monospace;">{_esc(f4["serial"])}</td>'
                f'<td>{_esc(f4["manufacturer"])}</td><td>{_esc(f4["model"])}</td>'
                f'<td>{_esc(f4["caliber"])}</td><td>{_esc(f4["transferee"])}</td>'
                f'<td>{_esc(f4["atf_control"])}</td><td>{btn}</td></tr>\n'
            )
        warnings_html += '</table></div>\n'

    if summary.handwritten_files:
        warnings_html += '  <div class="card"><h2>Handwritten / Unreadable Forms (Manual Review Required)</h2><ul class="warn-list">'
        paths = getattr(summary, "handwritten_paths", [])
        for i, item in enumerate(summary.handwritten_files):
            path = paths[i] if i < len(paths) else ""
            btn  = _open_file_button(path, "&#128196; Open") if path else ""
            warnings_html += f"<li>{_esc(item)} &nbsp; {btn}</li>"
        warnings_html += "</ul></div>\n"

    # Per-form detail: sorted by severity, then date, then transaction number
    status_sort_order = {
        "ACTUAL ERROR": 0, "POTENTIAL ERROR": 1, "GOOD": 2,
        "NOT TRANSFERRED": 3, "OUTSIDE A&D DATE RANGE": 4,
        "SKIPPED - HANDWRITTEN/UNREADABLE": 5,
    }

    def _sort_key(pair):
        form, result = pair
        status_rank = status_sort_order.get(result.status, 99)
        # For ACTUAL ERROR forms, sort those with NO related handwritten
        # version before those that do have one — the latter might already
        # be explained by the handwritten form and need less urgent attention.
        has_related_hw = 0
        if result.status == "ACTUAL ERROR":
            txn = result.transaction_number or form.source_filename or ""
            has_related_hw = 1 if _find_related_skipped_files(txn, skipped_filenames) else 0
        date_str = form.box36_date_transferred or form.box23_certification_date or ""
        try:
            from datetime import datetime
            date_val = datetime.strptime(date_str, "%m/%d/%Y")
        except Exception:
            from datetime import datetime
            date_val = datetime.min
        txn = result.transaction_number or form.source_filename or ""
        return (status_rank, has_related_hw, date_val, txn)

    paired = list(zip(forms, results))
    paired.sort(key=_sort_key)


    # Split into regular auditable forms and handwritten/skipped forms
    regular_pairs    = [(f, r) for f, r in paired if r.status != "SKIPPED - HANDWRITTEN/UNREADABLE"]
    handwritten_pairs = [(f, r) for f, r in paired if r.status == "SKIPPED - HANDWRITTEN/UNREADABLE"]

    def _render_form_entry(form, result) -> str:
        """Render one <details> entry for a single form."""
        out = ""
        badge_class = {
            "GOOD": "badge-good", "POTENTIAL ERROR": "badge-potential",
            "ACTUAL ERROR": "badge-actual", "SKIPPED - HANDWRITTEN/UNREADABLE": "badge-skipped",
            "OUTSIDE A&D DATE RANGE": "badge-outside-range",
            "NOT TRANSFERRED": "badge-not-transferred",
        }.get(result.status, "badge-skipped")
        label     = result.transaction_number or form.source_filename
        form_date = form.box36_date_transferred or form.box23_certification_date or ""
        date_html = f' &nbsp; <span style="color:#888; font-size:12px;">{_esc(form_date)}</span>' if form_date else ""
        open_attr = " open" if result.status == "ACTUAL ERROR" else ""
        codes = []
        code_blob_parts = []
        for f in (result.findings or []):
            if getattr(f, "severity", "") == "info":
                continue
            code = (getattr(f, "code", "") or "").strip()
            if code:
                codes.append(code)
                code_blob_parts.append(code.replace("_", " "))
            msg = (getattr(f, "message", "") or "")
            # Keep keyword search useful without relying on raw PII matching:
            # include rule code + box refs + common category words from messages.
            box = (getattr(f, "box_reference", "") or "")
            code_blob_parts.append(box)
            for token in ("address", "name", "upin", "id", "date", "ntn", "nics",
                          "serial", "firearm", "cwp", "permit", "passport", "citizenship",
                          "county", "city", "state", "zip", "dob", "birth", "signature",
                          "seller", "buyer", "disposition", "mismatch", "missing"):
                if token in msg.lower() or token in code.lower():
                    code_blob_parts.append(token)
        uniq_codes = list(dict.fromkeys(codes))
        codes_attr = ",".join(uniq_codes)
        blob = " ".join(code_blob_parts).lower()
        buyer = f"{getattr(form, 'last_name', '')} {getattr(form, 'first_name', '')}".strip()
        # Sortable date as YYYYMMDD when parseable
        date_key = ""
        try:
            from datetime import datetime as _dt
            date_key = _dt.strptime(form_date, "%m/%d/%Y").strftime("%Y%m%d") if form_date else ""
        except Exception:
            date_key = ""
        status_rank = status_sort_order.get(result.status, 99)
        err_count = sum(1 for f in (result.findings or []) if getattr(f, "severity", "") != "info")
        # Stable anchor for jump links (search / mistake table / summary).
        anchor_src = (result.transaction_number or form.source_filename or f"form-{id(form)}")
        form_anchor = "form-" + re.sub(r"[^A-Za-z0-9._-]+", "-", str(anchor_src)).strip("-")[:80]
        out += (
            f'    <details class="form-detail" id="{_esc(form_anchor)}"{open_attr}'
            f' data-status="{_esc(result.status)}"'
            f' data-codes="{_esc(codes_attr)}"'
            f' data-blob="{_esc(blob)}"'
            f' data-date="{_esc(date_key)}"'
            f' data-txn="{_esc(label or "")}"'
            f' data-buyer="{_esc(buyer)}"'
            f' data-errors="{err_count}"'
            f' data-rank="{status_rank}">\n'
        )
        out += f'      <summary>{_esc(label)}{date_html} &nbsp; <span class="badge {badge_class}">{_esc(result.status)}</span></summary>\n'
        buttons = _open_file_button(form.source_path, "📄 Open 4473 PDF")
        if result.status == "SKIPPED - HANDWRITTEN/UNREADABLE":
            serial_values = list(dict.fromkeys(
                fl.serial_number.strip() for fl in form.firearms
                if getattr(fl, "serial_number", "").strip()
            ))
            if serial_values:
                buttons += ' &nbsp; '.join(
                    f'<span style="display:inline-block;margin:3px 6px 3px 0;">'
                    f'{_esc(serial)} {_copy_serial_button(serial)}</span>'
                    for serial in serial_values
                )
            else:
                buttons += ('<span style="font-size:11px;color:#856404;">'
                            'No reliable serial extracted — verify from original PDF or A&amp;D record</span>')
        # Open A&D to the exact page where the matched entry lives
        ad_page = getattr(result, "matched_ad_page", None)
        buttons += _open_file_button(ad_path, "📘 Open A&D Book", page=ad_page)
        if result.matched_form4:
            buttons += _open_file_button(result.matched_form4.source_path, "🔫 Open NFA Form 4")
        # View all files / attachments for this transaction (handwritten scans, Form 4, etc.)
        txn_for_files = result.transaction_number or ""
        related_all = _files_for_txn(txn_for_files, path_by_filename)
        if related_all:
            file_id = "txnfiles-" + re.sub(r"[^A-Za-z0-9._-]+", "-", str(txn_for_files) or form.source_filename)[:60]
            buttons += (
                f'<button type="button" onclick="var el=document.getElementById(\'{_esc(file_id)}\');'
                f'if(el)el.style.display=el.style.display===\'none\'?\'block\':\'none\';" '
                f'style="margin:4px 6px 0 0;padding:4px 10px;cursor:pointer;font-size:12px;'
                f'background:#f6f8fa;border:1px solid #d0d7de;border-radius:5px;font-weight:600;">'
                f'📎 View all files ({len(related_all)})</button>'
            )
        # Missing Form 4 → copy placeholder NFA email (exact wording later)
        missing_nfa = [
            f for f in result.findings
            if f.code in ("nfa_form4_missing", "nfa_form4_required")
        ]
        if missing_nfa:
            try:
                from nfa_email import missing_form4_email_text
                for fl in form.firearms:
                    email_body = missing_form4_email_text(
                        serial=getattr(fl, "serial_number", "") or "",
                        make=getattr(fl, "manufacturer", "") or "",
                        model=getattr(fl, "model", "") or "",
                        ffl_number=store_settings.get("ffl_number", ""),
                        ein_number=store_settings.get("ein_number", ""),
                        store_name=store_settings.get("store_name", ""),
                        txn=result.transaction_number or "",
                    )
                    buttons += _copy_text_button(
                        email_body,
                        f"✉ Copy NFA email (serial {fl.serial_number or '?'})",
                    )
            except Exception:
                pass
        if buttons:
            out += f'      <div style="margin: 4px 0 10px 0;">{buttons}</div>\n'
        if related_all:
            out += (
                f'      <div id="{_esc(file_id)}" style="display:none;margin:0 0 10px 0;'
                f'padding:8px 12px;background:#f6f8fa;border:1px solid #d0d7de;border-radius:6px;">'
                f'<div style="font-size:12px;font-weight:600;color:#57606a;margin-bottom:6px;">'
                f'All files associated with transaction {_esc(txn_for_files)}</div>'
            )
            for name, path in related_all:
                out += (
                    f'<div style="font-size:12px;margin:3px 0;">'
                    f'{_esc(name)} '
                    + (_open_file_button(path, "Open") if path else "")
                    + '</div>'
                )
            out += '</div>\n'
        if result.findings:
            for idx, f in enumerate(result.findings):
                finding_id = f"{result.transaction_number or form.source_filename}__{idx}__{f.code}"
                box_prefix = f"[Box {_esc(f.box_reference)}] " if f.box_reference else ""
                if f.severity == "info":
                    out += (
                        f'      <div class="finding info">'
                        f'<span class="finding-text">{box_prefix}{_esc(f.message)}</span>'
                        f'</div>\n'
                    )
                else:
                    out += (
                        f'      <div class="finding {f.severity}" data-finding-id="{_esc(finding_id)}">'
                        f'<span class="finding-text">{box_prefix}{_esc(f.message)}</span>'
                        f'<select class="review-status" data-id="{_esc(finding_id)}">'
                        f'<option value="unreviewed">Needs Review</option>'
                        f'<option value="good">✓ Good — No Action Needed</option>'
                        f'<option value="correction">⚠ Correction Needed</option>'
                        f'<option value="corrected">✓ Corrected</option>'
                        f'</select>'
                        f'<div style="margin:5px 0 7px 0;"><textarea class="finding-note" data-id="{_esc(finding_id)}" '
                        f'placeholder="Audit note (saved locally in this browser)..." '
                        f'style="width:96%;min-height:38px;padding:5px;font-size:12px;'
                        f'border:1px solid #ccc;border-radius:4px;"></textarea></div>'
                        f'<button class="flag-rule-btn" data-id="{_esc(finding_id)}" '
                        f'data-code="{_esc(f.code)}" '
                        f'data-box="{_esc(f.box_reference or "")}" '
                        f'data-txn="{_esc(result.transaction_number or "")}" '
                        f'title="Flag this rule as firing incorrectly — saves a note you can send to get the rule fixed" '
                        f'style="margin-left:8px;font-size:11px;padding:2px 8px;cursor:pointer;'
                        f'background:#fff8c5;border:1px solid #d4a017;border-radius:4px;color:#6e4f00;">'
                        f'🚩 Report Incorrect Rule</button>'
                        f'<div class="rule-flag-area" id="flag-{_esc(finding_id)}" style="display:none;margin-top:6px;">'
                        f'<textarea class="rule-flag-note" data-id="{_esc(finding_id)}" '
                        f'placeholder="Describe why this rule fired incorrectly (e.g. Box 31 was signed, Section D complete)..." '
                        f'style="width:96%;height:60px;font-size:12px;padding:6px;border:1px solid #d4a017;'
                        f'border-radius:4px;resize:vertical;"></textarea>'
                        f'<button onclick="saveFlagNote(\'{_esc(finding_id)}\', \'{_esc(f.code)}\', \'{_esc(result.transaction_number or "")}\', \'{_esc(f.box_reference or "")}\', this)" '
                        f'style="margin-top:4px;font-size:11px;padding:3px 10px;cursor:pointer;'
                        f'background:#6e4f00;color:white;border:none;border-radius:4px;">Save Flag</button>'
                        f'</div>'
                        f'</div>\n'
                    )
        else:
            out += '      <div class="finding">No issues found.</div>\n'
        if result.status in ("ACTUAL ERROR", "POTENTIAL ERROR"):
            related = _find_related_skipped_files(result.transaction_number, skipped_filenames)
            for rel_file in related:
                rel_path   = path_by_filename.get(rel_file, "")
                rel_button = _open_file_button(rel_path, "📄 Open this file")
                out += (
                    f'      <div class="finding" style="border-left-color:#0969da; background:#ddf4ff; '
                    f'padding:8px 12px; margin-top:8px;">'
                    f'📎 Note: <strong>{_esc(rel_file)}</strong> (handwritten/scanned, skipped from automated '
                    f'audit) shares this transaction number. This error may already be corrected on that '
                    f'version -- check it manually before treating this as confirmed.'
                    + (f'<div style="margin-top:6px;">{rel_button}</div>' if rel_button else '')
                    + '</div>\n'
                )
        out += "    </details>\n"
        return out

    # GOOD forms can still contain corrections that automated rules missed.
    # Detection is intentionally conservative; manual review determines errors.
    good_attachment_rows = []
    for form, result in regular_pairs:
        if result.status != "GOOD":
            continue
        evidence = (attachment_reader or _attachment_evidence)(getattr(form, "source_path", ""))
        if evidence:
            good_attachment_rows.append((form, result, evidence))
    good_attachments_html = (
        '<div class="card" id="good-attachments"><h2>No Errors — Forms With Attachments '
        f'({len(good_attachment_rows)})</h2>'
        '<p style="font-size:12px;color:#666">These forms passed automated checks but have '
        'possible supporting or correction pages. Review them for mistakes the audit missed. '
        'Detection is conservative and may miss scanned or unlabeled attachments.</p>'
    )
    for form, result, evidence in good_attachment_rows:
        txn = result.transaction_number or form.source_filename
        key = _esc("good_attachment__" + str(txn) + "__" + str(form.source_filename))
        good_attachments_html += (
            f'<details style="margin:8px 0;padding:9px;border:1px solid #ddd;border-radius:5px">'
            f'<summary>{_esc(txn)} — {_esc(form.source_filename)} '
            f'({len(evidence)} possible attachment(s))</summary>'
            + _open_file_button(form.source_path, "Open 4473 and attachments")
            + '<ul>' + ''.join(f'<li>{_esc(desc)}' +
                (_open_file_button(form.source_path, "Open page", page=page) if page else '')
                + '</li>' for page, desc in evidence) + '</ul>'
            + f'<select class="attachment-review" data-id="{key}">'
              '<option value="unreviewed">Needs Review</option>'
              '<option value="good">Good — No Action Needed</option>'
              '<option value="correction">Correction Needed</option>'
              '<option value="corrected">Corrected</option>'
              '<option value="missed">Missed Error — Improve Audit Rule</option>'
              '</select>'
            + f'<textarea class="attachment-note" data-id="{key}" '
              'placeholder="What did the employee catch that the program missed?" '
              'style="display:block;width:96%;min-height:55px;margin-top:8px"></textarea>'
              '</details>'
        )
    good_attachments_html += '</div>\n'

    # ---- Main Per-Form Detail (non-handwritten only) ----
    detail_html = (
        '  <div class="card" id="per-form-detail"><h2>Per-Form Detail'
        ' &nbsp; <button onclick="expandErrors()" style="font-size:12px;padding:3px 10px;margin-right:6px;cursor:pointer;">'
        '▼ Expand Errors &amp; Potential</button>'
        '<button onclick="collapseAll()" style="font-size:12px;padding:3px 10px;cursor:pointer;">'
        '▲ Collapse All</button>'
        '<button onclick="exportRuleFlags()" title="Download flagged incorrect rules as JSON — upload here to get rules fixed" '
        'style="font-size:11px;padding:3px 10px;margin-left:14px;cursor:pointer;float:right;'
        'background:#fff8c5;border:1px solid #d4a017;border-radius:4px;color:#6e4f00;">'
        '🚩 Export Incorrect Rule Flags</button></h2>\n'
    )
    for form, result in regular_pairs:
        detail_html += _render_form_entry(form, result)
    detail_html += "  </div>\n"

    # ---- Handwritten / Unreadable Forms — compact collapsed section ----
    hw_html = ""
    if handwritten_pairs:
        count = len(handwritten_pairs)
        hw_html = (
            f'  <div style="margin:8px 0;padding:0;border:1px solid #e0e0e0;'
            f'border-radius:6px;background:#fafafa;">'
            f'<details id="handwritten-section">'
            f'<summary style="cursor:pointer;font-size:13px;font-weight:600;'
            f'padding:8px 14px;color:#555;list-style:none;display:flex;'
            f'align-items:center;gap:8px;">'
            f'✍ <span>Handwritten / Unreadable Forms</span>'
            f'<span style="font-size:11px;font-weight:400;color:#999;'
            f'background:#eee;padding:1px 7px;border-radius:8px;">{count}</span>'
            f'<span style="font-size:11px;font-weight:400;color:#aaa;margin-left:auto;">'
            f'manual review required — click to expand</span>'
            f'</summary>\n'
            f'<div style="padding:6px 14px 10px;font-size:12px;color:#666;'
            f'border-top:1px solid #e8e8e8;">'
            f'These files have no machine-readable text layer and must be reviewed '
            f'manually against the A&amp;D book.</div>\n'
        )
        for form, result in handwritten_pairs:
            hw_html += _render_form_entry(form, result)
        hw_html += "</details></div>\n"

    # Requested order: Summary, then Per-Form Detail right under it, then
    # everything else (NFA section, mistake tally, all the warning cards).
    # ---- 3310.4 Required section ----
    req_3310_html = ""
    if getattr(summary, "forms_requiring_3310", []):
        missing = [f for f in summary.forms_requiring_3310 if not f.get("has_3310")]
        found   = [f for f in summary.forms_requiring_3310 if f.get("has_3310")]

        def _render_3310_flag(flag):
            has_3310 = flag.get("has_3310")
            if has_3310 is True:
                badge = '✓ 3310.4 Found'
                bg, fg = "#dafbe1", "#1a7f37"
            elif has_3310 is False:
                badge = '✗ 3310.4 Missing'
                bg, fg = "#ffebe9", "#cf222e"
            else:
                badge = '⚠ Not Checked'
                bg, fg = "#fff8c5", "#9a6700"
            badge_html = f'<span style="background:{bg};color:{fg};padding:2px 8px;border-radius:10px;font-size:11px;font-weight:700;">{badge}</span>'
            open_3310  = _open_file_button(flag.get("form3310_path", ""), "📋 Open 3310.4")
            txn_parts  = []
            for t in flag["transactions"]:
                serials  = ", ".join(t["serials"]) if t["serials"] else "no serial"
                open_btn = _open_file_button(t.get("source_path", ""), "📄 Open 4473")
                txn_parts.append(
                    f'{_esc(t["txn"])} ({t["date"].strftime("%m/%d/%Y")}) — {_esc(serials)}'
                    + (f' {open_btn}' if open_btn else '')
                )
            return (
                f'<div style="background:{bg};border:1px solid;border-color:{fg}33;border-radius:6px;'
                f'padding:10px 14px;margin-bottom:8px;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;">'
                f'<strong>{_esc(flag["buyer"])}</strong>'
                f'<span>{badge_html} {open_3310}</span></div>'
                f'<div style="font-size:13px;margin-top:4px;">'
                f'{flag["total_handguns"]} handgun(s) &nbsp;|&nbsp; '
                f'{_esc(flag["date_from"])} – {_esc(flag["date_to"])} &nbsp;|&nbsp; '
                f'{flag["business_days"]} business day(s)</div>'
                f'<div style="font-size:11px;color:#555;margin-top:6px;">'
                + '<br>'.join(txn_parts) + '</div></div>\n'
            )

        if missing:
            # There are missing 3310s — show the full section with missing first
            req_3310_html = (
                '  <div class="card" style="border-left:4px solid #cf222e;">'
                '<h2 style="color:#cf222e;">⚠ ATF Form 3310.4 — Multiple Handgun Sales</h2>'
                '<p style="font-size:13px;color:#666;margin-top:-6px;">'
                'Buyer(s) with 2+ handguns within 5 consecutive business days '
                '(Sundays and pawn redemptions excluded). '
                'A Form 3310.4 must be filed by close of business on the date of sale.</p>'
            )
            for flag in missing:
                req_3310_html += _render_3310_flag(flag)
            if found:
                req_3310_html += (
                    f'<details style="margin-top:8px;">'
                    f'<summary style="cursor:pointer;font-size:12px;color:#1a7f37;font-weight:600;">'
                    f'✓ {len(found)} confirmed — click to view</summary>\n'
                )
                for flag in found:
                    req_3310_html += _render_3310_flag(flag)
                req_3310_html += '</details>\n'
            req_3310_html += '  </div>\n'
        else:
            # ALL 3310s accounted for — minimize to a single compact green line
            total = len(found)
            buyers = ", ".join(_esc(f["buyer"]) for f in found[:3])
            if len(found) > 3:
                buyers += f" +{len(found)-3} more"
            req_3310_html = (
                f'<details style="margin:6px 0;">'
                f'<summary style="cursor:pointer;list-style:none;display:flex;align-items:center;'
                f'gap:8px;padding:7px 14px;background:#dafbe1;border:1px solid #a8f0c0;'
                f'border-radius:6px;font-size:12px;font-weight:600;color:#1a7f37;">'
                f'✓ ATF Form 3310.4 — All {total} multiple-sale report(s) confirmed'
                f'<span style="font-size:11px;font-weight:400;color:#4c9a60;margin-left:4px;">'
                f'({buyers}) — click to review</span></summary>\n'
                f'<div style="padding:8px 14px 4px;border:1px solid #a8f0c0;border-top:none;'
                f'border-radius:0 0 6px 6px;background:#f0fff4;">\n'
            )
            for flag in found:
                req_3310_html += _render_3310_flag(flag)
            req_3310_html += '</div></details>\n'

    # ---- 3310.12 Required section (border states AZ/CA/NM/TX only) ----
    req_3310_12_html = ""
    flags_12 = getattr(summary, "forms_requiring_3310_12", []) or []
    if flags_12:
        req_3310_12_html = (
            '  <div class="card" style="border-left:4px solid #9a6700;">'
            '<h2 style="color:#9a6700;">ATF Form 3310.12 — Multiple Sale of Certain Rifles</h2>'
            '<p style="font-size:13px;color:#666;margin-top:-6px;">'
            'Only FFLs in border states <strong>AZ, CA, NM, TX</strong> must file 3310.12 '
            '(2+ qualifying rifles in 5 business days). Other states: this section is empty.</p>'
        )
        for flag in flags_12:
            txn_parts = []
            for t in flag.get("transactions") or []:
                serials = ", ".join(t.get("serials") or []) or "no serial"
                open_btn = _open_file_button(t.get("source_path", ""), "📄 Open 4473")
                txn_parts.append(
                    f'{_esc(t.get("txn", ""))} ({t.get("date").strftime("%m/%d/%Y") if hasattr(t.get("date"), "strftime") else _esc(str(t.get("date", "")))}) '
                    f'— {_esc(serials)}' + (f' {open_btn}' if open_btn else '')
                )
            req_3310_12_html += (
                f'<div style="background:#fff8c5;border:1px solid #d4a01733;border-radius:6px;'
                f'padding:10px 14px;margin-bottom:8px;">'
                f'<strong>{_esc(flag.get("buyer", ""))}</strong> — '
                f'{flag.get("total_rifles", 0)} rifle(s) &nbsp;|&nbsp; '
                f'{_esc(flag.get("date_from", ""))} – {_esc(flag.get("date_to", ""))}'
                f'<div style="font-size:11px;color:#555;margin-top:6px;">'
                + '<br>'.join(txn_parts) + '</div></div>\n'
            )
        req_3310_12_html += '  </div>\n'

    html += summary_html
    html += nfa_recon_html
    html += good_attachments_html
    html += detail_html
    html += hw_html
    html += req_3310_html
    html += req_3310_12_html
    html += nfa_html
    html += mistakes_html
    html += warnings_html

    # ---- Physical Serial Verification section (Single mode only) ----
    if verification_results:
        all_match  = all(v["match"] for v in verification_results)
        status_color = "#1a7f37" if all_match else "#cf222e"
        status_text  = "All Items Verified — No Issues" if all_match else "⚠ Verification Issue Detected"
        v_html = f'''  <div class="card" id="verification-section">
    <h2>🔍 Physical Verification
      <button onclick="printVerification()" style="float:right;font-size:12px;padding:4px 14px;
        background:#0969da;color:white;border:none;border-radius:5px;cursor:pointer;">
        🖨 Print Verification Sheet
      </button>
    </h2>
    <p style="font-size:13px;color:{status_color};font-weight:700;margin-top:-4px;">{_esc(status_text)}</p>
    <table>
      <tr>
        <th>Type</th><th>Transaction</th><th>Date</th><th>Description</th>
        <th>Value Entered</th><th>Result</th><th>Employee</th><th>Timestamp</th><th>Attempts</th>
      </tr>\n'''
        for v in verification_results:
            mc  = "good" if v["match"] else "actual"
            vtype = v.get("type", "serial")
            if vtype == "nics_check":
                type_label  = "NICS Check"
                result_text = ("✓ PROCEED — verified" if v["match"] else
                               f"✗ {v.get('nics_status','ISSUE').upper()}")
                value_shown = v.get("nics_status", "") + (" | " + v.get("nics_created","") if v.get("nics_created") else "")
            elif vtype == "cwp":
                type_label = "CWP / Permit"
                if v["match"]:
                    result_text = "✓ VALID"
                elif v.get("expired"):
                    result_text = "✗ EXPIRED"
                elif not v.get("date_matches_form", True):
                    result_text = f"✗ DATE MISMATCH (form: {v.get('expiration_on_form','')})"
                else:
                    result_text = "✗ FAILED"
            elif vtype == "form4_verify":
                type_label = "Form 4 Serial"
                if v.get("auto_verified"):
                    result_text = "✓ AUTO-VERIFIED (readable PDF)"
                elif v["match"]:
                    result_text = "✓ MATCH"
                else:
                    result_text = "✗ MISMATCH"
            elif vtype == "alien_doc":
                type_label = "Alien Doc"
                if v.get("not_eligible"):
                    result_text = "✗ NOT ELIGIBLE — Not a Permanent Resident Card"
                elif v["match"]:
                    result_text = "✓ VALID — Permanent Resident"
                elif v.get("expired"):
                    result_text = "✗ EXPIRED"
                elif not v.get("date_matches_form", True):
                    result_text = f"✗ DATE MISMATCH (form: {v.get('expiration_on_form','')})" 
                else:
                    result_text = "✗ FAILED"
            else:
                type_label  = "Serial #"
                result_text = ("✓ MATCH" if v["match"] else "✗ NO MATCH")
            value_shown = v.get("expiration_entered") or v.get("serial_entered", "")
            v_html += (
                f'      <tr>'
                f'<td style="font-size:11px;color:#666;">{_esc(type_label)}</td>'
                f'<td>{_esc(v["txn"])}</td>'
                f'<td>{_esc(v["date"])}</td>'
                f'<td style="font-size:12px;">{_esc(v["firearm_desc"])}</td>'
                f'<td style="font-family:monospace;">{_esc(value_shown)}</td>'
                f'<td class="{mc}" style="font-weight:700;">{_esc(result_text)}</td>'
                f'<td style="text-align:center;">{_esc(v["employee"])}</td>'
                f'<td style="font-size:11px;">{_esc(v["timestamp"])}</td>'
                f'<td style="text-align:center;">{v["attempts"]}</td>'
                f'</tr>\n'
            )
        v_html += "    </table>\n  </div>\n"
        html += v_html

    # Build serial search index
    import json as _json
    search_index = []
    for form, result in zip(forms, results):
        # Add one entry per firearm serial
        for fl in getattr(form, "firearms", []):
            if fl.serial_number:
                search_index.append({
                    "serial":    fl.serial_number,
                    "txn":       result.transaction_number or form.source_filename,
                    "filename":  form.source_filename or "",
                    "buyer":     f"{getattr(form,'last_name','')} {getattr(form,'first_name','')}".strip(),
                    "status":    result.status,
                    "form_path": _file_uri(form.source_path),
                    "ad_path":   _file_uri(ad_path),
                })
        # Also add a txn-only entry so searching by transaction number works
        # even when no serials were extracted
        if result.transaction_number:
            search_index.append({
                "serial":    result.transaction_number,
                "txn":       result.transaction_number,
                "filename":  form.source_filename or "",
                "buyer":     f"{getattr(form,'last_name','')} {getattr(form,'first_name','')}".strip(),
                "status":    result.status,
                "form_path": _file_uri(form.source_path),
                "ad_path":   _file_uri(ad_path),
            })
        # And filename entry
        if form.source_filename:
            search_index.append({
                "serial":    form.source_filename,
                "txn":       result.transaction_number or "",
                "filename":  form.source_filename,
                "buyer":     f"{getattr(form,'last_name','')} {getattr(form,'first_name','')}".strip(),
                "status":    result.status,
                "form_path": _file_uri(form.source_path),
                "ad_path":   _file_uri(ad_path),
            })
    unmatched_serials = {
        str(d.get("serial") or "").strip().upper()
        for d in (summary.missing_4473_detail or [])
        if str(d.get("serial") or "").strip()
    }

    def _disp_sort_key(d):
        try:
            return datetime.strptime(d.get("disposition_date") or "", "%m/%d/%Y")
        except Exception:
            return datetime.min

    unmatched_by_serial = {}
    for idx, d in enumerate(sorted(summary.missing_4473_detail or [], key=_disp_sort_key)):
        sn = str(d.get("serial") or "").strip().upper()
        if sn and sn not in unmatched_by_serial:
            unmatched_by_serial[sn] = idx
    ad_index = []
    for r in (ad_records or []):
        if not r.voided and r.serial_number:
            sn_key = str(r.serial_number).strip().upper()
            page_num = getattr(r, "source_page", None)
            try:
                page_num = int(page_num) if page_num not in (None, "", 0, "0") else None
            except (TypeError, ValueError):
                page_num = None
            ad_index.append({
                "serial": r.serial_number,
                "make": r.manufacturer,
                "model": r.model,
                "caliber": r.caliber,
                "disposed": r.disposition_date,
                "to": r.disposition_name,
                "page": getattr(r, "source_page", None),
                "row": getattr(r, "source_row", None),
                "unmatched": sn_key in unmatched_serials,
                "nomatch_anchor": (
                    f"ad-nomatch-{unmatched_by_serial[sn_key]}"
                    if sn_key in unmatched_by_serial else ""
                ),
                "ad_path": _file_uri(ad_path, page=page_num),
            })
    search_index_json = _json.dumps(search_index)
    ad_index_json = _json.dumps(ad_index)

    # Error-type catalog for filter dropdown + chips (non-info findings only).
    from collections import Counter as _Counter
    _code_counts = _Counter()
    for _result in results:
        for _f in (_result.findings or []):
            if getattr(_f, "severity", "") == "info":
                continue
            _code = (getattr(_f, "code", "") or "").strip()
            if _code:
                _code_counts[_code] += 1
    error_type_rows = [
        {"code": code, "count": count, "label": code.replace("_", " ")}
        for code, count in sorted(_code_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    error_types_json = _json.dumps(error_type_rows)

    report_id = report_identity or Path(output_path).stem

    # Privacy-scrubbed debug export (shareable) — embed + write sidecar file.
    _app_version = app_version or ""
    try:
        from audit_debug_export import (
            build_audit_debug_export,
            write_audit_debug_export,
        )
        if not _app_version:
            try:
                _app_version = (Path(__file__).resolve().parents[1] / "version.txt").read_text(encoding="utf-8").strip()
                if _app_version and not str(_app_version).startswith("v"):
                    _app_version = "v" + _app_version
            except Exception:
                _app_version = ""
        debug_payload = build_audit_debug_export(
            summary, forms, results, ad_records=ad_records,
            version=_app_version,
            report_identity=report_id,
            ad_path=ad_path or "",
        )
        debug_export_json = _json.dumps(debug_payload, ensure_ascii=False)
        try:
            debug_path = str(Path(output_path).with_suffix("")) + ".debug.json"
            if output_path.lower().endswith(".html"):
                debug_path = output_path[:-5] + ".debug.json"
            write_audit_debug_export(debug_payload, debug_path)
        except Exception:
            pass
    except Exception:
        debug_export_json = _json.dumps({
            "export_type": "audit_debug_scrubbed",
            "error": "debug export unavailable",
        })

    html += f"""
<script>
// Global functions called by onclick attributes -- must be defined in global
// scope, not inside the IIFE below, so the browser can find them.
function copyAuditSerial(buttonOrValue, maybeButton) {{
  // Supports: copyAuditSerial(button) with data-copy, or legacy (value, button).
  var button = null;
  var value = "";
  if (buttonOrValue && typeof buttonOrValue === "object" && buttonOrValue.nodeType) {{
    button = buttonOrValue;
    value = button.getAttribute("data-copy") || "";
  }} else {{
    value = buttonOrValue == null ? "" : String(buttonOrValue);
    button = maybeButton || null;
  }}
  if (!value) {{
    window.alert("Nothing to copy.");
    return;
  }}
  var done = function() {{
    if (!button) return;
    var old = button.getAttribute("data-label-orig") || button.textContent;
    button.setAttribute("data-label-orig", old);
    button.textContent = "Copied!";
    window.setTimeout(function() {{ button.textContent = old; }}, 1400);
  }};
  var promptFallback = function() {{
    window.prompt("Copy this text (Ctrl+C, then Enter):", value);
  }};
  var execCopy = function() {{
    var field = document.createElement("textarea");
    field.value = value;
    field.setAttribute("readonly", "");
    field.style.position = "fixed";
    field.style.top = "0";
    field.style.left = "0";
    field.style.width = "1px";
    field.style.height = "1px";
    field.style.padding = "0";
    field.style.border = "none";
    field.style.outline = "none";
    field.style.boxShadow = "none";
    field.style.background = "transparent";
    document.body.appendChild(field);
    field.focus();
    field.select();
    field.setSelectionRange(0, field.value.length);
    var ok = false;
    try {{ ok = document.execCommand("copy"); }} catch (e) {{ ok = false; }}
    document.body.removeChild(field);
    return ok;
  }};
  // file:// reports are not a secure context — Clipboard API usually fails.
  // Prefer execCommand first there; try Clipboard API first on http(s).
  var isFile = (window.location && window.location.protocol === "file:");
  if (isFile) {{
    if (execCopy()) {{ done(); return; }}
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(value).then(done).catch(promptFallback);
      return;
    }}
    promptFallback();
    return;
  }}
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(value).then(done).catch(function() {{
      if (execCopy()) done(); else promptFallback();
    }});
    return;
  }}
  if (execCopy()) done(); else promptFallback();
}}
function printVerification() {{
  window.print();
}}
function expandErrors() {{
  document.querySelectorAll(".form-detail").forEach(function(d) {{
    var badge = d.querySelector(".badge");
    if (badge && (badge.classList.contains("badge-actual") || badge.classList.contains("badge-potential"))) {{
      d.open = true;
    }}
  }});
}}
function collapseAll() {{
  document.querySelectorAll(".form-detail").forEach(function(d) {{
    if (!d.classList.contains("has-correction")) {{ d.open = false; }}
  }});
}}

(function() {{
  // Assemble the printable report from current controls, not stale generated HTML.
  // All information remains in this local report and the browser's local storage.
  function printAuditCorrections() {{
    const statuses = [
      ['correction', 'Needs Correction'],
      ['corrected', 'Corrected'],
      ['good', 'Not an Error / No Action Needed']
    ];
    const summary = document.querySelector('.container > .card');
    if (!summary) {{ alert('Audit summary was not found.'); return; }}
    const escapeHtml = (v) => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}})[c]);
    let sections = '';
    let total = 0;
    for (const [status, heading] of statuses) {{
      const rows = [];
      document.querySelectorAll('.review-status').forEach(sel => {{
        if (sel.value !== status) return;
        const finding = sel.closest('.finding');
        const detail = finding && finding.closest('details.form-detail');
        const summaryText = detail && detail.querySelector(':scope > summary');
        const txn = summaryText ? summaryText.innerText.trim() : (sel.dataset.id || 'Unknown transaction').split('__')[0];
        const description = finding && finding.querySelector('.finding-text');
        const noteEl = finding && finding.querySelector('.finding-note');
        const note = noteEl ? noteEl.value.trim() : '';
        rows.push('<tr><td>' + escapeHtml(txn) + '</td><td>' + escapeHtml(description ? description.innerText.trim() : '') + '</td><td>' + escapeHtml(note || '—') + '</td></tr>');
      }});
      // Also capture reviewed supporting attachments on good forms.
      document.querySelectorAll('.attachment-review').forEach(sel => {{
        if (sel.value !== status) return;
        const parent = sel.closest('details') || sel.parentElement;
        const title = parent && parent.querySelector('summary');
        const noteEl = parent && parent.querySelector('.attachment-note');
        rows.push('<tr><td>' + escapeHtml(title ? title.innerText.trim() : sel.dataset.id) + '</td><td>Supporting document / attachment review</td><td>' + escapeHtml(noteEl && noteEl.value.trim() || '—') + '</td></tr>');
      }});
      total += rows.length;
      sections += '<section><h2>' + escapeHtml(heading) + ' (' + rows.length + ')</h2>' +
        (rows.length ? '<table><thead><tr><th>Transaction / Form</th><th>Original Finding</th><th>Review Notes</th></tr></thead><tbody>' + rows.join('') + '</tbody></table>' : '<p>No items in this category.</p>') + '</section>';
    }}
    const summaryCopy = summary.cloneNode(true);
    summaryCopy.querySelectorAll('select,button,textarea').forEach(el => el.remove());
    const reportTitle = document.querySelector('.container > h1');
    const meta = document.querySelector('.container > .meta');
    const css = `@page {{ size: letter; margin: 0.6in; }}
      body {{ font: 11px Arial, sans-serif; color:#111; }}
      h1 {{ font-size:19px; }} h2 {{ font-size:15px; margin:16px 0 8px; }}
      .meta {{ color:#555; margin-bottom:12px; }}
      .three-col {{ display:flex; gap:12px; }} .col-block {{ flex:1; border:1px solid #ccc; padding:8px; }}
      .col-header {{ font-weight:bold; border-bottom:1px solid #aaa; margin-bottom:6px; }}
      .col-row {{ display:flex; justify-content:space-between; gap:8px; margin:3px 0; }}
      .col-num {{ font-weight:bold; }} .review-counter {{ margin-top:8px; }}
      table {{ border-collapse:collapse; width:100%; font-size:10px; }}
      th,td {{ border:1px solid #bbb; padding:6px; text-align:left; vertical-align:top; overflow-wrap:anywhere; }}
      th {{ background:#eee; }} thead {{ display:table-header-group; }} tr {{ break-inside:avoid; }}
      section {{ break-inside:auto; }} section h2 {{ break-after:avoid; }}
      footer {{ position:fixed; bottom:-0.35in; right:0; font-size:9px;color:#777; }}
      @media print {{ button {{ display:none; }} }}`;
    const doc = '<!doctype html><html><head><meta charset="utf-8"><title>Audit Summary and Corrections</title><style>' + css + '</style></head><body>' +
      (reportTitle ? reportTitle.outerHTML : '<h1>4473 Audit Summary</h1>') +
      (meta ? meta.outerHTML : '') + summaryCopy.outerHTML +
      '<h2>Consolidated Review Decisions (' + total + ')</h2>' + sections +
      '<footer>Printed ' + escapeHtml(new Date().toLocaleString()) + '</footer></body></html>';
    const popup = window.open('', '_blank');
    if (!popup) {{ alert('Allow pop-ups for this local report to print the audit summary.'); return; }}
    popup.document.open(); popup.document.write(doc); popup.document.close();
    popup.focus();
    // Let the new document finish layout before opening print preview.
    setTimeout(() => {{ if (!popup.closed) popup.print(); }}, 500);
  }}

  const REPORT_ID = {report_id!r};
  const STORAGE_PREFIX = "4473audit::" + REPORT_ID + "::";
  const APP_VERSION_META = {(app_version or _app_version or "")!r};
  const STORE_NAME_META = {(store_settings.get("store_name") or "").strip()!r};
  const FFL_NUMBER_META = {(store_settings.get("ffl_number") or "").strip()!r};
  const BUSINESS_STATE_META = {(store_settings.get("business_state") or "").strip()!r};
  const SEARCH_INDEX = {search_index_json};
  const AD_INDEX = {ad_index_json};
  const ERROR_TYPES = {error_types_json};
  const AUDIT_DEBUG_EXPORT = {debug_export_json};
  function downloadAuditDebugExport() {{
    try {{
      const payload = AUDIT_DEBUG_EXPORT || {{}};
      const text = JSON.stringify(payload, null, 2);
      const blob = new Blob([text], {{ type: "application/json" }});
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "audit_debug_" + REPORT_ID + ".json";
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      window.setTimeout(function() {{ URL.revokeObjectURL(a.href); }}, 1500);
    }} catch (e) {{
      window.alert("Could not save debug export: " + e);
    }}
  }}

  function keyFor(id) {{ return STORAGE_PREFIX + id; }}

  const searchInput = document.getElementById("serial-search");
  const searchResults = document.getElementById("search-results");
  const searchMatches = document.getElementById("search-matches");
  if (searchInput) {{
    searchInput.addEventListener("input", function() {{
      const q = searchInput.value.trim().toUpperCase();
      if (q.length < 2) {{ searchResults.style.display = "none"; return; }}
      const formHits = SEARCH_INDEX.filter(x => x.serial.toUpperCase().includes(q));
      const adHits = AD_INDEX.filter(x => x.serial.toUpperCase().includes(q));
      if (!formHits.length && !adHits.length) {{
        searchMatches.innerHTML = "<p style=\'color:#888;font-size:13px;\'>No matches found.</p>";
      }} else {{
        let out = "";
        if (formHits.length) {{
          out += "<strong>Matching 4473 Forms:</strong><table style=\'margin-top:8px\'><tr><th>Serial</th><th>Transaction</th><th>Buyer</th><th>Status</th><th></th><th></th></tr>";
          formHits.forEach(h => {{
            const bc = h.status === "ACTUAL ERROR" ? "badge-actual" : h.status === "POTENTIAL ERROR" ? "badge-potential" : "badge-good";
            const fb = h.form_path ? `<a href="${{h.form_path}}" target="_blank" style="padding:2px 8px;background:#0969da;color:white;border-radius:4px;font-size:11px;text-decoration:none;">📄 4473</a>` : "";
            const ab = h.ad_path ? `<a href="${{h.ad_path}}" target="_blank" style="padding:2px 8px;background:#555;color:white;border-radius:4px;font-size:11px;text-decoration:none;margin-left:4px;">📘 A&D</a>` : "";
            out += `<tr><td>${{h.serial}}</td><td>${{h.txn}}</td><td>${{h.buyer}}</td><td><span class="badge ${{bc}}">${{h.status}}</span></td><td>${{fb}}</td><td>${{ab}}</td></tr>`;
          }});
          out += "</table>";
        }}
        if (adHits.length) {{
          out += "<strong style=\'display:block;margin-top:14px;\'>Matching A&amp;D Entries:</strong><table style=\'margin-top:8px\'><tr><th>Serial</th><th>Make</th><th>Model</th><th>Caliber</th><th>Disposed</th><th>To</th><th>A&amp;D Page</th><th></th></tr>";
          adHits.forEach(h => {{
            const ab = h.ad_path ? `<a href="${{h.ad_path}}" target="_blank" style="padding:2px 8px;background:#555;color:white;border-radius:4px;font-size:11px;text-decoration:none;">📘 A&D</a>` : "";
            const badge = h.unmatched ? ` <span class="badge badge-actual">No matching 4473</span>` : "";
            const jump = h.nomatch_anchor ? ` <a href="#${{h.nomatch_anchor}}" style="font-size:11px;">Jump</a>` : "";
            const page = (h.page != null && h.page !== "") ? h.page : "—";
            out += `<tr><td class="serial-mono">${{h.serial}}${{badge}}${{jump}}</td><td>${{h.make || ""}}</td><td>${{h.model || ""}}</td><td>${{h.caliber || ""}}</td><td>${{h.disposed || ""}}</td><td>${{h.to || ""}}</td><td>${{page}}</td><td>${{ab}}</td></tr>`;
          }});
          out += "</table>";
        }}
        searchMatches.innerHTML = out;
      }}
      searchResults.style.display = "block";
    }});
  }}

  // Summary counts with data-filter-status jump into Per-Form Detail filters.
  document.querySelectorAll("a.jump-count[data-filter-status]").forEach(function(link) {{
    link.addEventListener("click", function() {{
      const status = link.getAttribute("data-filter-status") || "";
      const statusSel = document.getElementById("filter-status");
      if (statusSel && status) {{
        statusSel.value = status;
        statusSel.dispatchEvent(new Event("change"));
      }}
    }});
  }});

  // ---- Per-Form Detail filters / sort ----
  (function setupFormFilters() {{
    const statusSel = document.getElementById("filter-status");
    const codeSel = document.getElementById("filter-code");
    const keywordInput = document.getElementById("filter-keyword");
    const sortSel = document.getElementById("filter-sort");
    const clearBtn = document.getElementById("filter-clear");
    const countEl = document.getElementById("filter-count");
    const chipsEl = document.getElementById("error-type-chips");
    if (!statusSel || !codeSel || !sortSel) return;

    // Prefer the main Per-Form Detail card (first .form-detail parent card).
    function detailContainers() {{
      return Array.from(document.querySelectorAll(".card")).filter(card =>
        card.querySelector(":scope > .form-detail, :scope > details.form-detail")
        || Array.from(card.children).some(ch => ch.classList && ch.classList.contains("form-detail"))
      );
    }}

    function allFormDetails() {{
      return Array.from(document.querySelectorAll("details.form-detail"));
    }}

    ERROR_TYPES.forEach(row => {{
      const opt = document.createElement("option");
      opt.value = row.code;
      opt.textContent = row.label + " (" + row.count + ")";
      codeSel.appendChild(opt);
    }});

    if (chipsEl) {{
      ERROR_TYPES.slice(0, 18).forEach(row => {{
        const btn = document.createElement("button");
        btn.type = "button";
        btn.textContent = row.label + " · " + row.count;
        btn.style.cssText = "font-size:11px;padding:3px 8px;cursor:pointer;border:1px solid #c9d1d9;border-radius:999px;background:#fff;color:#24292f;";
        btn.title = "Filter to " + row.code;
        btn.addEventListener("click", function() {{
          codeSel.value = row.code;
          applyFilters();
          const detailCard = document.querySelector(".card h2");
          // Scroll toward Per-Form Detail heading if present.
          const headings = Array.from(document.querySelectorAll(".card > h2"));
          const target = headings.find(h => (h.textContent || "").indexOf("Per-Form Detail") >= 0);
          if (target) target.scrollIntoView({{ behavior: "smooth", block: "start" }});
        }});
        chipsEl.appendChild(btn);
      }});
    }}

    function applyFilters() {{
      const status = (statusSel.value || "").trim();
      const code = (codeSel.value || "").trim();
      const keyword = (keywordInput && keywordInput.value || "").trim().toLowerCase();
      const sortMode = sortSel.value || "severity";
      const items = allFormDetails();
      let shown = 0;

      items.forEach(el => {{
        const elStatus = el.getAttribute("data-status") || "";
        const elCodes = (el.getAttribute("data-codes") || "").split(",").filter(Boolean);
        const blob = (el.getAttribute("data-blob") || "").toLowerCase();
        let ok = true;
        if (status && elStatus !== status) ok = false;
        if (ok && code && elCodes.indexOf(code) < 0) ok = false;
        if (ok && keyword) {{
          const hay = (elCodes.join(" ") + " " + blob + " " + elStatus).toLowerCase();
          ok = hay.indexOf(keyword) >= 0;
        }}
        el.style.display = ok ? "" : "none";
        if (ok) shown += 1;
      }});

      // Sort visible+hidden together so re-show keeps order; reorder DOM nodes.
      const sorted = items.slice().sort((a, b) => {{
        if (sortMode === "date-asc" || sortMode === "date-desc") {{
          const da = a.getAttribute("data-date") || "";
          const db = b.getAttribute("data-date") || "";
          if (da !== db) return sortMode === "date-asc" ? da.localeCompare(db) : db.localeCompare(da);
        }} else if (sortMode === "txn") {{
          return (a.getAttribute("data-txn") || "").localeCompare(b.getAttribute("data-txn") || "");
        }} else if (sortMode === "buyer") {{
          return (a.getAttribute("data-buyer") || "").localeCompare(b.getAttribute("data-buyer") || "");
        }} else if (sortMode === "errors") {{
          const ea = parseInt(a.getAttribute("data-errors") || "0", 10);
          const eb = parseInt(b.getAttribute("data-errors") || "0", 10);
          if (ea !== eb) return eb - ea;
        }} else {{
          const ra = parseInt(a.getAttribute("data-rank") || "99", 10);
          const rb = parseInt(b.getAttribute("data-rank") || "99", 10);
          if (ra !== rb) return ra - rb;
        }}
        return (a.getAttribute("data-txn") || "").localeCompare(b.getAttribute("data-txn") || "");
      }});

      // Re-append into each original parent in sorted order (keeps handwritten section intact).
      const byParent = new Map();
      sorted.forEach(el => {{
        const p = el.parentElement;
        if (!p) return;
        if (!byParent.has(p)) byParent.set(p, []);
        byParent.get(p).push(el);
      }});
      byParent.forEach((list, parent) => {{
        list.forEach(el => parent.appendChild(el));
      }});

      if (countEl) {{
        const bits = [];
        if (status) bits.push("status=" + status);
        if (code) bits.push("type=" + code);
        if (keyword) bits.push("keyword=" + keyword);
        countEl.textContent = "Showing " + shown + " of " + items.length + " forms"
          + (bits.length ? " (" + bits.join(", ") + ")" : "") + ".";
      }}
    }}

    statusSel.addEventListener("change", applyFilters);
    codeSel.addEventListener("change", applyFilters);
    sortSel.addEventListener("change", applyFilters);
    if (keywordInput) {{
      keywordInput.addEventListener("input", applyFilters);
    }}
    if (clearBtn) {{
      clearBtn.addEventListener("click", function() {{
        statusSel.value = "";
        codeSel.value = "";
        if (keywordInput) keywordInput.value = "";
        sortSel.value = "severity";
        applyFilters();
      }});
    }}
    applyFilters();
  }})();

  // Persist A&D no-match verified status dropdowns
  document.querySelectorAll(".ad-verified-status").forEach(sel => {{
    const key = "4473audit::" + REPORT_ID + "::ad::" + sel.dataset.rowId;
    const saved = localStorage.getItem(key);
    if (saved) sel.value = saved;
    sel.addEventListener("change", function() {{
      localStorage.setItem(key, sel.value);
      const row = sel.closest("tr");
      if (row) {{
        row.style.background = sel.value === "hw_verified" ? "#f0fff4"
                             : sel.value === "dealer" ? "#f0f6ff"
                             : sel.value === "no_form" ? "#fff5f5" : "";
      }}
      updateAdResolvedCounter();
    }});
    // Apply saved colour on load
    const row = sel.closest("tr");
    if (row && sel.value) {{
      row.style.background = sel.value === "hw_verified" ? "#f0fff4"
                           : sel.value === "dealer" ? "#f0f6ff"
                           : sel.value === "no_form" ? "#fff5f5" : "";
    }}
  }});

// ── Flag as Incorrect Rule ────────────────────────────────────────────────
function saveFlagNote(findingId, code, txn, box, btn) {{
  const area = document.getElementById('flag-' + findingId);
  const note = area.querySelector('.rule-flag-note').value.trim();
  if (!note) {{ alert('Please enter a note explaining why this rule fired incorrectly.'); return; }}
  const key  = STORAGE_PREFIX + 'flag::' + findingId;
  // IMPORTANT: error_msg is intentionally NOT saved — it can contain customer
  // name, ID number, address, or SSN from the finding text. Only the rule
  // code, box reference, transaction number (form ID only, not buyer info),
  // and your note are stored and exported.
  const data = {{
    finding_id: findingId,
    rule_code:  code,
    box:        box,
    txn:        txn,
    note:       note,
    flagged_at: new Date().toISOString(),
  }};
  localStorage.setItem(key, JSON.stringify(data));
  btn.textContent = '✓ Saved';
  btn.style.background = '#1a7f37';
  document.querySelector('[data-id="' + findingId + '"].flag-rule-btn').classList.add('active');
}}

function exportRuleFlags() {{
  const prefix = STORAGE_PREFIX + 'flag::';
  const flags  = [];
  for (let i = 0; i < localStorage.length; i++) {{
    const k = localStorage.key(i);
    if (k && k.startsWith(prefix)) {{
      try {{ flags.push(JSON.parse(localStorage.getItem(k))); }} catch(e) {{}}
    }}
  }}
  if (!flags.length) {{ alert('No incorrect-rule flags saved yet.\n\nUse the 🚩 Report Incorrect Rule button next to any finding first.'); return; }}
  // PII-safe export: rule code, box, txn id, note only — never finding message / buyer / address.
  const payload = {{
    export_type: 'rule_feedback',
    report_id:   REPORT_ID,
    app_version: APP_VERSION_META,
    store_name:  STORE_NAME_META,
    ffl_number:  FFL_NUMBER_META,
    business_state: BUSINESS_STATE_META,
    exported_at: new Date().toISOString(),
    flag_count:  flags.length,
    flags:       flags,
  }};
  const blob = new Blob([JSON.stringify(payload, null, 2)], {{type: 'application/json'}});
  const a  = document.createElement('a');
  a.href   = URL.createObjectURL(blob);
  a.download = 'rule_feedback_' + REPORT_ID + '.json';
  a.click();
}}

// Toggle flag note area
document.addEventListener('click', function(e) {{
  if (e.target.classList.contains('flag-rule-btn')) {{
    const id   = e.target.getAttribute('data-id');
    const area = document.getElementById('flag-' + id);
    if (area) {{
      const visible = area.style.display !== 'none';
      area.style.display = visible ? 'none' : 'block';
      if (!visible) area.querySelector('.rule-flag-note').focus();
    }}
  }}
}});

// Restore saved flags on load
(function restoreFlags() {{
  const prefix = STORAGE_PREFIX + 'flag::';
  for (let i = 0; i < localStorage.length; i++) {{
    const k = localStorage.key(i);
    if (k && k.startsWith(prefix)) {{
      try {{
        const data = JSON.parse(localStorage.getItem(k));
        const btn  = document.querySelector('[data-id="' + data.finding_id + '"].flag-rule-btn');
        if (btn) {{
          btn.classList.add('active');
          const area = document.getElementById('flag-' + data.finding_id);
          if (area) {{
            area.querySelector('.rule-flag-note').value = data.note;
          }}
        }}
      }} catch(e) {{}}
    }}
  }}
}})();
    const finding = select.closest(".finding");
    if (!finding) return;
    finding.classList.remove("review-good", "review-needed");
    if (select.value === "good" || select.value === "corrected") {{
      finding.classList.add("review-good");
    }} else if (select.value === "correction") {{
      finding.classList.add("review-needed");
    }}
    // When any finding in a form is marked "Correction Needed", highlight
    // the parent <details> block so it stands out even when closed.
    const details = finding.closest("details");
    if (details) {{
      const hasCorrection = details.querySelectorAll(".review-status");
      let anyCorrection = false;
      hasCorrection.forEach(s => {{ if (s.value === "correction") anyCorrection = true; }});
      details.classList.toggle("has-correction", anyCorrection);
    }}
  }}

  // Prevent a <details> block that has a pending correction from being
  // collapsed -- the employee needs to see what still needs attention.
  document.addEventListener("click", function(e) {{
    const summary = e.target.closest("summary");
    if (!summary) return;
    const details = summary.closest("details");
    if (details && details.classList.contains("has-correction") && details.open) {{
      e.preventDefault();
    }}
  }});

  function updateCounter() {{
    const selects = document.querySelectorAll(".review-status");
    let actualErrors = 0, markedGood = 0, markedCorrection = 0, markedCorrected = 0;
    selects.forEach(s => {{
      const finding = s.closest(".finding");
      const isActual = finding && finding.classList.contains("actual_error");
      if (isActual) actualErrors++;
      if (s.value === "good" || s.value === "corrected") markedGood++;
      if (s.value === "correction") markedCorrection++;
      if (s.value === "corrected") markedCorrected++;
    }});
    const counter = document.getElementById("review-counter");
    if (counter) {{
      if (selects.length === 0) {{
        counter.textContent = "No findings to review in this report.";
      }} else {{
        let parts = [];
        if (actualErrors > 0) parts.push(`${{actualErrors}} actual error${{actualErrors !== 1 ? "s" : ""}}`);
        if (markedGood > 0) parts.push(`${{markedGood}} marked good`);
        if (markedCorrection > 0) parts.push(`${{markedCorrection}} marked needing correction`);
        if (markedCorrected > 0) parts.push(`${{markedCorrected}} corrected`);
        counter.textContent = parts.length > 0 ? parts.join("  ·  ") : "No findings reviewed yet.";
      }}
    }}
  }}

  function updateAdResolvedCounter() {{
    const selects = document.querySelectorAll(".ad-verified-status");
    let total = selects.length, resolved = 0;
    selects.forEach(s => {{ if (s.value && s.value !== "") resolved++; }});
    const counter = document.getElementById("ad-resolved-counter");
    if (counter) {{
      counter.textContent = `Resolved: ${{resolved}} of ${{total}}` +
        (resolved === total && total > 0 ? " — All accounted for ✓" : " — " + (total - resolved) + " still need review");
    }}
  }}

  // Review decisions and notes for GOOD forms with supporting documents.
  document.querySelectorAll(".attachment-review").forEach(select => {{
    const key = keyFor(select.dataset.id) + "::attachment-review";
    select.value = localStorage.getItem(key) || "unreviewed";
    select.addEventListener("change", () => localStorage.setItem(key, select.value));
  }});
  document.querySelectorAll(".attachment-note").forEach(note => {{
    const key = keyFor(note.dataset.id) + "::attachment-note";
    note.value = localStorage.getItem(key) || "";
    note.addEventListener("input", () => localStorage.setItem(key, note.value));
  }});

  // Store per-finding notes alongside review decisions, locally only.
  document.querySelectorAll(".finding-note").forEach(note => {{
    const key = keyFor(note.dataset.id) + "::note";
    note.value = localStorage.getItem(key) || "";
    note.addEventListener("input", () => localStorage.setItem(key, note.value));
  }});

  document.querySelectorAll(".review-status").forEach(select => {{
    const saved = localStorage.getItem(keyFor(select.dataset.id));
    if (saved) select.value = saved;
    applyVisualState(select);
    select.addEventListener("change", function() {{
      localStorage.setItem(keyFor(select.dataset.id), select.value);
      applyVisualState(select);
      updateCounter();
    }});
  }});
  updateCounter();
  updateAdResolvedCounter();
}})();
</script>
"""

    html += "</div>\n</body>\n</html>"

    with open(output_path, "w", encoding="utf-8") as fh:
        fh.write(html)

    return output_path
