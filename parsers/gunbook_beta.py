"""
Gun Book Audit — Beta workspace storage (local SQLite only).

Phase 1: create/open/list/archive/backup/delete saved audits.
Phase 2: import A&D once, persist parsed records, show coverage counts.

Compliance rules are NOT implemented here. Reconciliation statuses are
workflow categories only and do not change Actual/Potential Error logic.
"""

from __future__ import annotations

import hashlib
import json
import os
import pickle
import re
import shutil
import sqlite3
import uuid
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import Optional

SCHEMA_VERSION = 1
PARSER_CACHE_PREFIX = "1.3.39:"
STORES = ("PF1", "PF2", "PF3", "PF4")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _safe_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ._")
    return cleaned[:80] or "audit"


def file_sha256(path: str, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            block = f.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def beta_root(app_dir: Path) -> Path:
    root = Path(app_dir) / "Gun Book Audits"
    root.mkdir(parents=True, exist_ok=True)
    (root / "workspaces").mkdir(exist_ok=True)
    (root / "backups").mkdir(exist_ok=True)
    return root


@dataclass
class AuditSummary:
    id: str
    name: str
    store: str
    start_date: str
    end_date: str
    notes: str = ""
    status: str = "active"  # active | archived
    created_at: str = ""
    updated_at: str = ""
    last_opened_at: str = ""
    db_path: str = ""
    coverage_status: str = "Provisional — Coverage Not Confirmed"
    # Counts (workflow; zero until A&D / docs imported)
    physical_rows: int = 0
    voided_rows: int = 0
    non_voided_rows: int = 0
    applicable_dispositions: int = 0
    verified_dispositions: int = 0
    unresolved_dispositions: int = 0
    pending_review: int = 0
    unique_documents: int = 0
    ad_book_range: str = ""
    coverage_pct: float = 0.0

    def to_dict(self) -> dict:
        return asdict(self)


class AuditRegistry:
    """Index of all Beta audits (active + archived)."""

    def __init__(self, app_dir: Path):
        self.app_dir = Path(app_dir)
        self.root = beta_root(self.app_dir)
        self.path = self.root / "registry.sqlite3"
        self.db = sqlite3.connect(str(self.path))
        self.db.row_factory = sqlite3.Row
        self._migrate()

    def close(self):
        self.db.close()

    def _migrate(self):
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS audits (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                store TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                notes TEXT,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_opened_at TEXT,
                db_path TEXT NOT NULL,
                coverage_status TEXT NOT NULL,
                stats_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS prefs (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            """
        )
        self.db.commit()

    def get_pref(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM prefs WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_pref(self, key: str, value: str):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO prefs(key,value) VALUES(?,?)", (key, value)
            )

    def _row_to_summary(self, row) -> AuditSummary:
        stats = {}
        try:
            stats = json.loads(row["stats_json"] or "{}")
        except Exception:
            stats = {}
        return AuditSummary(
            id=row["id"],
            name=row["name"],
            store=row["store"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            notes=row["notes"] or "",
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_opened_at=row["last_opened_at"] or "",
            db_path=row["db_path"],
            coverage_status=row["coverage_status"],
            physical_rows=int(stats.get("physical_rows", 0)),
            voided_rows=int(stats.get("voided_rows", 0)),
            non_voided_rows=int(stats.get("non_voided_rows", 0)),
            applicable_dispositions=int(stats.get("applicable_dispositions", 0)),
            verified_dispositions=int(stats.get("verified_dispositions", 0)),
            unresolved_dispositions=int(stats.get("unresolved_dispositions", 0)),
            pending_review=int(stats.get("pending_review", 0)),
            unique_documents=int(stats.get("unique_documents", 0)),
            ad_book_range=str(stats.get("ad_book_range", "")),
            coverage_pct=float(stats.get("coverage_pct", 0.0)),
        )

    def list_audits(self, include_archived: bool = False) -> list[AuditSummary]:
        if include_archived:
            rows = self.db.execute(
                "SELECT * FROM audits ORDER BY updated_at DESC"
            ).fetchall()
        else:
            rows = self.db.execute(
                "SELECT * FROM audits WHERE status='active' ORDER BY updated_at DESC"
            ).fetchall()
        return [self._row_to_summary(r) for r in rows]

    def get(self, audit_id: str) -> Optional[AuditSummary]:
        row = self.db.execute("SELECT * FROM audits WHERE id=?", (audit_id,)).fetchone()
        return self._row_to_summary(row) if row else None

    def create(
        self,
        name: str,
        store: str,
        start_date: str,
        end_date: str,
        notes: str = "",
    ) -> AuditSummary:
        store = (store or "").upper().strip()
        if store not in STORES:
            raise ValueError(f"Store must be one of {', '.join(STORES)}")
        if not (name or "").strip():
            raise ValueError("Audit name is required")
        if not start_date or not end_date:
            raise ValueError("Start and end dates are required")

        audit_id = uuid.uuid4().hex
        now = _now()
        folder = self.root / "workspaces" / store
        folder.mkdir(parents=True, exist_ok=True)
        db_path = folder / f"{_safe_name(name)}_{audit_id[:8]}.sqlite3"

        workspace = GunBookWorkspace(db_path)
        try:
            workspace.initialize_meta(
                audit_id=audit_id,
                name=name.strip(),
                store=store,
                start_date=start_date.strip(),
                end_date=end_date.strip(),
                notes=(notes or "").strip(),
            )
        finally:
            workspace.close()

        stats = {
            "physical_rows": 0,
            "voided_rows": 0,
            "non_voided_rows": 0,
            "applicable_dispositions": 0,
            "verified_dispositions": 0,
            "unresolved_dispositions": 0,
            "pending_review": 0,
            "unique_documents": 0,
            "ad_book_range": "",
            "coverage_pct": 0.0,
        }
        with self.db:
            self.db.execute(
                """INSERT INTO audits(
                    id,name,store,start_date,end_date,notes,status,
                    created_at,updated_at,last_opened_at,db_path,coverage_status,stats_json
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    audit_id,
                    name.strip(),
                    store,
                    start_date.strip(),
                    end_date.strip(),
                    (notes or "").strip(),
                    "active",
                    now,
                    now,
                    "",
                    str(db_path),
                    "Provisional — Coverage Not Confirmed",
                    json.dumps(stats),
                ),
            )
        return self.get(audit_id)

    def touch_opened(self, audit_id: str):
        now = _now()
        with self.db:
            self.db.execute(
                "UPDATE audits SET last_opened_at=?, updated_at=? WHERE id=?",
                (now, now, audit_id),
            )
        self.set_pref("last_opened_audit_id", audit_id)

    def update_meta(
        self,
        audit_id: str,
        *,
        name: str = None,
        notes: str = None,
        coverage_status: str = None,
        stats: dict = None,
    ):
        row = self.get(audit_id)
        if not row:
            raise ValueError("Audit not found")
        name = row.name if name is None else name.strip()
        notes = row.notes if notes is None else (notes or "").strip()
        coverage_status = row.coverage_status if coverage_status is None else coverage_status
        current_stats = {
            "physical_rows": row.physical_rows,
            "voided_rows": row.voided_rows,
            "non_voided_rows": row.non_voided_rows,
            "applicable_dispositions": row.applicable_dispositions,
            "verified_dispositions": row.verified_dispositions,
            "unresolved_dispositions": row.unresolved_dispositions,
            "pending_review": row.pending_review,
            "unique_documents": row.unique_documents,
            "ad_book_range": row.ad_book_range,
            "coverage_pct": row.coverage_pct,
        }
        if stats:
            current_stats.update(stats)
        with self.db:
            self.db.execute(
                """UPDATE audits SET name=?, notes=?, coverage_status=?,
                   stats_json=?, updated_at=? WHERE id=?""",
                (name, notes, coverage_status, json.dumps(current_stats), _now(), audit_id),
            )
        # Keep workspace meta in sync for name/notes
        ws = GunBookWorkspace(row.db_path)
        try:
            ws.set_meta("name", name)
            ws.set_meta("notes", notes)
            if coverage_status is not None:
                ws.set_meta("coverage_status", coverage_status)
        finally:
            ws.close()

    def set_status(self, audit_id: str, status: str):
        if status not in ("active", "archived"):
            raise ValueError("status must be active or archived")
        with self.db:
            self.db.execute(
                "UPDATE audits SET status=?, updated_at=? WHERE id=?",
                (status, _now(), audit_id),
            )

    def rename(self, audit_id: str, new_name: str):
        if not (new_name or "").strip():
            raise ValueError("Name required")
        self.update_meta(audit_id, name=new_name.strip())

    def delete(self, audit_id: str):
        row = self.get(audit_id)
        if not row:
            return
        with self.db:
            self.db.execute("DELETE FROM audits WHERE id=?", (audit_id,))
        # Remove workspace DB only — never source PDFs
        try:
            Path(row.db_path).unlink(missing_ok=True)
        except OSError:
            pass
        last = self.get_pref("last_opened_audit_id")
        if last == audit_id:
            self.set_pref("last_opened_audit_id", "")

    def backup(self, audit_id: str) -> Path:
        row = self.get(audit_id)
        if not row:
            raise ValueError("Audit not found")
        src = Path(row.db_path)
        if not src.is_file():
            raise FileNotFoundError(src)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self.root / "backups" / f"{_safe_name(row.name)}_{audit_id[:8]}_{stamp}.sqlite3"
        shutil.copy2(src, dest)
        # Also write a tiny sidecar with registry fields for restore safety
        meta_path = dest.with_suffix(".json")
        meta_path.write_text(json.dumps(row.to_dict(), indent=2), encoding="utf-8")
        return dest

    def restore_backup(self, backup_db: str, new_name: str = None) -> AuditSummary:
        """Restore a backup into a NEW audit id so nothing is overwritten."""
        src = Path(backup_db)
        if not src.is_file():
            raise FileNotFoundError(src)
        meta = {}
        meta_path = src.with_suffix(".json")
        if meta_path.is_file():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}

        name = (new_name or meta.get("name") or src.stem).strip()
        store = (meta.get("store") or "PF1").upper()
        if store not in STORES:
            store = "PF1"
        start_date = meta.get("start_date") or "01/01/2020"
        end_date = meta.get("end_date") or "12/31/2099"
        notes = meta.get("notes") or f"Restored from backup {src.name}"

        created = self.create(name=name, store=store, start_date=start_date,
                              end_date=end_date, notes=notes)
        # Replace empty workspace DB with backup contents
        shutil.copy2(src, created.db_path)
        # Fix workspace meta id to the new audit id
        ws = GunBookWorkspace(created.db_path)
        try:
            ws.set_meta("audit_id", created.id)
            ws.set_meta("name", name)
            ws.set_meta("store", store)
            ws.refresh_registry_stats(self)
        finally:
            ws.close()
        return self.get(created.id)


class GunBookWorkspace:
    """One saved Gun Book Audit database."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(self.path))
        self.db.row_factory = sqlite3.Row
        self._migrate()

    def close(self):
        self.db.close()

    def _migrate(self):
        self.db.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE TABLE IF NOT EXISTS ad_sources (
                source_id TEXT PRIMARY KEY,
                path TEXT,
                filename TEXT,
                sha256 TEXT NOT NULL,
                file_size INTEGER,
                imported_at TEXT,
                parser_version TEXT,
                page_count INTEGER,
                record_count INTEGER
            );
            CREATE TABLE IF NOT EXISTS ad_records (
                record_id TEXT PRIMARY KEY,
                source_id TEXT NOT NULL,
                source_page INTEGER,
                source_row INTEGER,
                serial_number TEXT,
                manufacturer TEXT,
                model TEXT,
                caliber TEXT,
                firearm_type TEXT,
                acquisition_date TEXT,
                disposition_date TEXT,
                disposition_name TEXT,
                disposition_address TEXT,
                voided INTEGER NOT NULL DEFAULT 0,
                payload BLOB,
                FOREIGN KEY(source_id) REFERENCES ad_sources(source_id)
            );
            CREATE TABLE IF NOT EXISTS files (
                file_id TEXT PRIMARY KEY,
                path TEXT,
                filename TEXT,
                sha256 TEXT NOT NULL UNIQUE,
                file_size INTEGER,
                imported_at TEXT,
                batch_id TEXT,
                classification TEXT,
                parse_status TEXT,
                parser_version TEXT,
                payload BLOB,
                failure_reason TEXT
            );
            CREATE TABLE IF NOT EXISTS batches (
                batch_id TEXT PRIMARY KEY,
                imported_at TEXT,
                selected_count INTEGER,
                unique_new INTEGER,
                duplicates INTEGER,
                parsed_ok INTEGER,
                failed INTEGER,
                notes TEXT
            );
            CREATE TABLE IF NOT EXISTS reviews (
                review_id TEXT PRIMARY KEY,
                subject_type TEXT,
                subject_id TEXT,
                status TEXT,
                notes TEXT,
                updated_at TEXT,
                history_json TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_ad_disp ON ad_records(disposition_date);
            CREATE INDEX IF NOT EXISTS idx_ad_serial ON ad_records(serial_number);
            CREATE INDEX IF NOT EXISTS idx_files_sha ON files(sha256);
            """
        )
        # Ensure schema version stamped
        if not self.get_meta("schema_version"):
            self.set_meta("schema_version", str(SCHEMA_VERSION))
        self.db.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_meta(self, key: str, value: str):
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, str(value))
            )

    def initialize_meta(self, audit_id, name, store, start_date, end_date, notes=""):
        now = _now()
        pairs = {
            "audit_id": audit_id,
            "name": name,
            "store": store,
            "start_date": start_date,
            "end_date": end_date,
            "notes": notes,
            "created_at": now,
            "updated_at": now,
            "coverage_status": "Provisional — Coverage Not Confirmed",
            "schema_version": str(SCHEMA_VERSION),
            "mode": "gunbook_beta",
        }
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                list(pairs.items()),
            )

    def summary_from_meta(self) -> dict:
        return {
            "audit_id": self.get_meta("audit_id"),
            "name": self.get_meta("name"),
            "store": self.get_meta("store"),
            "start_date": self.get_meta("start_date"),
            "end_date": self.get_meta("end_date"),
            "notes": self.get_meta("notes"),
            "coverage_status": self.get_meta("coverage_status"),
        }

    @staticmethod
    def _parse_mdy(value: str):
        from datetime import datetime as _dt
        try:
            return _dt.strptime((value or "").strip(), "%m/%d/%Y").date()
        except Exception:
            return None

    def import_ad_book(self, pdf_path: str, progress=None) -> dict:
        """Parse A&D once (or reuse identical content hash) and store rows."""
        path = Path(pdf_path)
        if not path.is_file():
            raise FileNotFoundError(pdf_path)
        sha = file_sha256(str(path))
        existing = self.db.execute(
            "SELECT source_id, record_count FROM ad_sources WHERE sha256=?", (sha,)
        ).fetchone()
        if existing:
            return {
                "status": "duplicate_source",
                "source_id": existing["source_id"],
                "record_count": existing["record_count"],
                "message": "Identical A&D PDF already imported (matched by content hash).",
            }

        if progress:
            progress("Parsing A&D book…")
        from ad_book_parser import parse_ad_book
        records = parse_ad_book(str(path))
        source_id = uuid.uuid4().hex
        now = _now()
        page_count = 0
        try:
            import pdfplumber
            with pdfplumber.open(str(path)) as pdf:
                page_count = len(pdf.pages)
        except Exception:
            page_count = 0

        with self.db:
            self.db.execute(
                """INSERT INTO ad_sources(
                    source_id,path,filename,sha256,file_size,imported_at,
                    parser_version,page_count,record_count
                ) VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    source_id,
                    str(path.resolve()),
                    path.name,
                    sha,
                    path.stat().st_size,
                    now,
                    PARSER_CACHE_PREFIX.rstrip(":"),
                    page_count,
                    len(records),
                ),
            )
            rows = []
            for idx, r in enumerate(records):
                rid = f"{source_id}:{getattr(r, 'source_page', 0)}:{getattr(r, 'source_row', idx)}"
                rows.append(
                    (
                        rid,
                        source_id,
                        int(getattr(r, "source_page", 0) or 0),
                        int(getattr(r, "source_row", idx) or idx),
                        getattr(r, "serial_number", "") or "",
                        getattr(r, "manufacturer", "") or "",
                        getattr(r, "model", "") or "",
                        getattr(r, "caliber", "") or "",
                        getattr(r, "firearm_type", "") or "",
                        # Bravo A&D uses receipt_date for acquisition into inventory.
                        getattr(r, "receipt_date", None) or getattr(r, "acquisition_date", "") or "",
                        getattr(r, "disposition_date", "") or "",
                        getattr(r, "disposition_name", "") or "",
                        getattr(r, "disposition_address", "") or "",
                        1 if getattr(r, "voided", False) else 0,
                        pickle.dumps(r, protocol=pickle.HIGHEST_PROTOCOL),
                    )
                )
            self.db.executemany(
                """INSERT OR REPLACE INTO ad_records(
                    record_id,source_id,source_page,source_row,serial_number,
                    manufacturer,model,caliber,firearm_type,acquisition_date,
                    disposition_date,disposition_name,disposition_address,voided,payload
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                rows,
            )
        self.set_meta("updated_at", now)
        self.set_meta("coverage_status", "Provisional — Coverage Not Confirmed")

        counts = self.compute_ad_counts()
        return {
            "status": "imported",
            "source_id": source_id,
            "record_count": len(records),
            "counts": counts,
            "message": f"Imported {len(records)} physical A&D rows.",
        }

    def compute_ad_counts(self) -> dict:
        start = self._parse_mdy(self.get_meta("start_date"))
        end = self._parse_mdy(self.get_meta("end_date"))
        rows = self.db.execute("SELECT * FROM ad_records").fetchall()
        physical = len(rows)
        voided = sum(1 for r in rows if r["voided"])
        non_voided = physical - voided
        no_disp = 0
        outside = 0
        applicable = 0
        disp_dates = []
        for r in rows:
            if r["voided"]:
                continue
            d = self._parse_mdy(r["disposition_date"] or "")
            if not d:
                no_disp += 1
                continue
            disp_dates.append(d)
            if start and end and (d < start or d > end):
                outside += 1
            else:
                applicable += 1
        ad_range = ""
        if disp_dates:
            ad_range = f"{min(disp_dates).strftime('%m/%d/%Y')} – {max(disp_dates).strftime('%m/%d/%Y')}"
        # Also prefer header range from first payload if present
        if rows:
            try:
                first = pickle.loads(rows[0]["payload"])
                hs = getattr(first, "disposed_between_start", "") or ""
                he = getattr(first, "disposed_between_end", "") or ""
                if hs and he:
                    ad_range = f"{hs} – {he}"
            except Exception:
                pass
        coverage_warning = ""
        if start and end and disp_dates:
            if start < min(disp_dates) or end > max(disp_dates):
                coverage_warning = (
                    "Selected audit period extends beyond dates found in imported A&D dispositions."
                )
        return {
            "physical_rows": physical,
            "voided_rows": voided,
            "non_voided_rows": non_voided,
            "records_without_dispositions": no_disp,
            "dispositions_outside_period": outside,
            "applicable_dispositions": applicable,
            "verified_dispositions": 0,  # Phase 5
            "unresolved_dispositions": applicable,  # until docs matched
            "ad_book_range": ad_range,
            "coverage_pct": 0.0,
            "coverage_warning": coverage_warning,
            "unique_documents": self.db.execute("SELECT COUNT(*) c FROM files").fetchone()["c"],
            "pending_review": 0,
        }

    def refresh_registry_stats(self, registry: AuditRegistry):
        counts = self.compute_ad_counts()
        audit_id = self.get_meta("audit_id")
        if not audit_id:
            return counts
        registry.update_meta(
            audit_id,
            coverage_status=self.get_meta("coverage_status"),
            stats={
                "physical_rows": counts["physical_rows"],
                "voided_rows": counts["voided_rows"],
                "non_voided_rows": counts["non_voided_rows"],
                "applicable_dispositions": counts["applicable_dispositions"],
                "verified_dispositions": counts["verified_dispositions"],
                "unresolved_dispositions": counts["unresolved_dispositions"],
                "pending_review": counts["pending_review"],
                "unique_documents": counts["unique_documents"],
                "ad_book_range": counts["ad_book_range"],
                "coverage_pct": counts["coverage_pct"],
            },
        )
        return counts

    def import_documents(self, paths: list[str], progress=None) -> dict:
        """Register 4473/attachment PDFs by content hash (Phase 3 ingest).

        Stores file identity for the master workspace so the same PDF is not
        re-added across sessions. Call parse_registered_documents() afterward
        to classify / extract txn + transfer date for range filtering.
        """
        batch_id = uuid.uuid4().hex
        now = _now()
        unique_new = 0
        duplicates = 0
        failed = 0
        notes = []
        selected = [p for p in (paths or []) if p]
        with self.db:
            self.db.execute(
                """INSERT INTO batches(
                    batch_id,imported_at,selected_count,unique_new,duplicates,parsed_ok,failed,notes
                ) VALUES (?,?,?,?,?,?,?,?)""",
                (batch_id, now, len(selected), 0, 0, 0, 0, ""),
            )
            for raw in selected:
                path = Path(raw)
                if progress:
                    progress(f"Hashing {path.name}…")
                try:
                    if not path.is_file():
                        failed += 1
                        notes.append(f"missing:{path.name}")
                        continue
                    sha = file_sha256(str(path))
                    existing = self.db.execute(
                        "SELECT file_id,filename FROM files WHERE sha256=?", (sha,)
                    ).fetchone()
                    if existing:
                        duplicates += 1
                        notes.append(f"duplicate:{path.name}")
                        continue
                    file_id = uuid.uuid4().hex
                    self.db.execute(
                        """INSERT INTO files(
                            file_id,path,filename,sha256,file_size,imported_at,
                            batch_id,classification,parse_status,parser_version,
                            payload,failure_reason
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (
                            file_id,
                            str(path.resolve()),
                            path.name,
                            sha,
                            path.stat().st_size,
                            now,
                            batch_id,
                            "document",
                            "registered",
                            PARSER_CACHE_PREFIX.rstrip(":"),
                            None,
                            "",
                        ),
                    )
                    unique_new += 1
                except Exception as exc:
                    failed += 1
                    notes.append(f"failed:{path.name}:{exc}")
            self.db.execute(
                """UPDATE batches SET unique_new=?, duplicates=?, parsed_ok=?, failed=?, notes=?
                   WHERE batch_id=?""",
                (unique_new, duplicates, unique_new, failed, "; ".join(notes)[:2000], batch_id),
            )
        self.set_meta("updated_at", now)
        return {
            "status": "imported",
            "batch_id": batch_id,
            "selected_count": len(selected),
            "unique_new": unique_new,
            "duplicates": duplicates,
            "failed": failed,
            "message": (
                f"Added {unique_new} new document(s)"
                + (f", {duplicates} duplicate(s) skipped" if duplicates else "")
                + (f", {failed} failed" if failed else "")
                + "."
            ),
        }

    def list_documents(self, limit: int = 200) -> list[dict]:
        rows = self.db.execute(
            """SELECT file_id,filename,path,sha256,imported_at,file_size,batch_id,
                      classification,parse_status,failure_reason
               FROM files ORDER BY imported_at DESC LIMIT ?""",
            (int(limit),),
        ).fetchall()
        return [dict(r) for r in rows]

    def parse_registered_documents(self, progress=None, force: bool = False) -> dict:
        """Phase 3: classify + lightly parse registered docs (local only).

        Extracts transaction # and Box 36 date when possible, marks
        in-range / outside-range / unreadable / non-4473. Does NOT run
        compliance audits or change Actual/Potential Error rules.
        """
        from batch_filter import _classify_by_filename, is_likely_4473, is_likely_form4

        start = self._parse_mdy(self.get_meta("start_date"))
        end = self._parse_mdy(self.get_meta("end_date"))
        rows = self.db.execute(
            "SELECT file_id,path,filename,parse_status FROM files ORDER BY imported_at"
        ).fetchall()
        parsed_ok = 0
        outside = 0
        unreadable = 0
        non_4473 = 0
        failed = 0
        skipped_already = 0
        for i, row in enumerate(rows, 1):
            if progress:
                progress(f"Parsing registered docs {i}/{len(rows)}: {row['filename']}")
            status = (row["parse_status"] or "").strip().lower()
            if status not in ("", "registered", "failed") and not force:
                skipped_already += 1
                continue
            path = row["path"] or ""
            filename = row["filename"] or ""
            try:
                kind = _classify_by_filename(filename)
                if kind in ("junk", "ad_book", "3310"):
                    with self.db:
                        self.db.execute(
                            """UPDATE files SET classification=?, parse_status=?,
                               parser_version=?, payload=NULL, failure_reason=?
                               WHERE file_id=?""",
                            (kind or "other", "skipped_non_4473",
                             PARSER_CACHE_PREFIX.rstrip(":"),
                             f"filename_class:{kind}", row["file_id"]),
                        )
                    non_4473 += 1
                    continue
                if kind == "form4" or (path and is_likely_form4(path)):
                    with self.db:
                        self.db.execute(
                            """UPDATE files SET classification=?, parse_status=?,
                               parser_version=?, payload=NULL, failure_reason=?
                               WHERE file_id=?""",
                            ("form4", "skipped_form4",
                             PARSER_CACHE_PREFIX.rstrip(":"), "", row["file_id"]),
                        )
                    non_4473 += 1
                    continue
                if kind == "supporting":
                    with self.db:
                        self.db.execute(
                            """UPDATE files SET classification=?, parse_status=?,
                               parser_version=?, payload=NULL, failure_reason=?
                               WHERE file_id=?""",
                            ("supporting", "supporting_sheet",
                             PARSER_CACHE_PREFIX.rstrip(":"), "", row["file_id"]),
                        )
                    non_4473 += 1
                    continue
                if path and not is_likely_4473(path) and kind != "4473":
                    with self.db:
                        self.db.execute(
                            """UPDATE files SET classification=?, parse_status=?,
                               parser_version=?, payload=NULL, failure_reason=?
                               WHERE file_id=?""",
                            ("unknown", "skipped_non_4473",
                             PARSER_CACHE_PREFIX.rstrip(":"),
                             "content_not_4473", row["file_id"]),
                        )
                    non_4473 += 1
                    continue

                from form4473_parser import parse_4473
                form = parse_4473(path)
                if getattr(form, "skipped_unreadable", False):
                    with self.db:
                        self.db.execute(
                            """UPDATE files SET classification=?, parse_status=?,
                               parser_version=?, payload=NULL, failure_reason=?
                               WHERE file_id=?""",
                            ("4473_scan", "unreadable",
                             PARSER_CACHE_PREFIX.rstrip(":"),
                             getattr(form, "unreadable_reason", "") or "no_text",
                             row["file_id"]),
                        )
                    unreadable += 1
                    continue

                txn = (getattr(form, "transaction_number", "") or "").strip().upper()
                box36 = (getattr(form, "box36_date_transferred", "") or "").strip()
                box36_date = self._parse_mdy(box36)
                in_range = True
                parse_status = "parsed_in_range"
                if start and end and box36_date and (box36_date < start or box36_date > end):
                    in_range = False
                    parse_status = "parsed_outside_range"
                    outside += 1
                else:
                    parsed_ok += 1

                # Local workspace only — keep operational fields, not buyer PII.
                serials = []
                for fl in getattr(form, "firearms", []) or []:
                    sn = (getattr(fl, "serial_number", "") or "").strip()
                    if sn:
                        serials.append(sn)
                payload = {
                    "transaction_number": txn,
                    "box36_date": box36,
                    "in_range": in_range,
                    "firearm_count": len(getattr(form, "firearms", []) or []),
                    "serials": serials,
                    "scenario_hint": "outside_range" if not in_range else "in_range",
                }
                with self.db:
                    self.db.execute(
                        """UPDATE files SET classification=?, parse_status=?,
                           parser_version=?, payload=?, failure_reason=?
                           WHERE file_id=?""",
                        (
                            "4473",
                            parse_status,
                            PARSER_CACHE_PREFIX.rstrip(":"),
                            pickle.dumps(payload, protocol=pickle.HIGHEST_PROTOCOL),
                            "",
                            row["file_id"],
                        ),
                    )
            except Exception as exc:
                failed += 1
                with self.db:
                    self.db.execute(
                        """UPDATE files SET parse_status=?, parser_version=?,
                           failure_reason=? WHERE file_id=?""",
                        ("failed", PARSER_CACHE_PREFIX.rstrip(":"),
                         str(exc)[:500], row["file_id"]),
                    )

        self.set_meta("updated_at", _now())
        counts = self.compute_ad_counts()
        return {
            "status": "parsed",
            "total": len(rows),
            "parsed_in_range": parsed_ok,
            "parsed_outside_range": outside,
            "unreadable": unreadable,
            "non_4473": non_4473,
            "failed": failed,
            "already_parsed": skipped_already,
            "counts": counts,
            "message": (
                f"Parsed {parsed_ok} in-range, {outside} outside date range, "
                f"{unreadable} unreadable/scan, {non_4473} non-4473, {failed} failed"
                + (f", {skipped_already} already parsed" if skipped_already else "")
                + "."
            ),
        }

    def list_ad_sources(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT source_id,filename,path,sha256,imported_at,page_count,record_count FROM ad_sources ORDER BY imported_at"
        ).fetchall()
        return [dict(r) for r in rows]
