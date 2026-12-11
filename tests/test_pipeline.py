import sys
sys.path.insert(0, "/home/claude/4473_audit/parsers")

from ad_book_parser import parse_ad_book
from form4473_parser import Form4473, FirearmLine
from audit_engine import run_audit

# Real A&D data we already parsed and confirmed
ad_records = parse_ad_book("/mnt/user-data/uploads/a_d_test.pdf")
print("=== A&D Record ===")
print(ad_records[0])
print()

# Construct a Form4473 matching the images you shared earlier (clean/good form)
good_form = Form4473(
    transaction_number="PF300009573",
    firearms=[FirearmLine(manufacturer="GLOCK, GLOCK, INC.", model="27", serial_number="KEB796",
                           firearm_type="PISTOL", caliber=".40 S&W")],
    last_name="STOKES", first_name="NATHAN", middle_name="ELIE",
    address_number_street="108 W EUCLID AVE", city="PHOENIX", state="AZ", zip_code="85041",
    box23_certification_date="6/23/2026",
    box26a_id_type="AZ DL", box26a_id_number="D10123456", box26a_id_expiration="7/7/2029",
    box27a_date_transmitted="6/23/2026", box27b_ntn="1042ZKKV7", box27c_response="Proceed",
    box36_date_transferred="6/23/2026",
)

result = run_audit(good_form, ad_records)
print("=== Audit Result: GOOD FORM (should be clean) ===")
print(f"Scenario: {result.scenario}")
print(f"Status: {result.status}")
for f in result.findings:
    print(f"  [{f.severity}] {f.code}: {f.message}")
print()

# Now test a BROKEN form: military ID, mismatched dates, short NTN, bad name match
bad_form = Form4473(
    transaction_number="PF300009573",
    firearms=[FirearmLine(manufacturer="GLOCK, GLOCK, INC.", model="27", serial_number="KEB796",
                           firearm_type="PISTOL", caliber=".40 S&W")],
    last_name="STOKE", first_name="NATHAN", middle_name="E",  # typo'd last name, single-letter middle no IO
    address_number_street="108 W EUCLID AVE", city="Pheonix", state="AZ", zip_code="85041",
    county="USA",  # county/country confusion
    place_of_birth_city_state="Pheonix, AZ",  # misspelled
    box23_certification_date="6/23/2026",
    box26a_id_type="MILITARY ID", box26a_id_number="123456", box26a_id_expiration="7/7/2029",  # flagged ID, short #
    box27a_date_transmitted="6/24/2026",  # mismatched date
    box27b_ntn="ABC12",  # too short
    box27c_response="Proceed",
    box36_date_transferred="6/25/2026",  # mismatched
    upin="UPIN12345",  # shouldn't be populated
)

result2 = run_audit(bad_form, ad_records)
print("=== Audit Result: BROKEN FORM (should show multiple errors) ===")
print(f"Scenario: {result2.scenario}")
print(f"Status: {result2.status}")
for f in result2.findings:
    print(f"  [{f.severity}] {f.code}: {f.message}")
