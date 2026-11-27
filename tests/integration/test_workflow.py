"""Whole application wired by the container (real SQLite + real observers)."""
from datetime import datetime

import pytest

from clinic.models import AppointmentStatus, SlotUnavailableError, ValidationError
from clinic.seed import main as seed_main
from clinic.seed import seed
from clinic.services.doctors import uniform_hours


@pytest.fixture
def setup(container):
    c = container
    doctor = c.doctors.add_doctor("Ayesha Rahman", "GP", 500,
                                  uniform_hours(range(5), "09:00", "12:00"))
    senior = c.patients.register("Rahima Begum", "1950-01-01", "01711000002")
    insured = c.patients.register("Sadia Islam", "1994-07-30", "01811000002",
                                  email="sadia@example.com", has_insurance=True,
                                  preferred_channel="email")
    return c, doctor, senior, insured


def test_full_visit_lifecycle(setup):
    c, doctor, senior, _ = setup
    appt = c.appointments.book(senior.id, doctor.id, "2030-01-07T09:00")

    # US5: confirmation sent through the SMS channel and stored in the outbox
    msg = c.outbox.list_recent()[0]
    assert msg.channel == "sms" and msg.recipient == "01711000002" and "confirmed" in msg.body

    # US2: booked slot disappears from the free list
    assert datetime(2030, 1, 7, 9, 0) not in c.appointments.free_slots(doctor.id, "2030-01-07")

    # FR4/US4: completing the visit creates an invoice with the senior discount
    c.appointments.complete(appt.id)
    invoice = c.billing.list_all()[0]
    assert (invoice.pricing_rule, invoice.amount) == ("senior", 350.0)
    paid = c.billing.record_payment(invoice.id)
    assert paid.paid and paid.payment_ref.startswith("SIM-")


def test_double_booking_prevented_end_to_end(setup):
    c, doctor, senior, insured = setup
    c.appointments.book(senior.id, doctor.id, "2030-01-07T10:00")
    with pytest.raises(SlotUnavailableError):
        c.appointments.book(insured.id, doctor.id, "2030-01-07T10:00")


def test_cancel_frees_slot_and_notifies_by_email(setup):
    c, doctor, _, insured = setup
    appt = c.appointments.book(insured.id, doctor.id, "2030-01-07T10:00")
    c.appointments.cancel(appt.id)
    assert c.outbox.list_recent()[0].channel == "email"
    assert "cancelled" in c.outbox.list_recent()[0].body
    again = c.appointments.book(insured.id, doctor.id, "2030-01-07T10:00")
    assert again.status is AppointmentStatus.SCHEDULED


def test_leave_blocks_booking(setup):
    c, doctor, senior, _ = setup
    c.doctors.record_leave(doctor.id, "2030-01-08")
    assert c.appointments.free_slots(doctor.id, "2030-01-08") == []
    with pytest.raises(SlotUnavailableError):
        c.appointments.book(senior.id, doctor.id, "2030-01-08T09:00")


def test_leave_refused_when_patients_booked(setup):
    c, doctor, senior, _ = setup
    c.appointments.book(senior.id, doctor.id, "2030-01-09T09:00")
    with pytest.raises(ValidationError):
        c.doctors.record_leave(doctor.id, "2030-01-09")


def test_seed_only_once(container, tmp_path, capsys):
    assert seed(container) is True
    assert seed(container) is False
    assert len(container.doctors.list_all()) == 3
    db = str(tmp_path / "demo.db")
    seed_main([db])
    seed_main([db])
    out = capsys.readouterr().out
    assert "Seeded" in out and "nothing done" in out
