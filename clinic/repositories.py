"""Repository interfaces and their SQLite implementations.

Services depend only on the abstract classes (dependency inversion), so unit
tests replace them with mocks and the storage can later move to PostgreSQL by
adding new implementations.
"""
from __future__ import annotations

import sqlite3
from abc import ABC, abstractmethod
from datetime import date, datetime, time, timedelta
from typing import List, Optional

from .database import Database
from .models import (
    Appointment,
    AppointmentStatus,
    Doctor,
    Invoice,
    Message,
    Patient,
    SlotUnavailableError,
    ValidationError,
)


# =========================================================================== interfaces
class PatientRepository(ABC):
    @abstractmethod
    def add(self, patient: Patient) -> Patient: ...

    @abstractmethod
    def update(self, patient: Patient) -> None: ...

    @abstractmethod
    def get(self, patient_id: int) -> Optional[Patient]: ...

    @abstractmethod
    def search(self, text: str) -> List[Patient]: ...

    @abstractmethod
    def list_all(self) -> List[Patient]: ...


class DoctorRepository(ABC):
    @abstractmethod
    def add(self, doctor: Doctor) -> Doctor: ...

    @abstractmethod
    def update(self, doctor: Doctor) -> None: ...

    @abstractmethod
    def get(self, doctor_id: int) -> Optional[Doctor]: ...

    @abstractmethod
    def list_all(self) -> List[Doctor]: ...

    @abstractmethod
    def add_leave(self, doctor_id: int, day: date) -> None: ...


class AppointmentRepository(ABC):
    @abstractmethod
    def add(self, appointment: Appointment) -> Appointment: ...

    @abstractmethod
    def update(self, appointment: Appointment) -> None: ...

    @abstractmethod
    def get(self, appointment_id: int) -> Optional[Appointment]: ...

    @abstractmethod
    def list_for_doctor_on(self, doctor_id: int, day: date) -> List[Appointment]: ...

    @abstractmethod
    def list_on(self, day: date) -> List[Appointment]: ...


class InvoiceRepository(ABC):
    @abstractmethod
    def add(self, invoice: Invoice) -> Invoice: ...

    @abstractmethod
    def update(self, invoice: Invoice) -> None: ...

    @abstractmethod
    def get(self, invoice_id: int) -> Optional[Invoice]: ...

    @abstractmethod
    def get_by_appointment(self, appointment_id: int) -> Optional[Invoice]: ...

    @abstractmethod
    def list_all(self) -> List[Invoice]: ...


class MessageRepository(ABC):
    @abstractmethod
    def add(self, message: Message) -> Message: ...

    @abstractmethod
    def list_recent(self, limit: int = 50) -> List[Message]: ...


# =========================================================================== SQLite
def _patient(row: sqlite3.Row) -> Patient:
    return Patient(
        id=row["id"],
        name=row["name"],
        dob=date.fromisoformat(row["dob"]),
        phone=row["phone"],
        email=row["email"],
        has_insurance=bool(row["has_insurance"]),
        preferred_channel=row["preferred_channel"],
    )


class SqlitePatientRepository(PatientRepository):
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, patient: Patient) -> Patient:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO patients (name, dob, phone, email, has_insurance, preferred_channel)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (patient.name, patient.dob.isoformat(), patient.phone, patient.email,
                 int(patient.has_insurance), patient.preferred_channel),
            )
        patient.id = cur.lastrowid
        return patient

    def update(self, patient: Patient) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE patients SET name=?, dob=?, phone=?, email=?, has_insurance=?,"
                " preferred_channel=? WHERE id=?",
                (patient.name, patient.dob.isoformat(), patient.phone, patient.email,
                 int(patient.has_insurance), patient.preferred_channel, patient.id),
            )

    def get(self, patient_id: int) -> Optional[Patient]:
        row = self.db.query_one("SELECT * FROM patients WHERE id=?", (patient_id,))
        return _patient(row) if row else None

    def search(self, text: str) -> List[Patient]:
        pattern = f"%{text}%"
        rows = self.db.query(
            "SELECT * FROM patients WHERE name LIKE ? OR phone LIKE ? ORDER BY name",
            (pattern, pattern),
        )
        return [_patient(r) for r in rows]

    def list_all(self) -> List[Patient]:
        return [_patient(r) for r in self.db.query("SELECT * FROM patients ORDER BY name")]


