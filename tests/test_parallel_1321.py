import time
from audit_recovery import ParallelWorkers

def test_parallel_and_timeout():
    pool=ParallelWorkers(3)
    try:
        jobs=[pool.submit('time','sleep',(.3,),5,None) for _ in range(3)]
        assert [j.result() for j in jobs]==[None]*3
        jobs=[pool.submit('builtins','sum',([i,2],),5,None) for i in range(12)]
        assert [j.result() for j in jobs]==[i+2 for i in range(12)]
        bad=pool.submit('time','sleep',(2,),.2,None)
        good=pool.submit('builtins','sum',([1,2],),5,None)
        try: bad.result(); assert False
        except TimeoutError: pass
        assert good.result()==3
        assert pool.submit('builtins','sum',([4,5],),5,None).result()==9
    finally: pool.close()
