"""OBSERVER pattern (behavioural).

``AppointmentService`` is the subject. It publishes an ``AppointmentEvent``
after every booking, reschedule, cancellation or completion, and knows the
observers only through the ``AppointmentObserver`` interface.

A new reaction (waiting list, SMS to the doctor, ...) = one new observer that
is attached in ``container.py``. The service itself is not edited.
"""
from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Mapping, Optional

from .models import Appointment, Doctor, Patient

if TYPE_CHECKING:  # pragma: no cover - imports only for type hints
    from .notifications import NotificationCreator
    from .services.billing import BillingService

log = logging.getLogger(__name__)


class AppointmentEventType(str, Enum):
    BOOKED = "BOOKED"
    RESCHEDULED = "RESCHEDULED"
    CANCELLED = "CANCELLED"
    COMPLETED = "COMPLETED"


@dataclass(frozen=True)
class AppointmentEvent:
    type: AppointmentEventType
    appointment: Appointment
    patient: Patient
    doctor: Doctor
    previous_start: Optional[datetime] = None


class AppointmentObserver(ABC):
    @abstractmethod
    def on_event(self, event: AppointmentEvent) -> None:
        """React to an appointment event."""


def _when(moment: datetime) -> str:
    return moment.strftime("%a %d %b %Y at %H:%M")


class NotificationObserver(AppointmentObserver):
    """Sends the patient a confirmation / reschedule / cancellation message (FR5)."""

    TEMPLATES = {
        AppointmentEventType.BOOKED:
            "Dear {patient}, your appointment with Dr. {doctor} is confirmed for {when}.",
        AppointmentEventType.RESCHEDULED:
            "Dear {patient}, your appointment with Dr. {doctor} moved from {old} to {when}.",
        AppointmentEventType.CANCELLED:
            "Dear {patient}, your appointment with Dr. {doctor} on {when} has been cancelled.",
    }

    def __init__(self, creators: Mapping[str, "NotificationCreator"],
                 default_channel: str = "sms") -> None:
        if default_channel not in creators:
            raise ValueError(f"No creator for default channel {default_channel!r}")
        self.creators = creators
        self.default_channel = default_channel

    def _channel_for(self, patient: Patient) -> str:
        channel = patient.preferred_channel
        if channel in self.creators and patient.contact_for(channel):
            return channel
        return self.default_channel

    def on_event(self, event: AppointmentEvent) -> None:
        template = self.TEMPLATES.get(event.type)
        if template is None:
            return
        body = template.format(
            patient=event.patient.name,
            doctor=event.doctor.name,
            when=_when(event.appointment.start),
            old=_when(event.previous_start) if event.previous_start else "",
        )
        channel = self._channel_for(event.patient)
        self.creators[channel].notify_patient(event.patient.contact_for(channel), body)


class InvoiceObserver(AppointmentObserver):
    """Creates the invoice automatically when a visit is completed (FR4)."""

    def __init__(self, billing: "BillingService") -> None:
        self.billing = billing

    def on_event(self, event: AppointmentEvent) -> None:
        if event.type is AppointmentEventType.COMPLETED:
            self.billing.create_invoice(event.appointment.id)


class AuditLogObserver(AppointmentObserver):
    """Writes every event to the application log."""

    def __init__(self, logger: Optional[logging.Logger] = None) -> None:
        self.logger = logger or logging.getLogger("clinic.audit")

    def on_event(self, event: AppointmentEvent) -> None:
        self.logger.info(
            "appointment=%s event=%s patient=%s doctor=%s start=%s",
            event.appointment.id, event.type.value, event.patient.id, event.doctor.id,
            event.appointment.start.isoformat(),
        )