class SqliteDoctorRepository(DoctorRepository):
    def __init__(self, db: Database) -> None:
        self.db = db

    def _load(self, row: sqlite3.Row) -> Doctor:
        hours = {
            h["weekday"]: (time.fromisoformat(h["start_time"]), time.fromisoformat(h["end_time"]))
            for h in self.db.query(
                "SELECT * FROM doctor_hours WHERE doctor_id=?", (row["id"],)
            )
        }
        leave = {
            date.fromisoformat(r["day"])
            for r in self.db.query("SELECT day FROM doctor_leave WHERE doctor_id=?", (row["id"],))
        }
        return Doctor(
            id=row["id"],
            name=row["name"],
            specialisation=row["specialisation"],
            base_fee=row["base_fee"],
            working_hours=hours,
            leave_days=leave,
        )

    @staticmethod
    def _write_hours(conn: sqlite3.Connection, doctor: Doctor) -> None:
        conn.execute("DELETE FROM doctor_hours WHERE doctor_id=?", (doctor.id,))
        conn.executemany(
            "INSERT INTO doctor_hours (doctor_id, weekday, start_time, end_time) VALUES (?,?,?,?)",
            [
                (doctor.id, wd, s.strftime("%H:%M"), e.strftime("%H:%M"))
                for wd, (s, e) in sorted(doctor.working_hours.items())
            ],
        )

    def add(self, doctor: Doctor) -> Doctor:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO doctors (name, specialisation, base_fee) VALUES (?, ?, ?)",
                (doctor.name, doctor.specialisation, doctor.base_fee),
            )
            doctor.id = cur.lastrowid
            self._write_hours(conn, doctor)
        return doctor

    def update(self, doctor: Doctor) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE doctors SET name=?, specialisation=?, base_fee=? WHERE id=?",
                (doctor.name, doctor.specialisation, doctor.base_fee, doctor.id),
            )
            self._write_hours(conn, doctor)

    def get(self, doctor_id: int) -> Optional[Doctor]:
        row = self.db.query_one("SELECT * FROM doctors WHERE id=?", (doctor_id,))
        return self._load(row) if row else None

    def list_all(self) -> List[Doctor]:
        return [self._load(r) for r in self.db.query("SELECT * FROM doctors ORDER BY name")]

    def add_leave(self, doctor_id: int, day: date) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO doctor_leave (doctor_id, day) VALUES (?, ?)",
                (doctor_id, day.isoformat()),
            )


def _appointment(row: sqlite3.Row) -> Appointment:
    return Appointment(
        id=row["id"],
        patient_id=row["patient_id"],
        doctor_id=row["doctor_id"],
        start=datetime.fromisoformat(row["start_at"]),
        end=datetime.fromisoformat(row["end_at"]),
        status=AppointmentStatus(row["status"]),
    )


def _translate_integrity_error(exc: sqlite3.IntegrityError) -> Exception:
    if "UNIQUE" in str(exc):
        return SlotUnavailableError("This doctor already has an appointment at that time")
    return ValidationError("Unknown patient or doctor")


