"""SQLite connection and schema.

One connection is shared and guarded by a lock; every write goes through
``transaction()`` so it is committed atomically or rolled back (NFR2).
"""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, List, Sequence

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    name              TEXT    NOT NULL,
    dob               TEXT    NOT NULL,
    phone             TEXT    NOT NULL,
    email             TEXT    NOT NULL DEFAULT '',
    has_insurance     INTEGER NOT NULL DEFAULT 0,
    preferred_channel TEXT    NOT NULL DEFAULT 'sms'
);
CREATE INDEX IF NOT EXISTS ix_patients_name  ON patients(name);
CREATE INDEX IF NOT EXISTS ix_patients_phone ON patients(phone);

CREATE TABLE IF NOT EXISTS doctors (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    specialisation TEXT NOT NULL,
    base_fee       REAL NOT NULL CHECK (base_fee >= 0)
);

CREATE TABLE IF NOT EXISTS doctor_hours (
    doctor_id  INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    weekday    INTEGER NOT NULL CHECK (weekday BETWEEN 0 AND 6),
    start_time TEXT    NOT NULL,
    end_time   TEXT    NOT NULL,
    PRIMARY KEY (doctor_id, weekday)
);

CREATE TABLE IF NOT EXISTS doctor_leave (
    doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    day       TEXT    NOT NULL,
    PRIMARY KEY (doctor_id, day)
);

CREATE TABLE IF NOT EXISTS appointments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES patients(id),
    doctor_id  INTEGER NOT NULL REFERENCES doctors(id),
    start_at   TEXT    NOT NULL,
    end_at     TEXT    NOT NULL,
    status     TEXT    NOT NULL
);
-- A doctor slot can be held by only one non-cancelled appointment (FR3).
CREATE UNIQUE INDEX IF NOT EXISTS ux_appointments_doctor_slot
    ON appointments(doctor_id, start_at) WHERE status <> 'CANCELLED';
CREATE INDEX IF NOT EXISTS ix_appointments_doctor_start ON appointments(doctor_id, start_at);
CREATE INDEX IF NOT EXISTS ix_appointments_start        ON appointments(start_at);

CREATE TABLE IF NOT EXISTS invoices (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    appointment_id INTEGER NOT NULL UNIQUE REFERENCES appointments(id),
    base_fee       REAL    NOT NULL,
    amount         REAL    NOT NULL,
    pricing_rule   TEXT    NOT NULL,
    paid           INTEGER NOT NULL DEFAULT 0,
    payment_ref    TEXT    NOT NULL DEFAULT '',
    created_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    channel   TEXT NOT NULL,
    recipient TEXT NOT NULL,
    body      TEXT NOT NULL,
    sent_at   TEXT NOT NULL
);
"""


class Database:
    """Thin wrapper around one SQLite connection."""

    def __init__(self, path: str = ":memory:") -> None:
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA synchronous = FULL")
        if path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run the block in one transaction: commit on success, roll back on error."""
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def query(self, sql: str, params: Sequence = ()) -> List[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: Sequence = ()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def close(self) -> None:
        with self._lock:
            self._conn.close()
