"""TDD step 1: domain rules, written before models.py."""
from datetime import date, datetime

import pytest

from clinic.models import (
    Appointment,
    AppointmentStatus,
    Invoice,
    InvalidTransitionError,
    Patient,
    PaymentError,
)
from tests.conftest import MONDAY, SUNDAY


class TestPatient:
    def test_age_counts_birthday_not_yet_reached(self):
        p = Patient(name="A B", dob=date(1960, 6, 15), phone="0171000000")
        assert p.age_on(date(2020, 6, 14)) == 59
        assert p.age_on(date(2020, 6, 15)) == 60

    def test_is_senior_from_sixty(self):
        p = Patient(name="A B", dob=date(1960, 6, 15), phone="0171000000")
        assert not p.is_senior(date(2020, 6, 14))
        assert p.is_senior(date(2020, 6, 15))

    def test_contact_for_channel(self, patient):
        assert patient.contact_for("email") == "karim@example.com"
        assert patient.contact_for("sms") == "01711000001"


class TestDoctorAvailability:
    def test_inside_working_hours(self, doctor):
        assert doctor.is_available(datetime(2030, 1, 7, 9, 0), datetime(2030, 1, 7, 9, 30))

    def test_last_slot_ends_at_closing_time(self, doctor):
        assert doctor.is_available(datetime(2030, 1, 7, 11, 30), datetime(2030, 1, 7, 12, 0))

    @pytest.mark.parametrize("start,end", [
        (datetime(2030, 1, 7, 8, 30), datetime(2030, 1, 7, 9, 0)),     # before opening
        (datetime(2030, 1, 7, 11, 45), datetime(2030, 1, 7, 12, 15)),  # runs past closing
        (datetime(2030, 1, 7, 10, 0), datetime(2030, 1, 7, 10, 0)),    # zero length
        (datetime(2030, 1, 7, 23, 50), datetime(2030, 1, 8, 0, 20)),   # crosses midnight
    ])
    def test_outside_hours(self, doctor, start, end):
        assert not doctor.is_available(start, end)

    def test_not_available_on_non_working_day(self, doctor):
        assert SUNDAY.weekday() == 6
        assert not doctor.is_available(datetime(2030, 1, 13, 10, 0), datetime(2030, 1, 13, 10, 30))

    def test_not_available_on_leave(self, doctor):
        doctor.leave_days.add(MONDAY)
        assert doctor.is_on_leave(MONDAY)
        assert not doctor.is_available(datetime(2030, 1, 7, 9, 0), datetime(2030, 1, 7, 9, 30))


def _appt():
    return Appointment(patient_id=1, doctor_id=1, start=datetime(2030, 1, 7, 9),
                       end=datetime(2030, 1, 7, 9, 30))


class TestAppointmentStatus:
    def test_new_appointment_is_scheduled(self):
        assert _appt().status is AppointmentStatus.SCHEDULED

    def test_complete_and_cancel(self):
        a = _appt()
        a.complete()
        assert a.status is AppointmentStatus.COMPLETED
        b = _appt()
        b.cancel()
        assert b.status is AppointmentStatus.CANCELLED

    @pytest.mark.parametrize("first,second", [
        ("cancel", "complete"), ("complete", "cancel"), ("cancel", "cancel"),
    ])
    def test_final_states_cannot_change(self, first, second):
        a = _appt()
        getattr(a, first)()
        with pytest.raises(InvalidTransitionError):
            getattr(a, second)()

    def test_reschedule_only_when_scheduled(self):
        a = _appt()
        a.reschedule(datetime(2030, 1, 8, 9), datetime(2030, 1, 8, 9, 30))
        assert a.start == datetime(2030, 1, 8, 9)
        a.cancel()
        with pytest.raises(InvalidTransitionError):
            a.reschedule(datetime(2030, 1, 9, 9), datetime(2030, 1, 9, 9, 30))


def test_invoice_cannot_be_paid_twice():
    inv = Invoice(appointment_id=1, base_fee=500, amount=500, pricing_rule="standard", id=3)
    inv.mark_paid("REF1")
    assert inv.paid and inv.payment_ref == "REF1"
    with pytest.raises(PaymentError):
        inv.mark_paid("REF2")
