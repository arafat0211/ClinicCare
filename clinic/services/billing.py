"""M4 Billing: invoice on completion and record payment (FR4, US4).

``BillingService`` is the CONTEXT of the Strategy pattern. Payment goes through
the ``PaymentGateway`` interface, so tests replace it with a mock and a real
provider can be plugged in later.
"""
from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from typing import List, Optional

from ..models import (
    AppointmentStatus,
    Invoice,
    NotFoundError,
    PaymentError,
    ValidationError,
)
from ..pricing import PricingStrategy, cheapest_strategy
from ..repositories import (
    AppointmentRepository,
    DoctorRepository,
    InvoiceRepository,
    PatientRepository,
)


class PaymentGateway(ABC):
    @abstractmethod
    def charge(self, amount: float, reference: str) -> str:
        """Charge ``amount`` and return a transaction id; raise PaymentError on failure."""


class SimulatedPaymentGateway(PaymentGateway):
    """Stand-in for a card/mobile-money provider (no money moves)."""

    def charge(self, amount: float, reference: str) -> str:
        if amount <= 0:
            raise PaymentError("Amount must be positive")
        return f"SIM-{uuid.uuid4().hex[:10].upper()}"


class BillingService:
    def __init__(self, invoices: InvoiceRepository, appointments: AppointmentRepository,
                 patients: PatientRepository, doctors: DoctorRepository,
                 gateway: PaymentGateway, strategy: Optional[PricingStrategy] = None) -> None:
        self.invoices = invoices
        self.appointments = appointments
        self.patients = patients
        self.doctors = doctors
        self.gateway = gateway
        self._strategy = strategy  # None = choose the cheapest applicable rule

    def set_strategy(self, strategy: Optional[PricingStrategy]) -> None:
        self._strategy = strategy

    def create_invoice(self, appointment_id: int,
                       strategy: Optional[PricingStrategy] = None) -> Invoice:
        appointment = self.appointments.get(appointment_id)
        if appointment is None:
            raise NotFoundError(f"Appointment {appointment_id} not found")
        if appointment.status is not AppointmentStatus.COMPLETED:
            raise ValidationError("Only completed appointments can be invoiced")
        if self.invoices.get_by_appointment(appointment_id) is not None:
            raise ValidationError(f"Appointment {appointment_id} already has an invoice")
        patient = self.patients.get(appointment.patient_id)
        doctor = self.doctors.get(appointment.doctor_id)
        if patient is None or doctor is None:
            raise NotFoundError("Patient or doctor for this appointment no longer exists")

        visit_day = appointment.start.date()
        rule = strategy or self._strategy or cheapest_strategy(doctor.base_fee, patient, visit_day)
        amount = rule.calculate(doctor.base_fee, patient, visit_day)
        invoice = Invoice(appointment_id=appointment_id, base_fee=doctor.base_fee,
                          amount=amount, pricing_rule=rule.name)
        return self.invoices.add(invoice)

    def reprice(self, invoice_id: int, strategy: PricingStrategy) -> Invoice:
        """Apply a different rule to an unpaid invoice (receptionist override)."""
        invoice = self.get(invoice_id)
        if invoice.paid:
            raise PaymentError("A paid invoice cannot be repriced")
        appointment = self.appointments.get(invoice.appointment_id)
        patient = self.patients.get(appointment.patient_id)
        invoice.amount = strategy.calculate(invoice.base_fee, patient, appointment.start.date())
        invoice.pricing_rule = strategy.name
        self.invoices.update(invoice)
        return invoice

    def record_payment(self, invoice_id: int) -> Invoice:
        invoice = self.get(invoice_id)
        if invoice.paid:
            raise PaymentError(f"Invoice {invoice_id} is already paid")
        ref = "NO-CHARGE" if invoice.amount == 0 else self.gateway.charge(
            invoice.amount, f"INV-{invoice.id}")
        invoice.mark_paid(ref)
        self.invoices.update(invoice)
        return invoice

    def get(self, invoice_id: int) -> Invoice:
        invoice = self.invoices.get(invoice_id)
        if invoice is None:
            raise NotFoundError(f"Invoice {invoice_id} not found")
        return invoice

    def list_all(self) -> List[Invoice]:
        return self.invoices.list_all()
