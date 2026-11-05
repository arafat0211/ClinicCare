"""Domain entities and business-rule errors for ClinicCare.

This module has no database, network or UI code, so every rule here can be
unit-tested directly.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time
from enum import Enum
from typing import Dict, Optional, Set, Tuple

SENIOR_AGE = 60


# --------------------------------------------------------------------------- errors
class DomainError(Exception):
    """Base class for every business-rule violation shown to the user."""


class ValidationError(DomainError):
    """Input data is invalid."""


class NotFoundError(DomainError):
    """A requested record does not exist."""


class SlotUnavailableError(DomainError):
    """Slot is in the past, outside working hours, on leave, or already booked."""


class InvalidTransitionError(DomainError):
    """An appointment cannot move to the requested status."""


class PaymentError(DomainError):
    """Payment was rejected or the invoice is already paid."""


# --------------------------------------------------------------------------- patient
@dataclass
class Patient:
    name: str
    dob: date
    phone: str
    email: str = ""
    has_insurance: bool = False
    preferred_channel: str = "sms"
    id: Optional[int] = None

    def age_on(self, day: date) -> int:
        years = day.year - self.dob.year
        if (day.month, day.day) < (self.dob.month, self.dob.day):
            years -= 1
        return years

    def is_senior(self, today: Optional[date] = None) -> bool:
        return self.age_on(today or date.today()) >= SENIOR_AGE

    def contact_for(self, channel: str) -> str:
        """Return the address used for a channel (email address or phone number)."""
        return self.email if channel == "email" else self.phone


# --------------------------------------------------------------------------- doctor
WorkingHours = Dict[int, Tuple[time, time]]  # weekday (0 = Monday) -> (start, end)


@dataclass
class Doctor:
    name: str
    specialisation: str
    base_fee: float
    working_hours: WorkingHours = field(default_factory=dict)
    leave_days: Set[date] = field(default_factory=set)
    id: Optional[int] = None

    def is_on_leave(self, day: date) -> bool:
        return day in self.leave_days

    def is_available(self, start: datetime, end: datetime) -> bool:
        """True when [start, end) lies inside working hours on a non-leave day."""
        if end <= start or start.date() != end.date():
            return False
        if self.is_on_leave(start.date()):
            return False
        hours = self.working_hours.get(start.weekday())
        if hours is None:
            return False
        opens, closes = hours
        return opens <= start.time() and end.time() <= closes


# --------------------------------------------------------------------------- appointment
class AppointmentStatus(str, Enum):
    SCHEDULED = "SCHEDULED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


_ALLOWED_TRANSITIONS = {
    AppointmentStatus.SCHEDULED: {AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED},
    AppointmentStatus.COMPLETED: set(),
    AppointmentStatus.CANCELLED: set(),
}


@dataclass
class Appointment:
    patient_id: int
    doctor_id: int
    start: datetime
    end: datetime
    status: AppointmentStatus = AppointmentStatus.SCHEDULED
    id: Optional[int] = None

    def _move_to(self, new_status: AppointmentStatus) -> None:
        if new_status not in _ALLOWED_TRANSITIONS[self.status]:
            raise InvalidTransitionError(
                f"Cannot change appointment from {self.status.value} to {new_status.value}"
            )
        self.status = new_status

    def complete(self) -> None:
        self._move_to(AppointmentStatus.COMPLETED)

    def cancel(self) -> None:
        self._move_to(AppointmentStatus.CANCELLED)

    def reschedule(self, start: datetime, end: datetime) -> None:
        if self.status is not AppointmentStatus.SCHEDULED:
            raise InvalidTransitionError(
                f"Only scheduled appointments can be rescheduled (status is {self.status.value})"
            )
        self.start, self.end = start, end


# --------------------------------------------------------------------------- billing
@dataclass
class Invoice:
    appointment_id: int
    base_fee: float
    amount: float
    pricing_rule: str
    paid: bool = False
    payment_ref: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    id: Optional[int] = None

    def mark_paid(self, payment_ref: str) -> None:
        if self.paid:
            raise PaymentError(f"Invoice {self.id} is already paid")
        self.paid = True
        self.payment_ref = payment_ref


# --------------------------------------------------------------------------- notifications
@dataclass
class Message:
    """A notification that was sent (kept in the outbox table)."""

    channel: str
    recipient: str
    body: str
    sent_at: datetime = field(default_factory=datetime.now)
    id: Optional[int] = None
