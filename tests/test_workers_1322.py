from audit_recovery import ParallelWorkers

def test_ten_workers():
    pool=ParallelWorkers(10)
    try:
        assert len(pool.workers)==10
        jobs=[pool.submit('builtins','sum',([i,1],),20,None) for i in range(20)]
        assert [j.result() for j in jobs]==list(range(1,21))
    finally: pool.close()
