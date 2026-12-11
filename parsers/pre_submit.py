"""Pre-submit checks only: buyer and ID fields, never disposition/A&D/NICS."""
import re
from datetime import datetime
def _extract_id_state(value):
    match = re.match(r"^\s*([A-Z]{2})\b", (value or "").upper())
    return match.group(1) if match else ""

def check_pre_submit(form, business_state="AZ"):
    issues=[]
    def flag(box, message, severity="REVIEW"):
        issues.append((severity, box, message))
    if form.skipped_unreadable:
        return [("REVIEW", "PDF", "No reliable digital form fields extracted; inspect manually.")]
    for box, label, value in [
        ("9", "last name", form.last_name), ("9", "first name", form.first_name),
        ("10", "street address", form.address_number_street), ("10", "city", form.city),
        ("10", "residence state", form.state), ("10", "ZIP", form.zip_code),
        ("10", "county", form.county), ("11", "place of birth", form.place_of_birth_city_state or form.place_of_birth_foreign_country),
        ("15", "date of birth", form.birth_date),
    ]:
        if not str(value or "").strip():
            flag(box, f"{label} is blank or unreadable")
    if form.zip_code and not re.fullmatch(r"\d{5}(?:-\d{4})?", form.zip_code.strip()):
        flag("10", "ZIP code format is unusual")
    if form.state and not re.fullmatch(r"[A-Za-z]{2}", form.state.strip()):
        flag("10", "Residence state could not be confidently read as a 2-letter code")
    if not form.citizenship_usa and not form.citizenship_other_country:
        flag("19", "Citizenship selection is blank or unreadable")
    if form.citizenship_other_country and not form.citizenship_usa and not form.alien_number:
        flag("20", "Other-country citizenship indicated but alien/admission number is blank; verify applicable requirements")
    if form.upin:
        flag("17", "UPIN/AMD ID entered; confirm the buyer has an assigned identifier")
    # Section C is intentionally unfilled during most pre-submit reviews.
    # Check it only when at least one ID field has actually been entered.
    id_started = any(str(v or "").strip() for v in (
        form.box26a_id_type, form.box26a_id_number, form.box26a_id_expiration,
        form.box26b_supplemental,
    ))
    if id_started:
        if not str(form.box26a_id_type or "").strip():
            flag("26.a", "ID issuing authority/type is blank or unreadable")
        if not str(form.box26a_id_number or "").strip():
            flag("26.a", "ID number is blank or unreadable")
    id_state=_extract_id_state(form.box26a_id_type or "")
    residence=(form.state or "").strip().upper()
    if id_state and residence and id_state != residence and not form.box26b_supplemental:
        flag("26.b", f"ID issued by {id_state}, buyer resides in {residence}; supplemental documentation may be required")
    if id_started and not form.box26a_id_expiration:
        flag("26.a", "ID expiration is blank; verify whether ID has an expiration and is currently valid")
    elif id_started:
        try:
            expiration=datetime.strptime(form.box26a_id_expiration.strip(), "%m/%d/%Y").date()
            if expiration < datetime.now().date():
                flag("26.a", "Identification appears expired", "ERROR")
        except ValueError:
            flag("26.a", "ID expiration date could not be validated")
    if not form.box23_certification_date:
        flag("23", "Buyer certification date is not yet entered (may be expected before submission)")
    if form.firearms and residence and residence != business_state.upper():
        flag("10", f"Buyer resides in {residence}; business is in {business_state}. Check interstate-transfer restrictions before any transfer")
    flag("22", "Buyer signature must be verified visually on the original form; not automatically confirmed", "MANUAL")
    if id_started:
        flag("26.a", "Inspect the original government ID and verify name, DOB, address and photograph manually", "MANUAL")
    return issues
