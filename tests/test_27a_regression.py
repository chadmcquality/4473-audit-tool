"""Run: python tests/test_27a_regression.py <path-to-user-4473.pdf>"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from parsers.form4473_parser import parse_4473, Form4473, _parse_page2
if len(sys.argv)>1:
    form=parse_4473(sys.argv[1])
    assert form.box27a_date_transmitted == "10/16/2026", repr(form.box27a_date_transmitted)
    assert form.box27b_ntn == "104685404", repr(form.box27b_ntn)
    assert form.box27c_response == "Proceed"
for date_block, expected in [("10 16 2026", "10/16/2026"), ("10\n16\n2026", "10/16/2026"), ("", "")]:
    text="27.a. Date transmitted 27.b NICS number\nMonth Day Year\n104685404\n"+date_block+"\n27.c. response\nX Proceed"
    form=Form4473()
    _parse_page2(None,text,form)
    assert form.box27a_date_transmitted == expected, (date_block, form.box27a_date_transmitted)
print("27.a regression checks passed")
