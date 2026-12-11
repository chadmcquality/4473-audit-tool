"""Run: python tests/test_box10_regression.py path/to/4473.pdf [other.pdf]"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from parsers.form4473_parser import Form4473, _parse_page1, parse_4473
for path in sys.argv[1:]:
    f = parse_4473(path)
    assert f.state == 'AZ', (path, f.state)
    assert f.zip_code and f.address_number_street and f.city, (path, f)
    assert f.box27a_date_transmitted and f.box27b_ntn, (path, f)
    print('PASS', f.transaction_number, f.address_number_street, f.city, f.state, f.zip_code)
for checkbox in ('Yes No X Unknown', 'X Yes No Unknown', 'Yes X No Unknown', 'Yes No Unknown'):
    text = ('10. Current State of Residence and Address (U.S. postal abbreviations are acceptable. Cannot be a post office box.)\n'
            'Number and Street Address City Reside in City Limits? State ZIP Code County/Parish/Borough\n'
            f'12813 S HERMIT RD BUCKEYE {checkbox} AZ 85326 MARICOPA\n'
            '11. Place of Birth')
    f = Form4473()
    _parse_page1(type('MockPage', (), {'extract_tables':lambda s: [], 'find_tables':lambda s: [], 'extract_words':lambda s: []})(), text, f)
    assert (f.state, f.city, f.zip_code) == ('AZ','BUCKEYE','85326'), (checkbox, f.state, f.city)
print('Box 10 regression checks passed')
