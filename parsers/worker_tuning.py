"""Bulk parser worker count helpers (Single Form always uses 1)."""

from __future__ import annotations

import os
import time


DEFAULT_BULK_WORKERS = 10
MIN_BULK_WORKERS = 2
MAX_BULK_WORKERS = 24


def clamp_bulk_workers(value, default: int = DEFAULT_BULK_WORKERS) -> int:
    try:
        n = int(value)
    except (TypeError, ValueError):
        n = int(default)
    return max(MIN_BULK_WORKERS, min(MAX_BULK_WORKERS, n))


def suggest_bulk_workers(cpu_count: int | None = None) -> int:
    """Suggest a safe bulk pool size for a basic store PC.

    Leaves headroom for the UI thread and OS; never exceeds MAX_BULK_WORKERS.
    """
    cpu = int(cpu_count if cpu_count is not None else (os.cpu_count() or 4))
    if cpu <= 2:
        return 2
    if cpu <= 4:
        return 4
    # Use most cores but keep 1–2 free for Windows / Drive sync / UI.
    return clamp_bulk_workers(max(4, cpu - 1))


def probe_bulk_workers(max_workers: int | None = None) -> dict:
    """Lightweight local probe: CPU count + spawn cost for suggested workers.

    Does not parse PDFs and does not touch compliance data.
    """
    from audit_recovery import ReusableWorker

    cpu = os.cpu_count() or 4
    suggested = suggest_bulk_workers(cpu)
    target = clamp_bulk_workers(max_workers if max_workers is not None else suggested)
    workers = []
    started = time.perf_counter()
    spawn_error = ""
    try:
        for _ in range(target):
            workers.append(ReusableWorker())
        spawn_ms = round((time.perf_counter() - started) * 1000)
    except Exception as exc:
        spawn_ms = round((time.perf_counter() - started) * 1000)
        spawn_error = str(exc)
        target = max(MIN_BULK_WORKERS, target // 2)
    finally:
        for w in workers:
            try:
                w.close()
            except Exception:
                pass

    note = (
        f"Detected {cpu} logical CPU(s). Suggested bulk workers: {suggested}. "
        f"Spawned {len(workers)} worker process(es) in {spawn_ms} ms."
    )
    if spawn_error:
        note += f" Probe hit an error ({spawn_error}); try a lower count."
    note += " Single Form Check always uses 1 worker."
    return {
        "cpu_count": cpu,
        "suggested": suggested,
        "tested": len(workers),
        "spawn_ms": spawn_ms,
        "ok": not spawn_error,
        "note": note,
    }