class SqliteAppointmentRepository(AppointmentRepository):
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, appointment: Appointment) -> Appointment:
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    "INSERT INTO appointments (patient_id, doctor_id, start_at, end_at, status)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (appointment.patient_id, appointment.doctor_id,
                     appointment.start.isoformat(), appointment.end.isoformat(),
                     appointment.status.value),
                )
        except sqlite3.IntegrityError as exc:
            raise _translate_integrity_error(exc) from exc
        appointment.id = cur.lastrowid
        return appointment

    def update(self, appointment: Appointment) -> None:
        try:
            with self.db.transaction() as conn:
                conn.execute(
                    "UPDATE appointments SET start_at=?, end_at=?, status=? WHERE id=?",
                    (appointment.start.isoformat(), appointment.end.isoformat(),
                     appointment.status.value, appointment.id),
                )
        except sqlite3.IntegrityError as exc:
            raise _translate_integrity_error(exc) from exc

    def get(self, appointment_id: int) -> Optional[Appointment]:
        row = self.db.query_one("SELECT * FROM appointments WHERE id=?", (appointment_id,))
        return _appointment(row) if row else None

    def list_for_doctor_on(self, doctor_id: int, day: date) -> List[Appointment]:
        start = datetime.combine(day, time.min)
        rows = self.db.query(
            "SELECT * FROM appointments WHERE doctor_id=? AND start_at >= ? AND start_at < ?"
            " ORDER BY start_at",
            (doctor_id, start.isoformat(), (start + timedelta(days=1)).isoformat()),
        )
        return [_appointment(r) for r in rows]

    def list_on(self, day: date) -> List[Appointment]:
        start = datetime.combine(day, time.min)
        rows = self.db.query(
            "SELECT * FROM appointments WHERE start_at >= ? AND start_at < ? ORDER BY start_at",
            (start.isoformat(), (start + timedelta(days=1)).isoformat()),
        )
        return [_appointment(r) for r in rows]


def _invoice(row: sqlite3.Row) -> Invoice:
    return Invoice(
        id=row["id"],
        appointment_id=row["appointment_id"],
        base_fee=row["base_fee"],
        amount=row["amount"],
        pricing_rule=row["pricing_rule"],
        paid=bool(row["paid"]),
        payment_ref=row["payment_ref"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


class SqliteInvoiceRepository(InvoiceRepository):
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, invoice: Invoice) -> Invoice:
        try:
            with self.db.transaction() as conn:
                cur = conn.execute(
                    "INSERT INTO invoices (appointment_id, base_fee, amount, pricing_rule, paid,"
                    " payment_ref, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (invoice.appointment_id, invoice.base_fee, invoice.amount,
                     invoice.pricing_rule, int(invoice.paid), invoice.payment_ref,
                     invoice.created_at.isoformat(timespec="seconds")),
                )
        except sqlite3.IntegrityError as exc:
            raise ValidationError("This appointment already has an invoice") from exc
        invoice.id = cur.lastrowid
        return invoice

    def update(self, invoice: Invoice) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE invoices SET amount=?, pricing_rule=?, paid=?, payment_ref=? WHERE id=?",
                (invoice.amount, invoice.pricing_rule, int(invoice.paid), invoice.payment_ref,
                 invoice.id),
            )

    def get(self, invoice_id: int) -> Optional[Invoice]:
        row = self.db.query_one("SELECT * FROM invoices WHERE id=?", (invoice_id,))
        return _invoice(row) if row else None

    def get_by_appointment(self, appointment_id: int) -> Optional[Invoice]:
        row = self.db.query_one(
            "SELECT * FROM invoices WHERE appointment_id=?", (appointment_id,)
        )
        return _invoice(row) if row else None

    def list_all(self) -> List[Invoice]:
        return [_invoice(r) for r in self.db.query("SELECT * FROM invoices ORDER BY id DESC")]


class SqliteMessageRepository(MessageRepository):
    def __init__(self, db: Database) -> None:
        self.db = db

    def add(self, message: Message) -> Message:
        with self.db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO messages (channel, recipient, body, sent_at) VALUES (?, ?, ?, ?)",
                (message.channel, message.recipient, message.body,
                 message.sent_at.isoformat(timespec="seconds")),
            )
        message.id = cur.lastrowid
        return message

    def list_recent(self, limit: int = 50) -> List[Message]:
        rows = self.db.query("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,))
        return [
            Message(id=r["id"], channel=r["channel"], recipient=r["recipient"], body=r["body"],
                    sent_at=datetime.fromisoformat(r["sent_at"]))
            for r in rows
        ]
