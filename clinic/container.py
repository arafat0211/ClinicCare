"""Composition root: the only place that knows the concrete classes.

Swapping SQLite for PostgreSQL, the simulated gateway for a real one, or
adding an observer happens here, without touching the services.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Optional

from .database import Database
from .notifications import available_channels, build_creators
from .observers import AuditLogObserver, InvoiceObserver, NotificationObserver
from .repositories import (
    SqliteAppointmentRepository,
    SqliteDoctorRepository,
    SqliteInvoiceRepository,
    SqliteMessageRepository,
    SqlitePatientRepository,
)
from .services.appointments import AppointmentService
from .services.billing import BillingService, PaymentGateway, SimulatedPaymentGateway
from .services.doctors import DoctorService
from .services.patients import PatientService


@dataclass
class Container:
    db: Database
    patients: PatientService
    doctors: DoctorService
    appointments: AppointmentService
    billing: BillingService
    outbox: SqliteMessageRepository


def build_container(db_path: str = ":memory:", gateway: Optional[PaymentGateway] = None,
                    clock: Callable[[], datetime] = datetime.now,
                    slot_minutes: int = 30) -> Container:
    db = Database(db_path)
    patient_repo = SqlitePatientRepository(db)
    doctor_repo = SqliteDoctorRepository(db)
    appointment_repo = SqliteAppointmentRepository(db)
    invoice_repo = SqliteInvoiceRepository(db)
    outbox = SqliteMessageRepository(db)

    billing = BillingService(invoice_repo, appointment_repo, patient_repo, doctor_repo,
                             gateway or SimulatedPaymentGateway())
    appointments = AppointmentService(appointment_repo, doctor_repo, patient_repo,
                                      slot_minutes=slot_minutes, clock=clock)
    appointments.attach(NotificationObserver(build_creators(outbox)))
    appointments.attach(InvoiceObserver(billing))
    appointments.attach(AuditLogObserver())

    return Container(
        db=db,
        patients=PatientService(patient_repo, channels=available_channels()),
        doctors=DoctorService(doctor_repo, appointment_repo),
        appointments=appointments,
        billing=billing,
        outbox=outbox,
    )
