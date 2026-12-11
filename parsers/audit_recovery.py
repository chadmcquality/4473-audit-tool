"""Local, resumable PDF parsing with killable worker processes."""
import hashlib
import multiprocessing as mp
import os
import pickle
import sqlite3
import time
from pathlib import Path

class Cancelled(Exception): pass


def _worker(conn, module, name, args):
    try:
        import importlib
        result = getattr(importlib.import_module(module), name)(*args)
        conn.send((True, result))
    except BaseException as exc:
        conn.send((False, str(exc)))
    finally:
        conn.close()


def isolated(module, name, args, timeout=20, cancel=None):
    ctx = mp.get_context('spawn')
    rx, tx = ctx.Pipe(False)
    p = ctx.Process(target=_worker, args=(tx,module,name,args), daemon=True)
    p.start(); tx.close()
    deadline = time.monotonic()+timeout
    try:
        while True:
            if cancel and cancel.is_set(): raise Cancelled()
            if rx.poll(.05):
                ok, value = rx.recv()
                if not ok: raise RuntimeError(value)
                return value
            if time.monotonic() >= deadline: raise TimeoutError(f'Exceeded {timeout} seconds')
            if not p.is_alive(): raise RuntimeError('PDF worker exited unexpectedly')
    finally:
        rx.close()
        if p.is_alive(): p.terminate()
        p.join(2)
        if p.is_alive(): p.kill(); p.join()
        p.close()

def _persistent_worker(conn):
    import importlib
    try:
        while True:
            module, name, args = conn.recv()
            try:
                value = getattr(importlib.import_module(module), name)(*args)
                conn.send((True, value))
            except Exception as exc:
                conn.send((False, str(exc)))
    except (EOFError, BrokenPipeError):
        pass
    finally:
        conn.close()


class ReusableWorker:
    """One sequential worker per audit; kill and replace on timeout/cancel."""
    def __init__(self, max_jobs=50):
        self.process = self.conn = None
        self.jobs = 0
        self.max_jobs = max_jobs

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None
        if self.process is not None:
            p, self.process = self.process, None
            if p.is_alive(): p.terminate()
            p.join(2)
            if p.is_alive(): p.kill(); p.join(2)
            p.close()
        self.jobs = 0

    def call(self, module, name, args, timeout=20, cancel=None):
        if cancel and cancel.is_set(): raise Cancelled()
        try:
            if self.process is None or not self.process.is_alive() or self.jobs >= self.max_jobs:
                self.close()
                ctx = mp.get_context('spawn')
                parent, child = ctx.Pipe()
                self.conn = parent
                self.process = ctx.Process(target=_persistent_worker, args=(child,), daemon=True)
                try: self.process.start()
                finally: child.close()
            deadline = time.monotonic() + timeout
            self.conn.send((module, name, args))
            while True:
                if cancel and cancel.is_set(): raise Cancelled()
                if time.monotonic() >= deadline: raise TimeoutError(f'Exceeded {timeout} seconds')
                if self.conn.poll(.05):
                    ok, value = self.conn.recv()
                    self.jobs += 1
                    if not ok: raise RuntimeError(value)
                    return value
                if not self.process.is_alive(): raise RuntimeError('PDF worker exited unexpectedly')
        except BaseException:
            self.close()
            raise


class Project:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.execute('CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, role TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value BLOB)')
        self.db.execute('CREATE TABLE IF NOT EXISTS failures (path TEXT, stage TEXT, reason TEXT, PRIMARY KEY(path,stage))')
        self.db.commit()
    def add(self, paths, role):
        with self.db: self.db.executemany('INSERT OR REPLACE INTO files VALUES (?,?)', [(os.path.abspath(p),role) for p in paths])
    def paths(self, role):
        return [r[0] for r in self.db.execute('SELECT path FROM files WHERE role=? ORDER BY path',(role,))]
    def cache_key(self, module, name, path):
        with open(path,'rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest() if hasattr(hashlib,'file_digest') else hashlib.sha256(f.read()).hexdigest()
        return '1.3.35:'+module+':'+name+':'+os.path.abspath(path)+':'+digest
    def lookup(self, key):
        row=self.db.execute('SELECT value FROM cache WHERE key=?',(key,)).fetchone()
        return (True, pickle.loads(row[0])) if row else (False, None)
    def save(self, key, path, name, value):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?)',(key,pickle.dumps(value)))
            self.db.execute('DELETE FROM failures WHERE path=? AND stage=?',(path,name))
    def fail(self, path, name, exc):
        with self.db: self.db.execute('INSERT OR REPLACE INTO failures VALUES (?,?,?)',(path,name,str(exc)))
    def parse(self, module, name, path, timeout, cancel, runner=isolated):
        key=self.cache_key(module,name,path)
        found,value=self.lookup(key)
        if found: return value
        try: value=runner(module,name,(path,),timeout,cancel)
        except Cancelled: raise
        except Exception as exc:
            self.fail(path,name,exc)
            raise
        self.save(key,path,name,value)
        return value
    def close(self): self.db.close()

class ParallelWorkers:
    """Bounded pool; each worker owns its process and timeout."""
    def __init__(self, count=3):
        from concurrent.futures import ThreadPoolExecutor
        from queue import Queue
        self.workers = [ReusableWorker() for _ in range(count)]
        self.available = Queue()
        for w in self.workers: self.available.put(w)
        self.executor = ThreadPoolExecutor(max_workers=count)
    def call(self, *args):
        w = self.available.get()
        try: return w.call(*args)
        finally: self.available.put(w)
    def submit(self, *args): return self.executor.submit(self.call, *args)
    def close(self):
        self.executor.shutdown(wait=True)
        for w in self.workers: w.close()
