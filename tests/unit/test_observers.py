"""Observer pattern: observers react to events; collaborators are mocks."""
import logging
from datetime import datetime
from unittest.mock import MagicMock

import pytest

from clinic.models import Appointment
from clinic.notifications import NotificationCreator
from clinic.observers import (
    AppointmentEvent,
    AppointmentEventType,
    AuditLogObserver,
    InvoiceObserver,
    NotificationObserver,
)
from clinic.services.billing import BillingService

START = datetime(2030, 1, 7, 9, 0)


@pytest.fixture
def creators():
    return {"email": MagicMock(spec=NotificationCreator),
            "sms": MagicMock(spec=NotificationCreator)}


def event(kind, patient, doctor, previous=None):
    appt = Appointment(id=5, patient_id=patient.id, doctor_id=doctor.id, start=START,
                       end=datetime(2030, 1, 7, 9, 30))
    return AppointmentEvent(kind, appt, patient, doctor, previous_start=previous)


def test_booking_sends_confirmation_on_preferred_channel(creators, patient, doctor):
    NotificationObserver(creators).on_event(event(AppointmentEventType.BOOKED, patient, doctor))
    creators["sms"].notify_patient.assert_called_once()
    to, body = creators["sms"].notify_patient.call_args.args
    assert to == patient.phone
    assert "confirmed" in body and "Ayesha Rahman" in body and "09:00" in body
    creators["email"].notify_patient.assert_not_called()


def test_email_preference_uses_email(creators, patient, doctor):
    patient.preferred_channel = "email"
    NotificationObserver(creators).on_event(event(AppointmentEventType.CANCELLED, patient, doctor))
    to, body = creators["email"].notify_patient.call_args.args
    assert to == patient.email and "cancelled" in body


def test_falls_back_to_default_when_contact_missing(creators, patient, doctor):
    patient.preferred_channel, patient.email = "email", ""
    NotificationObserver(creators).on_event(event(AppointmentEventType.BOOKED, patient, doctor))
    creators["sms"].notify_patient.assert_called_once()


def test_reschedule_message_mentions_old_time(creators, patient, doctor):
    old = datetime(2030, 1, 6, 11, 0)
    NotificationObserver(creators).on_event(
        event(AppointmentEventType.RESCHEDULED, patient, doctor, previous=old))
    assert "11:00" in creators["sms"].notify_patient.call_args.args[1]


def test_completion_sends_nothing(creators, patient, doctor):
    NotificationObserver(creators).on_event(event(AppointmentEventType.COMPLETED, patient, doctor))
    creators["sms"].notify_patient.assert_not_called()


def test_default_channel_must_exist(creators):
    with pytest.raises(ValueError):
        NotificationObserver(creators, default_channel="fax")


@pytest.mark.parametrize("kind,called", [
    (AppointmentEventType.COMPLETED, True), (AppointmentEventType.BOOKED, False),
])
def test_invoice_observer_bills_only_completed(patient, doctor, kind, called):
    billing = MagicMock(spec=BillingService)
    InvoiceObserver(billing).on_event(event(kind, patient, doctor))
    assert billing.create_invoice.called is called
    if called:
        billing.create_invoice.assert_called_once_with(5)


def test_audit_observer_logs(patient, doctor, caplog):
    with caplog.at_level(logging.INFO, logger="clinic.audit"):
        AuditLogObserver().on_event(event(AppointmentEventType.BOOKED, patient, doctor))
    assert "appointment=5 event=BOOKED" in caplog.text
