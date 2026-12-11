import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / "parsers"))
from parsers.batch_summary import check_3310_required
from parsers.form4473_parser import Form4473, FirearmLine
from types import SimpleNamespace

def form(types):
    return Form4473(transaction_number='PF100027236', first_name='TEST',last_name='BUYER',box36_date_transferred='10/30/2026',category_handgun=True,firearms=[FirearmLine(serial_number=str(i),firearm_type=t) for i,t in enumerate(types)])
for types in [('PISTOL','PISTOL GRIP FIREARM'),('PISTOL','RIFLE'),('PISTOL','PISTOL')]:
    f=form(types);r=check_3310_required([f],[SimpleNamespace(status='GOOD')]);print(types, 'flags:',len(r));assert bool(r)==(types==('PISTOL','PISTOL'))
